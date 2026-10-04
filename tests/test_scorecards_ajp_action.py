"""Workbook source fidelity, full populations and refusal tests using synthetic cells."""

import json
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest

from spicy_docs.sources.scorecards import ajp_action
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.sources.scorecards.workbooks import column, literal_sheets
from spicy_docs.transport.captured import CapturedBodyResponse


def workbook(
    *, negative="-3", unnamed="0", omit_house=False, partial_identity=False, changed_header=False, cohort_notes=False
):
    house = ["Example House", "State Name", "Party Name", "House of Representatives", "119", "01"]
    senate = ["Example Senate", "Other State", "Other Party", "Senate", "118", "N/A"]
    former = ["Former Member", "State Name", "Party Name", "House of Representatives", "", "02"]
    action = "H.R. 100 - Literal bill title" if not changed_header else "Name"
    sheets = {
        "Explainer": [["Methodology: explicit points and grade criteria."]],
        "All Members": [
            [*ajp_action.PREFIX, "District", action, "Score", "Grade"],
            [*house, negative, negative, "B"],
            [*senate, "2", "2", "A"],
            [*former, None, None, None],
            [None, None, None, None, None, None, unnamed, "0", None],
        ],
        "House": [[*ajp_action.PREFIX, "District", action, "Score", "Grade"], [*house, negative, negative, "B"]],
        "Senate": [[*ajp_action.PREFIX, action, "Score", "Grade"], [*senate[:5], "2", "2", "A"]],
    }
    if cohort_notes:
        sheets["Explainer"].extend(
            [
                [
                    "House Letter Grades Based on Score\nFor representatives serving in both the 118th and 119th Congress."
                ],
                ["Senate grades\nFor Senators serving in just the 119th Congress."],
                [
                    "Members Intentionally Excluded (Elected in 2026)\nExample House, State Name, Party Name | Sworn in on February 02, 2026\nAbsent Person, Other State, Other Party | Sworn in on April 20, 2026"
                ],
            ]
        )
    if omit_house:
        del sheets["House"]
    if partial_identity:
        sheets["All Members"][1][0] = None
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        records, relations = [], []
        for index, (name, rows) in enumerate(sheets.items(), 1):
            records.append(f'<sheet name="{name}" sheetId="{index}" r:id="rId{index}"/>')
            relations.append(f'<Relationship Id="rId{index}" Target="worksheets/sheet{index}.xml"/>')
            xml_rows = []
            for number, row in enumerate(rows, 1):
                cells = []
                for offset, value in enumerate(row, 1):
                    if value is not None:
                        coordinate = column(offset) + str(number)
                        if offset == len(row) - 1 and number > 1:
                            # A publisher-calculated cached score, including a
                            # negative spelling. Never evaluate this formula.
                            cells.append(f'<c r="{coordinate}" t="n"><f>SUM(G{number}:G{number})</f><v>{value}</v></c>')
                        else:
                            cells.append(f'<c r="{coordinate}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
                xml_rows.append(f'<row r="{number}">' + "".join(cells) + "</row>")
            archive.writestr(
                f"xl/worksheets/sheet{index}.xml",
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                + "".join(xml_rows)
                + "</sheetData></worksheet>",
            )
        archive.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(records)
            + "</sheets></workbook>",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(relations)
            + "</Relationships>",
        )
    return buffer.getvalue()


def acquire(*bodies):
    captures, source = [], iter(bodies)

    def fetch(url):
        return CapturedBodyResponse(
            url,
            url,
            200,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "2026-10-04T00:00:00Z",
            next(source),
        )

    def capture(response, *, stage):
        captures.append(response)
        return {"capture_id": str(len(captures))}

    return ajp_action.acquire_scorecard(ajp_action.EDITION, ScorecardContext(fetch, capture))


def test_complete_workbook_keeps_ungraded_members_negative_points_and_cached_scores():
    body = workbook()
    result = acquire(body, body)
    assert len(result.tables["scorecard_members"]) == 3
    assert len(result.tables["scorecard_metrics"]) == 6
    assert len(result.tables["scorecard_member_ratings"]) == 8
    assert any(
        row["contribution_text"] == row["contribution_number"] == "-3"
        for row in result.tables["scorecard_member_item_results"]
    )
    assert all(
        row["roll_number_text"] is None and row["congress_text"] is None for row in result.tables["scorecard_items"]
    )
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert (
        next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Example Senate")["district"] == "N/A"
    )


def test_workbook_reader_retains_formula_and_cached_literal_separately():
    cells = literal_sheets(workbook())["All Members"]
    assert cells["H2"].formula == "SUM(G2:G2)"
    assert cells["H2"].value == "-3"


@pytest.mark.parametrize(
    "change", [{"omit_house": True}, {"partial_identity": True}, {"changed_header": True}, {"unnamed": "-2"}]
)
def test_incomplete_or_changed_source_refuses(change):
    with pytest.raises(ScorecardSourceError):
        acquire(workbook(**change))


def test_second_read_change_refuses_whole_edition():
    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(workbook(), workbook(negative="-2"))


def test_truncated_workbook_refuses():
    with pytest.raises(ScorecardSourceError):
        acquire(workbook()[:-30])


def test_literal_periods_and_exact_source_exclusion_notes_without_cohort_inference():
    body = workbook(cohort_notes=True)
    result = acquire(body, body)
    periods = json.loads(result.tables["scorecards"][0]["periods_json"])
    assert [(row["period_text"], row["congress_text"], row["chamber_text"]) for row in periods] == [
        ("118th", "118", "House"),
        ("119th Congress", "119", "House"),
        ("119th Congress", "119", "Senate"),
    ]
    house = next(row for row in result.tables["scorecard_members"] if row["member_name"] == "Example House")
    assert house["eligibility_text"] == "Members Intentionally Excluded (Elected in 2026)"
    assert json.loads(house["notes_text"])["exclusions"][0]["text"].endswith("February 02, 2026")
    assert not any(row["member_name"] == "Absent Person" for row in result.tables["scorecard_members"])
    assert all(row["congress_text"] is None for row in result.tables["scorecard_items"])
    assert all(
        "118" not in json.loads(row["periods_json"])[0]["congress_text"]
        for row in result.tables["scorecard_metrics"]
        if row["chamber_text"] == "Senate"
    )
