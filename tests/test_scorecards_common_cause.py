"""Common Cause literal criterion semantics and complete-rendition refusal."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import common_cause as source
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7\nSynthetic fictional Common Cause test input\n%%EOF\n"
FIXTURE = Path(__file__).parent / "fixtures/scorecards/common_cause/synthetic.json"


@pytest.fixture
def configured(monkeypatch):
    data = json.loads(FIXTURE.read_bytes())
    spec = deepcopy(source.SPECS["2016-original"])
    spec.update(
        url=data["source"]["requested_url"],
        original_url=data["source"]["original_publisher_url"],
        source_sha256=sha256(PDF).hexdigest(),
        page_count=5,
        member_counts={"House": 2, "Senate": 1},
        members_by_page={"3": 2, "4": 1},
        item_counts={"House": 2, "Senate": 3},
        glyph_counts=dict(Counter(g for m in data["members"] for g in m["item_results"])),
        authority_target_url=data["source"]["original_publisher_url"],
    )
    monkeypatch.setattr(source, "SPECS", {"2016-original": spec})
    return data, spec


def asset(data, spec):
    body = json.dumps(data, ensure_ascii=False).encode()
    spec["qualified_sha256"] = sha256(body).hexdigest()
    return body


def run(
    configured,
    *,
    change=None,
    second=None,
    status=200,
    policy="hash_only",
    retention=None,
    authority=None,
    app_page=None,
):
    data, spec = configured
    if change:
        change(data)
    body = asset(data, spec)
    requests, stages, retained = [], [], []
    html = (
        f'<html><title>Democracy Scorecard - Common Cause</title><a href="{spec["authority_target_url"]}">Full original report</a></html>'
    ).encode()

    def fetch(url):
        requests.append(url)
        selected = (
            (authority if authority is not None else html)
            if url == spec["authority_url"]
            else (second if len(requests) == 3 and second is not None else PDF)
        )
        if url == spec.get("link_document_url"):
            selected = (
                app_page
                if app_page is not None
                else (
                    f'<html><title>Home - Democracy Scorecard</title><a href="{spec["original_url"]}">Download Scorecard (PDF)</a></html>'
                ).encode()
            )
        return CapturedBodyResponse(
            url,
            url,
            status,
            "text/html" if url == spec["authority_url"] else "application/pdf",
            "2026-10-04T00:00:00Z",
            selected,
        )

    def capture(response, *, stage):
        stages.append(stage)
        return {"capture_id": str(uuid4())}

    def retain(document, observations, *, stage):
        retained.append((observations, stage))
        return {"observation_id": str(uuid4())}

    reader = source.CommonCausePDFReader(body, retention or retain)
    result = reader.acquire_scorecard(
        source._edition("2016-original"), ScorecardContext(fetch, capture, evidence_policy=policy)
    )
    validate_scorecard_bundle(result.tables)
    return result, requests, stages, retained


def test_full_printed_cohort_and_literal_fractions(configured):
    result, requests, stages, retained = run(configured)
    assert len(requests) == 3 and requests[1] == requests[2]
    assert stages == [
        "common_cause:2016-original:publisher-link",
        "common_cause:2016-original:pdf",
        "common_cause:2016-original:pdf:reread",
    ]
    assert len(retained) == 1
    tables = result.tables
    assert len(tables["scorecard_members"]) == len(tables["scorecard_member_ratings"]) == 3
    assert len(tables["scorecard_member_item_results"]) == 7
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["1/2", "1/2*", "1/3"]
    assert all(r["value_number"] is None for r in tables["scorecard_member_ratings"])
    assert all(r["is_primary"] is None and r["value_unit_text"] is None for r in tables["scorecard_metrics"])
    assert json.loads(tables["scorecard_snapshots"][0]["source_declared_counts_json"]) == {}


def test_unknown_font_cells_stay_uninterpreted_and_no_official_actions(configured):
    result, *_ = run(configured)
    cells = result.tables["scorecard_member_item_results"]
    assert [r["result_text"] for r in cells] == ["✔", "T", "N/A", "✖/A", "DNV", "present", "✘"]
    assert all(r["reason_text"] is None for r in cells if r["result_text"] in {"T", "✖/A", "N/A", "present"})
    assert all(
        r["action_text"] is None and r["eligibility_text"] is None and r["contribution_number"] is None for r in cells
    )
    notes = json.loads(result.tables["scorecard_members"][0]["notes_text"])
    assert notes["unmapped_source_cells"][0]["native_text_code"] == "T"
    assert notes["unmapped_source_cells"][0]["meaning_text"] is None


def test_source_identity_separator_territory_party_and_footnote(configured):
    result, *_ = run(configured)
    members = result.tables["scorecard_members"]
    assert members[0]["district"] == "01" and json.loads(members[0]["notes_text"])["source_location_text"] == "EX--01"
    assert members[1]["state"] == "CNMI" and members[1]["district"] is None and members[1]["party"] == "L"
    assert all(r["identifiers_json"] == "[]" and r["publisher_member_id"] is None for r in members)
    rating = result.tables["scorecard_member_ratings"][1]
    note = json.loads(rating["notes_text"])[0]
    assert note["text"] == "Fictional printed score footnote." and "/footnote[*]" in note["source_path"]


def test_composite_bill_column_and_distinct_same_bill_actions(configured):
    result, *_ = run(configured)
    items = result.tables["scorecard_items"]
    refs = json.loads(items[0]["references_json"])
    assert [r["citation_text"] for r in refs] == ["HR 1", "HR 2"]
    assert len([r for r in result.tables["scorecard_member_item_results"] if r["item_id"] == items[0]["item_id"]]) == 2
    assert items[0]["publisher_position_text"] == "BILLS TO COSPONSOR"
    assert all(r["publisher_position_text"] is None for r in items[1:])
    same = [r for r in items if r["chamber_text"] == "Senate"]
    assert len({r["item_id"] for r in same}) == 3 and {r["bill_citation_text"] for r in same} == {"S 1"}
    assert all(r["publisher_item_id"] is None and r["roll_number_text"] is None for r in items)
    assert all(
        r["weight_number"] is None and r["counts_toward_metric"] is None
        for r in result.tables["scorecard_metric_items"]
    )


@pytest.mark.parametrize("policy", ["hash_only", "metadata_only"])
def test_allowed_evidence_policies(configured, policy):
    result, *_ = run(configured, policy=policy)
    assert result.tables["scorecard_snapshots"][0]["completeness_status"] == "complete"


def test_rights_refusal(configured):
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        run(configured, policy="full")


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_transport_failure_does_not_publish_empty(configured, status):
    with pytest.raises(ScorecardSourceError):
        run(configured, status=status)


@pytest.mark.parametrize("second", [b"", b"<html>challenge</html>", PDF + b"changed"])
def test_changed_or_incomplete_original_reread_refuses(configured, second):
    with pytest.raises(ScorecardSourceError, match="empty|reviewed original"):
        run(configured, second=second)


def test_publisher_link_authority_refuses_challenge_or_wrong_target(configured):
    with pytest.raises(ScorecardSourceError, match="publisher page"):
        run(
            configured,
            authority=b'<html><title>Common Cause</title><a href="https://example.test/other.pdf">Other</a></html>',
        )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["members"].pop(),
        lambda d: d["members"][0]["item_results"].pop(),
        lambda d: d["items"].pop(),
        lambda d: d["members"].append(deepcopy(d["members"][0])),
        lambda d: d["members"][0].update(page_ordinal=5),
        lambda d: d["members"][0].update(overall_value_text="50%"),
        lambda d: d["members"][0]["unmapped_cells"][0].update(meaning_text="Yea"),
        lambda d: d["source"].update(page_count=2),
    ],
)
def test_complete_source_shape_guards(configured, mutation):
    with pytest.raises(ScorecardSourceError, match="complete printed original"):
        run(configured, change=mutation)


def test_pins_exact_edition_and_private_retention(configured):
    data, spec = configured
    body = asset(data, spec)
    reader = source.CommonCausePDFReader(body, lambda *a, **k: {})
    context = ScorecardContext(lambda u: pytest.fail("unexpected fetch"), lambda *a, **k: {})
    with pytest.raises(ScorecardSourceError, match="exact configured"):
        reader.acquire_scorecard(replace(source._edition("2016-original"), year="2018"), context)
    spec["qualified_sha256"] = "0" * 64
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        reader.acquire_scorecard(source._edition("2016-original"), context)
    spec["qualified_sha256"] = sha256(body).hexdigest()
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        run(configured, retention=lambda *a, **k: {"observation_id": "not-opaque"})


def test_named_listing_claims_only_its_configured_rendition(configured):
    data, spec = configured
    reader = source.CommonCausePDFReader(asset(data, spec), lambda *a, **k: {})
    context = ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", PDF),
        lambda *a, **k: {"capture_id": str(uuid4())},
    )
    assert reader.list_scorecards(context) == (source._edition("2016-original"),)
    assert not reader.list_scorecards(context)[0].is_current


def test_publisher_report_site_chain_preserves_pdf_scope(configured):
    configured[1]["link_document_url"] = "https://democracyscorecard.org/"
    configured[1]["authority_target_url"] = "https://democracyscorecard.org/"
    result, requests, stages, _ = run(configured)
    assert len(requests) == 4 and requests[-1] == requests[-2]
    assert stages[1] == "common_cause:2016-original:report-site-link"
    assert len(result.capture_ids) == 4
    with pytest.raises(ScorecardSourceError, match="report page"):
        run(configured, app_page=b"<html><title>Home - Democracy Scorecard</title>Challenge</html>")


def test_source_custody_observation_refuses_report_site_only_drift(configured):
    spec = configured[1]
    spec["link_document_url"] = spec["authority_target_url"] = "https://democracyscorecard.org/"
    original = (
        f'<html><title>Home - Democracy Scorecard</title><a href="{spec["original_url"]}">Download Scorecard (PDF)</a><footer>Retained custody note</footer></html>'
    ).encode()
    spec["link_document_sha256"] = sha256(original).hexdigest()
    assert run(configured, app_page=original)[0].tables["scorecard_snapshots"][0]["completeness_status"] == "complete"
    with pytest.raises(ScorecardSourceError, match="report page"):
        run(configured, app_page=original.replace(b"Retained custody note", b"Changed custody note"))
