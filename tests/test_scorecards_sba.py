"""Literal complete SBA grade catalog, distinct from profile API term/item data."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import sba as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/sba"


def context(monkeypatch, *, mutation=None, repeat=None, asset_change=False, status=200):
    first = (FIXTURE / "catalog.html").read_bytes()
    asset = (FIXTURE / "catalog-client.js").read_bytes()
    monkeypatch.setattr(reader, "JAVASCRIPT_SHA256", sha256(asset).hexdigest())
    if mutation:
        html = BeautifulSoup(first, "html.parser")
        mutation(html)
        first = str(html).encode()
    second = first
    if repeat:
        second = repeat(first)
    pending = {reader.INDEX: [first, second], reader.JAVASCRIPT: [asset + (b"changed" if asset_change else b"")]}
    captures = []

    def fetch(url):
        return CapturedBodyResponse(
            url,
            url,
            status,
            "text/html" if url == reader.INDEX else "application/javascript",
            "2026-10-04T00:00:00Z",
            pending[url].pop(0),
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "sba-fixture-" + str(len(captures))}

    return ScorecardContext(fetch, capture), captures


def acquire(monkeypatch, **options):
    ctx, captures = context(monkeypatch, **options)
    return reader.acquire_scorecard(reader.edition(), ctx), captures


def test_full_catalog_retains_current_and_former_grades_and_exact_member_context(monkeypatch):
    result, captures = acquire(monkeypatch)
    tables = result.tables
    assert len(captures) == 3
    assert len(tables["scorecard_members"]) == len(tables["scorecard_member_ratings"]) == 4
    members = tables["scorecard_members"]
    assert [(m["member_name"], m["state"], m["district"], m["party"]) for m in members] == [
        ("Ann  Example", "Wisconsin", None, "Democrat"),
        ("Former  Example", "Maine", None, "Independent"),
        ("House  Member", "OK", "04", "Republican"),
        ("Past  Member", "VT", "AL", "Democrat"),
    ]
    assert [json.loads(m["notes_text"])["literal_status"] for m in members] == [
        "Current",
        "Former",
        "Current",
        "Former",
    ]
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["F", "N/A", "A+", "B"]
    assert all(r["value_number"] is None for r in tables["scorecard_member_ratings"])
    assert json.loads(tables["scorecard_member_ratings"][1]["notes_text"])["literal_source_value"] == "NA"
    assert json.loads(members[2]["notes_text"])["literal_location"] == "OK-04"
    assert all(
        m["publisher_member_id"] is None and m["identifiers_json"] == "[]" and m["period_text"] is None for m in members
    )
    assert tables["scorecards"][0]["congress_text"] == "119"
    assert tables["scorecard_metrics"][0]["period_text"] is None
    assert not tables["scorecard_items"] and not tables["scorecard_member_item_results"]
    methods = json.loads(tables["scorecard_methodologies"][0]["methodology_text"])
    assert "separate acquisition/qualification" in methods["remaining_renditions"]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda h: h.select_one("#sc_dt_house").decompose(),
        lambda h: h.select_one("#sc_dt_sen tr:nth-child(2) td:last-child").decompose(),
        lambda h: h.select_one("#sc_dt_sen tr:nth-child(2)").insert_after(
            h.select_one("#sc_dt_sen tr:nth-child(2)").__copy__()
        ),
        lambda h: h.select_one("#sc_dt_house tr:nth-child(2) a").__setitem__(
            "href", "https://example.com/house-member/"
        ),
        lambda h: setattr(h.select_one("#sc_dt_house tr:nth-child(2) td:nth-child(3)"), "string", "OK"),
        lambda h: setattr(h.select_one("#sc_dt_sen tr:nth-child(2) td:last-child"), "string", "Unknown"),
        lambda h: setattr(h.select_one("#sc_dt_sen .sc-rating"), "string", "94%"),
        lambda h: setattr(h.select_one("#sc_dt_sen th:nth-child(4)"), "string", "Points"),
        lambda h: h.select_one("link[rel=canonical]").__setitem__("href", "https://example.com/scorecard"),
        lambda h: h.select_one("script#msp-script-js").__setitem__("src", "https://example.com/other.js"),
    ],
)
def test_incomplete_or_changed_native_source_refuses(monkeypatch, mutation):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, mutation=mutation)


def test_changed_client_and_stable_grade_population_drift_refuse(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="client changed"):
        acquire(monkeypatch, asset_change=True)
    with pytest.raises(ScorecardSourceError, match="changed on reread"):
        acquire(monkeypatch, repeat=lambda b: b.replace(b">Former<", b">Current<"))
    with pytest.raises(ScorecardSourceError, match="trailer"):
        acquire(monkeypatch, repeat=lambda b: b.replace(b"</html>", b""))


def test_missing_source_is_not_empty_catalog(monkeypatch):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, status=404)
