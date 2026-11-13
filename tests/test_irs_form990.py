"""Bounded IRS selection, XML identity and source-change controls."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from spicy_docs.sources import irs_form990 as m

OID = "202300019349300001"
ROW = {
    "RETURN_ID": "001",
    "FILING_TYPE": "EFILE",
    "EIN": "012345678",
    "TAX_PERIOD": "202112",
    "SUB_DATE": "01/01/2023",
    "TAXPAYER_NAME": "Example",
    "RETURN_TYPE": "990",
    "DLN": "0012",
    "OBJECT_ID": OID,
}
XML = b"""<Return xmlns="http://www.irs.gov/efile" returnVersion="2021v4.2"><ReturnHeader><Filer><EIN>012345678</EIN></Filer><ReturnTypeCd>990</ReturnTypeCd><TaxPeriodEndDt>2021-12-31</TaxPeriodEndDt></ReturnHeader><ReturnData><IRS990><CYTotalRevenueAmt>00100</CYTotalRevenueAmt><Form990PartVIISectionAGrp><PersonNm>A</PersonNm></Form990PartVIISectionAGrp><Form990PartVIISectionAGrp><PersonNm>A</PersonNm></Form990PartVIISectionAGrp><Unknown/></IRS990></ReturnData></Return>"""


def index(rows):
    import csv
    from io import StringIO

    out = StringIO()
    w = csv.DictWriter(out, ROW.keys())
    w.writeheader()
    w.writerows(rows)
    return BytesIO(out.getvalue().encode())


def filing():
    return m.read_index(index([ROW]), submission_year=2023, object_ids=[OID])[0]


def test_index_and_xml_preserve_identity_repetitions_unknown_and_empty():
    f = filing()
    assert f["submission_year"] == 2023 and f["native_index"] == ROW
    r = m.parse_return(XML, filing=f, locator={"member_name": OID + "_public.xml"})
    form = m.child(m.child(r["native_xml"], "ReturnData"), "IRS990")
    assert form["children"][0]["text"] == "00100"
    assert form["children"][1]["source_xpath"] != form["children"][2]["source_xpath"]
    assert form["children"][-1]["text"] is None
    assert r["source_locator"]["member_sha256"].startswith("sha256:")


@pytest.mark.parametrize("rows", [[], [ROW, ROW]])
def test_index_missing_or_duplicate_selected_identity_refuses(rows):
    with pytest.raises(m.IRS990Error):
        m.read_index(index(rows), submission_year=2023, object_ids=[OID])


@pytest.mark.parametrize(
    "before,after",
    [
        (b"012345678", b"012345679"),
        (b"2021-12-31", b"2022-12-31"),
        (b"<ReturnTypeCd>990</ReturnTypeCd>", b"<ReturnTypeCd>990EZ</ReturnTypeCd>"),
        (b"http://www.irs.gov/efile", b"urn:wrong"),
        (b"returnVersion=", b"other="),
    ],
)
def test_xml_identity_change_refuses(before, after):
    with pytest.raises(m.IRS990Error):
        m.parse_return(XML.replace(before, after), filing=filing(), locator={})


def test_xml_entities_and_truncation_refuse():
    for body in [XML[:-10], b'<!DOCTYPE Return [<!ENTITY x "bad">]>' + XML]:
        with pytest.raises(m.IRS990Error):
            m.parse_return(body, filing=filing(), locator={})


def test_archive_selected_member_and_duplicate_refusal():
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        archive.writestr("folder/" + OID + "_public.xml", XML)
        archive.writestr("unselected.xml", "not xml")
    out.seek(0)
    records = m.read_selected_returns(out, filings=[filing()], archive_sha256="sha256:" + "a" * 64)
    assert records[0]["source_locator"]["member_name"].startswith("folder/")
    with ZipFile(out, "a") as archive:
        archive.writestr("other/" + OID + "_public.xml", XML)
    out.seek(0)
    with pytest.raises(m.IRS990Error, match="ambiguous"):
        m.read_selected_returns(out, filings=[filing()], archive_sha256="sha256:" + "a" * 64)


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.test/2023/index_2023.csv",
        m.BASE_URL + "2023/index_2024.csv",
        m.BASE_URL + "2023/202300019349300001_public.xml",
    ],
)
def test_unsupported_acquisition_url_refuses(url):
    with pytest.raises(m.IRS990Error):
        m.validate_url(url)


def test_retained_official_ruth_asawa_member():
    import hashlib
    import json
    from pathlib import Path

    root = Path(__file__).parent / "fixtures" / "irs_form990"
    body = (root / "202330199349301313_public.xml").read_bytes()
    metadata = json.loads((root / "202330199349301313.json").read_text())
    assert hashlib.sha256(body).hexdigest() == metadata["member_sha256"]
    r = m.parse_return(body, filing=metadata["filing"], locator=metadata["locator"])
    data = m.child(r["native_xml"], "ReturnData")
    form = m.child(data, "IRS990")
    assert r["return_version"] == "2021v4.2"
    assert (
        m.text_at(form, "CYTotalRevenueAmt") == m.text_at(form, "TotalRevenueGrp", "TotalRevenueColumnAmt") == "42610"
    )
    assert m.text_at(form, "CYTotalExpensesAmt") == m.text_at(form, "TotalFunctionalExpensesGrp", "TotalAmt") == "30070"
    grant = m.child(m.child(data, "IRS990ScheduleI"), "RecipientTable")
    assert m.text_at(grant, "RecipientEIN") == "942566798"
    assert m.text_at(grant, "CashGrantAmt") == "20000"


def test_declared_document_count_and_invalid_calendar_refuse():
    for body in [
        XML.replace(b"<ReturnData>", b'<ReturnData documentCnt="2">'),
        XML.replace(b"2021-12-31", b"2021-12-99"),
    ]:
        with pytest.raises(m.IRS990Error):
            m.parse_return(body, filing=filing(), locator={})
