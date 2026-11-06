"""Bounded retained House observations exercise scalar and source-role boundaries."""

import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.reading.house_disbursements_observations import (
    read_house_ledger_observation,
    validate_house_ledger_observation,
)

FIXTURE = Path(__file__).parent / "fixtures/house_disbursement_observations/house-2008q1-p49.json"


def inputs():
    return json.loads(FIXTURE.read_text())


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
