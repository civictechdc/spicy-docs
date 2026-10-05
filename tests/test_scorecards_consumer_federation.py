"""Synthetic prose and members; complete source qualification stays private."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import consumer_federation as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/consumer_federation/article.json"


def acquire(
    monkeypatch,
    *,
    change=None,
    source_change=None,
    status=200,
    resolved=None,
    media_type="application/pdf",
    callback=None,
    listing=False,
):
    data = json.loads(FIXTURE.read_bytes())
    if change:
        change(data)
    source = b"%PDF-1.7\nBounded synthetic newsletter\n%%EOF"
    data["source_sha256"] = sha256(source).hexdigest()
    body = json.dumps(data).encode()
    monkeypatch.setattr(reader, "SOURCE_SHA256", data["source_sha256"])
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(body).hexdigest())
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        current = source_change(len(calls), source) if source_change else source
        return CapturedBodyResponse(url, resolved or url, status, media_type, "2026-10-05T00:00:00Z", current)

    def retain(document, observations, *, stage):
        retained.append((document, observations, stage))
        return callback() if callback else {"observation_id": str(uuid4())}

    selected = reader.ConsumerFederationNewsletterReader(body, retain)
    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": str(uuid4())})
    if listing:
        return selected.list_scorecards(context), calls, retained
    return selected.acquire_scorecard(reader.EDITION, context), calls, retained


def test_named_cohort_retains_all_article_context_and_word_ratings_without_conversion(monkeypatch):
    result, calls, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == [
        "eight percent CFA lifetime record",
        "nine percent",
        "19 percent",
        "35 percent",
    ]
    assert [r["value_number"] for r in ratings] == [None, None, "19", "35"]
    assert all(json.loads(r["notes_text"])["source_parenthetical_text"] == "(" + r["value_text"] + ")" for r in ratings)
    assert all("pdf:page=3;observation=" in r["source_path"] for r in ratings)
    card = result.tables["scorecards"][0]
    assert card["year_text"] == "2000" and card["published_at_text"] == "November 2000"
    assert card["congress_text"] is None and card["session_text"] is None and card["timespan_text"] is None
    metric = result.tables["scorecard_metrics"][0]
    assert metric["is_primary"] is None
    assert metric["period_text"] is None and metric["value_unit_text"] == "percent"
    members = result.tables["scorecard_members"]
    assert len(members) == 4 and len({m["publisher_member_key"] for m in members}) == 4
    assert members[0]["member_name"] == "Sen. Synthetic One"
    assert all(
        m["publisher_member_id"] is None and m["district"] is None and m["identifiers_json"] == "[]" for m in members
    )
    assert all(
        json.loads(m["notes_text"])["cohort_text"] == reader.COHORT
        and m["party"] == "Republican"
        and m["chamber_text"] == "Senate"
        for m in members
    )
    method = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert method == json.loads(FIXTURE.read_bytes())["article"]["record"]
    assert [len(s["paragraphs"]) for s in method["sections"]] == [6, 6, 5]
    for name in (
        "scorecard_items",
        "scorecard_metric_items",
        "scorecard_metric_components",
        "scorecard_member_item_results",
    ):
        assert result.tables[name] == []
    snapshot = result.tables["scorecard_snapshots"][0]
    assert snapshot["evidence_policy"] == "hash_only"
    assert json.loads(snapshot["source_declared_counts_json"]) == {"members_in_reported_cohort": 4}
    assert result.tables["scorecard_publishers"][0]["scorecard_index_url"] is None


def test_listing_identifies_only_the_explicit_named_rendition(monkeypatch):
    editions, calls, retained = acquire(monkeypatch, listing=True)
    assert editions == (reader.EDITION,) and len(calls) == 1 and not retained
    assert not editions[0].is_current


def test_unstated_shared_period_does_not_inherit_one_members_lifetime_wording(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    metric = result.tables["scorecard_metrics"][0]
    assert result.tables["scorecards"][0]["timespan_text"] is None
    assert metric["period_text"] is None
    assert metric["name"] == "consumer voting records"
    assert metric["metric_id"] == "reported-record"
    assert result.tables["scorecard_member_ratings"][0]["value_text"] == "eight percent CFA lifetime record"
    assert all(r["metric_id"] == "reported-record" for r in result.tables["scorecard_member_ratings"])


@pytest.mark.parametrize("ordinal", [1, 2])
@pytest.mark.parametrize(
    "mutation", [lambda b: b + b"changed", lambda b: b"", lambda b: b"challenge", lambda b: b[:-5]]
)
def test_changed_empty_or_truncated_original_refuses_initial_and_reread(monkeypatch, ordinal, mutation):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, source_change=lambda n, b: mutation(b) if n == ordinal else b)


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_transport_failure_is_never_an_empty_cohort(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("media_type", [None, "text/html", "application/json"])
def test_success_requires_pdf_source_media(monkeypatch, media_type):
    with pytest.raises(ScorecardSourceError, match="reviewed original"):
        acquire(monkeypatch, media_type=media_type)


def test_redirect_to_a_different_original_refuses(monkeypatch):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, resolved="https://krex.k-state.edu/other-original")


def article(data):
    return data["article"]["record"]


MUTATIONS = [
    lambda d: article(d)["members"].pop(),
    lambda d: article(d)["members"].__setitem__(1, article(d)["members"][0]),
    lambda d: article(d)["members"][0].__setitem__("state_text", "Other State"),
    lambda d: article(d)["members"][0].__setitem__("source_parenthetical_text", "(8 percent)"),
    lambda d: article(d)["members"][0].__setitem__("publisher_member_id", "invented-id"),
    lambda d: article(d)["members"][0].__setitem__("chamber_text", "House"),
    lambda d: article(d)["members"][0].__setitem__("party_text", "Other"),
    lambda d: article(d)["sections"][0]["paragraphs"].pop(),
    lambda d: article(d)["sections"][1].__setitem__("heading_text", "Other context"),
    lambda d: article(d).__setitem__("all_member_ratings_disclosed", True),
    lambda d: article(d).__setitem__("uncertainties", ["unreadable source"]),
    lambda d: article(d).__setitem__("period_text", "annual"),
    lambda d: article(d).__setitem__("publication_label_text", "September 2000 • CFAnews"),
    lambda d: d.__setitem__("physical_page_count", 3),
    lambda d: d.__setitem__("source_declared_member_count", True),
    lambda d: d["article"]["evidence"].__setitem__("physical_page", 2),
    lambda d: d["article"]["evidence"].__setitem__("outcome_sha256", "private/path"),
    lambda d: d.__setitem__("edition_key", "all-members-2000"),
]


@pytest.mark.parametrize("change", MUTATIONS)
def test_missing_invented_or_unknown_qualified_source_shapes_refuse(monkeypatch, change):
    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        acquire(monkeypatch, change=change)


def test_observation_pin_and_named_metadata_must_match():
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        reader._qualified(b"{}")
    with pytest.raises(ScorecardSourceError, match="exact named"):
        reader.acquire_scorecard(replace(reader.EDITION, congress="107"), None)
    with pytest.raises(ScorecardSourceError, match="private observation retention"):
        reader.acquire_scorecard(reader.EDITION, None)


@pytest.mark.parametrize(
    "receipt", [{}, {"observation_id": "private/model/path"}, {"observation_id": str(uuid4()).upper()}]
)
def test_private_retention_requires_canonical_opaque_identity(monkeypatch, receipt):
    with pytest.raises(ScorecardSourceError, match="not retained privately"):
        acquire(monkeypatch, callback=lambda: receipt)


def test_private_retention_error_never_leaks_details(monkeypatch):
    def fail():
        raise ValueError("private-model-body-and-key")

    with pytest.raises(ScorecardSourceError) as error:
        acquire(monkeypatch, callback=fail)
    assert "private-model-body-and-key" not in str(error.value)


def test_fresh_private_observations_preserve_stable_native_note_locators(monkeypatch):
    first, _, _ = acquire(monkeypatch)
    second, _, _ = acquire(monkeypatch)
    for name in ("scorecard_members", "scorecard_member_ratings"):
        assert [r["notes_text"] for r in first.tables[name]] == [r["notes_text"] for r in second.tables[name]]
    assert all(
        json.loads(r["notes_text"])["source_path"].startswith("PDF/page[3]/article/record/")
        for name in ("scorecard_members", "scorecard_member_ratings")
        for r in first.tables[name]
    )
    assert (
        first.tables["scorecard_member_ratings"][0]["source_path"]
        != second.tables["scorecard_member_ratings"][0]["source_path"]
    )
