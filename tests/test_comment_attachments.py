"""Every attachment a comment's record lists reaches attachments_json, withheld or not, with its own id."""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.schemas import TABLE_CONTRACTS
from spicy_docs.schemas.regulations import COMMENT
from spicy_docs.sources.public_comments.native import (
    PUBLIC_COMMENT_COLUMNS,
    classify_comment_row,
    comment_rendition_rows,
    field_diagnostics,
)
from spicy_docs.sources.regulations_gov.definitions import RegulationsGovSourceError
from spicy_docs.sources.regulations_gov.records import classify_comment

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
        }
    ]


def _two_attachments() -> dict:
    """The real -1725 record with its first two attachments: one downloadable, one Copyrighted."""
    source = _source("EPA-HQ-OW-2022-0114-1725")
    return {**source, "included": source["included"][:2]}


def test_each_attachment_carries_its_own_id_last() -> None:
    """Written from the record's ``included[].id``; the attributes the entry did not carry before still are not."""
    entries = json.loads(_attachments(_two_attachments()))
    assert [list(entry) for entry in entries] == [
        ["title", "formats", "attachment_id"],
        ["title", "formats", "restrictReasonType", "attachment_id"],
    ]
    assert [entry["attachment_id"] for entry in entries] == ["0900006485a824a0", "0900006485a824a1"]


@pytest.mark.parametrize("stated", ["absent", None, "", "  ", 7, True, ["0900006485a824a1"], {"id": "x"}])
def test_an_id_that_is_not_a_non_blank_string_is_null_and_does_not_stop_the_extract(stated: object) -> None:
    """A host's nightly runs the extract with nothing to catch a raise, so a malformed id must not stop it, and a text
    column must not take 7 as "7": the entry states NULL. The record validator refuses the same id outright."""
    source = _two_attachments()
    if stated == "absent":
        del source["included"][1]["id"]
    else:
        source["included"][1]["id"] = stated
    entries = json.loads(COMMENT.extract(source)["attachments_json"])
    assert [entry["attachment_id"] for entry in entries] == ["0900006485a824a0", None]
    with pytest.raises(RegulationsGovSourceError):
        classify_comment(copy.deepcopy(source))


def test_every_attachment_keeps_its_place_downloadable_or_not() -> None:
    entries = json.loads(_attachments(_source("EPA-HQ-OW-2022-0114-1725")))
    assert [entry["title"][:9] for entry in entries] == ["Comment", "1 EWG For", "2 Societa", "3 PFAS Co"]
    assert "restrictReasonType" not in entries[0] and len(entries[0]["formats"]) == 2
    assert [entry.get("restrictReasonType") for entry in entries[1:]] == ["Copyrighted"] * 3
    assert all(entry["formats"] is None for entry in entries[1:])


def test_the_keys_an_entry_had_keep_their_spelling_and_the_id_follows_them() -> None:
    """The digests of the base commit's values (e4810ea): with ``attachment_id`` (0.85.0) taken off, every entry is
    those bytes again, so the id was added after the old keys and nothing was respelled."""
    pinned = {
        "EPA-HQ-OW-2022-0114-0017": "ad32c545cb6d4f7b94749bcd2c35993941cb76e2d156ed85fbc16ba7b5fccf1a",
        "EPA-HQ-OW-2022-0114-1811": "ab3b0d541ad337f908fbf27c1226b89368f10a31990e78568aa7ba5831d150d2",
    }
    added = ("attachment_id",)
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
