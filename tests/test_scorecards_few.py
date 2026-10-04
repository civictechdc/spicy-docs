"""FEW session source conflicts, native actions, completeness and private PDF pins."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import few as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/few/bounded-session-facts.json"


def harness(monkeypatch, *, edition=1, mutation=None, status=200, drift=False, retention=True):
    data = json.loads(FIXTURE.read_bytes())
    bodies = {name: b"%PDF-1.7\n" + name.encode() + b"\n%%EOF" for name in data["editions"]}
    pins = {name: sha256(body).hexdigest() for name, body in bodies.items()}
    monkeypatch.setattr(reader, "SOURCE_PINS", pins)
    counts, contexts, methods = {}, {}, {}
    for name, facts in data["editions"].items():
        facts["source_sha256"] = pins[name]
        counts[name] = {
            chamber: dict(
                Counter(row["evidence"]["physical_page"] for row in facts["members"] if row["chamber"] == chamber)
            )
            for chamber in ("House", "Senate")
        }
        contexts[name] = dict(Counter(row["evidence"]["scope"] for row in facts["context"]))
        methods[name] = len(facts["methodology"])
    monkeypatch.setattr(reader, "PAGE_MEMBERS", counts)
    monkeypatch.setattr(reader, "CONTEXT_COUNTS", contexts)
    monkeypatch.setattr(reader, "METHOD_COUNTS", methods)
    selected = reader.EDITIONS[edition]
    if mutation:
        mutation(data["editions"][selected.edition_id])
    asset = json.dumps(data).encode()
    monkeypatch.setattr(reader, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    reads, retained = [], []
    sources = {row.source_url: row.edition_id for row in reader.EDITIONS}

    def fetch(url):
        reads.append(url)
        body = bodies[sources[url]]
        return CapturedBodyResponse(
            url,
            url,
            status,
            "application/pdf",
            "2026-10-04T00:00:00Z",
            body + b"changed" if drift and len(reads) == 2 else body,
        )

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())} if retention else {}

    instance = reader.FEWPDFReader(asset, retain)
    return instance, selected, ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())}), reads, retained


def test_literal_blanks_present_and_no_vote_survive_with_source_conflicting_bill(monkeypatch):
    instance, edition, context, reads, retained = harness(monkeypatch)
    tables = instance.acquire_scorecard(edition, context).tables
    validate_scorecard_bundle(tables)
    assert reads == [edition.source_url, edition.source_url] and len(retained) == 1
    assert all(row["source_url"] == edition.source_url for rows in tables.values() for row in rows)
    assert {row["result_text"] for row in tables["scorecard_member_item_results"]} >= {
        "",
        "Yea",
        "Nay",
        "Present",
        "No Vote",
    }
    assert all(row["action_text"] is None for row in tables["scorecard_member_item_results"])
    crist = next(row for row in tables["scorecard_members"] if row["member_name"] == "Crist, Charlie")
    results = [
        row["result_text"]
        for row in tables["scorecard_member_item_results"]
        if row["publisher_member_key"] == crist["publisher_member_key"]
    ]
    assert results == ["Yea", "", "", "Yea", "Yea"]
    conflict = next(row for row in tables["scorecard_items"] if row["item_id"] == "House:5")
    assert conflict["bill_citation_text"] == "HR 2771"
    refs = json.loads(conflict["references_json"])
    assert {row["citation_text"] for row in refs} >= {"HR 2771", "H.R.2471"}
    assert any("page=9;" in row["source_path"] for row in refs if row["citation_text"] == "HR 2771")
    assert all(row["roll_number_text"] is None for row in tables["scorecard_items"])
    assert {
        row["weight_text"] for row in tables["scorecard_metric_items"] if row["metric_id"] == "Senate:alignment"
    } == {"33%"}
    assert {row["value_text"] for row in tables["scorecard_member_ratings"]} >= {"67%", "60%", "80%"}
    assert all(row["value_number"] == row["value_text"][:-1] for row in tables["scorecard_member_ratings"])
    assert not tables["scorecard_metric_components"]
    assert len(tables["scorecard_metrics"]) == 2
    assert tables["scorecards"][0]["methodology_url"] == reader.ORIGINALS[edition.edition_id]
    assert "January 3, 2021" in tables["scorecards"][0]["periods_json"]


def test_first_session_term_year_and_unscored_compound_roll_remain_literal(monkeypatch):
    instance, edition, context, *_ = harness(monkeypatch, edition=0)
    tables = instance.acquire_scorecard(edition, context).tables
    assert {row["result_text"] for row in tables["scorecard_member_item_results"]} >= {"Y", "N", "NV", "N/A"}
    shelby = next(row for row in tables["scorecard_members"] if row["member_name"] == "Richard Shelby")
    assert json.loads(shelby["notes_text"])["term_ends_text"] == "2021"
    assert any(row["district"] == "DE" for row in tables["scorecard_members"])
    supplement = next(row for row in tables["scorecard_items"] if row["item_id"] == "supplemental:3")
    assert supplement["chamber_text"] is None and supplement["roll_number_text"] is None
    assert any(
        row.get("roll_number_text") == "336" and row["chamber_text"] == "House"
        for row in json.loads(supplement["references_json"])
    )
    assert not any(row["item_id"].startswith("supplemental") for row in tables["scorecard_metric_items"])
    assert {row["weight_text"] for row in tables["scorecard_metric_items"]} == {"20%", "100%"}
    assert all(row["value_unit_text"] == "percent" for row in tables["scorecard_metrics"])
    first_item = next(row for row in tables["scorecard_items"] if row["item_id"] == "House:1")
    assert first_item["publisher_position_text"] == "YES"
    assert "page=7;" in first_item["position_source_path"]
    assert first_item["position_source_path"].endswith("/publisher_position_text")


def test_named_session_listing_requires_both_complete_originals(monkeypatch):
    instance, _, context, reads, _ = harness(monkeypatch)
    assert instance.list_scorecards(context) == reader.EDITIONS
    assert reads == [edition.source_url for edition in reader.EDITIONS]


def test_stable_native_keys_and_fresh_private_observations(monkeypatch):
    instance, edition, context, *_ = harness(monkeypatch)
    first = instance.acquire_scorecard(edition, context).tables
    second = instance.acquire_scorecard(edition, context).tables
    assert first["scorecard_members"][0]["source_path"] != second["scorecard_members"][0]["source_path"]
    for table, field in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        assert [row[field] for row in first[table]] == [row[field] for row in second[table]]
    assert [row["methodology_text"] for row in first["scorecard_methodologies"]] == [
        row["methodology_text"] for row in second["scorecard_methodologies"]
    ]


@pytest.mark.parametrize("edition", [0, 1])
def test_each_context_record_keeps_exact_coordinates_and_group_pages(monkeypatch, edition):
    instance, selected, context, *_ = harness(monkeypatch, edition=edition)
    tables = instance.acquire_scorecard(selected, context).tables
    source = json.loads(instance.qualified_observations)["editions"][selected.edition_id]
    for scope, pages in reader.CONTEXT_PAGES[selected.edition_id].items():
        method = next(row for row in tables["scorecard_methodologies"] if row["disclosure_status"] == scope)
        assert f"pdf:pages={','.join(str(page) for page in pages)};" in method["source_path"]
        entries = json.loads(method["methodology_text"])["context_entries"]
        assert entries == [entry for entry in source["context"] if entry["evidence"]["scope"] == scope]
        for entry in entries:
            evidence = entry["evidence"]
            assert evidence["physical_pages"] == sorted({span["physical_page"] for span in evidence["native_spans"]})
            assert evidence["offset_basis"] == "unicode_characters_in_original_defaultreader_native_span_text"
            assert all(span["end"] > span["start"] for span in evidence["native_spans"])
    honors = next(row for row in tables["scorecard_methodologies"] if row["disclosure_status"] == "honorable-mentions")
    assert (
        len(
            {
                span["physical_page"]
                for entry in json.loads(honors["methodology_text"])["context_entries"]
                for span in entry["evidence"]["native_spans"]
            }
        )
        > 1
    )


def test_repeated_names_and_shared_departure_rows_keep_source_occurrences(monkeypatch):
    instance, edition, context, *_ = harness(monkeypatch)
    tables = instance.acquire_scorecard(edition, context).tables
    method = next(row for row in tables["scorecard_methodologies"] if row["disclosure_status"] == "farewells")
    repeated = [
        row
        for row in json.loads(method["methodology_text"])["context_entries"]
        if row["record"]["member_name_text"] == "Brooks, Mo"
    ]
    assert [row["evidence"]["physical_pages"] for row in repeated] == [[34], [35]]
    assert [row["record"]["chamber_text"] for row in repeated] == ["House of Representatives", "Senate"]
    instance, edition, context, *_ = harness(monkeypatch, edition=0)
    tables = instance.acquire_scorecard(edition, context).tables
    method = next(row for row in tables["scorecard_methodologies"] if row["disclosure_status"] == "farewells")
    pair = [
        row
        for row in json.loads(method["methodology_text"])["context_entries"]
        if row["record"]["member_name_text"] in {"Letlow, Luke", "Letlow, Julia"}
    ]
    assert len(pair) == 2 and {row["record"]["role_text"] for row in pair} == {"Departed Member", "Successor"}
    assert pair[0]["evidence"]["native_spans"] == pair[1]["evidence"]["native_spans"]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda data: data["members"].pop(),
        lambda data: data["members"][0]["record"]["results"].pop("1"),
        lambda data: data["members"][0]["record"]["results"].update({"1": "Invented Yes"}),
        lambda data: data["items"].pop(),
        lambda data: data["items"][0]["record"].update({"grid_header_text": "HR 9999"}),
        lambda data: data["items"][0]["record"].update({"weight_text": "200%"}),
        lambda data: data["context"].pop(),
        lambda data: data["methodology"].pop(),
        lambda data: data["members"][0]["evidence"].update({"physical_page": 36}),
        lambda data: data["context"][0]["evidence"].pop("native_spans"),
        lambda data: data["context"][0]["evidence"]["native_spans"][0].update({"end": 0}),
        lambda data: data["context"][0]["evidence"].update({"physical_pages": [1]}),
        lambda data: next(row for row in data["methodology"] if row["record"]["scope_text"] == "honorable-mentions")[
            "evidence"
        ].update({"physical_page": 5}),
        lambda data: next(row for row in data["methodology"] if row["record"]["scope_text"] == "farewells")[
            "record"
        ].update({"methodology_text": '{"context_entries": [], "context_statements": []}'}),
    ],
)
def test_incomplete_or_layout_drift_facts_refuse(monkeypatch, mutation):
    instance, edition, context, *_ = harness(monkeypatch, mutation=mutation)
    with pytest.raises(ScorecardSourceError, match="complete reviewed"):
        instance.acquire_scorecard(edition, context)


@pytest.mark.parametrize("status", [404, 403, 502])
def test_http_failures_do_not_become_empty_editions(monkeypatch, status):
    instance, edition, context, *_ = harness(monkeypatch, status=status)
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        instance.acquire_scorecard(edition, context)


def test_source_reread_and_unretained_or_changed_facts_refuse(monkeypatch):
    instance, edition, context, *_ = harness(monkeypatch, drift=True)
    with pytest.raises(ScorecardSourceError, match="archived rendition"):
        instance.acquire_scorecard(edition, context)
    instance, edition, context, *_ = harness(monkeypatch, retention=False)
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        instance.acquire_scorecard(edition, context)
    instance, edition, context, *_ = harness(monkeypatch)
    changed = reader.FEWPDFReader(instance.qualified_observations + b" ", instance.retain_observations)
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        changed.acquire_scorecard(edition, context)
    with pytest.raises(ScorecardSourceError, match="private retention"):
        reader.acquire_scorecard(edition, context)


def test_repeated_and_historical_citations_keep_exact_offsets_and_context():
    record = {
        "description_text": "H.R. 7 and H.R. 7; House Joint Resolution 208 of the 92nd Congress. U.S. 2 is prose.",
        "grid_header_text": None,
        "roll_number_text": None,
    }
    references, occurrences = reader._references(record, "pdf:page=36;test", "test")
    assert [row["citation_text"] for row in references] == ["H.R. 7", "H.R. 7", "House Joint Resolution 208"]
    assert references[-1]["congress_text"] == "92"
    assert all(record["description_text"][row["start"] : row["end"]] == row["citation_text"] for row in occurrences)
