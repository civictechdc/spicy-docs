"""Commit-pinned acquisition and strict CSV validation for US-CBO/eval-projections."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.cbo_eval_projections import (
    ALL_FILES,
    INPUT_FILES,
    OUTPUT_FILES,
    PINNED_COMMIT,
    USER_AGENT,
    CboEvalProjectionsAcquirer,
    CboEvalProjectionsError,
    CboEvalProjectionsRefused,
    CboEvalProjectionsUnavailable,
    EvalProjectionsBudget,
    parse_actual_gdp,
    parse_actuals,
    parse_baseline_changes,
    parse_baselines,
    parse_eval_bundle,
    parse_projection_errors,
    parse_summary_stats,
    raw_url,
)

FIXTURES = Path(__file__).parent / "fixtures" / "cbo_eval_projections"
PROVENANCE = json.loads((FIXTURES / "provenance.json").read_text(encoding="utf-8"))


def _fixture_files() -> dict[str, bytes]:
    return {rel_path: (FIXTURES / rel_path).read_bytes() for rel_path in ("LICENSE.md", *INPUT_FILES, *OUTPUT_FILES)}


def test_raw_url_requires_full_commit_and_allowlisted_path() -> None:
    url = raw_url(PINNED_COMMIT, "input_data/actuals.csv")
    assert url == f"https://raw.githubusercontent.com/US-CBO/eval-projections/{PINNED_COMMIT}/input_data/actuals.csv"
    for bad_commit in ("main", PINNED_COMMIT[:12], PINNED_COMMIT.upper(), ""):
        with pytest.raises(CboEvalProjectionsError, match="40-character Git commit SHA"):
            raw_url(bad_commit, "input_data/actuals.csv")
    for bad_path in ("../etc/passwd", "input_data/unknown.csv", "src/main.py"):
        with pytest.raises(CboEvalProjectionsError, match="unsupported eval-projections file path"):
            raw_url(PINNED_COMMIT, bad_path)


def test_fixture_bundle_parses_all_tables_and_pub_61916_fy2025_rows() -> None:
    files = {rel: (FIXTURES / rel).read_bytes() for rel in (*INPUT_FILES, *OUTPUT_FILES)}
    bundle = parse_eval_bundle(
        files,
        commit=PINNED_COMMIT,
        observed_at="2026-11-27T13:00:00+00:00",
    )
    assert len(bundle.actual_gdp) == PROVENANCE["fixture_row_counts"]["input_data/actual_GDP.csv"]
    assert len(bundle.actuals) == PROVENANCE["fixture_row_counts"]["input_data/actuals.csv"]
    assert len(bundle.baselines) == PROVENANCE["fixture_row_counts"]["input_data/baselines.csv"]
    assert len(bundle.baseline_changes) == PROVENANCE["fixture_row_counts"]["input_data/baseline_changes.csv"]

    # Known blank cell in input_data/baseline_changes.csv survives as None.
    blank_rows = [
        r
        for r in bundle.baseline_changes
        if r.changes_baseline_date == "2024-12-01"
        and r.subcategory == "Net Interest"
        and r.change_category == "Legislative"
        and r.projected_fiscal_year == 2024
    ]
    assert len(blank_rows) == 1 and blank_rows[0].value is None

    # Fannie Freddie and Student Loan Foregiveness (literal CBO spelling) survive in actuals.
    subcats = {r.subcategory for r in bundle.actuals}
    assert {"Fannie Freddie", "Student Loan Foregiveness"} <= subcats

    # Spot-check FY2025 June 2024 baseline figures reported in CBO pub 61916.
    by_key = {
        (r.component, r.subcategory, r.baseline_date, r.projected_fiscal_year): r for r in bundle.projection_errors
    }
    rev_2025 = by_key[("revenue", "Total", "2024-06-01", 2025)]
    assert rev_2025.value == pytest.approx(5037.628)
    assert rev_2025.actual_value == pytest.approx(5234.616)
    assert rev_2025.projection_error == pytest.approx(-334.303)
    assert rev_2025.projection_error_pct_actual == pytest.approx(-6.386)

    customs_2025 = by_key[("revenue", "Customs Duties", "2024-06-01", 2025)]
    assert customs_2025.value == pytest.approx(76.187)
    assert customs_2025.actual_value == pytest.approx(194.866)
    assert customs_2025.projection_error == pytest.approx(-118.679)

    outlay_2025 = by_key[("outlay", "Total", "2024-06-01", 2025)]
    assert outlay_2025.projection_error_pct_actual == pytest.approx(-1.719)

    deficit_2025 = by_key[("deficit", "Total", "2024-06-01", 2025)]
    assert deficit_2025.projection_error_pct_gdp == pytest.approx(0.704)

    debt_2025 = by_key[("debt", "Total", "2024-06-01", 2025)]
    # In debt_projection_errors.csv, CBO multiplies legislative_deficit_change by -1
    # before cumulating into legislative_debt_change (see src/merge.py in eval-projections).
    assert deficit_2025.legislative_deficit_change == pytest.approx(-57.668)
    assert debt_2025.legislative_deficit_change == pytest.approx(57.668)
    assert debt_2025.legislative_change == pytest.approx(57.669)
    assert debt_2025.projection_error_pct_gdp == pytest.approx(0.241)


def test_acquirer_captures_pinned_files_verifies_sha256_and_sends_explicit_ua() -> None:
    fixtures = _fixture_files()
    url_to_rel = {raw_url(PINNED_COMMIT, rel): rel for rel in fixtures}
    expected_hashes = {rel: "sha256:" + hashlib.sha256(body).hexdigest() for rel, body in fixtures.items()}
    seen_ua: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_ua.append(request.headers.get("User-Agent", ""))
        rel = url_to_rel.get(str(request.url))
        if rel is None:
            return httpx.Response(404, stream=httpx.ByteStream(b"missing"), headers={"Content-Type": "text/plain"})
        return httpx.Response(200, stream=httpx.ByteStream(fixtures[rel]), headers={"Content-Type": "text/plain"})

    with CboEvalProjectionsAcquirer(
        budget=EvalProjectionsBudget(max_requests=25, min_request_interval_seconds=0.0),
        transport=httpx.MockTransport(handler),
    ) as acquirer:
        acquired = acquirer.acquire_dataset(
            PINNED_COMMIT,
            files=tuple(fixtures),
            expected_sha256=expected_hashes,
        )

    assert len(acquired.files) == len(fixtures)
    assert all(ua == USER_AGENT for ua in seen_ua)
    for rel, receipt in acquired.receipts.items():
        assert receipt.commit == PINNED_COMMIT
        assert receipt.sha256 == expected_hashes[rel]
        assert receipt.byte_size == len(fixtures[rel])


def test_acquirer_refuses_hash_mismatch_redirect_403_and_404() -> None:
    sample = (FIXTURES / "input_data/actual_GDP.csv").read_bytes()
    url = raw_url(PINNED_COMMIT, "input_data/actual_GDP.csv")

    # Hash mismatch
    with (
        CboEvalProjectionsAcquirer(
            budget=EvalProjectionsBudget(min_request_interval_seconds=0.0),
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, stream=httpx.ByteStream(sample), headers={"Content-Type": "text/csv"})
            ),
        ) as acquirer,
        pytest.raises(CboEvalProjectionsError, match="SHA-256"),
    ):
        acquirer.acquire_file(PINNED_COMMIT, "input_data/actual_GDP.csv", expected_sha256="sha256:" + "0" * 64)

    # Redirect off pinned URL
    def redirect_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == url:
            return httpx.Response(
                302,
                stream=httpx.ByteStream(b"redirect"),
                headers={"Location": "https://example.invalid/other.csv"},
            )
        return httpx.Response(200, stream=httpx.ByteStream(sample), headers={"Content-Type": "text/csv"})

    with (
        CboEvalProjectionsAcquirer(
            budget=EvalProjectionsBudget(min_request_interval_seconds=0.0),
            transport=httpx.MockTransport(redirect_handler),
        ) as acquirer,
        pytest.raises(CboEvalProjectionsError),
    ):
        acquirer.acquire_file(PINNED_COMMIT, "input_data/actual_GDP.csv")

    # 403 refusal preserves response bytes via CboEvalProjectionsRefused
    with CboEvalProjectionsAcquirer(
        budget=EvalProjectionsBudget(min_request_interval_seconds=0.0),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(403, stream=httpx.ByteStream(b"forbidden"), headers={"Content-Type": "text/plain"})
        ),
    ) as acquirer:
        with pytest.raises(CboEvalProjectionsRefused) as exc_info:
            acquirer.acquire_file(PINNED_COMMIT, "input_data/actual_GDP.csv")
        assert exc_info.value.refused_response.response_bytes == b"forbidden"

    # 404 unavailable
    with (
        CboEvalProjectionsAcquirer(
            budget=EvalProjectionsBudget(min_request_interval_seconds=0.0),
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    404, stream=httpx.ByteStream(b"not found"), headers={"Content-Type": "text/plain"}
                )
            ),
        ) as acquirer,
        pytest.raises(CboEvalProjectionsUnavailable),
    ):
        acquirer.acquire_file(PINNED_COMMIT, "input_data/actual_GDP.csv")


def test_parsers_refuse_malformed_headers_dates_and_non_numeric_values() -> None:
    with pytest.raises(CboEvalProjectionsError, match="header"):
        parse_actual_gdp(b"year,GDP\n2025,30000\n")
    with pytest.raises(CboEvalProjectionsError, match="unsupported budget component"):
        parse_actuals(b"component,category,subcategory,fiscal_year,actual_value\nbogus,Total,Total,2025,1\n")
    with pytest.raises(CboEvalProjectionsError, match="YYYY-MM-DD"):
        parse_baselines(
            b"component,category,subcategory,baseline_date,Spring_flag,Winter_flag,projected_fiscal_year,projected_year_number,value\noutlay,Total,Total,2025/01,True,False,2025,1,100\n"
        )
    with pytest.raises(CboEvalProjectionsError, match="unsupported change_category"):
        parse_baseline_changes(
            b"component,category,subcategory,changes_baseline_date,change_category,projected_fiscal_year,value\noutlay,Total,Total,2025-01-01,Magic,2025,1\n"
        )
    with pytest.raises(CboEvalProjectionsError, match="out of 1..11"):
        parse_projection_errors(
            b"component,category,subcategory,baseline_date,Spring_flag,Winter_flag,projected_fiscal_year,projected_year_number,value,actual_value,GDP,legislative_deficit_change,adjusted_projection,projection_error,leg_change_pct_GDP,projection_error_pct_GDP\ndeficit,Total,Total,2024-06-01,True,False,2025,12,-1900,-1800,30000,0,-1900,100,0,0.3\n",
            component="deficit",
        )
    with pytest.raises(CboEvalProjectionsError, match="projection_year_range"):
        parse_summary_stats(
            b"component,category,subcategory,projected_year_number,projection_year_range,number_of_projections,average_error,average_absolute_error,RMSE,two_thirds_spread\ndebt,Total,Total,1,bad,42,0.1,0.8,1.1,1.4\n",
            component="debt",
        )
    assert len(ALL_FILES) == 19
