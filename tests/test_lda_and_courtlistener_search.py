"""LDA and CourtListener list routes: URL builders, optional token credentials, and page continuations.

Pins each family's declared credential header/format and count/next paths, the
exact built URLs with their refusal conditions, and that pinned fixture pages
parse with URL or cursor continuations and no Authorization header when keyless.
"""

import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from hashlib import sha256
from pathlib import Path

import httpx
import pytest

from spicy_docs.reading.paged_json import PagedJsonBudget, PagedJsonSourceError
from spicy_docs.sources.courtlistener.search import (
    COURTLISTENER,
    CourtListenerSearchReader,
    CourtListenerTraversalBudget,
    search_url,
)
from spicy_docs.sources.lda import LDA, LdaFilingsReader, filings_url
from spicy_docs.transport import capture, retry
from spicy_docs.transport.resume import ResumeError, RetainedGetTraversal, TraversalCheckpoint

FIXTURES = Path(__file__).parent / "fixtures" / "listings"
LDA_PAGE = (FIXTURES / "lda-filings-p1.json").read_bytes()
RECAP = (FIXTURES / "courtlistener-search-recap.json").read_bytes()
OPINIONS = (FIXTURES / "courtlistener-search-opinions.json").read_bytes()
BUDGET = PagedJsonBudget(3, 256 * 1024, 7, 0)


class Transport(httpx.MockTransport):
    def __init__(self, *bodies):
        self.bodies = iter(bodies)
        self.calls = []
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append(request)
        return httpx.Response(
            200, stream=httpx.ByteStream(next(self.bodies)), headers={"content-type": "application/json"}
        )


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(retry.random, "uniform", lambda *_: 0)


def test_families_state_optional_token_credentials():
    """Both families declare optional ``Token {key}`` Authorization credentials and ``next``/``count`` paths."""
    for family in (LDA, COURTLISTENER):
        assert family.credential_header == "Authorization" and family.credential_format == "Token {key}"
        assert not family.requires_credential and family.next_path == ("next",) and family.count_path == ("count",)


def test_lda_filings_url_and_refusals():
    """Builds the exact filings URL for year, date window and ordering, refusing values outside the declared bounds."""
    assert filings_url(filing_year=2026, page_size=2) == (
        "https://lda.gov/api/v1/filings/?filing_year=2026&ordering=dt_posted&page=1&page_size=2"
    )
    assert filings_url(posted_after="2026-09-01", posted_before="2026-09-14", ordering="-dt_posted") == (
        "https://lda.gov/api/v1/filings/?filing_dt_posted_after=2026-09-01&filing_dt_posted_before=2026-09-14"
        "&ordering=-dt_posted&page=1&page_size=25"
    )
    for kwargs in (
        {"filing_year": 1998},
        {"page_size": 26},
        {"page_size": 0},
        {"ordering": "income"},
        {"posted_after": "2026-9-1"},
        {"posted_after": "2026-09-02", "posted_before": "2026-09-01"},
    ):
        with pytest.raises(PagedJsonSourceError):
            filings_url(**kwargs)


def test_lda_pinned_page_parses_keyless_and_with_a_token():
    """A pinned LDA page parses with or without a key, sending Authorization only when one is given."""
    transport = Transport(LDA_PAGE, LDA_PAGE)
    with LdaFilingsReader(budget=BUDGET, transport=transport) as keyless:
        page = keyless.page(filings_url(filing_year=2026, page_size=2), records_key="results")
    with LdaFilingsReader(budget=BUDGET, api_key="abc123", transport=transport) as keyed:
        keyed.page(filings_url(filing_year=2026, page_size=2), records_key="results")
    assert page.declared_count == 56448 and len(page.records) == 2
    assert page.next_url == "https://lda.gov/api/v1/filings/?filing_year=2026&ordering=dt_posted&page=2&page_size=2"
    assert page.records[0]["filing_uuid"] and page.records[0]["filing_year"] == 2026
    assert "authorization" not in transport.calls[0].headers
    assert transport.calls[1].headers["authorization"] == "Token abc123"


def test_lda_walk_ends_when_the_count_is_met():
    """The walk stops at the declared count even though a next link remains."""
    first = json.loads(LDA_PAGE)
    first["count"] = 4
    second = json.loads(LDA_PAGE)
    second["count"], second["next"] = 4, None
    transport = Transport(json.dumps(first).encode(), json.dumps(second).encode())
    with LdaFilingsReader(budget=BUDGET, transport=transport) as source:
        pages = list(source.filings(filings_url(filing_year=2026, page_size=2)))
    assert [len(p.records) for p in pages] == [2, 2]


def test_courtlistener_search_url_and_refusals():
    """Builds the exact search URL per kind, order, court, filed-after and query, and refuses malformed values."""
    assert search_url(kind="r", filed_after="2026-09-01") == (
        "https://www.courtlistener.com/api/rest/v4/search/?type=r&order_by=dateFiled+asc&filed_after=09%2F01%2F2026"
    )
    assert search_url(kind="o", order_by="dateFiled desc", court="scotus", q="habeas") == (
        "https://www.courtlistener.com/api/rest/v4/search/?type=o&order_by=dateFiled+desc&court=scotus&q=habeas"
    )
    for kwargs in (
        {"kind": "d"},
        {"kind": "r", "order_by": "score desc"},
        {"kind": "r", "court": "SCOTUS"},
        {"kind": "r", "filed_after": "09/01/2026"},
        {"kind": "r", "q": " "},
    ):
        with pytest.raises(PagedJsonSourceError):
            search_url(**kwargs)


def test_courtlistener_pinned_pages_parse_with_cursor_continuations():
    """Pinned recap and opinion pages parse and expose a cursor next URL, with no Authorization when keyless."""
    transport = Transport(RECAP, OPINIONS)
    with CourtListenerSearchReader(budget=BUDGET, transport=transport) as source:
        recap = source.page(search_url(kind="r", filed_after="2026-09-01"), records_key="results")
        opinions = source.page(search_url(kind="o", filed_after="2026-09-01"), records_key="results")
    assert recap.declared_count == 48184 and len(recap.records) == 20
    assert "cursor=" in recap.next_url and recap.next_url.startswith(
        "https://www.courtlistener.com/api/rest/v4/search/?"
    )
    assert recap.records[0]["docket_id"] and "dateFiled" in recap.records[0]
    assert opinions.declared_count == 1464 and opinions.records[0]["cluster_id"]
    assert "authorization" not in transport.calls[0].headers


@pytest.mark.parametrize("kind", ["r", "d"])
@pytest.mark.parametrize("counts", [(2100, 2110), (2001, 2010)])
def test_courtlistener_docket_estimates_do_not_bound_terminal_population(kind, counts):
    """Publisher documents approximate cardinality above 2,000, not an exact row total."""
    first = search_url(kind="r").replace("type=r", f"type={kind}")
    next_url = "https://www.courtlistener.com/api/rest/v4/search/?cursor=second"
    transport = Transport(
        json.dumps(
            {"count": counts[0], "next": next_url, "results": [{"docket_id": n} for n in range(1, 1001)]}
        ).encode(),
        json.dumps(
            {"count": counts[1], "next": None, "results": [{"docket_id": n} for n in range(1001, 2051)]}
        ).encode(),
    )
    with CourtListenerSearchReader(budget=BUDGET, transport=transport) as source:
        pages = list(source.search(first))
    assert [page.declared_count for page in pages] == list(counts)
    assert sum(len(page.records) for page in pages) == 2050
    assert pages[-1].next_url is None
    assert str(transport.calls[1].url) == next_url


def test_courtlistener_opinion_counts_stay_exact_after_docket_walk():
    transport = Transport(
        b'{"count":2100,"next":null,"results":[{"docket_id":1}]}',
        b'{"count":2,"next":null,"results":[{"cluster_id":1}]}',
    )
    with CourtListenerSearchReader(budget=BUDGET, transport=transport) as source:
        assert len(list(source.search(search_url(kind="r")))) == 1
        with pytest.raises(PagedJsonSourceError, match="declared and observed record counts differ"):
            list(source.search(search_url(kind="o")))


@pytest.mark.parametrize("kind", ["r", "o"])
def test_courtlistener_missing_next_refuses_instead_of_ending_walk(kind):
    transport = Transport(b'{"count":1,"results":[{"docket_id":1,"cluster_id":1}]}')
    with (
        CourtListenerSearchReader(budget=BUDGET, transport=transport) as source,
        pytest.raises(PagedJsonSourceError, match="omitted its next cursor"),
    ):
        list(source.search(search_url(kind=kind)))


@pytest.mark.parametrize("kind", ["r", "d"])
@pytest.mark.parametrize("count,rows", [(2, 1), (1, 2), (2000, 1999), (2000, 2001)])
def test_courtlistener_small_docket_counts_remain_exact(kind, count, rows):
    url = search_url(kind="r").replace("type=r", f"type={kind}")
    transport = Transport(
        json.dumps({"count": count, "next": None, "results": [{"docket_id": n} for n in range(1, rows + 1)]}).encode()
    )
    with (
        CourtListenerSearchReader(budget=BUDGET, transport=transport) as source,
        pytest.raises(PagedJsonSourceError, match="counts differ|more records"),
    ):
        list(source.search(url))


def test_courtlistener_small_docket_count_drift_refuses_even_if_later_count_is_large():
    transport = Transport(
        b'{"count":2,"next":"https://www.courtlistener.com/api/rest/v4/search/?cursor=two","results":[{"docket_id":1}]}',
        b'{"count":2100,"next":null,"results":[{"docket_id":2}]}',
    )
    with (
        CourtListenerSearchReader(budget=BUDGET, transport=transport) as source,
        pytest.raises(PagedJsonSourceError, match="count changed"),
    ):
        list(source.search(search_url(kind="r")))


@pytest.mark.parametrize("kind", ["r", "o"])
@pytest.mark.parametrize(
    "payload,error",
    [
        ({"count": 2100, "next": None, "results": []}, "empty search"),
        ({"next": None, "results": [{"docket_id": 1, "cluster_id": 1}]}, "omitted its declared count"),
    ],
)
def test_courtlistener_empty_positive_or_missing_count_refuses(kind, payload, error):
    with (
        CourtListenerSearchReader(budget=BUDGET, transport=Transport(json.dumps(payload).encode())) as source,
        pytest.raises(PagedJsonSourceError, match=error),
    ):
        list(source.search(search_url(kind=kind)))


def test_courtlistener_advisory_walk_allows_empty_terminal_after_observed_rows():
    transport = Transport(
        b'{"count":2100,"next":"https://www.courtlistener.com/api/rest/v4/search/?cursor=two","results":[{"docket_id":1}]}',
        b'{"count":2100,"next":null,"results":[]}',
    )
    with CourtListenerSearchReader(budget=BUDGET, transport=transport) as source:
        assert sum(len(page.records) for page in source.search(search_url(kind="r"))) == 1


@pytest.fixture
def fake_clock(monkeypatch):
    class Clock:
        seconds = 0.0

        def monotonic(self):
            return self.seconds

        def now(self):
            return datetime(2026, 10, 18, tzinfo=UTC) + timedelta(seconds=self.seconds)

        def sleep(self, delay):
            self.seconds += delay

    clock = Clock()
    monkeypatch.setattr(capture.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(capture.time, "sleep", clock.sleep)
    return clock


def search_page(identity, *, count=2, cursor=None):
    body = json.dumps({"count": count, "next": cursor, "results": [{"cluster_id": identity}]}).encode()
    return httpx.Response(200, stream=httpx.ByteStream(body), headers={"content-type": "application/json"})


def retained_court_prefix(tmp_path, *, count=4):
    urls = [search_url(kind="o"), *(f"https://www.courtlistener.com/api/rest/v4/search/?cursor={i}" for i in (2, 3, 4))]
    checkpoint = TraversalCheckpoint(
        tmp_path / "checkpoint.json", selection_sha256="sha256:" + "a" * 64, first_url=urls[0]
    )
    paths = []
    for i in range(2):
        body = json.dumps({"count": count, "next": urls[i + 1], "results": [{"cluster_id": i + 1}]}).encode()
        path = tmp_path / f"page-{i}.json"
        path.write_bytes(body)
        checkpoint.commit(
            url=urls[i],
            next_url=urls[i + 1],
            capture_sha256="sha256:" + sha256(body).hexdigest(),
            declared_count=count,
            observed_at=f"2026-10-01T00:00:0{i}Z",
        )
        paths.append(path)
    return checkpoint, paths, urls


@pytest.mark.parametrize("attempts", [3, 4])
def test_retained_court_prefix_keeps_attempt_budget_but_only_paces_live(tmp_path, fake_clock, attempts):
    progress, paths, urls = retained_court_prefix(tmp_path)
    starts = []

    def live(request):
        starts.append((str(request.url), fake_clock.seconds))
        identity = 3 if str(request.url) == urls[2] else 4
        return search_page(identity, count=4, cursor=urls[3] if identity == 3 else None)

    transport = progress.replay_transport(paths, httpx.MockTransport(live))
    with CourtListenerSearchReader(
        budget=PagedJsonBudget(3, 1024, 7, 12),
        transport=transport,
        clock=fake_clock.now,
        traversal_budget=CourtListenerTraversalBudget(attempts, 12),
    ) as reader:
        walk = reader.search(urls[0])
        first, second, third = next(walk), next(walk), next(walk)
        assert [p.records[0]["cluster_id"] for p in (first, second, third)] == [1, 2, 3]
        assert [first.capture.observed_at, second.capture.observed_at] == [
            p["observed_at"] for p in progress.state["pages"]
        ]
        assert [first.capture.body, second.capture.body] == [p.read_bytes() for p in paths]
        assert fake_clock.seconds == 0 and starts == [(urls[2], 0)]
        if attempts == 3:
            with pytest.raises(PagedJsonSourceError, match="total request") as raised:
                next(walk)
            assert raised.value.traversal_allocation["requestCount"] == 3
            assert raised.value.traversal_allocation["waitedSeconds"] == 0
        else:
            assert [p.records[0]["cluster_id"] for p in walk] == [4]
            assert starts == [(urls[2], 0), (urls[3], 12)]
            reader.start_external_request()
            assert fake_clock.seconds == 24  # Replay and page resets did not reset the live pacing clock.


@pytest.mark.parametrize("wait_budget", [19, 20])
def test_retained_court_prefix_keeps_live_retry_after_and_wait_budget(tmp_path, fake_clock, wait_budget):
    progress, paths, urls = retained_court_prefix(tmp_path, count=3)
    starts = []
    responses = iter((httpx.Response(429, headers={"Retry-After": "20"}), search_page(3, count=3)))

    def live(request):
        starts.append(fake_clock.seconds)
        assert str(request.url) == urls[2]
        return next(responses)

    with CourtListenerSearchReader(
        budget=PagedJsonBudget(3, 1024, 7, 12),
        clock=fake_clock.now,
        transport=progress.replay_transport(paths, httpx.MockTransport(live)),
        traversal_budget=CourtListenerTraversalBudget(4, wait_budget),
    ) as reader:
        walk = reader.search(urls[0])
        next(walk)
        next(walk)
        if wait_budget == 19:
            with pytest.raises(PagedJsonSourceError, match="wait would exceed") as raised:
                next(walk)
            assert raised.value.traversal_allocation["requestCount"] == 3
            assert raised.value.traversal_allocation["retryAfterSeconds"] == 20
            assert starts == [0] and fake_clock.seconds == 0
        else:
            assert [p.records[0]["cluster_id"] for p in walk] == [3]
            assert starts == [0, 20]


@pytest.mark.parametrize("failure", ["corrupt", "cursor", "post", "bytes", "budget"])
def test_retained_court_refusal_never_falls_through_to_live(tmp_path, fake_clock, failure):
    progress, paths, urls = retained_court_prefix(tmp_path)
    transport = progress.replay_transport(paths, httpx.MockTransport(lambda r: pytest.fail("unexpected network")))
    if failure == "corrupt":
        paths[0].write_bytes(b"changed")
    with CourtListenerSearchReader(
        budget=PagedJsonBudget(1, 1024, 7, 12), transport=transport, clock=fake_clock.now
    ) as reader:
        if failure == "budget":
            reader._http.capture(urls[0], max_bytes=1024)
        with pytest.raises((ResumeError, PagedJsonSourceError)):
            reader._http.capture(
                urls[1] if failure in {"cursor", "budget"} else urls[0],
                max_bytes=1 if failure == "bytes" else 1024,
                method="POST" if failure == "post" else "GET",
                content=b"{}" if failure == "post" else None,
            )
        assert reader.request_count == 1 and fake_clock.seconds == 0
        if failure == "budget":
            assert transport.index == 1  # Budget refusal cannot consume the next retained page.


def test_retained_consumer_wrapper_preserves_unpaced_replay_and_custody(tmp_path, fake_clock):
    first = search_url(kind="o")
    second = "https://www.courtlistener.com/api/rest/v4/search/?cursor=two"
    consumer = RetainedGetTraversal(
        tmp_path, selection={"source_identity": "selected-court-search"}, first_url=first, max_page_bytes=1024
    )
    options = {
        "reader_factory": lambda transport: CourtListenerSearchReader(
            budget=PagedJsonBudget(3, 1024, 7, 12),
            transport=transport,
            clock=fake_clock.now,
            traversal_budget=CourtListenerTraversalBudget(2, 12),
        ),
        "walk": lambda reader, url: reader.search(url),
        "identity": lambda row: str(row["cluster_id"]),
        "source_identity": "selected-court-search",
    }
    bodies = iter((search_page(1, cursor=second), search_page(2)))
    initial = consumer.run(**options, live_transport=httpx.MockTransport(lambda r: next(bodies)))
    assert fake_clock.seconds == 12
    custody = {p.name: p.read_bytes() for p in (tmp_path / "capture-receipts").iterdir()}
    replayed = consumer.run(**options, live_transport=httpx.MockTransport(lambda r: pytest.fail("unexpected network")))
    assert fake_clock.seconds == 12
    assert replayed["pages"] == initial["pages"]
    assert {p.name: p.read_bytes() for p in (tmp_path / "capture-receipts").iterdir()} == custody


@pytest.mark.parametrize("header,expected_last", [("20", 32), ("date", 32), ("past", 24), ("invalid", 24)])
def test_courtlistener_traversal_honors_server_timing_and_pacing(fake_clock, header, expected_last, capsys):
    next_url = "https://www.courtlistener.com/api/rest/v4/search/?cursor=two"
    if header in ("date", "past"):
        header = format_datetime(fake_clock.now() + timedelta(seconds=32 if header == "date" else 0), usegmt=True)
    responses = iter(
        (search_page(1, cursor=next_url), httpx.Response(429, headers={"Retry-After": header}), search_page(2))
    )
    starts = []

    def handle(request):
        starts.append(fake_clock.seconds)
        return next(responses)

    with CourtListenerSearchReader(
        budget=PagedJsonBudget(3, 1024, 7, 12),
        traversal_budget=CourtListenerTraversalBudget(3, 40),
        transport=httpx.MockTransport(handle),
        clock=fake_clock.now,
    ) as reader:
        pages = list(reader.search(search_url(kind="o")))
    assert [page.records[0]["cluster_id"] for page in pages] == [1, 2]
    assert starts == [0, 12, expected_last]
    assert "with caller-owned wait" in capsys.readouterr().err


def test_courtlistener_total_attempts_include_retries_across_pages_and_keep_partial_captures(fake_clock, monkeypatch):
    next_url = "https://www.courtlistener.com/api/rest/v4/search/?cursor=two"
    last_url = "https://www.courtlistener.com/api/rest/v4/search/?cursor=three"
    first, second = search_page(1, count=3, cursor=next_url), search_page(2, count=3, cursor=last_url)
    expected = [
        json.dumps({"count": 3, "next": cursor, "results": [{"cluster_id": identity}]}).encode()
        for identity, cursor in ((1, next_url), (2, last_url))
    ]
    responses = iter((first, httpx.Response(503), second))
    calls = []
    monkeypatch.setattr(retry.random, "uniform", lambda *_: 2.0)

    def handle(request):
        calls.append((request, fake_clock.seconds))
        return next(responses)

    with CourtListenerSearchReader(
        budget=PagedJsonBudget(3, 1024, 7, 12),
        api_key="private-test-key",
        traversal_budget=CourtListenerTraversalBudget(3, 100),
        transport=httpx.MockTransport(handle),
        clock=fake_clock.now,
    ) as reader:
        walk = reader.search(search_url(kind="o"))
        pages = [next(walk), next(walk)]
        with pytest.raises(PagedJsonSourceError, match="incomplete: deferred.*total request") as raised:
            next(walk)
    assert [page.capture.body for page in pages] == expected
    assert [when for _, when in calls] == [0, 12, 24]
    assert all(request.headers["authorization"] == "Token private-test-key" for request, _ in calls)
    assert raised.value.traversal_allocation == {
        "requestCount": 3,
        "maxRequests": 3,
        "waitedSeconds": 24,
        "maxWaitSeconds": 100,
        "retryAfterSeconds": None,
    }
    assert raised.value.courtlistener_traversal == {
        "url": search_url(kind="o"),
        "nextUrl": last_url,
        "completedPages": 2,
        "observedCount": 2,
    }
    assert raised.value.paged_json_acquisition["url"] == last_url
    assert "private-test-key" not in str(raised.value.__dict__)


@pytest.mark.parametrize("header", ["3600", "date"])
def test_courtlistener_long_cooldown_defers_without_sleep_or_losing_success(fake_clock, header):
    next_url = "https://www.courtlistener.com/api/rest/v4/search/?cursor=two"
    if header == "date":
        header = format_datetime(fake_clock.now() + timedelta(seconds=3612), usegmt=True)
    responses = iter((search_page(1, cursor=next_url), httpx.Response(429, headers={"Retry-After": header})))
    calls = []

    def handle(request):
        calls.append(request)
        return next(responses)

    with CourtListenerSearchReader(
        budget=PagedJsonBudget(3, 1024, 7, 12),
        traversal_budget=CourtListenerTraversalBudget(5, 60),
        transport=httpx.MockTransport(handle),
        clock=fake_clock.now,
    ) as reader:
        walk = reader.search(search_url(kind="o"))
        retained = next(walk)
        with pytest.raises(PagedJsonSourceError, match="incomplete: deferred.*wait") as raised:
            next(walk)
    assert len(calls) == 2 and fake_clock.seconds == 12
    assert retained.records == ({"cluster_id": 1},) and json.loads(retained.capture.body)["next"] == next_url
    assert raised.value.traversal_allocation["retryAfterSeconds"] == 3600
    assert raised.value.traversal_allocation["waitedSeconds"] == 12
    assert raised.value.courtlistener_traversal["nextUrl"] == next_url


def test_courtlistener_wait_allocation_is_shared_across_pages(fake_clock):
    next_url = "https://www.courtlistener.com/api/rest/v4/search/?cursor=two"
    responses = iter(
        (
            httpx.Response(429, headers={"Retry-After": "15"}),
            search_page(1, cursor=next_url),
            httpx.Response(429, headers={"Retry-After": "15"}),
        )
    )
    calls = []

    def handle(request):
        calls.append(request)
        return next(responses)

    with CourtListenerSearchReader(
        budget=PagedJsonBudget(3, 1024, 7, 0),
        traversal_budget=CourtListenerTraversalBudget(5, 20),
        transport=httpx.MockTransport(handle),
        clock=fake_clock.now,
    ) as reader:
        walk = reader.search(search_url(kind="o"))
        assert next(walk).records == ({"cluster_id": 1},)
        with pytest.raises(PagedJsonSourceError, match="wait would exceed") as raised:
            next(walk)
    assert len(calls) == 3 and fake_clock.seconds == 15
    assert raised.value.traversal_allocation["waitedSeconds"] == 15


@pytest.mark.parametrize("status", [429, 503])
def test_courtlistener_page_attempt_cap_still_refuses_incomplete_walk(fake_clock, status):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, headers={"Retry-After": "0"})

    with (
        CourtListenerSearchReader(
            budget=PagedJsonBudget(2, 1024, 7, 0),
            traversal_budget=CourtListenerTraversalBudget(5, 20),
            transport=httpx.MockTransport(handle),
            clock=fake_clock.now,
        ) as reader,
        pytest.raises(PagedJsonSourceError, match="incomplete: deferred.*page retry bound") as raised,
    ):
        list(reader.search(search_url(kind="o")))
    assert len(calls) == 2 and raised.value.traversal_allocation["requestCount"] == 2


@pytest.mark.parametrize("requests,wait", [(0, 10), (True, 10), (2, -1), (2, float("inf")), (2, True)])
def test_courtlistener_traversal_allocation_refuses_invalid_limits(requests, wait):
    with pytest.raises(ValueError):
        CourtListenerTraversalBudget(requests, wait)
