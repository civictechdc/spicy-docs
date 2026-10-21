"""The Register's regulations.gov link, action line, correction links and significance, read from real API records.

Every record here is the API's own answer to the reader's request (``tests/fixtures/federal_register_documents/``);
the field list a guard holds the reader to is the API's own documentation (``federal_register_reference/``).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from spicy_docs.schemas.federal_register import FEDERAL_REGISTER_COLUMNS, project_federal_register_document
from spicy_docs.sources.federal_register.native import (
    DOCUMENT_FIELDS,
    EXCLUDED_DOCUMENT_FIELDS,
    FederalRegisterSourceError,
    classify_document,
)
from spicy_docs.sources.federal_register.reference_data import read_fr_documented_enums

FIXTURES = Path(__file__).parent / "fixtures"
DOCUMENTATION = (FIXTURES / "federal_register_reference" / "fr-api-documentation-2026-08-15.json").read_bytes()
LINK_COLUMNS = (
    "regulations_dot_gov_info_json",
    "regulations_dot_gov_docket_id",
    "regulations_dot_gov_document_id",
    "regulations_dot_gov_comments_count",
    "regulations_dot_gov_checked_at",
)


def _records(name: str) -> dict[str, dict]:
    body = (FIXTURES / "federal_register_documents" / name).read_bytes()
    return {record["document_number"]: record for record in json.loads(body)["results"]}


SHAPES = _records("fr-shapes-2026-10-03.json")
SIGNIFICANT = _records("fr-significant-2026-10-03.json")
CORRECTIONS = _records("fr-correction-links-2026-10-03.json")
ALL = {**SHAPES, **SIGNIFICANT, **CORRECTIONS}


def _row(record: dict) -> dict[str, str | None]:
    return project_federal_register_document(classify_document(record))


def test_every_field_the_api_documents_is_requested_or_excluded_with_a_reason() -> None:
    """A documented field the reader neither requests nor excludes would be dropped without anyone deciding to."""
    (documented,) = [
        row.values for row in read_fr_documented_enums(DOCUMENTATION).enums if row.schema_name == "DocumentField"
    ]
    assert DOCUMENT_FIELDS.isdisjoint(EXCLUDED_DOCUMENT_FIELDS)
    assert DOCUMENT_FIELDS | EXCLUDED_DOCUMENT_FIELDS.keys() == set(documented)
    assert all(reason.strip() for reason in EXCLUDED_DOCUMENT_FIELDS.values())


def test_the_records_are_the_answer_to_the_readers_own_request() -> None:
    """The original schema 1.2 fixtures stay exact; newer fields were not requested then."""
    old_fields = DOCUMENT_FIELDS - {"president", "disposition_notes", "executive_order_notes"}
    assert all(set(record) == old_fields for record in ALL.values())


@pytest.mark.parametrize(
    ("number", "info", "docket", "document", "count", "checked"),
    [
        # Never checked: the Register states nothing.
        ("2026-19936", "{}", None, None, None, None),
        # Checked, nothing found: the check instant alone.
        (
            "2026-17779",
            '{"checked_regulationsdotgov_at": "2026-09-01T07:43:54Z"}',
            None,
            None,
            None,
            "2026-09-01T07:43:54Z",
        ),
        # A document and a count but no docket.
        ("2026-19200", None, None, "FERC-2026-5579-0001", "0", "2026-09-19T15:55:04Z"),
        # The full object: the printed docket FNS-2026-0595 is not the regulations.gov docket.
        ("2026-12696", None, "FNA-2026-0034", "FNA-2026-0034-0001", "41", "2026-09-25T08:55:04Z"),
    ],
)
def test_each_shape_of_the_registers_regulations_gov_link_is_kept_and_typed(
    number: str, info: str | None, docket: str | None, document: str | None, count: str | None, checked: str | None
) -> None:
    record = SHAPES[number]
    row = _row(record)
    assert json.loads(row["regulations_dot_gov_info_json"]) == record["regulations_dot_gov_info"]
    if info is not None:
        assert row["regulations_dot_gov_info_json"] == info
    assert (
        row["regulations_dot_gov_docket_id"],
        row["regulations_dot_gov_document_id"],
        row["regulations_dot_gov_comments_count"],
        row["regulations_dot_gov_checked_at"],
    ) == (docket, document, count, checked)


def test_a_docket_is_never_read_off_the_front_of_a_document_id() -> None:
    """FERC-2026-5579-0001 states no docket; FERC-2026-5579 would be a guess the Register did not make."""
    row = _row(SHAPES["2026-19200"])
    assert row["regulations_dot_gov_document_id"] == "FERC-2026-5579-0001"
    assert row["regulations_dot_gov_docket_id"] is None


def test_a_record_read_before_the_field_was_requested_stays_null_not_empty() -> None:
    """NULL is "not read"; ``{}`` and ``[]`` are what the Register states when it states nothing."""
    record = {
        key: value
        for key, value in SHAPES["2026-12696"].items()
        if key not in {"regulations_dot_gov_info", "corrections"}
    }
    row = _row(record)
    assert all(row[column] is None for column in (*LINK_COLUMNS, "corrections_json"))
    stated_null = _row({**SHAPES["2026-12696"], "regulations_dot_gov_info": None, "corrections": None})
    assert (stated_null["regulations_dot_gov_info_json"], stated_null["corrections_json"]) == ("{}", "[]")


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("unknown_key",), "x"),
        (("regulatory_plan", "unknown_key"), "x"),
        (("supporting_documents", 0, "unknown_key"), "x"),
        (("comments_count",), "41"),
        (("comments_count",), True),
        (("comments_count",), -1),
        (("docket_id",), 7),
        (("supporting_documents",), {"title": "not a list"}),
        (("regulatory_plan",), ["not an object"]),
    ],
)
def test_the_regulations_gov_link_is_a_closed_object(path: tuple, value: object) -> None:
    """An unknown key at any depth, or a value of another type, refuses the record rather than passing unread."""
    record = copy.deepcopy(SIGNIFICANT["2026-20016"])
    assert set(record["regulations_dot_gov_info"]) >= {"regulatory_plan", "supporting_documents"}
    target = record["regulations_dot_gov_info"]
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value
    with pytest.raises(FederalRegisterSourceError, match="regulations_dot_gov_info"):
        classify_document(record)


def test_every_retained_record_classifies_and_projects_every_column() -> None:
    for record in ALL.values():
        assert tuple(_row(record)) == FEDERAL_REGISTER_COLUMNS


def test_the_action_line_tells_a_rule_from_its_correction() -> None:
    """Both are typed Rule; only the action line says which is the correction, and the agency's correction carries no
    correction link."""
    rule, correction = _row(SIGNIFICANT["2026-20016"]), _row(SIGNIFICANT["2026-19946"])
    assert (rule["document_type"], correction["document_type"]) == ("Rule", "Rule")
    assert (rule["action"], correction["action"]) == ("Final rule.", "Final rule; correction.")
    assert correction["correction_of"] is None


def test_the_registers_own_correction_links_both_ways() -> None:
    correction, original = _row(CORRECTIONS["C1-2012-1234"]), _row(CORRECTIONS["2012-1234"])
    assert correction["correction_of"] == "https://www.federalregister.gov/api/v1/documents/2012-1234"
    assert json.loads(original["corrections_json"]) == ["https://www.federalregister.gov/api/v1/documents/C1-2012-1234"]
    assert (correction["corrections_json"], original["correction_of"]) == ("[]", None)
    # A docket but no document: the fifth shape of the link.
    assert (correction["regulations_dot_gov_docket_id"], correction["regulations_dot_gov_document_id"]) == (
        CORRECTIONS["C1-2012-1234"]["regulations_dot_gov_info"]["docket_id"],
        None,
    )


@pytest.mark.parametrize(("number", "value"), [("2026-20016", "true"), ("2012-1234", "false"), ("2026-12696", None)])
def test_significance_is_the_apis_true_false_or_null(number: str, value: str | None) -> None:
    assert _row(ALL[number])["significant"] == value


@pytest.mark.parametrize("value", ["true", 1, 0])
def test_significance_that_is_not_a_boolean_refuses(value: object) -> None:
    with pytest.raises(FederalRegisterSourceError, match="significant"):
        classify_document({**SIGNIFICANT["2026-20016"], "significant": value})
