"""Lifetime-only source, unnamed rating row, native Senate zeros and refusal boundaries."""

import json
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import food_policy_action_lifetime as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in reader.PAGE_MEMBERS.items():
        for index in range(count):
            record = {
                "state_text": "Kan.",
                "title_text": "Sen",
                "member_name_text": f"Synthetic {page}-{index}",
                "party_text": "I",
                "district_text": "0",
                "value_text": "0%",
            }
            if page == 4 and index == 0:
                record.update(state_text="Fla.", district_text=None, value_text="n/a")
            if page == 8 and index == 0:
                record.update(
                    state_text="Md.",
                    title_text="Rep",
                    member_name_text=None,
                    party_text=None,
                    district_text="7",
                    value_text="100%",
                )
            raw = " ".join(
                record[f]
                for f in ["state_text", "title_text", "member_name_text", "party_text", "district_text", "value_text"]
                if record[f] is not None
            )
            members.append(
                {"physical_page": page, "row_ordinal": index + 1, "record": record, "raw_authored_line": raw}
            )
    return {
        "format_version": "food-policy-action-lifetime-qualified-source-facts/1",
        "source_sha256": reader.SOURCE_SHA256,
        "source_page_count": 18,
        "header_text": reader.HEADER,
        "publisher_labels": reader.PUBLISHER_LABELS,
        "members": members,
    }


def acquire(
    monkeypatch,
    *,
    statuses=(200, 200),
    bodies=None,
    resolved=None,
    retention=True,
    asset_suffix=b"",
    bad_observation=False,
    edition=reader.EDITION,
    list_only=False,
):
    source = b"%PDF-1.7 synthetic bounded lifetime fixture\n%%EOF"
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(source).hexdigest())
    asset = json.dumps(facts(), ensure_ascii=False).encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    calls, captures, observations = [], [], []

    def fetch(url):
        n = len(calls)
        calls.append(url)
        return CapturedBodyResponse(
            url,
            resolved or url,
            statuses[n],
            "application/pdf",
            "2026-10-04T00:00:00Z",
            bodies[n] if bodies else source,
        )

    def capture(response, **kwargs):
        cap = str(uuid4())
        captures.append(cap)
        return {"capture_id": cap}

    def retain(document, body, **kwargs):
        observations.append(body)
        return {"observation_id": "bad" if bad_observation else str(uuid4())}

    context = ScorecardContext(fetch, capture)
    selected = reader.FoodPolicyActionLifetimeReader(asset + asset_suffix, retain if retention else None)
    result = selected.list_scorecards(context) if list_only else selected.acquire_scorecard(edition, context)
    return result, calls, captures, observations


def test_complete_lifetime_pdf_preserves_unknown_period_and_source_omissions(monkeypatch):
    result, calls, captures, observations = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert calls == [reader.URL, reader.URL] and len(set(captures)) == 2 and len(observations) == 1
    assert len(result.tables["scorecard_members"]) == 541 and len(result.tables["scorecard_member_ratings"]) == 541
    assert all(
        result.tables[table] == []
        for table in [
            "scorecard_items",
            "scorecard_metric_items",
            "scorecard_methodologies",
            "scorecard_member_item_results",
        ]
    )
    card = result.tables["scorecards"][0]
    assert card["year_text"] is None and card["congress_text"] is None and card["session_text"] is None
    assert card["timespan_text"] == "LIFETIME" and card["publisher_name_text"] == "FOOD POLICY ACTION\nEWG ACTION FUND"
    metric = result.tables["scorecard_metrics"][0]
    assert metric["name"] == "LIFETIME SCORE" and metric["scale_text"] is None and metric["value_unit_text"] == "%"
    unnamed = next(r for r in result.tables["scorecard_members"] if r["member_name"] is None)
    assert unnamed["state"] == "Md." and unnamed["district"] == "7" and unnamed["party"] is None
    rating = next(
        r
        for r in result.tables["scorecard_member_ratings"]
        if r["publisher_member_key"] == unnamed["publisher_member_key"]
    )
    assert rating["value_text"] == "100%" and rating["value_number"] == "100" and rating["value_status_text"] is None
    na = next(r for r in result.tables["scorecard_member_ratings"] if r["value_text"] == "N/A")
    assert na["value_number"] is None and na["value_status_text"] == "N/A"
    assert json.loads(na["notes_text"])["native_fields"]["value_text"] == "n/a"
    sen = result.tables["scorecard_members"][0]
    assert sen["chamber_text"] == "Sen" and sen["district"] == "0"
    assert sen["publisher_member_id"] is None and sen["identifiers_json"] is None
    assert result.tables["scorecard_member_ratings"][0]["value_text"] == "0%"
    assert result.tables["scorecard_member_ratings"][0]["value_number"] == "0"
    roles = json.loads(result.tables["scorecard_snapshots"][0]["capture_roles_json"])
    assert [r["role"] for r in roles] == ["primary", "corroboration"]


@pytest.mark.parametrize(
    "case",
    [
        "missing_row",
        "duplicate_row",
        "wrong_page",
        "wrong_ordinal",
        "raw_mismatch",
        "bad_unit",
        "over_100",
        "filled_blank_name",
        "different_blank_scope",
        "missing_party",
        "wrong_header",
        "wrong_publishers",
        "wrong_source",
        "wrong_page_count",
    ],
)
def test_source_population_or_literal_shape_changes_refuse(case):
    data = facts()
    record = data["members"][0]["record"]
    if case == "missing_row":
        data["members"].pop()
    elif case == "duplicate_row":
        data["members"][-1] = data["members"][0]
    elif case == "wrong_page":
        data["members"][0]["physical_page"] = 0
    elif case == "wrong_ordinal":
        data["members"][0]["row_ordinal"] = 0
    elif case == "raw_mismatch":
        data["members"][0]["raw_authored_line"] += " changed"
    elif case == "bad_unit":
        record["value_text"] = "0 points"
    elif case == "over_100":
        record["value_text"] = "101%"
    elif case == "filled_blank_name":
        next(e for e in data["members"] if e["record"]["member_name_text"] is None)["record"]["member_name_text"] = (
            "Inferred member"
        )
    elif case == "different_blank_scope":
        next(e for e in data["members"] if e["record"]["member_name_text"] is None)["record"]["district_text"] = "8"
    elif case == "missing_party":
        record["party_text"] = None
    elif case == "wrong_header":
        data["header_text"] += " YEAR"
    elif case == "wrong_publishers":
        data["publisher_labels"] = ["Other"]
    elif case == "wrong_source":
        data["source_sha256"] = "0" * 64
    else:
        data["source_page_count"] = 17
    with pytest.raises(ScorecardSourceError, match="complete reviewed PDF roster"):
        reader._facts(data)


@pytest.mark.parametrize("statuses", [(403, 200), (404, 200), (200, 500), (200, 429)])
def test_http_refusals_do_not_become_empty_snapshots(monkeypatch, statuses):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, statuses=statuses)


@pytest.mark.parametrize(
    "case",
    [
        "changed_bytes",
        "challenge",
        "empty",
        "wrong_final_url",
        "bad_asset_pin",
        "no_private_retention",
        "bad_private_receipt",
        "invented_year",
    ],
)
def test_acquisition_evidence_and_input_pins_refuse(monkeypatch, case):
    options = {}
    if case == "changed_bytes":
        options["bodies"] = [b"%PDF-1.7 changed\n%%EOF"] * 2
    elif case == "challenge":
        options["bodies"] = [b"<html>Challenge</html>"] * 2
    elif case == "empty":
        options["bodies"] = [b""] * 2
    elif case == "wrong_final_url":
        options["resolved"] = reader.URL.replace("20201101080039", "20201201080039")
    elif case == "bad_asset_pin":
        options["asset_suffix"] = b" "
    elif case == "no_private_retention":
        options["retention"] = False
    elif case == "bad_private_receipt":
        options["bad_observation"] = True
    else:
        options["edition"] = replace(reader.EDITION, year="2020")
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, **options)


def test_named_listing_retains_unknown_year_and_congress(monkeypatch):
    editions, calls, _, _ = acquire(monkeypatch, list_only=True)
    assert editions == (reader.EDITION,) and calls == [reader.URL]
    assert editions[0].year is None and editions[0].congress is None and not editions[0].is_current
