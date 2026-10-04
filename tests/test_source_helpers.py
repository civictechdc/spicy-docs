"""The shared checks every document route calls: the final URL and the PDF bytes.

A locator query difference refuses, and PDF bytes need the magic plus a trailer within the last kilobyte.
"""

import pytest

from spicy_docs.reading.pdf_bytes import TRAILER_WINDOW, check_pdf_bytes
from spicy_docs.transport.source_acquirer import check_final_url


class RouteError(ValueError):
    pass


def test_final_url_must_equal_the_locator():
    check_final_url("https://x.gov/a.pdf", "https://x.gov/a.pdf", error_type=RouteError, message="differs")
    with pytest.raises(RouteError, match="differs"):
        check_final_url("https://x.gov/a.pdf?x=1", "https://x.gov/a.pdf", error_type=RouteError, message="differs")


def test_pdf_bytes_need_the_magic_and_a_trailer_within_the_last_kilobyte():
    body = b"%PDF-1.7\n" + b"x" * 40 + b"\n%%EOF\n"
    assert check_pdf_bytes(body, error_type=RouteError, label="doc") == "1.7"
    assert check_pdf_bytes(bytearray(body), error_type=RouteError, label="doc") == "1.7"
    for bad, message in (
        (b"", "empty"),
        (b"<html>challenge</html>", "PDF- magic"),
        (b" %PDF-1.7\n%%EOF\n", "PDF- magic"),
        (b"%PDF1.7\n%%EOF\n", "PDF- magic"),
        (b"%PDF-1.7\n" + b"x" * 2048, "trailer"),
        (b"%PDF-1.7\n%%EOF\n" + b"x" * (TRAILER_WINDOW + 1), "trailer"),
    ):
        with pytest.raises(RouteError, match=message):
            check_pdf_bytes(bad, error_type=RouteError, label="doc")


def test_only_a_keyless_acquirer_keeps_a_dropped_body():
    """A keyed route's dropped bytes could echo its key and would skip the credential-echo check."""
    import httpx

    from spicy_docs.transport.source_acquirer import SourceAcquirer

    calls = []
    source = SourceAcquirer(
        max_requests=1,
        timeout_seconds=1,
        min_request_interval_seconds=0,
        user_agent="test",
        label="Test",
        error_type=ValueError,
        context_key="test_acquisition",
        transport=httpx.MockTransport(lambda request: calls.append(request) or httpx.Response(200)),
        credential="supersecret",
    )
    with source, pytest.raises(ValueError, match="keyless"):
        source.capture_validated(
            "https://example.gov/x",
            media_types=("",),
            parse=lambda capture, limit: capture,
            max_bytes=10,
            unavailable=ValueError,
            context={},
            retain_dropped_body=True,
        )
    assert not calls


def test_explicit_pdf_trailer_window_preserves_route_bounds_without_changing_default():
    body = b"%PDF-1.7\n%%EOF\n" + b"x" * 1500
    with pytest.raises(RouteError, match="trailer"):
        check_pdf_bytes(body, error_type=RouteError, label="doc")
    assert check_pdf_bytes(body, error_type=RouteError, label="doc", trailer_window=4096) == "1.7"
    with pytest.raises(RouteError, match="trailer"):
        check_pdf_bytes(body + b"x" * 4096, error_type=RouteError, label="doc", trailer_window=4096)


@pytest.mark.parametrize("window", [0, -1, True, 1.0, "1024", None])
def test_invalid_pdf_trailer_window_refuses(window):
    with pytest.raises(ValueError, match="trailer_window must be a positive integer"):
        check_pdf_bytes(b"%PDF-1.7\n%%EOF\n", error_type=RouteError, label="doc", trailer_window=window)
