"""Bounded invented ASCF-shaped facts; no original source/model bodies in git."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import american_security_council_foundation as adapter
from spicy_docs.sources.scorecards import get_adapter
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7\nBounded invented ASCF-shaped source\n%%EOF"


def locator(n, page=2):
    return f"PDF/page[{page}]/native/block[{n}]"


def fixture(tag):
    source = adapter.SOURCES[tag]
    metrics = [
        {"metric_label_text": label, "source_path": locator(n + 1), "interpretation_notes": None}
        for n, label in enumerate(source["metrics"])
    ]
    actions = []
    for n in range(1, 11):
        target = "Yes" if n == 8 else "NO"
        actions.append(
            {
                "publisher_item_key_text": str(n),
                "source_action_key_text": str(n) + ".",
                "description_text": f"Invented source action {n} (01/01/2010 Roll Call No. {n}). ASCF position correct vote was {target}.",
                "source_locator": locator(n, 1),
                "description_source_paths": [locator(n, 1)],
                "item_date_text": "01/01/2010",
                "roll_number_text": str(n),
                "publisher_position_text": target,
                "references": [],
                "congress_text": None,
                "session_text": None,
            }
        )
    labels = (
        [
            "Invented Typo (R-EX - 09)",
            "Invented Spacing ( R-EX)",
            "Invented Same (D-EX - 1)",
            "Invented Same (D-EX - 1)",
        ]
        if tag == "house"
        else ["Invented Wrap A (D-EX)", "Invented Wrap B (D-EX)", "Invented Wrap C (D-EX)", "Invented Empty (R-EX)"]
    )
    members = []
    for n, label in enumerate(labels):
        path = locator(100 + n * 20)
        marks = {str(k): "+" for k in range(1, 11)}
        if tag == "house":
            marks["9"] = "P" if n == 0 else "NA"
        else:
            if n < 3:
                marks["1"] = marks["2"] = ""
            marks["3"] = "NV"
        values = {
            "+": "7" if tag == "house" else ("0" if n < 3 else ""),
            "-": "",
            "Score": "100%" if tag == "house" else ("0%" if n < 3 else "89%"),
        }
        member = {
            "member_label_text": label,
            "state_heading_text": "Example " + ("Representatives" if tag == "house" else "Senators"),
            "results": marks,
            "published_ratings": [
                {"metric_label_text": m["metric_label_text"], "value_text": values[m["metric_label_text"]]}
                for m in metrics
            ],
            "source_locator": path,
            "state_heading_source_path": locator(10),
            "result_source_paths": {str(k): locator(101 + n * 20 + k) for k in range(1, 11)},
            "printed_metric_source_paths": {
                m["metric_label_text"]: path + "/pixel/printed-metric[" + m["metric_label_text"] + "]/empty"
                if values[m["metric_label_text"]] == ""
                else locator(115 + n * 20)
                for m in metrics
            },
        }
        if tag == "senate" and n < 3:
            member.update(
                raw_wrap_text="NANA",
                raw_wrap_source_path=locator(116 + n * 20),
                interpretation_notes="Unresolved invented wrap context; no keyed NA assignment.",
            )
            member["result_source_paths"].update({str(k): path + f"/pixel/keyed-column[{k}]/empty" for k in (1, 2)})
        members.append(member)
    return {
        "source_sha256": sha256(PDF).hexdigest(),
        "publisher_text": adapter.PUBLISHER,
        "title_text": source["title"],
        "year_text": "2010",
        "chamber_text": source["asset_chamber"],
        "congress_text": None,
        "session_text": None,
        "published_at_text": None,
        "actions": actions,
        "metrics": metrics,
        "members": members,
        "publisher_positions": [
            {"publisher_item_key_text": str(n), "value_text": value, "source_path": locator(20 + n)}
            for n, value in enumerate(source["positions"], 1)
        ],
        "source_contexts": [
            {
                "kind_text": "source heading",
                "text": "HOUSE Votes" if tag == "house" else "Senate Votes",
                "source_path": locator(90),
            },
            {"kind_text": "source page1 heading", "text": source["chamber"], "source_path": locator(50, 1)},
            {
                "kind_text": "source legend",
                "text": adapter.PUBLISHER + " invented legend with stale 110th Congress context.",
                "source_path": locator(91),
            },
            {"kind_text": "source legend", "text": "Invented second literal legend.", "source_path": locator(92)},
            {"kind_text": "publisher position header", "text": "ASCF Position", "source_path": locator(93)},
        ],
        "interpretation_notes": ["Invented bounded review note."],
    }


def configured(monkeypatch, tag, change=None):
    data = fixture(tag)
    if change:
        change(data)
    body = json.dumps(data).encode()
    selected = deepcopy(adapter.SOURCES)
    selected[tag].update(source_sha256=sha256(PDF).hexdigest(), facts_sha256=sha256(body).hexdigest(), members=4)
    monkeypatch.setattr(adapter, "SOURCES", selected)
    return body, data


def context(tag, *, change=None, retention=None):
    seen, private = [], []
    url = adapter.SOURCES[tag]["url"]

    def fetch(requested):
        n = len(seen)
        values = {
            "requested_url": requested,
            "resolved_url": url,
            "status_code": 200,
            "content_type": "application/pdf",
            "observed_at": "2026-10-05T00:00:00Z",
            "body": PDF,
        }
        if change:
            change(values, n)
        response = CapturedBodyResponse(**values)
        seen.append(response)
        return response

    def retain(document, body, *, stage):
        private.append((document.body, body, stage))
        return {"observation_id": str(uuid4())}

    return (
        ScorecardContext(fetch, lambda response, **kw: {"capture_id": str(uuid4())}),
        retention or retain,
        seen,
        private,
    )


@pytest.mark.parametrize("tag", ["house", "senate"])
def test_complete_literal_grid_retains_private_inputs_and_all_fields(monkeypatch, tag):
    body, original = configured(monkeypatch, tag)
    ctx, retain, seen, private = context(tag)
    reader = adapter.ASCFReader(body, retain)
    (edition,) = reader.list_scorecards(ctx)
    assert seen == []
    result = reader.acquire_scorecard(edition, ctx)
    validate_scorecard_bundle(result.tables)
    assert len(seen) == 2 and private == [(PDF, body, "ascf:reviewed-facts")]
    tables = result.tables
    assert len(tables["scorecard_members"]) == 4
    assert len(tables["scorecard_member_item_results"]) == 40
    assert len(tables["scorecard_member_ratings"]) == 4 * len(original["metrics"])
    assert tables["scorecard_metric_items"] == tables["scorecard_metric_components"] == []
    assert tables["scorecards"][0]["year_text"] is None
    assert all(row["congress_text"] is None and row["session_text"] is None for row in tables["scorecard_items"])
    assert tables["scorecard_items"][7]["publisher_position_text"] == "Yes"
    assert json.loads(tables["scorecard_publishers"][0]["aliases_json"]) == ["ASCF"]
    assert all(
        row["publisher_member_id"] is None and row["identifiers_json"] == "[]" for row in tables["scorecard_members"]
    )
    assert [json.loads(m["notes_text"])["raw_label_text"] for m in tables["scorecard_members"]] == [
        m["member_label_text"] for m in original["members"]
    ]
    assert all(
        row["metric_id"] is None and row["contribution_number"] is None and row["counts_toward_metric"] is None
        for row in tables["scorecard_member_item_results"]
    )
    if tag == "house":
        assert tables["scorecard_members"][0]["district"] == " - 09"
        assert tables["scorecard_member_item_results"][8]["result_text"] == "P"
        assert len({m["publisher_member_key"] for m in tables["scorecard_members"]}) == 4
    else:
        assert sum(r["result_text"] == "" for r in tables["scorecard_member_item_results"]) == 6
        assert sum(r["value_text"] == "" for r in tables["scorecard_member_ratings"]) == 5
        assert json.loads(tables["scorecard_members"][0]["notes_text"])["raw_wrap_text"] == "NANA"


def test_source_occurrence_ids_stay_stable_across_fresh_observations(monkeypatch):
    body, _ = configured(monkeypatch, "house")
    results = []
    for _ in range(2):
        ctx, retain, _, _ = context("house")
        results.append(adapter.ASCFReader(body, retain).acquire_scorecard(adapter.EDITIONS[0], ctx))
    assert results[0].snapshot_id != results[1].snapshot_id
    for table, column in [
        ("scorecard_members", "publisher_member_key"),
        ("scorecard_items", "item_id"),
        ("scorecard_metrics", "metric_id"),
    ]:
        assert [r[column] for r in results[0].tables[table]] == [r[column] for r in results[1].tables[table]]


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["members"].pop(),
        lambda d: d["members"].append(deepcopy(d["members"][0])),
        lambda d: d["members"][1].update(source_locator=d["members"][0]["source_locator"]),
        lambda d: d["members"][0]["results"].pop("10"),
        lambda d: d["members"][0]["results"].update({"9": "Boolean/string/literal"}),
        lambda d: d["members"][0]["published_ratings"].pop(),
        lambda d: d["publisher_positions"][1].update(publisher_item_key_text="1"),
        lambda d: d["actions"][0].update(roll_number_text="invented"),
        lambda d: d["actions"][0].update(
            description_text="Missing literal date (Roll Call No. 1). ASCF position correct vote was NO."
        ),
        lambda d: d["actions"][0].update(
            description_text="Missing literal roll (01/01/2010). ASCF position correct vote was NO."
        ),
        lambda d: d["actions"][0].update(description_text="Missing literal position (01/01/2010 Roll Call No. 1)."),
        lambda d: d["members"][0].update(member_label_text="Missing party/state caption"),
        lambda d: d["actions"][0].update(congress_text="111"),
        lambda d: d["source_contexts"].pop(2),
        lambda d: d["metrics"].append(deepcopy(d["metrics"][0])),
    ],
)
def test_incomplete_or_ambiguous_reviewed_shape_refuses_before_transport(monkeypatch, change):
    body, _ = configured(monkeypatch, "house", change)
    ctx, retain, seen, private = context("house")
    with pytest.raises(ScorecardSourceError, match="complete reviewed original"):
        adapter.ASCFReader(body, retain).acquire_scorecard(adapter.EDITIONS[0], ctx)
    assert not seen and not private


def test_wrapped_na_cannot_be_assigned_to_first_two_keys(monkeypatch):
    body, _ = configured(monkeypatch, "senate", lambda d: d["members"][0]["results"].update({"1": "NA", "2": "NA"}))
    ctx, retain, seen, _ = context("senate")
    with pytest.raises(ScorecardSourceError, match="complete reviewed original"):
        adapter.ASCFReader(body, retain).acquire_scorecard(adapter.EDITIONS[1], ctx)
    assert not seen


@pytest.mark.parametrize("when", [0, 1])
@pytest.mark.parametrize(
    "field,value",
    [
        ("body", PDF + b"drift"),
        ("resolved_url", "https://web.archive.org/wrong.pdf"),
        ("content_type", "text/html"),
        ("status_code", 502),
    ],
)
def test_original_and_reread_drift_refuse(monkeypatch, when, field, value):
    body, _ = configured(monkeypatch, "house")
    ctx, retain, _, _ = context("house", change=lambda v, n: v.update({field: value}) if n == when else None)
    with pytest.raises(ScorecardSourceError):
        adapter.ASCFReader(body, retain).acquire_scorecard(adapter.EDITIONS[0], ctx)


def test_unqualified_bytes_wrong_edition_and_missing_private_retention_refuse(monkeypatch):
    body, _ = configured(monkeypatch, "house")
    ctx, retain, seen, _ = context("house")
    for edition, asset, callback in [
        (adapter.EDITIONS[0], body + b" ", retain),
        (replace(adapter.EDITIONS[0], year="2010"), body, retain),
        (adapter.EDITIONS[0], body, None),
    ]:
        with pytest.raises(ScorecardSourceError):
            adapter.acquire_scorecard(edition, ctx, qualified_observations=asset, retain_observations=callback)
    assert not seen


def test_private_retention_errors_are_opaque(monkeypatch):
    body, _ = configured(monkeypatch, "house")

    def fail(*args, **kwargs):
        raise RuntimeError("SECRET source body and credential")

    ctx, _, _, _ = context("house")
    with pytest.raises(ScorecardSourceError, match="retained privately") as error:
        adapter.ASCFReader(body, fail).acquire_scorecard(adapter.EDITIONS[0], ctx)
    assert "SECRET" not in str(error.value)


def test_factory_and_static_selected_scope():
    assert get_adapter(adapter.PUBLISHER_ID) is adapter
    assert adapter.list_scorecards(None) == adapter.EDITIONS
    assert all(e.year is None and e.congress is None and not e.is_current for e in adapter.EDITIONS)
