"""Original HTML roster/profile fixtures, distinct actions and qualified weights."""

import json
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import club_for_growth as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

NAMES = {"E000001": "Example One", "E000002": "Example Two", "E000003": "Example Senator"}
ACTION_ROWS = [
    ("HR1", "First distinct action: H.R. 1", "Y", "A"),
    ("HR1", "Second distinct action: Amendment 2812 to H.R. 1", "N", "N"),
]


def roster(chamber):
    letter = reader.CHAMBERS[chamber][0]
    members = ["E000001", "E000002"] if chamber == "house" else ["E000003"]
    body = '<html><body><select name="yr"><option selected value="2025">2025</option></select>'
    body += f'<select name="chamber"><option selected value="{letter}">{chamber}</option></select>'
    body += '<select name="party"><option value="all">All Parties</option></select><select name="state"><option value="all">All States</option></select>'
    body += (
        '<table class="full-scorecard"><thead><tr>'
        + "".join("<th>" + name + "</th>" for name in reader.HEADERS)
        + '</tr></thead><tbody class="scorecard-body">'
    )
    for member in members:
        href = f"/scorecards/legislator/{member}/{NAMES[member].replace(' ', '-')}"
        score = "n.a." if member == "E000002" else "94%"
        fields = [
            "CA",
            "01" if chamber == "house" else "",
            "D",
            f'<a href="{href}">{NAMES[member]}</a>',
            "0" if score == "n.a." else "2",
            score,
            "80%",
            "",
        ]
        body += '<tr class="scorecard-row">' + "".join("<td>" + field + "</td>" for field in fields) + "</tr>"
        body += f'<tr class="expanded-data"><td><h3 class="member-name"><a href="{href}">{NAMES[member]}</a></h3><table class="member-scorecard"><tbody></tbody></table></td></tr>'
    return (body + "</tbody></table></body></html>\n<!-- source cache -->").encode()


def profile(member):
    score = "n.a." if member == "E000002" else "94%"
    values = [score.removesuffix("%"), "80", "0" if score == "n.a." else "2", "01"]
    html = f'<html><body><article class="candidate-profile"><h1 class="name">{NAMES[member]}</h1></article><dl class="about-candidate">'
    html += (
        "".join(
            "<dt>" + label + "</dt><dd>" + value + "</dd>"
            for label, value in zip(["2025 Score:", "lifetime:", "Rank:", "District:"], values, strict=True)
        )
        + "</dl>"
    )
    html += (
        '<section class="vote-scorecard"><div class="vote-year"><span class="year">2025</span><span class="score">'
        + score
        + "</span>"
    )
    html += (
        '<table class="vote-table"><thead><tr>'
        + "".join("<th>" + name + "</th>" for name in ["Title", "Description", "Club Position", "Rep. Position"])
        + "</tr></thead><tbody>"
    )
    rows = ACTION_ROWS[:1] if member == "E000002" else ACTION_ROWS
    html += "".join("<tr>" + "".join("<td>" + field + "</td>" for field in row) + "</tr>" for row in rows)
    return (html + "</tbody></table></div></section></body></html>").encode()


def context(*, mutation=None, status=200):
    index = (
        "<html><body>"
        + "".join(
            f'<a href="{url}">Source</a>' for url in [reader.METHOD, *reader.URLS.values(), *reader.PDFS.values()]
        )
        + "</body></html>"
    ).encode()
    method = b'<html><body><main><article><div class="entry-content">LEGISLATIVE ACTIONS CONSIDERED IN 2025: included 2 House votes and 2 Senate votes. Lifetime Score; relative importance; n.a. not applicable.</div></article></main></body></html>'
    bodies = {
        reader.INDEX: index,
        reader.METHOD: method,
        **{url: roster(chamber) for chamber, url in reader.URLS.items()},
        **{reader.PDFS[chamber]: b"%PDF-literal-" + chamber.encode() for chamber in reader.CHAMBERS},
    }
    bodies.update(
        {
            reader.INDEX.removesuffix("scorecards/")
            + f"scorecards/legislator/{member}/{name.replace(' ', '-')}/": profile(member)
            for member, name in NAMES.items()
        }
    )
    captures, reads = [], {}

    def fetch(url):
        reads[url] = reads.get(url, 0) + 1
        body = bodies[url]
        if mutation:
            body = mutation(url, body, reads[url])
        return CapturedBodyResponse(
            url,
            url,
            status,
            "application/pdf" if url in reader.PDFS.values() else "text/html",
            "2026-10-04T00:00:00Z",
            body,
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "club-" + str(len(captures))}

    return ScorecardContext(fetch, capture), captures


def test_complete_rosters_and_profiles_preserve_distinct_same_bill_actions():
    ctx, captures = context()
    assert reader.list_scorecards(ctx) == (reader.EDITION,)
    tables = reader.acquire_scorecard(reader.EDITION, ctx).tables
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_member_ratings"]) == 6
    assert len(tables["scorecard_items"]) == 4
    assert len(tables["scorecard_member_item_results"]) == 5
    house = [item for item in tables["scorecard_items"] if item["chamber_text"] == "House"]
    assert [item["title"] for item in house] == ["HR1", "HR1"]
    assert house[0]["item_id"] != house[1]["item_id"]
    assert any(ref["citation_text"] == "Amendment 2812" for ref in json.loads(house[1]["references_json"]))
    assert all(item["roll_number_text"] is None and item["congress_text"] is None for item in house)
    assert {row["value_text"] for row in tables["scorecard_member_ratings"]} == {"94%", "80%", "n.a."}
    assert (
        next(row for row in tables["scorecard_member_ratings"] if row["value_text"] == "n.a.")["value_number"] is None
    )
    assert all(row["metric_id"].endswith("annual") for row in tables["scorecard_metric_items"])
    assert all(row["weight_number"] is None for row in tables["scorecard_metric_items"])
    assert not any(response.content_type == "application/pdf" for response, _ in captures)


@pytest.mark.parametrize(
    "problem",
    [
        "filtered",
        "missing-detail",
        "duplicate-member",
        "unknown-grade",
        "truncated",
        "profile-score",
        "profile-item",
        "reread-change",
        "missing-year",
    ],
)
def test_partial_changed_or_ambiguous_source_facts_refuse(problem):
    def mutation(url, body, repeat):
        if url == reader.URLS["house"]:
            if problem == "filtered":
                return body.replace(b'<option value="all">All Parties', b'<option value="R">All Parties')
            if problem == "missing-detail":
                return body.replace(b'class="expanded-data"', b'class="missing-data"', 1)
            if problem == "duplicate-member":
                return body.replace(b"E000002", b"E000001")
            if problem == "unknown-grade":
                return body.replace(b"n.a.", b"A+")
            if problem == "truncated":
                return body.split(b"</html>")[0]
        if "/E000001/" in url:
            if problem == "profile-score":
                return body.replace(b"<dd>94</dd>", b"<dd>93</dd>")
            if problem == "reread-change" and repeat > 1:
                return body.replace(b"<td>A</td>", b"<td>Y</td>")
            if problem == "missing-year":
                return body.replace(b'<span class="year">2025', b'<span class="year">2024')
        if "/E000002/" in url and problem == "profile-item":
            return body.replace(b"First distinct action", b"Unknown action")
        return body

    ctx, _ = context(mutation=mutation)
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(reader.EDITION, ctx)


def qualified(monkeypatch):
    assets = {}
    mappings = []
    for chamber in reader.CHAMBERS:
        source = b"%PDF-literal-" + chamber.encode()
        monkeypatch.setitem(reader.SOURCE_SHA256, chamber, sha256(source).hexdigest())
        items = []
        for ordinal, (title, description, position, _) in enumerate(ACTION_ROWS, 1):
            record = {
                "title_text": "PDF " + description,
                "publisher_position_text": position,
                "weight_text": str(ordinal + 2),
                "weight_number_text": str(ordinal + 2),
            }
            items.append({"record": record, "evidence": {"physical_page": 1}})
            mappings.append(
                {
                    "chamber": chamber,
                    "html_ordinal": ordinal,
                    "pdf_ordinal": ordinal,
                    "html_title_text": title,
                    "raw_html_description_text": description,
                    "publisher_position_text": position,
                    "pdf_title_text": record["title_text"],
                    "pdf_points_text": record["weight_text"],
                }
            )
        assets[chamber] = json.dumps(
            {
                "format_version": "club-for-growth-qualified-header-facts/1",
                "source_sha256": reader.SOURCE_SHA256[chamber],
                "items": items,
            }
        ).encode()
        monkeypatch.setitem(reader.OBSERVATIONS_SHA256, chamber, sha256(assets[chamber]).hexdigest())
    crosswalk = json.dumps({"rows": mappings}).encode()
    monkeypatch.setattr(reader, "CROSSWALK_SHA256", sha256(crosswalk).hexdigest())
    return assets, crosswalk


def test_reviewed_pdf_weights_are_exact_source_attributed_and_privately_retained(monkeypatch):
    assets, crosswalk = qualified(monkeypatch)
    private = []

    def retain(document, body, *, stage):
        private.append((document, body, stage))
        return {"observation_id": str(uuid4())}

    adapter = reader.ClubForGrowthReader(assets, crosswalk, retain)
    ctx, _ = context()
    tables = adapter.acquire_scorecard(reader.EDITION, ctx).tables
    assert len(private) == 4
    assert [row["weight_text"] for row in tables["scorecard_metric_items"]] == ["3", "4", "3", "4"]
    assert all(
        row["source_url"] in reader.PDFS.values() and "observation=" in row["source_path"]
        for row in tables["scorecard_metric_items"]
    )
    assert all(row["contribution_number"] is None for row in tables["scorecard_member_item_results"])
    assert tables["scorecard_snapshots"][0]["parser_version"] == reader.WEIGHT_PARSER_VERSION


def test_semantic_pin_or_missing_private_retention_refuses_before_source_reads(monkeypatch):
    assets, crosswalk = qualified(monkeypatch)
    ctx, captures = context()
    with pytest.raises(ScorecardSourceError, match="retention"):
        reader.acquire_scorecard(reader.EDITION, ctx, qualified_items=assets, qualified_crosswalk=crosswalk)
    with pytest.raises(ScorecardSourceError, match="pins"):
        reader.acquire_scorecard(
            reader.EDITION,
            ctx,
            qualified_items=assets,
            qualified_crosswalk=crosswalk + b" ",
            retain_observations=lambda *a, **k: {},
        )
    assert not captures


def test_changed_original_pdf_refuses_qualified_weights(monkeypatch):
    assets, crosswalk = qualified(monkeypatch)
    ctx, _ = context(mutation=lambda url, body, count: body + b"changed" if url in reader.PDFS.values() else body)
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        reader.acquire_scorecard(
            reader.EDITION,
            ctx,
            qualified_items=assets,
            qualified_crosswalk=crosswalk,
            retain_observations=lambda *a, **k: {"observation_id": str(uuid4())},
        )


def test_http_failure_and_other_editions_refuse():
    ctx, _ = context(status=404)
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        reader.list_scorecards(ctx)
    ctx, _ = context()
    with pytest.raises(ScorecardSourceError, match="2025"):
        reader.acquire_scorecard(replace(reader.EDITION, year="2024"), ctx)
