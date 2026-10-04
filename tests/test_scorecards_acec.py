"""Mixed native actions, repeated surname occurrences and four-source completeness."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import acec
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members, items = [], []
    for label, pages in acec.PAGE_MEMBERS.items():
        chamber = "Senate" if label.startswith("senate") else "House"
        for page, count in enumerate(pages, 1):
            for i in range(count):
                members.append(
                    {
                        "chamber": chamber,
                        "record": {
                            "member_name_text": "Repeated",
                            "state_text": "Pensylvania",
                            "district_text": None,
                            "party_text": "L" if chamber == "House" else "I",
                            "score_text": "94%",
                            "notes_text": "",
                            "results": dict.fromkeys(
                                (str(j) for j in range(1, len(acec.CHART_ITEMS[chamber]) + 1)), ""
                            ),
                        },
                        "evidence": {"source_label": label, "physical_page": page, "source_ordinal": i},
                    }
                )
    for chamber, identities in acec.ITEM_IDENTITIES.items():
        for i, (roll, bill) in enumerate(identities, 1):
            kind = (
                "sign_on_letter"
                if i == (9 if chamber == "House" else 7)
                else "cosponsorship"
                if i in (2, 3, 4)
                else "roll_call"
            )
            items.append(
                {
                    "chamber": chamber,
                    "record": {
                        "publisher_item_key_text": str(i),
                        "title_text": f"Synthetic {chamber} {i}",
                        "item_kind_text": kind,
                        "publisher_position_text": "ACEC explicit source action",
                        "position_basis": "explicit",
                        "methodology_text": "Synthetic literal narrative",
                        "roll_number_text": roll,
                        "bill_citation_text": bill,
                        "amendment_citation_text": None,
                        "item_date_text": None,
                        "source_pages": [1],
                        "references": [] if bill is None else [{"kind": "bill", "citation_text": bill}],
                    },
                    "evidence": {
                        "source_label": chamber.lower() + "-method-116",
                        "physical_page": 1,
                        "chart_ordinal": acec.CHART_ITEMS[chamber].index(i) + 1,
                    },
                }
            )
    return {
        "format_version": "acec-qualified-source-facts/1",
        "sources": {label: {"sha256": pin, "page_count": pages} for label, (_, pin, pages) in acec.SOURCES.items()},
        "members": members,
        "items": items,
        "methodology": [],
    }


def acquire(monkeypatch, data):
    bodies = {label: ("%PDF synthetic " + label).encode() for label in acec.SOURCES}
    pins = {label: (url, sha256(bodies[label]).hexdigest(), pages) for label, (url, _, pages) in acec.SOURCES.items()}
    monkeypatch.setattr(acec, "SOURCES", pins)
    data["sources"] = {label: {"sha256": pin, "page_count": pages} for label, (_, pin, pages) in pins.items()}
    asset = json.dumps(data).encode()
    monkeypatch.setattr(acec, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    by_url = {url: bodies[label] for label, (url, _, _) in pins.items()}
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", by_url[u]),
        lambda r, **kwargs: {"capture_id": str(uuid4())},
    )
    reader = acec.ACECReader(asset, retain)
    return reader.acquire_scorecard(acec.EDITION, context), reader, context, retained


def test_duplicate_surnames_blank_actions_and_source_typos_remain_literal(monkeypatch):
    data = facts()
    data["members"][0]["record"]["results"]["1"] = "Yea"
    data["members"][-1]["record"]["results"]["1"] = "Yean"
    data["members"][-1]["record"]["results"]["2"] = "yea"
    result, *_ = acquire(monkeypatch, data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 539
    assert len({r["publisher_member_key"] for r in result.tables["scorecard_members"]}) == 539
    assert all(r["district"] is None and r["state"] == "Pensylvania" for r in result.tables["scorecard_members"])
    assert len(result.tables["scorecard_member_item_results"]) == 6603
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"", "Yea", "Yean", "yea"}
    # Senate first chart column is numbered narrative item 2, a cosponsorship.
    first = result.tables["scorecard_member_item_results"][0]
    assert first["item_id"] == "Senate:2" and first["action_text"] is None
    assert {r["capture_id"] for r in result.tables["scorecard_items"]}.isdisjoint(
        {r["capture_id"] for r in result.tables["scorecard_members"]}
    )
    assert all(r["session_text"] is None for r in result.tables["scorecard_items"])
    assert all(r["weight_number"] is None for r in result.tables["scorecard_metric_items"])
    assert len(json.loads(result.tables["scorecard_snapshots"][0]["capture_roles_json"])) == 4


def test_non_roll_actions_have_no_invented_roll_and_printed_roll493_stays(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    items = result.tables["scorecard_items"]
    assert all(r["roll_number_text"] is None for r in items if r["item_kind_text"] != "roll_call")
    assert next(r for r in items if r["item_id"] == "House:6")["roll_number_text"] == "493"
    assert next(r for r in items if r["item_id"] == "House:1")["bill_citation_text"] == "H.J.RES.31"
    item = next(r for r in items if r["item_id"] == "House:1")
    reference = json.loads(item["references_json"])[0]
    assert "source=house-ratings-116;" in reference["source_path"]
    assert acec.SOURCES["house-ratings-116"][1] in reference["source_path"]
    assert acec.SOURCES["house-method-116"][1] not in reference["source_path"]
    assert "capture=" not in reference["source_path"]


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_member",
        "duplicate_occurrence",
        "missing_item",
        "invented_roll",
        "district",
        "chart_order",
        "missing_source",
    ],
)
def test_incomplete_or_repaired_source_facts_refuse(mutation):
    data = facts()
    if mutation == "missing_member":
        data["members"].pop()
    elif mutation == "duplicate_occurrence":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "missing_item":
        data["items"].pop()
    elif mutation == "invented_roll":
        data["items"][1]["record"]["roll_number_text"] = "1"
    elif mutation == "district":
        data["members"][0]["record"]["district_text"] = "1"
    elif mutation == "chart_order":
        data["items"][0]["evidence"]["chart_ordinal"] = 2
    else:
        data["sources"].pop("house-method-116")
    with pytest.raises(ScorecardSourceError, match="complete qualified four-document shape"):
        acec._facts(data)


def test_changed_secondary_source_refuses_before_asset_retention(monkeypatch):
    _, reader, context, retained = acquire(monkeypatch, facts())
    url = acec.SOURCES["house-method-116"][0]
    previous = context.fetch
    context.fetch = lambda u: (
        CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", b"changed")
        if u == url
        else previous(u)
    )
    with pytest.raises(ScorecardSourceError, match="four-document qualification pins"):
        reader.acquire_scorecard(acec.EDITION, context)
    assert len(retained) == 1
