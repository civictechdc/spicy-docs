"""The regional issue grid keeps source occurrences, blanks and unsupported meanings."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import carpenters_ncsrcc as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7 synthetic bounded regional original\n%%EOF"
FACTS = Path(__file__).parent / "fixtures/scorecards/carpenters_ncsrcc/facts.json"


def installed(monkeypatch, facts=None):
    data = json.loads(FACTS.read_bytes()) if facts is None else facts
    body = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    monkeypatch.setattr(reader, "SOURCE_SHA256", sha256(PDF).hexdigest())
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(body).hexdigest())
    return body


def context(*, status=200, bodies=None, resolved=None, captures=None):
    population = iter(bodies) if bodies is not None else None

    def fetch(url):
        return CapturedBodyResponse(
            url,
            resolved or url,
            status,
            "application/pdf",
            "2026-10-05T00:00:00Z",
            next(population) if population is not None else PDF,
        )

    def capture(response, *, stage):
        if captures is not None:
            captures.append((response, stage))
        return {"capture_id": str(uuid4())}

    return ScorecardContext(fetch, capture)


def retain(document, body, *, stage):
    assert document.body == PDF
    assert json.loads(body)
    return {"observation_id": str(uuid4())}


def acquire(body, ctx=None, callback=retain):
    return reader.CarpentersNcsrccReader(body, callback).acquire_scorecard(reader.EDITION, ctx or context())


def test_complete_metric_free_grid_and_original_context(monkeypatch):
    body, captures = installed(monkeypatch), []
    obj = reader.CarpentersNcsrccReader(body, retain)
    ctx = context(captures=captures)
    assert obj.list_scorecards(ctx) == (reader.EDITION,)
    tables = obj.acquire_scorecard(reader.EDITION, ctx).tables
    validate_scorecard_bundle(tables)
    assert len(captures) == 3
    assert len(tables["scorecard_members"]) == 36
    assert len(tables["scorecard_items"]) == 5
    assert len(tables["scorecard_member_item_results"]) == 168
    assert len(tables["scorecard_methodologies"]) == 7
    assert sum(row["result_text"] == "" for row in tables["scorecard_member_item_results"]) == 15
    for name in (
        "scorecard_metrics",
        "scorecard_member_ratings",
        "scorecard_metric_items",
        "scorecard_metric_components",
    ):
        assert tables[name] == []
    for row in tables["scorecard_member_item_results"]:
        assert row["action_text"] is None and row["reason_text"] is None
        assert row["metric_id"] is None and row["participation_id"] is None
        assert row["contribution_number"] is None and row["eligibility_text"] is None
    publisher = tables["scorecard_publishers"][0]
    assert publisher["publisher_id"] == "carpenters_ncsrcc" and publisher["name"] == reader.PUBLISHER
    assert tables["scorecards"][0]["congress_text"] is None
    assert tables["scorecards"][0]["publisher_edition_key"] is None
    for member in tables["scorecard_members"]:
        assert member["chamber_text"] is None and member["district"] is None and member["party"] is None
    assert any(m["member_name"] == "Rep. Mike Rounds" for m in tables["scorecard_members"])
    scope = next(m for m in tables["scorecard_methodologies"] if m["methodology_id"] == "grid-scope")
    assert len(json.loads(scope["methodology_text"])["source_group_headers"][-1]["colors"]) == 4
    issue = tables["scorecard_items"][-1]
    assert issue["bill_citation_text"] == "H.R. 7887" and issue["roll_number_text"] is None
    assert [r["citation_text"] for r in json.loads(issue["references_json"])] == ["H.R. 7887", "H.R.7887"]
    assert issue["publisher_position_text"] is None
    assert issue["position_basis"] is None
    source = json.loads(body)
    descriptions = {r["methodology_id"]: json.loads(r["methodology_text"]) for r in tables["scorecard_methodologies"]}
    assert descriptions["imprint"] == source["publisher_imprint"]
    for n, item in enumerate(source["items"], 1):
        context_row = descriptions[f"issue:{n}"]
        assert context_row["source_header"] == item
        assert context_row["source_text"] == next(
            b["text"] for b in source["native_blocks"]["12"] if b["source_path"] == item["source_path"]
        )


@pytest.mark.parametrize("status", [401, 403, 404, 502])
def test_http_failures_are_not_empty_editions(monkeypatch, status):
    body = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError):
        acquire(body, context(status=status))


@pytest.mark.parametrize("changed", [b"", b"<html>challenge</html>", PDF + b"drift"])
@pytest.mark.parametrize("on_reread", [False, True])
def test_source_drift_refuses_initial_or_reread(monkeypatch, changed, on_reread):
    body = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError):
        acquire(body, context(bodies=[PDF, changed] if on_reread else [changed]))


def test_unreviewed_asset_and_redirect_refuse(monkeypatch):
    body = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="exact privately reviewed"):
        acquire(body + b" ")
    with pytest.raises(ScorecardSourceError, match="PDF differs"):
        acquire(body, context(resolved="https://web.archive.org/web/other/file.pdf"))


@pytest.mark.parametrize(
    "change",
    [
        "member",
        "duplicate-member",
        "duplicate-identity",
        "cell",
        "duplicate-cell",
        "senate-fifth",
        "mark",
        "blank",
        "score",
        "publisher",
        "page",
        "header",
        "native-label",
        "item",
        "context",
    ],
)
def test_incomplete_or_invented_observations_refuse(monkeypatch, change):
    data = json.loads(FACTS.read_bytes())
    if change == "member":
        data["members"].pop()
    elif change == "duplicate-member":
        data["members"][-1] = deepcopy(data["members"][0])
    elif change == "duplicate-identity":
        data["members"][-1].update(
            label_text=data["members"][0]["label_text"], state_text=data["members"][0]["state_text"]
        )
    elif change == "cell":
        data["cells"].pop()
    elif change == "duplicate-cell":
        data["cells"][-1] = deepcopy(data["cells"][0])
    elif change == "senate-fifth":
        data["cells"][-1]["column_ordinal"] = 5
    elif change == "mark":
        data["cells"][0]["mark"] = "Yea"
    elif change == "blank":
        data["cells"][0]["value_text"] = "N/A"
    elif change == "score":
        data["aggregate_score"] = "100%"
    elif change == "publisher":
        data["source_publisher_text"] = "United Brotherhood of Carpenters"
    elif change == "page":
        data["native_pages"].pop()
    elif change == "header":
        data["group_headers"][-1]["chamber_header_text"] = "Senate"
    elif change == "native-label":
        data["members"][0]["label_text"] = "Different member"
    elif change == "item":
        data["items"][0]["color"] = "blue"
    else:
        data["native_blocks"]["12"] = [b for b in data["native_blocks"]["12"] if b["ordinal"] != 3]
    body = installed(monkeypatch, data)
    with pytest.raises(ScorecardSourceError, match="complete reviewed grid"):
        acquire(body)


def test_stable_keys_follow_literal_identity_after_row_reorder(monkeypatch):
    data = json.loads(FACTS.read_bytes())
    before = acquire(installed(monkeypatch, data)).tables
    # Reverse each source group's rows, retaining each member's own native label block and cells.
    changed = deepcopy(data)
    for member in changed["members"]:
        g = member["group_ordinal"]
        member["row_ordinal"] = reader.GROUP_ROWS[g - 1] + 1 - member["row_ordinal"]
        member["source_path"] = f"PDF/page[12]/grid[{g}]/row[{member['row_ordinal']}]"
    for cell in changed["cells"]:
        g = cell["group_ordinal"]
        cell["row_ordinal"] = reader.GROUP_ROWS[g - 1] + 1 - cell["row_ordinal"]
        cell["source_path"] = f"PDF/page[12]/grid[{g}]/row[{cell['row_ordinal']}]/cell[{cell['column_ordinal']}]"
    changed["members"].reverse()
    changed["cells"].reverse()
    after = acquire(installed(monkeypatch, changed)).tables
    assert {m["member_name"]: m["publisher_member_key"] for m in before["scorecard_members"]} == {
        m["member_name"]: m["publisher_member_key"] for m in after["scorecard_members"]
    }

    def native(tables):
        return {
            (r["publisher_member_key"], r["item_id"], r["result_id"]): r["result_text"]
            for r in tables["scorecard_member_item_results"]
        }

    assert native(before) == native(after)
    assert {m["member_name"]: m["source_path"] for m in before["scorecard_members"]} != {
        m["member_name"]: m["source_path"] for m in after["scorecard_members"]
    }


def test_private_retention_fault_is_scrubbed(monkeypatch):
    body = installed(monkeypatch)

    def fail(*args, **kwargs):
        raise RuntimeError("private-credential-path-sentinel")

    with pytest.raises(ScorecardSourceError, match="not retained privately") as error:
        acquire(body, callback=fail)
    assert "sentinel" not in str(error.value)


def test_wrong_edition_and_missing_private_inputs_refuse(monkeypatch):
    body = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="named 2024"):
        reader.CarpentersNcsrccReader(body, retain).acquire_scorecard(
            replace(reader.EDITION, publisher_id="carpenters"), context()
        )
    with pytest.raises(ScorecardSourceError, match="private reviewed facts"):
        reader.acquire_scorecard(reader.EDITION, context())
