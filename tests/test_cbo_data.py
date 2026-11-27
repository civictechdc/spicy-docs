"""Tests for commit-pinned US-CBO/cbo-data catalog, schemas, CSV parsing, and acquisition."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.cbo_data import (
    DATASETS,
    DEFAULT_USER_AGENT,
    PINNED_COMMIT,
    CboDataAcquirer,
    CboDataBudget,
    CboDataError,
    CboDataRefused,
    CboDataUnavailable,
    catalog_url,
    distribution_url,
    parse_catalog,
    parse_dataset_schema,
    parse_distribution_csv,
    schema_url,
)

FIXTURES = Path(__file__).parent / "fixtures" / "cbo_data"


def test_commit_and_path_guards_reject_moving_branches_and_traversal():
    with pytest.raises(CboDataError, match="40-character"):
        catalog_url("main")
    with pytest.raises(CboDataError, match="40-character"):
        catalog_url(PINNED_COMMIT[:12])
    with pytest.raises(CboDataError, match="traversal"):
        schema_url(PINNED_COMMIT, "data/../secret/schema.json")
    with pytest.raises(CboDataError, match="CSV"):
        distribution_url(PINNED_COMMIT, "data/budget/trust_fund/schema.json")


def test_pinned_catalog_schemas_and_all_13_dataset_excerpts_parse_cleanly():
    catalog_bytes = (FIXTURES / "catalog.json").read_bytes()
    catalog = parse_catalog(catalog_bytes, commit=PINNED_COMMIT)
    assert catalog.commit == PINNED_COMMIT
    assert catalog.input_sha256 == "sha256:" + hashlib.sha256(catalog_bytes).hexdigest()
    by_id = catalog.by_identifier()
    assert tuple(by_id) == (
        "historical_economic",
        "economic_projections",
        "long_term_economic",
        "potential_gdp",
        "demographic",
        "historical_budget",
        "ten_year_budget",
        "long_term_budget",
        "trust_fund",
        "revenue_detail",
        "spending_detail",
        "automatic_stabilizers",
        "tax_parameters",
    )
    assert set(by_id) == set(DATASETS)

    parsed_datasets = set()
    for dataset, entry in by_id.items():
        schema_bytes = (FIXTURES / entry.schema_path).read_bytes()
        schema = parse_dataset_schema(schema_bytes, commit=PINNED_COMMIT, dataset=dataset)
        assert schema.publication_id == entry.publication_id
        for dist in entry.distributions:
            fixture_csv = FIXTURES / dist.download_url
            if not fixture_csv.exists():
                continue
            rows = parse_distribution_csv(
                fixture_csv.read_bytes(),
                commit=PINNED_COMMIT,
                dataset=dataset,
                publication_id=entry.publication_id,
                vintage=dist.vintage,
                file_type=dist.file_type,
                source_file=dist.download_url,
                schema=schema,
            )
            assert rows
            parsed_datasets.add(dataset)
            assert rows[0].source_sha256 == "sha256:" + hashlib.sha256(fixture_csv.read_bytes()).hexdigest()
            assert [r.source_row_index for r in rows] == list(range(len(rows)))

    assert parsed_datasets == set(DATASETS)


def test_schema_specific_nuances_and_duplicate_keys_are_preserved():
    cat = parse_catalog((FIXTURES / "catalog.json").read_bytes(), commit=PINNED_COMMIT).by_identifier()

    # economic_projections 2024-06 has multiple rows sharing (date, variable, estimate_type)
    ep_schema = parse_dataset_schema(
        (FIXTURES / cat["economic_projections"].schema_path).read_bytes(),
        commit=PINNED_COMMIT,
        dataset="economic_projections",
    )
    ep_dist = next(
        d for d in cat["economic_projections"].distributions if d.vintage == "2024-06" and d.file_type == "calendar"
    )
    ep_rows = parse_distribution_csv(
        (FIXTURES / ep_dist.download_url).read_bytes(),
        commit=PINNED_COMMIT,
        dataset="economic_projections",
        publication_id="51135",
        vintage=ep_dist.vintage,
        file_type=ep_dist.file_type,
        source_file=ep_dist.download_url,
        schema=ep_schema,
    )
    assert len([r for r in ep_rows if r.cells["variable"] == "government_c_gi_pct_change"]) >= 2

    # revenue_detail annual_cy_iit preserves section and variable_note metadata
    rev_schema = parse_dataset_schema(
        (FIXTURES / cat["revenue_detail"].schema_path).read_bytes(), commit=PINNED_COMMIT, dataset="revenue_detail"
    )
    rev_dist = next(d for d in cat["revenue_detail"].distributions if "annual_cy_iit_2026-02" in d.title)
    rev_rows = parse_distribution_csv(
        (FIXTURES / rev_dist.download_url).read_bytes(),
        commit=PINNED_COMMIT,
        dataset="revenue_detail",
        publication_id="51138",
        vintage=rev_dist.vintage,
        file_type=rev_dist.file_type,
        source_file=rev_dist.download_url,
        schema=rev_schema,
    )
    assert rev_rows[0].cells["section"] == "Addendum"

    # long_term_economic lfp_rates parses alongside levels/rates
    lte_schema = parse_dataset_schema(
        (FIXTURES / cat["long_term_economic"].schema_path).read_bytes(),
        commit=PINNED_COMMIT,
        dataset="long_term_economic",
    )
    lfp_dist = next(
        d for d in cat["long_term_economic"].distributions if d.file_type == "lfp_rates" and d.vintage == "2026-02"
    )
    lfp_rows = parse_distribution_csv(
        (FIXTURES / lfp_dist.download_url).read_bytes(),
        commit=PINNED_COMMIT,
        dataset="long_term_economic",
        publication_id="57054",
        vintage=lfp_dist.vintage,
        file_type=lfp_dist.file_type,
        source_file=lfp_dist.download_url,
        schema=lte_schema,
    )
    assert lfp_rows[0].cells["variable"] == "lfp_rate"
    assert lte_schema.variables["lfp_rate"].unit == "Percent"

    # demographic normalizes 2026-01 people/marital column renames while preserving raw_json
    dem_schema = parse_dataset_schema(
        (FIXTURES / cat["demographic"].schema_path).read_bytes(), commit=PINNED_COMMIT, dataset="demographic"
    )
    mig_26 = next(d for d in cat["demographic"].distributions if d.file_type == "migration" and d.vintage == "2026-01")
    mig_rows = parse_distribution_csv(
        (FIXTURES / mig_26.download_url).read_bytes(),
        commit=PINNED_COMMIT,
        dataset="demographic",
        publication_id="57059",
        vintage=mig_26.vintage,
        file_type=mig_26.file_type,
        source_file=mig_26.download_url,
        schema=dem_schema,
    )
    assert "number_of_people" in mig_rows[0].cells
    assert "people" in json.loads(mig_rows[0].raw_json)
    ss_26 = next(
        d for d in cat["demographic"].distributions if d.file_type == "ss_area_population" and d.vintage == "2026-01"
    )
    ss_rows = parse_distribution_csv(
        (FIXTURES / ss_26.download_url).read_bytes(),
        commit=PINNED_COMMIT,
        dataset="demographic",
        publication_id="57059",
        vintage=ss_26.vintage,
        file_type=ss_26.file_type,
        source_file=ss_26.download_url,
        schema=dem_schema,
    )
    assert "marital_status" in ss_rows[0].cells
    assert "marital" in json.loads(ss_rows[0].raw_json)


def test_invalid_csv_shapes_unknown_variables_and_non_numeric_values_refuse():
    cat = parse_catalog((FIXTURES / "catalog.json").read_bytes(), commit=PINNED_COMMIT).by_identifier()
    tf_schema = parse_dataset_schema(
        (FIXTURES / cat["trust_fund"].schema_path).read_bytes(), commit=PINNED_COMMIT, dataset="trust_fund"
    )

    with pytest.raises(CboDataError, match="absent from schema.json"):
        parse_distribution_csv(
            b"date,variable,value\nFY2025,made_up_series,1.0\n",
            commit=PINNED_COMMIT,
            dataset="trust_fund",
            publication_id="51136",
            vintage="2026-02",
            file_type="annual_fy",
            source_file="data/budget/trust_fund/annual_fy_2026-02.csv",
            schema=tf_schema,
        )
    with pytest.raises(CboDataError, match="non-finite"):
        parse_distribution_csv(
            b"date,variable,value\nFY2025,tf_bal_airport,nan\n",
            commit=PINNED_COMMIT,
            dataset="trust_fund",
            publication_id="51136",
            vintage="2026-02",
            file_type="annual_fy",
            source_file="data/budget/trust_fund/annual_fy_2026-02.csv",
            schema=tf_schema,
        )
    with pytest.raises(CboDataError, match="header"):
        parse_distribution_csv(
            b"date,variable\nFY2025,tf_bal_airport\n",
            commit=PINNED_COMMIT,
            dataset="trust_fund",
            publication_id="51136",
            vintage="2026-02",
            file_type="annual_fy",
            source_file="data/budget/trust_fund/annual_fy_2026-02.csv",
            schema=tf_schema,
        )


def test_acquirer_pins_user_agent_budget_and_handles_refusals_and_404s():
    cat_bytes = (FIXTURES / "catalog.json").read_bytes()
    cat = parse_catalog(cat_bytes, commit=PINNED_COMMIT).by_identifier()
    entry = cat["trust_fund"]
    schema_bytes = (FIXTURES / entry.schema_path).read_bytes()
    csv_dist = next(d for d in entry.distributions if d.vintage == "2026-02")
    csv_bytes = (FIXTURES / csv_dist.download_url).read_bytes()

    # Build a synthetic catalog limited to trust_fund's 2026-02 distribution for mock transport
    raw_cat = json.loads(cat_bytes)
    raw_cat["datasets"] = [
        {
            **next(d for d in raw_cat["datasets"] if d["identifier"] == "trust_fund"),
            "vintages": ["2026-02"],
            "distribution": [
                {
                    "@type": "dcat:Distribution",
                    "mediaType": "text/csv",
                    "format": "CSV",
                    "title": csv_dist.title,
                    "downloadURL": csv_dist.download_url,
                    "vintage": "2026-02",
                    "file_type": "annual_fy",
                }
            ],
        }
    ]
    trimmed_cat = json.dumps(raw_cat).encode("utf-8")

    seen_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("user-agent", ""))
        path = request.url.path
        if path.endswith("/catalog.json"):
            return httpx.Response(
                200, stream=httpx.ByteStream(trimmed_cat), headers={"content-type": "application/json"}
            )
        if path.endswith("/schema.json"):
            return httpx.Response(
                200, stream=httpx.ByteStream(schema_bytes), headers={"content-type": "application/json"}
            )
        if path.endswith(".csv"):
            return httpx.Response(
                200, stream=httpx.ByteStream(csv_bytes), headers={"content-type": "text/plain; charset=utf-8"}
            )
        return httpx.Response(404, stream=httpx.ByteStream(b"not found"), headers={"content-type": "text/plain"})

    budget = CboDataBudget(max_requests=5, min_request_interval_seconds=0.0)
    with CboDataAcquirer(budget=budget, transport=httpx.MockTransport(handler)) as acquirer:
        snap = acquirer.acquire_all(commit=PINNED_COMMIT, datasets=("trust_fund",))
        assert acquirer.request_count == 3

    assert all(ua == DEFAULT_USER_AGENT for ua in seen_headers)
    receipts = snap.receipts()
    assert receipts["commit"] == PINNED_COMMIT
    assert receipts["catalog"]["sha256"] == "sha256:" + hashlib.sha256(trimmed_cat).hexdigest()
    assert receipts["schemas"]["trust_fund"]["sha256"] == "sha256:" + hashlib.sha256(schema_bytes).hexdigest()
    assert (
        receipts["distributions"][csv_dist.download_url]["sha256"] == "sha256:" + hashlib.sha256(csv_bytes).hexdigest()
    )

    # 403 refusal preserves CboDataRefused
    with (
        CboDataAcquirer(
            budget=CboDataBudget(max_requests=2, min_request_interval_seconds=0.0),
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    403, stream=httpx.ByteStream(b"blocked"), headers={"content-type": "text/html"}
                )
            ),
        ) as acquirer,
        pytest.raises(CboDataRefused),
    ):
        acquirer.acquire_catalog(PINNED_COMMIT)

    # 404 raises CboDataUnavailable
    with (
        CboDataAcquirer(
            budget=CboDataBudget(max_requests=2, min_request_interval_seconds=0.0),
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    404, stream=httpx.ByteStream(b"missing"), headers={"content-type": "text/plain"}
                )
            ),
        ) as acquirer,
        pytest.raises(CboDataUnavailable),
    ):
        acquirer.acquire_catalog(PINNED_COMMIT)
