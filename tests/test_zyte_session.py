"""The Zyte browser-session rung: a same-origin fetch from a session page, returned as the captured raw response.

All offline: the provider is a scripted ``urlopen`` (the fetcher) or a scripted resolved client (the ladder), so
every check runs on the real code path and no request leaves the machine.
"""

from __future__ import annotations

import base64
import json
from types import SimpleNamespace

import httpx
import pytest

from spicy_docs.sources import walled_fetch as walled_fetch_module
from spicy_docs.sources import zyte
from spicy_docs.sources.walled_fetch import Transport, origin_root
from spicy_docs.transport import capture as capture_module
from spicy_docs.transport.source_acquirer import SourceAcquirer

TARGET = "https://www.senate.gov/legislative/LIS_MEMBER/cvc_member_data.xml"
ROOT = "https://www.senate.gov/"
XML = b'<?xml version="1.0" encoding="UTF-8"?><senators><senator><name>A</name></senator></senators>'
HTML_PAGE = b"<!DOCTYPE html><html><head><title>One moment</title></head><body>Please wait</body></html>"


SESSION_PAGE = "<html><head><title>U.S. Senate</title></head><body>home page</body></html>"


def _envelope(captures: list[dict]) -> bytes:
    return json.dumps(
        {"url": ROOT, "statusCode": 200, "browserHtml": SESSION_PAGE, "networkCapture": captures}
    ).encode()


def _capture(url: str = TARGET, body: bytes = XML, status: int | None = 200, **stated) -> dict:
    item = {"url": url, "httpResponseBody": base64.b64encode(body).decode(), "headers": {"content-type": "text/xml"}}
    if status is not None:
        item["statusCode"] = status
    return {**item, **stated}


class _Response:
    def __init__(self, payload: bytes) -> None:
        self.payload, self.headers = payload, {"x-zyte-request-id": "zyte-req-1"}

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None

    def read(self, limit: int) -> bytes:
        return self.payload[:limit]


def _provider(monkeypatch, payload: bytes) -> list:
    requests = []

    def open_request(request, *, timeout: float):
        requests.append(json.loads(request.data))
        return _Response(payload)

    monkeypatch.setattr(zyte.urllib.request, "urlopen", open_request)
    return requests


def _fetch(**kwargs):
    return zyte.ZyteHttpFetcher(token="test-token").fetch_in_session(
        TARGET, session_url=ROOT, timeout_seconds=9.0, max_bytes=100_000, **kwargs
    )


def test_the_session_fetch_returns_the_captured_bytes_never_the_rendered_page(monkeypatch) -> None:
    requests = _provider(monkeypatch, _envelope([_capture()]))
    response = _fetch()
    assert response.body == XML and b"home page" not in response.body
    assert (response.status_code, response.resolved_url, response.content_type) == (200, TARGET, "text/xml")
    assert response.mode == zyte.NETWORK_CAPTURE and response.request_id == "zyte-req-1"
    assert response.capture_fields == ("headers", "httpResponseBody", "statusCode", "url")
    [sent] = requests
    assert sent["url"] == ROOT and sent["browserHtml"] is True
    assert sent["actions"][0] == {"action": "evaluate", "source": f"fetch({json.dumps(TARGET)})"}
    assert sent["networkCapture"] == [
        {"filterType": "url", "httpResponseBody": True, "value": TARGET, "matchType": "contains"}
    ]


def test_the_evaluate_source_is_one_escaped_string_literal(monkeypatch) -> None:
    """A quote the browser keeps reaches the page inside one JSON-escaped literal; ones it would encode never do."""
    kept = TARGET + "?q='x'"
    requests = _provider(monkeypatch, _envelope([_capture(url=kept)]))
    zyte.ZyteHttpFetcher(token="test-token").fetch_in_session(
        kept, session_url=ROOT, timeout_seconds=9.0, max_bytes=100_000
    )
    assert requests[0]["actions"][0]["source"] == 'fetch("' + TARGET + "?q='x'" + '")'
    for rewritten in (TARGET + '?q="x"', TARGET + "?q=\u2028"):
        requests.clear()
        with pytest.raises(zyte.ZyteTransportError, match="browser's own form"):
            zyte.ZyteHttpFetcher(token="test-token").fetch_in_session(
                rewritten, session_url=ROOT, timeout_seconds=9.0, max_bytes=100_000
            )
        assert requests == []
    # The literal itself escapes both, should a caller ever reach it with them.
    assert json.dumps('a"\u2028b') == '"a\\"\\u2028b"'


#: The shape of a served capture item (2026-11-09): status, a headers object, the interception's own status,
#: and an echo of its filter, which repeats ``filterType`` with the same value.
SERVED_ITEM = (
    '{{"interceptionStatus": {{"status": "{interception}"}}, "statusCode": {status}, "httpResponseBody": "{body}",'
    ' "url": "{url}", "headers": {{"content-type": "text/xml", "content-encoding": "gzip"}},'
    ' "filter": {{"filterType": "url", "value": "{url}", "matchType": "contains", "filterType": "url",'
    ' "httpResponseBody": true}}, "request": {{"method": "GET", "url": "{url}", "headers": {{}}}}}}'
)


def _served(status=200, interception="success") -> bytes:
    item = SERVED_ITEM.format(status=status, body=base64.b64encode(XML).decode(), url=TARGET, interception=interception)
    return _envelope([]).replace(b'"networkCapture": []', f'"networkCapture": [{item}]'.encode())


def test_a_served_capture_item_is_read(monkeypatch) -> None:
    _provider(monkeypatch, _served())
    response = _fetch()
    assert (response.status_code, response.content_type, response.body) == (200, "text/xml", XML)
    assert response.capture_fields == (
        "filter",
        "headers",
        "httpResponseBody",
        "interceptionStatus",
        "request",
        "statusCode",
        "url",
    )


def test_only_a_listed_field_may_repeat_and_only_with_its_value(monkeypatch) -> None:
    _provider(
        monkeypatch,
        _served().replace(b'"filterType": "url", "httpResponseBody"', b'"filterType": "xpath", "httpResponseBody"'),
    )
    with pytest.raises(zyte.ZyteTransportError, match="repeats field 'filterType'"):
        _fetch()
    _provider(
        monkeypatch,
        _served().replace(b'"matchType": "contains",', b'"matchType": "contains", "matchType": "contains",'),
    )
    with pytest.raises(zyte.ZyteTransportError, match="repeats field 'matchType'"):
        _fetch()


def test_the_target_capture_is_chosen_among_near_misses(monkeypatch) -> None:
    _provider(monkeypatch, _envelope([_capture(url=TARGET + "?other=1", body=b"<other/>"), _capture()]))
    assert _fetch().body == XML


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        # A capture of another URL (one that merely contains the target) is never the target's response.
        (_envelope([_capture(url=TARGET + "?other=1")]), "no response for the exact target URL"),
        (_envelope([]), "no response for the exact target URL"),
        (_envelope([_capture(), _capture(body=b"<senators/>")]), "more than one different response"),
        (_envelope([_capture(status=None)]), "stated no status"),
        (_envelope([_capture(status=302)]), "redirect"),
        (_served(interception="failed"), "did not intercept"),
    ],
    ids=["url-mismatch", "no-capture", "two-bodies", "no-status", "redirect", "interception-failed"],
)
def test_the_session_fetch_refuses_anything_but_one_exact_captured_response(monkeypatch, payload, message):
    _provider(monkeypatch, payload)
    with pytest.raises(zyte.ZyteTransportError, match=message):
        _fetch()


@pytest.mark.parametrize(
    "target",
    [
        TARGET + "#top",
        TARGET + "#",
        "https://WWW.senate.gov/legislative/LIS_MEMBER/cvc_member_data.xml",
        "https://www.senate.gov:443/legislative/LIS_MEMBER/cvc_member_data.xml",
        "https://www.senate.gov/legislative/./LIS_MEMBER/cvc_member_data.xml",
        "https://www.senate.gov/legislative/LIS MEMBER/cvc_member_data.xml",
        "https://www.senate.gov/legislative/LIS_MEMBER/cvc_member_data.xml?q=a\u00e9",
    ],
    ids=["fragment", "empty-fragment", "upper-host", "default-port", "dot-segment", "space", "non-ascii"],
)
def test_a_target_the_browser_would_rewrite_is_refused_before_any_request(monkeypatch, target) -> None:
    requests = _provider(monkeypatch, _envelope([_capture()]))
    with pytest.raises(zyte.ZyteTransportError):
        zyte.ZyteHttpFetcher(token="test-token").fetch_in_session(
            target, session_url="https://www.senate.gov/", timeout_seconds=9.0, max_bytes=100_000
        )
    assert requests == []


def test_the_session_page_must_share_the_targets_origin(monkeypatch) -> None:
    _provider(monkeypatch, _envelope([_capture()]))
    with pytest.raises(zyte.ZyteTransportError, match="origin"):
        zyte.ZyteHttpFetcher(token="test-token").fetch_in_session(
            TARGET, session_url="https://example.gov/", timeout_seconds=9.0, max_bytes=100_000
        )
    with pytest.raises(walled_fetch_module.WalledFetchError, match="origin"):
        walled_fetch_module.walled_fetch(
            TARGET, max_bytes=10, timeout_seconds=1, session_rung=True, session_page="https://example.gov/"
        )
    with pytest.raises(walled_fetch_module.WalledFetchError, match="session_rung"):
        walled_fetch_module.walled_fetch(TARGET, max_bytes=10, timeout_seconds=1, session_page=ROOT)
    assert origin_root(TARGET) == ROOT


# --- the rung on the shared ladder, through SourceAcquirer.capture_walled -------------------------------


class _Raw:
    """A resolved provider client whose raw rungs fail the way senate.gov answered them on 2026-11-09."""

    def __init__(self, name, calls, error):
        self.name, self.calls, self.error = name, calls, error

    def fetch(self, url, **_kwargs):
        self.calls.append(self.name)
        raise self.error(f"{self.name} acquisition failed with HTTP 520")


class _Zyte(_Raw):
    def __init__(self, calls, session_answer):
        super().__init__("zyte", calls, zyte.ZyteTransportError)
        self.session_answer = session_answer

    def fetch_in_session(self, url, *, session_url, timeout_seconds, max_bytes):
        self.calls.append(("session", session_url))
        status, body, content_type = self.session_answer
        return SimpleNamespace(
            resolved_url=url, status_code=status, content_type=content_type, body=body, request_id="zyte-session-1"
        )


def _ladder(monkeypatch, session_answer=(200, XML, "text/xml")):
    from spicy_docs.sources.firecrawl import FirecrawlTransportError

    elapsed = [0.0]
    monkeypatch.setattr(capture_module.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(capture_module.time, "sleep", lambda delay: elapsed.__setitem__(0, elapsed[0] + delay))
    calls = []
    proxies = walled_fetch_module.ProxyFetchers(
        zyte=_Zyte(calls, session_answer), firecrawl=_Raw("firecrawl", calls, FirecrawlTransportError)
    )
    monkeypatch.setattr(walled_fetch_module.ProxyFetchers, "from_environment", classmethod(lambda _cls: proxies))
    return calls


def _source(max_requests=4):
    def handler(_request):
        return httpx.Response(403, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(b"Forbidden"))

    return SourceAcquirer(
        max_requests=max_requests,
        timeout_seconds=1,
        min_request_interval_seconds=0,
        user_agent="test-agent",
        label="test",
        error_type=ValueError,
        context_key="test_context",
        transport=httpx.MockTransport(handler),
        keyless=True,
    )


def _capture_walled(source, **kwargs):
    return source.capture_walled(
        TARGET,
        media_types=("text/xml", "application/xml"),
        parse=lambda response, _limit: response.body,
        max_bytes=100_000,
        unavailable=lambda _response: ValueError("unavailable"),
        context={"operation": "test"},
        publisher_page=lambda body: body.lstrip().startswith((b"<?xml", b"<senators")),
        **kwargs,
    )


def test_the_session_rung_serves_after_the_raw_rungs_and_is_charged_to_the_budget(monkeypatch) -> None:
    calls = _ladder(monkeypatch)
    with _source() as source:
        body, capture, answer = _capture_walled(source, session_rung=True)
        assert source.request_count == 4
    assert body == capture.body == XML
    assert answer.transport is Transport.ZYTE_SESSION and answer.request_id == "zyte-session-1"
    assert calls == ["zyte", "firecrawl", ("session", ROOT)]


def test_a_named_session_page_is_the_page_opened(monkeypatch) -> None:
    calls = _ladder(monkeypatch)
    with _source() as source:
        _capture_walled(source, session_rung=True, session_page="https://www.senate.gov/committees/")
    assert calls[-1] == ("session", "https://www.senate.gov/committees/")


def test_without_the_opt_in_the_session_rung_never_runs(monkeypatch) -> None:
    calls = _ladder(monkeypatch)
    with _source() as source, pytest.raises(walled_fetch_module.WalledFetchError) as raised:
        _capture_walled(source)
    assert calls == ["zyte", "firecrawl"]
    assert [outcome.transport for outcome in raised.value.rung_outcomes] == [
        Transport.DIRECT,
        Transport.ZYTE_HTTP,
        Transport.FIRECRAWL_RAW,
    ]


def test_html_captured_where_xml_was_requested_is_refused_as_an_error_page(monkeypatch) -> None:
    calls = _ladder(monkeypatch, session_answer=(200, HTML_PAGE, "text/html"))
    with _source() as source, pytest.raises(ValueError) as raised:
        _capture_walled(source, session_rung=True)
    assert calls[-1] == ("session", ROOT)
    session = raised.value.rung_outcomes[-1]
    assert (session.transport, session.kind, session.body) == (Transport.ZYTE_SESSION, "error-page", HTML_PAGE)


def test_a_budget_without_room_for_the_session_rung_stops_before_it(monkeypatch) -> None:
    calls = _ladder(monkeypatch)
    with _source(max_requests=3) as source:
        with pytest.raises(walled_fetch_module.WalledFetchError, match="stops before the session rung"):
            _capture_walled(source, session_rung=True)
        assert source.request_count == 0
    assert calls == []


def test_session_rung_retries_within_budget_and_records_outcomes_and_warnings(monkeypatch, caplog) -> None:
    from spicy_docs.sources.firecrawl import FirecrawlTransportError

    elapsed = [0.0]
    sleeps = []
    monkeypatch.setattr(capture_module.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(capture_module.time, "sleep", lambda delay: elapsed.__setitem__(0, elapsed[0] + delay))
    monkeypatch.setattr(walled_fetch_module.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(
        walled_fetch_module.time,
        "sleep",
        lambda delay: (sleeps.append(delay), elapsed.__setitem__(0, elapsed[0] + delay)),
    )

    class RetryingZyte(_Raw):
        def __init__(self, calls):
            super().__init__("zyte", calls, zyte.ZyteTransportError)
            self.session_attempts = 0

        def fetch_in_session(self, url, *, session_url, timeout_seconds, max_bytes):
            self.session_attempts += 1
            self.calls.append(("session", self.session_attempts, session_url))
            if self.session_attempts == 1:
                raise zyte.ZyteTransportError("Zyte acquisition failed with HTTP 520 (/download/temporary-error)")
            if self.session_attempts == 2:
                return SimpleNamespace(
                    resolved_url=url,
                    status_code=403,
                    content_type="text/html",
                    body=b"<title>Access Denied</title>",
                    request_id="zyte-session-2",
                )
            return SimpleNamespace(
                resolved_url=url,
                status_code=200,
                content_type="text/xml",
                body=XML,
                request_id="zyte-session-3",
            )

    calls = []
    proxies = walled_fetch_module.ProxyFetchers(
        zyte=RetryingZyte(calls), firecrawl=_Raw("firecrawl", calls, FirecrawlTransportError)
    )
    monkeypatch.setattr(walled_fetch_module.ProxyFetchers, "from_environment", classmethod(lambda _cls: proxies))

    with caplog.at_level("WARNING", logger=walled_fetch_module.__name__), _source(max_requests=6) as source:
        body, capture, answer = _capture_walled(source, session_rung=True)
        assert source.request_count == 6

    assert body == capture.body == XML
    assert answer.transport is Transport.ZYTE_SESSION and answer.request_id == "zyte-session-3"
    assert calls == [
        "zyte",
        "firecrawl",
        ("session", 1, ROOT),
        ("session", 2, ROOT),
        ("session", 3, ROOT),
    ]
    assert sleeps == [2.0, 1.0]
    assert [(o.transport, o.kind) for o in answer.rung_outcomes] == [
        (Transport.DIRECT, "publisher-refused"),
        (Transport.ZYTE_HTTP, "transport-error"),
        (Transport.FIRECRAWL_RAW, "transport-error"),
        (Transport.ZYTE_SESSION, "transport-error"),
        (Transport.ZYTE_SESSION, "wall"),
    ]
    assert "zyte_session attempt 1 failed (transport-error)" in caplog.text
    assert "zyte_session attempt 2 failed (wall)" in caplog.text
    assert "zyte_session succeeded on attempt 3" in caplog.text


def test_session_rung_retry_respects_budget_and_browser_reservation(monkeypatch) -> None:
    from spicy_docs.sources.firecrawl import FirecrawlTransportError

    monkeypatch.setattr(walled_fetch_module.time, "sleep", lambda _delay: None)

    class AlwaysFailingZyte(_Raw):
        def fetch(self, url, **_kwargs):
            self.calls.append(("zyte", _kwargs.get("mode")))
            raise zyte.ZyteTransportError("Zyte acquisition failed with HTTP 520")

        def fetch_in_session(self, url, *, session_url, timeout_seconds, max_bytes):
            self.calls.append(("session", session_url))
            raise zyte.ZyteTransportError("Zyte session failed with HTTP 520")

    calls = []
    proxies = walled_fetch_module.ProxyFetchers(
        zyte=AlwaysFailingZyte("zyte", calls, zyte.ZyteTransportError),
        firecrawl=_Raw("firecrawl", calls, FirecrawlTransportError),
    )
    monkeypatch.setattr(walled_fetch_module.ProxyFetchers, "from_environment", classmethod(lambda _cls: proxies))

    # max_requests=5 allows 2 session attempts (direct=1, zyte_http=2, firecrawl=3, session=4,5)
    with _source(max_requests=5) as source, pytest.raises(walled_fetch_module.WalledFetchError) as raised:
        _capture_walled(source, session_rung=True)
    assert source.request_count == 5
    assert [o.transport for o in raised.value.rung_outcomes] == [
        Transport.DIRECT,
        Transport.ZYTE_HTTP,
        Transport.FIRECRAWL_RAW,
        Transport.ZYTE_SESSION,
        Transport.ZYTE_SESSION,
    ]

    # When allow_browser=True and max_requests=6, 1 slot is reserved for ZYTE_BROWSER
    calls.clear()
    with pytest.raises(walled_fetch_module.WalledFetchError) as browser_exc:
        walled_fetch_module.walled_fetch(
            TARGET,
            max_bytes=100_000,
            timeout_seconds=5.0,
            allow_browser=True,
            session_rung=True,
            max_requests=6,
            direct=lambda url, max_bytes: capture_module.CapturedBodyResponse(
                requested_url=url,
                resolved_url=url,
                status_code=403,
                content_type="text/html",
                observed_at="2026-11-25T00:00:00Z",
                body=b"Forbidden",
            ),
            proxies=proxies,
        )
    assert [o.transport for o in browser_exc.value.rung_outcomes] == [
        Transport.DIRECT,
        Transport.ZYTE_HTTP,
        Transport.FIRECRAWL_RAW,
        Transport.ZYTE_SESSION,
        Transport.ZYTE_SESSION,
        Transport.ZYTE_BROWSER,
    ]

    # Unbounded max_requests=None is still bounded by session_max_attempts (default 3)
    calls.clear()
    with pytest.raises(walled_fetch_module.WalledFetchError) as bounded_exc:
        walled_fetch_module.walled_fetch(
            TARGET,
            max_bytes=100_000,
            timeout_seconds=5.0,
            session_rung=True,
            direct=lambda url, max_bytes: capture_module.CapturedBodyResponse(
                requested_url=url,
                resolved_url=url,
                status_code=403,
                content_type="text/html",
                observed_at="2026-11-25T00:00:00Z",
                body=b"Forbidden",
            ),
            proxies=proxies,
        )
    assert [o.transport for o in bounded_exc.value.rung_outcomes].count(Transport.ZYTE_SESSION) == 3
