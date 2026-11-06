"""Native date distinctions and the narrow proof provided by cross-request metadata."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.govinfo.bill_publication import bill_publication_evidence
from spicy_docs.sources.govinfo.bodies import GovInfoBodySourceError, package_mods_locator, package_summary_locator
from spicy_docs.sources.govinfo.body_acquisition import GovInfoBodyAcquirer, GovInfoBodyBudget
from spicy_docs.transport.captured import CapturedBodyResponse

PACKAGE = "BILLS-119hconres11enr"
MODS = (Path(__file__).parent / "fixtures/govinfo_bills/mods-119hconres11enr.xml").read_bytes()


def capture(url, body, observed="2026-11-06T18:00:00Z"):
    return CapturedBodyResponse(url, url, 200, "application/xml", observed, body)


def summary(**dates):
    return capture(
        package_summary_locator(PACKAGE),
        json.dumps(
            {
                "packageId": PACKAGE,
                "collectionCode": "BILLS",
                **dates,
            }
        ).encode(),
    )


def evidence(first=None, mods=MODS, closing=None, package=PACKAGE):
    return bill_publication_evidence(
        package,
        body_sha256="sha256:" + "a" * 64,
        body_url=f"https://www.govinfo.gov/content/pkg/{package}/xml/{package}.xml",
        body_observed_at="2026-09-19T00:00:00Z",
        summary_capture=first or summary(),
        mods_capture=capture(package_mods_locator(PACKAGE), mods),
        closing_summary_capture=closing,
    )


def test_retained_mods_dates_preserve_publication_ingest_update_and_capture_separately():
    result = evidence(summary(dateIssued="2025-02-19", lastModified="2026-07-10T20:00:00Z"))
    values = {date["field"]: date for date in result["dates"]}
    assert values["SUMMARY/dateIssued"]["value"] == "2025-02-19"
    assert values["SUMMARY/lastModified"]["precision"] == "second"
    assert values["MODS/originInfo/dateIssued"]["value"] == "2025-02-19"
    assert values["MODS/extension/dateIngested"]["value"] == "2025-02-25"
    assert values["MODS/recordInfo/recordChangeDate"]["value"] == "2026-07-10"
    assert result["status"] == "separate_requests_unverified"
    assert result["evidence"]["body_observed_at"] == "2026-09-19T00:00:00Z"
    assert "first online" in result["evidence"]["limit"]


@pytest.mark.parametrize(
    "first,state,value",
    [
        (summary(), "missing", None),
        (summary(dateIssued=None), "null", None),
        (summary(dateIssued=""), "empty", ""),
        (summary(dateIssued="2025"), "value", "2025"),
    ],
)
def test_summary_unknown_null_empty_and_partial_are_distinct(first, state, value):
    date = evidence(first)["dates"][0]
    assert (date["state"], date["value"]) == (state, value)
    if value == "2025":
        assert date["precision"] == "year"


def test_repeated_mods_dates_and_attributes_remain_literal():
    mods = MODS.replace(
        b'<dateIssued encoding="w3cdtf">2025-02-19</dateIssued>',
        b'<dateIssued encoding="w3cdtf" qualifier="approximate">2025</dateIssued>'
        b'<dateIssued point="end">2025-02</dateIssued>',
    )
    dates = [date for date in evidence(mods=mods)["dates"] if date["field"] == "MODS/originInfo/dateIssued"]
    assert [(date["value"], date["precision"]) for date in dates] == [("2025", "year"), ("2025-02", "month")]
    assert {item["name"]: item["value"] for item in dates[0]["attributes"]}["qualifier"] == "approximate"
    assert dates[0]["locator"] != dates[1]["locator"]


def test_wrong_printing_and_changed_summary_do_not_acquire_body_version_proof():
    with pytest.raises(GovInfoBodySourceError, match="accessId"):
        evidence(mods=MODS.replace(PACKAGE.encode(), b"BILLS-119hconres11ih"))
    first = summary(dateIssued="2025-02-19", lastModified="2026-07-10T20:00:00Z")
    assert evidence(first, closing=first)["status"] == "stable_summary_bracket_body_unverified"
    assert evidence(first, closing=summary(dateIssued="2025-02-20"))["status"] == "summary_changed_during_acquisition"


def test_matching_summary_bytes_do_not_establish_a_bracket_outside_the_mods_observation():
    first = summary(dateIssued="2025-02-19")
    with pytest.raises(GovInfoBodySourceError, match="bracket MODS"):
        evidence(replace(first, observed_at="2026-11-06T18:00:01Z"), closing=first)
    with pytest.raises(GovInfoBodySourceError, match="bracket MODS"):
        evidence(first, closing=replace(first, observed_at="2026-11-06T17:59:59Z"))
    with pytest.raises(GovInfoBodySourceError, match="timezone"):
        evidence(first, closing=replace(first, observed_at="2026-11-06T18:00:00"))


def test_metadata_only_acquisition_uses_only_three_metadata_requests():
    urls = []

    def respond(request):
        urls.append(str(request.url))
        assert request.headers["X-Api-Key"] == "private-test-key"
        return httpx.Response(
            200, stream=httpx.ByteStream(MODS if request.url.path.endswith("/mods") else summary().body)
        )

    with GovInfoBodyAcquirer(
        budget=GovInfoBodyBudget(3, 1024, 16384, 10, 0),
        api_key="private-test-key",
        transport=httpx.MockTransport(respond),
    ) as source:
        captures = source.acquire_bill_metadata(PACKAGE)
        assert source.request_count == 3 and len(captures) == 3
    assert urls == [package_summary_locator(PACKAGE), package_mods_locator(PACKAGE), package_summary_locator(PACKAGE)]


@pytest.mark.parametrize(
    "package,issued,ingested",
    [
        ("BILLS-119hjres25enr", "2025-03-28", "2025-03-28"),
        ("BILLS-119hr6028ih", "2025-11-12", "2025-11-18"),
        ("BILLS-119hr3426rfs2", "2025-12-01", "2025-12-02"),
    ],
)
def test_exact_original_cohort_dates_and_metadata_bracket(package, issued, ingested):
    root = Path(__file__).parent / "fixtures/bill_publication"
    entries = json.loads((root / "provenance.json").read_text())[package]
    captures = []
    for entry, kind in zip(entries, ("summary", "mods", "summary"), strict=True):
        body = (root / f"{package}.{kind}").read_bytes()
        assert hashlib.sha256(body).hexdigest() == entry["sha256"]
        captures.append(capture(entry["resolved_url"], body, entry["observed_at"]))
    result = bill_publication_evidence(
        package,
        body_sha256="sha256:" + "a" * 64,
        body_url=f"https://www.govinfo.gov/content/pkg/{package}/xml/{package}.xml",
        body_observed_at=None,
        summary_capture=captures[0],
        mods_capture=captures[1],
        closing_summary_capture=captures[2],
    )
    values = {date["field"]: date["value"] for date in result["dates"]}
    assert values["SUMMARY/dateIssued"] == values["MODS/originInfo/dateIssued"] == issued
    assert values["MODS/extension/dateIngested"] == ingested
    assert result["status"] == "stable_summary_bracket_body_unverified"
