"""Every attachment a comment's record lists reaches attachments_json, withheld or not, with its id and attributes."""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.schemas import TABLE_CONTRACTS
from spicy_docs.schemas.regulations import ATTACHMENT_ATTRIBUTES, COMMENT
from spicy_docs.sources.public_comments.native import (
    PUBLIC_COMMENT_COLUMNS,
    classify_comment_row,
    comment_rendition_rows,
    field_diagnostics,
)
from spicy_docs.sources.regulations_gov.definitions import RegulationsGovSourceError
from spicy_docs.sources.regulations_gov.records import classify_comment, classify_document

FIXTURES = Path(__file__).parent / "fixtures/regulations_gov_comments"
SHA256 = {
    "EPA-HQ-OW-2022-0114-1540": "74d7db832b389f5be680829f253716f51b98e74ef92c1e9a8af65aa2a9f0fbf0",
    "EPA-HQ-OW-2022-0114-1725": "d72e6bb9109f471e537a6c952a67b41c9e52e9245ed54c121bad5c8c1b4c1cf2",
    "EPA-HQ-OW-2022-0114-0017": "895d3528bd3bdaa12cd1e43ff9401c8f388724e0a7fa338d8454015fedd43127",
    "EPA-HQ-OW-2022-0114-1811": "dccedb9f286dfca158b5a2ae6d0a77cda946b7d1fd884098e36a2444391b0261",
    "EPA-HQ-OW-2022-0114-0002": "69ec303bb31cac609d99c9619109059c95a8d5e4133e125f1826e7d0b23829af",
}


def _source(comment_id: str) -> dict:
    body = (FIXTURES / f"{comment_id}.source.json").read_bytes()
    assert hashlib.sha256(body).hexdigest() == SHA256[comment_id]
    return json.loads(body)


def _attachments(source: dict) -> str | None:
    row = COMMENT.extract(classify_comment(source))
    assert TABLE_CONTRACTS["comments"].checked({**row, "pdf_extraction_results_json": None})
    return row["attachments_json"]


def test_a_comment_whose_only_attachment_is_copyrighted_lists_it() -> None:
    """RED before the change: the extract kept only attachments with a fileUrl and wrote NULL when none remained."""
    assert json.loads(_attachments(_source("EPA-HQ-OW-2022-0114-1540"))) == [
        {
            "title": "Outspoken PFAS critic Amara Strande dies from cancer - Minnesota Reformer",
            "formats": None,
            "restrictReasonType": "Copyrighted",
            "attachment_id": "09000064859d435b",
            "authors": ["Deena Winter"],
            "docAbstract": (
                "Please contact the EPA Docket Center, Public Reading Room to view this document. Address: 1301 "
                "Constitution Ave, NW Room 3334, Washington, DC 20004. Telephone: 202-566-1744. Fax: 202-566- 9744. "
                "Email: docket-customerservice@epa.gov."
            ),
            "docOrder": 1,
            "modifyDate": "2023-05-09T21:24:31Z",
            "publication": "© Minnesota Reformer, 2023",
        }
    ]


def _two_attachments() -> dict:
    """The real -1725 record with its first two attachments: one downloadable, one Copyrighted with its authors."""
    source = _source("EPA-HQ-OW-2022-0114-1725")
    return {**source, "included": source["included"][:2]}


def test_each_attachment_carries_its_id_and_every_attribute_it_states() -> None:
    """Written from the record: the id beside each entry, a stated value under the publisher's key with its type,
    a null one left out as the restriction keys are."""
    entries = json.loads(_attachments(_two_attachments()))
    assert [{key: entry[key] for key in entry if key not in ("title", "formats")} for entry in entries] == [
        {
            "attachment_id": "0900006485a824a0",
            "docAbstract": "EPA Comments on NPDWR May 29 2023",
            "docOrder": 1,
            "modifyDate": "2023-06-02T21:00:54Z",
        },
        {
            "restrictReasonType": "Copyrighted",
            "attachment_id": "0900006485a824a1",
            "authors": ["Jaarred Haayess (EWG)"],
            "docAbstract": (
                "EWG: ‘Forever chemicals’ may taint nearly 20 million cropland acres (April 14, 2022). Please contact "
                "the EPA Docket Center, Public Reading Room to view this document. Address: 1301 Constitution Ave. NW, "
                "Room 3334, Washington, DC 20004. Telephone: 202-566-1744. Fax: 202-566-9744. Email: "
                "docket-customerservice@epa.gov."
            ),
            "docOrder": 2,
            "modifyDate": "2023-06-02T21:00:54Z",
            "publication": "Copyright © 2023 Environmental Working Group. 4/14/22",
        },
    ]


def test_an_agency_note_is_carried_as_the_agency_wrote_it() -> None:
    entries = json.loads(_attachments(_source("EPA-HQ-OW-2022-0114-1811")))
    assert [(entry["attachment_id"], entry.get("agencyNote")) for entry in entries if "agencyNote" in entry] == [
        ("0900006485a8c1c5", "pages 907 & 908: 1 comment")
    ]
    assert [entry["docOrder"] for entry in entries] == list(range(1, 10))


@pytest.mark.parametrize(
    ("key", "value"),
    [("docOrder", "1"), ("docOrder", True), ("docOrder", 1.5), ("authors", "Smith"), ("authors", [1]), ("title", 5)],
)
def test_one_type_rule_holds_a_comments_and_a_documents_attachments(key: str, value: object) -> None:
    """The extract refuses what the record validator refuses, so a host's typed column never takes 1.5 as 1 or
    splits "Smith" into letters; ``classify_document`` reads the same rule for a document's attachments."""
    source = _two_attachments()
    source["included"][1]["attributes"][key] = value
    with pytest.raises(RegulationsGovSourceError, match=f"attachment[. ]{key}"):
        classify_comment(copy.deepcopy(source))
    document = {**copy.deepcopy(source), "data": {**source["data"], "type": "documents"}}
    with pytest.raises(RegulationsGovSourceError, match=f"attachment[. ]{key}"):
        classify_document(document)
    if key in ATTACHMENT_ATTRIBUTES:
        with pytest.raises(ValueError, match=f"attachment {key} has a type"):
            COMMENT.extract(source)


def test_every_attachment_keeps_its_place_downloadable_or_not() -> None:
    entries = json.loads(_attachments(_source("EPA-HQ-OW-2022-0114-1725")))
    assert [entry["title"][:9] for entry in entries] == ["Comment", "1 EWG For", "2 Societa", "3 PFAS Co"]
    assert "restrictReasonType" not in entries[0] and len(entries[0]["formats"]) == 2
    assert [entry.get("restrictReasonType") for entry in entries[1:]] == ["Copyrighted"] * 3
    assert all(entry["formats"] is None for entry in entries[1:])


def test_the_keys_an_entry_had_keep_their_spelling_and_the_new_ones_follow_them() -> None:
    """The digests of the base commit's values (e4810ea): with ``attachment_id`` and the attributes (0.85.0) taken
    off, every entry is those bytes again, so the new keys were added after the old ones and nothing was respelled."""
    pinned = {
        "EPA-HQ-OW-2022-0114-0017": "ad32c545cb6d4f7b94749bcd2c35993941cb76e2d156ed85fbc16ba7b5fccf1a",
        "EPA-HQ-OW-2022-0114-1811": "ab3b0d541ad337f908fbf27c1226b89368f10a31990e78568aa7ba5831d150d2",
    }
    added = ("attachment_id", *ATTACHMENT_ATTRIBUTES)
    for comment_id, digest in pinned.items():
        entries = json.loads(_attachments(_source(comment_id)))
        before = [{key: value for key, value in entry.items() if key not in added} for entry in entries]
        assert hashlib.sha256(json.dumps(before).encode()).hexdigest() == digest
        assert all(
            list(entry)[len(old) :] == [key for key in added if key in entry] for entry, old in zip(entries, before)
        )


def test_no_included_set_is_null_and_a_stated_empty_one_is_an_empty_list() -> None:
    source = _source("EPA-HQ-OW-2022-0114-0002")
    assert "included" not in source and _attachments(source) is None
    assert _attachments({**source, "included": []}) == "[]"


def test_the_public_comments_reader_reads_a_restricted_attachment_as_one_without_files() -> None:
    """A restricted entry states no file: no rendition and no diagnostic, and the other entries keep their indexes."""
    row = COMMENT.extract(classify_comment(_source("EPA-HQ-OW-2022-0114-1725")))
    record = classify_comment_row({column: row.get(column) for column in PUBLIC_COMMENT_COLUMNS})
    assert field_diagnostics(record) == []
    assert [row["sourceField"] for row in comment_rendition_rows(record)] == [
        "attachments_json[0].formats[0]",
        "attachments_json[0].formats[1]",
    ]
