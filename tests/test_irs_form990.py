"""Bounded IRS selection, streaming index/archive parsing, XML identity, and source-change controls."""

import csv
import hashlib
import json
import struct
import zlib
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import inflate64
import pytest

from spicy_docs.sources import irs_form990 as m

OID = "202300019349300001"
OID2 = "202300019349300002"
OID3 = "202300019349300003"
OID4 = "202300019349300004"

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


def index(rows, fieldnames=None):
    out = StringIO()
    cols = list(fieldnames) if fieldnames is not None else list(ROW.keys())
    w = csv.DictWriter(out, cols)
    w.writeheader()
    w.writerows(rows)
    return BytesIO(out.getvalue().encode())


def filing(row=None, *, submission_year=2023):
    target = ROW if row is None else row
    return m.read_index(index([target]), submission_year=submission_year, object_ids=[target["OBJECT_ID"]])[0]


def make_return_xml(
    *,
    return_version="2021v4.2",
    ein="012345678",
    return_type="990",
    tax_period_end="2021-12-31",
    tax_period_begin="2021-01-01",
    tax_year="2021",
    document_cnt=' documentCnt="1"',
    body_xml=None,
    extra_docs="",
    filer_extra="",
):
    form_tag = m.FORM_NODES[return_type]
    if body_xml is None:
        if return_type == "990":
            body_xml = (
                "<CYTotalRevenueAmt>500</CYTotalRevenueAmt>"
                "<CYTotalExpensesAmt>400</CYTotalExpensesAmt>"
                "<CYGrantsAndSimilarPaidAmt>100</CYGrantsAndSimilarPaidAmt>"
                "<TotalRevenueGrp><TotalRevenueColumnAmt>500</TotalRevenueColumnAmt></TotalRevenueGrp>"
                "<TotalFunctionalExpensesGrp><TotalAmt>400</TotalAmt></TotalFunctionalExpensesGrp>"
            )
        else:
            body_xml = "<Dummy/>"
    return (
        f'<?xml version="1.0" encoding="utf-8"?>\n'
        f'<Return xmlns="{m.NAMESPACE}" returnVersion="{return_version}">\n'
        f"  <ReturnHeader>\n"
        f"    <TaxPeriodEndDt>{tax_period_end}</TaxPeriodEndDt>\n"
        f"    <ReturnTypeCd>{return_type}</ReturnTypeCd>\n"
        f"    <TaxPeriodBeginDt>{tax_period_begin}</TaxPeriodBeginDt>\n"
        f"    <Filer><EIN>{ein}</EIN>{filer_extra}</Filer>\n"
        f"    <TaxYr>{tax_year}</TaxYr>\n"
        f"  </ReturnHeader>\n"
        f"  <ReturnData{document_cnt}>\n"
        f"    <{form_tag}>{body_xml}</{form_tag}>\n"
        f"    {extra_docs}\n"
        f"  </ReturnData>\n"
        f"</Return>\n"
    ).encode()


# --- Legacy backward-compatible API tests ---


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
    with pytest.raises(m.IRS990Error):
        m.scan_form990_return(XML.replace(before, after), filing=filing(), locator={})


def test_xml_entities_and_truncation_refuse():
    for body in [XML[:-10], b'<!DOCTYPE Return [<!ENTITY x "bad">]>' + XML]:
        with pytest.raises(m.IRS990Error):
            m.parse_return(body, filing=filing(), locator={})
        with pytest.raises(m.IRS990Error):
            m.scan_form990_return(body, filing=filing(), locator={})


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


def test_declared_document_count_and_invalid_calendar_refuse():
    for body in [
        XML.replace(b"<ReturnData>", b'<ReturnData documentCnt="2">'),
        XML.replace(b"2021-12-31", b"2021-12-99"),
    ]:
        with pytest.raises(m.IRS990Error):
            m.parse_return(body, filing=filing(), locator={})


# --- URL validation & downloads-page parsing ---


@pytest.mark.parametrize(
    "url",
    [
        m.BASE_URL + "2023/index_2023.csv",
        m.BASE_URL + "2023/2023_TEOS_XML_01A.zip",
        m.BASE_URL + "2025/2025_TEOS_XML_11D.zip",
        m.BASE_URL + "2020/2020_TEOS_XML_CT1.zip",
        m.BASE_URL + "2019/2019_TEOS_XML_CT12.zip",
        m.BASE_URL + "2019/download990xml_2019_1.zip",
        m.BASE_URL + "2019/download990xml_2019_10.zip",
        m.BASE_URL + "2020/download990xml_2020_8.zip",
    ],
)
def test_official_acquisition_urls_accepted(url):
    assert m.validate_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.test/pub/epostcard/990/xml/2023/index_2023.csv",
        "http://apps.irs.gov/pub/epostcard/990/xml/2023/index_2023.csv",
        m.BASE_URL + "2023/index_2024.csv",
        m.BASE_URL + "2020/2019_TEOS_XML_CT1.zip",
        m.BASE_URL + "2019/download990xml_2020_1.zip",
        m.BASE_URL + "2023/../2024/index_2024.csv",
        m.BASE_URL + "2023/index_2023.csv?foo=bar",
        m.BASE_URL + "2023/202300019349300001_public.xml",
        "https://apps.irs.gov/pub/epostcard/data-download-epostcard.zip",
        "",
        None,
    ],
)
def test_unsupported_acquisition_url_refuses(url):
    with pytest.raises(m.IRS990Error):
        m.validate_url(url)


def test_parse_downloads_page_extracts_verified_official_descriptors():
    html = b"""<!doctype html><html><body>
      <a href="/about-irs">About IRS</a>
      <a href="https://apps.irs.gov/pub/epostcard/data-download-epostcard.zip">990-N bulk</a>
      <a href="http://apps.irs.gov/pub/epostcard/990/xml/2023/index_2023.csv">Insecure</a>
      <a href="https://apps.irs.gov/pub/epostcard/990/xml/2023/index_2024.csv">Mismatched year</a>
      <a href="https://apps.irs.gov/pub/epostcard/990/xml/2019/index_2019.csv">2019 index</a>
      <a href="https://apps.irs.gov/pub/epostcard/990/xml/2019/download990xml_2019_1.zip">2019 zip 1</a>
      <a href="https://apps.irs.gov/pub/epostcard/990/xml/2020/2020_TEOS_XML_CT1.zip">2020 CT1</a>
      <a href="https://apps.irs.gov/pub/epostcard/990/xml/2025/2025_TEOS_XML_11D.zip">2025 Nov D</a>
      <a href="https://apps.irs.gov/pub/epostcard/990/xml/2025/2025_TEOS_XML_11D.zip">Duplicate</a>
    </body></html>"""
    links = m.parse_downloads_page(html)
    assert links == [
        (2019, "index", m.BASE_URL + "2019/index_2019.csv"),
        (2019, "archive", m.BASE_URL + "2019/download990xml_2019_1.zip"),
        (2020, "archive", m.BASE_URL + "2020/2020_TEOS_XML_CT1.zip"),
        (2025, "archive", m.BASE_URL + "2025/2025_TEOS_XML_11D.zip"),
    ]
    assert links[0].year == 2019 and links[0].kind == "index"


def test_parse_downloads_page_refuses_empty_malformed_or_challenge_html():
    for payload in [b"", b"\xff\xfe", b"<html><body>Access Denied</body></html>"]:
        with pytest.raises(m.IRS990Error):
            m.parse_downloads_page(payload)


# --- Streaming index & compact index map ---


def test_iter_index_rows_and_load_index_map_preserve_columns_and_validate():
    row_ez = {**ROW, "OBJECT_ID": OID2, "RETURN_TYPE": "990EZ", "EIN": "987654321", "TAXPAYER_NAME": "A\x00B"}
    row_t = {**ROW, "OBJECT_ID": OID3, "RETURN_TYPE": "990T", "EIN": "111222333"}
    extra_cols = list(ROW.keys()) + ["EXTRA_COL"]
    rows_in = [{**r, "EXTRA_COL": "keep"} for r in [ROW, row_ez, row_t]]
    csv_bytes = index(rows_in, fieldnames=extra_cols).getvalue()

    streamed = list(m.iter_index_rows(BytesIO(b"\xef\xbb\xbf" + csv_bytes), submission_year=2023))
    assert [r["index_row"] for r in streamed] == [1, 2, 3]
    assert streamed[1]["native_index"]["TAXPAYER_NAME"] == "A\x00B"
    assert streamed[2]["native_index"]["EXTRA_COL"] == "keep"

    idx_map = m.load_index_map(BytesIO(csv_bytes), submission_year=2023)
    assert len(idx_map) == 3
    assert idx_map.total_rows == 3
    assert idx_map.duplicate_identical_rows == 0
    assert idx_map.return_type(OID) == "990"
    assert idx_map.return_type(OID2) == "990EZ"
    assert idx_map.return_type(OID3) == "990T"
    assert idx_map.return_type(OID4) is None
    assert idx_map[OID2] == streamed[1]
    assert idx_map[OID3] == streamed[2]


def test_load_index_map_duplicates_and_malformed_fields():
    # Identical duplicate row allowed by default, refused when allow_duplicate_identical=False
    dup_bytes = index([ROW, ROW]).getvalue()
    idx_map = m.load_index_map(BytesIO(dup_bytes), submission_year=2023)
    assert len(idx_map) == 1 and idx_map.total_rows == 2 and idx_map.duplicate_identical_rows == 1
    with pytest.raises(m.IRS990Error, match="duplicate"):
        m.load_index_map(BytesIO(dup_bytes), submission_year=2023, allow_duplicate_identical=False)

    # Conflicting duplicate OID always refuses
    conflict = {**ROW, "EIN": "999999999"}
    with pytest.raises(m.IRS990Error, match="duplicate"):
        m.load_index_map(index([ROW, conflict]), submission_year=2023)

    # Malformed OID / EIN / TAX_PERIOD refuse
    for bad in [{**ROW, "OBJECT_ID": "123"}, {**ROW, "EIN": "1234"}, {**ROW, "TAX_PERIOD": "2021"}]:
        with pytest.raises(m.IRS990Error):
            list(m.iter_index_rows(index([bad]), submission_year=2023))
        with pytest.raises(m.IRS990Error):
            m.load_index_map(index([bad]), submission_year=2023)


# --- Ruth Asawa exact parity test ---


def test_retained_official_ruth_asawa_member_and_streaming_parity():
    root = Path(__file__).parent / "fixtures" / "irs_form990"
    body = (root / "202330199349301313_public.xml").read_bytes()
    metadata = json.loads((root / "202330199349301313.json").read_text())
    assert hashlib.sha256(body).hexdigest() == metadata["member_sha256"]

    legacy = m.parse_return(body, filing=metadata["filing"], locator=metadata["locator"])
    streamed = m.scan_form990_return(body, filing=metadata["filing"], locator=metadata["locator"])

    data = m.child(legacy["native_xml"], "ReturnData")
    form = m.child(data, "IRS990")
    sched_i = m.child(data, "IRS990ScheduleI")
    ns = f"{{{m.NAMESPACE}}}"
    legacy_officers = [node for node in form["children"] if node["tag"] == ns + "Form990PartVIISectionAGrp"]
    legacy_grants = [node for node in sched_i["children"] if node["tag"] == ns + "RecipientTable"]

    assert legacy["return_version"] == streamed["return_version"] == "2021v4.2"
    assert legacy["source_locator"] == streamed["source_locator"]
    assert streamed["document_cnt_status"] == "matched"
    assert streamed["document_cnt_declared"] == 6 == streamed["document_cnt_observed"]
    assert streamed["header"] == {
        "EIN": "943231120",
        "ReturnTypeCd": "990",
        "TaxYr": "2021",
        "TaxPeriodBeginDt": "2021-10-01",
        "TaxPeriodEndDt": "2022-09-30",
    }
    assert (
        m.text_at(form, "CYTotalRevenueAmt")
        == m.text_at(form, "TotalRevenueGrp", "TotalRevenueColumnAmt")
        == streamed["form_fields"]["CYTotalRevenueAmt"]
        == streamed["form_fields"]["TotalRevenueGrp/TotalRevenueColumnAmt"]
        == "42610"
    )
    assert (
        m.text_at(form, "CYTotalExpensesAmt")
        == m.text_at(form, "TotalFunctionalExpensesGrp", "TotalAmt")
        == streamed["form_fields"]["CYTotalExpensesAmt"]
        == streamed["form_fields"]["TotalFunctionalExpensesGrp/TotalAmt"]
        == "30070"
    )
    assert streamed["form_fields"]["CYGrantsAndSimilarPaidAmt"] == "28000"
    assert "AmendedReturnInd" not in streamed["form_fields"]

    # Exact byte-for-byte parity on every Part VII and Schedule I _node dict (including XPaths, text, tail, children)
    assert streamed["part_vii_entries"] == legacy_officers
    assert streamed["schedule_i_present"] is True
    assert streamed["schedule_i_grants"] == legacy_grants
    grant = streamed["schedule_i_grants"][0]
    assert m.text_at(grant, "RecipientEIN") == "942566798"
    assert m.text_at(grant, "CashGrantAmt") == "20000"


# --- scan_form990_return: 990T, documentCnt, BusinessName, AmendedReturnInd, singletons, multi-version ---


def test_form_990t_recognized_and_conflicting_main_forms_refused():
    row_t = {**ROW, "RETURN_TYPE": "990T"}
    body_t = make_return_xml(return_type="990T", return_version="2021v4.3")
    rec = m.scan_form990_return(body_t, filing=filing(row_t), locator={})
    assert rec["return_type"] == "990T" and rec["return_version"] == "2021v4.3"
    assert rec["part_vii_entries"] == [] and rec["schedule_i_present"] is False
    legacy_t = m.parse_return(body_t, filing=filing(row_t), locator={})
    assert legacy_t["return_version"] == "2021v4.3"

    # Conflicting main return forms refuse
    conflict_body = make_return_xml(return_type="990", document_cnt=' documentCnt="2"', extra_docs="<IRS990T/>")
    with pytest.raises(m.IRS990Error, match="conflicting"):
        m.scan_form990_return(conflict_body, filing=filing(), locator={})


def test_scan_document_cnt_statuses_and_refusals():
    matched = m.scan_form990_return(make_return_xml(document_cnt=' documentCnt="1"'), filing=filing(), locator={})
    assert matched["document_cnt_status"] == "matched"
    assert matched["document_cnt_declared"] == 1 and matched["document_cnt_observed"] == 1

    redacted = m.scan_form990_return(make_return_xml(document_cnt=' documentCnt="3"'), filing=filing(), locator={})
    assert redacted["document_cnt_status"] == "redacted_fewer"
    assert redacted["document_cnt_declared"] == 3 and redacted["document_cnt_observed"] == 1

    absent = m.scan_form990_return(make_return_xml(document_cnt=""), filing=filing(), locator={})
    assert absent["document_cnt_status"] == "absent"
    assert absent["document_cnt_declared"] is None and absent["document_cnt_observed"] == 1

    # Refuses observed > declared and non-digit documentCnt
    for bad_attr in [' documentCnt="0"', ' documentCnt="two"', ' documentCnt="-1"']:
        with pytest.raises(m.IRS990Error):
            m.scan_form990_return(make_return_xml(document_cnt=bad_attr), filing=filing(), locator={})


def test_scan_part_vii_business_name_amended_and_empty_vs_absent():
    body = make_return_xml(
        body_xml=(
            "<AmendedReturnInd>X</AmendedReturnInd>"
            "<CYTotalRevenueAmt>177663</CYTotalRevenueAmt>"
            "<CYTotalExpensesAmt/>"
            "<Form990PartVIISectionAGrp>"
            "<PersonNm>DAN HEWKIN</PersonNm><TitleTxt>CO-TRUSTEE</TitleTxt>"
            "<ReportableCompFromOrgAmt>0</ReportableCompFromOrgAmt>"
            "</Form990PartVIISectionAGrp>"
            "<Form990PartVIISectionAGrp>"
            "<BusinessName>"
            "<BusinessNameLine1Txt>COMMERCE TRUST &amp; CO</BusinessNameLine1Txt>"
            "<BusinessNameLine2Txt>INSTITUTIONAL DEPT</BusinessNameLine2Txt>"
            "</BusinessName>"
            "<TitleTxt>CO-TRUSTEE</TitleTxt>"
            "<InstitutionalTrusteeInd>X</InstitutionalTrusteeInd>"
            "<ReportableCompFromOrgAmt>29862</ReportableCompFromOrgAmt>"
            "</Form990PartVIISectionAGrp>"
        )
    )
    streamed = m.scan_form990_return(body, filing=filing(), locator={})
    legacy = m.parse_return(body, filing=filing(), locator={})

    assert streamed["form_fields"]["AmendedReturnInd"] == "X"
    assert streamed["form_fields"]["CYTotalRevenueAmt"] == "177663"
    assert "CYTotalExpensesAmt" in streamed["form_fields"] and streamed["form_fields"]["CYTotalExpensesAmt"] is None
    assert "CYGrantsAndSimilarPaidAmt" not in streamed["form_fields"]
    assert len(streamed["part_vii_entries"]) == 2
    corp = streamed["part_vii_entries"][1]
    assert m.text_at(corp, "PersonNm") is None
    assert m.text_at(corp, "BusinessName", "BusinessNameLine1Txt") == "COMMERCE TRUST & CO"
    assert m.text_at(corp, "BusinessName", "BusinessNameLine2Txt") == "INSTITUTIONAL DEPT"
    assert m.text_at(corp, "ReportableCompFromOrgAmt") == "29862"

    # Parity with legacy DOM
    legacy_form = m.child(m.child(legacy["native_xml"], "ReturnData"), "IRS990")
    ns = f"{{{m.NAMESPACE}}}"
    assert streamed["part_vii_entries"] == [
        c for c in legacy_form["children"] if c["tag"] == ns + "Form990PartVIISectionAGrp"
    ]


@pytest.mark.parametrize(
    "bad_xml",
    [
        make_return_xml(body_xml="<CYTotalRevenueAmt>1</CYTotalRevenueAmt><CYTotalRevenueAmt>2</CYTotalRevenueAmt>"),
        make_return_xml(
            body_xml=(
                "<TotalRevenueGrp><TotalRevenueColumnAmt>1</TotalRevenueColumnAmt></TotalRevenueGrp>"
                "<TotalRevenueGrp><TotalRevenueColumnAmt>2</TotalRevenueColumnAmt></TotalRevenueGrp>"
            )
        ),
        make_return_xml(
            body_xml=(
                "<TotalRevenueGrp>"
                "<TotalRevenueColumnAmt>1</TotalRevenueColumnAmt>"
                "<TotalRevenueColumnAmt>2</TotalRevenueColumnAmt>"
                "</TotalRevenueGrp>"
            )
        ),
        make_return_xml(
            document_cnt=' documentCnt="3"',
            extra_docs="<IRS990ScheduleI/><IRS990ScheduleI/>",
        ),
        make_return_xml(tax_period_end="2021-12-99"),
    ],
)
def test_scan_refuses_repeated_singletons_and_invalid_calendar_dates(bad_xml):
    with pytest.raises(m.IRS990Error):
        m.scan_form990_return(bad_xml, filing=filing(), locator={})


@pytest.mark.parametrize(
    "version",
    [
        "2020v4.0",
        "2020v4.1",
        "2021v4.1",
        "2021v4.2",
        "2022v4.1",
        "2022v5.0",
        "2023v5.0",
        "2023v6.0",
        "2024v5.0",
        "2024v5.5",
        "2025v4.0",
    ],
)
def test_scan_multi_version_parity(version):
    body = make_return_xml(
        return_version=version,
        document_cnt=' documentCnt="2"',
        body_xml=(
            "<CYTotalRevenueAmt>1000</CYTotalRevenueAmt>"
            "<CYTotalExpensesAmt>900</CYTotalExpensesAmt>"
            "<CYGrantsAndSimilarPaidAmt>250</CYGrantsAndSimilarPaidAmt>"
            "<Form990PartVIISectionAGrp>"
            "<PersonNm>JANE DOE</PersonNm><TitleTxt>DIRECTOR</TitleTxt>"
            "<ReportableCompFromOrgAmt>0</ReportableCompFromOrgAmt>"
            "</Form990PartVIISectionAGrp>"
            "<TotalRevenueGrp><TotalRevenueColumnAmt>1000</TotalRevenueColumnAmt></TotalRevenueGrp>"
            "<TotalFunctionalExpensesGrp><TotalAmt>900</TotalAmt></TotalFunctionalExpensesGrp>"
        ),
        extra_docs=(
            "<IRS990ScheduleI>"
            "<RecipientTable>"
            "<RecipientBusinessName><BusinessNameLine1Txt>GRANTEE INC</BusinessNameLine1Txt></RecipientBusinessName>"
            "<RecipientEIN>123456789</RecipientEIN>"
            "<CashGrantAmt>250</CashGrantAmt>"
            "</RecipientTable>"
            "</IRS990ScheduleI>"
        ),
    )
    streamed = m.scan_form990_return(body, filing=filing(), locator={"member_name": OID + "_public.xml"})
    legacy = m.parse_return(body, filing=filing(), locator={"member_name": OID + "_public.xml"})
    data = m.child(legacy["native_xml"], "ReturnData")
    form = m.child(data, "IRS990")
    si = m.child(data, "IRS990ScheduleI")
    ns = f"{{{m.NAMESPACE}}}"
    assert streamed["return_version"] == version
    assert streamed["part_vii_entries"] == [c for c in form["children"] if c["tag"] == ns + "Form990PartVIISectionAGrp"]
    assert streamed["schedule_i_grants"] == [c for c in si["children"] if c["tag"] == ns + "RecipientTable"]


# --- Streaming archive reader: fast-skipping, disposition accounting, anomalies ---


@pytest.mark.parametrize("submission_year", [2019, 2020])
def test_legacy_990o_index_matches_both_xml_readers(submission_year):
    row = {**ROW, "RETURN_TYPE": "990O", "TAX_PERIOD": "201812"}
    selected = filing(row, submission_year=submission_year)
    body = make_return_xml(
        return_version="2018v3.1", tax_period_begin="2018-01-01", tax_period_end="2018-12-31", tax_year="2018"
    )

    scanned = m.scan_form990_return(body, filing=selected, locator={})
    parsed = m.parse_return(body, filing=selected, locator={})

    assert scanned["return_type"] == scanned["header"]["ReturnTypeCd"] == "990"
    assert scanned["form_fields"]["CYTotalRevenueAmt"] == "500"
    assert m.child(m.child(parsed["native_xml"], "ReturnData"), "IRS990") is not None
    assert selected["native_index"] == scanned["native_index"] == parsed["native_index"] == row


@pytest.mark.parametrize("other_type", ["990EZ", "990PF"])
def test_legacy_990o_index_rejects_wrong_xml_header_or_body(other_type):
    selected = filing({**ROW, "RETURN_TYPE": "990O"}, submission_year=2019)
    body = make_return_xml()
    wrong_header = body.replace(
        b"<ReturnTypeCd>990</ReturnTypeCd>", f"<ReturnTypeCd>{other_type}</ReturnTypeCd>".encode()
    )
    wrong_body = body.replace(b"<IRS990>", f"<IRS{other_type}>".encode()).replace(
        b"</IRS990>", f"</IRS{other_type}>".encode()
    )

    for reader in (m.scan_form990_return, m.parse_return):
        with pytest.raises(m.IRS990Error, match="return type or tax period differs from the index"):
            reader(wrong_header, filing=selected, locator={})
        with pytest.raises(m.IRS990Error, match="form body differs from its return type"):
            reader(wrong_body, filing=selected, locator={})


@pytest.fixture(params=["dict", "compact"])
def legacy_archive_index(request):
    rows = [
        {**ROW, "RETURN_TYPE": "990O"},
        {**ROW, "OBJECT_ID": OID2, "RETURN_TYPE": "990EO"},
        {**ROW, "OBJECT_ID": OID3, "RETURN_TYPE": "990PR"},
    ]

    def load(submission_year):
        if request.param == "dict":
            return {row["object_id"]: row for row in m.iter_index_rows(index(rows), submission_year=submission_year)}
        compact = m.load_index_map(index(rows), submission_year=submission_year)
        for row in rows:
            assert compact.return_type(row["OBJECT_ID"]) == row["RETURN_TYPE"]
            assert compact[row["OBJECT_ID"]]["native_index"] == row
        return compact

    return load


@pytest.mark.parametrize("submission_year", [2019, 2020])
def test_stream_legacy_990o_and_fast_skip_other_aliases(submission_year, legacy_archive_index, monkeypatch):
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w", ZIP_DEFLATED) as zf:
        zf.writestr(OID + "_public.xml", make_return_xml())
        zf.writestr(OID2 + "_public.xml", b"NOT XML")
        zf.writestr(OID3 + "_public.xml", b"NOT XML")
    archive_bytes.seek(0)

    read_member = m._read_zip_member

    def read_990_only(archive, entry, *, max_bytes):
        assert entry.filename == OID + "_public.xml"
        return read_member(archive, entry, max_bytes=max_bytes)

    monkeypatch.setattr(m, "_read_zip_member", read_990_only)
    stream = m.iter_archive_returns(
        archive_bytes,
        index_by_oid=legacy_archive_index(submission_year),
        archive_sha256="sha256:" + "b" * 64,
        yield_skipped=True,
    )
    parsed, skipped_ez, skipped_pf = list(stream)

    assert isinstance(parsed, m.IRS990ParsedReturn) and parsed.object_id == OID
    assert parsed.return_type == parsed.record["return_type"] == "990"
    assert parsed.record["native_index"]["RETURN_TYPE"] == "990O"
    assert skipped_ez == m.IRS990SkippedMember(OID2 + "_public.xml", OID2, "990EZ", "excluded_return_type")
    assert skipped_pf == m.IRS990SkippedMember(OID3 + "_public.xml", OID3, "990PF", "excluded_return_type")
    assert stream.disposition.parsed_by_return_type == {"990": 1}
    assert stream.disposition.excluded_by_return_type == {"990EZ": 1, "990PF": 1}
    assert stream.disposition.accounted_entries == stream.disposition.total_entries == 3
    assert stream.disposition.anomalies == 0


@pytest.mark.parametrize("submission_year", [2018, 2021])
def test_stream_legacy_aliases_are_unknown_outside_reviewed_years(submission_year, legacy_archive_index):
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w") as zf:
        zf.writestr(OID + "_public.xml", make_return_xml())
        zf.writestr(OID2 + "_public.xml", make_return_xml(return_type="990EZ"))
        zf.writestr(OID3 + "_public.xml", make_return_xml(return_type="990PF"))
    archive_bytes.seek(0)

    stream = m.iter_archive_returns(
        archive_bytes,
        index_by_oid=legacy_archive_index(submission_year),
        archive_sha256="sha256:" + "b" * 64,
        yield_skipped=True,
    )
    items = list(stream)

    anomalies = [item for item in items if isinstance(item, m.IRS990Anomaly)]
    assert len(anomalies) == len(items)
    assert [(item.object_id, item.reason, item.return_type) for item in anomalies] == [
        (OID, "unknown_return_type", "990O"),
        (OID2, "unknown_return_type", "990EO"),
        (OID3, "unknown_return_type", "990PR"),
    ]
    assert stream.disposition.anomalies_by_reason == {"unknown_return_type": 3}
    assert stream.disposition.accounted_entries == stream.disposition.total_entries == 3


def test_missing_or_non_int_submission_year_preserves_canonical_and_refuses_legacy_aliases():
    assert m.canonical_index_return_type("990", submission_year=None) == "990"
    assert m.canonical_index_return_type("990O", submission_year=None) == "990O"
    non_int_year: Any = 2019.0
    assert m.canonical_index_return_type("990O", submission_year=non_int_year) == "990O"

    xml_990 = make_return_xml()
    canonical_filing = {
        "object_id": OID,
        "index_row": 1,
        "native_index": {**ROW, "OBJECT_ID": OID, "RETURN_TYPE": "990"},
    }
    scanned = m.scan_form990_return(xml_990, filing=canonical_filing, locator={"member_name": OID + "_public.xml"})
    parsed = m.parse_return(xml_990, filing=canonical_filing, locator={"member_name": OID + "_public.xml"})
    assert scanned["return_type"] == "990"
    assert parsed["native_index"]["RETURN_TYPE"] == "990"

    legacy_no_year = {
        "object_id": OID,
        "index_row": 1,
        "native_index": {**ROW, "OBJECT_ID": OID, "RETURN_TYPE": "990O"},
    }
    for reader in (m.scan_form990_return, m.parse_return):
        with pytest.raises(m.IRS990Error, match="differs from the index"):
            reader(xml_990, filing=legacy_no_year, locator={"member_name": OID + "_public.xml"})
        with pytest.raises(m.IRS990Error, match="differs from the index"):
            reader(
                xml_990,
                filing={**legacy_no_year, "submission_year": 2019.0},
                locator={"member_name": OID + "_public.xml"},
            )

    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w", ZIP_DEFLATED) as zf:
        zf.writestr(OID + "_public.xml", xml_990)
    archive_bytes.seek(0)
    items = list(
        m.iter_archive_returns(archive_bytes, index_by_oid={OID: canonical_filing}, archive_sha256="sha256:" + "a" * 64)
    )
    assert len(items) == 1 and isinstance(items[0], m.IRS990ParsedReturn) and items[0].return_type == "990"

    archive_bytes.seek(0)
    legacy_items = list(
        m.iter_archive_returns(archive_bytes, index_by_oid={OID: legacy_no_year}, archive_sha256="sha256:" + "a" * 64)
    )
    assert len(legacy_items) == 1 and isinstance(legacy_items[0], m.IRS990Anomaly)
    assert legacy_items[0].reason == "unknown_return_type" and legacy_items[0].return_type == "990O"


@pytest.mark.parametrize(
    ("submission_year", "legacy_type", "xml_type"),
    [
        (2019, "990EO", "990EZ"),
        (2020, "990EO", "990EZ"),
        (2020, "990PR", "990PF"),
    ],
)
def test_read_selected_returns_supports_legacy_990eo_and_990pr_aliases(submission_year, legacy_type, xml_type):
    row = {**ROW, "OBJECT_ID": OID, "RETURN_TYPE": legacy_type}
    filings = m.read_index(index([row]), submission_year=submission_year, object_ids=[OID])
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w", ZIP_DEFLATED) as zf:
        zf.writestr(OID + "_public.xml", make_return_xml(return_type=xml_type))
    archive_bytes.seek(0)
    records = m.read_selected_returns(archive_bytes, filings=filings, archive_sha256="sha256:" + "c" * 64)
    assert len(records) == 1
    assert records[0]["native_index"]["RETURN_TYPE"] == legacy_type
    assert records[0]["submission_year"] == submission_year


def test_iter_archive_returns_streams_fast_skips_and_accounts_all_entries():
    row_990 = {**ROW, "OBJECT_ID": OID, "RETURN_TYPE": "990"}
    row_ez = {**ROW, "OBJECT_ID": OID2, "RETURN_TYPE": "990EZ"}
    row_pf = {**ROW, "OBJECT_ID": OID3, "RETURN_TYPE": "990PF"}
    row_t = {**ROW, "OBJECT_ID": OID4, "RETURN_TYPE": "990T"}
    idx_map = m.load_index_map(index([row_990, row_ez, row_pf, row_t]), submission_year=2023)

    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w") as zf:
        zf.writestr("batch/", b"")  # directory entry
        zf.writestr("batch/" + OID + "_public.xml", make_return_xml())
        # Excluded return types intentionally contain invalid XML to prove fast-skip avoids XML parsing
        zf.writestr("batch/" + OID2 + "_public.xml", b"NOT XML AT ALL")
        zf.writestr("batch/" + OID3 + "_public.xml", b"NOT XML AT ALL")
        zf.writestr("batch/" + OID4 + "_public.xml", b"NOT XML AT ALL")
    archive_bytes.seek(0)

    stream = m.iter_archive_returns(
        archive_bytes,
        index_by_oid=idx_map,
        archive_sha256="sha256:" + "b" * 64,
        return_types=("990",),
    )
    items = list(stream)
    assert len(items) == 1
    assert isinstance(items[0], m.IRS990ParsedReturn)
    assert items[0].object_id == OID and items[0].return_type == "990"

    disp = stream.disposition
    assert disp.total_entries == 5
    assert disp.accounted_entries == 5
    assert disp.parsed_returns == 1
    assert disp.skipped_directories == 1
    assert disp.skipped_excluded_return_type == 3
    assert dict(disp.excluded_by_return_type) == {"990EZ": 1, "990PF": 1, "990T": 1}
    assert disp.anomalies == 0

    # Single-use stream guard
    with pytest.raises(m.IRS990Error, match="only be iterated once"):
        list(stream)

    # yield_skipped=True yields explicit IRS990SkippedMember items
    archive_bytes.seek(0)
    stream_skipped = m.iter_archive_returns(
        archive_bytes,
        index_by_oid=idx_map,
        archive_sha256="sha256:" + "b" * 64,
        return_types=("990",),
        yield_skipped=True,
    )
    all_items = list(stream_skipped)
    assert len(all_items) == 5
    assert sum(isinstance(x, m.IRS990SkippedMember) for x in all_items) == 4


def test_iter_archive_returns_anomalies_yield_and_raise(monkeypatch):
    bad_type_oid = "202300019349300005"
    oversized_oid = "202300019349300006"
    idx_map = m.load_index_map(
        index(
            [
                ROW,
                {**ROW, "OBJECT_ID": OID2, "RETURN_TYPE": "990"},
                {**ROW, "OBJECT_ID": bad_type_oid, "RETURN_TYPE": "990X"},
                {**ROW, "OBJECT_ID": oversized_oid, "RETURN_TYPE": "990"},
            ]
        ),
        submission_year=2023,
    )

    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w") as zf:
        zf.writestr("readme.txt", b"hello")  # non_public_member
        zf.writestr(OID + "_public.xml", make_return_xml())  # valid
        zf.writestr("dup/" + OID + "_public.xml", make_return_xml())  # duplicate_member_oid
        zf.writestr(OID3 + "_public.xml", make_return_xml())  # unindexed_member
        zf.writestr(bad_type_oid + "_public.xml", b"<x/>")  # unknown_return_type
        zf.writestr(OID2 + "_public.xml", b"<Return>broken")  # parse_error
        zf.writestr(oversized_oid + "_public.xml", b"x" * 2048)  # oversized_member
    archive_bytes.seek(0)

    monkeypatch.setattr(m, "MAX_RETURN_BYTES", 1024)
    stream = m.iter_archive_returns(
        archive_bytes,
        index_by_oid=idx_map,
        archive_sha256="sha256:" + "c" * 64,
        on_anomaly="yield",
    )
    items = list(stream)
    parsed = [x for x in items if isinstance(x, m.IRS990ParsedReturn)]
    anomalies = [x for x in items if isinstance(x, m.IRS990Anomaly)]
    assert len(parsed) == 1
    assert {a.reason for a in anomalies} == {
        "non_public_member",
        "duplicate_member_oid",
        "unindexed_member",
        "unknown_return_type",
        "parse_error",
        "oversized_member",
    }
    assert stream.disposition.total_entries == 7
    assert stream.disposition.accounted_entries == 7
    assert stream.disposition.anomalies == 6

    # on_anomaly="raise" fails closed on first anomaly
    archive_bytes.seek(0)
    with pytest.raises(m.IRS990Error, match="non_public_member"):
        list(
            m.iter_archive_returns(
                archive_bytes,
                index_by_oid=idx_map,
                archive_sha256="sha256:" + "c" * 64,
                on_anomaly="raise",
            )
        )

    # Corrupt ZIP container always refuses
    with pytest.raises(m.IRS990Error, match="malformed"):
        list(m.iter_archive_returns(BytesIO(b"not a zip"), index_by_oid=idx_map, archive_sha256="sha256:" + "d" * 64))


# --- Security, ASCII, resource-bound, and Expat chunk-boundary tests ---


@pytest.mark.parametrize("bad_doc_cnt", ["²", "٣", "０", "1²"])
def test_unicode_document_cnt_refuses_cleanly_across_readers(bad_doc_cnt):
    body = make_return_xml(document_cnt=f' documentCnt="{bad_doc_cnt}"')
    with pytest.raises(m.IRS990Error):
        m.scan_form990_return(body, filing=filing(), locator={})
    with pytest.raises(m.IRS990Error):
        m.parse_return(body, filing=filing(), locator={})

    # Inside iter_archive_returns(on_anomaly="yield"), bad documentCnt yields parse_error (never raw ValueError)
    idx_map = m.load_index_map(index([ROW]), submission_year=2023)
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w") as zf:
        zf.writestr(OID + "_public.xml", body)
    archive_bytes.seek(0)
    stream = m.iter_archive_returns(archive_bytes, index_by_oid=idx_map, archive_sha256="sha256:" + "e" * 64)
    items = list(stream)
    assert len(items) == 1 and isinstance(items[0], m.IRS990Anomaly)
    assert items[0].reason == "parse_error"
    assert stream.disposition.accounted_entries == stream.disposition.total_entries == 1


def test_unicode_digits_rejected_in_urls_downloads_index_and_dates():
    unicode_url = m.BASE_URL + "20٢٣/index_20٢٣.csv"
    with pytest.raises(m.IRS990Error):
        m.validate_url(unicode_url)
    with pytest.raises(m.IRS990Error):
        m.parse_downloads_page(f'<a href="{unicode_url}">unicode</a>'.encode())

    for bad_row in [
        {**ROW, "EIN": "０１２３４５６７８"},
        {**ROW, "TAX_PERIOD": "２０２１１２"},
        {**ROW, "OBJECT_ID": "２０２３０００１９３４９３００００１"},
    ]:
        with pytest.raises(m.IRS990Error):
            list(m.iter_index_rows(index([bad_row]), submission_year=2023))
        with pytest.raises(m.IRS990Error):
            m.load_index_map(index([bad_row]), submission_year=2023)
        with pytest.raises(m.IRS990Error):
            m.read_index(index([bad_row]), submission_year=2023, object_ids=[bad_row["OBJECT_ID"]])

    bad_date_xml = make_return_xml(tax_period_end="٢٠٢١-١٢-٣١")
    with pytest.raises(m.IRS990Error):
        m.scan_form990_return(bad_date_xml, filing=filing(), locator={})


def test_parse_downloads_page_enforces_max_bytes(monkeypatch):
    monkeypatch.setattr(m, "MAX_DOWNLOADS_PAGE_BYTES", 64)
    html = f'<a href="{m.BASE_URL}2023/index_2023.csv">index</a>'.encode()
    assert len(html) > 64
    with pytest.raises(m.IRS990Error, match="size bound"):
        m.parse_downloads_page(html)


@pytest.mark.parametrize(
    "bad_xml",
    [
        # Missing ReturnHeader
        f'<Return xmlns="{m.NAMESPACE}" returnVersion="2021v4.2"><ReturnData><IRS990/></ReturnData></Return>'.encode(),
        # Missing ReturnData
        (
            f'<Return xmlns="{m.NAMESPACE}" returnVersion="2021v4.2">'
            "<ReturnHeader><Filer><EIN>012345678</EIN></Filer>"
            "<ReturnTypeCd>990</ReturnTypeCd><TaxPeriodEndDt>2021-12-31</TaxPeriodEndDt></ReturnHeader>"
            "</Return>"
        ).encode(),
        # Repeated ReturnHeader
        XML.replace(b"</ReturnHeader>", b"</ReturnHeader><ReturnHeader/>"),
        # Repeated ReturnData
        XML.replace(b"</ReturnData>", b"</ReturnData><ReturnData/>"),
        # Repeated Filer
        XML.replace(b"</Filer>", b"</Filer><Filer><EIN>012345678</EIN></Filer>"),
        # Repeated EIN
        XML.replace(b"</EIN>", b"</EIN><EIN>012345678</EIN>"),
    ],
)
def test_scan_refuses_missing_or_repeated_header_data_filer_ein(bad_xml):
    with pytest.raises(m.IRS990Error):
        m.scan_form990_return(bad_xml, filing=filing(), locator={})


def test_scan_expat_64kib_chunk_boundary_text_and_tail_parity():
    # Pad XML so scalar text, Part VII subtree text/tail, and Schedule I text/tail cross 64 KiB boundaries
    pad = "X" * 65_400
    body = make_return_xml(
        document_cnt=' documentCnt="2"',
        body_xml=(
            f"<MissionDesc>{pad}</MissionDesc>"
            "<CYTotalRevenueAmt>123456789</CYTotalRevenueAmt>"
            "<CYTotalExpensesAmt>98765432</CYTotalExpensesAmt>"
            "<CYGrantsAndSimilarPaidAmt>50000</CYGrantsAndSimilarPaidAmt>"
            "<Form990PartVIISectionAGrp>\n"
            f"  <PersonNm>ALICE {'B' * 200} SMITH</PersonNm>\n"
            "  <TitleTxt>EXECUTIVE &amp; MANAGING DIRECTOR</TitleTxt>\n"
            "  <ReportableCompFromOrgAmt>150000</ReportableCompFromOrgAmt>\n"
            "</Form990PartVIISectionAGrp>\n  "
            "<TotalRevenueGrp><TotalRevenueColumnAmt>123456789</TotalRevenueColumnAmt></TotalRevenueGrp>"
            "<TotalFunctionalExpensesGrp><TotalAmt>98765432</TotalAmt></TotalFunctionalExpensesGrp>"
        ),
        extra_docs=(
            "<IRS990ScheduleI>\n"
            "  <RecipientTable>\n"
            f"    <RecipientBusinessName><BusinessNameLine1Txt>GRANTEE {'Z' * 300} ORG</BusinessNameLine1Txt></RecipientBusinessName>\n"
            "    <RecipientEIN>987654321</RecipientEIN>\n"
            "    <CashGrantAmt>50000</CashGrantAmt>\n"
            "    <PurposeOfGrantTxt>RESEARCH &amp; EDUCATION</PurposeOfGrantTxt>\n"
            "  </RecipientTable>\n  "
            "</IRS990ScheduleI>"
        ),
    )
    assert len(body) > 65_536
    streamed = m.scan_form990_return(body, filing=filing(), locator={"member_name": OID + "_public.xml"})
    legacy = m.parse_return(body, filing=filing(), locator={"member_name": OID + "_public.xml"})
    data = m.child(legacy["native_xml"], "ReturnData")
    form = m.child(data, "IRS990")
    si = m.child(data, "IRS990ScheduleI")
    ns = f"{{{m.NAMESPACE}}}"
    assert streamed["form_fields"]["CYTotalRevenueAmt"] == "123456789"
    assert streamed["form_fields"]["TotalRevenueGrp/TotalRevenueColumnAmt"] == "123456789"
    assert streamed["part_vii_entries"] == [c for c in form["children"] if c["tag"] == ns + "Form990PartVIISectionAGrp"]
    assert streamed["schedule_i_grants"] == [c for c in si["children"] if c["tag"] == ns + "RecipientTable"]


def test_archive_byte_and_member_bounds_for_path_and_stream(tmp_path, monkeypatch):
    idx_map = m.load_index_map(index([ROW, {**ROW, "OBJECT_ID": OID2}]), submission_year=2023)
    zip_path = tmp_path / "sample.zip"
    with ZipFile(zip_path, "w") as zf:
        zf.writestr(OID + "_public.xml", make_return_xml())
        zf.writestr(OID2 + "_public.xml", make_return_xml())
    raw = zip_path.read_bytes()

    # MAX_ARCHIVE_BYTES enforced for Path, BytesIO stream, and read_selected_returns
    monkeypatch.setattr(m, "MAX_ARCHIVE_BYTES", len(raw) - 1)
    with pytest.raises(m.IRS990Error, match="byte bound"):
        list(m.iter_archive_returns(zip_path, index_by_oid=idx_map, archive_sha256="sha256:" + "a" * 64))
    stream_buf = BytesIO(raw)
    with pytest.raises(m.IRS990Error, match="byte bound"):
        list(m.iter_archive_returns(stream_buf, index_by_oid=idx_map, archive_sha256="sha256:" + "a" * 64))
    assert stream_buf.tell() == 0
    with pytest.raises(m.IRS990Error, match="byte bound"):
        m.read_selected_returns(BytesIO(raw), filings=[filing()], archive_sha256="sha256:" + "a" * 64)

    # Non-seekable stream refuses cleanly
    class _Unseekable:
        def read(self, _n=-1):
            return b""

    with pytest.raises(m.IRS990Error, match="seekable"):
        list(m.iter_archive_returns(_Unseekable(), index_by_oid=idx_map, archive_sha256="sha256:" + "a" * 64))

    # MAX_ARCHIVE_MEMBERS enforced for iter_archive_returns and read_selected_returns
    monkeypatch.setattr(m, "MAX_ARCHIVE_BYTES", len(raw) + 1024)
    monkeypatch.setattr(m, "MAX_ARCHIVE_MEMBERS", 1)
    with pytest.raises(m.IRS990Error, match="member bound"):
        list(m.iter_archive_returns(BytesIO(raw), index_by_oid=idx_map, archive_sha256="sha256:" + "a" * 64))
    with pytest.raises(m.IRS990Error, match="member bound"):
        m.read_selected_returns(BytesIO(raw), filings=[filing()], archive_sha256="sha256:" + "a" * 64)


@pytest.mark.parametrize(
    "unsafe_name",
    [
        f"../../../etc/{OID}_public.xml",
        f"/abs/{OID}_public.xml",
        f"./{OID}_public.xml",
        f"sub/./{OID}_public.xml",
        f"sub/../{OID}_public.xml",
        f"sub\\{OID}_public.xml",
        f"sub\n/{OID}_public.xml",
        f"sub\x01/{OID}_public.xml",
        "../evil/",
    ],
)
def test_zip_slip_and_unsafe_member_paths_blocked(unsafe_name):
    assert m._is_safe_zip_member_name(f"sub\x00/{OID}_public.xml") is False
    assert m._is_safe_zip_member_name("") is False
    assert m._is_safe_zip_member_name("/") is False
    idx_map = m.load_index_map(index([ROW]), submission_year=2023)
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w") as zf:
        zf.writestr(unsafe_name, make_return_xml())
    archive_bytes.seek(0)

    stream = m.iter_archive_returns(archive_bytes, index_by_oid=idx_map, archive_sha256="sha256:" + "f" * 64)
    items = list(stream)
    assert len(items) == 1 and isinstance(items[0], m.IRS990Anomaly)
    assert items[0].reason == "unsafe_member_path"
    assert stream.disposition.parsed_returns == 0
    assert stream.disposition.accounted_entries == stream.disposition.total_entries == 1

    archive_bytes.seek(0)
    with pytest.raises(m.IRS990Error, match="unsafe member path"):
        m.read_selected_returns(archive_bytes, filings=[filing()], archive_sha256="sha256:" + "f" * 64)


def test_iter_archive_encrypted_member_and_post_decompression_zip_bomb(monkeypatch):
    idx_map = m.load_index_map(index([ROW]), submission_year=2023)

    # 1. Encrypted member (central directory general-purpose bit 0 set)
    enc_buf = BytesIO()
    with ZipFile(enc_buf, "w") as zf:
        zf.writestr(OID + "_public.xml", make_return_xml())
    enc_raw = bytearray(enc_buf.getvalue())
    cd_pos = enc_raw.index(b"PK\x01\x02")
    enc_raw[cd_pos + 8] |= 1
    enc_stream = m.iter_archive_returns(BytesIO(enc_raw), index_by_oid=idx_map, archive_sha256="sha256:" + "1" * 64)
    enc_items = list(enc_stream)
    assert len(enc_items) == 1 and isinstance(enc_items[0], m.IRS990Anomaly)
    assert enc_items[0].reason == "encrypted_member"

    # 2. Defense-in-depth: decompressed body exceeds MAX_RETURN_BYTES despite small entry.file_size header
    bomb_buf = BytesIO()
    with ZipFile(bomb_buf, "w") as zf:
        zf.writestr(OID + "_public.xml", b"<small/>")
    bomb_buf.seek(0)

    monkeypatch.setattr(m, "MAX_RETURN_BYTES", 512)
    monkeypatch.setattr(m.ZipFile, "open", lambda _self, _entry, *_args, **_kwargs: BytesIO(b"x" * 1024))
    bomb_stream = m.iter_archive_returns(bomb_buf, index_by_oid=idx_map, archive_sha256="sha256:" + "2" * 64)
    bomb_items = list(bomb_stream)
    assert len(bomb_items) == 1 and isinstance(bomb_items[0], m.IRS990Anomaly)
    assert bomb_items[0].reason == "oversized_member"
    assert "Decompressed XML exceeds" in bomb_items[0].detail


def test_iter_archive_plain_dict_index_and_narrow_zip_io_exceptions():
    plain_index = {
        OID: filing(ROW),
        OID2: filing({**ROW, "OBJECT_ID": OID2, "RETURN_TYPE": "990EZ"}),
    }
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w") as zf:
        zf.writestr(OID + "_public.xml", make_return_xml())
        zf.writestr(OID2 + "_public.xml", b"SKIPPED")
        zf.writestr(OID3 + "_public.xml", make_return_xml())
    archive_bytes.seek(0)

    stream = m.iter_archive_returns(archive_bytes, index_by_oid=plain_index, archive_sha256="sha256:" + "3" * 64)
    items = list(stream)
    assert len(items) == 2
    assert isinstance(items[0], m.IRS990ParsedReturn) and items[0].object_id == OID
    assert isinstance(items[1], m.IRS990Anomaly) and items[1].reason == "unindexed_member"
    assert stream.disposition.excluded_by_return_type == {"990EZ": 1}
    assert stream.disposition.accounted_entries == stream.disposition.total_entries == 3

    # Caller/mapping RuntimeError is NOT swallowed as an archive corruption IRS990Error
    class _BrokenMapping(dict):
        def __contains__(self, _key):
            return True

        def __getitem__(self, _key):
            raise RuntimeError("caller index bug")

    archive_bytes.seek(0)
    with pytest.raises(RuntimeError, match="caller index bug"):
        list(m.iter_archive_returns(archive_bytes, index_by_oid=_BrokenMapping(), archive_sha256="sha256:" + "4" * 64))


# --- PKZIP method 9 (Deflate64 / Enhanced Deflate) streaming support ---


def _deflate64_compress(data: bytes) -> bytes:
    deflater = inflate64.Deflater()
    return deflater.deflate(data) + deflater.flush()


def _build_custom_zip(members: list[dict]) -> bytes:
    """Build a minimal deterministic ZIP with explicit per-member headers/methods (including method 9)."""
    local_parts = bytearray()
    central_parts = bytearray()
    for spec in members:
        name: str = spec["name"]
        raw: bytes = spec.get("raw", b"")
        method: int = spec.get("method", 9)
        if "payload" in spec:
            payload: bytes = spec["payload"]
        elif method == 9:
            payload = _deflate64_compress(raw)
        elif method == ZIP_STORED:
            payload = raw
        elif method == ZIP_DEFLATED:
            comp = zlib.compressobj(level=6, wbits=-15)
            payload = comp.compress(raw) + comp.flush()
        else:
            payload = raw

        crc = spec.get("crc", zlib.crc32(raw) & 0xFFFFFFFF)
        csize = spec.get("compress_size", len(payload))
        usize = spec.get("file_size", len(raw))
        cd_flags = spec.get("flag_bits", 0)
        local_flags = spec.get("local_flags", cd_flags)
        local_method = spec.get("local_method", method)
        local_sig = spec.get("local_sig", b"PK\x03\x04")
        local_name_bytes = spec.get("local_name", name).encode("utf-8")
        cd_name_bytes = name.encode("utf-8")
        local_extra: bytes = spec.get("local_extra", b"")

        header_offset = len(local_parts)
        local_parts.extend(
            struct.pack(
                "<4sHHHHHIIIHH",
                local_sig,
                21,
                local_flags,
                local_method,
                0,
                0,
                crc,
                csize,
                usize,
                len(local_name_bytes),
                len(local_extra),
            )
        )
        local_parts.extend(local_name_bytes)
        local_parts.extend(local_extra)
        local_parts.extend(payload)

        central_parts.extend(
            struct.pack(
                "<4sHHHHHHIIIHHHHHII",
                b"PK\x01\x02",
                21,
                21,
                cd_flags,
                method,
                0,
                0,
                crc,
                csize,
                usize,
                len(cd_name_bytes),
                0,
                0,
                0,
                0,
                0,
                header_offset,
            )
        )
        central_parts.extend(cd_name_bytes)

    cd_offset = len(local_parts)
    eocd = struct.pack(
        "<4sHHHHIIH",
        b"PK\x05\x06",
        0,
        0,
        len(members),
        len(members),
        len(central_parts),
        cd_offset,
        0,
    )
    return bytes(local_parts) + bytes(central_parts) + eocd


# --- Explicit archive-year matching and XML-only admission ---


def legacy_archive_stream(*members, **overrides: Any):
    options: dict[str, Any] = {
        "index_by_oid": {},
        "secondary_index_by_oid": {},
        "archive_sha256": "sha256:" + "b" * 64,
        "archive_year": 2020,
        "archive_url": m.BASE_URL + "2020/2020_TEOS_XML_CT1.zip",
        "allow_xml_only": True,
    }
    return m.iter_archive_returns(BytesIO(_build_custom_zip(list(members))), **(options | overrides))


@pytest.mark.parametrize(("archive_year", "index_year"), [(2019, 2020), (2020, 2019)])
@pytest.mark.parametrize("compact", [False, True])
def test_legacy_archive_matches_both_indexes_and_keeps_native_rows(archive_year, index_year, compact, monkeypatch):
    same_year = {**ROW, "RETURN_TYPE": "990O"}
    adjacent_rows = [
        {**ROW, "OBJECT_ID": OID2, "RETURN_TYPE": "990O"},
        {**ROW, "OBJECT_ID": OID3, "RETURN_TYPE": "990EO"},
        {**ROW, "OBJECT_ID": OID4, "RETURN_TYPE": "990PR"},
    ]

    def load(rows, year):
        if compact:
            return m.load_index_map(index(rows), submission_year=year)
        return {row["object_id"]: row for row in m.iter_index_rows(index(rows), submission_year=year)}

    primary, secondary = load([same_year], archive_year), load(adjacent_rows, index_year)
    years = {
        "archive_year": archive_year,
        "archive_url": m.BASE_URL + f"{archive_year}/{archive_year}_TEOS_XML_CT1.zip",
    }
    rows = [same_year, *adjacent_rows]
    forms = ("990", "990", "990EZ", "990PF")
    members: list[dict[str, Any]] = [
        {"name": f"batch/{row['OBJECT_ID']}_public.xml", "raw": make_return_xml(return_type=form)}
        for row, form in zip(rows, forms, strict=True)
    ]
    options = {
        **years,
        "index_by_oid": primary,
        "secondary_index_by_oid": secondary,
        "allow_xml_only": False,
    }
    stream = legacy_archive_stream(*members, return_types=forms, **options)
    parsed = list(stream)
    for item, form, row, member, ordinal in zip(parsed, forms, rows, members, (1, 1, 2, 3), strict=True):
        assert isinstance(item, m.IRS990ParsedReturn)
        assert item.object_id == row["OBJECT_ID"]
        same = row is same_year
        match = {
            "archive_year": archive_year,
            "index_year": archive_year if same else index_year,
            "index_match": "same_year" if same else "adjacent_year",
            "submission_year": archive_year,
            "index_row": ordinal,
        }
        assert item.return_type == item.record["return_type"] == form
        assert {key: item.record[key] for key in match} == match
        assert item.record["native_index"] == row
        assert item.record["source_locator"] == {
            **match,
            "archive_sha256": stream.disposition.archive_sha256,
            "member_name": member["name"],
            "member_sha256": "sha256:" + hashlib.sha256(member["raw"]).hexdigest(),
        }
    assert stream.disposition.to_dict()["parsed_by_index_match"] == {"same_year": 1, "adjacent_year": 3}

    # Default selection still skips indexed exclusions before opening the member.
    read_member = m._read_zip_member

    def read_included_only(archive, entry, *, max_bytes):
        assert entry.filename in {members[0]["name"], members[1]["name"]}
        return read_member(archive, entry, max_bytes=max_bytes)

    monkeypatch.setattr(m, "_read_zip_member", read_included_only)
    selected = legacy_archive_stream(*members, **options, yield_skipped=True)
    assert list(selected)[2:] == [
        m.IRS990SkippedMember(members[2]["name"], OID3, "990EZ", "excluded_return_type"),
        m.IRS990SkippedMember(members[3]["name"], OID4, "990PF", "excluded_return_type"),
    ]
    assert selected.disposition.to_dict()["excluded_by_index_match"] == {"adjacent_year": 2}
    assert selected.disposition.accounted_entries == selected.disposition.total_entries == len(members)


@pytest.mark.parametrize(
    ("name_xml", "expected_name"),
    [
        ("<BusinessName><BusinessNameLine1Txt>Line One</BusinessNameLine1Txt></BusinessName>", "Line One"),
        (
            (
                "<BusinessName><BusinessNameLine2Txt>Line Two</BusinessNameLine2Txt>"
                "<BusinessNameLine1Txt>Line One</BusinessNameLine1Txt></BusinessName>"
            ),
            "Line One Line Two",
        ),
        ("<BusinessName><BusinessNameLine2Txt>Line Two</BusinessNameLine2Txt></BusinessName>", "Line Two"),
        ("", None),
        (
            (
                '<BusinessName xmlns="urn:other"><BusinessNameLine1Txt>Wrong</BusinessNameLine1Txt></BusinessName>'
                '<BusinessName><BusinessNameLine1Txt xmlns="urn:other">Wrong</BusinessNameLine1Txt></BusinessName>'
                "<Other><BusinessName><BusinessNameLine1Txt>Wrong</BusinessNameLine1Txt></BusinessName></Other>"
            ),
            None,
        ),
    ],
)
def test_legacy_xml_only_filing_fields_and_locator(name_xml, expected_name):
    name = f"{OID}_public.xml"
    body = make_return_xml(tax_period_end="2016-02-29", filer_extra=name_xml)
    stream = legacy_archive_stream({"name": name, "raw": body})
    (item,) = list(stream)
    assert isinstance(item, m.IRS990ParsedReturn)
    expected = {
        "submission_year": 2020,
        "object_id": OID,
        "ein": "012345678",
        "tax_period": "201602",
        "return_type": "990",
        "organization_name": expected_name,
        "return_id": None,
        "native_index": None,
        "archive_year": 2020,
        "index_row": None,
        "index_year": None,
        "index_match": "xml_only_unindexed",
    }
    assert {key: item.record[key] for key in expected} == expected
    assert item.record["source_locator"] == {
        "archive_sha256": stream.disposition.archive_sha256,
        "member_name": name,
        "member_sha256": "sha256:" + hashlib.sha256(body).hexdigest(),
        "archive_year": 2020,
        "index_row": None,
        "index_year": None,
        "index_match": "xml_only_unindexed",
    }
    assert stream.disposition.parsed_by_index_match == {"xml_only_unindexed": 1}
    disabled = legacy_archive_stream({"name": name, "raw": body}, allow_xml_only=False)
    (unindexed,) = list(disabled)
    assert isinstance(unindexed, m.IRS990Anomaly) and unindexed.reason == "unindexed_member"


@pytest.mark.parametrize("yield_skipped", [False, True])
def test_legacy_xml_only_excludes_valid_non_990_returns(yield_skipped):
    forms = ("990EZ", "990PF", "990T")
    members = [
        {"name": f"{oid}_public.xml", "raw": make_return_xml(return_type=form)}
        for oid, form in zip((OID, OID2, OID3), forms, strict=True)
    ]
    stream = legacy_archive_stream(*members, yield_skipped=yield_skipped)
    skipped = [
        m.IRS990SkippedMember(member["name"], oid, form, "excluded_return_type")
        for member, oid, form in zip(members, (OID, OID2, OID3), forms, strict=True)
    ]
    assert list(stream) == (skipped if yield_skipped else [])
    assert stream.disposition.anomalies == stream.disposition.parsed_returns == 0
    assert stream.disposition.excluded_by_return_type == dict.fromkeys(forms, 1)
    assert stream.disposition.to_dict()["excluded_by_index_match"] == {"xml_only_unindexed": 3}
    assert stream.disposition.skipped_excluded_return_type == stream.disposition.accounted_entries == len(members)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"archive_url": None}, "requires a validated archive_url"),
        ({"archive_year": None, "secondary_index_by_oid": None, "allow_xml_only": False,
          "archive_url": m.BASE_URL + "2021/2021_TEOS_XML_01A.zip",
          "index_by_oid": m.load_index_map(index([]), submission_year=2020)}, "primary index year"),
        ({"secondary_index_by_oid": None, "allow_xml_only": False}, "requires secondary_index_by_oid"),
        ({"secondary_index_by_oid": None, "allow_xml_only": True}, "requires secondary_index_by_oid"),
        ({"archive_year": None, "secondary_index_by_oid": None}, "require archive_year 2019 or 2020"),
        ({"archive_url": m.BASE_URL + "2019/2019_TEOS_XML_CT1.zip"}, "differs from archive_year"),
        ({"archive_url": m.BASE_URL + "2020/index_2020.csv"}, "ZIP archive"),
        ({"archive_url": "https://example.org/2020/2020_TEOS_XML_CT1.zip"}, "official annual index"),
        ({"archive_url": m.BASE_URL + "2020/2019_TEOS_XML_CT1.zip"}, "year differs from its file"),
        ({"index_by_oid": m.load_index_map(index([]), submission_year=2019)}, "primary index year"),
        ({"secondary_index_by_oid": m.load_index_map(index([]), submission_year=2020)}, "secondary index year"),
    ],
)
def test_legacy_archive_requires_both_index_years_and_validates_supplied_url(options, message):
    with pytest.raises(m.IRS990Error, match=message):
        legacy_archive_stream(**options)


def test_legacy_dual_match_fails_closed_before_exclusions():
    options = {
        "index_by_oid": m.load_index_map(index([{**ROW, "RETURN_TYPE": "990EO"}]), submission_year=2020),
        "secondary_index_by_oid": m.load_index_map(index([ROW]), submission_year=2019),
        "yield_skipped": True,
    }
    member = {"name": f"{OID}_public.xml", "raw": make_return_xml()}
    stream = legacy_archive_stream(member, **options)
    (item,) = list(stream)
    assert isinstance(item, m.IRS990Anomaly)
    assert item.reason == "ambiguous_index_match"
    assert stream.disposition.anomalies_by_reason == {"ambiguous_index_match": 1}
    assert stream.disposition.accounted_entries == stream.disposition.total_entries == 1
    with pytest.raises(m.IRS990Error, match="ambiguous_index_match"):
        list(legacy_archive_stream(member, **options, on_anomaly="raise"))


@pytest.mark.parametrize(
    "body",
    [
        make_return_xml(ein="1234567890"),
        make_return_xml(ein="０12345678"),
        make_return_xml(tax_period_end="2019-02-29"),
        make_return_xml(tax_period_end="20191231"),
        make_return_xml(document_cnt=' documentCnt="0"'),
        make_return_xml(document_cnt=f' documentCnt="{"1" * 5000}"'),
        make_return_xml().replace(b"<ReturnTypeCd>990<", b"<ReturnTypeCd>990O<"),
        make_return_xml().replace(b"<IRS990>", b"<IRS990EZ>").replace(b"</IRS990>", b"</IRS990EZ>"),
        make_return_xml(document_cnt=' documentCnt="2"', extra_docs="<IRS990/>"),
        make_return_xml(document_cnt=' documentCnt="2"', extra_docs="<IRS990EZ/>"),
        make_return_xml(filer_extra="<BusinessName/><BusinessName/>"),
        make_return_xml(filer_extra="<BusinessName><BusinessNameLine1Txt/><BusinessNameLine1Txt/></BusinessName>"),
        make_return_xml(filer_extra="<BusinessName><BusinessNameLine2Txt/><BusinessNameLine2Txt/></BusinessName>"),
        make_return_xml().replace(b' returnVersion="2021v4.2"', b""),
        make_return_xml()[:-20],
    ],
)
def test_legacy_xml_only_invalid_returns_are_anomalies(body):
    stream = legacy_archive_stream({"name": f"{OID}_public.xml", "raw": body}, yield_skipped=True)
    (item,) = list(stream)
    assert isinstance(item, m.IRS990Anomaly) and item.reason == "parse_error"
    assert item.member_sha256 == "sha256:" + hashlib.sha256(body).hexdigest()
    assert stream.disposition.accounted_entries == stream.disposition.anomalies == 1


def test_legacy_cross_year_match_still_checks_xml_against_matched_index():
    secondary = {OID: filing({**ROW, "EIN": "000000001"}, submission_year=2019)}
    stream = legacy_archive_stream(
        {"name": f"{OID}_public.xml", "raw": make_return_xml()},
        secondary_index_by_oid=secondary,
    )
    (item,) = list(stream)
    assert isinstance(item, m.IRS990Anomaly) and item.reason == "parse_error"
    assert "differs from the index" in item.detail


@pytest.mark.parametrize("bad_field", ["object_id", "native_object_id"])
def test_mapping_row_mismatched_object_id_refuses(bad_field):
    wrong_row = filing(ROW, submission_year=2020)
    if bad_field == "object_id":
        wrong_row["object_id"] = OID2
    else:
        wrong_row["native_index"]["OBJECT_ID"] = OID2
    with pytest.raises(m.IRS990Error, match="OBJECT_ID differs from archive member"):
        list(
            legacy_archive_stream(
                {"name": f"{OID}_public.xml", "raw": make_return_xml()},
                index_by_oid={OID: wrong_row},
            )
        )


def test_mapping_row_mismatched_url_year_refuses():
    # Even without archive_year, a 2021 archive_url must refuse a 2020 plain-mapping index row.
    with pytest.raises(m.IRS990Error, match="declared index year"):
        list(
            m.iter_archive_returns(
                BytesIO(_build_custom_zip([{"name": f"{OID}_public.xml", "raw": make_return_xml()}])),
                index_by_oid={OID: filing(ROW, submission_year=2020)},
                archive_sha256="sha256:" + "b" * 64,
                archive_url=m.BASE_URL + "2021/2021_TEOS_XML_01A.zip",
            )
        )


def test_retained_legacy_irs_witnesses_archive_stream():
    fx = Path(__file__).parent / "fixtures" / "irs_form990"
    cross_raw = (fx / "201900529349300110_public.xml").read_bytes()
    xml990_raw = (fx / "202000109349300300_public.xml").read_bytes()
    xml990ez_raw = (fx / "202000139349200015_public.xml").read_bytes()

    cross_row = {
        "RETURN_ID": "17219645",
        "FILING_TYPE": "EFILE",
        "EIN": "341265529",
        "TAX_PERIOD": "201812",
        "SUB_DATE": "7/15/2020 5:20:28 PM",
        "TAXPAYER_NAME": "ASHLAND COUNTY RESIDENTIAL SERVICES",
        "RETURN_TYPE": "990",
        "DLN": "93493052001109",
        "OBJECT_ID": "201900529349300110",
    }
    # 1. Cross-year witness from download990xml_2019_1.zip matched in index_2020.csv stays submission_year=2019.
    s19 = legacy_archive_stream(
        {"name": "201900529349300110_public.xml", "raw": cross_raw},
        archive_year=2019,
        archive_url=m.BASE_URL + "2019/download990xml_2019_1.zip",
        index_by_oid=m.load_index_map(index([]), submission_year=2019),
        secondary_index_by_oid=m.load_index_map(index([cross_row]), submission_year=2020),
    )
    (cross_item,) = list(s19)
    assert isinstance(cross_item, m.IRS990ParsedReturn)
    assert cross_item.object_id == "201900529349300110"
    assert cross_item.record["submission_year"] == 2019
    assert cross_item.record["index_year"] == 2020
    assert cross_item.record["index_match"] == "adjacent_year"
    assert cross_item.record["header"]["EIN"] == "341265529"
    assert cross_item.record["native_index"]["EIN"] == "341265529"
    assert cross_item.record["native_index"]["TAXPAYER_NAME"] == "ASHLAND COUNTY RESIDENTIAL SERVICES"
    assert cross_item.record["native_index"]["RETURN_ID"] == "17219645"

    # 2. XML-only Form 990 + XML-only excluded Form 990-EZ from download990xml_2020_1.zip.
    s20 = legacy_archive_stream(
        {"name": "202000109349300300_public.xml", "raw": xml990_raw},
        {"name": "202000139349200015_public.xml", "raw": xml990ez_raw},
        archive_year=2020,
        archive_url=m.BASE_URL + "2020/download990xml_2020_1.zip",
        index_by_oid=m.load_index_map(index([]), submission_year=2020),
        secondary_index_by_oid=m.load_index_map(index([]), submission_year=2019),
        yield_skipped=True,
    )
    parsed_item, skipped_item = list(s20)
    assert isinstance(parsed_item, m.IRS990ParsedReturn)
    assert parsed_item.object_id == "202000109349300300"
    assert parsed_item.record["submission_year"] == 2020
    assert parsed_item.record["index_match"] == "xml_only_unindexed"
    assert parsed_item.record["return_id"] is None
    assert parsed_item.record["native_index"] is None
    assert parsed_item.record["tax_period"] == "201907"
    assert parsed_item.record["organization_name"] is not None
    assert isinstance(skipped_item, m.IRS990SkippedMember)
    assert skipped_item == m.IRS990SkippedMember(
        "202000139349200015_public.xml", "202000139349200015", "990EZ", "excluded_return_type"
    )
    assert s20.disposition.anomalies == 0
    assert s20.disposition.parsed_by_index_match == {"xml_only_unindexed": 1}
    assert s20.disposition.excluded_by_index_match == {"xml_only_unindexed": 1}


def test_modern_archive_refuses_legacy_options_and_keeps_strict_misses():
    modern = {"archive_year": 2021, "archive_url": m.BASE_URL + "2021/2021_TEOS_XML_01A.zip"}
    with pytest.raises(m.IRS990Error, match="require archive_year 2019 or 2020"):
        legacy_archive_stream(**modern, secondary_index_by_oid=None)
    with pytest.raises(m.IRS990Error, match="require archive_year 2019 or 2020"):
        legacy_archive_stream(**modern, allow_xml_only=False)
    xml = make_return_xml()
    stream = legacy_archive_stream(
        {"name": f"{OID}_public.xml", "raw": xml},
        {"name": f"{OID2}_public.xml", "raw": xml},
        **modern,
        index_by_oid=m.load_index_map(index([ROW]), submission_year=2021),
        secondary_index_by_oid=None,
        allow_xml_only=False,
    )
    parsed, item = list(stream)
    assert isinstance(parsed, m.IRS990ParsedReturn) and parsed.record["submission_year"] == 2021
    assert "index_match" not in parsed.record
    assert stream.disposition.parsed_by_index_match == {}
    assert isinstance(item, m.IRS990Anomaly) and item.reason == "unindexed_member"


def test_legacy_xml_only_members_keep_zip_safety_checks(monkeypatch):
    body = make_return_xml()
    member_name = f"{OID}_public.xml"
    monkeypatch.setattr(m, "MAX_RETURN_BYTES", len(body))
    stream = legacy_archive_stream(
        {"name": f"../{member_name}", "raw": body},
        {"name": member_name, "raw": body, "flag_bits": 1},
        {"name": f"{OID2}_public.xml", "raw": body, "file_size": len(body) + 1},
        {"name": f"{OID3}_public.xml", "raw": body + b" ", "file_size": len(body)},
    )
    assert [item.reason for item in stream if isinstance(item, m.IRS990Anomaly)] == [
        "unsafe_member_path",
        "encrypted_member",
        "oversized_member",
        "oversized_member",
    ]
    assert stream.disposition.anomalies == stream.disposition.total_entries == 4


@pytest.mark.parametrize("method", [ZIP_DEFLATED, 9])
def test_legacy_xml_only_bad_crc_refuses_archive(method):
    body = make_return_xml()
    stream = legacy_archive_stream(
        {"name": f"{OID}_public.xml", "raw": body, "method": method, "crc": zlib.crc32(body) ^ 1},
    )
    with pytest.raises(m.IRS990Error, match="malformed or incomplete"):
        list(stream)
    assert stream.disposition.parsed_returns == 0


def test_deflate64_valid_member_stream_path_mixed_and_multichunk(tmp_path):
    row_990 = {**ROW, "OBJECT_ID": OID, "RETURN_TYPE": "990"}
    row_990_2 = {**ROW, "OBJECT_ID": OID2, "RETURN_TYPE": "990"}
    row_ez = {**ROW, "OBJECT_ID": OID3, "RETURN_TYPE": "990EZ"}
    row_990_3 = {**ROW, "OBJECT_ID": OID4, "RETURN_TYPE": "990"}
    idx_map = m.load_index_map(index([row_990, row_990_2, row_ez, row_990_3]), submission_year=2023)

    # Multi-chunk compressed Deflate64 payload (> 65_536 compressed bytes) to exercise chunked streaming
    incompressible_pad = "".join(
        f"{(i * 2654435761) & 0xFFFFFFFF:08x}" for i in range(18_000)
    )  # 144_000 pseudo-random hex chars -> > 70 KiB compressed
    big_xml = make_return_xml(
        return_version="2025v6.0",
        body_xml=(
            f"<MissionDesc>{incompressible_pad}</MissionDesc>"
            "<CYTotalRevenueAmt>750</CYTotalRevenueAmt>"
            "<CYTotalExpensesAmt>500</CYTotalExpensesAmt>"
            "<CYGrantsAndSimilarPaidAmt>125</CYGrantsAndSimilarPaidAmt>"
            "<TotalRevenueGrp><TotalRevenueColumnAmt>750</TotalRevenueColumnAmt></TotalRevenueGrp>"
            "<TotalFunctionalExpensesGrp><TotalAmt>500</TotalAmt></TotalFunctionalExpensesGrp>"
        ),
    )
    big_compressed = _deflate64_compress(big_xml)
    assert len(big_compressed) > m._DEFLATE64_CHUNK_BYTES

    small_xml = make_return_xml(return_version="2025v4.0")
    archive_bytes = _build_custom_zip(
        [
            {"name": OID + "_public.xml", "raw": small_xml, "method": 9, "local_extra": b"\x01\x02\x03\x04"},
            # Fast-skipped excluded return type with corrupt payload: must never be decompressed
            {"name": OID3 + "_public.xml", "raw": b"unused", "payload": b"\xff\xff\xff", "method": 9},
            # Standard Deflate (method 8) alongside Deflate64 (method 9) in the same archive
            {"name": OID2 + "_public.xml", "raw": small_xml, "method": ZIP_DEFLATED},
            # Multi-chunk Deflate64 member (> 64 KiB compressed)
            {"name": OID4 + "_public.xml", "raw": big_xml, "payload": big_compressed, "method": 9},
        ]
    )

    # Test both BytesIO stream and on-disk Path
    zip_path = tmp_path / "deflate64_mixed.zip"
    zip_path.write_bytes(archive_bytes)
    for source in (BytesIO(archive_bytes), zip_path):
        stream = m.iter_archive_returns(source, index_by_oid=idx_map, archive_sha256="sha256:" + "9" * 64)
        items = list(stream)
        parsed = [x for x in items if isinstance(x, m.IRS990ParsedReturn)]
        assert len(items) == 3 and len(parsed) == 3
        assert [x.object_id for x in parsed] == [OID, OID2, OID4]
        assert parsed[0].return_version == "2025v4.0"
        assert parsed[0].record["form_fields"]["CYTotalRevenueAmt"] == "500"
        assert parsed[2].return_version == "2025v6.0"
        assert parsed[2].record["form_fields"]["CYTotalRevenueAmt"] == "750"
        assert stream.disposition.parsed_returns == 3
        assert stream.disposition.skipped_excluded_return_type == 1
        assert stream.disposition.accounted_entries == stream.disposition.total_entries == 4

    # read_selected_returns also decodes method-9 members cleanly
    selected = m.read_selected_returns(
        BytesIO(archive_bytes),
        filings=[filing(row_990), filing(row_990_3)],
        archive_sha256="sha256:" + "9" * 64,
    )
    assert [r["return_version"] for r in selected] == ["2025v4.0", "2025v6.0"]


def test_deflate64_corrupt_crc_truncated_wrong_size_and_trailing_fail_closed():
    idx_map = m.load_index_map(index([ROW]), submission_year=2023)
    valid_xml = make_return_xml()
    valid_comp = _deflate64_compress(valid_xml)
    valid_crc = zlib.crc32(valid_xml) & 0xFFFFFFFF

    # Trailing bytes extending into a subsequent chunk (> 65_536 B compressed total)
    trailing_payload = valid_comp + (b"\x00" * (m._DEFLATE64_CHUNK_BYTES + 16))

    bad_archives = [
        # 1. Corrupted CRC-32
        _build_custom_zip([{"name": OID + "_public.xml", "raw": valid_xml, "method": 9, "crc": valid_crc ^ 1}]),
        # 2. Corrupted compressed bitstream
        _build_custom_zip(
            [{"name": OID + "_public.xml", "raw": valid_xml, "payload": b"\xff\xff\xff\xff\x00\x01", "method": 9}]
        ),
        # 3. Truncated compressed stream by 1 byte (eof is False)
        _build_custom_zip([{"name": OID + "_public.xml", "raw": valid_xml, "payload": valid_comp[:-1], "method": 9}]),
        # 4. Empty compressed stream (compress_size == 0, eof is False)
        _build_custom_zip([{"name": OID + "_public.xml", "raw": valid_xml, "payload": b"", "method": 9}]),
        # 5. Declared compress_size longer than remaining file bytes
        _build_custom_zip(
            [
                {
                    "name": OID + "_public.xml",
                    "raw": valid_xml,
                    "payload": valid_comp,
                    "compress_size": len(valid_comp) + 1000,
                    "method": 9,
                }
            ]
        ),
        # 6. Wrong uncompressed file_size (mismatch against actual decompressed byte length)
        _build_custom_zip(
            [{"name": OID + "_public.xml", "raw": valid_xml, "file_size": len(valid_xml) + 1, "method": 9}]
        ),
        _build_custom_zip(
            [{"name": OID + "_public.xml", "raw": valid_xml, "file_size": len(valid_xml) - 1, "method": 9}]
        ),
        # 7. Unexpected trailing compressed bytes after Deflate64 EOF across chunk boundary
        _build_custom_zip([{"name": OID + "_public.xml", "raw": valid_xml, "payload": trailing_payload, "method": 9}]),
        # 8. Local file header mismatches (bad magic, filename mismatch, method mismatch)
        _build_custom_zip([{"name": OID + "_public.xml", "raw": valid_xml, "method": 9, "local_sig": b"BAD!"}]),
        _build_custom_zip(
            [{"name": OID + "_public.xml", "raw": valid_xml, "method": 9, "local_name": OID2 + "_public.xml"}]
        ),
        _build_custom_zip([{"name": OID + "_public.xml", "raw": valid_xml, "method": 9, "local_method": 8}]),
    ]

    for bad_raw in bad_archives:
        with pytest.raises(m.IRS990Error, match="malformed or incomplete"):
            list(m.iter_archive_returns(BytesIO(bad_raw), index_by_oid=idx_map, archive_sha256="sha256:" + "8" * 64))
        with pytest.raises(m.IRS990Error, match="malformed or incomplete"):
            m.read_selected_returns(BytesIO(bad_raw), filings=[filing()], archive_sha256="sha256:" + "8" * 64)


def test_deflate64_oversized_member_and_zip_bomb_bounded(monkeypatch):
    idx_map = m.load_index_map(index([ROW]), submission_year=2023)
    # 4 MiB of zeros compresses to ~160 B under Deflate64 -> genuine high-ratio zip bomb
    bomb_raw = b"\x00" * (4 * 1024 * 1024)
    bomb_comp = _deflate64_compress(bomb_raw)
    assert len(bomb_comp) < 4096

    # Case 1: Declared entry.file_size exceeds MAX_RETURN_BYTES -> refused before decompression
    declared_oversized = _build_custom_zip(
        [{"name": OID + "_public.xml", "raw": bomb_raw, "payload": bomb_comp, "method": 9}]
    )
    # Case 2: Forged entry.file_size header (64 B) hides 4 MiB Deflate64 bomb -> capped at MAX_RETURN_BYTES + 1
    forged_bomb = _build_custom_zip(
        [{"name": OID + "_public.xml", "raw": bomb_raw, "payload": bomb_comp, "file_size": 64, "method": 9}]
    )

    monkeypatch.setattr(m, "MAX_RETURN_BYTES", 1024)

    s1 = m.iter_archive_returns(BytesIO(declared_oversized), index_by_oid=idx_map, archive_sha256="sha256:" + "7" * 64)
    items1 = list(s1)
    assert len(items1) == 1 and isinstance(items1[0], m.IRS990Anomaly)
    assert items1[0].reason == "oversized_member"
    assert "ZIP member exceeds 1024 bytes" in items1[0].detail

    s2 = m.iter_archive_returns(BytesIO(forged_bomb), index_by_oid=idx_map, archive_sha256="sha256:" + "7" * 64)
    items2 = list(s2)
    assert len(items2) == 1 and isinstance(items2[0], m.IRS990Anomaly)
    assert items2[0].reason == "oversized_member"
    assert "Decompressed XML exceeds 1024 bytes" in items2[0].detail

    # read_selected_returns also refuses the forged bomb cleanly
    with pytest.raises(m.IRS990Error):
        m.read_selected_returns(BytesIO(forged_bomb), filings=[filing()], archive_sha256="sha256:" + "7" * 64)


def test_deflate64_encrypted_unsafe_path_and_unsupported_method_refused():
    idx_map = m.load_index_map(index([ROW]), submission_year=2023)
    valid_xml = make_return_xml()

    # 1. Central-directory encrypted flag on method=9 refused BEFORE decompression (even with garbage payload)
    enc_cd = _build_custom_zip(
        [{"name": OID + "_public.xml", "raw": valid_xml, "payload": b"\xff\xff", "method": 9, "flag_bits": 1}]
    )
    enc_stream = m.iter_archive_returns(BytesIO(enc_cd), index_by_oid=idx_map, archive_sha256="sha256:" + "6" * 64)
    enc_items = list(enc_stream)
    assert len(enc_items) == 1 and isinstance(enc_items[0], m.IRS990Anomaly)
    assert enc_items[0].reason == "encrypted_member"
    with pytest.raises(m.IRS990Error, match="encrypted"):
        m.read_selected_returns(BytesIO(enc_cd), filings=[filing()], archive_sha256="sha256:" + "6" * 64)

    # 2. Local-only encrypted flag spoof (CD flag_bits=0, local_flags=1) fails closed
    enc_local = _build_custom_zip(
        [{"name": OID + "_public.xml", "raw": valid_xml, "method": 9, "flag_bits": 0, "local_flags": 1}]
    )
    with pytest.raises(m.IRS990Error, match="malformed or incomplete"):
        list(m.iter_archive_returns(BytesIO(enc_local), index_by_oid=idx_map, archive_sha256="sha256:" + "6" * 64))

    # 3. Zip-slip member path on method=9 refused BEFORE decompression
    slip = _build_custom_zip([{"name": f"../evil/{OID}_public.xml", "raw": valid_xml, "payload": b"\xff", "method": 9}])
    slip_items = list(m.iter_archive_returns(BytesIO(slip), index_by_oid=idx_map, archive_sha256="sha256:" + "6" * 64))
    assert len(slip_items) == 1 and isinstance(slip_items[0], m.IRS990Anomaly)
    assert slip_items[0].reason == "unsafe_member_path"

    # 4. Truly unsupported compression method (method=99) fails closed cleanly naming the method
    unsupported = _build_custom_zip([{"name": OID + "_public.xml", "raw": valid_xml, "method": 99}])
    with pytest.raises(m.IRS990Error, match="unsupported ZIP compression method 99"):
        list(m.iter_archive_returns(BytesIO(unsupported), index_by_oid=idx_map, archive_sha256="sha256:" + "6" * 64))
    with pytest.raises(m.IRS990Error, match="unsupported ZIP compression method 99"):
        m.read_selected_returns(BytesIO(unsupported), filings=[filing()], archive_sha256="sha256:" + "6" * 64)
