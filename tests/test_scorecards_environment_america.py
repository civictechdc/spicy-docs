"""Synthetic grids retain original symbols, duplicated districts and incomplete refusals."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import environment_america as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/environment_america"


@pytest.fixture
def configured(monkeypatch):
    data = json.loads((FIXTURE / "synthetic.json").read_bytes())
    source = b"%PDF-1.7\nComplete fictional original\n%%EOF"
    data["source_sha256"] = sha256(source).hexdigest()
    monkeypatch.setattr(reader, "SOURCE_SHA256", data["source_sha256"])
    monkeypatch.setattr(reader, "MEMBERS", dict(Counter(r["chamber_text"] for r in data["members"])))
    monkeypatch.setattr(reader, "PAGE_MEMBERS", dict(Counter(r["page"] for r in data["members"])))
    monkeypatch.setattr(reader, "ITEMS", dict(Counter(r["chamber_text"] for r in data["items"])))
    monkeypatch.setattr(
        reader, "GLYPHS", dict(Counter(v["result_text"] for r in data["members"] for v in r["item_results"]))
    )
    monkeypatch.setattr(
        reader,
        "COHORT_COUNTS",
        {r["context_id"]: r["source_declared_counts"] for r in data["contexts"] if "source_declared_counts" in r},
    )
    monkeypatch.setattr(reader, "STATE_ROWS", 1)
    return data, source, monkeypatch


def acquire(
    configured,
    *,
    change=None,
    source_change=None,
    guide_change=None,
    status=200,
    resolved=None,
    max_requests=4,
    callback=None,
    selection=None,
    unpinned=False,
):
    data, source, monkeypatch = configured
    data = deepcopy(data)
    if change:
        change(data)
    asset = json.dumps(data).encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    if unpinned:
        asset += b" "
    guide = (FIXTURE / "index.html").read_bytes()
    calls, captures, retained = [], [], []

    def fetch(url):
        calls.append(url)
        raw = (
            source_change(len(calls), source)
            if url == reader.PDF and source_change
            else source
            if url == reader.PDF
            else guide_change(len(calls), guide)
            if guide_change
            else guide
        )
        return CapturedBodyResponse(
            url,
            resolved or url,
            status,
            "application/pdf" if url == reader.PDF else "text/html",
            "2026-10-04T00:00:00Z",
            raw,
        )

    def capture(response, *, stage):
        identity = str(uuid4())
        captures.append((identity, response, stage))
        return {"capture_id": identity}

    def retain(document, body, *, stage):
        retained.append((document, body, stage))
        return callback(document, body, stage=stage) if callback else {"observation_id": str(uuid4())}

    result = reader.EnvironmentAmericaPDFReader(asset, retain).acquire_scorecard(
        selection or reader.EDITION, ScorecardContext(fetch, capture, max_requests=max_requests)
    )
    return result, calls, captures, retained


def test_every_native_score_and_item_glyph_survives_without_inferred_actions(configured):
    result, calls, captures, retained = acquire(configured)
    validate_scorecard_bundle(result.tables)
    assert calls == [reader.INDEX, reader.PDF, reader.INDEX, reader.PDF]
    assert len(captures) == 4 and len(retained) == 1
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["N/A", "*", "100%"]
    assert [r["value_number"] for r in ratings] == [None, None, "100"]
    assert all(r["value_status_text"] is None for r in ratings)
    assert json.loads(ratings[0]["notes_text"]) == {"native_value_text": "NA"}
    rows = result.tables["scorecard_member_item_results"]
    assert [r["result_text"] for r in rows] == ["N/A", "P", "*", "-", "+", "+", "+", "A"]
    assert rows[0]["reason_text"] == "Not Yet in Office" and rows[2]["reason_text"] is None
    assert rows[3]["reason_text"] == "Anti Environment Vote"
    assert configured[0]["members"][0]["item_results"][0]["result_text"] == "NA"
    assert all(r["action_text"] is None and r["contribution_number"] is None for r in rows)
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_conflicting_periods_duplicate_native_district_and_ancillary_shapes_remain_source_facts(configured):
    result, _, captures, _ = acquire(configured)
    card = result.tables["scorecards"][0]
    assert card["year_text"] == "2009" and card["congress_text"] is None and card["session_text"] is None
    periods = json.loads(card["periods_json"])
    assert [p["period_text"] for p in periods] == [reader.PDF_PERIOD, reader.HTML_PERIOD]
    assert periods[1]["source_path"] == "capture:" + captures[0][0] + "#div.wysiwyg"
    members = result.tables["scorecard_members"]
    assert [m["district"] for m in members] == [None, "42", "42"]
    assert members[1]["publisher_member_key"] != members[2]["publisher_member_key"]
    assert all(
        m["party"] is None
        and m["publisher_member_id"] is None
        and m["identifiers_json"] == "[]"
        and m["eligibility_text"] is None
        for m in members
    )
    methods = {m["methodology_id"]: m for m in result.tables["scorecard_methodologies"]}
    state = json.loads(methods["state-averages"]["methodology_text"])
    assert state["entries"][0]["state_text"] == "Fictionalstate*" and state["entries"][0]["senate_average_text"] == "NA"
    assert len(members) == 3 and all(m["member_name"].startswith("Native") for m in members)
    cohort = json.loads(methods["environmental-champions"]["methodology_text"])
    assert cohort["entries"][0]["member_name_text"] == "Co hort Sigma"
    assert all(m["is_primary"] is None for m in result.tables["scorecard_metrics"])


def test_same_bill_distinct_rolls_and_full_continuation_keep_native_targets_and_unknown_weights(configured):
    result, _, _, _ = acquire(configured)
    items = result.tables["scorecard_items"]
    assert [i["bill_citation_text"] for i in items] == ["H.R. 9922"] * 5
    assert items[2]["publisher_position_text"] == "No" and items[3]["publisher_position_text"] == "Yes"
    assert items[2]["item_id"] != items[3]["item_id"] and items[2]["roll_number_text"] != items[3]["roll_number_text"]
    assert all(
        i["congress_text"] is None and i["session_text"] is None and i["item_date_text"] == "5/21/08" for i in items
    )
    participation = result.tables["scorecard_metric_items"]
    assert all(
        p["weight_number"] is None and p["weight_text"] is None and p["counts_toward_metric"] == "true"
        for p in participation
    )
    methods = result.tables["scorecard_methodologies"]
    assert any("Fictional continuation into the next physical page" in m["methodology_text"] for m in methods)
    assert any("291-117" in m["methodology_text"] and "191-117" in m["methodology_text"] for m in methods)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["members"].pop(),
        lambda d: d["members"].append(deepcopy(d["members"][0])),
        lambda d: d["members"][0].__setitem__("source_ordinal", 2),
        lambda d: d["members"][0].__setitem__("district_text", "1"),
        lambda d: d["members"][1].__setitem__("district_text", None),
        lambda d: d["members"][1]["item_results"].pop(),
        lambda d: d["members"][1]["item_results"][0].__setitem__("result_text", "unknown"),
        lambda d: d["members"][1].__setitem__("score_text", "A+"),
        lambda d: d["items"].pop(),
        lambda d: d["items"][0].__setitem__("publisher_item_id", "9"),
        lambda d: d["items"][0].__setitem__("publisher_position_text", "Yea"),
        lambda d: d["items"][0].__setitem__("references", []),
        lambda d: d["contexts"].pop(),
        lambda d: d["contexts"][0].__setitem__("text", ""),
        lambda d: d["legend"].pop(),
        lambda d: next(x for x in d["contexts"] if x["context_id"] == "state-averages")["entries"].pop(),
        lambda d: next(x for x in d["contexts"] if x["context_id"] == "environmental-champions")["entries"].pop(),
    ],
)
def test_incomplete_or_unqualified_native_fact_shape_refuses(configured, change):
    with pytest.raises(ScorecardSourceError):
        acquire(configured, change=change)


@pytest.mark.parametrize(
    "options",
    [
        {"source_change": lambda n, b: b.replace(b"%%EOF", b"")},
        {"source_change": lambda n, b: b + b" altered" if n == 4 else b},
        {"guide_change": lambda n, b: b.replace(b"</html>", b"")},
        {"guide_change": lambda n, b: b.replace(b"Executive Summary", b"Changed summary") if n == 3 else b},
        {"guide_change": lambda n, b: b.replace(b"Env-America-Scorecard.pdf", b"subset.pdf")},
        {"guide_change": lambda n, b: b.replace(b"April 2008", b"May 2007")},
        {"status": 404},
        {"status": 403},
        {"max_requests": 3},
        {"resolved": "https://example.org/partial.pdf"},
        {"unpinned": True},
    ],
)
def test_acquisition_boundary_and_reread_failures_refuse_whole_scope(configured, options):
    with pytest.raises(ScorecardSourceError):
        acquire(configured, **options)


def test_fresh_private_observations_preserve_source_keys_and_nested_context(configured):
    a, _, _, _ = acquire(configured)
    b, _, _, _ = acquire(configured)
    assert [m["publisher_member_key"] for m in a.tables["scorecard_members"]] == [
        m["publisher_member_key"] for m in b.tables["scorecard_members"]
    ]
    assert [m["methodology_text"] for m in a.tables["scorecard_methodologies"]] == [
        m["methodology_text"] for m in b.tables["scorecard_methodologies"]
    ]
    assert a.tables["scorecard_members"][0]["source_path"] != b.tables["scorecard_members"][0]["source_path"]


def test_qualification_and_private_retention_failures_cannot_echo_raw_data(configured):
    def callback(*args, **kwargs):
        raise ValueError("PRIVATE fixture bytes or credentials")

    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(configured, callback=callback)
    assert "PRIVATE" not in str(error.value)
    with pytest.raises(ScorecardSourceError):
        acquire(configured, callback=lambda *args, **kwargs: {"observation_id": "invalid"})
    with pytest.raises(ScorecardSourceError, match="outside"):
        acquire(configured, selection=replace(reader.EDITION, congress="111"))
    with pytest.raises(ScorecardSourceError, match="qualified"):
        reader.acquire_scorecard(reader.EDITION, None)
