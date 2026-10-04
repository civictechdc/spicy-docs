"""Synthetic named editions exercise fidelity, source boundaries and complete grids."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import frc_action_pdf as frc
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/frc_action_pdf/synthetic.json").read_text())


def acquire(
    monkeypatch,
    *,
    identifier="119-1-2025",
    change=None,
    source_change=None,
    status=200,
    callback_error=False,
    observation_id=None,
    selected_edition=None,
):
    spec = deepcopy(frc.QUALIFIED_EDITIONS[identifier])
    data = fixture()
    data.update(edition_id=identifier, physical_page_count=spec["pages"])
    for front in data["front"]:
        front["record"]["year_text"] = spec["year"]
    pdf = b"%PDF-1.7\nSynthetic complete original\n%%EOF"
    data["source_sha256"] = sha256(pdf).hexdigest()
    spec.update(
        source_sha256=data["source_sha256"],
        members=data["member_counts"],
        items=data["item_counts"],
        member_pages={int(p): n for p, n in data["member_page_counts"].items()},
    )
    if change:
        change(data)
    body = json.dumps(data).encode()
    spec["observations_sha256"] = sha256(body).hexdigest()
    monkeypatch.setitem(frc.QUALIFIED_EDITIONS, identifier, spec)
    calls, retained = [], []

    def fetch(url):
        calls.append(url)
        source = source_change(len(calls), pdf) if source_change else pdf
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", source)

    def retain(document, observations, *, stage):
        if callback_error:
            raise ValueError("Private secret or path must not reach diagnostics")
        retained.append((document, observations, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex})
    edition = selected_edition or frc._edition(identifier)
    result = frc.FRCNamedEditionReader(body, retain).acquire_scorecard(edition, context)
    return result, calls, retained


@pytest.mark.parametrize("identifier", list(frc.QUALIFIED_EDITIONS))
def test_one_reader_supports_exact_named_editions(monkeypatch, identifier):
    result, calls, retained = acquire(monkeypatch, identifier=identifier)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 2 and len(retained) == 1
    assert result.scorecard_id == "frc_action:" + identifier
    card = result.tables["scorecards"][0]
    assert card["publisher_edition_key"] is None
    assert card["year_text"] == frc.QUALIFIED_EDITIONS[identifier]["year"]
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"
    assert all("observation=" in r["source_path"] for r in result.tables["scorecard_member_ratings"])


def test_bare_scores_na_blanks_and_office_change_marks(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    ratings = result.tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings] == ["94", "N/A", "N/A", "0"]
    assert [r["value_number"] for r in ratings] == ["94", None, None, "0"]
    assert json.loads(ratings[1]["notes_text"])["source_score_text"] == "NA"
    assert all(r["value_unit_text"] is None for r in result.tables["scorecard_metrics"])
    cells = result.tables["scorecard_member_item_results"]
    assert [r["result_text"] for r in cells] == ["+", "-", "NV", "", "", "", "-"]
    assert all(r["action_text"] is None and r["counts_toward_metric"] is None for r in cells)
    members = result.tables["scorecard_members"]
    assert json.loads(members[1]["notes_text"])["source_annotation_text"] == "*"
    assert json.loads(members[2]["notes_text"])["source_annotation_text"] == "**"
    assert all(
        r["district"] is None and r["publisher_member_id"] is None and r["identifiers_json"] == "[]" for r in members
    )


def test_cosponsorship_and_multiple_literal_reference_occurrences(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    items = result.tables["scorecard_items"]
    cosponsor = next(r for r in items if r["item_kind_text"] == "cosponsorship")
    assert cosponsor["roll_number_text"] is None and cosponsor["bill_citation_text"] == "H.Res. 22"
    assert len(json.loads(cosponsor["references_json"])) == 2
    roll = next(r for r in items if r["item_kind_text"] == "roll call")
    assert roll["roll_number_text"] == "31"
    assert roll["amendment_citation_text"] is None
    assert {r["amendment_citation_text"] for r in json.loads(roll["references_json"]) if r["kind"] == "amendment"} == {
        "H.Amdt. 99",
        "Amendment No. 4",
    }
    assert all(r["weight_number"] is None for r in result.tables["scorecard_metric_items"])


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_failure_refuses_complete_update(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize(
    "source_change",
    [lambda n, body: b"", lambda n, body: body[:-5], lambda n, body: body + b"changed" if n == 2 else body],
)
def test_source_empty_truncated_or_changed_reread_refuses(monkeypatch, source_change):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, source_change=source_change)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["members"].pop(),
        lambda d: d["members"].append(deepcopy(d["members"][0])),
        lambda d: d["items"].pop(),
        lambda d: d["members"][0]["record"]["item_results"].pop("2"),
        lambda d: d["members"][0]["record"]["item_results"].update({"2": None}),
        lambda d: d["members"][0]["record"].update(district_text="1"),
        lambda d: d["items"][1]["record"].update(publisher_position_text="FRC opposed this bill."),
        lambda d: d["front"].pop(),
        lambda d: d["front"][0]["record"].update(score_unit_text="percent"),
        lambda d: d["members"][0]["evidence"].update(outcome_sha256="wrong"),
    ],
)
def test_requalified_asset_still_requires_complete_source_shape(monkeypatch, change):
    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        acquire(monkeypatch, change=change)


def test_private_retention_failure_and_invalid_identifier_are_refused(monkeypatch):
    for options in ({"callback_error": True}, {"observation_id": "filesystem-path"}):
        with pytest.raises(ScorecardSourceError, match="retained privately"):
            acquire(monkeypatch, **options)


def test_wrong_edition_and_unpinned_asset_refused(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="selection"):
        acquire(monkeypatch, selected_edition=replace(frc._edition("119-1-2025"), edition_id="unknown"))
    with pytest.raises(ScorecardSourceError):
        frc._qualified(b"{}")
    with pytest.raises(ScorecardSourceError):
        frc.acquire_scorecard(frc._edition("119-1-2025"), None)


def test_trailing_blank_on_former_member_is_distinct_from_nv_and_negative(monkeypatch):
    result, _, _ = acquire(monkeypatch)
    former = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Former Source Member")
    cells = [
        r
        for r in result.tables["scorecard_member_item_results"]
        if r["publisher_member_key"] == former["publisher_member_key"]
    ]
    assert [r["result_text"] for r in cells] == ["NV", ""]
    assert cells[0]["reason_text"] == "Not voting"
    assert cells[1]["reason_text"] is None and cells[1]["action_text"] is None
    assert cells[1]["counts_toward_metric"] is None
    assert any(r["result_text"] == "-" for r in result.tables["scorecard_member_item_results"])


def test_named_discovery_checks_each_original_before_returning(monkeypatch):
    pdf = b"%PDF-1.7\nSynthetic discovery original\n%%EOF"
    for identifier, original in list(frc.QUALIFIED_EDITIONS.items()):
        monkeypatch.setitem(frc.QUALIFIED_EDITIONS, identifier, original | {"source_sha256": sha256(pdf).hexdigest()})
    calls = []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", pdf)

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex})
    editions = frc.list_scorecards(context)
    assert [e.edition_id for e in editions] == list(frc.QUALIFIED_EDITIONS)
    assert calls == [s["url"] for s in frc.QUALIFIED_EDITIONS.values()]
    assert all(e.is_current is False for e in editions)
