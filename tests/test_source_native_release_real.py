"""Bounded pinned real-input gate for the Federal Register source profile.

The integration-marked fetch of the 2026-04-13 day must re-derive the pinned source-state digest, 93 records, and 372
renditions; a non-network canary pins the acquisition inputs that shape them.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource, Producer

from spicy_docs.releases.observations import _source_state_digest
from spicy_docs.source_native import (
    SourceNativeReleaseBuild,
    SourceNativeReleasePublisher,
    SourceNativeReleaseReader,
)
from spicy_docs.source_native.profiles import FEDERAL_REGISTER_PROFILE
from spicy_docs.sources.federal_register.native import (
    _RENDITION_FIELDS,
    DOCUMENT_FIELDS,
    iter_federal_register_pages,
)
from spicy_docs.sources.federal_register.profile import FEDERAL_REGISTER_ACQUISITION_POLICY_VERSION
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore

_SCOPE = {"publishedFrom": "2026-04-13", "publishedThrough": "2026-04-13"}
_IMPLEMENTATION_ID = "pkg:pypi/spicy-regs@0.1.7?checksum=sha256:" + "a" * 64
# Policy 1.3 (commit f3b9137, 2026-09-12) added full_text_xml_url to
# DOCUMENT_FIELDS and the body-xml rendition, landing after the 2026-09-11
# pin above was captured; this opt-in live test was not refreshed with it.
# The 2026-09-19 gate run found the resulting digest mismatch (spicy-docs
# gap E4). Re-fetching this day live on 2026-09-19 confirms it is not
# publisher drift: the record count, first/last sourceRecordId and the
# topics-missing count below are unchanged from the prior pin, and all 93
# records now carry a non-null full_text_xml_url with a matching non-null
# body-xml rendition -- exactly the 93 extra renditions (279 -> 372) and the
# one added field policy 1.3 introduced. Policy 1.4 (2026-10-03) requests five
# more fields; the live re-run that day moved only the digest: 93 records, the
# same first and last ids, 84 without topics and 372 renditions. Policy 1.5
# (2026-10-20, commit 13653d20) requests president, disposition_notes and
# executive_order_notes; the live re-run on 2026-10-21 moved only the digest:
# 93 records, the same first and last ids, 84 without topics, 372 renditions,
# 93 body-xml locators, and all 93 records now carry the three new fields.
#
# Live re-run on 2026-11-24: Federal Register periodically re-polls
# regulations.gov for linked dockets (observed on 2026-07064, whose
# regulations_dot_gov_info.checked_regulationsdotgov_at moved to
# 2026-11-11T18:55:05Z). Those live polling fields inside
# regulations_dot_gov_info (checked_regulationsdotgov_at, comments_count,
# supporting_documents_count, supporting_documents) reflect remote docket state
# at poll time rather than Federal Register publication state, so this gate
# masks them when computing _STABLE_SOURCE_STATE_DIGEST while keeping
# regulations_dot_gov_info in production DOCUMENT_FIELDS and pinning the raw
# link fields (agency_id, comments_url, docket_id, document_id,
# regulation_id_number, regulatory_plan, title). Refresh this pin whenever
# DOCUMENT_FIELDS, _RENDITION_FIELDS, or non-polling record fields change;
# investigate any other difference before updating this expectation.
_VOLATILE_REGULATIONS_DOT_GOV_FIELDS = frozenset(
    {
        "checked_regulationsdotgov_at",
        "comments_count",
        "supporting_documents",
        "supporting_documents_count",
    }
)
_STABLE_SOURCE_STATE_DIGEST = "sha256:2a4688bc346c12cfb431c8cddc7981619824c421265450ad70909f4cdeca181a"
# Non-network canary for the pin above. (FEDERAL_REGISTER_ACQUISITION_POLICY_VERSION,
# DOCUMENT_FIELDS, _RENDITION_FIELDS) are exactly the inputs a live fetch's shape
# depends on, and the September drift (see the comment above _STABLE_SOURCE_STATE_DIGEST)
# was one of them changing while the live pin, which only an opt-in integration
# run re-derives, sat still. When this digest test fails, one of those three
# inputs changed: refresh _STABLE_SOURCE_STATE_DIGEST -- and the record/rendition
# counts asserted in the live test below -- by re-running the live test, in the
# SAME change that updates this recorded value.
_ACQUISITION_INPUTS_DIGEST = "sha256:f40a73b5bad7c1a8f276c3f75944b395d39549dcf314028184eb4bebf8b1f71b"


def _mask_volatile_regulations_dot_gov_fields(envelope: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of a source-record envelope with volatile regulations.gov poll fields stripped."""
    masked = copy.deepcopy(dict(envelope))
    record = masked.get("record")
    if isinstance(record, dict):
        info = record.get("regulations_dot_gov_info")
        if isinstance(info, dict):
            record["regulations_dot_gov_info"] = {
                key: value for key, value in info.items() if key not in _VOLATILE_REGULATIONS_DOT_GOV_FIELDS
            }
    return masked


def _source_state_digest_for_rows(
    records: Iterable[Mapping[str, Any]],
    renditions: Iterable[Mapping[str, Any]],
    *,
    mask_volatile: bool,
) -> str:
    scopes = [
        {
            "fields": dict(_SCOPE),
            "scopeId": FEDERAL_REGISTER_PROFILE.scope_id,
            "scopeKind": "source-collection",
            "sourceSystemId": FEDERAL_REGISTER_PROFILE.source_system_id,
        }
    ]
    schemas = [FEDERAL_REGISTER_PROFILE.source_schema_declaration()]
    record_rows = (
        [_mask_volatile_regulations_dot_gov_fields(record) for record in records] if mask_volatile else list(records)
    )
    rendition_rows = list(renditions)
    return _source_state_digest(
        (len(scopes), scopes),
        (len(schemas), schemas),
        (len(record_rows), record_rows),
        (len(rendition_rows), rendition_rows),
    )


def _acquisition_inputs_digest() -> str:
    payload = {
        "policyVersion": FEDERAL_REGISTER_ACQUISITION_POLICY_VERSION,
        "documentFields": sorted(DOCUMENT_FIELDS),
        "renditionFields": [list(entry) for entry in _RENDITION_FIELDS],
    }
    return "sha256:" + hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def test_federal_register_acquisition_inputs_are_the_pinned_value() -> None:
    """Costs no network; see the module-level comment above ``_ACQUISITION_INPUTS_DIGEST``."""
    assert _acquisition_inputs_digest() == _ACQUISITION_INPUTS_DIGEST


def test_stable_source_state_digest_masks_volatile_regulations_dot_gov_polling_fields() -> None:
    """Volatile regulations.gov poll fields do not move the stable digest while link fields do."""
    base_record = {
        "sourceRecordId": "2026-07064@2026-04-13",
        "record": {
            "document_number": "2026-07064",
            "publication_date": "2026-04-13",
            "regulations_dot_gov_info": {
                "agency_id": "RHS",
                "checked_regulationsdotgov_at": "2026-10-21T00:00:00Z",
                "comments_count": 0,
                "docket_id": "RHS-24-MFH-0044",
                "document_id": "RHS-24-MFH-0044-0003",
                "supporting_documents": [],
                "supporting_documents_count": 0,
            },
        },
    }
    repoll_record = copy.deepcopy(base_record)
    repoll_record["record"]["regulations_dot_gov_info"].update(
        {
            "checked_regulationsdotgov_at": "2026-11-11T18:55:05Z",
            "comments_count": 4,
            "supporting_documents": [{"document_id": "RHS-24-MFH-0044-0004", "title": "Supporting material"}],
            "supporting_documents_count": 1,
        }
    )
    link_change_record = copy.deepcopy(base_record)
    link_change_record["record"]["regulations_dot_gov_info"]["docket_id"] = "RHS-24-MFH-9999"

    assert _source_state_digest_for_rows([base_record], [], mask_volatile=True) == _source_state_digest_for_rows(
        [repoll_record], [], mask_volatile=True
    )
    assert _source_state_digest_for_rows([base_record], [], mask_volatile=False) != _source_state_digest_for_rows(
        [repoll_record], [], mask_volatile=False
    )
    assert _source_state_digest_for_rows([base_record], [], mask_volatile=True) != _source_state_digest_for_rows(
        [link_change_record], [], mask_volatile=True
    )


def _completed_at() -> datetime:
    return datetime(2026, 8, 25, 0, 0, 1, tzinfo=UTC)


@pytest.mark.integration
def test_pinned_federal_register_day_publishes_and_replays_exactly(tmp_path: Path) -> None:
    producer = Producer(
        product="spicy-docs",
        implementation_id=_IMPLEMENTATION_ID,
        verifier_id="urn:spicy-regs:source-native-release-verifier",
        verifier_version="2.0",
        verifier_implementation_id=_IMPLEMENTATION_ID,
    )
    with httpx.Client(
        headers={"User-Agent": "spicy-regs-source-native/1.0 (https://github.com/civictechdc/spicy-regs)"},
        timeout=60.0,
        follow_redirects=True,
    ) as client:

        def fetch(url: str) -> bytes:
            response = client.get(url)
            response.raise_for_status()
            return response.content

        published = SourceNativeReleasePublisher(
            FEDERAL_REGISTER_PROFILE,
            blob_store=LocalSourceNativeBlobStore(tmp_path / "blobs"),
            clock=_completed_at,
        ).publish(
            iter_federal_register_pages(fetch, query_scope=_SCOPE),
            build=SourceNativeReleaseBuild(
                query_scope=_SCOPE,
                producer=producer,
                started_at="2026-08-25T00:00:00Z",
            ),
            destination=tmp_path / "release",
        )

    reader = SourceNativeReleaseReader(
        LocalMemberSource(published.root),
        blob_source=LocalSourceNativeBlobStore(tmp_path / "blobs"),
        profile=FEDERAL_REGISTER_PROFILE,
        expected_pin=published.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({_IMPLEMENTATION_ID}),
    )
    records = list(reader.iter_records())
    renditions = list(reader.iter_renditions())

    assert reader.source_state_digest == _source_state_digest_for_rows(records, renditions, mask_volatile=False)
    assert _source_state_digest_for_rows(records, renditions, mask_volatile=True) == _STABLE_SOURCE_STATE_DIGEST
    assert len(records) == 93
    assert len(renditions) == 372
    # _SCOPE is one closed day, so every record's publication_date is 2026-04-13.
    assert records[0]["sourceRecordId"] == "2026-07034@2026-04-13"
    assert records[-1]["sourceRecordId"] == "2026-07143@2026-04-13"
    assert sum(not record["record"].get("topics") for record in records) == 84
    # len(renditions) == 372 alone holds even if every locator were null: it is
    # 93 records times 4 rendition kinds regardless of what the locators say.
    # The claim this pin actually makes -- every one of the 93 records carries
    # a non-null full_text_xml_url with a matching non-null body-xml rendition
    # -- needs its own count.
    body_xml_with_locator = sum(
        1 for rendition in renditions if rendition["renditionId"] == "body-xml" and rendition["locator"] is not None
    )
    assert body_xml_with_locator == 93
