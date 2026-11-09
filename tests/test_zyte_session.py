"""The Zyte browser-session rung: a same-origin fetch from a session page, returned as the captured raw response.

All offline: the provider is a scripted ``urlopen`` (the fetcher) or a scripted resolved client (the ladder), so
every check runs on the real code path and no request leaves the machine.
"""

from __future__ import annotations

import base64
import html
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


def _session_page(facts: dict | None) -> str:
    attribute = "" if facts is None else f' data-spicy-docs-session="{html.escape(json.dumps(facts))}"'
    return f"<html{attribute}><head><title>U.S. Senate</title></head><body>home page</body></html>"


def _envelope(captures: list[dict], facts: dict | None = None) -> bytes:
    facts = {"status": 200, "url": TARGET, "contentType": "text/xml"} if facts is None else facts
    return json.dumps(
        {"url": ROOT, "statusCode": 200, "browserHtml": _session_page(facts), "networkCapture": captures}
    ).encode()


def _capture(url: str = TARGET, body: bytes = XML, **stated) -> dict:
    return {"url": url, "httpResponseBody": base64.b64encode(body).decode(), **stated}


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
    assert response.capture_fields == ("httpResponseBody", "url")
    [sent] = requests
    assert sent["url"] == ROOT and sent["browserHtml"] is True
    assert json.dumps(TARGET) in sent["actions"][0]["source"]
    assert sent["networkCapture"] == [
        {"filterType": "url", "httpResponseBody": True, "value": TARGET, "matchType": "contains"}
    ]


#: The shape of a served capture item (2026-11-09): status, a headers object, the interception's own status,
#: and an echo of its filter, which repeats ``filterType`` with the same value.
SERVED_ITEM = (
    '{{"interceptionStatus": {{"status": "success"}}, "statusCode": {status}, "httpResponseBody": "{body}",'
    ' "url": "{url}", "headers": {{"content-type": "{content_type}", "content-encoding": "gzip"}},'
    ' "filter": {{"filterType": "url", "value": "{url}", "matchType": "contains", "filterType": "url",'
    ' "httpResponseBody": true}}, "request": {{"method": "GET", "url": "{url}", "headers": {{}}}}}}'
)


def _served(status=200, content_type="text/xml", facts=None) -> bytes:
    item = SERVED_ITEM.format(status=status, body=base64.b64encode(XML).decode(), url=TARGET, content_type=content_type)
    envelope = json.loads(_envelope([], facts))
    envelope["networkCapture"] = "__ITEM__"
    return json.dumps(envelope).replace('"__ITEM__"', f"[{item}]").encode()


def test_a_served_capture_item_is_read_and_must_agree_with_the_session_fetch(monkeypatch) -> None:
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
    _provider(monkeypatch, _served(status=404))
    with pytest.raises(zyte.ZyteTransportError, match="disagree on the status"):
        _fetch()
    _provider(monkeypatch, _served(content_type="text/html"))
    with pytest.raises(zyte.ZyteTransportError, match="disagree on the Content-Type"):
        _fetch()


def test_a_repeated_envelope_field_must_repeat_its_value(monkeypatch) -> None:
    _provider(
        monkeypatch,
        _served().replace(b'"filterType": "url", "httpResponseBody"', b'"filterType": "xpath", "httpResponseBody"'),
    )
    with pytest.raises(zyte.ZyteTransportError, match="repeats field 'filterType'"):
        _fetch()


@pytest.mark.parametrize(
    ("captures", "facts", "message"),
    [
        # A capture of another URL (one that merely contains the target) is never the target's response.
        ([_capture(url=TARGET + "?other=1")], None, "no response for the exact target URL"),
        ([], None, "no response for the exact target URL"),
        ([_capture(), _capture(body=b"<senators/>")], None, "more than one different response"),
        ([_capture()], {}, "stated no status"),
        ([_capture()], {"error": True}, "fetch of the target failed"),
    ],
    ids=["url-mismatch", "no-capture", "two-bodies", "no-status", "fetch-failed"],
)
def test_the_session_fetch_refuses_anything_but_one_exact_captured_response(monkeypatch, captures, facts, message):
    _provider(monkeypatch, _envelope(captures, facts))
    with pytest.raises(zyte.ZyteTransportError, match=message):
        _fetch()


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
        with pytest.raises(walled_fetch_module.WalledFetchError):
            _capture_walled(source, session_rung=True)
        assert source.request_count == 3
    assert ("session", ROOT) not in calls
