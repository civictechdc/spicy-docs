"""Source semantics and full-snapshot refusal, using bounded fictional originals."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import reproductive_freedom as source
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7\nSynthetic fictional input\n%%EOF\n"
FIXTURE = Path(__file__).parent / "fixtures/scorecards/reproductive_freedom/synthetic.json"


@pytest.fixture
def configured(monkeypatch):
    data = json.loads(FIXTURE.read_bytes())
    spec = deepcopy(source.SPECS["2025"])
    spec.update(
        source=deepcopy(data["source"]),
        member_counts=data["member_counts"],
        members_by_page=data["members_by_page"],
        item_ids=data["item_ids"],
        glyph_counts=data["glyph_counts"],
        vacant_members=[["House", "EXAMPLE STATE", "2", "VACANT"]],
        ambiguous_party_names=["JO McCASE"],
    )
    monkeypatch.setattr(source, "SPECS", {"2025": spec})
    return data, spec


def asset(data, spec):
    body = json.dumps(data, ensure_ascii=False).encode()
    spec["qualified_sha256"] = sha256(body).hexdigest()
    return body


def run(configured, *, change=None, policy="hash_only", status=200, second=None, retention=None):
    data, spec = configured
    if change:
        change(data)
    body = asset(data, spec)
    requests, captures, retained = [], [], []

    def fetch(url):
        requests.append(url)
        response = second if len(requests) == 2 and second is not None else PDF
        return CapturedBodyResponse(url, url, status, "application/pdf", "2026-10-04T00:00:00Z", response)

    def capture(response, *, stage):
        captures.append(stage)
        return {"capture_id": str(uuid4())}

    def retain(document, observations, *, stage):
        retained.append((observations, stage))
        return {"observation_id": str(uuid4())}

    reader = source.ReproductiveFreedomPDFReader(body, retention or retain)
    context = ScorecardContext(fetch, capture, evidence_policy=policy)
    result = reader.acquire_scorecard(source._edition("2025"), context)
    validate_scorecard_bundle(result.tables)
    return result, requests, captures, retained


def test_full_source_cells_values_and_vacant_blank_scope(configured):
    result, requests, stages, retained = run(configured)
    assert len(requests) == 2 and requests[0] == requests[1]
    assert stages == ["reproductive_freedom:2025:pdf", "reproductive_freedom:2025:pdf:reread"]
    assert len(retained) == 1
    tables = result.tables
    assert len(tables["scorecard_members"]) == len(tables["scorecard_member_ratings"]) == 4
    assert len(tables["scorecard_member_item_results"]) == 9
    vacant = next(r for r in tables["scorecard_members"] if r["member_name"] == "VACANT")
    assert vacant["party"] is None
    cells = [
        r
        for r in tables["scorecard_member_item_results"]
        if r["publisher_member_key"] == vacant["publisher_member_key"]
    ]
    assert len(cells) == 2
    assert all(r["result_text"] is None and r["action_text"] is None and r["reason_text"] is None for r in cells)
    rating = next(
        r for r in tables["scorecard_member_ratings"] if r["publisher_member_key"] == vacant["publisher_member_key"]
    )
    assert rating["value_text"] is None and rating["value_number"] is None
    plain = next(r for r in tables["scorecard_member_ratings"] if r["value_text"] == "100")
    assert plain["value_number"] == "100"
    assert all(r["name"] == "%" and r["is_primary"] is None for r in tables["scorecard_metrics"])


def test_literal_case_fonts_ambiguity_and_source_references(configured):
    result, *_ = run(configured)
    member = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "JO McCASE")
    assert member["party"] is None and member["district"] == "AL"
    notes = json.loads(member["notes_text"])
    assert notes["native_name_fonts"] == ["OriginalFont"]
    assert notes["party_style_observation"]["source_name_text"] == "JO McCASE"
    assert all(
        r["publisher_member_id"] is None and r["identifiers_json"] == "[]" for r in result.tables["scorecard_members"]
    )
    item = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "House:1")
    assert item["bill_citation_text"] == "H.R.1." and item["roll_number_text"] is None
    assert [r["citation_text"] for r in json.loads(item["references_json"])] == ["H.R.1.", "H.R. 1"]
    assert item["publisher_position_text"].startswith("A vote for reproductive freedom (+)")
    assert all(r["weight_number"] is None for r in result.tables["scorecard_metric_items"])
    assert all(
        r["contribution_number"] is None and r["eligibility_text"] is None and r["action_text"] is None
        for r in result.tables["scorecard_member_item_results"]
    )
    assert all("Synthetic private paragraph" not in str(r) for rows in result.tables.values() for r in rows)


def test_user_requested_na_spelling_preserves_original(configured):
    def change(data):
        data["members"][0]["record"]["value_text"] = "NA"

    result, *_ = run(configured, change=change)
    member = result.tables["scorecard_members"][0]
    rating = result.tables["scorecard_member_ratings"][0]
    assert rating["value_text"] == rating["value_status_text"] == "N/A"
    assert rating["value_number"] is None
    assert json.loads(member["notes_text"])["original_value_text"] == "NA"


@pytest.mark.parametrize("policy", ["hash_only", "metadata_only"])
def test_allowed_evidence_policies(configured, policy):
    result, *_ = run(configured, policy=policy)
    assert result.tables["scorecard_snapshots"][0]["completeness_status"] == "complete"


def test_full_retention_refuses_before_fetch(configured):
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        run(configured, policy="full")


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_transport_failure_is_not_empty_success(configured, status):
    with pytest.raises(ScorecardSourceError):
        run(configured, status=status)


@pytest.mark.parametrize("second", [b"", b"<html>challenge</html>", PDF + b"changed"])
def test_original_reread_refuses_changed_or_incomplete_body(configured, second):
    with pytest.raises(ScorecardSourceError, match="empty|differs from its reviewed original"):
        run(configured, second=second)


def test_wrong_original_bytes_refuse(configured):
    configured[1]["source"]["sha256"] = "0" * 64
    configured[0]["source"]["sha256"] = "0" * 64
    with pytest.raises(ScorecardSourceError, match="reviewed original"):
        run(configured)


def test_exact_edition_and_observation_pin(configured):
    data, spec = configured
    reader = source.ReproductiveFreedomPDFReader(asset(data, spec), lambda *a, **k: {"observation_id": str(uuid4())})
    context = ScorecardContext(lambda url: pytest.fail("unexpected fetch"), lambda *a, **k: {})
    with pytest.raises(ScorecardSourceError, match="exact configured"):
        reader.acquire_scorecard(replace(source._edition("2025"), year="2024"), context)
    spec["qualified_sha256"] = "0" * 64
    with pytest.raises(ScorecardSourceError, match="observation pin"):
        reader.acquire_scorecard(source._edition("2025"), context)


def test_configured_listing_has_no_publisher_census_claim(configured):
    data, spec = configured
    reader = source.ReproductiveFreedomPDFReader(asset(data, spec), lambda *a, **k: {})
    context = ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", PDF),
        lambda *a, **k: {"capture_id": str(uuid4())},
    )
    assert reader.list_scorecards(context) == (source._edition("2025"),)
    assert not reader.list_scorecards(context)[0].is_current


@pytest.mark.parametrize("retention", [lambda *a, **k: {}, lambda *a, **k: {"observation_id": "not-a-uuid"}])
def test_private_retention_failure_refuses(configured, retention):
    with pytest.raises(ScorecardSourceError):
        run(configured, retention=retention)


MUTATIONS = [
    lambda d: d.update(uncertainties=["unreadable cell"]),
    lambda d: d.update(format_version="unsupported"),
    lambda d: d["source"].update(page_count=2),
    lambda d: d["members"].pop(),
    lambda d: d["members"].append(deepcopy(d["members"][0])),
    lambda d: d["items"].pop(),
    lambda d: d["items"].append(deepcopy(d["items"][0])),
    lambda d: d["front"]["record"].update(congress_text="118TH CONGRESS"),
    lambda d: d["front"]["record"].update(session_text=None),
    lambda d: d["front"]["record"]["legend"].pop("I"),
    lambda d: d["front"]["record"].update(party_legend=[]),
    lambda d: d["members"][0]["record"].update(party_text="D"),
    lambda d: d["members"][0]["record"].update(state_text="Example State"),
    lambda d: d["members"][0]["record"].update(district_text="01?"),
    lambda d: d["members"][0]["record"].update(value_text="100%"),
    lambda d: d["members"][0]["record"]["item_results"].pop(),
    lambda d: d["members"][0]["record"]["item_results"].reverse(),
    lambda d: d["members"][0]["record"]["item_results"][0].update(result_text="unknown"),
    lambda d: d["members"][1]["record"]["item_results"][0].update(result_text="source-blank"),
    lambda d: d["members"][1].update(source_designation_text=None),
    lambda d: d["members"][1]["record"].update(party_text="DEMOCRATS"),
    lambda d: d["members"][2].update(party_style_observation=None),
    lambda d: d["members"][2]["party_style_observation"].update(source_name_text="different"),
    lambda d: d["members"][0].update(native_name_fonts=[]),
    lambda d: d["members"][0]["evidence"].update(physical_pages=[True]),
    lambda d: d["members"][0]["evidence"].update(physical_pages=[2]),
    lambda d: d["members"][0]["evidence"].update(outcome_sha256="bad"),
    lambda d: d["members"][0]["evidence"].update(schema_version="unknown"),
    lambda d: d["items"][0]["record"].update(date_text="unknown"),
    lambda d: d["items"][0]["record"].update(bill_citations=[None]),
    lambda d: d["items"][0]["record"].update(source_native_text=""),
]


@pytest.mark.parametrize("change", MUTATIONS)
def test_complete_shape_validation_refuses_mutated_observations(configured, change):
    with pytest.raises(ScorecardSourceError, match="full original rendition"):
        run(configured, change=change)


@pytest.mark.parametrize("literal", ["NA", "n/a", "N/A"])
def test_all_source_na_spellings_normalize_native_rating(configured, literal):
    result, *_ = run(configured, change=lambda d: d["members"][0]["record"].update(value_text=literal))
    assert result.tables["scorecard_member_ratings"][0]["value_text"] == "N/A"
    assert result.tables["scorecard_member_ratings"][0]["value_status_text"] == "N/A"
    assert result.tables["scorecard_member_ratings"][0]["value_number"] is None
    assert json.loads(result.tables["scorecard_members"][0]["notes_text"])["original_value_text"] == literal


def test_undisclosed_action_label_stays_null(configured):
    result, *_ = run(configured, change=lambda d: d["items"][0]["record"].update(action_label_text=None))
    method = next(r for r in result.tables["scorecard_methodologies"] if r["methodology_id"] == "House:item:1")
    assert json.loads(method["methodology_text"])["action_label_text"] is None


@pytest.mark.parametrize("value", ["", 1, False, []])
def test_invalid_action_label_refuses(configured, value):
    with pytest.raises(ScorecardSourceError, match="full original rendition"):
        run(configured, change=lambda d: d["items"][0]["record"].update(action_label_text=value))


def configure_matrix(configured):
    data, spec = configured
    entry = data["members"][3]
    entry["record"]["party_text"] = "Independents"
    entry["native_text_matrix_style_observation"] = {
        "presentation_text": "Italics",
        "source_text": "Example Beta",
        "physical_page": 1,
        "text_matrix": [7.0, 0.0, 0.9838, 7.0, 10.0, 20.0],
        "observation_file": "fictional-matrices.json",
        "observation_sha256": "b" * 64,
        "source_sha256": spec["source"]["sha256"],
    }
    spec["text_matrix_party_names"] = ["Example Beta"]
    spec["text_matrix_observation"] = {"file": "fictional-matrices.json", "sha256": "b" * 64}
    return entry


def test_original_faux_italic_observation_survives_without_font_name_invention(configured):
    entry = configure_matrix(configured)
    result, *_ = run(configured)
    member = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "Example Beta")
    assert member["party"] == "Independents"
    notes = json.loads(member["notes_text"])
    assert notes["native_text_matrix_style_observation"] == entry["native_text_matrix_style_observation"]
    assert notes["native_name_fonts"] == ["OriginalFont"]
    assert all(
        "native_text_matrix_style_observation" not in json.loads(r["notes_text"])
        for r in result.tables["scorecard_members"]
        if r is not member
    )


@pytest.mark.parametrize(
    "change",
    [
        lambda e: e.pop("native_text_matrix_style_observation"),
        lambda e: e["record"].update(party_text="Republicans"),
        lambda e: e["native_text_matrix_style_observation"].update(presentation_text="Initial capitals"),
        lambda e: e["native_text_matrix_style_observation"].update(source_text="another name"),
        lambda e: e["native_text_matrix_style_observation"].update(physical_page=True),
        lambda e: e["native_text_matrix_style_observation"].update(physical_page=2),
        lambda e: e["native_text_matrix_style_observation"].update(source_sha256="c" * 64),
        lambda e: e["native_text_matrix_style_observation"].update(observation_sha256="c" * 64),
        lambda e: e["native_text_matrix_style_observation"].update(observation_file="other.json"),
        lambda e: e["native_text_matrix_style_observation"].update(text_matrix=[7, 0, 0, 7, 1, 2]),
        lambda e: e["native_text_matrix_style_observation"].update(text_matrix=[7, 1, 1, 7, 1, 2]),
        lambda e: e["native_text_matrix_style_observation"].update(text_matrix=[True, 0, 1, 7, 1, 2]),
        lambda e: e["native_text_matrix_style_observation"].update(text_matrix=[7, 0, float("inf"), 7, 1, 2]),
        lambda e: e["native_text_matrix_style_observation"].update(text_matrix=[7, 0, 1, 7, 1]),
        lambda e: e["native_text_matrix_style_observation"].update(text_matrix="invalid"),
    ],
)
def test_wrong_original_faux_italic_proof_refuses(configured, change):
    entry = configure_matrix(configured)
    change(entry)
    with pytest.raises(ScorecardSourceError, match="full original rendition"):
        run(configured)
