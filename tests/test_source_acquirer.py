"""Shared request budgets and pacing include source-owned external transports."""

from types import SimpleNamespace

import httpx
import pytest

from spicy_docs.sources import walled_fetch as walled_fetch_module
from spicy_docs.sources.walled_fetch import Transport, WalledFetchResult
from spicy_docs.transport import capture as capture_module
from spicy_docs.transport.http import RetryableHTTPStatusError
from spicy_docs.transport.source_acquirer import SourceAcquirer, utc_now


def test_external_attempts_share_capture_pacing_and_reset_only_for_a_new_operation(monkeypatch):
    elapsed = [0.0]
    sleeps = []
    direct_times = []

    def sleep(delay):
        sleeps.append(delay)
        elapsed[0] += delay

    def handler(_request):
        direct_times.append(elapsed[0])
        return httpx.Response(200, headers={"Content-Type": "text/plain"}, stream=httpx.ByteStream(b"facts"))

    monkeypatch.setattr(capture_module.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(capture_module.time, "sleep", sleep)
    source = SourceAcquirer(
        max_requests=2,
        timeout_seconds=1,
        min_request_interval_seconds=3,
        user_agent="test",
        label="test",
        error_type=ValueError,
        context_key="test_context",
        transport=httpx.MockTransport(handler),
    )

    def capture(*, reset_budget=True):
        return source.capture_validated(
            "https://publisher.example/source",
            media_types=("text/plain",),
            parse=lambda response, _limit: response.body,
            max_bytes=100,
            unavailable=lambda _response: ValueError("unavailable"),
            context={},
            reset_budget=reset_budget,
        )

    with source:
        capture()
        source.start_external_request()
        assert source.request_count == 2 and elapsed[0] == 3
        with pytest.raises(ValueError, match="request budget"):
            source.start_external_request()
        assert elapsed[0] == 3
        source.start_external_request(reset_budget=True)
        assert source.request_count == 1 and elapsed[0] == 6
        capture(reset_budget=False)
        assert source.request_count == 2 and elapsed[0] == 9
    assert sleeps == [3, 3, 3] and direct_times == [0, 9]
    with pytest.raises(ValueError, match="closed"):
        source.start_external_request()


def _paced(monkeypatch):
    elapsed = [0.0]

    def sleep(delay):
        elapsed[0] += delay

    monkeypatch.setattr(capture_module.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(capture_module.time, "sleep", sleep)
    return elapsed


def _walled_source(handler, *, max_requests=3, keyless=True):
    return SourceAcquirer(
        max_requests=max_requests,
        timeout_seconds=1,
        min_request_interval_seconds=3,
        user_agent="test-agent",
        label="test",
        error_type=ValueError,
        context_key="test_context",
        transport=httpx.MockTransport(handler),
        keyless=keyless,
    )


def _walled_capture(source, **kwargs):
    return source.capture_walled(
        "https://publisher.example/source",
        media_types=("text/plain",),
        parse=lambda response, _limit: response.body,
        max_bytes=100,
        unavailable=lambda _response: ValueError("unavailable"),
        context={"operation": "test"},
        **kwargs,
    )


def test_capture_walled_runs_direct_on_its_own_client_and_resolves_providers_once(monkeypatch):
    """The DIRECT rung is this acquirer's client; proxy rungs share its budget and pacing; providers resolve once."""
    elapsed = _paced(monkeypatch)
    attempts, resolutions = [], []

    def handler(request):
        attempts.append(("direct", elapsed[0], request.headers["user-agent"]))
        return httpx.Response(403, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(b"Access Denied"))

    def zyte(url, **_kwargs):
        attempts.append(("zyte", elapsed[0]))
        return WalledFetchResult(b"facts", 200, "text/plain", url, Transport.ZYTE_HTTP, None, "req-1")

    def resolve(_cls):
        resolutions.append(1)
        return walled_fetch_module.ProxyFetchers(zyte=object(), firecrawl="FIRECRAWL_API_KEY is required")

    monkeypatch.setattr(walled_fetch_module.ProxyFetchers, "from_environment", classmethod(resolve))
    monkeypatch.setattr(walled_fetch_module, "_zyte_rung", zyte)
    with _walled_source(handler) as source:
        body, capture, answer = _walled_capture(source)
        assert (body, capture.body, answer.transport, source.request_count) == (
            b"facts",
            b"facts",
            Transport.ZYTE_HTTP,
            2,
        )
        _walled_capture(source)
    assert attempts == [("direct", 0, "test-agent"), ("zyte", 3), ("direct", 6, "test-agent"), ("zyte", 9)]
    assert resolutions == [1]


def test_capture_walled_is_for_keyless_routes_only():
    """A keyed route must abort on a credential refusal, so it may not escalate one to a proxy."""
    with (
        _walled_source(lambda _request: pytest.fail("no request"), keyless=False) as source,
        pytest.raises(ValueError, match="keyless"),
    ):
        _walled_capture(source)


def test_capture_walled_names_ladder_exhaustion_with_the_callers_refusal(monkeypatch):
    class Refused(RuntimeError):
        def __init__(self, url):
            super().__init__(f"refused {url}")

    blocked = b"<title>Attention Required! | Cloudflare</title>"
    monkeypatch.setattr(
        walled_fetch_module.ProxyFetchers,
        "from_environment",
        classmethod(lambda _cls: walled_fetch_module.ProxyFetchers(zyte="no key", firecrawl="no key")),
    )

    def handler(_request):
        return httpx.Response(403, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(blocked))

    with _walled_source(handler) as source, pytest.raises(Refused) as raised:
        _walled_capture(source, refusal=Refused)
    assert raised.value.refused_response.response_bytes == blocked
    assert [outcome.kind for outcome in raised.value.rung_outcomes] == ["wall", "credential-error", "credential-error"]
    assert raised.value.test_context == {"operation": "test", "route": "walled-ladder", "requestCount": 1}


def test_a_capture_can_hold_itself_to_fewer_attempts_than_its_budget():
    attempts = []

    def handler(_request):
        attempts.append(1)
        return httpx.Response(503, stream=httpx.ByteStream(b"busy"))

    client = capture_module.BoundedHttpCapture(
        max_requests=3,
        timeout_seconds=1,
        min_request_interval_seconds=0,
        user_agent="test",
        error_type=ValueError,
        transport=httpx.MockTransport(handler),
        clock=utc_now,
    )
    with pytest.raises(RetryableHTTPStatusError):
        client.capture("https://publisher.example/source", max_bytes=100, max_attempts=1)
    assert attempts == [1] and client.request_count == 1


@pytest.mark.parametrize("selected", [(), ("total",)])
def test_only_selected_response_headers_are_captured(selected):
    def handler(_request):
        return httpx.Response(
            200,
            stream=httpx.ByteStream(b"facts"),
            headers={
                "content-type": "text/plain",
                "total": "7",
                "set-cookie": "private=secret",
                "x-api-key": "secret",
                "unrelated": "secret",
            },
        )

    with SourceAcquirer(
        max_requests=1,
        timeout_seconds=1,
        min_request_interval_seconds=0,
        user_agent="test",
        label="test",
        error_type=ValueError,
        context_key="test_context",
        transport=httpx.MockTransport(handler),
        response_header_names=selected,
    ) as source:
        _, captured = source.capture_validated(
            "https://publisher.example/source",
            media_types=("text/plain",),
            parse=lambda response, _limit: response.body,
            max_bytes=100,
            unavailable=lambda _: ValueError("unavailable"),
            context={},
        )
    assert captured.response_headers == (("total", "7"),) if selected else captured.response_headers == ()


def test_selected_header_credential_echo_refuses_without_attaching_capture():
    from spicy_docs.transport.credentials import CredentialRefusedError

    source = SourceAcquirer(
        max_requests=1,
        timeout_seconds=1,
        min_request_interval_seconds=0,
        user_agent="test",
        label="test",
        error_type=ValueError,
        context_key="test_context",
        credential="secret",
        response_header_names=("total",),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                stream=httpx.ByteStream(b"facts"),
                headers={"content-type": "text/plain", "total": "secret"},
            )
        ),
    )
    with source, pytest.raises(CredentialRefusedError) as caught:
        source.capture_validated(
            "https://publisher.example/source",
            media_types=("text/plain",),
            parse=lambda response, _limit: response.body,
            max_bytes=100,
            unavailable=lambda _: ValueError("unavailable"),
            context={},
        )
    assert not hasattr(caught.value, "capture")


SENATE_XML = b'<?xml version="1.0" encoding="UTF-8"?><senators><senator><name>A</name></senator></senators>'
#: A proxy's HTTP-200 "please wait" page with no known wall marker: only the
#: caller's content check or the requested media type can tell it apart.
PLEASE_WAIT = b"<!DOCTYPE html><html><head><title>One moment</title></head><body>Please wait...</body></html>"


class _Provider:
    """A resolved provider client: scripted answers go through the real rung, so the ladder classifies them."""

    def __init__(self, name, answers, calls):
        self.name, self.answers, self.calls = name, list(answers), calls

    def fetch(self, url, *, timeout_seconds, max_bytes, mode):
        self.calls.append(self.name)
        status, body = self.answers.pop(0)
        return SimpleNamespace(
            resolved_url=url, status_code=status, content_type="text/xml", body=body, request_id=f"{self.name}-1"
        )


def _ladder_providers(monkeypatch, zyte_answers, firecrawl_answers):
    calls = []
    providers = walled_fetch_module.ProxyFetchers(
        zyte=_Provider("zyte", zyte_answers, calls), firecrawl=_Provider("firecrawl", firecrawl_answers, calls)
    )
    monkeypatch.setattr(walled_fetch_module.ProxyFetchers, "from_environment", classmethod(lambda _cls: providers))
    return calls


def _xml_capture(source, **kwargs):
    return source.capture_walled(
        "https://publisher.example/source",
        media_types=("text/xml", "application/xml"),
        parse=lambda response, _limit: response.body,
        max_bytes=1000,
        unavailable=lambda _response: ValueError("unavailable"),
        context={"operation": "test"},
        **kwargs,
    )


def _is_xml(body):
    return body.lstrip().startswith((b"<?xml", b"<senators"))


@pytest.mark.parametrize("check", ["content-check", "media-types"], ids=["publisher_page", "media_types"])
def test_a_200_interstitial_from_zyte_escalates_to_firecrawl_which_serves(monkeypatch, check):
    """Direct is refused, Zyte answers a 200 'please wait' page, Firecrawl serves the file (owner decision 2026-11-08).

    Either the caller's content check or the shared classifier (HTML where XML was requested) names the
    interstitial; before, it returned as the answer and the run was refused after (zyte, firecrawl) == (1, 0).
    """
    _paced(monkeypatch)
    calls = _ladder_providers(monkeypatch, [(200, PLEASE_WAIT)], [(200, SENATE_XML)])

    def handler(_request):
        return httpx.Response(403, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(b"Forbidden"))

    vouch = {"publisher_page": _is_xml} if check == "content-check" else {}
    with _walled_source(handler) as source:
        body, capture, answer = _xml_capture(source, **vouch)
        assert source.request_count == 3
    assert body == capture.body == SENATE_XML
    assert answer.transport is Transport.FIRECRAWL_RAW and answer.request_id == "firecrawl-1"
    assert calls == ["zyte", "firecrawl"]


class _Refused(RuntimeError):
    def __init__(self, url):
        super().__init__(f"refused {url}")


@pytest.mark.parametrize("vouch", [{"publisher_page": _is_xml}, {}], ids=["publisher_page", "media_types"])
def test_a_200_interstitial_on_every_rung_fails_closed_once_per_rung_as_a_content_error(monkeypatch, vouch):
    """No edge refused this client, so exhaustion is the route's content error, never its access refusal."""
    _paced(monkeypatch)
    calls = _ladder_providers(monkeypatch, [(200, PLEASE_WAIT)], [(200, PLEASE_WAIT)])

    def handler(_request):
        return httpx.Response(200, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(PLEASE_WAIT))

    with _walled_source(handler) as source, pytest.raises(ValueError, match="error or interstitial page") as raised:
        _xml_capture(source, refusal=_Refused, **vouch)
    assert not isinstance(raised.value, _Refused)
    assert calls == ["zyte", "firecrawl"]
    outcomes = raised.value.rung_outcomes
    assert [(o.transport, o.kind) for o in outcomes] == [
        (Transport.DIRECT, "error-page"),
        (Transport.ZYTE_HTTP, "error-page"),
        (Transport.FIRECRAWL_RAW, "error-page"),
    ]
    assert raised.value.refused_response.response_bytes == PLEASE_WAIT
    assert raised.value.refused_response.unavailable_reason == "error-page-exhausted"
    assert raised.value.test_context["requestCount"] == 3


def test_a_wall_on_any_rung_keeps_the_named_refusal_beside_error_pages(monkeypatch):
    _paced(monkeypatch)
    _ladder_providers(monkeypatch, [(200, PLEASE_WAIT)], [(200, PLEASE_WAIT)])
    blocked = b"<title>Attention Required! | Cloudflare</title>"

    def handler(_request):
        return httpx.Response(403, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(blocked))

    with _walled_source(handler) as source, pytest.raises(_Refused) as raised:
        _xml_capture(source, refusal=_Refused, publisher_page=_is_xml)
    assert [o.kind for o in raised.value.rung_outcomes] == ["wall", "error-page", "error-page"]
    assert raised.value.refused_response.response_bytes == blocked


def test_an_empty_200_is_requested_empty_and_never_escalates(monkeypatch):
    """Requested-empty stays the publisher's answer even when the content check would refuse it."""
    _paced(monkeypatch)
    calls = _ladder_providers(monkeypatch, [], [])

    def handler(_request):
        return httpx.Response(200, headers={"Content-Type": "text/xml"}, stream=httpx.ByteStream(b""))

    with _walled_source(handler) as source:
        body, _capture, answer = _xml_capture(source, publisher_page=_is_xml)
    assert body == b"" and answer.transport is Transport.DIRECT and calls == []
