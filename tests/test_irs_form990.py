"""Bounded IRS selection, streaming index/archive parsing, XML identity, and source-change controls."""

import csv
import hashlib
import json
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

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


def filing(row=None):
    target = ROW if row is None else row
    return m.read_index(index([target]), submission_year=2023, object_ids=[target["OBJECT_ID"]])[0]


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
        f"    <Filer><EIN>{ein}</EIN></Filer>\n"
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
