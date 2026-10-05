"""Bounded invented renditions exercise literal fidelity and whole-edition refusal."""

import json
from collections import Counter
from hashlib import sha256
from io import BytesIO
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest

from spicy_docs.sources.scorecards import flyersrights as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, key, validate_scorecard_bundle
from spicy_docs.sources.scorecards.workbooks import column
from spicy_docs.transport.captured import CapturedBodyResponse


def workbook(edition):
    house = edition == reader.HOUSE_EDITION
    end, width = (5, 17) if house else (4, 16)
    total = column(width - 1)
    values = {"A2": edition.title}
    values.update(
        {
            column(i) + "3": v
            for i, v in enumerate(
                ["Committee", "Name", "State", "D/R"]
                + [f"Invented criterion {n}" for n in range(width - 6)]
                + ["Total", "GRADE"],
                1,
            )
        }
    )
    for n in range(4, end + 1):
        values.update(
            {
                "B" + str(n): "Sample, René" if n == 4 else "Other, Ada",
                "C" + str(n): "CA - 1" if house else "NY",
                "D" + str(n): "D",
            }
        )
        values.update({column(i) + str(n): "4" if i == 12 and house else "0" for i in range(5, width - 1)})
        values.update({total + str(n): "17.5", column(width) + str(n): "C+"})
    values[total + str(end + 1)] = "17.5"
    values["A" + str(end + 2)] = "Invented auxiliary vacancy note"
    xml_cells = []
    for coordinate, value in values.items():
        if coordinate == total + "4":
            xml_cells.append(
                f'<c r="{coordinate}"><f t="shared" si="1" ref="{total}4:{total}{end}">SUM(E4:{column(width - 2)}4)</f><v>{value}</v></c>'
            )
        elif coordinate == total + "5" and house:
            xml_cells.append(f'<c r="{coordinate}"><f t="shared" si="1"/><v>{value}</v></c>')
        elif coordinate == total + str(end + 1):
            xml_cells.append(f'<c r="{coordinate}"><f>AVERAGE({total}4:{total}{end})</f><v>{value}</v></c>')
        elif coordinate[0] not in {"A", "B", "C", "D"} and not coordinate.endswith("3"):
            xml_cells.append(f'<c r="{coordinate}"><v>{value}</v></c>')
        else:
            xml_cells.append(f'<c r="{coordinate}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" r:id="rId1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row>'
            + "".join(xml_cells)
            + "</row></sheetData></worksheet>",
        )
    return out.getvalue()


def installed(monkeypatch):
    headers = (
        ["Committee", "Name", "Party", "State", "Chamber"]
        + [f"Invented criterion {n}" for n in range(11)]
        + ["Total", "GRADE"]
    )
    rows = [
        ["", "Sample, René", "D", "CA - 1", "H"] + ["0"] * 7 + ["0.0", "0.00", "0", "4", "17", "C+"],
        ["Invented committee", "Other, Ada", "D", "CA - 2", "H"] + ["0"] * 11 + ["17", "C+"],
        ["", "Senate, Bo", "I", "NY", "S"] + ["0"] * 10 + ["n/a", "17", "C+"],
    ]
    table = (
        "<table>"
        + "".join("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in row) + "</tr>" for row in [headers, *rows])
        + "</table>"
    )
    html = (
        '<html><head><meta content="text/html;charset=iso-8859-1"></head><body><p>Congressional Report Card</p><table></table><table><tr><td>'
        '<a href="ReportCardMethology.pdf">Method</a><a href="House%20Report%20Card%202016.xlsx">House</a><a href="Senate%20Report%20Card%20%202016.xlsx">Senate</a></td></tr></table>'
        + table
        + "</body></html>"
    ).encode("iso-8859-1")
    bodies = {
        reader.HTML: html,
        reader.HTML_REPEAT: html,
        reader.ANNOUNCEMENT: (
            '<div class="post-body">August, 17, 2016. Flyer'
            + 'sRights.org measured Congressional performance for all 535 members of Congress over the past eight years. <a href="http://flyersrights.org/dbmanager/reportcard/index.php">Report</a></div>'
        ).encode(),
        reader.METHOD: b"%PDF-1.4\nInvented bounded methodology\n%%EOF",
        reader.HOUSE: workbook(reader.HOUSE_EDITION),
        reader.SENATE: workbook(reader.SENATE_EDITION),
    }
    facts = {
        "format_version": "flyersrights-reviewed-methodology/1",
        "source_sha256": sha256(bodies[reader.METHOD]).hexdigest(),
        "page_count": 4,
        "pages": [
            {
                "physical_page": n,
                "source_path": f"PDF/page[{n}]/native-text",
                "text": f"Invented complete methodology page {n}",
            }
            for n in range(1, 5)
        ],
    }
    monkeypatch.setattr(reader, "PINS", {url: sha256(body).hexdigest() for url, body in bodies.items()})
    monkeypatch.setattr(reader, "HTML_COUNTS", {"H": 2, "S": 1})
    monkeypatch.setattr(reader, "WORKBOOK_END", {reader.HOUSE: 5, reader.SENATE: 4})
    return bodies, facts


def run(
    monkeypatch, bodies, facts, edition=reader.HTML_EDITION, *, mutate=None, status=200, redirect=None, retain=None
):
    body = (json.dumps(facts) + "\n").encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(body).hexdigest())
    seen = Counter()

    def fetch(url):
        seen[url] += 1
        original = bodies[url]
        return CapturedBodyResponse(
            url,
            redirect or url,
            status,
            "application/octet-stream",
            "2026-10-05T00:00:00Z",
            mutate(url, seen[url], original) if mutate else original,
        )

    context = ScorecardContext(fetch, lambda *a, **kw: {"capture_id": str(uuid4())})
    selected = reader.FlyersRightsReader(body, retain or (lambda *a, **kw: {"observation_id": str(uuid4())}))
    assert selected.list_scorecards(context) == reader.EDITIONS
    return selected.acquire_scorecard(edition, context)


@pytest.mark.parametrize("edition", reader.EDITIONS)
def test_distinct_renditions_preserve_all_literals_without_score_or_roll_inference(monkeypatch, edition):
    bodies, facts = installed(monkeypatch)
    result = run(monkeypatch, bodies, facts, edition)
    validate_scorecard_bundle(result.tables)
    assert not result.tables["scorecard_items"] and not result.tables["scorecard_metric_components"]
    assert all(m["is_primary"] is None for m in result.tables["scorecard_metrics"])
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert result.tables["scorecards"][0]["timespan_text"] == reader.PERIOD
    assert all(
        m["publisher_member_id"] is None and m["identifiers_json"] == "[]" for m in result.tables["scorecard_members"]
    )
    if edition == reader.HTML_EDITION:
        member = next(m for m in result.tables["scorecard_members"] if m["member_name"] == "Sample, René")
        assert json.loads(member["notes_text"])["committee_text"] == ""
        missing = next(r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "N/A")
        assert missing["value_number"] is None and missing["value_status_text"] == "N/A"
        assert json.loads(missing["notes_text"]) == {"native_value_text": "n/a"}
        assert any(r["value_text"] == "0.00" for r in result.tables["scorecard_member_ratings"])
    else:
        syntax = json.loads(
            next(
                m["methodology_text"]
                for m in result.tables["scorecard_methodologies"]
                if m["methodology_id"] == "rendition-syntax"
            )
        )
        assert any(c["value"] == "Invented auxiliary vacancy note" for c in syntax["auxiliary_cells"].values())
        assert "P4" not in syntax["auxiliary_cells"] and "B4" not in syntax["auxiliary_cells"]
        if edition == reader.HOUSE_EDITION:
            follower = next(
                r for r in result.tables["scorecard_member_ratings"] if r["source_path"] == "XLSX/Sheet1/P5"
            )
            assert follower["value_text"] == "17.5"
            assert json.loads(follower["notes_text"])["formula_attributes"] == [["t", "shared"], ["si", "1"]]
            assert "value" not in json.loads(follower["notes_text"])
        member = result.tables["scorecard_members"][0]
        assert json.loads(member["notes_text"])["committee_text"] is None


@pytest.mark.parametrize(
    "fault",
    [
        "missing-row",
        "duplicate-name",
        "missing-cell",
        "wrong-chamber",
        "missing-na",
        "missing-link",
        "charset",
        "empty-total",
    ],
)
def test_source_layout_and_complete_html_roster_refuse_even_if_new_bytes_are_repinned(monkeypatch, fault):
    bodies, facts = installed(monkeypatch)
    replacements = {
        "missing-row": (b"<tr><td>Invented committee", b"<td>Invented committee"),
        "duplicate-name": (b"Other, Ada", b"Sample, Ren\xe9"),
        "missing-cell": (b"<td>0.00</td>", b""),
        "wrong-chamber": (b"<td>S</td>", b"<td>X</td>"),
        "missing-na": (b"<td>n/a</td>", b"<td>0</td>"),
        "missing-link": (b"House%20Report%20Card%202016.xlsx", b"Other.xlsx"),
        "charset": (b"iso-8859-1", b"utf-8"),
        "empty-total": (b"<td>17</td>", b"<td></td>"),
    }
    old, new = replacements[fault]
    bodies[reader.HTML] = bodies[reader.HTML].replace(old, new, 1)
    reader.PINS[reader.HTML] = sha256(bodies[reader.HTML]).hexdigest()
    with pytest.raises(ScorecardSourceError):
        run(monkeypatch, bodies, facts)


@pytest.mark.parametrize("fault", ["title", "range", "missing-total", "duplicate-name"])
def test_workbook_scope_and_cached_values_refuse(monkeypatch, fault):
    bodies, facts = installed(monkeypatch)
    original = bodies[reader.HOUSE]
    out = BytesIO()
    with ZipFile(BytesIO(original)) as src, ZipFile(out, "w") as dest:
        for name in src.namelist():
            raw = src.read(name)
            if name.endswith("sheet1.xml"):
                old, new = {
                    "title": (reader.HOUSE_EDITION.title.encode(), b"Other title"),
                    "range": (b"AVERAGE(P4:P5)", b"AVERAGE(P4:P4)"),
                    "missing-total": (b"<v>17.5</v>", b""),
                    "duplicate-name": (b"Other, Ada", "Sample, René".encode()),
                }[fault]
                raw = raw.replace(old, new, 1)
            dest.writestr(name, raw)
    bodies[reader.HOUSE] = out.getvalue()
    reader.PINS[reader.HOUSE] = sha256(bodies[reader.HOUSE]).hexdigest()
    with pytest.raises(ScorecardSourceError):
        run(monkeypatch, bodies, facts, reader.HOUSE_EDITION)


@pytest.mark.parametrize("fault", ["missing-page", "reordered-page", "blank-page", "source-hash"])
def test_full_reviewed_methodology_refuses_partial_or_unbound_pages(monkeypatch, fault):
    bodies, facts = installed(monkeypatch)
    if fault == "missing-page":
        facts["pages"].pop()
    elif fault == "reordered-page":
        facts["pages"].reverse()
    elif fault == "blank-page":
        facts["pages"][0]["text"] = ""
    else:
        facts["source_sha256"] = "0" * 64
    with pytest.raises(ScorecardSourceError):
        run(monkeypatch, bodies, facts)


@pytest.mark.parametrize("reread", [False, True])
def test_exact_original_pin_refuses_source_drift_on_initial_read_and_reread(monkeypatch, reread):
    bodies, facts = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="changed"):
        run(
            monkeypatch,
            bodies,
            facts,
            mutate=lambda u, n, b: b + b"changed" if u == reader.HTML and n == (2 if reread else 1) else b,
        )


@pytest.mark.parametrize("status", [404, 502])
def test_http_failures_do_not_establish_empty_editions(monkeypatch, status):
    bodies, facts = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        run(monkeypatch, bodies, facts, status=status)


def test_redirect_missing_private_retention_and_wrong_edition_refuse(monkeypatch):
    bodies, facts = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="changed"):
        run(monkeypatch, bodies, facts, redirect=reader.HTML_REPEAT)
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        run(monkeypatch, bodies, facts, retain=lambda *a, **kw: {"observation_id": "invalid"})
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(reader.HTML_EDITION, None)
    with pytest.raises(ScorecardSourceError):
        run(monkeypatch, bodies, facts, "wrong-edition")


def test_member_keys_preserve_literal_identity_and_do_not_merge_different_renditions(monkeypatch):
    bodies, facts = installed(monkeypatch)
    result = run(monkeypatch, bodies, facts)
    member = result.tables["scorecard_members"][0]
    assert member["publisher_member_key"] == key("literal-roster", "H", "CA - 1", "Sample, René")
