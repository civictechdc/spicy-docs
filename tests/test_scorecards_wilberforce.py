"""Original PDF population, source contradictions, private facts and refusal boundaries."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import wilberforce as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/wilberforce/bounded-facts.json"


def harness(monkeypatch, *, mutation=None, status=200, drift=False, empty=False, retention=True):
    data = json.loads(FIXTURE.read_bytes())
    body = b"%PDF-1.7\nsynthetic reviewed source\n%%EOF"
    data["source_sha256"] = sha256(body).hexdigest()
    monkeypatch.setattr(reader, "SOURCE_SHA256", data["source_sha256"])
    monkeypatch.setattr(
        reader, "PAGE_MEMBERS", dict(Counter(r["evidence"]["physical_pages"][0] for r in data["members"]))
    )
    monkeypatch.setattr(
        reader,
        "ITEM_ORDINALS",
        {
            c: tuple(r["record"]["ordinal"] for r in data["items"] if r["record"]["chamber_text"] == c)
            for c in ("SENATE", "HOUSE")
        },
    )
    monkeypatch.setattr(reader, "GROUP_COUNTS", dict(Counter(r["record"]["chamber_text"] for r in data["groups"])))
    monkeypatch.setattr(reader, "CONTEXT_COUNT", len(data["methodology"][-1]["record"]["context_entries"]))
    if mutation:
        mutation(data)
    asset = json.dumps(data).encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        raw = b"" if empty else body + b"changed" if drift and len(calls) == 2 else body
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", raw)

    def retain(document, selected, **kwargs):
        retained.append(selected)
        return {"observation_id": str(uuid4())} if retention else {}

    instance = reader.WilberforcePDFReader(asset, retain)
    context = ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())})
    return instance, context, calls, retained


def test_native_scores_grades_chamber_errors_and_exclusions_survive(monkeypatch):
    instance, context, calls, retained = harness(monkeypatch)
    tables = instance.acquire_scorecard(reader.EDITION, context).tables
    validate_scorecard_bundle(tables)
    assert calls == [reader.EDITION.source_url] * 2 and len(retained) == 1
    assert all(row["source_url"] == reader.EDITION.source_url for rows in tables.values() for row in rows)
    members = {row["member_name"]: row for row in tables["scorecard_members"]}
    assert members["Patrick J. Leahy"]["chamber_text"] == "HOUSE"
    assert members["Bernard Sanders"]["chamber_text"] == "HOUSE"
    assert members["Justin Amash"]["party"] == "LIBERTARIAN"
    assert "Raul M. Grijalva" in members and "Raúl M. Grijalva" not in members
    assert all(row["district"] is None and row["publisher_member_id"] is None for row in members.values())
    pelosi = members["Nancy Pelosi"]
    assert json.loads(pelosi["notes_text"])["exclusion_marker_text"] == "(2)"
    ratings = [
        row
        for row in tables["scorecard_member_ratings"]
        if row["publisher_member_key"] == pelosi["publisher_member_key"]
    ]
    assert len(ratings) == 2
    assert all(
        row["value_text"] == "N/A" and row["value_number"] is None and row["value_status_text"] == "N/A"
        for row in ratings
    )
    assert all(
        row["value_number"] is None for row in tables["scorecard_member_ratings"] if row["metric_id"].endswith(":Grade")
    )
    assert len(tables["scorecard_metrics"]) == 4 and not tables["scorecard_metric_components"]
    assert not tables["scorecard_member_item_results"]


def test_declared_item_gap_and_literal_citations_do_not_create_votes(monkeypatch):
    instance, context, *_ = harness(monkeypatch)
    tables = instance.acquire_scorecard(reader.EDITION, context).tables
    gap = next(row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "source-discrepancies")
    assert json.loads(gap["methodology_text"])[0]["undisclosed_ordinals"] == [18, 19, 20, 21]
    assert not any(
        row["item_id"] in {"SENATE:18", "SENATE:19", "SENATE:20", "SENATE:21"} for row in tables["scorecard_items"]
    )
    assert {row["bill_citation_text"] for row in tables["scorecard_items"]} >= {"H.R.141", None}
    assert all(row["roll_number_text"] is None and row["congress_text"] is None for row in tables["scorecard_items"])
    assert all(row["weight_text"] is None and row["weight_number"] is None for row in tables["scorecard_metric_items"])
    assert not any(":group:" in row["item_id"] for row in tables["scorecard_metric_items"])
    code = next(row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "action-codes")
    assert [(r["code_text"], r["points_text"]) for r in json.loads(code["methodology_text"])] == [
        (r[0], r[2]) for r in reader.ACTION_CODES
    ]
    assert "separate unqualified rendition" in tables["scorecard_snapshots"][0]["completeness_rule"]


def test_every_context_occurrence_and_native_prose_keeps_its_own_coordinates(monkeypatch):
    instance, context, *_ = harness(monkeypatch)
    tables = instance.acquire_scorecard(reader.EDITION, context).tables
    context_method = next(
        row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "notable-leaders"
    )
    facts = json.loads(context_method["methodology_text"])
    assert all(
        r["evidence"]["physical_pages"] == [8] and r["evidence"]["native_blocks"]
        for r in facts["record"]["context_entries"]
    )
    assert all("native_evidence" in json.loads(row["notes_text"]) for row in tables["scorecard_members"])
    native_method = next(
        row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "source-methodology"
    )
    assert "pdf:pages=9,10;" in native_method["source_path"]
    assert json.loads(native_method["methodology_text"])["evidence"]["physical_pages"] == [9, 10]


def test_stable_keys_and_deterministic_source_notes_with_fresh_ids(monkeypatch):
    instance, context, *_ = harness(monkeypatch)
    first = instance.acquire_scorecard(reader.EDITION, context).tables
    second = instance.acquire_scorecard(reader.EDITION, context).tables
    assert first["scorecard_members"][0]["source_path"] != second["scorecard_members"][0]["source_path"]
    for name, field in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        assert [row[field] for row in first[name]] == [row[field] for row in second[name]]
    assert [row["methodology_text"] for row in first["scorecard_methodologies"]] == [
        row["methodology_text"] for row in second["scorecard_methodologies"]
    ]


@pytest.mark.parametrize("status", [404, 403, 500])
def test_http_refusal_cannot_be_zero_snapshot(monkeypatch, status):
    instance, context, *_ = harness(monkeypatch, status=status)
    with pytest.raises(ScorecardSourceError):
        instance.acquire_scorecard(reader.EDITION, context)


@pytest.mark.parametrize("options", [{"drift": True}, {"empty": True}, {"retention": False}])
def test_incomplete_source_drift_or_missing_private_evidence_refuses(monkeypatch, options):
    instance, context, *_ = harness(monkeypatch, **options)
    with pytest.raises(ScorecardSourceError):
        instance.acquire_scorecard(reader.EDITION, context)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda f: f["members"].pop(),
        lambda f: f["members"][0]["record"].pop("grade_text"),
        lambda f: f["members"][0]["evidence"].update(source_ordinal=10),
        lambda f: f["items"].pop(),
        lambda f: f["items"][1]["record"].update(ordinal=18),
        lambda f: f["groups"].pop(),
        lambda f: f["action_codes"][0].update(points_text="9"),
        lambda f: f["methodology"][-1]["record"]["context_entries"].pop(),
        lambda f: f["methodology"][-1]["record"]["context_entries"][0]["evidence"].update(physical_pages=[9]),
        lambda f: f["metadata"]["period_evidence"]["native_blocks"][0].update(text="Absent period"),
        lambda f: f["source_discrepancies"][0].update(authored_count=37),
    ],
)
def test_missing_native_population_or_changed_methods_refuses(monkeypatch, mutation):
    instance, context, *_ = harness(monkeypatch, mutation=mutation)
    with pytest.raises(ScorecardSourceError):
        instance.acquire_scorecard(reader.EDITION, context)


def test_listing_admits_only_the_reviewed_named_pdf(monkeypatch):
    instance, context, calls, _ = harness(monkeypatch)
    assert instance.list_scorecards(context) == (reader.EDITION,)
    assert calls == [reader.EDITION.source_url]


def test_altered_asset_pin_and_unqualified_constructor_refuse(monkeypatch):
    instance, context, *_ = harness(monkeypatch)
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", "0" * 64)
    with pytest.raises(ScorecardSourceError):
        instance.acquire_scorecard(reader.EDITION, context)
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(reader.EDITION, context)
