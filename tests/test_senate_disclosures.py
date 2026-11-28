"""Exact retained originals and targeted identity/layout/access refusal controls."""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from spicy_docs.sources.senate_disclosures import (
    SenateDisclosureError,
    SenateEfdReader,
    SenateYear,
    parse_electronic_ptr,
    parse_search,
)
from spicy_docs.transport.credentials import CredentialRefusedError

FIXTURES = Path(__file__).parent / "fixtures" / "senate_disclosures"
ORIGINAL = "7f1f888e-f759-4c18-8fbe-baf8f3488374"
AMENDED = "4b5c15fa-74ca-4e12-a0c4-3dd9ef5124b7"


def search_rows():
    return [
        [
            "John",
            "Boozman",
            "Boozman, John (Senator)",
            f'<a href="/search/view/ptr/{identity}/">Periodic Transaction Report for 06/14/2025{suffix}</a>',
            submitted,
        ]
        for identity, suffix, submitted in [(ORIGINAL, "", "06/14/2025"), (AMENDED, " (Amendment 1)", "07/09/2025")]
    ]


def search(rows=None, **changes):
    return json.dumps(
        {
            "result": "ok",
            "recordsTotal": 2,
            "recordsFiltered": 2,
            "data": search_rows() if rows is None else rows,
            **changes,
        }
    ).encode()


def filings():
    return parse_search(search(), SenateYear(2025), start=0)[2]


def test_retained_pair_keeps_amendments_and_native_observations():
    original, amended = filings()
    a = parse_electronic_ptr((FIXTURES / "original.html").read_bytes(), original)
    b = parse_electronic_ptr((FIXTURES / "amended.html").read_bytes(), amended)
    assert (a["transaction_count"], b["transaction_count"]) == (7, 10)
    assert original["amendment_status"] == "none"
    assert (amended["amendment_status"], amended["amendment_number"]) == ("numbered", 1)
    assert a["transactions"][0]["amount_raw"] == "$1,001 - $15,000"
    assert b["transactions"][0]["ticker"] == "RTX"
    assert b["transactions"][0]["comment"] is None
    assert b["transactions"][0]["comment_raw"] == "--"
    assert b["transactions"][0]["row_number"] == 10


@pytest.mark.parametrize(
    "before,after",
    [
        (b'<th scope="col">Amount</th>', b'<th scope="col">Value</th>'),
        (b"(7 transactions total)", b"(8 transactions total)"),
        (b"06/14/2025", b"06/15/2025"),
        (b"(Boozman, John)", b"(Someone, Else)"),
        (b"<td>7</td>", b"<td>6</td>"),
    ],
)
def test_report_drift_refuses(before, after):
    raw = (FIXTURES / "original.html").read_bytes()
    assert before in raw
    with pytest.raises(SenateDisclosureError):
        parse_electronic_ptr(raw.replace(before, after), filings()[0])


def test_blank_owner_is_never_defaulted_and_raw_markers_survive():
    raw = (FIXTURES / "original.html").read_bytes().replace(b"<td>Joint</td>", b"<td></td>")
    parsed = parse_electronic_ptr(raw, filings()[0])
    assert {r["owner"] for r in parsed["transactions"]} == {""}


@pytest.mark.parametrize(
    "body",
    [
        b"<html>Consent required</html>",
        search(recordsFiltered=3),
        search(result="error"),
        search(rows=[search_rows()[0]]),
        search(rows=[search_rows()[0]] * 2),
    ],
)
def test_search_failure_is_not_empty_year(body):
    with pytest.raises(SenateDisclosureError):
        parse_search(body, SenateYear(2025), start=0)


def test_valid_empty_is_explicit_and_out_of_year_refuses():
    assert parse_search(search(rows=[], recordsTotal=0, recordsFiltered=0), SenateYear(2025), start=0) == (0, 0, [])
    with pytest.raises(SenateDisclosureError):
        parse_search(search().replace(b"07/09/2025", b"07/09/2024"), SenateYear(2025), start=0)


def test_supported_session_and_protected_request_do_not_retain_tokens():
    with pytest.raises(SenateDisclosureError):
        SenateEfdReader.open()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, stream=httpx.ByteStream(search()), headers={"content-type": "application/json"})

    reader = SenateEfdReader(
        cookie="sessionid=private", csrf="private-csrf", interval=0, transport=httpx.MockTransport(respond)
    )
    try:
        capture = reader.search(SenateYear(2025))
        assert b"private" not in capture.request_body
        assert parse_qs(capture.request_body.decode())["submitted_end_date"] == ["12/31/2025 23:59:59"]
        assert requests[0].headers["X-CSRFToken"] == "private-csrf"
    finally:
        reader.close()


def test_expired_session_stops_at_first_access_refusal():
    reader = SenateEfdReader(
        cookie="sessionid=private",
        csrf="private-csrf",
        interval=0,
        transport=httpx.MockTransport(lambda r: httpx.Response(403, content=b"refused")),
    )
    try:
        with pytest.raises(CredentialRefusedError):
            reader.search(SenateYear(2025))
        assert reader.client.request_count == 1
    finally:
        reader.close()


def test_native_full_filer_label_qualifies_suffix_placement():
    row = [
        "A. Mitchell",
        "McConnell, Jr.",
        "McConnell, A. Mitchell Jr. (Senator)",
        '<a href="/search/view/ptr/30986bcb-c94b-406a-8c4c-2927590e1d22/">Periodic Transaction Report for 12/19/2025</a>',
        "12/19/2025",
    ]
    filing = parse_search(search(rows=[row], recordsTotal=1, recordsFiltered=1), SenateYear(2025), start=0)[2][0]
    raw = (FIXTURES / "suffix-name.html").read_bytes()
    assert parse_electronic_ptr(raw, filing)["filer_heading"].endswith("(McConnell, A. Mitchell Jr.)")
    # Neither a matching surname alone nor an unrelated full label qualifies.
    with pytest.raises(SenateDisclosureError):
        parse_electronic_ptr(raw, {**filing, "filer_label": "McConnell, Unrelated (Senator)"})


def test_native_exact_hour_timestamp_preserves_source_precision():
    row = [
        "Rick",
        "Scott",
        "Scott, Rick (Senator)",
        '<a href="/search/view/ptr/c6456d94-2e65-4740-87e8-15f307c7e596/">Periodic Transaction Report for 10/30/2025</a>',
        "10/30/2025",
    ]
    filing = parse_search(search(rows=[row], recordsTotal=1, recordsFiltered=1), SenateYear(2025), start=0)[2][0]
    raw = (FIXTURES / "exact-hour.html").read_bytes()
    assert parse_electronic_ptr(raw, filing)["filed_at_raw"] == "Filed 10/30/2025 @ 5 PM"
    with pytest.raises(SenateDisclosureError, match="timestamp"):
        parse_electronic_ptr(raw.replace(b"@ 5 PM", b"@ 13 PM"), filing)


def test_evening_utc_listing_date_offset_and_refusals():
    # Authentic publisher quirk: evening filings (>= 7 PM EST / 8 PM EDT) appear with UTC date (+1d)
    # in the search listing title while HTML <h1> prints the Eastern date.
    row = [
        "John",
        "Boozman",
        "Boozman, John (Senator)",
        f'<a href="/search/view/ptr/{ORIGINAL}/">Periodic Transaction Report for 06/15/2025</a>',
        "06/14/2025",
    ]
    filing = parse_search(search(rows=[row], recordsTotal=1, recordsFiltered=1), SenateYear(2025), start=0)[2][0]
    raw = (FIXTURES / "original.html").read_bytes()
    evening_raw, n_sub = re.subn(rb"Filed\s+06/14/2025\s+@\s+[0-9:]+\s+[AP]M", b"Filed 06/14/2025 @ 8:45 PM", raw)
    assert n_sub == 1
    assert parse_electronic_ptr(evening_raw, filing)["transaction_count"] == 7

    # Daytime filing (< 7 PM) cannot shift across UTC midnight and still refuses.
    daytime_raw, n_day = re.subn(rb"Filed\s+06/14/2025\s+@\s+[0-9:]+\s+[AP]M", b"Filed 06/14/2025 @ 9:45 AM", raw)
    assert n_day == 1
    with pytest.raises(SenateDisclosureError, match="title differs"):
        parse_electronic_ptr(daytime_raw, filing)

    # Reverse (-1 day) or +2 day offsets still refuse even in the evening.
    with pytest.raises(SenateDisclosureError, match="title differs"):
        parse_electronic_ptr(evening_raw, {**filing, "report_title": "Periodic Transaction Report for 06/13/2025"})
    with pytest.raises(SenateDisclosureError, match="title differs"):
        parse_electronic_ptr(evening_raw, {**filing, "report_title": "Periodic Transaction Report for 06/16/2025"})

    # Amendments inherit the original report's +1 day listing offset even when filed in the morning.
    amend_row = [
        "John",
        "Boozman",
        "Boozman, John (Senator)",
        f'<a href="/search/view/ptr/{AMENDED}/">Periodic Transaction Report for 06/15/2025 (Amendment 1)</a>',
        "07/09/2025",
    ]
    amend_filing = parse_search(search(rows=[amend_row], recordsTotal=1, recordsFiltered=1), SenateYear(2025), start=0)[
        2
    ][0]
    assert parse_electronic_ptr((FIXTURES / "amended.html").read_bytes(), amend_filing)["transaction_count"] == 10
    # Mismatched amendment number still refuses.
    with pytest.raises(SenateDisclosureError, match="title differs"):
        parse_electronic_ptr(
            (FIXTURES / "amended.html").read_bytes(),
            {**amend_filing, "report_title": "Periodic Transaction Report for 06/15/2025 (Amendment 2)"},
        )


def test_former_senator_role_parenthetical_matches_exact_name_and_refuses_mismatch():
    raw = (FIXTURES / "original.html").read_bytes().replace(b"(Boozman, John)", b"(Former Senator)")
    filing = filings()[0]
    assert parse_electronic_ptr(raw, filing)["filer_heading"].endswith("(Former Senator)")
    # Unrelated filer name with role parenthetical still refuses.
    wrong_name, n_name = re.subn(rb"John\s+Boozman", b"Someone Else", raw)
    assert n_name == 1
    with pytest.raises(SenateDisclosureError, match="filer differs"):
        parse_electronic_ptr(wrong_name, filing)


def test_open_sets_explicit_user_agent_and_completes_session():
    seen = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("User-Agent")))
        if request.method == "GET":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html", "Set-Cookie": "csrftoken=csrf-abc; Path=/"},
                stream=httpx.ByteStream(
                    b'<form><input type="hidden" name="csrfmiddlewaretoken" value="form-tok"/></form>'
                ),
            )
        return httpx.Response(
            302,
            headers={"Location": "/search/", "Set-Cookie": "sessionid=sess-xyz; Path=/"},
            stream=httpx.ByteStream(b""),
        )

    reader = SenateEfdReader.open(accepted_terms=True, interval=0, transport=httpx.MockTransport(respond))
    try:
        assert seen == [
            ("GET", "https://efdsearch.senate.gov/search/home/", "spicy-docs-senate-disclosures/1.0"),
            ("POST", "https://efdsearch.senate.gov/search/home/", "spicy-docs-senate-disclosures/1.0"),
        ]
    finally:
        reader.close()


def test_open_403_attaches_sanitized_refusal_metadata_without_leaking_secrets():
    def get_403(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            headers={
                "Content-Type": "text/html; charset=utf-8",
                "Server": "AkamaiGHost",
                "X-Akamai-Request-Id": "ak-ref-1",
                "Set-Cookie": "secret_cookie=DO_NOT_LEAK; Path=/",
            },
            stream=httpx.ByteStream(b"<html>Access Denied</html>"),
        )

    with pytest.raises(SenateDisclosureError, match="HTTP 403") as exc_info:
        SenateEfdReader.open(accepted_terms=True, interval=0, transport=httpx.MockTransport(get_403))
    err = exc_info.value
    assert err.refused_response.response_bytes == b"<html>Access Denied</html>"
    assert err.refused_response.media_type == "text/html"
    assert err.refused_response.unavailable_reason == "access-refused"
    assert err.capture.status_code == 403
    meta = err.senate_agreement_refusal
    assert meta["status_code"] == 403
    assert meta["method"] == "GET"
    assert ("server", "AkamaiGHost") in meta["headers"]
    assert ("x-akamai-request-id", "ak-ref-1") in meta["headers"]
    assert all("set-cookie" not in name and "DO_NOT_LEAK" not in val for name, val in meta["headers"])

    # POST 403 echoing session CSRF token withholds body and scrubs headers
    def post_403(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html", "Set-Cookie": "csrftoken=SECRET_CSRF_TOKEN; Path=/"},
                stream=httpx.ByteStream(
                    b'<form><input type="hidden" name="csrfmiddlewaretoken" value="SECRET_FORM_TOKEN"/></form>'
                ),
            )
        return httpx.Response(
            403,
            headers={
                "Content-Type": "text/html",
                "Set-Cookie": "sessionid=SECRET_SESS; Path=/",
                "X-Request-Id": "req-SECRET_CSRF_TOKEN",
            },
            stream=httpx.ByteStream(b"Refused for token SECRET_FORM_TOKEN"),
        )

    with pytest.raises(SenateDisclosureError, match="HTTP 403") as post_exc:
        SenateEfdReader.open(accepted_terms=True, interval=0, transport=httpx.MockTransport(post_403))
    post_err = post_exc.value
    assert post_err.refused_response.response_bytes is None
    assert post_err.refused_response.unavailable_reason == "session-material-echoed"
    post_meta = post_err.senate_agreement_refusal
    assert post_meta["method"] == "POST"
    assert ("x-request-id", "req-<redacted>") in post_meta["headers"]
    assert all("SECRET" not in val for _name, val in post_meta["headers"])

    # Transport error attaches unavailable refusal metadata
    def transport_fail(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection dropped")

    with pytest.raises(SenateDisclosureError, match="transport failed") as net_exc:
        SenateEfdReader.open(accepted_terms=True, interval=0, transport=httpx.MockTransport(transport_fail))
    assert net_exc.value.refused_response.unavailable_reason == "response-unavailable"
    assert net_exc.value.senate_agreement_refusal["unavailable_reason"] == "response-unavailable"
