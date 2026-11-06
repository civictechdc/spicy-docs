"""Bounded retained House observations exercise scalar and source-role boundaries."""

import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.reading.house_disbursements_observations import (
    read_house_ledger_observation,
    validate_house_ledger_observation,
)
from spicy_docs.reading.house_disbursements_pdf import expand_house_ditto_payee

FIXTURE = Path(__file__).parent / "fixtures/house_disbursement_observations/house-2008q1-p49.json"


def inputs():
    return json.loads(FIXTURE.read_text())


def with_payee_witness(position=16):
    candidate = inputs()
    qualification = candidate["qualification"]
    row = qualification["rows"][position]
    row["payee_witness"] = {
        "value": "CITIBANK GOV CARD SERVICE",
        "target": {
            "source_sha256": qualification["source_sha256"],
            "page": qualification["page"],
            "table": row["table"],
            "row": row["row"],
        },
        "origin": {
            "method": "reviewed_source_predecessor",
            "source_sha256": qualification["source_sha256"],
            "page": qualification["page"],
            "visual_row": 16,
            "locator": "Printed page 37, financial row 16, PAYEE column",
        },
        # This exercises the declared review boundary. Actual source decisions
        # and their byte closure are qualified separately against originals.
        "review_evidence": [qualification["review_evidence"][0]],
    }
    return candidate


def test_reviewed_payee_expansion_keeps_printed_ditto_and_existing_source_limits():
    candidate = with_payee_witness()
    page = read_house_ledger_observation(**candidate)
    baseline = read_house_ledger_observation(**inputs())
    validate_house_ledger_observation(page)
    assert page["structured_observation"] == baseline["structured_observation"]
    assert page["normalized_observation"] == baseline["normalized_observation"]
    row = page["records"][16]
    assert row["raw_fields"]["vendor_name"] == "DO"
    assert row["vendor_name"] == "CITIBANK GOV CARD SERVICE"
    (audit,) = row["normalizations"]
    assert audit["rule"] == "printed-ditto-payee" and audit["raw_before"] == "DO"
    assert audit["normalized_after"] == row["vendor_name"]
    assert audit["witness"]["visual_row"] == 16
    assert (
        audit["witness"]["review_evidence"]
        == candidate["qualification"]["rows"][16]["payee_witness"]["review_evidence"]
    )
    assert "ditto_payee_unresolved_in_observation" not in row["issues"]
    assert "text_not_fully_source_qualified" in row["issues"]
    assert row["organization"] is None
    assert [(r["amount"], r["ytd_amount"], r["qtd_amount"]) for r in page["records"]] == [
        (r["amount"], r["ytd_amount"], r["qtd_amount"]) for r in baseline["records"]
    ]


@pytest.mark.parametrize(
    "change",
    [
        "target",
        "future_page",
        "later_row",
        "unretained_evidence",
        "empty_name",
        "different_original",
        "subtotal_predecessor",
        "contradictory_name",
    ],
)
def test_payee_expansion_refuses_misbound_or_unretained_witnesses(change):
    candidate = with_payee_witness()
    witness = candidate["qualification"]["rows"][16]["payee_witness"]
    if change == "target":
        witness["target"]["row"] += 1
    elif change == "future_page":
        witness["origin"]["page"] += 1
    elif change == "later_row":
        witness["origin"]["visual_row"] = 18
    elif change == "unretained_evidence":
        witness["review_evidence"] = [{**witness["review_evidence"][0], "sha256": "sha256:" + "0" * 64}]
    elif change == "different_original":
        witness["origin"]["source_sha256"] = "sha256:" + "0" * 64
    elif change == "subtotal_predecessor":
        witness["origin"]["visual_row"] = 15
    elif change == "contradictory_name":
        witness["value"] = "DANIEL P BEARD"
    else:
        witness["value"] = ""
    with pytest.raises(ValueError):
        read_house_ledger_observation(**candidate)


def test_payee_witness_cannot_fill_a_printed_blank():
    candidate = inputs()
    position = next(
        index
        for index, row in enumerate(candidate["qualification"]["rows"])
        if row["row_kind"] == "transaction"
        and any(field["field"] == "vendor_name" and field["literal"] == "" for field in row["fields"])
    )
    with pytest.raises(ValueError, match="exact printed DO occurrence"):
        read_house_ledger_observation(**with_payee_witness(position))


def test_payee_witness_cannot_skip_an_intervening_payee_or_scope():
    candidate = inputs()
    rows = candidate["qualification"]["rows"]
    names = [
        next((field["literal"] for field in row["fields"] if field["field"] == "vendor_name"), None) for row in rows
    ]
    position = next(
        index
        for index in range(17, len(rows))
        if names[index] == "DO" and any(name != "DO" for name in names[16:index])
    )
    with pytest.raises(ValueError, match="intervening name, blank or account scope"):
        read_house_ledger_observation(**with_payee_witness(position))


def test_native_predecessor_is_not_cleaned_a_second_time():
    prior = {"value": "EXAMPLE NAME ...", "origin": {"source_page": 1, "line": 7}}
    value, audit = expand_house_ditto_payee(prior)
    assert value == "EXAMPLE NAME ..."
    assert audit[0]["normalized_after"] == value
    assert audit[0]["witness"] == prior["origin"]


def test_reviewed_occurrences_keep_summary_roles_blanks_and_unresolved_context():
    page = read_house_ledger_observation(**inputs())
    validate_house_ledger_observation(page)
    rows = page["records"]
    assert len(rows) == 43
    assert sum(row["amount"] is not None for row in rows) == 33
    assert sum(row[key] is not None for row in rows for key in ("ytd_amount", "qtd_amount")) == 51
    assert rows[2]["qtd_amount"] == "-3358.02" and rows[2]["amount"] is None
    assert rows[1]["qtd_amount"] == "0.00"
    assert rows[8]["raw_fields"]["ytd_amount"] == ""
    assert rows[14]["raw_fields"]["ytd_amount"] is None
    assert rows[8]["document"] == "08031000006" and rows[8]["transaction_date"] == "2008-01-31"
    assert rows[8]["service_start_date"] == "2008-01-01"
    assert rows[15]["vendor_name"] == "CITIBANK GOV CARD SERVICE"
    assert rows[16]["raw_fields"]["vendor_name"] == "DO" and rows[16]["vendor_name"] is None
    assert "ditto_payee_unresolved_in_observation" in rows[16]["issues"]
    assert rows[7]["program"] is None  # OFFICE TOTALS does not inherit PERSONNEL.
    assert "program_context_unresolved" not in rows[7]["issues"]
    assert "cost_category_context_unresolved" not in rows[0]["issues"]
    assert all("voucher_O_zero_glyph_unresolved" in rows[i]["issues"] for i in (18, 19, 33))
    for row in rows:
        assert row["organization"] is row["fiscal_or_legislative_year"] is None
        assert row["line"] is row["word_indices"] is row["source_origin"]["geometry"] is None
        assert "text_not_fully_source_qualified" in row["issues"]


@pytest.mark.parametrize("change", ["drop", "repeat", "reorder", "blank_to_zero", "voucher", "cell_duplicate"])
def test_review_map_cannot_change_occurrences_or_literal_fields(change):
    candidate = inputs()
    rows = candidate["qualification"]["rows"]
    if change == "drop":
        rows.pop()
    elif change == "repeat":
        rows.append(rows[-1])
    elif change == "reorder":
        rows[0], rows[1] = rows[1], rows[0]
    elif change == "blank_to_zero":
        rows[8]["fields"][7]["literal"] = "0.00"
    elif change == "voucher":
        rows[8]["fields"][2]["literal"] = "0803100006"
    else:
        rows[8]["fields"][7]["cell"] = 6
    with pytest.raises(ValueError):
        read_house_ledger_observation(**candidate)


@pytest.mark.parametrize(
    "field,value",
    [
        ("amount", "511.51"),
        ("organization", "PERSONNEL"),
        ("line", 9),
        ("word_indices", []),
        ("vendor_name", "INFERRED PAYEE"),
    ],
)
def test_retained_page_reconstruction_rejects_changed_values_context_or_geometry(field, value):
    page = read_house_ledger_observation(**inputs())
    page["records"][8][field] = value
    with pytest.raises(ValueError, match="differs from its retained observation"):
        validate_house_ledger_observation(page)


def test_native_date_repairs_and_model_coordinates_do_not_mix():
    candidate = inputs()
    candidate["qualification"]["binding"]["page"] = 48
    with pytest.raises(ValueError, match="reviewed identity"):
        read_house_ledger_observation(**candidate)


@pytest.mark.parametrize("coordinate", ["table", "row", "cell"])
def test_boolean_coordinates_are_not_integer_source_occurrences(coordinate):
    candidate = inputs()
    row = candidate["qualification"]["rows"][0]
    if coordinate == "cell":
        row["fields"][0]["cell"] = False
    else:
        row[coordinate] = False
    with pytest.raises(ValueError):
        read_house_ledger_observation(**candidate)


def test_reviewed_subcent_literal_is_refused_instead_of_rounded():
    candidate = inputs()
    # A fully rebound, internally consistent review still cannot authorize
    # silently losing a printed fractional cent at the typed-money boundary.
    outcome = candidate["outcome"]
    outcome["tables"][0]["rows"][0]["cells"][1] = "511.505"
    qualification = candidate["qualification"]
    qualification["corrections"] = []
    # Select only this source row to isolate the money-scale validation.
    outcome["tables"] = [{**outcome["tables"][0], "rows": [outcome["tables"][0]["rows"][0]]}]
    qualification["rows"] = qualification["rows"][:1]
    qualification["rows"][0]["fields"][1]["literal"] = "511.505"
    qualification["raw_outcome_sha256"] = (
        "sha256:" + hashlib.sha256(json.dumps(outcome, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    )
    qualification["normalized_outcome_sha256"] = qualification["raw_outcome_sha256"]
    with pytest.raises(ValueError, match="exactly in cents"):
        read_house_ledger_observation(**candidate)
