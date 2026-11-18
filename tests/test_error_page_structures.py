"""Existing error-page consumers use the shared structural observations."""

from pathlib import Path

import pytest

from spicy_docs.reading.error_pages import detect_error_page


@pytest.mark.parametrize("kind", ["meeting", "file"])
def test_house_response_is_available_to_existing_fetch_consumers(kind):
    source = (Path(__file__).parent / "fixtures/response_roles" / f"house-{kind}-not-found.html").read_bytes()
    marker = detect_error_page(source, status_code=200)
    assert marker is not None and marker.family == "publisher-response"
    assert not marker.wall
    mixed = source.replace(b'<div id="DivMeetingContent">', b'<div id="DivMeetingContent"><p>Actual testimony.</p>')
    assert detect_error_page(mixed, status_code=200) is None
    quoted = source.replace(b'<div id="body">', b'<div id="body"><blockquote>')
    quoted = quoted.replace(b"</body>", b"</blockquote></body>")
    assert detect_error_page(quoted, status_code=200) is None


def test_missing_storage_key_is_detected_but_quoted_and_mixed_content_is_not():
    source = b"<Error><Code>NoSuchKey</Code><RequestId>example</RequestId></Error>"
    marker = detect_error_page(source, status_code=200)
    assert marker == "NoSuchKey" and marker.family == "publisher-response"
    assert detect_error_page(b"<Report>" + source + b"</Report>", status_code=200) is None
    assert detect_error_page(source.replace(b"<Error>", b"<Error>Actual testimony."), status_code=200) is None
    assert detect_error_page(source.replace(b"<Code>", b'<Code xmlns="urn:example">'), status_code=200) is None


def test_structural_fallback_is_bounded_and_does_not_assess_pdf_text():
    source = b"<Error><Code>NoSuchKey</Code><RequestId>example</RequestId></Error>"
    assert detect_error_page(source + b" " * (1 << 20), status_code=200) is None
    assert detect_error_page(b"%PDF-1.7\n" + source, status_code=200) is None


@pytest.mark.parametrize(
    "source",
    [
        b"""<html><title>Error | House Committee on Natural Resources</title>
    <h1>PAGE NOT FOUND</h1><p>Either not here or has been moved.</p>
    <p>Substantive testimony on energy legislation.</p></html>""",
        b"""<html><title>U.S. Senate: Site under maintenance</title><blockquote>
    <h1>Website temporarily unavailable due to maintenance. Normal service will return soon.</h1>
    </blockquote><p>Substantive testimony quoting the earlier website notice.</p></html>""",
    ],
)
def test_advisory_template_observations_do_not_become_fetch_refusals(source):
    assert detect_error_page(source, status_code=200, media_types=("text/html",)) is None
