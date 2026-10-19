"""Small invented observations exercise the named Senate reader's failure boundary."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import ADAPTER_PUBLISHERS, get_adapter
from spicy_docs.sources.scorecards import new_american_conservative_2006 as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7\nInvented named Senate section\n%%EOF"


def fixture():
    members = []
    for n in range(100):
        page = 32 if n < 72 else 33
        line = n * 3 + 2
        members.append(
            {
                "member_name": "Invented Same",
                "party": "I",
                "member_label": "Invented Same (I)",
                "state": "STATE " + chr(65 + n // 52) + chr(65 + (n // 2) % 26),
                "source_path": f"PDF/page[{page}]/line[{line}]",
                "state_source_path": f"PDF/page[{page}]/line[{line - 1}]",
                "ratings": ["22%" if n == 0 else "22", "45"],
                "results": ["-", "-", "-", "-", "-", "+", "+", "?", "-", "-"],
            }
        )
    items = []
    for ordinal in reader.ITEMS:
        position = "minuses to the “yeas”" if ordinal == "22" else "pluses to the “nays”"
        text = (
            f"Invented Action. H.R. 123 on May 1, 2006 (Roll Call {ordinal}). We assign {position}. See House vote #21."
        )
        items.append(
            {
                "ordinal": ordinal,
                "title": "Invented Action.",
                "description": text,
                "description_parts": [{"text": text, "source_path": "PDF/page[31]/lines[1:3]"}],
                "date": "May 1, 2006",
                "roll": ordinal,
                "position": position,
                "references": ["House vote #21"],
                "bills": ["H.R. 123"],
            }
        )
    return {
        "source_sha256": sha256(PDF).hexdigest(),
        "title": reader.EDITION.title,
        "publication_date_text": "July 10, 2006",
        "congress_text": "109",
        "session_text": None,
        "members": members,
        "items": items,
        "contexts": [
            {
                "kind": "source-time imprint",
                "text": "A wholly owned subsidiary of The John Birch Society.",
                "source_path": "PDF/page[7]/imprint",
            },
            {
                "kind": "scope",
                "text": "Our third look at the 109th Congress",
                "source_path": "PDF/page[24]/index-context",
            },
            {
                "kind": "legend clipped in original",
                "text": "A visibly unfinished sentence",
                "source_path": "PDF/page[33]/legend",
            },
        ],
    }


def pin(monkeypatch, data):
    body = json.dumps(data, ensure_ascii=False).encode()
    monkeypatch.setattr(reader, "FACTS_SHA256", sha256(body).hexdigest())
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(PDF).hexdigest())
    return body


def context(change=None, **limits):
    calls = []

    def fetch(url):
        calls.append(url)
        record = {
            "requested_url": url,
            "resolved_url": url,
            "status_code": 200,
            "content_type": "application/pdf",
            "observed_at": "2026-10-19T00:00:00Z",
            "body": PDF,
        }
        if change:
            change(record, len(calls))
        return CapturedBodyResponse(**record)

    return ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())}, **limits), calls


def acquire(monkeypatch, *, data=None, change=None, retain=None, **limits):
    body = pin(monkeypatch, fixture() if data is None else data)
    ctx, calls = context(change, **limits)
    result = reader.ConservativeSenateReader(
        body, retain or (lambda *a, **k: {"observation_id": str(uuid4())})
    ).acquire_scorecard(reader.EDITION, ctx)
    return result, calls


def test_named_senate_scope_keeps_identity_literals_and_unknowns(monkeypatch):
    assert get_adapter("new_american_conservative_2006") is reader
    assert ADAPTER_PUBLISHERS["new_american_conservative_2006"] == "new_american"
    result, calls = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [reader.SOURCE_URL, reader.SOURCE_URL]
    rows = result.tables
    assert rows["scorecards"][0]["publisher_edition_key"] is None
    assert len(rows["scorecard_members"]) == 100
    assert len({r["publisher_member_key"] for r in rows["scorecard_members"]}) == 100
    assert all(r["publisher_member_id"] is None and r["district"] is None for r in rows["scorecard_members"])
    assert "Invented Same (I)" in rows["scorecard_members"][0]["notes_text"]
    assert len(rows["scorecard_member_ratings"]) == 200
    assert rows["scorecard_member_ratings"][0]["value_text"] == "22%"
    assert len(rows["scorecard_member_item_results"]) == 1000
    assert [r["result_text"] for r in rows["scorecard_member_item_results"][:10]] == fixture()["members"][0]["results"]
    assert all(r["action_text"] is None for r in rows["scorecard_member_item_results"])
    assert {m["period_text"] for m in rows["scorecard_metrics"]} == {"21-30", "1-30"}
    assert len(rows["scorecard_metric_items"]) == 10
    assert rows["scorecard_items"][1]["publisher_position_text"] == "minuses to the “yeas”"
    assert all(r["session_text"] is None for r in rows["scorecard_items"])
    assert len(json.loads(rows["scorecard_items"][0]["references_json"])) == 2
    assert any("clipped" in (r["disclosure_status"] or "") for r in rows["scorecard_methodologies"])


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["members"].pop(),
        lambda d: d["members"][1].update(source_path=d["members"][0]["source_path"]),
        lambda d: d["members"][0].update(party="(I)"),
        lambda d: d["members"][0]["results"].pop(),
        lambda d: d["members"][0]["results"].__setitem__(0, "Yea"),
        lambda d: d["members"][0]["ratings"].__setitem__(0, "N/A"),
        lambda d: d["members"][0].update(state="MISSING"),
        lambda d: d["items"].reverse(),
        lambda d: d["items"][0].update(roll="999"),
        lambda d: d["items"][1].update(position="nays"),
        lambda d: d["items"][0]["description_parts"].clear(),
        lambda d: d["contexts"].pop(),
        lambda d: d.update(session_text="2"),
    ],
)
def test_partial_or_reinterpreted_facts_refuse(monkeypatch, mutate):
    data = deepcopy(fixture())
    mutate(data)
    body = pin(monkeypatch, data)
    with pytest.raises(ScorecardSourceError, match="complete named Senate scope"):
        reader._facts(body)


@pytest.mark.parametrize(
    "ordinal,field,value",
    [
        (1, "status_code", 403),
        (1, "body", b"<html>Error</html>"),
        (1, "resolved_url", "https://thenewamerican.com/error.pdf"),
        (1, "content_type", "text/html"),
        (2, "body", PDF.replace(b"named", b"other")),
    ],
)
def test_original_error_and_reread_drift_refuse(monkeypatch, ordinal, field, value):
    def change(record, number):
        if ordinal == number:
            record[field] = value

    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, change=change)


def test_unknown_scope_and_unpinned_observations_refuse_before_read(monkeypatch):
    body = pin(monkeypatch, fixture())
    ctx, calls = context()
    adapter = reader.ConservativeSenateReader(body, lambda *a, **k: {"observation_id": str(uuid4())})
    with pytest.raises(ScorecardSourceError):
        adapter.acquire_scorecard(replace(reader.EDITION, chamber="both"), ctx)
    with pytest.raises(ScorecardSourceError):
        reader.ConservativeSenateReader(body + b" ", adapter.retain_observations).acquire_scorecard(reader.EDITION, ctx)
    assert calls == []


def test_private_retention_and_request_budget_refuse(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        acquire(monkeypatch, retain=lambda *a, **k: {})
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, max_requests=1)


def test_continued_action_cites_actual_roll_and_position_page(monkeypatch):
    data = fixture()
    item = data["items"][7]
    text = item["description"]
    offset = text.index("(Roll Call")
    item["description_parts"] = [
        {"text": text[:offset], "source_path": "PDF/page[31]/lines[1:3]"},
        {"text": text[offset:], "source_path": "PDF/page[33]/lines[1:3]"},
    ]
    acquired, _ = acquire(monkeypatch, data=data)
    row = next(r for r in acquired.tables["scorecard_methodologies"] if r["methodology_id"] == "print:Senate:28")
    fields = json.loads(row["disclosure_status"])
    assert fields["literal_date_source_path"].startswith("PDF/page[31]")
    assert fields["literal_roll_source_path"].startswith("PDF/page[33]")
    assert fields["literal_position_source_path"].startswith("PDF/page[33]")
    # A locator boundary that separates the Roll Call label from its numeric
    # value cannot silently fall back to the item's first page.
    item["description_parts"][0]["text"] = text[:offset] + "(Roll Call "
    item["description_parts"][1]["text"] = text[offset + len("(Roll Call ") :]
    with pytest.raises(ScorecardSourceError, match="complete named Senate scope"):
        reader._facts(pin(monkeypatch, data))
