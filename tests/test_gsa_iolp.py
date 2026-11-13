"""GSA snapshot selection and source-risk controls; fixtures are bounded synthetic OOXML, not originals."""

import json
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile

import httpx
import pytest

from spicy_docs.sources.gsa_iolp import HEADERS, acquire_snapshot, official_url, read_inventory, select_snapshot
from spicy_docs.sources.scorecards.workbooks import column
from spicy_docs.transport.credentials import CredentialRefusedError
from spicy_docs.transport.download import HttpRefusal

BASE = "https://inventory.data.gov/dataset/9a9e946e-124e-46f5-a934-e458a6c1c2b2/resource/test/download/"
CATALOG = "https://catalog.data.gov/harvest_record/1234/raw"


def metadata():
    return {
        "identifier": "GSA-4495",
        "publisher": {"name": "General Services Administration"},
        "modified": "2026-11-06T15:49:19.926Z",
        "unknown": {"kept": None},
        "distribution": [
            {
                "downloadURL": BASE + f"2026-11-6-iolp-{kind}.xlsx",
                "mediaType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            }
            for kind in HEADERS
        ],
    }


def workbook(kind="buildings", *, records=None, headers=None, formula=False):
    headers = list(HEADERS[kind]) if headers is None else headers
    records = (
        records
        if records is not None
        else [
            {
                "Location Code": "CT0001",
                "Lease Number": "LCT00001",
                "Zip Code": "00123-4567",
                "Owned or Leased": "OWNED",
                "Federal Leased Code": "L",
                "Installation Name": "",
                "Building Rentable Square Feet": "0",
                "Available Square Feet": None,
            }
        ]
    )
    rows = []
    for number, fields in enumerate([dict(zip(headers, headers, strict=True)), *records], 1):
        cells = []
        for index, header in enumerate(headers, 1):
            if header not in fields:
                continue
            coordinate = f"{column(index)}{number}"
            value = fields[header]
            if value is None:
                cells.append(f'<c r="{coordinate}"/>')
            elif formula and number > 1 and index == 1:
                cells.append(f'<c r="{coordinate}"><f>1+1</f><v>2</v></c>')
            else:
                cells.append(f'<c r="{coordinate}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        rows.append(f'<row r="{number}">' + "".join(cells) + "</row>")
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{ns}" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="s"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="s" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{ns}"><sheetData>' + "".join(rows) + "</sheetData></worksheet>",
        )
    return buffer.getvalue()


def test_complete_pair_and_unknown_metadata_survive():
    observed = select_snapshot(json.dumps(metadata()).encode(), "2026-11-06")
    assert set(observed["distributions"]) == {"buildings", "leases"}
    assert observed["catalog"]["unknown"] == {"kept": None}
    changed = metadata()
    changed["distribution"].pop()
    with pytest.raises(ValueError, match="complete buildings/leases pair"):
        select_snapshot(json.dumps(changed).encode(), "2026-11-06")
    with pytest.raises(ValueError):
        select_snapshot(json.dumps(metadata()).encode(), "2026-11-07")


def test_literal_keys_units_null_empty_absent_and_unknown_column():
    fields = {
        "Location Code": "CT0001",
        "Zip Code": "00123-4567",
        "Installation Name": "",
        "Available Square Feet": None,
        "Building Rentable Square Feet": "0",
        "New Column": "unknown",
    }
    inventory = read_inventory(workbook(headers=[*HEADERS["buildings"], "New Column"], records=[fields]), "buildings")
    row = inventory.rows[0]
    assert row["native_id"] == "CT0001" and row["row_number"] == 2
    assert row["fields"]["Zip Code"] == "00123-4567"
    assert row["fields"]["Building Rentable Square Feet"] == "0"
    assert row["fields"]["Available Square Feet"] is None and "Available Square Feet" in row["cells"]
    assert row["fields"]["City"] is None and "City" not in row["cells"]
    assert row["fields"]["Installation Name"] == ""
    assert row["fields"]["New Column"] == "unknown"
    assert row["cells"]["Location Code"]["coordinate"] == "A2"


@pytest.mark.parametrize("change", ["missing_header", "duplicate_header", "missing_key", "duplicate_key", "formula"])
def test_schema_or_identity_ambiguity_refuses_whole_workbook(change):
    kwargs = {}
    if change == "missing_header":
        kwargs["headers"] = list(HEADERS["buildings"])[1:]
    elif change == "duplicate_header":
        kwargs["headers"] = [*HEADERS["buildings"], "Location Code"]
    elif change == "missing_key":
        kwargs["records"] = [{"Location Code": None}]
    elif change == "duplicate_key":
        kwargs["records"] = [{"Location Code": "CT0001"}] * 2
    else:
        kwargs["formula"] = True
    with pytest.raises(ValueError):
        read_inventory(workbook(**kwargs), "buildings")


def test_header_only_is_observed_empty_and_truncated_zip_refuses():
    assert read_inventory(workbook(records=[]), "buildings").rows == ()
    with pytest.raises(ValueError):
        read_inventory(workbook()[:-20], "buildings")


def test_bounded_acquisition_uses_selected_pair_and_stops_at_access_refusal():
    requested = []

    def response(request):
        requested.append(str(request.url))
        if str(request.url) == CATALOG:
            return httpx.Response(200, json=metadata())
        return httpx.Response(200, content=workbook("leases" if "leases" in request.url.path else "buildings"))

    scope, catalog, captures = acquire_snapshot(CATALOG, "2026-11-06", transport=httpx.MockTransport(response))
    assert len(requested) == 3 and set(captures) == set(HEADERS)
    assert json.loads(catalog.body) == scope["catalog"]
    requested.clear()

    def refused(request):
        requested.append(str(request.url))
        return httpx.Response(200, json=metadata()) if str(request.url) == CATALOG else httpx.Response(403)

    with pytest.raises((HttpRefusal, CredentialRefusedError)):
        acquire_snapshot(CATALOG, "2026-11-06", transport=httpx.MockTransport(refused))
    assert len(requested) == 2


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/a.xlsx",
        "http://inventory.data.gov/a.xlsx",
        "https://inventory.data.gov@evil.example/a.xlsx",
    ],
)
def test_unrelated_or_credentialed_hosts_refuse(url):
    with pytest.raises(ValueError):
        official_url(url)
