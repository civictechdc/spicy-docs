"""Exact retained originals and targeted identity/layout/access refusal controls."""

import json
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
