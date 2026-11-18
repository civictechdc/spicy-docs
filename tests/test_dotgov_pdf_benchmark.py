"""Offline unit tests for the LoC Labs dot-gov external-cache PDF benchmark and manifest reader."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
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
    _StrictOriginRedirectHandler,
    contained_cache_path,
    download_dotgov_pdfs,
    evaluate_dotgov_pdfs,
    main,
    pdf_cache_path,
    read_dotgov_metadata_csv,
    read_dotgov_package_manifest,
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


def test_latin1_metadata_and_manifest_readers_verify_pins_and_reject_faults(tmp_path: Path) -> None:
    pdf_a = _make_pdf_two_pages_prose_and_scan()
    csv_path, csv_sha, manifest_path, manifest_sha = _write_synthetic_corpus(
        tmp_path,
        [("www.energy.gov/report.pdf", pdf_a, "2", 999999)],
        populate_cache=False,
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
    assert entry.producer == "Acrobat® Distiller"
    assert entry.original_host == "www.energy.gov"
    assert entry.tika_pages == 2
    assert entry.declared_file_size == 999999
    assert entry.object_byte_size == len(pdf_a)

    with pytest.raises(DotGovBenchmarkError, match="sha256 mismatch"):
        read_dotgov_metadata_csv(csv_path, expected_sha256="0" * 64)


def test_cache_containment_and_redirect_origin_guards(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4")

    valid_sha = "a" * 64
    pdfs = cache / "pdfs"
    pdfs.mkdir()
    link = pdfs / f"{valid_sha}.pdf"
    link.symlink_to(outside)

    with pytest.raises(DotGovBenchmarkError, match="symlink"):
        pdf_cache_path(cache, valid_sha)

    for bad_parts in (("../outside",), ("a/b",), ("",)):
        with pytest.raises(DotGovBenchmarkError):
            contained_cache_path(cache, *bad_parts)

    with pytest.raises(DotGovBenchmarkError, match="64 lowercase hex"):
        pdf_cache_path(cache, "../escape")

    handler = _StrictOriginRedirectHandler()
    req = urllib.request.Request("https://data.labs.loc.gov/dot-gov/pdf_data/data/A.pdf")
    headers = Message()
    with pytest.raises(DotGovDownloadBlockedError, match="outside allowed origin"):
        handler.redirect_request(req, None, 302, "Found", headers, "https://webarchive.loc.gov/all/2012/http://x.gov")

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

    # Missing cached file refuses by default and marks complete=False (exit 2) under --allow-partial.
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
                "--allow-partial",
                "--report-json",
                str(report_json),
            ]
        )
        == 2
    )
    assert json.loads(report_json.read_text(encoding="utf-8"))["complete"] is False
