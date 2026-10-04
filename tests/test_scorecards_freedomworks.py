"""Synthetic print editions exercise weights, exclusions, glyphs, citations and refusals."""

import json
from dataclasses import replace
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import freedomworks as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def response(body, url, status=200):
    return CapturedBodyResponse(url, url, status, "text/html; charset=utf-8", "2026-10-04T12:00:00+00:00", body)


@pytest.fixture
def spec(monkeypatch):
    original = next(s for s in reader.PRINT_EDITIONS if s.year == 2020 and s.chamber == "House")
    selected = replace(original, member_rows=2, item_count=3)
    monkeypatch.setattr(reader, "PRINT_EDITIONS", (selected,))
    return selected


def fixture(spec):
    descriptions = "".join(
        f'<div class="keyvote-description" rel="{n}" data-preferred="Nay" data-value="{n}">'
        f"<h4><strong>Key Vote {n}:</strong> "
        + ("Letter to Congress" if n == 3 else f"On H.R. 10 action {n}")
        + '</h4><div class="meta">'
        + (
            f'<span class="type"><a href="/bills/array?keyvote={1100 + n}&amp;tab=roll-call">Roll Call {20 + n}</a></span>'
            '<span class="bill"><a href="/bills/array">Array</a></span>'
            if n != 3
            else ""
        )
        + "</div>"
        + ('<div class="summary">Only signers are scored.</div>' if n == 3 else "")
        + '<div class="scored">"Nay" votes scored.</div></div>'
        for n in (1, 2, 3)
    )
    rows = "".join(
        f'<tr rel="{native_id}" class="neutral odd"><td class="flags"></td><td class="legislator">'
        f'<a href="/node/{native_id}"><span class="role">CA 2 - R</span>Smith</a></td>'
        '<td class="votes"><div class="offset"><a class="with" rel="1">✔</a>'
        '<a class="against" rel="2">✘</a><a class="ineligible" rel="3">⊘</a></div></td>'
        f'<td class="score">{score}</td></tr>'
        for native_id, score in ((10, "75"), (11, "N/A"))
    )
    return (
        "<html><title>Scorecards | Congressional Scorecard - FreedomWorks</title><body>"
        f'<div class="keyvotes-scorecard-header"><h2>{spec.edition.title}</h2><h3>{spec.congress}th Congress</h3>'
        '<div class="keyvotes-legend">'
        + "".join(f'<span class="label"><span class="swatch">{g}</span>{c}</span>' for c, g in reader.GLYPHS.items())
        + '</div></div><form id="keyvotes-scorecard-form" action="/keyvotes/house/2020/print">'
        '<select name="state"><option selected value="">Show All</option></select>'
        '<select name="party"><option selected value="">Show All</option></select></form>'
        '<div id="keyvotes-scoring"><h3>How Scoring Works</h3><p>We use a scale of 100</p>'
        '<div class="suppressed"><div class="leg" rel="11"><h5>Full Smith</h5><p>Too many votes missed</p></div>'
        '<div class="leg" rel="12"><h5>Other Smith</h5><p>Out of office</p></div></div></div>'
        '<div id="keyvotes-descriptions">' + descriptions + "</div>"
        '<table class="keyvotes-scorecard-table"><thead><th class="score">Score</th>'
        '<th class="vote-nums"><div class="offset"><a>1</a><a>2</a><a>3</a></div></th></thead><tbody>'
        + rows
        + '</tbody></table><div id="footer">FreedomWorks</div></body></html>'
    ).encode()


def acquire(spec, body, *, end=None, status=200):
    bodies = iter((body, body if end is None else end))
    context = ScorecardContext(
        lambda url: response(next(bodies), url, status), lambda response, stage: {"capture_id": str(uuid4())}
    )
    return reader.acquire_scorecard(spec.edition, context)


def test_literal_weights_letter_shape_exclusions_and_glyphs(spec):
    tables = acquire(spec, fixture(spec)).tables
    assert [r["value_text"] for r in tables["scorecard_member_ratings"]] == ["75", "N/A"]
    assert [r["value_number"] for r in tables["scorecard_member_ratings"]] == ["75", None]
    assert tables["scorecard_metrics"][0]["value_unit_text"] is None
    assert [r["weight_text"] for r in tables["scorecard_metric_items"]] == ["1", "2", "3"]
    assert tables["scorecard_items"][0]["bill_citation_text"] == "Array"
    assert tables["scorecard_items"][2]["roll_number_text"] is None
    assert tables["scorecard_items"][2]["item_kind_text"] == "Key Vote"
    assert tables["scorecard_items"][0]["publisher_item_id"] == "1101"
    assert tables["scorecard_items"][2]["publisher_item_id"] is None
    assert any(
        r.get("bill_citation_text") == "H.R. 10" for r in json.loads(tables["scorecard_items"][0]["references_json"])
    )
    assert [r["member_name"] for r in tables["scorecard_members"]] == ["Smith", "Smith", "Other Smith"]
    assert len(tables["scorecard_member_ratings"]) == 2
    assert len(tables["scorecard_member_item_results"]) == 6
    assert {r["action_text"] for r in tables["scorecard_member_item_results"]} == {"✔", "✘", "⊘"}
    assert all(r["contribution_number"] is None for r in tables["scorecard_member_item_results"])
    assert all(r["source_url"] == spec.edition.source_url for rows in tables.values() for r in rows)


def test_na_normalizes_native_value_and_status_preserving_literal(spec):
    tables = acquire(spec, fixture(spec).replace(b">N/A<", b">NA<")).tables
    row = tables["scorecard_member_ratings"][1]
    assert row["value_text"] == row["value_status_text"] == "N/A"
    assert '"native_score": "NA"' in row["notes_text"]


def test_contradictory_narrative_bill_citations_remain_separate(spec):
    body = fixture(spec).replace(b"Only signers are scored.", b"S. 1297 and S. 1287 are different source citations.")
    row = acquire(spec, body).tables["scorecard_items"][2]
    assert [r["bill_citation_text"] for r in json.loads(row["references_json"])] == ["S. 1297", "S. 1287"]
    assert row["bill_citation_text"] is None and row["roll_number_text"] is None


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (b'<div id="footer">FreedomWorks</div>', b""),
        (b"2020 House Key Votes", b"2021 House Key Votes"),
        (b"116th Congress", b"117th Congress"),
        (b'value="">Show All', b'value="CA">California'),
        (b'data-value="3"', b'data-value="-1"'),
        (b'data-preferred="Nay"', b'data-preferred="Present"'),
        (b'rel="11" class="neutral', b'rel="10" class="neutral'),
        (b'href="/node/10"', b'href="/node/99"'),
        (b'class="with"', b'class="unknown"'),
        ("✔".encode(), "✓".encode()),
        (b"<a>3</a>", b"<a>4</a>"),
        (b"Roll Call 21", b"Roll Call unknown"),
        (b'"Nay" votes scored.', b'"Yea" votes scored.'),
        (b'<td class="score">75</td>', b'<td class="score"></td>'),
        (b'<a class="with" rel="1">', b'<a class="with" rel="2">'),
    ],
)
def test_drift_and_missing_fields_refuse(spec, before, after):
    body = fixture(spec)
    changed = body.replace(before, after)
    assert changed != body
    with pytest.raises(ScorecardSourceError):
        acquire(spec, changed)


def test_changed_reread_refuses(spec):
    body = fixture(spec)
    with pytest.raises(ScorecardSourceError, match="changed"):
        acquire(spec, body, end=body.replace(b">75<", b">76<"))


@pytest.mark.parametrize("status", [404, 500])
def test_failed_acquisition_cannot_be_empty_success(spec, status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        acquire(spec, fixture(spec), status=status)


def test_empty_and_truncated_sources_refuse(spec):
    for body in (b"", fixture(spec)[:500]):
        with pytest.raises(ScorecardSourceError):
            acquire(spec, body)


def test_unknown_edition_refuses_before_fetch(spec):
    called = []

    def forbidden_fetch(url):
        called.append(url)
        raise AssertionError("unknown edition fetched")

    context = ScorecardContext(forbidden_fetch, lambda response, stage: {})
    with pytest.raises(ScorecardSourceError, match="not been shape-qualified"):
        reader.acquire_scorecard(replace(spec.edition, year="2024"), context)
    assert called == []


def test_missing_member_row_with_intact_footer_refuses(spec):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(fixture(spec), "html.parser")
    soup.select("tbody tr")[0].decompose()
    with pytest.raises(ScorecardSourceError):
        acquire(spec, str(soup).encode())


def test_native_ids_are_stable_across_opaque_receipts(spec):
    first = acquire(spec, fixture(spec)).tables
    second = acquire(spec, fixture(spec)).tables
    for table, field in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        assert [r[field] for r in first[table]] == [r[field] for r in second[table]]


def test_index_reconciles_full_advertised_family_and_rejects_empty():
    body = (
        "<title>Congressional Scorecard - FreedomWorks</title>"
        + "".join(
            f'<a href="/keyvotes/{s.chamber.lower()}/{s.year}">{s.year}: {s.congress}th Congress</a>'
            for s in reader.PRINT_EDITIONS
        )
    ).encode()
    context = ScorecardContext(lambda url: response(body, url), lambda response, stage: {"capture_id": str(uuid4())})
    assert reader.list_scorecards(context) == tuple(s.edition for s in reader.PRINT_EDITIONS)
    empty = ScorecardContext(
        lambda url: response(b"<title>FreedomWorks</title>", url), lambda response, stage: {"capture_id": str(uuid4())}
    )
    with pytest.raises(ScorecardSourceError, match="index"):
        reader.list_scorecards(empty)


def test_source_scale_statement_is_preserved_without_a_conversion(spec):
    body = fixture(spec).replace(b"We use a scale of 100", b"We use a scale of 200")
    result = acquire(spec, body).tables
    assert result["scorecard_metrics"][0]["scale_text"] == "We use a scale of 200"
    assert "We use a scale of 200" in result["scorecard_methodologies"][0]["methodology_text"]
    assert result["scorecard_member_ratings"][0]["value_text"] == "75"
    assert result["scorecard_member_ratings"][0]["value_number"] == "75"


@pytest.mark.parametrize("statement", [b"Unknown source scale", b"We use a scale of 100. We use a scale of 200"])
def test_missing_or_ambiguous_source_scale_refuses(spec, statement):
    body = fixture(spec).replace(b"We use a scale of 100", statement)
    with pytest.raises(ScorecardSourceError):
        acquire(spec, body)


def test_original_2011_senate_multiple_narrative_shape_survives(spec):
    # Short source phrases reproduce the two sibling summary blocks. The
    # private full-original qualification separately verifies both narratives.
    blocks = (
        b'<div class="summary"><span class="prefix">Key Vote:</span>'
        b"<p>This amendment would limit spending under the federal highway funding bill.</p></div>"
        b'<div class="summary"><span class="prefix">Bill:</span>'
        b"<p>Davis-Bacon wage requirements.</p></div>"
    )
    body = fixture(spec).replace(b'<div class="summary">Only signers are scored.</div>', blocks)
    result = acquire(spec, body).tables
    method = next(row for row in result["scorecard_methodologies"] if row["methodology_id"] == "native-item-3")
    native = json.loads(method["methodology_text"])
    summaries = native["summary_occurrences"]
    assert len(summaries) == 2
    assert native["summary"] == summaries[0]["text"]
    assert "highway funding bill" in summaries[0]["text"]
    assert "Davis-Bacon wage requirements" in summaries[1]["text"]
    assert [block["prefixes"][0]["text"] for block in summaries] == ["Key Vote:", "Bill:"]
    assert [block["attributes"] for block in summaries] == [{"class": ["summary"]}, {"class": ["summary"]}]
    assert [block["source_path"] for block in summaries] == [
        "html:#keyvotes-descriptions/.keyvote-description[rel=3]/.summary[0]",
        "html:#keyvotes-descriptions/.keyvote-description[rel=3]/.summary[1]",
    ]
    assert len(result["scorecard_items"]) == spec.item_count
    assert len(result["scorecard_member_item_results"]) == spec.member_rows * spec.item_count


def native_item(tables, ordinal):
    method = next(row for row in tables["scorecard_methodologies"] if row["methodology_id"] == f"native-item-{ordinal}")
    return json.loads(method["methodology_text"])


def test_original_explicit_amendment_and_concurrent_resolution_shapes_are_typed(spec):
    body = fixture(spec).replace(b"On H.R. 10 action 1", b"On H.R. 10 action 1: H.Amdt. 65 to H.Con.Res. 95")
    tables = acquire(spec, body).tables
    item = tables["scorecard_items"][0]
    refs = [r for r in json.loads(item["references_json"]) if r["kind"] != "publisher_url"]
    assert [(r["kind"], r["citation_text"]) for r in refs] == [
        ("bill", "H.R. 10"),
        ("amendment", "H.Amdt. 65"),
        ("bill", "H.Con.Res. 95"),
    ]
    assert refs[1]["amendment_citation_text"] == "H.Amdt. 65" and refs[2]["bill_citation_text"] == "H.Con.Res. 95"
    assert item["bill_citation_text"] == "Array" and item["roll_number_text"] == "21"
    native = native_item(tables, 1)
    assert native["summary"] is None
    occurrences = native["citation_occurrences"]
    assert [o["occurrence_id"] for o in occurrences] == [r["occurrence_id"] for r in refs]
    for occurrence in occurrences:
        assert native["heading"][occurrence["start"] : occurrence["end"]] == occurrence["citation_text"]
        assert occurrence["source_text_field"] == "heading"
        assert occurrence["offset_basis"] == "unicode_characters_in_retained_normalized_native_text"
        assert occurrence["source_path"].endswith("/h4")
    assert [o["rule"] for o in occurrences] == [reader.BILL_RULE, reader.AMENDMENT_RULE, reader.BILL_RULE]
    assert all("congress_text" not in r and "roll_number_text" not in r for r in refs)


def test_period_less_labels_are_typed_and_misspellings_stay_literal(spec):
    heading = b"On H.R. 10 action 1: H.J. Res 37, S.Amdt 19, H.Admt. 713 and S.C.Res. 18"
    tables = acquire(spec, fixture(spec).replace(b"On H.R. 10 action 1", heading)).tables
    refs = [r for r in json.loads(tables["scorecard_items"][0]["references_json"]) if r["kind"] != "publisher_url"]
    assert [(r["kind"], r["citation_text"]) for r in refs] == [
        ("bill", "H.R. 10"),
        ("bill", "H.J. Res 37"),
        ("amendment", "S.Amdt 19"),
    ]


def test_every_summary_block_is_read_for_bills(spec):
    blocks = b'<div class="summary">Key Vote: none.</div><div class="summary">Bill: H.R. 5 and S. 7.</div>'
    body = fixture(spec).replace(b'<div class="summary">Only signers are scored.</div>', blocks)
    tables = acquire(spec, body).tables
    occurrences = native_item(tables, 3)["citation_occurrences"]
    assert [(o["citation_text"], o["source_text_field"]) for o in occurrences] == [
        ("H.R. 5", "summary_occurrences[1].text"),
        ("S. 7", "summary_occurrences[1].text"),
    ]


def test_the_single_score_states_no_primary_designation(spec):
    metrics = acquire(spec, fixture(spec)).tables["scorecard_metrics"]
    assert [(r["metric_id"], r["name"], r["is_primary"]) for r in metrics] == [("score", "Score", None)]
    assert metrics[0]["methodology_id"] == "native-scoring" and metrics[0]["period_text"] == spec.edition.title


def test_repeated_references_and_all_summary_blocks_keep_distinct_spans(spec):
    first = '<div class="summary"><span class="prefix">Key Vote:</span> S.Amdt. 32 and S.Amdt. 32.</div>'
    second = '<div class="summary"><span class="prefix">Bill:</span> S.Con.Res.3 and S.Amdt. 32.</div>'
    body = fixture(spec).replace(b'<div class="summary">Only signers are scored.</div>', (first + second).encode())
    tables = acquire(spec, body).tables
    item = tables["scorecard_items"][2]
    native = native_item(tables, 3)
    refs = json.loads(item["references_json"])
    assert [r["citation_text"] for r in refs] == ["S.Amdt. 32", "S.Amdt. 32", "S.Con.Res.3", "S.Amdt. 32"]
    assert [o["source_text_field"] for o in native["citation_occurrences"]] == [
        "summary_occurrences[0].text",
        "summary_occurrences[0].text",
        "summary_occurrences[1].text",
        "summary_occurrences[1].text",
    ]
    assert len({r["occurrence_id"] for r in refs}) == 4
    for occurrence, reference in zip(native["citation_occurrences"], refs, strict=True):
        index = 0 if "[0]" in occurrence["source_text_field"] else 1
        text = native["summary_occurrences"][index]["text"]
        assert text[occurrence["start"] : occurrence["end"]] == reference["citation_text"]
        assert occurrence["source_path"] == native["summary_occurrences"][index]["source_path"]
    assert native["citation_occurrences"][0]["start"] < native["citation_occurrences"][1]["start"]
    assert item["roll_number_text"] is None and item["bill_citation_text"] is None
    assert item["item_kind_text"] == "Key Vote"


@pytest.mark.parametrize(
    "prose",
    [
        "Amendment (#32), amendment 65, Amdt. H 904, and a concurrent resolution.",
        "XH.Amdt. 65 U.S.Amdt. 65 U. S.Amdt. 65 H.Amdt.65a H.Con.Res.95a",
        "CLAUSE S. Con. Res. 2(N) and H.Amdt. 65(a)",
    ],
)
def test_ambiguous_prose_and_partial_identifier_lookalikes_are_not_typed(spec, prose):
    body = fixture(spec).replace(b"Only signers are scored.", prose.encode())
    tables = acquire(spec, body).tables
    assert json.loads(tables["scorecard_items"][2]["references_json"]) == []
    assert native_item(tables, 3).get("citation_occurrences", []) == []


def test_only_second_narrative_citation_drift_refuses_complete_reread(spec):
    blocks = b'<div class="summary">Key Vote: H.Amdt. 65.</div><div class="summary">Bill: H.Con.Res. 95.</div>'
    body = fixture(spec).replace(b'<div class="summary">Only signers are scored.</div>', blocks)
    with pytest.raises(ScorecardSourceError, match="changed"):
        acquire(spec, body, end=body.replace(b"H.Con.Res. 95", b"H.Con.Res. 96"))
