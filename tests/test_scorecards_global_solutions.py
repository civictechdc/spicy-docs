"""Synthetic mixed-period grades, source graphical marks and full snapshot refusal."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import global_solutions as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/global_solutions"


@pytest.fixture
def configured(monkeypatch):
    data = json.loads((FIXTURE / "synthetic.json").read_bytes())
    source = b"%PDF-1.7\nEntire fictional source\n%%EOF"
    data["source_sha256"] = sha256(source).hexdigest()
    monkeypatch.setattr(reader, "SOURCE_SHA256", data["source_sha256"])
    monkeypatch.setattr(reader, "MEMBERS", dict(Counter(r["chamber_text"] for r in data["members"])))
    monkeypatch.setattr(reader, "PAGE_MEMBERS", dict(Counter(r["page"] for r in data["members"])))
    monkeypatch.setattr(reader, "ITEMS", dict(Counter(r["chamber_text"] for r in data["items"])))
    monkeypatch.setattr(reader, "MARKERS", 1)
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
        if url == reader.PDF:
            raw = source_change(len(calls), source) if source_change else source
        else:
            raw = guide_change(len(calls), guide) if guide_change else guide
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

    result = reader.GlobalSolutionsPDFReader(asset, retain).acquire_scorecard(
        selection or reader.EDITION, ScorecardContext(fetch, capture, max_requests=max_requests)
    )
    return result, calls, captures, retained


def test_literal_grades_markers_footnotes_and_unknowns_survive(configured):
    result, calls, captures, retained = acquire(configured)
    validate_scorecard_bundle(result.tables)
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["I", "D-", "S"]
    assert all(r["value_number"] is None and r["value_status_text"] is None for r in ratings)
    members = result.tables["scorecard_members"]
    assert members[1]["member_name"] == "Native Alpha*" and members[1]["district"] == "01"
    assert members[0]["district"] is None and members[0]["party"] == "I"
    assert all(
        m["publisher_member_id"] is None and m["identifiers_json"] == "[]" and m["eligibility_text"] is None
        for m in members
    )
    notes = [json.loads(m["notes_text"]) for m in members]
    assert [n["extra_credit_marker"]["present"] for n in notes] == [False, True, False]
    assert "double extra credit" in notes[1]["literal_asterisk_footnotes"][0]
    assert not notes[0]["literal_asterisk_footnotes"] and notes[0]["footnote_source_path"] is None
    assert all(m["is_primary"] is None and m["value_unit_text"] is None for m in result.tables["scorecard_metrics"])
    assert not result.tables["scorecard_member_item_results"] and not result.tables["scorecard_metric_components"]
    assert calls == [reader.INDEX, reader.PDF, reader.INDEX, reader.PDF]
    assert len(captures) == 4 and len(retained) == 1
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_mixed_period_weights_preferred_position_and_repeated_bill_occurrences(configured):
    result, _, _, _ = acquire(configured)
    card = result.tables["scorecards"][0]
    assert card["year_text"] == "2010" and card["congress_text"] is None and card["session_text"] is None
    assert card["timespan_text"] == reader.PERIOD
    periods = json.loads(card["periods_json"])
    assert len(periods) == 3 and periods[1]["chamber_text"] == "Senate"
    items = result.tables["scorecard_items"]
    assert items[0]["amendment_citation_text"] == "S.A. 99425"
    assert items[1]["bill_citation_text"] == "H.Res. 9906"
    assert items[2]["bill_citation_text"] is None
    assert [r["bill_citation_text"] for r in json.loads(items[2]["references_json"]) if r["kind"] == "bill"] == [
        "H.R. 9901",
        "H.Res. 9902",
    ]
    assert all(i["session_text"] is None and i["item_date_text"] is None for i in items)
    participation = result.tables["scorecard_metric_items"]
    assert [r["weight_number"] for r in participation] == ["3", "1", "2"]
    assert [r["weight_text"] for r in participation] == ["W=3", "W=1", "W=2"]
    assert [r["publisher_position_text"] for r in participation] == ["FOR", "AGAINST", "FOR"]
    assert all(r["position_basis"] == "explicit" and r["counts_toward_metric"] == "true" for r in participation)
    methods = {m["methodology_id"]: m for m in result.tables["scorecard_methodologies"]}
    linked = json.loads(methods["native-complete-grading-methodology"]["methodology_text"])
    assert any("Fictional continuation" in row["text"] for row in linked)
    assert "Each of the 3 votes" in methods["weighted-methodology-left"]["methodology_text"]
    assert "Each of the 2 votes" in methods["original-html-context"]["methodology_text"]
    assert methods["historical-2008-kennedy-memorial-context"]["methodology_text"].startswith("Fictional")


def test_original_selection_grade_legend_and_insufficient_context_survive(configured):
    result, _, _, _ = acquire(configured)
    method = next(m for m in result.tables["scorecard_methodologies"] if m["methodology_id"] == "original-html-context")
    original = json.loads(method["methodology_text"])["selection_and_legend_context"]
    assert original["source_path"] == "#block-custom-1"
    assert "Speaker of the House" in original["text"]
    assert "Not a Member of Congress at time of vote" in original["html"]
    assert "2009 grade explanation: I" in original["text"]
    assert "original selection and issue labels" in original["text"]


@pytest.mark.parametrize(
    "old,new",
    [
        (b"Speaker of the House", b"Changed source Speaker definition"),
        (b"2009 grade explanation: I", b"2009 changed I explanation"),
        (b"original selection and issue labels", b"changed issue labels"),
    ],
)
def test_selection_and_grade_context_reread_drift_refuses(configured, old, new):
    with pytest.raises(ScorecardSourceError, match="guide"):
        acquire(configured, guide_change=lambda n, body: body.replace(old, new) if n == 3 else body)


@pytest.mark.parametrize(
    "old,new",
    [
        (b'id="block-custom-1"', b'id="lost-selection-context"'),
        (b'id="insufficient"', b'id="lost-grade-context"'),
        (b'cellpadding="0"', b'cellpadding="1"'),
        (b"<td>N</td>", b"<td>Unknown</td>"),
    ],
)
def test_missing_or_changed_original_legend_shape_refuses(configured, old, new):
    with pytest.raises(ScorecardSourceError, match="guide"):
        acquire(configured, guide_change=lambda n, body: body.replace(old, new))


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["members"].pop(),
        lambda d: d["members"].append(deepcopy(d["members"][0])),
        lambda d: d["members"][0].__setitem__("grade_text", "94%"),
        lambda d: d["members"][0].__setitem__("party_text", "Unknown"),
        lambda d: d["members"][1].__setitem__("district_text", "1"),
        lambda d: d["members"][1].__setitem__("extra_credit_marker_present", "true"),
        lambda d: d["members"][1].__setitem__("extra_credit_marker_present", False),
        lambda d: d["items"].pop(),
        lambda d: d["items"][0].__setitem__("publisher_item_id", "9."),
        lambda d: d["items"][0].__setitem__("weight_text", "-1"),
        lambda d: d["items"][0].__setitem__("publisher_position_text", "Yea"),
        lambda d: d["items"][0].__setitem__("references", []),
        lambda d: d["contexts"].pop(),
        lambda d: d["contexts"][0].__setitem__("context_id", "unreviewed-new-context"),
        lambda d: d["contexts"][0].__setitem__("text", ""),
        lambda d: d.__setitem__("legend_native_text", ""),
    ],
)
def test_incomplete_or_changed_reviewed_fact_shape_refuses(configured, change):
    with pytest.raises(ScorecardSourceError):
        acquire(configured, change=change)


@pytest.mark.parametrize(
    "options",
    [
        {"source_change": lambda n, body: body.replace(b"%%EOF", b"")},
        {"source_change": lambda n, body: body + b" altered" if n == 4 else body},
        {"guide_change": lambda n, body: body.replace(b"</html>", b"")},
        {"guide_change": lambda n, body: body.replace(b"Each of the 2", b"Changed source prose") if n == 3 else body},
        {"guide_change": lambda n, body: body.replace(b"reportcard_2010.pdf", b"filtered.pdf")},
        {"status": 404},
        {"status": 403},
        {"max_requests": 3},
        {"resolved": "https://web.archive.org/web/2010id_/http://example.org/"},
        {"unpinned": True},
    ],
)
def test_acquisition_custody_completeness_and_stable_reread_refusals(configured, options):
    with pytest.raises(ScorecardSourceError):
        acquire(configured, **options)


def test_private_retention_receipt_is_required_and_scrubs_callback_errors(configured):
    def callback(*args, **kwargs):
        raise ValueError("PRIVATE fixture output bytes or credentials")

    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        acquire(configured, callback=callback)
    assert "PRIVATE" not in str(error.value)
    with pytest.raises(ScorecardSourceError):
        acquire(configured, callback=lambda *args, **kwargs: {"observation_id": "not-an-opaque-id"})


def test_selection_and_required_reviewed_input_refuse_before_fetch(configured):
    with pytest.raises(ScorecardSourceError, match="outside"):
        acquire(configured, selection=replace(reader.EDITION, congress="111"))
    with pytest.raises(ScorecardSourceError, match="qualified"):
        reader.acquire_scorecard(reader.EDITION, ScorecardContext(lambda u: None, lambda r, stage: {}))
    assert reader.list_scorecards(None) == (reader.EDITION,)


def test_fresh_private_observations_keep_nested_source_notes_and_keys_stable(configured):
    first, _, _, _ = acquire(configured)
    second, _, _, _ = acquire(configured)
    for table, identity in [("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")]:
        assert [r[identity] for r in first.tables[table]] == [r[identity] for r in second.tables[table]]
    assert [r["notes_text"] for r in first.tables["scorecard_members"]] == [
        r["notes_text"] for r in second.tables["scorecard_members"]
    ]
    assert [r["methodology_text"] for r in first.tables["scorecard_methodologies"]] == [
        r["methodology_text"] for r in second.tables["scorecard_methodologies"]
    ]
    assert first.tables["scorecard_members"][0]["source_path"] != second.tables["scorecard_members"][0]["source_path"]
    assert ";observation=" in first.tables["scorecard_members"][0]["source_path"]
