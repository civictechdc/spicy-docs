"""Unit tests for Regulations.gov docket and comment schema extractors (`ss-eyhu`, `ss-otwa`)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.schemas.regulations import COMMENT, COMMENTS, DOCKET, DOCKETS, _extract_comment

FIXTURES = Path(__file__).parent / "fixtures"


def _docket_payload(rin: object = None, *, include_rin: bool = True) -> dict:
    attrs: dict[str, object] = {
        "agencyId": "EPA",
        "title": "Sample Rulemaking Docket",
        "docketType": "Rulemaking",
        "modifyDate": "2026-08-24T00:00:00Z",
        "dkAbstract": "Sample abstract",
    }
    if include_rin:
        attrs["rin"] = rin
    return {"data": {"id": "EPA-HQ-OAR-2026-0001", "type": "dockets", "attributes": attrs}}


def _comment_payload(attrs: dict[str, object]) -> dict:
    return {
        "data": {
            "id": "ACF-2007-0125-0018",
            "type": "comments",
            "attributes": {
                "agencyId": "ACF",
                "docketId": "ACF-2007-0125",
                **attrs,
            },
        }
    }


def test_docket_schema_and_contract_keep_seven_columns() -> None:
    expected_columns = ("docket_id", "agency_code", "title", "docket_type", "modify_date", "abstract", "rin")
    assert tuple(DOCKET.schema) == expected_columns
    assert DOCKETS.columns == expected_columns
    assert "Not Assigned" in DOCKETS.descriptions["rin"]
    assert "0000-AA00" in DOCKETS.descriptions["rin"]


@pytest.mark.parametrize(
    "raw_rin",
    [
        None,
        "",
        "   ",
        "\t\n",
        "Not Assigned",
        "not assigned",
        "NOT ASSIGNED",
        "  Not  Assigned  ",
        "Not\tAssigned",
        "0000-AA00",
        "0000-aa00",
        " 0000-AA00 ",
        "0000\u2013AA00",
        "0000 AA00",
        "0000-AA00; 0000-AA00",
        "2060-XXXX",
        "N/A",
        "None",
        "null",
        "TBD",
        "Pending",
        "0000-0000",
        "3235-0695",
        "RIN 2060-AV45",
    ],
)
def test_docket_extract_normalizes_placeholder_and_blank_rins_to_none(raw_rin: object) -> None:
    row = DOCKET.extract(_docket_payload(raw_rin))
    assert row["rin"] is None
    assert row["docket_id"] == "EPA-HQ-OAR-2026-0001"


def test_docket_extract_handles_absent_rin_key() -> None:
    row = DOCKET.extract(_docket_payload(include_rin=False))
    assert row["rin"] is None


@pytest.mark.parametrize(
    ("raw_rin", "expected"),
    [
        ("0970-AC23", "0970-AC23"),
        ("2060-AV45", "2060-AV45"),
        ("  2060-AV45  ", "2060-AV45"),
        ("0648-XX00", "0648-XX00"),
        ("1018-XX99", "1018-XX99"),
        ("0648-XA529", "0648-XA529"),
        ("0648-XD020", "0648-XD020"),
        ("0660-XC023", "0660-XC023"),
        ("0648-XD990", "0648-XD990"),
        ("0581-AD345", "0581-AD345"),
        ("3090-00XX", "3090-00XX"),
        ("1115-09AE", "1115-09AE"),
        ("2070-78AB", "2070-78AB"),
        ("3133-AEOO", "3133-AEOO"),
        ("7100 AE-62", "7100 AE-62"),
        ("2125-AF66, 2132-AB21", "2125-AF66, 2132-AB21"),
        ("0648-BB09; 0648-BE03", "0648-BB09; 0648-BE03"),
    ],
)
def test_docket_extract_preserves_valid_and_historical_rins(raw_rin: str, expected: str) -> None:
    row = DOCKET.extract(_docket_payload(raw_rin))
    assert row["rin"] == expected


def test_docket_extract_refuses_non_string_rin() -> None:
    with pytest.raises(ValueError, match="docket rin must be text or null"):
        DOCKET.extract(_docket_payload(2060))


def test_docket_extract_normalizes_retained_bis_not_assigned_fixture() -> None:
    body = (FIXTURES / "listings" / "regulations-gov-docket-detail.json").read_bytes()
    assert hashlib.sha256(body).hexdigest() == "833fc17e84de73719ba8c04ef30c598b83c489461ba661ca497eb4ccad6bf50b"
    raw = json.loads(body)
    assert raw["data"]["attributes"]["rin"] == "Not Assigned"

    row = DOCKET.extract(raw)
    assert row == {
        "docket_id": "BIS-2023-0005",
        "agency_code": "BIS",
        "title": "Additions to the Entity List",
        "docket_type": "Rulemaking",
        "modify_date": "2023-03-29T14:51:26Z",
        "abstract": None,
        "rin": None,
    }


@pytest.mark.parametrize(
    ("raw_value", "expected_column", "expected_reference_values"),
    [
        ("", None, {"originalDocumentId": ""}),
        ("   ", None, {"originalDocumentId": "   "}),
        (None, None, {"originalDocumentId": None}),
        ("ODNI_FRDOC_0001-0004", "ODNI_FRDOC_0001-0004", {"originalDocumentId": "ODNI_FRDOC_0001-0004"}),
    ],
)
def test_extract_comment_normalizes_blank_original_document_id_while_preserving_raw_json(
    raw_value: str | None,
    expected_column: str | None,
    expected_reference_values: dict[str, object],
) -> None:
    row = _extract_comment(_comment_payload({"originalDocumentId": raw_value}))
    assert row["original_document_id"] == expected_column
    assert json.loads(row["comment_reference_values_json"]) == expected_reference_values


def test_extract_comment_empty_original_document_id_retains_verbatim_empty_string_in_reference_json() -> None:
    payload = _comment_payload(
        {
            "commentOnDocumentId": "ACF-2007-0125-0001",
            "commentOn": "09000064803993a3",
            "originalDocumentId": "",
        }
    )
    row = COMMENT.extract(payload)
    assert row["comment_on_document_id"] == "ACF-2007-0125-0001"
    assert row["comment_on_object_id"] == "09000064803993a3"
    assert row["original_document_id"] is None
    assert row["comment_reference_values_json"] == (
        '{"commentOnDocumentId": "ACF-2007-0125-0001", "commentOn": "09000064803993a3", "originalDocumentId": ""}'
    )
    assert json.loads(row["comment_reference_values_json"])["originalDocumentId"] == ""


def test_extract_comment_absent_original_document_id_omits_key_from_reference_json() -> None:
    row = _extract_comment(_comment_payload({}))
    assert row["original_document_id"] is None
    assert row["comment_reference_values_json"] == "{}"


def test_extract_comment_refuses_non_string_original_document_id() -> None:
    with pytest.raises(ValueError, match="comment originalDocumentId must be text or null"):
        _extract_comment(_comment_payload({"originalDocumentId": 12345}))


def test_comments_contract_documents_original_document_id_normalization() -> None:
    doc = COMMENTS.descriptions["original_document_id"]
    assert "NULL" in doc
    assert "comment_reference_values_json" in doc
