"""Offline unit tests for IRS 527 PolOrgsFullData.zip streaming reader and HTTP acquirer."""

import io
import zipfile

import httpx
import pytest

from spicy_docs.sources import irs_527
from spicy_docs.transport.credentials import CredentialRefusedError

# Real verified record shapes from official PolOrgsFileLayout.doc and live PolOrgsFullData.zip.
SAMPLE_H = "H|20261121|0840|F|"
SAMPLE_1 = (
    "1|8871|8|0|0|0|912121950|Dan Swecker for Senate Campaign|10420 - 173rd Ave SW||Rochester|WA|98579||"
    "wfga@localaccess.com||Dan Swecker|10420 - 173rd Ave SW||Rochester|WA|98579||"
    "Dan Swecker|10420 - 173rd Ave. SW||Rochester|WA|98579||same||Rochester|WA|98579|||||"
    "Tax exempt political organization - Political campaign||2001-05-13 21:20:54|0|1"
)
SAMPLE_D = (
    "D|8|26174|Dan Swecker for Senate Campaign|912121950|Dan Swecker|Candidate|"
    "10420 - 173rd Ave. SW||Rochester|WA|98579||"
)
SAMPLE_R = (
    "R|10|5|ASGM PAC|061596525|ASSOCIATION OF SAFETY GROUPS|Connected|"
    "WILLIAM S WEBB CO INC|377 OAK ST - CS0601|GARDEN CITY|NY|11530|0601|"
)
SAMPLE_E = "E|9555171|1365|01945|FL|"
SAMPLE_2 = (
    "2|8872|465|20000101|20001120|1|0|0|0|GHA Healthcare Professionals for Quality Governmen|760503379|"
    "5615 Kirby Drive|Suite 800|Houston|TX|77005||jfuller@phbs.com|20000529|"
    "David C. Walker, M.D.|5615 Kirby Drive|Suite 800|Houston|TX|77005||"
    "Jacqueline Fuller|5615 Kirby Drive|Suite 800|Houston|TX|77005||"
    "5615 Kirby Drive|Suite 800|Houston|TX|77005||"
    "8|||||0|14050.00|0|1100.00|2000-11-21 10:15:00|"
)
SAMPLE_A = (
    "A|465|42|GHA Healthcare Professionals for Quality Governmen|760503379|Joel A. Hoffman, M.D.|"
    "5615 Kirby Drive|Suite 800|Houston|TX|77005||Greater Houston Anesthesiology, P. A.|"
    "200.50|Anesthesiologist|200.50|20001015|"
)
SAMPLE_B = (
    "B|465|19118|GHA Healthcare Professionals for Quality Governmen|760503379|Rick Perry|"
    "4411 Mandell||Houston|TX|77006||State of Texas|1000.00|Texas Lt. Governor|20001018|Campaign|"
)
SAMPLE_F = "F|20261121|0919|7|"
ISQL_TRAILER = "(return status = 0)"


def _make_full_data_zip(
    text_bytes: bytes,
    *,
    member_name: str = irs_527.FULL_DATA_MEMBER,
    compression: int = zipfile.ZIP_DEFLATED,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as zf:
        zf.writestr(member_name, text_bytes)
    return buf.getvalue()


def test_parse_all_nine_record_types_and_preserve_literal_dates_and_amounts():
    lines = [SAMPLE_H, SAMPLE_1, SAMPLE_D, SAMPLE_R, SAMPLE_E, SAMPLE_2, SAMPLE_A, SAMPLE_B, SAMPLE_F]
    parsed = [irs_527.parse_record(line, line_number=i) for i, line in enumerate(lines, 1)]
    assert [rec.record_type for rec in parsed] == ["H", "1", "D", "R", "E", "2", "A", "B", "F"]

    rec_h, rec_1, rec_d, rec_r, rec_e, rec_2, rec_a, rec_b, rec_f = parsed
    assert rec_h.fields == {
        "record_type": "H",
        "transmission_date": "20261121",
        "transmission_time": "0840",
        "file_id_modifier": "F",
    }
    assert len(rec_1.fields) == 44
    assert rec_1.fields["form_type"] == "8871"
    assert rec_1.fields["ein"] == "912121950"
    assert rec_1.fields["insert_datetime"] == "2001-05-13 21:20:54"
    assert rec_1.fields["eain_bypass"] == "1"

    assert len(rec_d.fields) == 13 and rec_d.fields["director_id"] == "26174"
    assert len(rec_r.fields) == 13 and rec_r.fields["entity_relationship"] == "Connected"
    assert len(rec_e.fields) == 5 and rec_e.fields["state_issued"] == "FL"

    assert len(rec_2.fields) == 49
    assert rec_2.fields["period_begin_date"] == "20000101"
    assert rec_2.fields["period_end_date"] == "20001120"
    assert rec_2.fields["total_sched_a"] == "14050.00"
    assert rec_2.fields["total_sched_b"] == "1100.00"

    assert len(rec_a.fields) == 17
    assert rec_a.fields["contribution_amount"] == "200.50"
    assert rec_a.fields["agg_contribution_ytd"] == "200.50"
    assert rec_a.fields["contribution_date"] == "20001015"

    assert len(rec_b.fields) == 17
    assert rec_b.fields["expenditure_amount"] == "1000.00"
    assert rec_b.fields["expenditure_date"] == "20001018"
    assert rec_b.fields["expenditure_purpose"] == "Campaign"

    assert rec_f.fields["record_count"] == "7"


def test_iter_archive_records_streams_latin1_and_verifies_footer_count(tmp_path):
    # Include raw 0x9d / 0xbf bytes observed in live IRS PolOrgsFullData.zip plus trailing ISQL line.
    latin1_1 = SAMPLE_1.replace(
        "Tax exempt political organization - Political campaign",
        "\xbfWATER \x9d SUPPLY\xbf",
    )
    payload = (
        f"{SAMPLE_H}\n{latin1_1}\n{SAMPLE_D}\n{SAMPLE_R}\n{SAMPLE_E}\n"
        f"{SAMPLE_2}\n{SAMPLE_A}\n{SAMPLE_B}\n{SAMPLE_F}\n{ISQL_TRAILER}\n"
    )
    zip_path = tmp_path / "PolOrgsFullData.zip"
    zip_path.write_bytes(_make_full_data_zip(payload.encode("latin-1")))

    records = list(irs_527.iter_archive_records(zip_path))
    assert [r.record_type for r in records] == ["H", "1", "D", "R", "E", "2", "A", "B", "F"]
    assert records[1].fields["purpose"] == "\xbfWATER \x9d SUPPLY\xbf"


def test_malformed_and_truncated_rows_refuse_explicitly():
    bad_rows = [
        "",
        "X|1|2|",
        "H|20261121|0840|F",  # missing trailing pipe
        "1|8871|8|0|0|0|912121950|Truncated Name",  # truncated 8871 row
        "D|9736261|242358|Vote for Your Daughter|991248053|Margaret O",  # real IRS truncation shape
        "R|9728693|4452160|FISCHLER ENTERPRISES LLC|263293536|Patrick",  # real IRS truncation shape
        "A|9710453|36531658|Republican National Lawyers Association|521395855|David C. O",
        "B|9717130|41944819|KMT Representative Office in the United States|880775959|TenRen",
        "E|9555171|1365|01945|FL",  # missing trailing pipe
        "2|8872|465|20000101",  # truncated 8872
        "F|20261121|0919|notdigits|",
        "1|8872|8|" + "|".join(["x"] * 41),  # wrong form_type for record '1'
    ]
    for bad in bad_rows:
        with pytest.raises(irs_527.Irs527Error):
            irs_527.parse_record(bad)

    # Also test yield_error opt-in mode keeps explicit refusal instead of dropping fields.
    truncated_row = "A|9710453|36531658|Republican National Lawyers Association|521395855|David C. O"
    truncated_stream = io.BytesIO(f"{SAMPLE_H}\n{truncated_row}\nF|20261121|0919|1|\n".encode("latin-1"))
    with pytest.raises(irs_527.Irs527Error):
        list(irs_527.iter_records(truncated_stream))

    truncated_stream.seek(0)
    rows = list(irs_527.iter_records(truncated_stream, on_malformed="yield_error"))
    assert rows[0].record_type == "H"
    assert isinstance(rows[1], irs_527.Irs527MalformedRow)
    assert rows[1].record_type == "A"
    assert rows[2].record_type == "F"


def test_stream_and_zip_structural_refusals():
    # Missing H header
    with pytest.raises(irs_527.Irs527Error, match="H header"):
        list(irs_527.iter_records(io.BytesIO((SAMPLE_1 + "\n" + SAMPLE_F + "\n").encode())))

    # Missing F footer
    with pytest.raises(irs_527.Irs527Error, match="F footer"):
        list(irs_527.iter_records(io.BytesIO((SAMPLE_H + "\n" + SAMPLE_1 + "\n").encode())))

    # Footer count mismatch
    with pytest.raises(irs_527.Irs527Error, match="record count"):
        list(irs_527.iter_records(io.BytesIO(f"{SAMPLE_H}\n{SAMPLE_1}\nF|20261121|0919|99|\n".encode())))

    # Unexpected garbage after F footer
    with pytest.raises(irs_527.Irs527Error, match="after the F footer"):
        list(irs_527.iter_records(io.BytesIO(f"{SAMPLE_H}\n{SAMPLE_1}\nF|20261121|0919|1|\nunexpected\n".encode())))

    # Unexpected ZIP member name
    with pytest.raises(irs_527.Irs527Error, match="unexpected entry"):
        list(irs_527.iter_archive_records(_make_full_data_zip(b"H|20261121|0840|F|\n", member_name="other.txt")))

    # Member exceeds max_member_bytes
    good_payload = f"{SAMPLE_H}\n{SAMPLE_1}\nF|20261121|0919|1|\n"
    with pytest.raises(irs_527.Irs527Error, match="max_member_bytes"):
        list(irs_527.iter_archive_records(_make_full_data_zip(good_payload.encode()), max_member_bytes=16))

    # Corrupt ZIP CRC
    stored = _make_full_data_zip(good_payload.encode(), compression=zipfile.ZIP_STORED)
    corrupt = stored.replace(b"Dan Swecker", b"Xan Swecker")
    with pytest.raises(irs_527.Irs527Error, match="Bad CRC-32"):
        list(irs_527.iter_archive_records(corrupt))


def test_irs_527_acquirer_uses_get_with_user_agent_never_head_and_streams_to_disk(tmp_path):
    payload = f"{SAMPLE_H}\n{SAMPLE_1}\nF|20261121|0919|1|\n".encode("latin-1")
    zip_bytes = _make_full_data_zip(payload)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("User-Agent")))
        assert request.method == "GET"
        return httpx.Response(
            200,
            headers={"Content-Type": "application/zip"},
            stream=httpx.ByteStream(zip_bytes),
        )

    dest = tmp_path / "PolOrgsFullData.zip"
    with irs_527.Irs527Acquirer(user_agent="spicy-docs-test/1.0", transport=httpx.MockTransport(handler)) as acquirer:
        dl = acquirer.download_full_data(dest)
        assert dl.byte_size == len(zip_bytes)
        assert dl.path == dest
        assert len(list(irs_527.iter_archive_records(dest))) == 3

        cap = acquirer.acquire_full_data()
        assert cap.body == zip_bytes

    assert seen == [
        ("GET", irs_527.FULL_DATA_URL, "spicy-docs-test/1.0"),
        ("GET", irs_527.FULL_DATA_URL, "spicy-docs-test/1.0"),
    ]

    # Refusals: 403 -> CredentialRefusedError, 404/HTML/non-ZIP -> Irs527Error with true refusal status/type
    for status, body, ctype, exc in [
        (403, b"forbidden", "text/html", CredentialRefusedError),
        (404, b"missing", "text/html", irs_527.Irs527Error),
        (200, b"<html>not a zip</html>", "text/html", irs_527.Irs527Error),
        (200, b"not-a-zip", "application/zip", irs_527.Irs527Error),
    ]:
        with (
            irs_527.Irs527Acquirer(
                transport=httpx.MockTransport(
                    lambda _req, status=status, body=body, ctype=ctype: httpx.Response(
                        status, headers={"Content-Type": ctype}, stream=httpx.ByteStream(body)
                    )
                )
            ) as acquirer,
            pytest.raises(exc) as exc_info,
        ):
            acquirer.download_full_data(tmp_path / "bad.zip")
        if exc is irs_527.Irs527Error:
            assert exc_info.value.capture.status_code == status
            assert exc_info.value.capture.content_type == ctype
            assert exc_info.value.refused_response.media_type == ctype


def test_irs_527_download_retries_transient_429_5xx_and_stream_drop_without_buffering(tmp_path, monkeypatch):
    monkeypatch.setattr("spicy_docs.transport.retry.time.sleep", lambda _delay: None)
    payload = f"{SAMPLE_H}\n{SAMPLE_1}\nF|20261121|0919|1|\n".encode("latin-1")
    zip_bytes = _make_full_data_zip(payload)
    attempts = 0

    class DroppedZipStream(httpx.SyncByteStream):
        def __iter__(self):
            yield zip_bytes[:10]
            raise httpx.ReadError("connection reset mid-stream")

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Content-Type": "text/plain"}, stream=httpx.ByteStream(b"slow down"))
        if attempts == 2:
            return httpx.Response(503, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(b"busy"))
        if attempts == 3:
            return httpx.Response(200, headers={"Content-Type": "application/zip"}, stream=DroppedZipStream())
        return httpx.Response(
            200,
            headers={"Content-Type": "application/zip", "Content-Length": str(len(zip_bytes))},
            stream=httpx.ByteStream(zip_bytes),
        )

    dest = tmp_path / "PolOrgsFullData.zip"
    with irs_527.Irs527Acquirer(
        max_requests=4, min_request_interval_seconds=0, transport=httpx.MockTransport(handler)
    ) as acquirer:
        dl = acquirer.download_full_data(dest)
        assert acquirer.request_count == 4
    assert attempts == 4
    assert dl.byte_size == len(zip_bytes)
    assert dest.read_bytes() == zip_bytes
    assert not dest.with_name(f".{dest.name}.part").exists()
    assert len(list(irs_527.iter_archive_records(dest))) == 3


def test_irs_527_download_retains_bounded_refusal_bodies_on_403_404_and_exhausted_5xx(tmp_path, monkeypatch):
    monkeypatch.setattr("spicy_docs.transport.retry.time.sleep", lambda _delay: None)

    # 403 -> CredentialRefusedError on first attempt, retains bounded body
    with (
        irs_527.Irs527Acquirer(
            max_requests=4,
            min_request_interval_seconds=0,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    403, headers={"Content-Type": "text/html; charset=utf-8"}, stream=httpx.ByteStream(b"Akamai Denied")
                )
            ),
        ) as acquirer,
        pytest.raises(CredentialRefusedError) as refused_exc,
    ):
        acquirer.download_full_data(tmp_path / "forbidden.zip")
    assert acquirer.request_count == 1
    assert refused_exc.value.refused_response.response_bytes == b"Akamai Denied"
    assert refused_exc.value.refused_response.media_type == "text/html"
    assert refused_exc.value.refused_response.unavailable_reason == "access-refused"

    # Oversized 403 (> 1 MiB) is bounded rather than buffered in RAM
    huge_refusal = b"x" * (irs_527._REFUSAL_BODY_MAX_BYTES + 128)
    with (
        irs_527.Irs527Acquirer(
            min_request_interval_seconds=0,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    403, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(huge_refusal)
                )
            ),
        ) as acquirer,
        pytest.raises(CredentialRefusedError) as huge_exc,
    ):
        acquirer.download_full_data(tmp_path / "huge-403.zip")
    assert huge_exc.value.refused_response.response_bytes is None
    assert huge_exc.value.refused_response.unavailable_reason == "response-byte-limit"

    # Exhausted 503 preserves bounded refusal body on Irs527Error
    with (
        irs_527.Irs527Acquirer(
            max_requests=2,
            min_request_interval_seconds=0,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    503, headers={"Content-Type": "text/plain"}, stream=httpx.ByteStream(b"upstream outage")
                )
            ),
        ) as acquirer,
        pytest.raises(irs_527.Irs527Error, match="503") as retry_exc,
    ):
        acquirer.download_full_data(tmp_path / "outage.zip")
    assert acquirer.request_count == 2
    assert retry_exc.value.capture.status_code == 503
    assert retry_exc.value.capture.body == b"upstream outage"
    assert retry_exc.value.refused_response.response_bytes == b"upstream outage"

    # 404 preserves bounded body instead of b""
    with (
        irs_527.Irs527Acquirer(
            min_request_interval_seconds=0,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    404, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(b"missing page")
                )
            ),
        ) as acquirer,
        pytest.raises(irs_527.Irs527Error, match="404") as not_found_exc,
    ):
        acquirer.download_full_data(tmp_path / "missing.zip")
    assert not_found_exc.value.capture.body == b"missing page"
    assert not_found_exc.value.refused_response.response_bytes == b"missing page"


def test_irs_527_download_handles_observed_evidence_transport(tmp_path):
    payload = f"{SAMPLE_H}\n{SAMPLE_1}\nF|20261121|0919|1|\n".encode("latin-1")
    zip_bytes = _make_full_data_zip(payload)

    class ObservedTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "application/zip"},
                stream=httpx.ByteStream(zip_bytes),
                extensions={"spicy_docs_retained_observed_at": "2026-11-25T12:00:00Z"},
            )

    with irs_527.Irs527Acquirer(min_request_interval_seconds=0, transport=ObservedTransport()) as acquirer:
        dl = acquirer.download_full_data(tmp_path / "observed.zip")
    assert dl.observed_at == "2026-11-25T12:00:00Z"

    class EvidenceRefusalStream(httpx.SyncByteStream):
        def __iter__(self):
            raise CredentialRefusedError("evidence transport withheld 403 bytes")
            yield b""

    with (
        irs_527.Irs527Acquirer(
            min_request_interval_seconds=0,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(403, headers={"Content-Type": "text/html"}, stream=EvidenceRefusalStream())
            ),
        ) as acquirer,
        pytest.raises(CredentialRefusedError) as exc_info,
    ):
        acquirer.download_full_data(tmp_path / "evidence-403.zip")
    assert exc_info.value.refused_response.response_bytes is None
    assert exc_info.value.refused_response.unavailable_reason == "response-unavailable"
