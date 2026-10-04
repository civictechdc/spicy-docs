"""Synthetic checks of frozen scorecard rows and refusal boundaries; no publisher bytes."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest

from spicy_docs.schemas import TABLE_CONTRACTS
from spicy_docs.schemas.scorecard_tables import SCHEMA_VERSION, SCORECARD_OPTIONAL_REFERENCES, SCORECARD_TABLES
from spicy_docs.sources.scorecards.common import (
    Bundle,
    ScorecardContext,
    ScorecardEdition,
    ScorecardSourceError,
    SourceDocument,
    decimal_text,
    json_data,
    key,
    pdf,
    validate_scorecard_bundle,
)
from spicy_docs.transport.capture import BoundedHttpCapture
from spicy_docs.transport.captured import CapturedBodyResponse
from spicy_docs.transport.credentials import CredentialRefusedError

URL = "https://publisher.example/scorecard/2025"
HOSTS = ("publisher.example",)
NOW = "2026-10-03T12:00:00Z"


def response(body=b"synthetic source", **changes):
    return replace(CapturedBodyResponse(URL, URL, 200, "text/plain", NOW, body), **changes)


def context(*, body=None, policy="hash_only", **changes):
    captures = []

    def capture(result, *, stage):
        captures.append((result, stage))
        return {"capture_id": f"observation-{len(captures)}"}

    options = {"fetch": lambda url: body or response(), "capture": capture, "evidence_policy": policy}
    options.update(changes)
    return ScorecardContext(**options), captures


def bundle(*, metrics=True, policy="hash_only", publisher="synthetic"):
    ctx, _ = context(policy=policy)
    doc = ctx.read(URL, stage="edition", hosts=HOSTS)
    edition = ScorecardEdition(publisher, "2025", URL, "Synthetic edition", year="2025", chamber="House")
    result = Bundle(
        edition,
        ctx,
        doc,
        publisher_name="Synthetic publisher",
        parser_version="synthetic-v1",
        rendition_rule="synthetic-source-only-v1",
        homepage="https://publisher.example/",
    )
    result.add(
        "scorecard_members",
        doc,
        "/members/member-a",
        publisher_member_key="member-a",
        member_name="Example Member",
        state="NES",
        district="00",
        identifiers_json='[{"scheme":"publisher","value":"member-a"}]',
    )
    result.add(
        "scorecard_items",
        doc,
        "/items/item-a",
        item_id="item-a",
        title="Synthetic item",
        publisher_position_text="SUPPORT",
        position_basis="explicit",
        position_source_path="/items/item-a/target",
        references_json="[]",
    )
    if metrics:
        result.metric(doc, "annual", "Annual", path="/metrics/annual", unit="percent")
        result.add(
            "scorecard_metric_items",
            doc,
            "/metrics/annual/item-a",
            metric_id="annual",
            item_id="item-a",
            participation_id="participation-a",
            counts_toward_metric="true",
            weight_text="-2",
            weight_number="-2",
        )
        result.add(
            "scorecard_member_ratings",
            doc,
            "/ratings/member-a",
            metric_id="annual",
            publisher_member_key="member-a",
            value_text="94%",
            value_number="94",
        )
    result.add(
        "scorecard_member_item_results",
        doc,
        "/results/member-a/item-a",
        result_id="result-a",
        item_id="item-a",
        publisher_member_key="member-a",
        result_text="supports publisher's position",
        metric_id="annual" if metrics else None,
        participation_id="participation-a" if metrics else None,
    )
    return result


def rows(**options):
    return bundle(**options).finish("All synthetic rows read to fixture EOF", declared={"members": 1}).tables


def test_frozen_schema_registration_fields_keys_and_optional_references():
    frozen = json.loads((Path(__file__).parent / "fixtures/scorecards/schema-v1.json").read_text())
    assert frozen["version"] == SCHEMA_VERSION == "scorecards-v1"
    assert set(SCORECARD_TABLES) == {table["name"] for table in frozen["tables"]}
    for expected in frozen["tables"]:
        name = expected["name"]
        actual = SCORECARD_TABLES[name]
        assert TABLE_CONTRACTS[name] is actual
        assert actual.columns == tuple(expected["fields"])
        assert actual.identity == tuple(expected["key"])
        assert {field: actual.types.get(field, "VARCHAR") for field in actual.columns} == expected["types"]
        assert [
            {
                "child_columns": list(ref.child_columns),
                "parent_table": ref.parent_table,
                "parent_columns": list(ref.parent_columns),
                "optional": (name, ref.child_columns, ref.parent_table) in SCORECARD_OPTIONAL_REFERENCES,
            }
            for ref in actual.references
        ] == expected["references"]


@pytest.mark.parametrize("metrics", [True, False])
def test_complete_rows_keep_literal_values_and_metric_free_cells(metrics):
    tables = rows(metrics=metrics)
    before = copy.deepcopy(tables)
    validate_scorecard_bundle(tables)
    assert tables == before
    assert tables["scorecard_members"][0]["state"] == "NES"
    cell = tables["scorecard_member_item_results"][0]
    assert cell["result_text"] == "supports publisher's position"
    if metrics:
        assert tables["scorecard_member_ratings"][0]["value_text"] == "94%"
        assert tables["scorecard_metric_items"][0]["weight_number"] == "-2"
    else:
        assert cell["metric_id"] is cell["participation_id"] is None
        assert (
            tables["scorecard_metrics"] == tables["scorecard_metric_items"] == tables["scorecard_member_ratings"] == []
        )


def test_source_keys_are_reversible_and_independent_of_capture_or_row_order():
    parts = ("publisher:with/slashes", "live series", "member%one", "Éxample")
    assert tuple(unquote(part) for part in key(*parts).split(":")) == parts
    assert key("a:b", "c") != key("a", "b:c")
    assert key("literal%3A") != key("literal:")
    first, second = rows(), rows()
    assert first["scorecards"][0]["scorecard_id"] == second["scorecards"][0]["scorecard_id"]
    assert first["scorecards"][0]["snapshot_id"] != second["scorecards"][0]["snapshot_id"]


@pytest.mark.parametrize("parts", [(), ("",), ("publisher", None)])
def test_empty_source_key_refuses(parts):
    with pytest.raises(ScorecardSourceError):
        key(*parts)


@pytest.mark.parametrize(
    "literal,number",
    [
        ("94%", "94"),
        ("-.25", "-.25"),
        ("+002.50", "+002.50"),
        ("A+", None),
        ("72 points", None),
        ("1,000", None),
        ("NaN", None),
        ("1e2", None),
        (" 94%", None),
        (None, None),
    ],
)
def test_numbers_only_read_unambiguous_literal_decimals(literal, number):
    assert decimal_text(literal) == number


@pytest.mark.parametrize("value", ["1e2", "NaN", "Infinity", "94%", "1,000", " 94", ""])
def test_non_decimal_numeric_values_refuse(value):
    tables = rows()
    tables["scorecard_member_ratings"][0]["value_number"] = value
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


@pytest.mark.parametrize(
    "table,field,value",
    [
        ("scorecards", "publisher_id", "other-publisher"),
        ("scorecard_members", "snapshot_id", "missing-snapshot"),
        ("scorecard_members", "capture_id", "unselected-observation"),
        ("scorecard_members", "source_path", ""),
        ("scorecard_members", "source_url", None),
        ("scorecard_members", "publisher_member_key", ""),
        ("scorecard_member_ratings", "metric_id", "missing-metric"),
        ("scorecard_member_item_results", "metric_id", None),
        ("scorecard_member_item_results", "participation_id", None),
        ("scorecard_member_item_results", "participation_id", "missing-participation"),
        ("scorecard_snapshots", "completeness_status", "partial"),
        ("scorecard_snapshots", "completeness_rule", None),
        ("scorecard_snapshots", "parser_version", ""),
        ("scorecard_snapshots", "identity_rule_version", None),
        ("scorecard_snapshots", "rendition_selection_rule", ""),
        ("scorecard_snapshots", "evidence_policy", "default"),
    ],
)
def test_malformed_relationships_and_snapshot_facts_refuse(table, field, value):
    tables = rows()
    tables[table][0][field] = value
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


@pytest.mark.parametrize("mutation", ["missing_table", "extra_column", "missing_column", "integer", "duplicate"])
def test_physical_row_shape_and_unique_keys(mutation):
    tables = rows()
    row = tables["scorecard_members"][0]
    if mutation == "missing_table":
        del tables["scorecard_items"]
    elif mutation == "extra_column":
        row["unexpected"] = "value"
    elif mutation == "missing_column":
        del row["state"]
    elif mutation == "integer":
        row["district"] = 0
    else:
        tables["scorecard_members"].append(dict(row))
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


@pytest.mark.parametrize("empty", ["members", "rule"])
def test_empty_edition_or_missing_completeness_witness_refuses(empty):
    source = bundle()
    if empty == "members":
        source.tables["scorecard_members"].clear()
    with pytest.raises(ScorecardSourceError):
        source.finish("" if empty == "rule" else "synthetic witness")


def test_component_cycles_refuse_but_multiple_metric_paths_are_valid():
    source = bundle()
    source.metric(source.primary, "lifetime", "Lifetime", path="/metrics/lifetime")
    source.add(
        "scorecard_metric_components",
        source.primary,
        "/metrics/lifetime/annual",
        parent_metric_id="lifetime",
        component_metric_id="annual",
    )
    tables = source.finish("synthetic witness").tables
    reverse = dict(tables["scorecard_metric_components"][0], parent_metric_id="annual", component_metric_id="lifetime")
    tables["scorecard_metric_components"].append(reverse)
    with pytest.raises(ScorecardSourceError, match="cycle"):
        validate_scorecard_bundle(tables)


def test_cross_edition_reference_cannot_borrow_another_selected_snapshot():
    first, second = rows(publisher="publisher-a"), rows(publisher="publisher-b")
    combined = {name: first[name] + second[name] for name in SCORECARD_TABLES}
    validate_scorecard_bundle(combined)
    # Both editions have this member and metric; identity existence alone is insufficient.
    combined["scorecard_member_ratings"][0]["scorecard_id"] = second["scorecards"][0]["scorecard_id"]
    combined["scorecard_member_ratings"].pop()
    with pytest.raises(ScorecardSourceError, match="snapshot"):
        validate_scorecard_bundle(combined)


def test_distinct_primary_groups_and_corroboration_preserve_literal_renditions():
    source = bundle()
    alternate = SourceDocument("alternate-observation", response(b"alternate synthetic display"))
    source.use(alternate, role="corroboration")
    parsed = source.finish("synthetic source table reached EOF").tables
    assert parsed["scorecard_member_ratings"][0]["value_text"] == "94%"
    assert json.loads(parsed["scorecard_snapshots"][0]["capture_roles_json"])[1] == {
        "capture_id": "alternate-observation",
        "role": "corroboration",
        "field_groups": [],
    }


def test_source_fact_from_unselected_capture_refuses():
    source = bundle()
    alternate = SourceDocument("unselected-observation", response(b"unselected synthetic row"))
    source.add("scorecard_members", alternate, "/members/member-b", publisher_member_key="member-b")
    with pytest.raises(ScorecardSourceError, match="snapshot"):
        source.finish("synthetic table witness")


@pytest.mark.parametrize("field", ["position_basis", "position_source_path"])
def test_source_target_requires_basis_and_locator(field):
    tables = rows()
    tables["scorecard_items"][0][field] = None
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


@pytest.mark.parametrize(
    "table,field,value",
    [
        ("scorecard_members", "identifiers_json", "{}"),
        ("scorecard_members", "identifiers_json", '[{"scheme":"publisher"}]'),
        ("scorecard_members", "identifiers_json", '[{"scheme":"publisher","value":23}]'),
        ("scorecard_publishers", "aliases_json", "{}"),
        ("scorecard_publishers", "aliases_json", "[2]"),
        ("scorecard_metrics", "is_primary", "yes"),
        ("scorecard_metric_items", "counts_toward_metric", "1"),
        ("scorecard_member_item_results", "counts_toward_metric", "True"),
        ("scorecard_snapshots", "source_declared_counts_json", "[]"),
        ("scorecard_snapshots", "parsed_counts_json", '{"scorecard_members":NaN}'),
        ("scorecards", "periods_json", "{bad"),
    ],
)
def test_json_shapes_and_boolean_text_refuse_malformed_values(table, field, value):
    tables = rows()
    tables[table][0][field] = value
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


@pytest.mark.parametrize("field", ["periods_json", "references_json"])
@pytest.mark.parametrize(
    "mutation",
    [
        "not_array",
        "duplicate",
        "missing_kind",
        "nontext_context",
        "extra_field",
        "empty_locator",
        "unhashable_identity",
    ],
)
def test_occurrences_require_ordered_literal_contexts(field, mutation):
    tables = rows()
    table = "scorecards" if field == "periods_json" else "scorecard_items"
    text_field = "period_text" if field == "periods_json" else "citation_text"
    occurrence = {
        "occurrence_id": "one",
        text_field: "2019–2023" if field == "periods_json" else "S. 1",
        "kind": "explicit" if field == "periods_json" else "bill",
        "source_path": "/source/1",
    }
    value = [occurrence]
    if mutation == "not_array":
        value = occurrence
    elif mutation == "duplicate":
        value.append(dict(occurrence))
    elif mutation == "missing_kind":
        del occurrence["kind"]
    elif mutation == "nontext_context":
        occurrence["congress_text"] = 118
    elif mutation == "extra_field":
        occurrence["derived_bioguide_id"] = "X000001"
    elif mutation == "empty_locator":
        occurrence["source_path"] = ""
    else:
        occurrence["occurrence_id"] = ["one"]
    tables[table][0][field] = json.dumps(value)
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


def test_repeated_citations_remain_separate_ordered_occurrences():
    tables = rows()
    references = [
        {
            "occurrence_id": occurrence,
            "citation_text": "S. 1",
            "kind": "bill",
            "source_path": f"/items/item-a/{occurrence}",
        }
        for occurrence in ("introduced", "cosponsored")
    ]
    tables["scorecard_items"][0]["references_json"] = json.dumps(references)
    validate_scorecard_bundle(tables)
    assert json.loads(tables["scorecard_items"][0]["references_json"]) == references


def test_relative_period_keeps_literal_rule_without_invented_endpoints():
    tables = rows()
    period = [
        {
            "occurrence_id": "rolling",
            "period_text": "current and preceding six sessions",
            "kind": "relative",
            "source_path": "/methodology/rolling",
            "year_text": None,
            "congress_text": None,
            "session_text": None,
            "chamber_text": None,
        }
    ]
    tables["scorecards"][0]["periods_json"] = json.dumps(period)
    validate_scorecard_bundle(tables)
    assert json.loads(tables["scorecards"][0]["periods_json"]) == period


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_capture",
        "duplicate_capture",
        "missing_role",
        "duplicate_role",
        "unknown_role",
        "no_groups",
        "duplicate_group",
        "unknown_capture",
        "no_primary",
    ],
)
def test_snapshot_capture_attribution_refuses_invalid_selection(mutation):
    tables = rows()
    snapshot = tables["scorecard_snapshots"][0]
    ids = json.loads(snapshot["capture_ids_json"])
    roles = json.loads(snapshot["capture_roles_json"])
    if mutation == "missing_capture":
        ids.clear()
    elif mutation == "duplicate_capture":
        ids.append(ids[0])
    elif mutation == "missing_role":
        roles.clear()
    elif mutation == "duplicate_role":
        roles.append(copy.deepcopy(roles[0]))
    elif mutation == "unknown_role":
        ids.append("corroboration")
        roles.append({"capture_id": "corroboration", "role": "bogus", "field_groups": []})
    elif mutation == "no_groups":
        roles[0]["field_groups"] = []
    elif mutation == "duplicate_group":
        roles[0]["field_groups"] *= 2
    elif mutation == "unknown_capture":
        roles[0]["capture_id"] = "unselected"
    else:
        roles[0]["role"] = "corroboration"
    snapshot["capture_ids_json"], snapshot["capture_roles_json"] = json.dumps(ids), json.dumps(roles)
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


def test_metadata_only_uses_opaque_observations_without_computing_body_digest(monkeypatch):
    def forbidden_digest(self):
        raise AssertionError("metadata-only reader hashed source bytes")

    monkeypatch.setattr(CapturedBodyResponse, "sha256", property(forbidden_digest))
    tables = rows(policy="metadata_only")
    snapshot = tables["scorecard_snapshots"][0]
    assert snapshot["methodology_digest"] is None
    assert json.loads(snapshot["capture_ids_json"]) == ["observation-1"]
    snapshot["methodology_digest"] = "sha256:" + "1" * 64
    with pytest.raises(ScorecardSourceError):
        validate_scorecard_bundle(tables)


@pytest.mark.parametrize("status", [204, 301, 401, 403, 404, 410, 429, 500])
def test_http_failure_retains_callback_observation_but_never_returns_empty_source(status):
    ctx, captures = context(body=response(status_code=status))
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        ctx.read(URL, stage="edition", hosts=HOSTS)
    assert [(value.status_code, stage) for value, stage in captures] == [(status, "edition")]


@pytest.mark.parametrize("body,limit", [(b"", 100), (b"12345", 4)])
def test_empty_or_oversized_success_response_refuses(body, limit):
    ctx, _ = context(body=response(body), max_bytes=limit)
    with pytest.raises(ScorecardSourceError):
        ctx.read(URL, stage="edition", hosts=HOSTS)


@pytest.mark.parametrize(
    "url",
    [
        "http://publisher.example/data",
        "https://elsewhere.example/data",
        "https://user:secret@publisher.example/data",
        "https://publisher.example:443/data",
    ],
)
def test_nonpublisher_or_credential_url_refuses_before_fetch(url):
    calls = []
    ctx, _ = context(fetch=lambda url: calls.append(url))
    with pytest.raises(ScorecardSourceError):
        ctx.read(url, stage="edition", hosts=HOSTS)
    assert calls == []


def test_crosspublisher_final_url_refuses_and_budget_bounds_reads():
    ctx, _ = context(body=response(resolved_url="https://elsewhere.example/data"))
    with pytest.raises(ScorecardSourceError):
        ctx.read(URL, stage="edition", hosts=HOSTS)
    ctx, captures = context(max_requests=1)
    ctx.read(URL, stage="edition", hosts=HOSTS)
    with pytest.raises(ScorecardSourceError, match="budget"):
        ctx.read(URL, stage="edition", hosts=HOSTS)
    assert len(captures) == 1


def test_graphql_post_preserves_request_bytes_and_shares_get_budget():
    body = b'{"query":"{ ratings { member_id score } }"}'
    calls = []

    def request(url, *, method, content):
        calls.append((url, method, content))
        return response(b'{"data":{"ratings":[]}}', method=method, request_body=content)

    ctx, captures = context(fetch_request=request, max_requests=2)
    ctx.read(URL, stage="listing", hosts=HOSTS)
    result = ctx.read_request(URL, method="POST", content=body, stage="ratings", hosts=HOSTS)
    assert calls == [(URL, "POST", body)]
    assert captures[-1][0].request_body == body
    assert result.response.method == "POST"
    with pytest.raises(ScorecardSourceError, match="budget"):
        ctx.read(URL, stage="repeat", hosts=HOSTS)


@pytest.mark.parametrize(
    "change", [{"method": "GET"}, {"request_body": b"different"}, {"requested_url": URL + "/other"}]
)
def test_request_capture_mismatch_retains_failure_evidence(change):
    body = b'{"query":"{ ratings { score } }"}'
    ctx, captures = context(
        fetch_request=lambda url, **kw: replace(response(method="POST", request_body=body), **change)
    )
    with pytest.raises(ScorecardSourceError, match="selected request"):
        ctx.read_request(URL, method="POST", content=body, stage="ratings", hosts=HOSTS)
    assert len(captures) == 1


def test_http_requires_explicit_publisher_request_opt_in():
    url = "http://publisher.example/graphql"
    body = b'{"query":"{ ratings { score } }"}'
    calls = []

    def request(target, *, method, content):
        calls.append(target)
        return response(requested_url=target, resolved_url=target, method=method, request_body=content)

    ctx, _ = context(fetch_request=request)
    with pytest.raises(ScorecardSourceError):
        ctx.read_request(url, method="POST", content=body, stage="ratings", hosts=HOSTS)
    assert calls == []
    ctx.read_request(url, method="POST", content=body, stage="ratings", hosts=HOSTS, allow_http=True)
    assert calls == [url]


def test_normal_app_headers_use_request_capture_without_entering_evidence():
    calls = []

    def request(url, *, method, content, request_headers):
        calls.append((method, content, request_headers))
        return response()

    ctx, captures = context(fetch_request=request)
    ctx.read_request(
        URL,
        method="GET",
        content=None,
        request_headers={"X-API-Key": "synthetic-app-key"},
        stage="ratings",
        hosts=HOSTS,
    )
    assert calls == [("GET", None, {"X-API-Key": "synthetic-app-key"})]
    assert "synthetic-app-key" not in repr(captures)


@pytest.mark.parametrize("headers", [{"Invalid Name": "value"}, {"X-Key": "x\ny"}, {"X-Key": 1}])
def test_invalid_app_headers_refuse_before_acquisition(headers):
    ctx, captures = context()
    with pytest.raises(ScorecardSourceError, match="single-line"):
        ctx.read_request(URL, method="GET", content=None, request_headers=headers, stage="ratings", hosts=HOSTS)
    assert captures == []


@pytest.mark.parametrize("receipt", [{}, {"capture_id": ""}, {"capture_id": 12}])
def test_evidence_callback_must_issue_nonempty_opaque_identity(receipt):
    ctx, _ = context(capture=lambda value, *, stage: receipt)
    with pytest.raises(ScorecardSourceError):
        ctx.read(URL, stage="edition", hosts=HOSTS)


def test_evidence_callback_cannot_reuse_observation_identity():
    ctx, _ = context(capture=lambda value, *, stage: {"capture_id": "one"})
    ctx.read(URL, stage="edition", hosts=HOSTS)
    with pytest.raises(ScorecardSourceError):
        ctx.read(URL, stage="another-page", hosts=HOSTS)


@pytest.mark.parametrize("payload", [b"{", b"\xff", b'{"rating":NaN}'])
def test_malformed_json_refuses(payload):
    with pytest.raises(ScorecardSourceError):
        json_data(SourceDocument("opaque", response(payload)))


@pytest.mark.parametrize("payload", [b"error page", b"%PDF-1.7\ntruncated"])
def test_missing_pdf_eof_never_becomes_empty_edition(payload):
    with pytest.raises(ScorecardSourceError):
        pdf(SourceDocument("opaque", response(payload)))


@pytest.mark.parametrize("mode", ["complete", "short_read", "dropped", "oversized"])
def test_bounded_http_stream_reaches_eof_before_callback_or_refuses(mode):
    class Stream(httpx.SyncByteStream):
        def __iter__(self):
            yield b"abc"
            if mode == "dropped":
                raise httpx.ReadError("source connection closed")
            yield b"def"

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={"content-type": "text/plain", "content-length": "7" if mode == "short_read" else "6"},
            stream=Stream(),
        )
    )
    client = BoundedHttpCapture(
        max_requests=1,
        timeout_seconds=1,
        min_request_interval_seconds=0,
        user_agent="synthetic-tests",
        error_type=ScorecardSourceError,
        transport=transport,
        clock=lambda: datetime(2026, 10, 3, tzinfo=UTC),
    )
    ctx, captures = context(
        fetch=lambda url: client.capture(url, max_bytes=5 if mode == "oversized" else 8, max_attempts=1)
    )
    try:
        if mode == "complete":
            assert ctx.read(URL, stage="edition", hosts=HOSTS).body == b"abcdef"
            assert len(captures) == 1
        else:
            with pytest.raises(ScorecardSourceError):
                ctx.read(URL, stage="edition", hosts=HOSTS)
            assert captures == []
    finally:
        client.close()


@pytest.mark.parametrize("payload", [b'{"rating":94,"rating":0}', b'{"rows":[{"id":1,"id":2}]}'])
def test_duplicate_json_fields_refuse_instead_of_selecting_last_value(payload):
    with pytest.raises(ScorecardSourceError):
        json_data(SourceDocument("opaque", response(payload)))


def test_transport_credential_refusal_preserves_abort_type_and_original_capture():
    error = CredentialRefusedError("source denied access")

    def fetch(_):
        raise error

    ctx, captures = context(fetch=fetch)
    with pytest.raises(CredentialRefusedError) as caught:
        ctx.read(URL, stage="edition", hosts=HOSTS)
    assert caught.value is error
    assert captures == []
