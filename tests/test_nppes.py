"""Pinned original excerpt and failure controls for the NPPES cohort reader."""

import csv
import hashlib
import io
from pathlib import Path

import pytest

from spicy_docs.sources.nppes import NppesSourceError, main_state, read_csv_cohort

FIXTURES = Path(__file__).parent / "fixtures/nppes"
COHORT = ("1851806699", "1699600866", "1669740403")
COLUMNS = tuple(next(csv.reader(io.StringIO((FIXTURES / "fileheader-v2.csv").read_text()))))
SOURCE = "https://download.cms.gov/nppes/NPPES_Data_Dissemination_072726_080226_Weekly_V2.zip"


def validator(value):
    # Injected owner boundary; the real RefSpec callable is exercised by the
    # source-session consumer probe. This is not a second NPI implementation.
    if value not in COHORT:
        raise ValueError("identifier owner refused")
    return value


def read(payload=None, **overrides):
    payload = payload if payload is not None else (FIXTURES / "weekly-excerpt-v2.csv").read_bytes()
    options = {
        "kind": "main",
        "scope": "excerpt",
        "source_url": SOURCE,
        "member_name": "npidata_pfile_20260727-20260802.csv",
        "expected_sha256": "sha256:" + hashlib.sha256(payload).hexdigest(),
        "expected_bytes": len(payload),
        "columns": COLUMNS,
        "cohort": COHORT,
        "validate_npi": validator,
        "max_scanned_rows": 10,
        "max_selected_rows": 10,
    }
    options.update(overrides)
    return read_csv_cohort(io.BytesIO(payload), **options)


def encoded(rows):
    text = io.StringIO(newline="")
    csv.writer(text).writerows(rows)
    return text.getvalue().encode()


def test_exact_original_excerpt_and_literal_cells():
    payload = (FIXTURES / "weekly-excerpt-v2.csv").read_bytes()
    assert hashlib.sha256(payload).hexdigest() == "3735061e873e5db7cfb422aeaa7eea5514d0a5e8089765c94b82f0d43450a87d"
    result = read()
    assert result.scope == "excerpt" and result.scanned_rows == 3
    assert tuple(row.npi for row in result.rows) == COHORT
    for row in result.rows:
        original = next(csv.reader(io.StringIO(payload[row.byte_offset : row.byte_offset + row.byte_length].decode())))
        assert tuple(original) == row.values
    fields = dict(zip(result.columns, result.rows[0].values, strict=True))
    assert fields["Provider Last Name (Legal Name)"] == "POTTER"
    assert fields["NPI Deactivation Date"] == "" and fields["Is Sole Proprietor"] == "N"


@pytest.mark.parametrize("change", ["header", "duplicate", "width", "quotes", "utf8", "late-malformed"])
def test_malformed_input_refuses_without_result(change):
    original = (FIXTURES / "weekly-excerpt-v2.csv").read_bytes()
    rows = list(csv.reader(io.StringIO(original.decode())))
    if change == "header":
        rows[0][1] = "Changed Entity Type Code"
    elif change == "duplicate":
        rows.append(rows[1])
    elif change == "width":
        rows[1].pop()
    elif change == "late-malformed":
        rows.append([COHORT[0]])
    payload = encoded(rows)
    if change == "quotes":
        payload += b'"unterminated'
    elif change == "utf8":
        payload = payload.replace(b"POTTER", b"POTT\xffR")
    with pytest.raises(ValueError):
        read(payload)


@pytest.mark.parametrize(
    "overrides",
    [
        {"expected_sha256": "sha256:" + "0" * 64},
        {"expected_bytes": 1},
        {"max_scanned_rows": 2},
        {"max_selected_rows": 2},
        {"max_record_bytes": 50},
        {"cohort": (COHORT[0], COHORT[0])},
        {"cohort": (" " + COHORT[0],)},
        {"columns": COLUMNS + ("NPI",)},
        {"validate_npi": lambda value: "changed"},
    ],
)
def test_pins_bounds_and_owner_refusals(overrides):
    with pytest.raises(ValueError):
        read(**overrides)


def test_sidecar_multiplicity_empty_and_multiline_literal_values():
    columns = ("NPI", "Provider Other Organization Name")
    payload = encoded([columns, [COHORT[0], "  NAME\nOTHER  "], [COHORT[0], "  NAME\nOTHER  "], [COHORT[1], ""]])
    result = read(payload, kind="othername", columns=columns)
    assert [r.values[1] for r in result.rows] == ["  NAME\nOTHER  ", "  NAME\nOTHER  ", ""]
    assert [r.record_number for r in result.rows] == [2, 3, 4]


def test_empty_observation_is_not_absence():
    result = read(encoded([COLUMNS]), scope="member")
    assert result.rows == () and result.scanned_rows == 0 and result.cohort == COHORT


def test_lifecycle_ambiguity_is_explicit():
    fields = dict.fromkeys(COLUMNS, "")
    fields.update({"NPI": COHORT[0], "NPI Deactivation Date": "10/12/2026"})
    assert main_state(fields) == "deactivated"
    fields["Provider First Name"] = "OLD NAME"
    with pytest.raises(NppesSourceError, match="beyond"):
        main_state(fields)
    fields["Provider First Name"] = ""
    fields["NPI Reactivation Date"] = "10/13/2026"
    with pytest.raises(NppesSourceError, match="Combined"):
        main_state(fields)
