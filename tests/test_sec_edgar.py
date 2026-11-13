"""Official-shaped excerpts and source-specific malformed/access controls."""

import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources import sec_edgar as sec
from spicy_docs.transport.credentials import CredentialRefusedError

FIXTURES = Path(__file__).parent / "fixtures/sec_edgar"


def test_official_excerpts_keep_identity_blank_amendment_and_decimal():
    page = sec.read_submissions((FIXTURES / "submissions.json").read_bytes(), "320193")
    assert page.metadata["name"] == "Apple Inc."
    assert page.rows[0]["accessionNumber"] == "0000320193-24-000123"
    assert page.rows[0]["filingDate"] == "2024-11-01"
    assert page.rows[2]["reportDate"] == ""
    assert page.rows[3]["form"].endswith("/A")
    value = sec.read_companyfacts((FIXTURES / "companyfacts.json").read_bytes(), "320193")
    observations = list(sec.fact_observations(value, [("us-gaap", "EarningsPerShareDiluted")]))
    assert all(isinstance(row[5]["val"], Decimal) for row in observations)
    assert observations[0][2] == "USD/shares" and "USD~1shares" in observations[0][-1]
    assert sec.filing_url(320193, "0000320193-24-000123", "xslF345X05/doc.xml").endswith("/xslF345X05/doc.xml")


def test_columns_and_identity_refuse():
    value = json.loads((FIXTURES / "submissions.json").read_bytes())
    bad = deepcopy(value)
    bad["filings"]["recent"]["form"].pop()
    with pytest.raises(sec.EdgarError, match="lengths"):
        sec.read_submissions(json.dumps(bad).encode(), 320193)
    with pytest.raises(sec.EdgarError, match="identity"):
        sec.read_submissions(json.dumps(value).encode(), 789019)
    with pytest.raises(sec.EdgarError, match="CIK"):
        sec.cik("AAPL")
    with pytest.raises(sec.EdgarError, match="relative"):
        sec.filing_url(320193, "0000320193-24-000123", "../other.htm")
    with pytest.raises(sec.EdgarError, match="repeats"):
        sec.read_companyfacts(b'{"cik":320193,"cik":789019}', 320193)


def test_continuation_is_bound_to_issuer_and_inventory():
    value = json.loads((FIXTURES / "submissions.json").read_bytes())
    descriptor = {
        "name": "CIK0000320193-submissions-001.json",
        "filingCount": 4,
        "filingFrom": "2023-01-01",
        "filingTo": "2026-12-31",
    }
    value["filings"]["files"] = [descriptor]
    page = sec.read_submissions(json.dumps(value).encode(), 320193)
    assert page.continuations == (descriptor,)
    with pytest.raises(sec.EdgarError, match="CIK"):
        sec.submissions_url(789019, descriptor["name"])
    continuation = sec.read_submissions(
        json.dumps(value["filings"]["recent"]).encode(), 320193, continuation=descriptor["name"]
    )
    assert len(continuation.rows) == descriptor["filingCount"]


def test_access_refusal_never_becomes_empty_and_request_budget_persists():
    requests = []

    def handler(request):
        requests.append(request)
        assert "contact:" in request.headers["User-Agent"]
        return httpx.Response(403, stream=httpx.ByteStream(b"declared access refused"))

    with (
        sec.EdgarAcquirer(contact_email="ops@example.org", transport=httpx.MockTransport(handler)) as reader,
        pytest.raises(CredentialRefusedError),
    ):
        reader.acquire(320193)
    assert len(requests) == 1

    def okay(request):
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            stream=httpx.ByteStream((FIXTURES / "submissions.json").read_bytes()),
        )

    with sec.EdgarAcquirer(
        contact_email="ops@example.org", max_requests=1, transport=httpx.MockTransport(okay)
    ) as reader:
        reader.acquire(320193)
        with pytest.raises(sec.EdgarError, match="budget"):
            reader.acquire(320193)
    with pytest.raises(sec.EdgarError, match="0.5"):
        sec.EdgarAcquirer(contact_email="ops@example.org", min_request_interval_seconds=0)


def test_wrong_success_shape_missing_value_and_reversed_period_refuse():
    with pytest.raises(sec.EdgarError):
        sec.read_companyfacts(b'{"challenge":true}', 320193)
    value = sec.read_companyfacts((FIXTURES / "companyfacts.json").read_bytes(), 320193)
    row = value["facts"]["us-gaap"]["Assets"]["units"]["USD"][0]
    row["start"] = "2099-01-01"
    with pytest.raises(sec.EdgarError, match="reversed"):
        list(sec.fact_observations(value, [("us-gaap", "Assets")]))
    del row["start"]
    del row["val"]
    with pytest.raises(sec.EdgarError, match="lacks"):
        list(sec.fact_observations(value, [("us-gaap", "Assets")]))
