"""Complete issue groups, independent historical scores, and source exclusions."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import foreign_policy_america as fp4a
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in fp4a.PAGE_MEMBERS.items():
        chamber = "Senate" if page < 18 else "House"
        for i in range(count):
            members.append(
                {
                    "record": {
                        "member_name_text": f"Synthetic {page}-{i}",
                        "state_text": "KANASAS",
                        "party_text": "I",
                        "district_text": None if chamber == "Senate" else "AL",
                        "notes_text": "",
                        "congress_score_text": "100",
                        "lifetime_score_text": "N/A",
                        "results": dict.fromkeys(fp4a.ITEM_KEYS[chamber], "✓"),
                    },
                    "evidence": {"physical_page": page},
                }
            )
    items = []
    for chamber, keys in fp4a.ITEM_KEYS.items():
        for k in keys:
            composite = (chamber, k) in fp4a.COMPOSITES
            n = fp4a.COMPOSITES.get((chamber, k), 1)
            items.append(
                {
                    "chamber": chamber,
                    "record": {
                        "publisher_item_key_text": k,
                        "title_text": f"Synthetic {chamber} {k}",
                        "item_kind_text": "cosponsorship"
                        if composite or (chamber == "Senate" and k == "7")
                        else "bill",
                        "item_date_text": None,
                        "roll_number_text": None,
                        "bill_citation_text": None if composite else "H.R. 17",
                        "amendment_citation_text": None,
                        "references": [{"citation_text": f"H.R.{i + 17}", "kind": "bill"} for i in range(n)],
                        "publisher_position_text": "Foreign Policy for America scored positively this action.",
                        "methodology_text": "Synthetic source threshold: at least one of three or three of six bills.",
                        "source_pages": [9 if chamber == "Senate" else 19],
                    },
                    "evidence": {"physical_page": 9 if chamber == "Senate" else 19},
                }
            )
    return {
        "format_version": "fp4a-qualified-source-facts/1",
        "source_sha256": fp4a.SOURCE_SHA256,
        "source_page_count": 44,
        "members": members,
        "items": items,
        "methodology": [
            {"record": {"methodology_text": "Synthetic source method", "legend": []}, "evidence": {"physical_page": p}}
            for p in (8, 11, 13, 21)
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF-1.7 synthetic FP4A\n%%EOF"
    monkeypatch.setattr(fp4a, "SOURCE_SHA256", sha256(source).hexdigest())
    data["source_sha256"] = fp4a.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(fp4a, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    return (
        fp4a.ForeignPolicyAmericaReader(asset, retain).acquire_scorecard(fp4a.EDITION, context),
        context,
        retained,
        asset,
        retain,
    )


def test_composites_keep_all_bills_and_only_current_metric_participation(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 553
    assert len(result.tables["scorecard_member_ratings"]) == 1106
    assert len(result.tables["scorecard_items"]) == 24
    assert len(result.tables["scorecard_member_item_results"]) == 7683
    composites = [
        r
        for r in result.tables["scorecard_items"]
        if r["item_kind_text"] == "cosponsorship" and r["bill_citation_text"] is None
    ]
    assert sorted(len(json.loads(r["references_json"])) for r in composites) == [3, 6]
    assert all(r["bill_citation_text"] is None and r["roll_number_text"] is None for r in composites)
    assert all(r["metric_id"].endswith(":118") for r in result.tables["scorecard_metric_items"])
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"100", "N/A"}
    assert {r["state"] for r in result.tables["scorecard_members"]} == {"KANASAS"}


def test_leadership_delegate_and_na_exclusions_are_member_specific(monkeypatch):
    data = facts()
    data["members"][0]["record"]["member_name_text"] += "**"
    data["members"][1]["record"]["results"]["1"] = "N/A"
    data["members"][2]["record"]["member_name_text"] += "***"
    result, *_ = acquire(monkeypatch, data)
    rows = result.tables["scorecard_member_item_results"]
    keys = {r["member_name"]: r["publisher_member_key"] for r in result.tables["scorecard_members"]}
    leader = [r for r in rows if r["publisher_member_key"] == keys["Synthetic 11-0**"]]
    assert [r["item_id"].split(":")[-1] for r in leader if r["counts_toward_metric"] == "false"] == ["4", "7"]
    assert all(
        r["counts_toward_metric"] == "false" for r in rows if r["publisher_member_key"] == keys["Synthetic 11-2***"]
    )
    assert all(r["counts_toward_metric"] == "false" for r in rows if r["result_text"] == "N/A")


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "duplicate",
        "missing_item",
        "fake_roll",
        "missing_reference",
        "chosen_composite_bill",
        "raw_glyph",
        "missing_method",
    ],
)
def test_incomplete_or_invented_facts_refuse(mutation):
    data = facts()
    composite = next(
        e["record"] for e in data["items"] if e["chamber"] == "Senate" and e["record"]["publisher_item_key_text"] == "4"
    )
    if mutation == "missing":
        data["members"].pop()
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "missing_item":
        data["items"].pop()
    elif mutation == "fake_roll":
        data["items"][0]["record"]["roll_number_text"] = "7"
    elif mutation == "missing_reference":
        composite["references"].pop()
    elif mutation == "chosen_composite_bill":
        composite["bill_citation_text"] = "S. 1924"
    elif mutation == "raw_glyph":
        data["members"][0]["record"]["results"]["1"] = "R"
    else:
        data["methodology"].pop()
    with pytest.raises(ScorecardSourceError, match="complete qualified edition shape"):
        fp4a._facts(data)


def test_changed_pins_refuse_before_retention(monkeypatch):
    _, context, retained, asset, retain = acquire(monkeypatch, facts())
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        fp4a.ForeignPolicyAmericaReader(asset + b" ", retain).acquire_scorecard(fp4a.EDITION, context)
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", b"changed")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        fp4a.ForeignPolicyAmericaReader(asset, retain).acquire_scorecard(fp4a.EDITION, context)
    assert retained == [asset]
