"""Anonymous app headers stay private and confined to reviewed native GET routes."""

from dataclasses import replace
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import goa, planned_parenthood
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.sources.scorecards.votervoice_public import bootstrap, read_api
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


def _bootstrap_application(application, *, plugin_change=lambda value: value):
    client = "https://www.votervoice.net/UserSite/Scripts/Scorecard.Index?v=synthetic"
    bodies = {
        application.index_url: '<script src="' + application.plugin_url + '"></script>',
        application.plugin_url: plugin_change(
            "siteRootUrl: 'https://www.votervoice.net/iframes/"
            + application.association
            + "', defaultSrc: '"
            + application.plugin_default_source
            + "'; src: siteRootUrl + (getQuery('vvsrc') || defaultSource)"
        ),
        application.application_url: 'api: { url: "/Api", key: "synthetic-public-header" }, associationIdName: "'
        + application.association
        + '";<script src="'
        + client.removeprefix("https://www.votervoice.net")
        + '"></script>',
        client: 'y=r("<td>N/A<\\/td>");"/Scorecards/"+n+"/Scorings"',
    }
    calls = []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(url, url, 200, "text/html", "2026-10-05T00:00:00Z", bodies[url].encode())

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex})
    return bootstrap(context, application), calls


@pytest.mark.parametrize("application", [goa.APPLICATION, planned_parenthood.APPLICATION])
def test_original_scorecard_default_still_requires_no_query(application):
    assert application.plugin_default_source == "/Scorecard"
    (documents, headers), calls = _bootstrap_application(application)
    assert len(documents) == len(calls) == 4
    assert headers["Authorization"] == "synthetic-public-header"


def test_reviewed_home_default_requires_its_native_explicit_scorecard_selection():
    application = replace(
        goa.APPLICATION,
        plugin_default_source="/Home",
        index_url="https://www.gunowners.org/scorecard/?vvsrc=%2FScorecard",
    )
    (documents, headers), calls = _bootstrap_application(application)
    assert len(documents) == len(calls) == 4 and headers["Authorization"] == "synthetic-public-header"


@pytest.mark.parametrize(
    "query", ["", "?vvsrc=", "?vvsrc=%2FHome", "?vvsrc=%2FScorecard&vvsrc=%2FHome", "?other=%2FScorecard"]
)
def test_home_default_cannot_silently_select_an_unproved_scorecard(query):
    application = replace(
        goa.APPLICATION, plugin_default_source="/Home", index_url="https://www.gunowners.org/scorecard/" + query
    )
    with pytest.raises(ScorecardSourceError, match="query selection"):
        _bootstrap_application(application)


@pytest.mark.parametrize(
    "change",
    [
        lambda code: code.replace("getQuery('vvsrc')", "getQuery('unknown')"),
        lambda code: code.replace("|| defaultSource", "|| '/Scorecard'"),
    ],
)
def test_home_default_native_selector_must_remain_exact(change):
    application = replace(
        goa.APPLICATION,
        plugin_default_source="/Home",
        index_url="https://www.gunowners.org/scorecard/?vvsrc=%2FScorecard",
    )
    with pytest.raises(ScorecardSourceError, match="query selection"):
        _bootstrap_application(application, plugin_change=change)
