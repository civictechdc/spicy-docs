"""Anonymous app headers stay private and confined to reviewed native GET routes."""

from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import goa, planned_parenthood
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.sources.scorecards.votervoice_public import read_api
from spicy_docs.transport.captured import CapturedBodyResponse


@pytest.mark.parametrize("application", [goa.APPLICATION, planned_parenthood.APPLICATION])
@pytest.mark.parametrize(
    "path",
    [
        "https://other.example/api",
        "//other.example/api",
        "/Scorecards/../../credentials",
        "/Scorecards/9999-1/Scorings",
        "/Scorecards?association=Other&government=./USA&active=true",
        "/Scorecards/4358-1/Scorings?callback=external",
    ],
)
def test_unreviewed_routes_refuse_before_header_transport(application, path):
    calls = []

    def fetch(url, **kwargs):
        calls.append((url, kwargs))
        raise AssertionError("No transport is expected")

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, fetch_request=fetch)
    with pytest.raises(ScorecardSourceError, match="outside the reviewed") as error:
        read_api(context, path, {"Authorization": "synthetic-private-value"}, "test", application)
    assert not calls and "synthetic-private-value" not in str(error.value)


def test_refused_response_does_not_disclose_request_header():
    header = "synthetic-private-value"

    def fetch(url, **kwargs):
        return CapturedBodyResponse(url, url, 403, "application/json", "2026-10-04T00:00:00Z", b'{"error":"refused"}')

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, fetch_request=fetch)
    with pytest.raises(ScorecardSourceError) as error:
        read_api(context, "/Scorecards/4358-1/Scorings", {"Authorization": header}, "test", goa.APPLICATION)
    assert header not in str(error.value)
