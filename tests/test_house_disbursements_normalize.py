"""House corrections require evidence; normalization keeps amounts, IDs and row identity exact."""

import csv
import hashlib
import io
import json
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.sources import house_disbursements_repairs as repairs
from spicy_docs.sources.house_disbursements import HouseDisbursementsSourceError, parse_house_disbursements_csv
from spicy_docs.sources.house_disbursements_normalize import (
    normalize_house_disbursements,
    write_normalized_house_disbursements,
)

FIXTURES = Path(__file__).parent / "fixtures" / "house_disbursements"
EVIDENCE = json.loads((FIXTURES / "approved-corrections.json").read_text())
APPROVED = [case for case in EVIDENCE if case["decision"] == "supported_correction"]
PATTERNS = json.loads((FIXTURES / "pattern-corrections.json").read_text())
INVENTORY = json.loads((FIXTURES / "inventory-corrections.json").read_text())


def parsed(name):
    encoding = "cp1252" if name in {"2016-q1-detail.csv", "2019-q1-detail.csv"} else "utf-8-sig"
    return parse_house_disbursements_csv(
        (FIXTURES / name).read_bytes(), kind="detail" if "detail" in name else "summary", encoding=encoding
    )


def case_body(case):
    name = "2021-q1-detail.csv" if case["case"].startswith("wittman") else "2026-q2-detail.csv"
    header = (FIXTURES / name).read_bytes().splitlines(keepends=True)[0]
    return header + case["original_record"].encode("ascii"), len(header)


def qualify_excerpt(monkeypatch, case):
    """Test repair mechanics with a deliberately injected pin; production does not approve excerpts."""
    body, offset = case_body(case)
    _, rules = repairs._REPAIRS["sha256:" + case["source_sha256"]]
    rule = next(rule for rule in rules if rule.record_number == case["record_number"])
    assert rule.row_sha256 == case["row_sha256"]
    assert rule.evidence_sha256 == "sha256:" + case["pdf_sha256"]
    assert rule.evidence_url == case["pdf_url"]
    assert (rule.pdf_page, rule.printed_page) == (case["pdf_page"], case["printed_page"])
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    monkeypatch.setitem(repairs._REPAIRS, digest, (len(body), (replace(rule, record_number=2, byte_offset=offset),)))
    return body


@pytest.mark.parametrize("case", APPROVED, ids=lambda case: case["case"])
def test_pdf_confirmed_correction_retains_original_cells_and_exact_evidence(monkeypatch, case):
    body = qualify_excerpt(monkeypatch, case)
    result = parse_house_disbursements_csv(body, kind="detail")
    assert result.source_sha256 == "sha256:" + hashlib.sha256(body).hexdigest()
    assert result.parsed_sha256 != result.source_sha256
    assert result.byte_size == len(body)
    assert result.rows[0].original_cells == tuple(next(csv.reader([case["original_record"]])))
    assert result.repairs[0].original_record == case["original_record"]
    if case["expected_cells"] is not None:
        assert list(result.rows[0].cells) == case["expected_cells"]
    year, quarter = (2021, 1) if case["case"].startswith("wittman") else (2026, 2)
    row = next(normalize_house_disbursements(result, report_year=year, report_quarter=quarter))
    for key, expected in case["expected_values"].items():
        key = key.replace("perform_start_date", "service_start_date").replace("perform_end_date", "service_end_date")
        assert row.values[key] == expected
    assert row.repairs == result.repairs
    assert not row.issues
    if case["case"].startswith("wittman"):
        assert row.values["document"] == "1382452"  # Do not infer padding from PDF voucher formatting.


@pytest.mark.parametrize("case", APPROVED, ids=lambda case: case["case"])
def test_unqualified_excerpt_or_changed_file_never_inherits_repair(case):
    body, _ = case_body(case)
    readable, original_sha, parsed_sha, receipt = repairs.prepare_house_disbursements_csv(body)
    assert readable is body
    assert original_sha == parsed_sha
    assert receipt == ()
    assert repairs.prepare_house_disbursements_csv(body + b"\r\n")[3] == ()
    if case["case"].startswith("wittman"):
        with pytest.raises(HouseDisbursementsSourceError, match="unnamed"):
            parse_house_disbursements_csv(body, kind="detail")
    else:
        row = next(
            normalize_house_disbursements(
                parse_house_disbursements_csv(body, kind="detail"), report_year=2026, report_quarter=2
            )
        )
        assert row.values["service_start_date"] is None
        assert "invalid_date" in {issue.code for issue in row.issues}


def test_qualified_pin_also_checks_size_position_and_exact_original_record(monkeypatch):
    body = qualify_excerpt(monkeypatch, APPROVED[0])
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    size, rules = repairs._REPAIRS[digest]
    monkeypatch.setitem(repairs._REPAIRS, digest, (size, (replace(rules[0], byte_offset=1),)))
    with pytest.raises(ValueError, match="coordinates"):
        repairs.prepare_house_disbursements_csv(body)
    monkeypatch.setitem(repairs._REPAIRS, digest, (size + 1, rules))
    with pytest.raises(ValueError, match="size"):
        repairs.prepare_house_disbursements_csv(body)


@pytest.mark.parametrize("case", INVENTORY["cases"], ids=lambda case: case["id"])
def test_full_inventory_manual_expectations_and_literal_vendor_text(monkeypatch, case):
    source = INVENTORY["sources"][case["source_id"]]
    wire = source["encoding"].removesuffix("-sig")
    header = source["original_header"].encode(wire)
    original = case["original_record"].encode(wire)
    assert "sha256:" + hashlib.sha256(header).hexdigest() == source["header_sha256"]
    assert hashlib.sha256(original).hexdigest() == case["row_sha256"]
    body = header + original
    if case["structural_repair"]:
        # The production rule must refuse an excerpt. Only the mechanics test
        # binds these independently reviewed bytes to a deliberately local pin.
        with pytest.raises(HouseDisbursementsSourceError, match="unnamed"):
            parse_house_disbursements_csv(body, kind="detail", encoding=source["encoding"])
        size, rules = repairs._REPAIRS[source["source_sha256"]]
        rule = next(item for item in rules if item.record_number == case["record_number"])
        assert size == source["byte_size"] and rule.byte_offset == case["byte_offset"]
        assert rule.row_sha256 == case["row_sha256"]
        assert rule.evidence_sha256 == case["pdf_witness"]["source_sha256"]
        assert rule.pdf_page == case["pdf_witness"]["pdf_page"]
        local_sha = "sha256:" + hashlib.sha256(body).hexdigest()
        monkeypatch.setitem(
            repairs._REPAIRS, local_sha, (len(body), (replace(rule, record_number=2, byte_offset=len(header)),))
        )
    table = parse_house_disbursements_csv(body, kind="detail", encoding=source["encoding"])
    if case["structural_repair"]:
        assert list(table.rows[0].cells) == case["expected_cells"]
        assert table.rows[0].original_cells == tuple(next(csv.reader([case["original_record"]])))
    _, year, quarter, _ = case["source_id"].split("-")
    row = next(normalize_house_disbursements(table, report_year=int(year), report_quarter=int(quarter[1:])))
    for field, expected in case["expected"].items():
        assert (row.row_kind if field == "row_kind" else row.values[field]) == expected


def test_legacy_fields_ids_padding_and_duplicate_occurrences_normalize_without_loss():
    table = parsed("2019-q1-detail.csv")
    rows = list(normalize_house_disbursements(table, report_year=2019, report_quarter=1))
    assert rows[0].values["document"] == "01087620"
    assert rows[0].values["transaction_date"] == "2019-02-28"
    assert rows[0].values["organization_code"] is None
    assert rows[0].values["amount"] == "32.76"
    assert all(value is None or value == value.strip() for row in rows for value in row.values.values())
    assert len(rows) == len(table.rows)
    assert [row.record_number for row in rows] == [row.record_number for row in table.rows]
    table = parsed("2026-q2-detail.csv")
    rows = list(normalize_house_disbursements(table, report_year=2026, report_quarter=2))
    assert len({row.record_number for row in rows}) == len(rows)
    assert len({json.dumps(row.values, sort_keys=True) for row in rows}) < len(rows)
    assert {row.row_kind for row in rows} >= {"transaction", "subtotal", "organization_total"}


def test_bishop_excerpt_without_qualified_pattern_evidence_keeps_original_and_issue():
    case = next(case for case in EVIDENCE if case["case"] == "bishop_service_end_unresolved")
    body, _ = case_body(case)
    row = next(
        normalize_house_disbursements(
            parse_house_disbursements_csv(body, kind="detail"), report_year=2026, report_quarter=2
        )
    )
    assert row.values["service_start_date"] == "2026-04-16"
    assert row.values["service_end_date"] == "2016-04-16"
    assert row.values["amount"] == "-41.67"
    assert row.repairs == ()
    assert "reversed_service_dates" in {issue.code for issue in row.issues}


@pytest.mark.parametrize("case", PATTERNS["corrections"], ids=lambda case: case["case"])
def test_reviewed_patterns_correct_only_target_cells_and_keep_all_companion_records(monkeypatch, case):
    record = PATTERNS["records"][case["record"]]
    source = PATTERNS["sources"][record["file"]]
    size, rules = repairs._REPAIRS[source["source_sha256"]]
    rule = next(rule for rule in rules if rule.record_number == record["record_number"])
    selected = {rule.record_number, *rule.depends_on_records}
    selected_rules = [item for item in rules if item.record_number in selected]
    expected_cases = {
        PATTERNS["records"][item["record"]]["record_number"]: item
        for item in PATTERNS["corrections"]
        if PATTERNS["records"][item["record"]]["file"] == record["file"]
        and PATTERNS["records"][item["record"]]["record_number"] in selected
    }
    keys = sorted(
        {
            key
            for key in {
                case["record"],
                *case["evidence_records"],
                *(f"{record['file']}:{number}" for number in rule.depends_on_records),
            }
            if PATTERNS["records"][key]["file"] == record["file"]
        },
        key=lambda key: PATTERNS["records"][key]["record_number"],
    )
    encoding = source["encoding"]
    wire_encoding = encoding.removesuffix("-sig")
    header = source["original_header"].encode(wire_encoding)
    fragments = [PATTERNS["records"][key]["original_record"].encode(wire_encoding) for key in keys]
    target = keys.index(case["record"])
    body = header + b"".join(fragments)
    assert size == source["byte_size"]
    assert rule.byte_offset == record["byte_offset"]
    assert rule.row_sha256 == record["row_sha256"] == hashlib.sha256(fragments[target]).hexdigest()
    assert rule.evidence_kind == case["evidence_kind"]
    assert rule.reason == case["reason"]
    assert rule.confidence == case["confidence"]
    assert rule.evidence_records == tuple(
        repairs.HouseDisbursementsEvidenceRecord(
            PATTERNS["sources"][PATTERNS["records"][key]["file"]]["source_sha256"],
            PATTERNS["sources"][PATTERNS["records"][key]["file"]]["url"],
            PATTERNS["records"][key]["record_number"],
            "sha256:" + PATTERNS["records"][key]["row_sha256"],
        )
        for key in case["evidence_records"]
    )
    pdf = case.get("pdf_evidence")
    if pdf:
        assert rule.evidence_sha256 == "sha256:" + pdf["sha256"]
        assert rule.evidence_url == pdf["url"]
        assert (rule.pdf_page, rule.printed_page) == (pdf["pdf_page"], pdf["printed_page"])
    else:
        assert rule.evidence_sha256 == source["source_sha256"]
        assert rule.evidence_url == source["url"]
        assert rule.pdf_page is rule.printed_page is None
    assert rule.supporting_documents == tuple(
        repairs.HouseDisbursementsEvidenceDocument(**document) for document in case["supporting_documents"]
    )
    assert rule.depends_on_records == tuple(case["depends_on_records"])
    assert repairs.prepare_house_disbursements_csv(body, encoding=encoding)[3] == ()
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    positions = {PATTERNS["records"][key]["record_number"]: index for index, key in enumerate(keys)}
    local_rules = tuple(
        replace(
            item,
            record_number=positions[item.record_number] + 2,
            byte_offset=len(header) + sum(len(fragment) for fragment in fragments[: positions[item.record_number]]),
            depends_on_records=tuple(positions[number] + 2 for number in item.depends_on_records),
        )
        for item in selected_rules
    )
    if rule.depends_on_records:
        monkeypatch.setitem(repairs._REPAIRS, digest, (len(body), (local_rules[-1],)))
        with pytest.raises(ValueError, match="allocation corrections"):
            parse_house_disbursements_csv(body, kind="detail", encoding=encoding)
    monkeypatch.setitem(repairs._REPAIRS, digest, (len(body), local_rules))
    table = parse_house_disbursements_csv(body, kind="detail", encoding=encoding)
    assert len(table.rows) == len(keys)
    for index, row in enumerate(table.rows):
        expected = next(csv.reader([PATTERNS["records"][keys[index]]["original_record"]]))
        expected_case = expected_cases.get(PATTERNS["records"][keys[index]]["record_number"])
        if expected_case is not None:
            assert row.original_cells == tuple(expected)
            for change in expected_case["changes"]:
                assert expected[change["column_index_0based"]] == change["before"]
                expected[change["column_index_0based"]] = change["after"]
        else:
            assert row.original_cells is None
        assert row.cells == tuple(expected)
    rows = list(
        normalize_house_disbursements(table, report_year=int(record["file"][:4]), report_quarter=int(record["file"][6]))
    )
    for change in case["changes"]:
        field = {"PERFORM START DT": "service_start_date", "PERFORM END DT": "service_end_date"}[change["field"]]
        assert rows[target].values[field] == change["normalized_after"]
    assert rows[target].repairs[0].evidence_kind == case["evidence_kind"]
    assert not {"invalid_date", "reversed_service_dates"}.intersection(issue.code for issue in rows[target].issues)


@pytest.mark.parametrize("case", PATTERNS["unresolved"], ids=lambda case: case["record"])
def test_unresolved_review_cases_remain_visible_without_invented_corrections(monkeypatch, case):
    record = PATTERNS["records"][case["record"]]
    name = record["file"]
    source = PATTERNS["sources"][name]
    encoding = source["encoding"]
    wire_encoding = encoding.removesuffix("-sig")
    header = source["original_header"].encode(wire_encoding)
    table = parse_house_disbursements_csv(
        header + record["original_record"].encode(wire_encoding),
        kind="detail",
        encoding=encoding,
    )
    row = next(normalize_house_disbursements(table, report_year=int(name[:4]), report_quarter=int(name[6])))
    assert row.reviews == ()  # A changed file or excerpt cannot inherit a full-source review note.
    review = repairs.HouseDisbursementsDateReview(
        2, "sha256:" + record["row_sha256"], case["reason"], case.get("proposal")
    )
    monkeypatch.setitem(repairs._DATE_REVIEWS, table.source_sha256, {2: review})
    row = next(normalize_house_disbursements(table, report_year=int(name[:4]), report_quarter=int(name[6])))
    assert table.rows[0].cells == tuple(next(csv.reader([record["original_record"]])))
    assert row.repairs == ()
    assert row.reviews == (review,)
    assert "reviewed_unresolved_dates" in {issue.code for issue in row.issues}
    if review.proposal:
        fields = {"PERFORM START DT": "service_start_date", "PERFORM END DT": "service_end_date"}
        for change in review.proposal["changes"]:
            assert row.values[fields[change["field"]]] == change["normalized_before"]
        output, audit = io.StringIO(), io.StringIO()
        receipt = write_normalized_house_disbursements(
            table, output, audit=audit, report_year=int(name[:4]), report_quarter=int(name[6])
        )
        exported = next(csv.DictReader(io.StringIO(output.getvalue())))
        assert exported["correction_rules"] == exported["correction_confidence"] == ""
        assert receipt["repairs"] == []
        assert receipt["date_reviews"][0]["proposal"] == review.proposal
        assert json.loads(audit.getvalue())["reviews"][0]["proposal"] == review.proposal


def test_every_review_evidence_record_reproduces_its_original_byte_hash():
    for source in PATTERNS["sources"].values():
        wire_encoding = source["encoding"].removesuffix("-sig")
        assert (
            "sha256:" + hashlib.sha256(source["original_header"].encode(wire_encoding)).hexdigest()
            == source["header_sha256"]
        )
    for record in PATTERNS["records"].values():
        encoding = PATTERNS["sources"][record["file"]]["encoding"]
        wire_encoding = encoding.removesuffix("-sig")
        assert hashlib.sha256(record["original_record"].encode(wire_encoding)).hexdigest() == record["row_sha256"]


@pytest.mark.parametrize("case", PATTERNS["reviewed_valid_dates"], ids=lambda case: case["record"])
def test_supported_advance_renewals_keep_dates_without_unresolved_notes(case):
    record = PATTERNS["records"][case["record"]]
    source = PATTERNS["sources"][record["file"]]
    assert record["record_number"] not in repairs.reviewed_house_disbursements_dates(source["source_sha256"])
    assert all(rule.record_number != record["record_number"] for rule in repairs._REPAIRS[source["source_sha256"]][1])
    body = (source["original_header"] + record["original_record"]).encode(source["encoding"].removesuffix("-sig"))
    table = parse_house_disbursements_csv(body, kind="detail", encoding=source["encoding"])
    row = next(normalize_house_disbursements(table, report_year=2021, report_quarter=1))
    assert (row.values["service_start_date"], row.values["service_end_date"]) == ("2023-01-01", "2024-12-31")
    assert row.repairs == row.reviews == ()
    assert "service_after_reporting_period" in {issue.code for issue in row.issues}


def test_registry_repairs_and_date_reviews_invariants_and_lockstep():
    registry_keys: set[tuple[str, int]] = set()
    total_reviews = 0
    for source_sha, (_, rules) in repairs._REPAIRS.items():
        offsets = [rule.byte_offset for rule in rules]
        assert offsets == sorted(offsets)
        assert len(offsets) == len(set(offsets))
        repair_records = {rule.record_number for rule in rules}
        assert len(repair_records) == len(rules)
        assert all(rule.confidence == "high" for rule in rules)
        review_map = repairs.reviewed_house_disbursements_dates(source_sha)
        assert repair_records.isdisjoint(review_map)
        registry_keys.update((source_sha, record_number) for record_number in repair_records)
        total_reviews += len(review_map)
    fixture_keys = (
        {("sha256:" + case["source_sha256"], case["record_number"]) for case in APPROVED}
        | {
            (INVENTORY["sources"][case["source_id"]]["source_sha256"], case["record_number"])
            for case in INVENTORY["cases"]
            if case["structural_repair"]
        }
        | {
            (
                PATTERNS["sources"][PATTERNS["records"][case["record"]]["file"]]["source_sha256"],
                PATTERNS["records"][case["record"]]["record_number"],
            )
            for case in PATTERNS["corrections"]
        }
    )
    assert registry_keys == fixture_keys
    assert len(registry_keys) == 216
    assert total_reviews == len(PATTERNS["unresolved"]) == 64
    proposal_count = sum(
        1 for review_map in repairs._DATE_REVIEWS.values() for review in review_map.values() if review.proposal
    )
    assert proposal_count == 7
    for case in PATTERNS["unresolved"]:
        record = PATTERNS["records"][case["record"]]
        source = PATTERNS["sources"][record["file"]]
        review = repairs.reviewed_house_disbursements_dates(source["source_sha256"])[record["record_number"]]
        assert review.row_sha256 == "sha256:" + record["row_sha256"]
        assert review.reason == case["reason"]
        assert review.proposal == case.get("proposal")


@pytest.mark.parametrize(
    ("record_key", "expected_kind", "expected_dates", "expected_amount", "mandatory_witnesses", "expected_doc_host"),
    [
        (
            "2019-q2-detail.csv:77703",
            "recurring-bill",
            ("2019-03-15", "2020-03-15"),
            "224.93",
            {76734, 77702, 85092, 56386, 93560},
            None,
        ),
        (
            "2022-q1-detail.csv:51104",
            "recurring-bill",
            ("2022-01-13", "2022-02-12"),
            "11.99",
            {47199, 51105, 51121, 51259, 51676},
            None,
        ),
        (
            "2024-q2-detail.csv:112660",
            "maintenance-proration",
            ("2024-06-01", "2024-06-07"),
            "21.53",
            {112328, 112329, 73858, 74394, 112658, 112659, 112661, 107931},
            None,
        ),
        (
            "2025-q3-detail.csv:114274",
            "historical-invoice",
            ("2024-11-27", "2024-12-26"),
            "-23.30",
            {118368, 54807, 51042, 89049},
            "foreignaffairs.com",
        ),
        (
            "2018-q4-detail.csv:55085",
            "historical-invoice",
            ("2017-03-01", "2018-02-28"),
            "-50.70",
            {60490, 65660, 53348, 51361},
            "sec.gov",
        ),
        (
            "2020-q3-detail.csv:27830",
            "historical-invoice",
            ("2018-08-29", "2018-08-31"),
            "-158.18",
            {27829, 31624, 31625, 31607, 31612, 40636, 27721},
            None,
        ),
    ],
    ids=["pingree-77703", "huizenga-51104", "vasquez-112660", "waltz-114274", "mccaul-55085", "frankel-27830"],
)
def test_ss_9uvk_promoted_corrections_preserve_raw_literals_and_mandatory_evidence(
    monkeypatch,
    record_key,
    expected_kind,
    expected_dates,
    expected_amount,
    mandatory_witnesses,
    expected_doc_host,
):
    record = PATTERNS["records"][record_key]
    source = PATTERNS["sources"][record["file"]]
    source_sha = source["source_sha256"]
    assert record["record_number"] not in repairs.reviewed_house_disbursements_dates(source_sha)
    rule = next(item for item in repairs._REPAIRS[source_sha][1] if item.record_number == record["record_number"])
    assert rule.evidence_kind == expected_kind
    assert rule.confidence == "high"
    assert mandatory_witnesses <= {item.record_number for item in rule.evidence_records}
    if expected_doc_host is not None:
        assert any(expected_doc_host in doc.url and doc.sha256 for doc in rule.supporting_documents)

    wire = source["encoding"].removesuffix("-sig")
    header = source["original_header"].encode(wire)
    body = header + record["original_record"].encode(wire)
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    monkeypatch.setitem(
        repairs._REPAIRS, digest, (len(body), (replace(rule, record_number=2, byte_offset=len(header)),))
    )
    table = parse_house_disbursements_csv(body, kind="detail", encoding=source["encoding"])
    assert table.rows[0].original_cells == tuple(next(csv.reader([record["original_record"]])))
    output, audit = io.StringIO(newline=""), io.StringIO()
    year, quarter = int(record["file"][:4]), int(record["file"][6])
    receipt = write_normalized_house_disbursements(table, output, audit=audit, report_year=year, report_quarter=quarter)
    exported = next(csv.DictReader(io.StringIO(output.getvalue())))
    assert (exported["service_start_date"], exported["service_end_date"]) == expected_dates
    assert exported["amount"] == expected_amount
    assert exported["correction_confidence"] == "high"
    assert not {"invalid_date", "reversed_service_dates", "long_service_interval", "reviewed_unresolved_dates"} & set(
        filter(None, exported["issue_codes"].split(";"))
    )
    audit_row = json.loads(audit.getvalue())
    assert audit_row["repairs"][0]["original_record"] == record["original_record"]
    assert audit_row["repairs"][0]["evidence_kind"] == expected_kind
    receipt_repairs = receipt["repairs"]
    assert isinstance(receipt_repairs, list)
    assert receipt_repairs[0]["confidence"] == "high"


@pytest.mark.parametrize(
    ("record_key", "raw_dates", "proposed_after", "expected_witness"),
    [
        ("2021-q3-detail.csv:26737", ("2021-03-24", "2021-03-23"), "2022-03-23", 26311),
        ("2019-q3-detail.csv:63640", ("2019-11-19", "2018-11-19"), "2018-11-19", 63567),
    ],
    ids=["delgado-26737", "maloney-63640"],
)
def test_ss_9uvk_recorded_proposals_stay_unapplied_with_raw_dates(
    monkeypatch, record_key, raw_dates, proposed_after, expected_witness
):
    record = PATTERNS["records"][record_key]
    source = PATTERNS["sources"][record["file"]]
    source_sha = source["source_sha256"]
    assert all(rule.record_number != record["record_number"] for rule in repairs._REPAIRS[source_sha][1])
    review = repairs.reviewed_house_disbursements_dates(source_sha)[record["record_number"]]
    assert review.proposal is not None
    assert review.proposal["confidence"] == "moderate"
    assert review.proposal["apply_by_default"] is False
    assert review.proposal["status"] == "unapplied"
    changes = review.proposal["changes"]
    evidence_records = review.proposal["evidence_records"]
    assert isinstance(changes, list) and isinstance(evidence_records, list)
    assert changes[0]["normalized_after"] == proposed_after
    assert any(item["record_number"] == expected_witness for item in evidence_records)

    wire = source["encoding"].removesuffix("-sig")
    body = (source["original_header"] + record["original_record"]).encode(wire)
    table = parse_house_disbursements_csv(body, kind="detail", encoding=source["encoding"])
    monkeypatch.setitem(repairs._DATE_REVIEWS, table.source_sha256, {2: replace(review, record_number=2)})
    output, audit = io.StringIO(newline=""), io.StringIO()
    year, quarter = int(record["file"][:4]), int(record["file"][6])
    receipt = write_normalized_house_disbursements(table, output, audit=audit, report_year=year, report_quarter=quarter)
    exported = next(csv.DictReader(io.StringIO(output.getvalue())))
    assert (exported["service_start_date"], exported["service_end_date"]) == raw_dates
    assert exported["correction_rules"] == exported["correction_confidence"] == ""
    assert "reviewed_unresolved_dates" in exported["issue_codes"].split(";")
    assert receipt["repairs"] == []
    receipt_reviews = receipt["date_reviews"]
    assert isinstance(receipt_reviews, list)
    assert receipt_reviews[0]["proposal"] == review.proposal
    assert json.loads(audit.getvalue())["reviews"][0]["proposal"] == review.proposal


def test_ss_9uvk_farenthold_prose_refresh_keeps_null_proposal():
    record = PATTERNS["records"]["2017-q1-detail.csv:32448"]
    source = PATTERNS["sources"]["2017-q1-detail.csv"]
    source_sha = source["source_sha256"]
    assert all(rule.record_number != 32448 for rule in repairs._REPAIRS[source_sha][1])
    review = repairs.reviewed_house_disbursements_dates(source_sha)[32448]
    assert review.row_sha256 == "sha256:" + record["row_sha256"]
    assert review.proposal is None
    for token in ("E0231325", "E0231336", "786", "35145"):
        assert token in review.reason
    wire = source["encoding"].removesuffix("-sig")
    body = (source["original_header"] + record["original_record"]).encode(wire)
    row = next(
        normalize_house_disbursements(
            parse_house_disbursements_csv(body, kind="detail", encoding=source["encoding"]),
            report_year=2017,
            report_quarter=1,
        )
    )
    assert (row.values["service_start_date"], row.values["service_end_date"]) == ("2018-12-29", "2019-12-28")
    assert row.values["amount"] == "63.50"


def test_summary_negative_zero_and_distinct_ytd_qtd_amounts():
    rows = list(normalize_house_disbursements(parsed("2026-q2-summary.csv"), report_year=2026, report_quarter=2))
    assert (rows[0].values["ytd_amount"], rows[0].values["qtd_amount"]) == ("34998.78", "3274.25")
    assert rows[1].row_kind == "subtotal"
    assert rows[-1].values["ytd_amount"] == "-12.21"
    assert rows[-1].values["qtd_amount"] == "-21.94"
    assert rows[-2].values["qtd_amount"] == "0.00"


def summary_input(ytd, qtd):
    target = io.StringIO(newline="")
    writer = csv.writer(target)
    writer.writerow(["ORGANIZATION", "PROGRAM", "DESCRIPTION", "YTD AMOUNT", "QTD AMOUNT"])
    writer.writerow([" Office ", "   ", "Expense", ytd, qtd])
    return parse_house_disbursements_csv(target.getvalue().encode(), kind="summary")


def test_amounts_never_use_float_rounding_and_blanks_never_become_zero():
    row = next(
        normalize_house_disbursements(
            summary_input("999999999999999999999.91", " "), report_year=2026, report_quarter=2
        )
    )
    assert row.values["ytd_amount"] == "999999999999999999999.91"
    assert row.values["qtd_amount"] is None
    assert row.values["program"] is None
    assert row.values["organization"] == "Office"
    for value in ("NaN", "1.234", "1e3", "(1.00)"):
        row = next(normalize_house_disbursements(summary_input(value, "0"), report_year=2026, report_quarter=2))
        assert row.values["ytd_amount"] is None
        assert row.values["qtd_amount"] == "0.00"
        assert row.issues[0].code == "invalid_amount"
        assert row.issues[0].input_value == value


def test_two_digit_year_policy_is_explicit_not_a_runtime_pivot():
    body, _ = case_body(APPROVED[1])
    body = body.replace(b"14-MAR-0026", b"14-Mar-68")
    table = parse_house_disbursements_csv(body, kind="detail")
    current = next(normalize_house_disbursements(table, report_year=2026, report_quarter=2))
    historic = next(
        normalize_house_disbursements(table, report_year=2026, report_quarter=2, two_digit_year_century=1900)
    )
    assert current.values["service_start_date"] == "2068-03-14"
    assert historic.values["service_start_date"] == "1968-03-14"
    assert "service_after_reporting_period" in {issue.code for issue in current.issues}


def test_csv_export_and_audit_receipt_are_traceable(monkeypatch):
    body = qualify_excerpt(monkeypatch, APPROVED[0])
    table = parse_house_disbursements_csv(body, kind="detail")
    output, audit = io.StringIO(newline=""), io.StringIO()
    receipt = write_normalized_house_disbursements(table, output, audit=audit, report_year=2021, report_quarter=1)
    row = next(csv.DictReader(io.StringIO(output.getvalue())))
    assert row["vendor_name"] == "CITI PCARD-CNDTL CR,UDEMY ONLINE COU"
    assert row["document"] == "1382452"
    assert row["amount"] == "-195.99"
    assert row["source_sha256"] == table.source_sha256
    assert row["source_record_number"] == "2"
    assert row["correction_rules"] == "pdf-confirmed-vendor-quoting-v1"
    correction = json.loads(audit.getvalue())
    assert correction["repairs"][0]["original_record"] == APPROVED[0]["original_record"]
    assert receipt["rows"] == 1
    assert receipt["parsed_sha256"] != receipt["source_sha256"]
    assert receipt["two_digit_year_century"] == 2000
    assert "vendor_id" in receipt["fields_absent_in_source"]
    assert receipt["repairs"][0]["evidence_url"] == APPROVED[0]["pdf_url"]


@pytest.mark.parametrize("options", [{"report_year": True}, {"report_quarter": 0}, {"two_digit_year_century": 2020}])
def test_invalid_normalization_policy_refuses_before_writing(options):
    output, audit = io.StringIO(), io.StringIO()
    policy = {"report_year": 2026, "report_quarter": 2, **options}
    with pytest.raises(ValueError):
        write_normalized_house_disbursements(summary_input("1", "2"), output, audit=audit, **policy)
    assert output.getvalue() == audit.getvalue() == ""
