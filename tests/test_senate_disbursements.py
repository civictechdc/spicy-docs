"""Full-report ledger reading against independently reviewed original-page excerpts."""

import hashlib
import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from spicy_docs.reading import senate_disbursements as reader
from spicy_docs.reading.senate_disbursements import iter_senate_disbursements_pages

FIXTURES = Path(__file__).parent / "fixtures/senate_expenditures"
PROVENANCE = json.loads((FIXTURES / "ledger-review-provenance.json").read_text())["excerpts"]


def read(name):
    source = next(item for item in PROVENANCE if item["file"] == name)
    body = (FIXTURES / name).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["sha256"]
    pages = iter_senate_disbursements_pages(
        body, source_page_numbers={i: number for i, number in enumerate(source["original_pages"], 1)}
    )
    return {page["source_page"]: page for page in pages}


def test_historical_payroll_blank_dates_disjoint_service_notes_and_signed_summary_roles():
    pages = read("2011-ledger-review.pdf")
    page = pages[102]
    assert page["context"]["office"] == "MINORITY POLICY COMMITTEE (R)"
    assert page["context"]["funding_year"] == "2011"
    payroll = [row for row in page["records"] if row["row_kind"] == "payroll"]
    assert len(payroll) == 20
    assert sum(Decimal(row["amount"]) for row in payroll) == Decimal("799847.85")
    assert all(
        row["document"] is row["date_posted"] is row["service_start"] is row["service_end"] is None for row in payroll
    )
    totals = [row for row in page["records"] if row["row_kind"] == "subtotal"]
    assert [row["amount"] for row in totals] == ["799847.85", "799847.85"]
    # The top summary has the opposite sign and remains outside the payment grid.
    assert "-799,847.85" in page["text"]
    vincent = next(row for row in pages[500]["records"] if row["payee"] == "VINCENT, TRUDY A")
    assert vincent["amount"] == "4889.92"
    assert vincent["description"] == "CHIEF OF STAFF FROM APR. 25 TO MAY. 2 AND FROM SEP. 28"
    assert vincent["service_start"] is vincent["service_end"] is None


def test_priced_continuations_and_long_itineraries_keep_every_amount_and_word():
    old = read("2011-ledger-review.pdf")[1500]
    rows = [row for row in old["records"] if row["document"] == "DMEN21100208"]
    assert [row["amount"] for row in rows] == ["8.46", "290.19"]
    assert all(
        (row["date_posted"], row["service_start"], row["service_end"]) == ("2011-04-08", "2011-02-28", "2011-03-27")
        for row in rows
    )
    assert rows[1]["raw_fields"]["document"] == "" and rows[1]["group_origin"] == rows[0]["group_origin"]
    current = read("2019-ledger-review.pdf")[500]
    rows = [row for row in current["records"] if row["document"] == "DBRS21900686"]
    assert [row["amount"] for row in rows] == ["24.30", "285.28", "2127.24"]
    assert sum(Decimal(row["amount"]) for row in rows) == Decimal("2436.82")
    assert all(row["group_notes"].endswith("CODY AND RETURN") and "LUSK," in row["group_notes"] for row in rows)
    assert old["context"]["office"] is None  # The excerpt's gap cannot inherit the previous office.


def test_payroll_and_dated_vendors_share_a_page_without_filling_payroll_dates():
    page = read("2019-ledger-review.pdf")[1500]
    payroll = [row for row in page["records"] if row["row_kind"] == "payroll"]
    travel = [row for row in page["records"] if row["row_kind"] == "transaction"]
    assert (len(payroll), len(travel)) == (21, 18)
    assert (payroll[0]["payee"], payroll[0]["amount"]) == ("LANGEVIN, JOSEF R", "1950.00")
    assert (payroll[-1]["payee"], payroll[-1]["amount"]) == ("MANITSKY, DAVID M", "888.88")
    assert (travel[0]["document"], travel[0]["service_start"], travel[0]["amount"]) == (
        "DLEH21900274",
        "2019-03-05",
        "10.26",
    )


def test_no_year_annotation_and_wrapped_office_titles_retain_source_context():
    pages = read("2021-no-year-context-review.pdf")
    assert pages[306]["context"]["office"] == "CARES ACT EMERG. APPROP. P.L. 116-136"
    assert pages[306]["context"]["appropriation_title"] == "MISCELLANEOUS ITEMS"
    assert pages[307]["context"]["office"] == pages[306]["context"]["office"]
    assert pages[307]["context_basis"] == "contiguous_printed_section"
    assert pages[323]["context"]["office"] == "SECRETARY - FINANCIAL SYSTEM MODERNIZATION"
    assert pages[323]["context"]["appropriation_title"] == "SECRETARY OF THE SENATE"
    assert all(page["context"]["funding_year"] == "X" for page in pages.values())
    assert all(page["context"]["funding_year_end"] is None for page in pages.values())
    assert all("office_context_unresolved" not in page["issues"] for page in pages.values())


def test_revolving_funding_keeps_x_and_the_printed_office():
    pages = read("2021-revolving-context-review.pdf")
    assert all(page["context"]["funding_year"] == "X" and page["context"]["office"] for page in pages.values())
    assert all("office_context_unresolved" not in page["issues"] for page in pages.values())
    assert all("REVOLVING" in page["text"] for page in pages.values())


def test_centered_wrapped_names_keep_fragments_without_filling_genuine_blank_payees():
    cases = json.loads((FIXTURES / "wrapped-payroll-expectations.json").read_text())["cases"]
    outputs = {name: read(name) for name in {case["file"] for case in cases}}
    for case in cases:
        page = outputs[case["file"]][case["source_page"]]
        matches = [row for row in page["records"] if all(row[key] == value for key, value in case["expected"].items())]
        assert len(matches) == case["expected_occurrences"], case
        if case["classification"] == "wrapped_payroll":
            (row,) = matches
            assert row["row_kind"] == "payroll" and row["raw_fields"]["payee"] == ""
            assert row["payee_origin"]["rule"] == "centered-two-line-payee"
            fragment_lines = [line for line in page["lines"] if line["line"] in row["payee_origin"]["source_lines"]]
            assert len(fragment_lines) == 2 and all(line["role"] == "payee_fragment" for line in fragment_lines)
        else:
            assert all(row["payee_origin"] is None for row in matches)


def test_independently_reviewed_date_sequences_repair_only_qualified_occurrences(monkeypatch):
    cases = json.loads((FIXTURES / "six-date-repair-expectations.json").read_text())["cases"]
    sources = {case["file"]: next(item for item in PROVENANCE if item["file"] == case["file"]) for case in cases}
    rules = deepcopy(reader._DATE_REPAIRS)
    for rule in rules:
        for source in sources.values():
            if rule["source_sha256"] == source["original_sha256"]:
                rule.update(source_sha256=source["sha256"], source_byte_size=source["bytes"])
    before = {name: read(name) for name in sources}
    monkeypatch.setattr(reader, "_DATE_REPAIRS", rules)
    after = {name: read(name) for name in sources}
    repaired = 0
    for case in cases:
        rows = [
            row for row in after[case["file"]][case["source_page"]]["records"] if row["document"] == case["document"]
        ]
        assert [row["amount"] for row in rows] == case["amounts"]
        assert rows[0]["raw_fields"][case["field"]] == case["raw_before"]
        assert all(row[case["field"]] == case["normalized_after"] and len(row["repairs"]) == 1 for row in rows)
        assert all("reversed_service_dates" not in row["issues"] for row in rows)
        repaired += len(rows)
    assert repaired == 8
    for name in sources:
        for number, page in after[name].items():
            previous = before[name][number]
            assert len(page["records"]) == len(previous["records"])
            for old, new in zip(previous["records"], page["records"], strict=True):
                assert all(
                    old[key] == new[key] for key in ("raw_fields", "amount", "document", "payee", "group_origin")
                )
                if not new["repairs"]:
                    assert old == new


def test_dated_wrapped_vendors_keep_vouchers_continuations_and_genuine_blanks():
    cases = json.loads((FIXTURES / "followup-expectations.json").read_text())["names"]
    outputs = {name: read(name) for name in {case["file"] for case in cases}}
    for case in cases:
        page = outputs[case["file"]][case["source_page"]]
        (row,) = [row for row in page["records"] if row["line"] == case["line"]]
        assert row["payee"] == case["expected_payee"], case
        for key in ("document", "amount", "raw_fields", "row_kind", "word_indices", "group_origin"):
            assert row[key] == case[key], (case, key)
        assert row["raw_fields"]["payee"] == ""
        if row["payee"] is None:
            assert row["payee_origin"] is None
        else:
            origin = row["payee_origin"]
            assert origin["source_page"] == case["source_page"]
            fragments = [line for line in page["lines"] if line["line"] in origin["source_lines"]]
            assert len(fragments) == 2
            assert all(line["role"] == "payee_fragment" for line in fragments)
            assert " ".join(line["cells"]["payee"] for line in fragments) == row["payee"]


def test_corroborated_followup_dates_preserve_all_other_values(monkeypatch):
    cases = json.loads((FIXTURES / "followup-expectations.json").read_text())["dates"]
    names = {case["file"] for case in cases}
    sources = [source for source in PROVENANCE if source["file"] in names]
    rules = deepcopy(reader._DATE_REPAIRS)
    for rule in rules:
        for source in sources:
            if rule["source_sha256"] == source["original_sha256"]:
                rule.update(source_sha256=source["sha256"], source_byte_size=source["bytes"])
    before = {name: read(name) for name in names}
    monkeypatch.setattr(reader, "_DATE_REPAIRS", rules)
    after = {name: read(name) for name in names}
    expected = {(case["file"], case["source_page"], case["line"]): case for case in cases}
    changed = set()
    for name in names:
        for page_number, page in after[name].items():
            for old, new in zip(before[name][page_number]["records"], page["records"], strict=True):
                key = (name, page_number, new["line"])
                if key not in expected:
                    assert old == new
                    continue
                case = expected[key]
                assert new["raw_fields"] == old["raw_fields"] == case["raw_fields"]
                assert new["group_origin"] == old["group_origin"] == case["group_origin"]
                changed.add(key)
                fields = {change["field"] for change in case["changes"]}
                for field in old.keys() - fields - {"issues", "repairs"}:
                    assert old[field] == new[field]
                for change in case["changes"]:
                    assert old[change["field"]] == change["before"]
                    assert new[change["field"]] == change["after"]
                assert len(new["repairs"]) == 1
                assert "reversed_service_dates" not in new["issues"]
    assert changed == set(expected)


@pytest.mark.parametrize("name", [entry["file"] for entry in PROVENANCE])
def test_every_native_word_has_one_primary_coverage_location(name):
    for page in read(name).values():
        observed = [index for line in page["lines"] for index in line["word_indices"]]
        observed.extend(page["outside_ledger_word_indices"])
        assert sorted(observed) == list(range(len(page["words"])))
        assert len(observed) == len(set(observed))


def test_source_dates_with_missing_digits_remain_explicit_until_qualified():
    page = read("2019-ledger-review.pdf")[788]
    row = next(row for row in page["records"] if row["document"] == "DCSS20190080")
    assert row["raw_fields"]["service_start"] == "08/27/201"
    assert row["service_start"] is None
    assert "invalid_service_start" in row["issues"]


def test_qualified_date_repairs_preserve_raw_cells_and_independent_trip_evidence(monkeypatch):
    source = next(item for item in PROVENANCE if item["file"] == "2019-ledger-review.pdf")
    rules = deepcopy(reader._DATE_REPAIRS)
    for rule in rules:
        rule.update(source_sha256=source["sha256"], source_byte_size=source["bytes"])
    # Only the mechanics test qualifies the excerpt; ordinary excerpt replay
    # above keeps the malformed date because the full source digest differs.
    monkeypatch.setattr(reader, "_DATE_REPAIRS", rules)
    pages = read(source["file"])
    for number, amount in ((788, "338.60"), (800, "30.00")):
        row = next(row for row in pages[number]["records"] if row["document"] == "DCSS20190080")
        assert row["amount"] == amount and row["service_start"] == "2019-08-27"
        assert row["raw_fields"]["service_start"] == "08/27/201"
        assert row["issues"] == [] and len(row["repairs"]) == 1
        assert row["repairs"][0]["corroborating_trip_witness"]["document"] == "DCSS21900678"
    rules[0]["raw_fields"]["amount"] = "338.61"
    with pytest.raises(ValueError, match="exact reviewed source row"):
        read(source["file"])


def test_no_year_accounts_and_subtotals_preserve_context_and_continuing_vouchers():
    pages = read("2011-ledger-review.pdf")
    no_year = pages[282]
    assert (no_year["context"]["office"], no_year["context"]["funding_year"]) == (
        "SECRETARY OF THE SENATE - (LIS PROJECT)",
        "X",
    )
    purchases = [row for row in no_year["records"] if row["row_kind"] == "transaction"]
    assert [(row["document"], row["amount"]) for row in purchases] == [
        ("V21100012138", "1015.00"),
        ("V21100012138", "3980.00"),
    ]
    assert purchases[1]["raw_fields"]["document"] == ""
    committee = pages[2104]["context"]
    assert committee["office"] == "AGRICULTURE, NUTRITION & FORESTRY"
    assert committee["account_label"] == "AGRICULTURE, NUTR & FOR S.RES.73D(111TH)"
    assert committee["funding_year"] is None
    components = {row["description"]: row for row in pages[133]["records"] if row["row_kind"] == "subtotal"}
    assert components["OTHER PERSONNEL COMPENSATION"]["amount"] == "19068.81"
    assert components["RE-EMPLOYED ANNUITANTS"]["amount"] == "6924.00"
    assert components["NET PAYROLL EXPENSES"]["amount"] == "9649303.31"


def test_source_page_mapping_cannot_invent_repeated_original_pages():
    body = (FIXTURES / PROVENANCE[0]["file"]).read_bytes()
    with pytest.raises(ValueError, match="uniquely name"):
        list(iter_senate_disbursements_pages(body, source_page_numbers={number: 102 for number in range(1, 7)}))


def test_short_payroll_tables_keep_both_category_and_net_totals():
    page = read("2021-short-ledger-review.pdf")[73]
    assert page["status"] == "ledger_read"
    assert [(row["row_kind"], row["description"], row["amount"]) for row in page["records"]] == [
        ("subtotal", "PERSONNEL COMP. FULL-TIME PERMANENT", "1399946.58"),
        ("subtotal", "Net Payroll Expenses", "1399946.58"),
    ]


def test_margin_page_labels_preserve_office_context_past_pdf_text_order_artifacts():
    pages = read("2020-apr-ledger-context-review.pdf")
    assert pages[780]["context"]["printed_page"] == "B-764"
    assert pages[780]["context"]["appropriation_title"] == "SENATORS OFFICIAL PERSONNEL AND OFFICE EXPENSE ACCOUNT"
    assert pages[781]["context"]["office"] == "SENATOR MAGGIE HASSAN"
    assert pages[781]["context_origin"]["origin_source_page"] == 780
    assert pages[789]["context"]["office"] == "SENATOR JOSH HAWLEY"
    assert pages[790]["context"]["office"] == "SENATOR JOSH HAWLEY"


def test_committee_resolution_without_a_funding_year_is_explicit_office_context():
    pages = read("2020-oct-committee-review.pdf")
    assert pages[1580]["context"]["office"] == "AGRICULTURE, NUTR &FOR S.RES.70B(117TH)"
    assert pages[1580]["context"]["funding_year"] is None
    assert pages[1580]["context_origin"]["origin_source_page"] == 1579


def _image_context_fixture(monkeypatch):
    evidence = json.loads((FIXTURES / "image-context-expectations.json").read_text())
    body = (FIXTURES / evidence["fixture"]).read_bytes()
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    assert digest == evidence["fixture_sha256"]
    rules = deepcopy(reader._CONTEXT_REPAIRS)
    assert {rule["source_page"] for rule in rules} == {353, 354, 355}
    for rule in rules:
        assert rule["source_sha256"] == evidence["original"]["sha256"]
        assert rule["source_byte_size"] == evidence["original"]["bytes"]
        assert rule["independent_review"] == evidence["raw_review"]
        assert rule["field_meaning_review"] == evidence["field_meaning_review"]
        assert rule["context_after"] == evidence["context"]
        rule.update(source_sha256=digest, source_byte_size=len(body))
    monkeypatch.setattr(reader, "_CONTEXT_REPAIRS", rules)
    mapping = dict(enumerate(evidence["original_pages"], 1))
    return body, mapping, evidence


def test_reviewed_image_context_fills_exact_continuations_without_changing_native_records(monkeypatch):
    body, mapping, evidence = _image_context_fixture(monkeypatch)
    pages = {p["source_page"]: p for p in iter_senate_disbursements_pages(body, source_page_numbers=mapping)}
    assert pages[351]["context"]["funding_year"] == "2019"
    assert pages[352]["records"] == [] and pages[352]["context"]["office"] is None
    assert pages[356]["context"]["funding_year"] == "2021"
    assert pages[356]["context_basis"] == "printed_on_page"
    for number, count in evidence["expected_page_counts"].items():
        page = pages[int(number)]
        assert len(page["records"]) == count
        assert {key: page["context"][key] for key in evidence["context"]} == evidence["context"]
        assert page["context_basis"] == "reviewed_image_section"
        assert page["context_origin"]["origin_source_page"] == 352
        assert page["context_origin"]["origin_word_indices"] == []
        assert page["context_origin"]["source_kind"] == "reviewed_page_image"
        assert "office_context_unresolved" not in page["issues"]
    first = pages[353]["records"][0]
    for key in ("document", "date_posted", "payee", "service_start", "service_end", "description", "amount"):
        assert first[key] == evidence["first_transaction"][key]
    assert first["group_origin"]["source_page"] == 353
    monkeypatch.setattr(reader, "_CONTEXT_REPAIRS", [])
    for baseline in iter_senate_disbursements_pages(body, source_page_numbers=mapping):
        actual = deepcopy(pages[baseline["source_page"]])
        if baseline["source_page"] in {353, 354, 355}:
            assert baseline["context_basis"] == "unresolved"
            for key in ("context", "context_basis", "context_origin", "issues"):
                actual[key] = baseline[key]
        assert actual == baseline


@pytest.mark.parametrize(
    ("field", "wrong"),
    [
        ("source_byte_size", 1),
        ("printed_page", "B-338"),
        ("native_text_sha256", "sha256:" + "0" * 64),
        ("record_count", 45),
        ("first_raw_fields", {}),
        ("last_raw_fields", {}),
    ],
)
def test_reviewed_image_context_refuses_changed_page_evidence(monkeypatch, field, wrong):
    body, mapping, _ = _image_context_fixture(monkeypatch)
    reader._CONTEXT_REPAIRS[0][field] = wrong
    with pytest.raises(ValueError, match="exact reviewed continuation"):
        list(iter_senate_disbursements_pages(body, source_page_numbers=mapping))


def test_image_context_corrections_do_not_apply_to_an_unqualified_original():
    evidence = json.loads((FIXTURES / "image-context-expectations.json").read_text())
    body = (FIXTURES / evidence["fixture"]).read_bytes()
    mapping = dict(enumerate(evidence["original_pages"], 1))
    pages = {p["source_page"]: p for p in iter_senate_disbursements_pages(body, source_page_numbers=mapping)}
    assert all(pages[n]["context_basis"] == "unresolved" for n in (353, 354, 355))
    assert all("office_context_unresolved" in pages[n]["issues"] for n in (353, 354, 355))


@pytest.mark.parametrize(
    ("name", "first", "last", "count", "salary", "annuitants"),
    [
        ("2011-ledger-review.pdf", 2301, 2304, 102, "8831295.88", "REEMPLOYED ANNUITANT"),
        ("2019-ledger-review.pdf", 2543, 2545, 101, "8835405.84", "REEMPLOYED ANNUITANTS"),
    ],
)
def test_compensation_headers_and_payroll_reconcile_to_printed_salary_subtotal(
    name, first, last, count, salary, annuitants
):
    pages = read(name)
    selected = [pages[number] for number in range(first, last + 1)]
    assert all(page["context"]["office"] == "COMPENSATION OF MEMBERS" for page in selected)
    rows = [row for page in selected for row in page["records"]]
    payroll = [row for row in rows if row["row_kind"] == "payroll"]
    assert len(payroll) == count
    assert sum(Decimal(row["amount"]) for row in payroll) == Decimal(salary)
    totals = {row["description"]: row for row in rows if row["row_kind"] == "subtotal"}
    salary_label = "PERSONNEL COMPENSATION" if name.startswith("2011") else "PERSONNEL COMP. FULL-TIME PERMANENT"
    assert totals[salary_label]["amount"] == salary
    assert annuitants in totals
    assert Decimal(totals["NET PAYROLL EXPENSES"]["amount"]) > Decimal(salary)
    assert all(row["document"] is None and row["group_origin"] is None for row in totals.values())
    if name.startswith("2011"):
        assert pages[first]["label_reading"] == "positioned_glyphs_without_exact_overprints"
        assert "DOCUM" in {word["text"] for word in pages[first]["words"]}
        by_name = {row["payee"]: row for row in payroll}
        assert by_name["ENSIGN, JOHN E"]["amount"] == "15950.00"
        assert by_name["HELLER, DEAN"]["description"] == "SENATOR from 05/10/2011"
        assert by_name["NELSON, BILL"]["amount"] == "76746.00"
