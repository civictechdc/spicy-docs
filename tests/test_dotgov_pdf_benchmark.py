"""Offline unit tests for the LoC Labs dot-gov external-cache PDF benchmark and manifest reader."""

from __future__ import annotations

import base64
import csv
import hashlib
import http.client
import io
import json
import os
import stat
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any, cast

import pymupdf
import pytest
from PIL import Image

from spicy_docs.cli.dotgov_pdf_benchmark import (
    DOTGOV_MANIFEST_COLUMNS,
    DOTGOV_METADATA_COLUMNS,
    DotGovBenchmarkError,
    DotGovDownloadBlockedError,
    _check_allowed_url,
    _default_url_fetcher,
    _StrictOriginRedirectHandler,
    atomic_write_bytes,
    contained_cache_path,
    download_dotgov_pdfs,
    evaluate_dotgov_pdfs,
    main,
    pdf_cache_path,
    read_dotgov_metadata_csv,
    read_dotgov_package_manifest,
    read_ocr_sample_labels,
    render_markdown_report,
)


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(buf, format="PNG")
    return buf.getvalue()


def _cdx_digest(data: bytes) -> str:
    return base64.b32encode(hashlib.sha1(data).digest()).decode("ascii")


def _make_pdf_two_pages_prose_and_scan() -> bytes:
    with pymupdf.open() as doc:
        p1 = doc.new_page(width=400, height=400)
        p1.insert_text((30, 50), "Born-digital government report paragraph exceeding fifty nonspace characters easily.")
        p2 = doc.new_page(width=400, height=400)
        p2.insert_text((30, 50), "Scan")
        p2.insert_image(pymupdf.Rect(30, 80, 200, 200), stream=_png_bytes())
        return doc.tobytes()


def _make_pdf_garbled_one_page() -> bytes:
    with pymupdf.open() as doc:
        p1 = doc.new_page(width=400, height=400)
        p1.insert_text((30, 50), "Garbled shifted glyph stream with control char \x11 inside.")
        return doc.tobytes()


def _make_pdf_encrypted() -> bytes:
    with pymupdf.open() as doc:
        p1 = doc.new_page(width=300, height=300)
        p1.insert_text((30, 50), "Restricted")
        return doc.tobytes(encryption=cast(Any, pymupdf).PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")


def _write_synthetic_corpus(
    root: Path,
    specs: list[tuple[str, bytes, str, int | None]],
    *,
    populate_cache: bool = True,
    producer_latin1: str = "Acrobat\xae Distiller",
) -> tuple[Path, str, Path, str]:
    """Write Latin-1 metadata.csv + manifest.json (and optionally pdfs/<sha256>.pdf)."""
    csv_buf = io.StringIO()
    writer = csv.DictWriter(csv_buf, fieldnames=list(DOTGOV_METADATA_COLUMNS), lineterminator="\n")
    writer.writeheader()
    manifest_rows: list[list[object]] = []

    pdfs_dir = root / "pdfs"
    if populate_cache:
        pdfs_dir.mkdir(parents=True, exist_ok=True)

    for idx, (url, body, pages_str, declared_size) in enumerate(specs, start=1):
        digest = _cdx_digest(body)
        sha256 = hashlib.sha256(body).hexdigest()
        sha512 = hashlib.sha512(body).hexdigest()
        md5 = hashlib.md5(body).hexdigest()
        writer.writerow(
            {
                "urlkey": f"agency.gov/doc{idx}.pdf",
                "timestamp": "20160314094848",
                "original": url,
                "mimetype": "application/pdf",
                "statuscode": "200",
                "digest": digest,
                "pdf_version": "1.4" if pages_str != "-" else "-",
                "creator_tool": "-",
                "producer": producer_latin1 if idx == 1 else "-",
                "date_created": "-",
                "pages": pages_str,
                "page_width": "612" if pages_str != "-" else "-",
                "page_height": "792" if pages_str != "-" else "-",
                "surface_area": "94" if pages_str != "-" else "-",
                "file_size": str(len(body) if declared_size is None else declared_size),
                "sha256": sha256,
                "sha512": sha512,
            }
        )
        manifest_rows.append(
            [
                f"{digest}.pdf",
                digest,
                md5,
                len(body),
                f"data.labs.loc.gov/dot-gov/pdf_data/data/{digest}.pdf",
            ]
        )
        if populate_cache:
            (pdfs_dir / f"{sha256}.pdf").write_bytes(body)

    csv_bytes = csv_buf.getvalue().encode("latin-1")
    csv_path = root / "metadata.csv"
    csv_path.write_bytes(csv_bytes)
    csv_sha = hashlib.sha256(csv_bytes).hexdigest()

    manifest_bytes = json.dumps({"cols": list(DOTGOV_MANIFEST_COLUMNS), "rows": manifest_rows}).encode("utf-8")
    manifest_path = root / "manifest.json"
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    return csv_path, csv_sha, manifest_path, manifest_sha


def test_latin1_metadata_and_manifest_readers_verify_pins_preserve_multiline_fields_and_reject_faults(
    tmp_path: Path,
) -> None:
    pdf_a = _make_pdf_two_pages_prose_and_scan()
    multiline_producer = "Hewlett-Packard Intelligent Scanning Technology\n3\xae"
    csv_path, csv_sha, manifest_path, manifest_sha = _write_synthetic_corpus(
        tmp_path,
        [("www.energy.gov/report.pdf", pdf_a, "2", 999999)],
        populate_cache=True,
        producer_latin1=multiline_producer,
    )
    # Confirm raw Latin-1 0xae fails strict UTF-8 decoding, matching LoC's published metadata.csv.
    with pytest.raises(UnicodeDecodeError):
        csv_path.read_bytes().decode("utf-8")

    got_m_sha, m_files = read_dotgov_package_manifest(manifest_path, expected_sha256=manifest_sha)
    assert got_m_sha == manifest_sha
    got_c_sha, entries = read_dotgov_metadata_csv(csv_path, expected_sha256=csv_sha, manifest_files=m_files)
    assert got_c_sha == csv_sha
    assert len(entries) == 1
    entry = entries[0]
    assert entry.producer == "Hewlett-Packard Intelligent Scanning Technology\n3®"
    assert entry.original_host == "www.energy.gov"
    assert entry.tika_pages == 2
    assert entry.declared_file_size == 999999
    assert entry.object_byte_size == len(pdf_a)

    report = evaluate_dotgov_pdfs(
        cache_dir=tmp_path,
        metadata_path=csv_path,
        manifest_path=manifest_path,
        expected_metadata_sha256=csv_sha,
        expected_manifest_sha256=manifest_sha,
    )
    assert report["documents"][0]["tika_producer"] == "Hewlett-Packard Intelligent Scanning Technology\n3®"

    with pytest.raises(DotGovBenchmarkError, match="sha256 mismatch"):
        read_dotgov_metadata_csv(csv_path, expected_sha256="0" * 64)


def test_cache_containment_temp_file_exclusivity_and_encoded_redirect_guards(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4-untouched")

    valid_sha = "a" * 64
    pdfs = cache / "pdfs"
    pdfs.mkdir()
    link = pdfs / f"{valid_sha}.pdf"
    link.symlink_to(outside)

    with pytest.raises(DotGovBenchmarkError, match="symlink"):
        pdf_cache_path(cache, valid_sha)

    # Atomic writer refuses symlink target and symlink directory, and ignores planted sibling .tmp symlinks.
    with pytest.raises(DotGovBenchmarkError, match="symlink"):
        atomic_write_bytes(link, b"overwritten")
    symlink_dir = tmp_path / "symlink-dir"
    symlink_dir.symlink_to(pdfs)
    with pytest.raises(DotGovBenchmarkError, match="symlink directory"):
        atomic_write_bytes(symlink_dir / "out.json", b"{}")

    receipt_target = cache / "download-receipt.json"
    planted_tmp = cache / ".download-receipt.json.tmp.planted"
    planted_tmp.symlink_to(outside)
    atomic_write_bytes(receipt_target, b'{"ok": true}\n')
    assert receipt_target.read_bytes() == b'{"ok": true}\n'
    assert outside.read_bytes() == b"%PDF-1.4-untouched"

    # Under umask 077, exclusive temp creation preserves 0600 on reports, receipts, and PDFs.
    restricted_report = cache / "restricted-report.json"
    old_umask = os.umask(0o077)
    try:
        atomic_write_bytes(restricted_report, b"{}\n")
    finally:
        os.umask(old_umask)
    assert stat.S_IMODE(restricted_report.stat().st_mode) == 0o600

    for bad_parts in (("../outside",), ("a/b",), ("",)):
        with pytest.raises(DotGovBenchmarkError):
            contained_cache_path(cache, *bad_parts)

    with pytest.raises(DotGovBenchmarkError, match="64 lowercase hex"):
        pdf_cache_path(cache, "../escape")

    for bad_url in (
        "https://data.labs.loc.gov/dot-gov/pdf_data/%2e%2e/other/A.pdf",
        "https://data.labs.loc.gov/dot-gov/pdf_data/..%2fother/A.pdf",
        "https://data.labs.loc.gov/dot-gov/pdf_data/data%5cA.pdf",
        "https://data.labs.loc.gov/dot-gov/pdf_data/%252e%252e/other/A.pdf",
        "http://data.labs.loc.gov/dot-gov/pdf_data/data/A.pdf",
        "https://data.labs.loc.gov/dot-gov/pdf_data/data/A.pdf?token=1",
    ):
        with pytest.raises(DotGovBenchmarkError, match="outside allowed"):
            _check_allowed_url(bad_url)

    handler = _StrictOriginRedirectHandler()
    req = urllib.request.Request("https://data.labs.loc.gov/dot-gov/pdf_data/data/A.pdf")
    headers = Message()
    for redirect_target in (
        "https://webarchive.loc.gov/all/2012/http://x.gov",
        "https://data.labs.loc.gov/dot-gov/pdf_data/%2e%2e/other/B.pdf",
        "/dot-gov/pdf_data/..%2fother/B.pdf",
    ):
        with pytest.raises(DotGovDownloadBlockedError, match="outside allowed origin"):
            handler.redirect_request(req, None, 302, "Found", headers, redirect_target)

    headers["Retry-After"] = "60"
    with pytest.raises(DotGovDownloadBlockedError, match="screening/backoff"):
        handler.redirect_request(
            req, None, 302, "Found", headers, "https://data.labs.loc.gov/dot-gov/pdf_data/data/B.pdf"
        )


def test_downloader_enforces_concurrency_resumes_by_sha256_and_handles_archived_html_vs_challenge(
    tmp_path: Path,
) -> None:
    pdf_a = _make_pdf_two_pages_prose_and_scan()
    # Mirrors 6HTC5FVAQW3DVHYRD7PVJGBBQS7GRZTL in LoC's corpus: an archived .gov XHTML response whose
    # exact bytes are pinned in metadata.csv by sha256.
    archived_html = b"<!DOCTYPE html><html><body>Archived 404 from agency.gov</body></html>"

    csv_path, csv_sha, manifest_path, manifest_sha = _write_synthetic_corpus(
        tmp_path,
        [
            ("http://agency.gov/a.pdf", pdf_a, "2", None),
            ("http://agency.gov/missing.pdf", archived_html, "8", 854072),
        ],
        populate_cache=False,
    )
    cache_dir = tmp_path / "dl-cache"

    for invalid_workers in (0, 5, True):
        with pytest.raises(DotGovBenchmarkError, match="concurrency"):
            download_dotgov_pdfs(
                cache_dir=cache_dir,
                metadata_path=csv_path,
                expected_metadata_sha256=csv_sha,
                concurrency=cast(Any, invalid_workers),
            )

    _, entries = read_dotgov_metadata_csv(csv_path, expected_sha256=csv_sha)
    by_url = {
        entries[0].resolved_url(): ("application/pdf", pdf_a),
        entries[1].resolved_url(): ("text/html", archived_html),
    }

    # Seed a corrupt file for entry 0 to verify quarantine + re-download on resume.
    corrupt_target = pdf_cache_path(cache_dir, entries[0].sha256)
    corrupt_target.parent.mkdir(parents=True, exist_ok=True)
    corrupt_target.write_bytes(b"corrupt-partial-bytes")

    calls: list[str] = []

    def fake_fetcher(url: str, *, timeout_seconds: float, max_bytes: int):
        calls.append(url)
        ctype, payload = by_url[url]
        return 200, {"content-type": ctype}, iter([payload[:16], payload[16:]])

    receipt1 = download_dotgov_pdfs(
        cache_dir=cache_dir,
        metadata_path=csv_path,
        manifest_path=manifest_path,
        expected_metadata_sha256=csv_sha,
        expected_manifest_sha256=manifest_sha,
        concurrency=2,
        fetcher=fake_fetcher,
    )
    assert receipt1["complete"] is True
    assert receipt1["downloaded_entries"] == 2
    assert receipt1["quarantined_corrupt_entries"] == 1
    assert len(calls) == 2

    # Second run reuses SHA-256-verified files without making network calls.
    calls.clear()
    receipt2 = download_dotgov_pdfs(
        cache_dir=cache_dir,
        metadata_path=csv_path,
        manifest_path=manifest_path,
        expected_metadata_sha256=csv_sha,
        expected_manifest_sha256=manifest_sha,
        concurrency=2,
        fetcher=fake_fetcher,
    )
    assert receipt2["complete"] is True
    assert receipt2["reused_verified_entries"] == 2
    assert receipt2["downloaded_entries"] == 0
    assert calls == []

    # Unexpected Cloudflare challenge HTML (wrong sha256) triggers immediate abort.
    challenge_cache = tmp_path / "challenge-cache"

    def challenge_fetcher(url: str, *, timeout_seconds: float, max_bytes: int):
        return 200, {"content-type": "text/html"}, iter([b"<!DOCTYPE html><title>Just a moment...</title>"])

    receipt_blocked = download_dotgov_pdfs(
        cache_dir=challenge_cache,
        metadata_path=csv_path,
        expected_metadata_sha256=csv_sha,
        concurrency=1,
        fetcher=challenge_fetcher,
    )
    assert receipt_blocked["complete"] is False
    assert receipt_blocked["aborted"] is True
    assert any("HTML/challenge" in reason for reason in receipt_blocked["abort_reasons"])


def test_default_fetcher_http_errors_and_downloader_transport_and_manifest_guards(monkeypatch, tmp_path: Path) -> None:
    target_url = "https://data.labs.loc.gov/dot-gov/pdf_data/data/ABCDEFGHIJKLMNOPQRSTUVWXYZ234567.pdf"

    # Decisive status/headers (403, 429, Retry-After, Content-Type: text/html) close and raise
    # BEFORE reading a potentially stalled error body.
    class _ForbidReadStream(io.BytesIO):
        closed_flag = False

        def read(self, *_args, **_kwargs):
            raise AssertionError("must not read stalled body when status/headers already block")

        def close(self) -> None:
            self.closed_flag = True
            super().close()

    for status_code, hdrs in (
        (403, {"Content-Type": "text/plain"}),
        (429, {"Content-Type": "application/octet-stream"}),
        (503, {"Retry-After": "30"}),
        (502, {"Content-Type": "text/html; charset=utf-8"}),
    ):
        stream = _ForbidReadStream(b"unused")

        def raise_decisive(_self, _req, timeout=None, _code=status_code, _hdrs=hdrs, _stream=stream):
            msg = Message()
            for k, v in _hdrs.items():
                msg[k] = v
            raise urllib.error.HTTPError(target_url, _code, "Blocked", msg, _stream)

        monkeypatch.setattr(urllib.request.OpenerDirector, "open", raise_decisive)
        with pytest.raises(DotGovDownloadBlockedError):
            _default_url_fetcher(target_url, timeout_seconds=5.0, max_bytes=1024)
        assert stream.closed_flag is True

    # Ambiguous headerless 503 inspects up to 2 KiB, including partial bytes from IncompleteRead.
    class _TruncatedChallengeStream(io.BytesIO):
        def read(self, *_args, **_kwargs):
            raise http.client.IncompleteRead(b"<!DOCTYPE html><html><title>Just a moment...</title>", 512)

    for err_stream in (
        io.BytesIO(b"<!DOCTYPE html><html><title>Just a moment...</title></html>"),
        _TruncatedChallengeStream(),
    ):

        def raise_ambiguous_503(_self, _req, timeout=None, _stream=err_stream):
            raise urllib.error.HTTPError(target_url, 503, "Service Unavailable", Message(), _stream)

        monkeypatch.setattr(urllib.request.OpenerDirector, "open", raise_ambiguous_503)
        with pytest.raises(DotGovDownloadBlockedError):
            _default_url_fetcher(target_url, timeout_seconds=5.0, max_bytes=1024)

    # Plain-text 500 error without screening headers/body stays an ordinary HTTPError.
    def raise_500(_self, _req, timeout=None):
        msg = Message()
        msg["Content-Type"] = "text/plain"
        raise urllib.error.HTTPError(target_url, 500, "Internal Server Error", msg, io.BytesIO(b"upstream error"))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", raise_500)
    with pytest.raises(urllib.error.HTTPError):
        _default_url_fetcher(target_url, timeout_seconds=5.0, max_bytes=1024)

    # Verify downloader handles injected 403/503 challenge, mid-stream IncompleteRead, planted .part symlinks,
    # generator closure, and manifest md5/size mismatches.
    pdf_a = _make_pdf_two_pages_prose_and_scan()
    pdf_b = _make_pdf_garbled_one_page()
    csv_path, csv_sha, manifest_path, _manifest_sha = _write_synthetic_corpus(
        tmp_path,
        [
            ("http://agency.gov/a.pdf", pdf_a, "2", None),
            ("http://agency.gov/b.pdf", pdf_b, "1", None),
        ],
        populate_cache=False,
    )
    _, entries = read_dotgov_metadata_csv(csv_path, expected_sha256=csv_sha)

    # 1) Headerless 503 HTML challenge via fetcher aborts cleanly and closes stream.
    closed_streams: list[str] = []

    def html_503_fetcher(url: str, *, timeout_seconds: float, max_bytes: int):
        def _gen():
            try:
                yield b"<!DOCTYPE html><html><title>Just a moment...</title></html>"
            finally:
                closed_streams.append(url)

        return 503, {}, _gen()

    receipt_503 = download_dotgov_pdfs(
        cache_dir=tmp_path / "cache-503",
        metadata_path=csv_path,
        expected_metadata_sha256=csv_sha,
        concurrency=1,
        fetcher=html_503_fetcher,
    )
    assert receipt_503["aborted"] is True
    assert receipt_503["complete"] is False
    assert closed_streams

    # 2) Mid-stream http.client.IncompleteRead is caught into failures (receipt written, temp file unlinked,
    # planted sibling .part symlink untouched).
    inc_cache = tmp_path / "cache-incomplete"
    (inc_cache / "pdfs").mkdir(parents=True)
    outside = tmp_path / "outside-sentinel.bin"
    outside.write_bytes(b"do-not-touch")
    (inc_cache / "pdfs" / f".{entries[0].sha256}.pdf.part.planted").symlink_to(outside)

    def incomplete_fetcher(url: str, *, timeout_seconds: float, max_bytes: int):
        def _truncated():
            yield pdf_a[:24]
            raise http.client.IncompleteRead(pdf_a[:24], len(pdf_a) - 24)

        return 200, {"content-type": "application/pdf"}, _truncated()

    receipt_inc = download_dotgov_pdfs(
        cache_dir=inc_cache,
        metadata_path=csv_path,
        expected_metadata_sha256=csv_sha,
        concurrency=1,
        fetcher=incomplete_fetcher,
    )
    assert receipt_inc["complete"] is False
    assert receipt_inc["aborted"] is False
    assert len(receipt_inc["failures"]) == 2
    assert all("IncompleteRead" in item["error"] for item in receipt_inc["failures"])
    assert (inc_cache / "download-receipt.json").is_file()
    assert outside.read_bytes() == b"do-not-touch"
    # Only the planted symlink remains; no exclusive .part.* temp files leaked.
    remaining = [p.name for p in (inc_cache / "pdfs").iterdir()]
    assert remaining == [f".{entries[0].sha256}.pdf.part.planted"]

    # 3) Manifest size and md5 mismatches fail even when sha256 matches.
    bad_manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    bad_manifest_payload["rows"][0][2] = "0" * 32  # wrong md5 on row 0
    bad_manifest_payload["rows"][1][3] = len(pdf_b) + 99  # wrong size on row 1
    bad_manifest_bytes = json.dumps(bad_manifest_payload).encode("utf-8")
    bad_manifest_path = tmp_path / "bad-manifest.json"
    bad_manifest_path.write_bytes(bad_manifest_bytes)
    bad_manifest_sha = hashlib.sha256(bad_manifest_bytes).hexdigest()

    by_url = {
        entries[0].resolved_url(): pdf_a,
        entries[1].resolved_url(): pdf_b,
    }

    def ok_fetcher(url: str, *, timeout_seconds: float, max_bytes: int):
        return 200, {"content-type": "application/pdf"}, iter([by_url[url]])

    # 4) Under umask 077, downloaded PDFs and download-receipt.json preserve 0600 permissions.
    umask_cache = tmp_path / "cache-umask-077"
    old_umask = os.umask(0o077)
    try:
        receipt_umask = download_dotgov_pdfs(
            cache_dir=umask_cache,
            metadata_path=csv_path,
            expected_metadata_sha256=csv_sha,
            concurrency=2,
            fetcher=ok_fetcher,
        )
    finally:
        os.umask(old_umask)
    assert receipt_umask["complete"] is True
    assert stat.S_IMODE((umask_cache / "download-receipt.json").stat().st_mode) == 0o600
    assert stat.S_IMODE(pdf_cache_path(umask_cache, entries[0].sha256).stat().st_mode) == 0o600

    receipt_bad_manifest = download_dotgov_pdfs(
        cache_dir=tmp_path / "cache-bad-manifest",
        metadata_path=csv_path,
        manifest_path=bad_manifest_path,
        expected_metadata_sha256=csv_sha,
        expected_manifest_sha256=bad_manifest_sha,
        concurrency=1,
        fetcher=ok_fetcher,
    )
    assert receipt_bad_manifest["complete"] is False
    errors = [f["error"] for f in receipt_bad_manifest["failures"]]
    assert any("manifest md5 mismatch" in e for e in errors)
    assert any("manifest size mismatch" in e for e in errors)


def test_offline_benchmark_scores_page_counts_ocr_routing_discrepancies_and_partial_caches(tmp_path: Path) -> None:
    pdf_two = _make_pdf_two_pages_prose_and_scan()
    pdf_mismatch = _make_pdf_garbled_one_page()
    xhtml_masquerading = b'\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN"><html><body>404</body></html>'
    pdf_dash_open = _make_pdf_garbled_one_page() + b"\n"  # distinct digest, valid 1-page PDF
    pdf_encrypted = _make_pdf_encrypted()
    pdf_zero_pages = b"%PDF-1.5\n3 0 obj\n<</Type /Page\n/Parent 1 0 R\n>>\nendobj\n"
    pdf_broken = b"not a pdf at all"

    csv_path, csv_sha, manifest_path, manifest_sha = _write_synthetic_corpus(
        tmp_path,
        [
            ("http://energy.gov/two.pdf", pdf_two, "2", None),
            ("http://epa.gov/mismatch.pdf", pdf_mismatch, "5", 90000),
            ("http://www.loc.gov/staff/copyright/dec_notice.pdf", xhtml_masquerading, "8", 854072),
            ("http://nih.gov/dash-open.pdf", pdf_dash_open, "-", None),
            ("http://dod.gov/dash-enc.pdf", pdf_encrypted, "-", None),
            ("http://nlrb.gov/dash-zero.pdf", pdf_zero_pages, "-", 1048576),
            ("http://nasa.gov/dash-broken.pdf", pdf_broken, "-", 1048576),
        ],
        populate_cache=True,
    )
    _, entries = read_dotgov_metadata_csv(csv_path, expected_sha256=csv_sha)

    labels_path = tmp_path / "ocr-labels.json"
    labels_path.write_text(
        json.dumps(
            {
                "samples": [
                    {
                        "sha256": entries[0].sha256,
                        "page": 1,
                        "expected_route_ocr": False,
                        "category": "born_digital_prose",
                        "note": "Long native sentence stays native.",
                    },
                    {
                        "sha256": entries[0].sha256,
                        "page": 2,
                        "expected_route_ocr": True,
                        "category": "short_caption_with_scan",
                        "note": "Under 50 chars with raster image routes to OCR.",
                    },
                    {
                        "sha256": entries[1].sha256,
                        "page": 1,
                        "expected_route_ocr": True,
                        "category": "control_character_garble",
                        "note": "C0 control char triggers garble routing.",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    report_json = tmp_path / "report.json"
    report_md = tmp_path / "report.md"
    rc = main(
        [
            "evaluate",
            "--cache-dir",
            str(tmp_path),
            "--metadata-csv",
            str(csv_path),
            "--manifest-json",
            str(manifest_path),
            "--metadata-sha256",
            csv_sha,
            "--manifest-sha256",
            manifest_sha,
            "--ocr-sample-labels",
            str(labels_path),
            "--report-json",
            str(report_json),
            "--report-md",
            str(report_md),
        ]
    )
    assert rc == 0
    saved = json.loads(report_json.read_text(encoding="utf-8"))
    summary = saved["summary"]
    assert saved["complete"] is True
    assert summary["expected_entries"] == 7
    assert summary["tika_numeric_entries"] == 3
    assert summary["tika_unknown_dash_entries"] == 4
    assert summary["tika_exact_page_matches"] == 1
    assert summary["tika_numeric_discrepancies"] == 2
    assert summary["declared_vs_actual_size_mismatch_count"] == 4
    assert summary["tika_comparison_breakdown"] == {
        "exact_match": 1,
        "page_count_mismatch": 1,
        "tika_numeric_pymupdf_open_error": 1,
        "tika_unknown_pymupdf_encrypted": 1,
        "tika_unknown_pymupdf_open_error": 1,
        "tika_unknown_pymupdf_opened": 1,
        "tika_unknown_pymupdf_zero_pages": 1,
    }
    assert summary["page_totals"]["ocr_routed_default_pages"] == 3
    assert summary["page_totals"]["ocr_reason_short_with_image_pages"] == 1
    assert summary["page_totals"]["ocr_reason_garbled_pages"] == 2
    assert saved["ocr_sample_evaluation"]["matched_samples"] == 3
    md_text = render_markdown_report(saved)
    assert report_md.read_text(encoding="utf-8") == md_text
    assert "notification-and-permission" in md_text

    # Older v1 report dicts lacking 'unevaluated_samples' compute declared_samples - evaluated_samples.
    legacy_report = json.loads(json.dumps(saved))
    del legacy_report["ocr_sample_evaluation"]["unevaluated_samples"]
    legacy_report["ocr_sample_evaluation"]["declared_samples"] = 5
    legacy_report["ocr_sample_evaluation"]["evaluated_samples"] = 3
    assert "`3/5` (`unevaluated=2`)" in render_markdown_report(legacy_report)

    # Strict flag without --ocr-sample-labels is refused explicitly; empty samples list is refused.
    with pytest.raises(DotGovBenchmarkError, match="requires --ocr-sample-labels"):
        main(
            [
                "evaluate",
                "--cache-dir",
                str(tmp_path),
                "--metadata-csv",
                str(csv_path),
                "--metadata-sha256",
                csv_sha,
                "--fail-on-ocr-disagreement",
                "--report-json",
                str(report_json),
            ]
        )
    empty_labels = tmp_path / "empty-labels.json"
    empty_labels.write_text('{"samples": []}', encoding="utf-8")
    with pytest.raises(DotGovBenchmarkError, match="nonempty"):
        read_ocr_sample_labels(empty_labels)

    # Disagreement in OCR sample labels exits 0 by default (descriptive trade-off) and 1 with --fail-on-ocr-disagreement.
    bad_labels = tmp_path / "bad-labels.json"
    bad_labels.write_text(
        json.dumps(
            {
                "samples": [
                    {
                        "sha256": entries[0].sha256,
                        "page": 1,
                        "expected_route_ocr": True,
                        "category": "wrong_expectation",
                        "note": "Planted mismatch.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert (
        main(
            [
                "evaluate",
                "--cache-dir",
                str(tmp_path),
                "--metadata-csv",
                str(csv_path),
                "--metadata-sha256",
                csv_sha,
                "--ocr-sample-labels",
                str(bad_labels),
                "--fail-on-ocr-disagreement",
                "--report-json",
                str(report_json),
            ]
        )
        == 1
    )

    # Out-of-range page and unopened/encrypted document labels are accounted for as unevaluated disagreements,
    # never silently dropped from ocr_sample_evaluation.
    uneval_labels = tmp_path / "uneval-labels.json"
    uneval_labels.write_text(
        json.dumps(
            {
                "samples": [
                    {
                        "sha256": entries[0].sha256,
                        "page": 1,
                        "expected_route_ocr": False,
                        "category": "valid_page",
                        "note": "Evaluates cleanly and matches.",
                    },
                    {
                        "sha256": entries[0].sha256,
                        "page": 99,
                        "expected_route_ocr": False,
                        "category": "out_of_range_page",
                        "note": "2-page PDF has no page 99.",
                    },
                    {
                        "sha256": entries[4].sha256,
                        "page": 1,
                        "expected_route_ocr": False,
                        "category": "encrypted_unopened",
                        "note": "Password-locked PDF cannot be opened.",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    assert (
        main(
            [
                "evaluate",
                "--cache-dir",
                str(tmp_path),
                "--metadata-csv",
                str(csv_path),
                "--metadata-sha256",
                csv_sha,
                "--ocr-sample-labels",
                str(uneval_labels),
                "--fail-on-ocr-disagreement",
                "--report-json",
                str(report_json),
            ]
        )
        == 1
    )
    uneval_saved = json.loads(report_json.read_text(encoding="utf-8"))["ocr_sample_evaluation"]
    assert uneval_saved["declared_samples"] == 3
    assert uneval_saved["evaluated_samples"] == 1
    assert uneval_saved["unevaluated_samples"] == 2
    assert uneval_saved["matched_samples"] == 1
    assert uneval_saved["disagreed_samples"] == 2
    assert len(uneval_saved["results"]) == 3
    reasons = [r["route_reason"] for r in uneval_saved["results"] if not r["evaluated"]]
    assert any("page_out_of_range" in r for r in reasons)
    assert any("document_not_opened" in r for r in reasons)

    # Missing cached file refuses by default and marks complete=False (exit 2) under --allow-partial,
    # while recording any label on the missing file as cache_missing_from_cache.
    missing_label = tmp_path / "missing-label.json"
    missing_label.write_text(
        json.dumps(
            {
                "samples": [
                    {
                        "sha256": entries[5].sha256,
                        "page": 1,
                        "expected_route_ocr": False,
                        "category": "missing_cache_entry",
                        "note": "Unlinked below.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    pdf_cache_path(tmp_path, entries[5].sha256).unlink()
    with pytest.raises(DotGovBenchmarkError, match="cache incomplete"):
        evaluate_dotgov_pdfs(cache_dir=tmp_path, metadata_path=csv_path, expected_metadata_sha256=csv_sha)

    assert (
        main(
            [
                "evaluate",
                "--cache-dir",
                str(tmp_path),
                "--metadata-csv",
                str(csv_path),
                "--metadata-sha256",
                csv_sha,
                "--ocr-sample-labels",
                str(missing_label),
                "--allow-partial",
                "--report-json",
                str(report_json),
            ]
        )
        == 2
    )
    partial_saved = json.loads(report_json.read_text(encoding="utf-8"))
    assert partial_saved["complete"] is False
    assert partial_saved["ocr_sample_evaluation"]["unevaluated_samples"] == 1
    assert partial_saved["ocr_sample_evaluation"]["results"][0]["route_reason"] == "cache_missing_from_cache"
