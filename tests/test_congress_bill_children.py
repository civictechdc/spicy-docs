"""Publisher scope and pagination membership for one bill's child list."""

import json

import httpx
import pytest

from spicy_docs.reading.paged_json import PagedJsonBudget, PagedJsonSourceError
from spicy_docs.sources.congress.bill_children import bill_child_pages, bill_child_url
from spicy_docs.sources.congress.bill_status import BillIdentity
from spicy_docs.sources.congress.listing import CongressListingReader

BILL = BillIdentity(107, "hr", 3162)
CHILD = "https://api.congress.gov/v3/bill/107/hr/3162/actions"


@pytest.mark.parametrize(
    ("bill_number", "continuation", "error"),
    [
        ("3163", None, "different or missing parent"),
        ("3162", CHILD.replace("/3162/", "/3163/") + "?limit=1&offset=1", "differs from the selected bill"),
        ("3162", CHILD + "?limit=1&offset=2", "skips or repeats membership"),
        ("3162", None, "declared and observed record counts differ"),
    ],
)
def test_unproven_child_page_does_not_yield_or_follow(bill_number, continuation, error) -> None:
    calls = []

    def send(request):
        calls.append(request.url)
        body = json.dumps(
            {
                "request": {"congress": "107", "billType": "hr", "billNumber": bill_number},
                "actions": [{"actionDate": "2001-10-25"}],
                "pagination": {"count": 2, "next": continuation},
            }
        ).encode()
        return httpx.Response(200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body))

    url = bill_child_url(BILL, "actions", CHILD, limit=1)
    with (
        CongressListingReader(
            budget=PagedJsonBudget(
                max_requests=1, max_page_bytes=65536, timeout_seconds=10, min_request_interval_seconds=0
            ),
            api_key="test-key",
            transport=httpx.MockTransport(send),
        ) as reader,
        pytest.raises(PagedJsonSourceError, match=error),
    ):
        next(bill_child_pages(reader, BILL, "actions", url, max_pages=2))
    assert len(calls) == 1
