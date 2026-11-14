"""Exact observed unknown sizes remain literal, while usable sizes keep their spelling."""

import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.schemas.regulations import _comment_rendition, _extract_comment, comment_rendition_size


@pytest.mark.parametrize(
    "identity,digest,unknown",
    [
        ("HHS-OASH-2022-0006-0002", "ce146ada03ede758a871f124ce51ad087ba8fa8d397500750f5a04052db79d06", [0]),
        ("FWS-R4-ES-2020-0109-0210", "c852d64b7d38e4aecbdc0b3bc7b72611cfeaaaf3839fe6153ab644970b26b1f6", [1, 3]),
    ],
)
def test_exact_retained_originals_preserve_order_and_unknown_literals(identity, digest, unknown):
    body = (Path(__file__).parent / "fixtures/comment_attachment_unknown_sizes" / f"{identity}.json").read_bytes()
    assert hashlib.sha256(body).hexdigest() == digest
    raw = json.loads(body)
    attachments = json.loads(_extract_comment(raw)["attachments_json"])
    assert [item["attachment_id"] for item in attachments] == [item["id"] for item in raw["included"]]
    assert [i for i, item in enumerate(attachments) if item["formats"][0]["size"] == -1] == unknown
    for before, after in zip(raw["included"], attachments, strict=True):
        assert after["formats"][0]["size"] == before["attributes"]["fileFormats"][0]["size"]
        assert after["docOrder"] == before["attributes"]["docOrder"]


@pytest.mark.parametrize("value", [-2, "-1", -1.0, True, False, 2**63, "9223372036854775808", {}, []])
def test_other_invalid_sizes_still_refuse(value):
    with pytest.raises(ValueError, match="byte count"):
        _comment_rendition({"size": value})


@pytest.mark.parametrize(
    "value,normalized", [(None, None), (-1, None), (0, 0), (7, 7), ("0007", 7), (2**63 - 1, 2**63 - 1)]
)
def test_normalization_does_not_change_extracted_original_spelling(value, normalized):
    assert comment_rendition_size(value) == normalized
    assert _comment_rendition({"size": value})["size"] == value
