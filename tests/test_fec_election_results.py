"""Multi-cycle FEC election workbook reader preserves literal cells and refuses unreviewed layouts."""

import hashlib
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest

from spicy_docs.sources.fec.election_results import (
    EDITIONS,
    READER_VERSION,
    SENATE_2022,
    edition_spec,
    supported_cycles,
    workbook_rows,
)

FIXTURE_2022_SENATE_ONLY = Path(__file__).parent / "fixtures/fec-results-2022-senate.xlsx"
FIXTURE_2024_PRES = Path(__file__).parent / "fixtures/fec-results-2024-pres.xlsx"


def _sha(body: bytes) -> str:
    return "sha256:" + hashlib.sha256(body).hexdigest()


def _mini_xlsx(sheets: dict[str, dict[str, str | int]]) -> bytes:
    """Build a minimal valid OOXML workbook with literal inline-string and numeric cells."""
    buf = BytesIO()
    with ZipFile(buf, "w") as zf:
        wb_sheets = []
        rels = []
        for idx, (name, cells) in enumerate(sheets.items(), 1):
            wb_sheets.append(f'<sheet name="{escape(name)}" sheetId="{idx}" r:id="rId{idx}"/>')
            rels.append(
                f'<Relationship Id="rId{idx}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{idx}.xml"/>'
            )
            by_row: dict[int, list[tuple[str, str | int]]] = {}
            for coord, val in cells.items():
                col = "".join(ch for ch in coord if ch.isalpha())
                row_num = int("".join(ch for ch in coord if ch.isdigit()))
                by_row.setdefault(row_num, []).append((coord, val))
                _ = col
            row_xml = []
            for row_num in sorted(by_row):
                c_xml = []
                for coord, val in sorted(by_row[row_num]):
                    if isinstance(val, int):
                        c_xml.append(f'<c r="{coord}"><v>{val}</v></c>')
                    else:
                        c_xml.append(f'<c r="{coord}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>')
                row_xml.append(f'<row r="{row_num}">{"".join(c_xml)}</row>')
            zf.writestr(
                f"xl/worksheets/sheet{idx}.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f"<sheetData>{''.join(row_xml)}</sheetData></worksheet>",
            )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{''.join(wb_sheets)}</sheets></workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{''.join(rels)}</Relationships>",
        )
    return buf.getvalue()


def _with_2022_house_headers(senate_only_xlsx: bytes) -> bytes:
    """Inject reviewed 2022 House headers + sample AK/IN/NY/WY rows into the bounded 2022 Senate fixture."""
    spec = edition_spec(2022)
    house_spec = next(s for s in spec.sheets if s.office == "house")
    cells_row1 = "".join(
        f'<c r="{coord}" t="inlineStr"><is><t>{escape(text)}</t></is></c>'
        for coord, text in sorted(house_spec.headers.items())
    )
    sample_row2 = (
        '<c r="B2" t="inlineStr"><is><t>AK</t></is></c>'
        '<c r="C2" t="inlineStr"><is><t>Alaska</t></is></c>'
        '<c r="D2" t="inlineStr"><is><t>00</t></is></c>'
        '<c r="E2" t="inlineStr"><is><t>H2AK01158</t></is></c>'
        '<c r="I2" t="inlineStr"><is><t>Peltola, Mary S.</t></is></c>'
        '<c r="K2" t="inlineStr"><is><t>D</t></is></c>'
        '<c r="P2"><v>128553</v></c>'
        '<c r="Y2"><v>128755</v></c>'
        '<c r="AA2"><v>129786</v></c>'
        '<c r="AC2"><v>137263</v></c>'
    )
    house_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData><row r="1">{cells_row1}</row><row r="2">{sample_row2}</row></sheetData>'
        "</worksheet>"
    ).encode()
    buf = BytesIO()
    with ZipFile(BytesIO(senate_only_xlsx), "r") as zin, ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            data = house_xml if info.filename == "xl/worksheets/sheet8.xml" else zin.read(info.filename)
            zout.writestr(info, data)
    return buf.getvalue()


def _valid_edition_xlsx(cycle: int) -> bytes:
    spec = edition_spec(cycle)
    sheets: dict[str, dict[str, str | int]] = {}
    sheets.setdefault(spec.title_sheet, {})[spec.title_cell] = spec.title_text
    for sheet_name, coord, text in spec.sentinel_cells:
        sheets.setdefault(sheet_name, {})[coord] = text
    for sheet_spec in spec.sheets:
        sheet_cells = sheets.setdefault(sheet_spec.name, {})
        sheet_cells.update(sheet_spec.headers)
        if sheet_spec.layout == "pres_matrix_2024":
            sheet_cells.update({"A2": "AL", "B2": 9, "C2": 9, "M2": 772412, "Y2": 1462616, "AE2": 2265090})
        elif sheet_spec.layout == "pres_electoral_table2_2016":
            sheet_cells.update({"A5": "AL", "B5": 9, "D5": 1318255})
        elif sheet_spec.office == "president":
            sheet_cells.update({"B2": "P80000722", "C2": "Alabama", "D2": "AL", "H2": "Biden, Joseph R.", "K2": 849624})
        else:
            sheet_cells.update(
                {"B2": "AL", "C2": "Alabama", "D2": "S" if sheet_spec.office == "senate" else "01", "P2": 100}
            )
    return _mini_xlsx(sheets)


def test_supported_cycles_cover_modern_reviewed_editions():
    assert supported_cycles() == (2016, 2018, 2020, 2022, 2024)
    assert set(EDITIONS) == {2016, 2018, 2020, 2022, 2024}


def test_complete_native_2022_cells_keep_senate_and_house_vote_distinctions():
    body = _with_2022_house_headers(FIXTURE_2022_SENATE_ONLY.read_bytes())
    rows = list(workbook_rows(body, sha256=_sha(body), cycle=2022))
    assert all(r["reader_version"] == READER_VERSION for r in rows)
    senate = {r["row"]: r["cells"] for r in rows if r["sheet"] == SENATE_2022}
    house = {r["row"]: r["cells"] for r in rows if r["sheet"] == "8. US House Results by State"}
    assert senate[3]["P"]["value"] == "942154"  # Alabama; independently checked printed page 19.
    assert senate[20]["AC"]["value"] == "0"  # Alaska elimination is an explicit zero.
    assert any(r.get("D", {}).get("value") == "S-Unexpired Term" for r in senate.values())
    assert any(r.get("T", {}).get("value") == "3320561" for r in senate.values())
    assert any(r.get("L", {}).get("value") == "Unopposed" for r in senate.values())
    assert any(r.get("L", {}).get("value") is None for r in senate.values())
    assert len(senate) == 658  # Fixed source fixture membership, not a future publication count.
    assert house[2]["P"]["value"] == "128553"
    assert house[2]["AC"]["value"] == "137263"


def test_real_official_2024_presidential_workbook_reads_literal_electoral_and_popular_cells():
    body = FIXTURE_2024_PRES.read_bytes()
    rows = list(workbook_rows(body, sha256=_sha(body), cycle=2024))
    by_row = {r["row"]: r["cells"] for r in rows if r["sheet"] == "OFFICIAL 2024 PRES GE RESULTS"}
    assert by_row[21]["A"]["value"] == "ME"
    assert (by_row[21]["C"]["value"], by_row[21]["D"]["value"]) == ("1", "3")
    assert by_row[29]["A"]["value"] == "NE"
    assert (by_row[29]["C"]["value"], by_row[29]["D"]["value"]) == ("4", "1")
    assert by_row[30]["AC"]["value"] == "19625"  # NV None of These Candidates.
    assert by_row[53]["A"]["value"] == "Total:"
    assert (by_row[53]["B"]["value"], by_row[53]["C"]["value"], by_row[53]["D"]["value"]) == ("538", "312", "226")
    assert by_row[53]["AE"]["value"] == "155238302"


@pytest.mark.parametrize("cycle", [2016, 2018, 2020, 2022, 2024])
def test_all_reviewed_editions_validate_and_yield_literal_rows(cycle):
    body = _valid_edition_xlsx(cycle)
    rows = list(workbook_rows(body, sha256=_sha(body), cycle=cycle))
    assert rows
    assert {r["cycle"] for r in rows} == {cycle}
    assert {r["reader_version"] for r in rows} == {READER_VERSION}


def test_2024_congressional_ballot_roster_refuses_closed():
    """The FEC 2024 Congressional ballot-candidate roster has no votes and must refuse."""
    roster = _mini_xlsx(
        {
            "AL General Ballot 2024": {
                "A1": "STATE ABBREVIATION",
                "B1": "STATE",
                "C1": "DISTRICT",
                "D1": "FEC ID#",
                "H1": "CANDIDATE NAME",
                "I1": "PARTY",
                "A3": "AL",
                "C3": "01",
                "D3": "H4AL01255",
                "H3": "Holmes, Tom",
                "I3": "DEM",
            },
            "CA SEN Spec Gen Ballot 2024": {
                "A1": "STATE ABBREVIATION",
                "C1": "DISTRICT",
                "D1": "FEC ID#",
                "H1": "CANDIDATE NAME",
                "A3": "CA",
                "C3": "S-Unexpired Term",
                "D3": "S4CA00555",
                "H3": "Schiff, Adam B.",
            },
        }
    )
    with pytest.raises(ValueError, match="ballot roster"):
        list(workbook_rows(roster, sha256=_sha(roster), cycle=2024))


def test_changed_bytes_stripped_sheets_and_unreviewed_editions_refuse():
    body = FIXTURE_2024_PRES.read_bytes()
    with pytest.raises(ValueError, match="digest"):
        list(workbook_rows(body + b"changed", sha256=_sha(body), cycle=2024))
    with pytest.raises(ValueError, match="unreviewed"):
        list(workbook_rows(body, sha256=_sha(body), cycle=2026))
    with pytest.raises(ValueError, match="unreviewed"):
        list(workbook_rows(body, sha256=_sha(body), cycle=2014))
    # Stripping the 2022 House sheet refuses closed before yielding any rows.
    stripped_2022 = FIXTURE_2022_SENATE_ONLY.read_bytes()
    with pytest.raises(ValueError, match="house result columns changed"):
        list(workbook_rows(stripped_2022, sha256=_sha(stripped_2022), cycle=2022))
    # Passing a 2022 workbook as cycle=2020 refuses on title mismatch.
    complete_2022 = _with_2022_house_headers(stripped_2022)
    with pytest.raises(ValueError, match="ballot roster or unreviewed layout"):
        list(workbook_rows(complete_2022, sha256=_sha(complete_2022), cycle=2020))
