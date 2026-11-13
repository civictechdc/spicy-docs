"""Retained metadata comparison and native budget selection."""

import json
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest

from spicy_docs.sources.govinfo.bodies import GovInfoBodySourceError, package_mods_locator, package_summary_locator
from spicy_docs.sources.govinfo.body_acquisition import GovInfoBodyAcquirer, GovInfoBodyBudget
from spicy_docs.sources.govinfo.budget_tables import budget_table_offers, read_budget_table
from spicy_docs.sources.govinfo.preservation import package_premis_locator, read_package_preservation
from spicy_docs.transport.captured import CapturedBodyResponse

PACKAGE = "BUDGET-2026-TAB"
FILE = "https://www.govinfo.gov/content/pkg/BUDGET-2026-TAB/csv/example.csv"
MODS = f"""<mods xmlns="http://www.loc.gov/mods/v3">
    <extension><accessId>{PACKAGE}</accessId><collectionCode>GPO</collectionCode></extension>
    <location><url access="raw object">{FILE}</url></location>
    <originInfo><dateIssued>2025</dateIssued><dateIssued>2025</dateIssued></originInfo>
</mods>""".encode()


def _capture(url, body, *, status=200):
    return CapturedBodyResponse(url, url, status, "application/xml", "2026-11-07T12:00:00Z", body)


def _summary(**extra):
    return _capture(
        package_summary_locator(PACKAGE),
        json.dumps(
            {"packageId": PACKAGE, "collectionCode": "GPO", "lastModified": "2026-04-02T18:37:00Z"} | extra
        ).encode(),
    )


def _observation(premis=None, *, first=None, closing=None):
    summary = _summary() if first is None else first
    return read_package_preservation(
        PACKAGE,
        summary=summary,
        closing_summary=closing or summary,
        mods=_capture(package_mods_locator(PACKAGE), MODS),
        premis=premis,
    )


def _premis(capture, *, include_digest=True, repeat=False):
    fixity = (
        (
            f"<fixity><messageDigestAlgorithm>SHA-256</messageDigestAlgorithm>"
            f"<messageDigest>{capture.sha256.removeprefix('sha256:')}</messageDigest></fixity>"
        )
        if include_digest
        else ""
    )
    obj = f"""<object xsi:type="file"><objectCharacteristics><compositionLevel>0</compositionLevel>
      {fixity}</objectCharacteristics><storage><contentLocation><contentLocationType>URI</contentLocationType>
      <contentLocationValue>{capture.resolved_url}</contentLocationValue></contentLocation></storage></object>"""
    body = f"""<premis xmlns="info:lc/xmlns/premis-v2" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
      {obj}{obj if repeat else ""}</premis>""".encode()
    return _capture(package_premis_locator(PACKAGE), body)


def test_bracket_change_and_unavailable_summary_do_not_claim_historical_metadata():
    stable = _observation()
    expected = {"summary_sha256": _summary().sha256, "mods_sha256": stable.mods.source_sha256}
    assert stable.historical_metadata(**expected) == "exact-metadata-refetch"
    assert stable.historical_metadata(**(expected | {"mods_sha256": "sha256:" + "0" * 64})) == "current-only"
    with pytest.raises(ValueError, match="prefixed SHA-256"):
        stable.historical_metadata(**(expected | {"mods_sha256": "different"}))
    changed = _observation(closing=_summary(title="same update clock, changed source metadata"))
    assert changed.bracket == "summary-changed"
    assert changed.historical_metadata(**expected) == "unproved"
    assert len(stable.mods.package.fields("originInfo", "dateIssued")) == 2
    missing = _observation(first=replace(_summary(), status_code=404))
    assert missing.summary is None and missing.bracket == "summary-unavailable"


@pytest.mark.parametrize("value", [None, 100, "", "2026-04-02", "2026-02-30T18:37:00Z", "2026-04-02T18:37:00"])
def test_invalid_summary_clock_remains_unproved_even_with_exact_metadata(value):
    summary = _summary(lastModified=value)
    observation = _observation(first=summary)
    assert observation.bracket == "stable-summary" and observation.last_modified is None
    assert (
        observation.historical_metadata(summary_sha256=summary.sha256, mods_sha256=observation.mods.source_sha256)
        == "unproved"
    )


def test_file_identity_and_capture_order_are_proved_separately():
    other = FILE.replace(PACKAGE, "BUDGET-2025-TAB")
    body = _capture(other, b"1")
    with pytest.raises(GovInfoBodySourceError, match="outside its requested package"):
        _observation(_premis(body)).compare_file(body)
    with pytest.raises(GovInfoBodySourceError, match="out of request order"):
        _observation(closing=replace(_summary(), observed_at="2026-11-06T12:00:00Z"))
    file = replace(_capture(FILE, b"1"), observed_at="2026-11-08T12:00:00Z")
    observation = _observation(_premis(file))
    assert observation.compare_file(file)["status"] == "consistent"
    assert not observation.brackets(file)


def test_fixity_outcomes_and_ordered_literal_csv():
    body = _capture(FILE, b"Amount,Notes,\r\n0,,\r\n0,,\r\n")
    matched = _observation(_premis(body))
    assert matched.compare_file(body)["status"] == "consistent"
    assert matched.compare_file(replace(body, body=b"corrupt"))["status"] == "mismatch"
    assert _observation(_premis(body, include_digest=False)).compare_file(body)["reason"] == "missing-fixity"
    assert _observation(_premis(body, repeat=True)).compare_file(body)["reason"] == "ambiguous-file"
    assert _observation().compare_file(body)["status"] == "unavailable"
    (offer,) = budget_table_offers(matched)
    assert read_budget_table(offer, body) == (("Amount", "Notes", ""), ("0", "", ""), ("0", "", ""))
    with pytest.raises(GovInfoBodySourceError, match="row or cell bound"):
        read_budget_table(offer, body, max_rows=2)
    with pytest.raises(GovInfoBodySourceError, match="offered file"):
        read_budget_table(offer, replace(body, resolved_url=FILE + "-other"))


def test_metadata_only_acquisition_and_native_file_share_provider_limits():
    workbook = b"title,note\n1,\n"
    (offer,) = budget_table_offers(_observation())
    urls = []
    contents = {
        package_summary_locator(PACKAGE): (200, _summary().body),
        package_mods_locator(PACKAGE): (200, MODS),
        package_premis_locator(PACKAGE): (404, b""),
        FILE: (200, workbook),
    }

    def dispatch(request):
        url = str(request.url)
        urls.append(url)
        assert ("x-api-key" in request.headers) == (url != FILE)
        status, body = contents[url]
        return httpx.Response(status, stream=httpx.ByteStream(body))

    budget = GovInfoBodyBudget(5, 1024, 4096, 5, 0)
    with GovInfoBodyAcquirer(
        budget=budget,
        api_key="synthetic-key",
        transport=httpx.MockTransport(dispatch),
        clock=lambda: datetime(2026, 11, 7, tzinfo=UTC),
    ) as acquirer:
        observation = acquirer.acquire_preservation(PACKAGE)
        assert observation.bracket == "stable-summary" and observation.premis is None
        assert acquirer.request_count == 4
        assert FILE not in urls
        observation, file = acquirer.acquire_budget_table_file(offer)
        assert file.body == workbook and observation.brackets(file)
        assert urls[-2:] == [FILE, package_summary_locator(PACKAGE)]
        assert acquirer.request_count == 5
        with pytest.raises(GovInfoBodySourceError, match="offer changed"):
            acquirer.acquire_budget_table_file(replace(offer, metadata_sha256="sha256:" + "0" * 64))
        assert acquirer.request_count == 3
