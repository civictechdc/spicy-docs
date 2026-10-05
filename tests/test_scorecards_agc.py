"""Synthetic AGC source boundaries and native aggregate/action-index semantics."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import agc
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/agc"


@pytest.fixture(autouse=True)
def synthetic_population(monkeypatch):
    monkeypatch.setattr(
        agc,
        "REVIEWED_COUNTS",
        {(c, h): (2 if h == "house" else 1, 2) for c in agc.CONGRESSES for h in ("house", "senate")},
    )


def bodies(congress):
    result = {agc.INDEX: (FIXTURE / "authority.html").read_bytes(), agc.STYLE: b"span.hide { display: none; }"}
    template = (FIXTURE / "table.html").read_text()
    options = "".join(
        f'<option value="{c}"' + (" selected" if c == congress else "") + f">{c}th Congress</option>"
        for c in agc.CONGRESSES
    )
    for chamber in ("house", "senate"):
        for kind in ("members", "key-votes"):
            headers = (
                ["MEMBER", "PARTY", "CHAMBER", "DISTRICT", "CURRENT", "LIFETIME"]
                if kind == "members"
                else ["BILL", "TITLE", "AGC", "RESULT"]
            )
            if kind == "members":
                ids = ["A100001", "B100002"] if chamber == "house" else ["C100003"]
                rows = []
                for i, native in enumerate(ids):
                    name = "Alpha" if i == 0 else "Beta"
                    cells = [
                        f'<span class="hide">{name}</span> Example {name}',
                        "R",
                        chamber.title(),
                        "AK - Senate" if chamber == "house" and i == 0 else "CA - At-Large",
                        "94%",
                        "72%",
                    ]
                    route = f"{agc.ORIGIN}/members-{chamber}/{native}?congress={congress}"
                    rows.append(
                        f"<tr onclick=\"document.location='{route}'\">"
                        + "".join("<td>" + v + "</td>" for v in cells)
                        + "</tr>"
                    )
            else:
                rows = []
                for i in range(2):
                    cells = [
                        "H.R.268",
                        f"Synthetic action {i + 1}",
                        "Yes" if i == 0 else "No",
                        "Cloture Motion Rejected",
                    ]
                    # The real 116th Senate source reuses one URL for two actions.
                    slug = "shared" if chamber == "senate" else f"action-{i + 1}"
                    route = f"{agc.ORIGIN}/key-votes-{chamber}/{slug}"
                    rows.append(
                        f"<tr onclick=\"document.location='{route}'\">"
                        + "".join("<td>" + v + "</td>" for v in cells)
                        + "</tr>"
                    )
            text = (
                template.replace("KIND", kind)
                .replace("CHAMBER", chamber)
                .replace("OPTIONS", options)
                .replace("HEADERS", "".join("<th>" + h + "</th>" for h in headers))
                .replace("ROWS", "".join(rows))
            )
            result[agc._url(kind, chamber, congress)] = text.encode()
    return result


def acquire(congress="119", *, mutate=None, reread=None, status=200, budget=12):
    first = bodies(congress)
    if mutate:
        mutate(first)
    second = dict(first)
    if reread:
        reread(second)
    calls = []
    seen = set()

    def fetch(url):
        selected = second if url in seen else first
        seen.add(url)
        return CapturedBodyResponse(
            url, url, status, "text/html" if url != agc.STYLE else "text/css", "2026-10-05T00:00:00Z", selected[url]
        )

    def capture(response, *, stage):
        calls.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(calls))}

    result = agc.acquire_scorecard(agc.edition(congress), ScorecardContext(fetch, capture, max_requests=budget))
    return result.tables, calls


def edit(values, operation, *, kind="members", chamber="house", congress="119"):
    url = agc._url(kind, chamber, congress)
    tree = BeautifulSoup(values[url], "html.parser")
    operation(tree)
    values[url] = str(tree).encode()


def test_complete_source_cohort_preserves_percentages_and_literal_identity_conflicts():
    tables, calls = acquire()
    assert len(calls) == 12
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_member_ratings"]) == 6
    member = tables["scorecard_members"][0]
    assert member["member_name"] == "Example Alpha"
    assert member["chamber_text"] == "House" and member["district"] == "Senate"
    assert json.loads(member["identifiers_json"]) == [{"scheme": "agc", "value": "A100001"}]
    assert json.loads(member["notes_text"])["native_sort_text"] == "Alpha"
    ratings = tables["scorecard_member_ratings"]
    assert [r["value_text"] for r in ratings[:2]] == ["94%", "72%"]
    assert [r["value_number"] for r in ratings[:2]] == ["94", "72"]
    assert all(r["is_primary"] is None and r["scale_text"] is None for r in tables["scorecard_metrics"])
    assert not tables["scorecard_metric_items"] and not tables["scorecard_member_item_results"]
    assert all(i["roll_number_text"] is None and i["session_text"] is None for i in tables["scorecard_items"])
    assert tables["scorecards"][0]["year_text"] is None
    assert tables["scorecard_snapshots"][0]["source_declared_counts_json"] == "{}"
    assert tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_repeated_bill_and_shared_detail_url_remain_distinct_source_items():
    tables, _ = acquire("116")
    items = [r for r in tables["scorecard_items"] if r["chamber_text"] == "Senate"]
    assert len({r["item_id"] for r in items}) == 2
    assert {r["publisher_item_id"] for r in items} == {"shared"}
    assert [r["publisher_position_text"] for r in items] == ["Yes", "No"]
    context = next(
        r for r in tables["scorecard_methodologies"] if r["methodology_id"] == "native-key-vote-index:senate"
    )
    assert json.loads(context["methodology_text"])["rows"][0]["values"][-1] == "Cloture Motion Rejected"


def test_source_keys_do_not_depend_on_table_order():
    before, _ = acquire()

    def reverse(tree):
        rows = tree.select("tbody > tr")
        for row in reversed(rows):
            tree.select_one("tbody").append(row.extract())

    after, _ = acquire(mutate=lambda b: (edit(b, reverse), edit(b, reverse, kind="key-votes", chamber="senate")))
    for table, field in (("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")):
        assert {r[field] for r in before[table]} == {r[field] for r in after[table]}


@pytest.mark.parametrize(
    "operation",
    [
        lambda t: t.select("tbody > tr")[-1].decompose(),
        lambda t: t.select("tbody > tr")[0].replace_with(t.select("tbody > tr")[1].__copy__()),
        lambda t: t.select_one("table").append(t.new_tag("tfoot")),
        lambda t: t.select_one("tbody > tr").append("Source exclusion note"),
        lambda t: t.select_one(".table-responsive").append("Source exclusion note"),
        lambda t: t.select_one("tbody > tr").__setitem__("data-note", "Source exclusion"),
        lambda t: t.select_one("td").__setitem__("colspan", "2"),
        lambda t: t.select_one("input[type='search']").__setitem__("value", "Example"),
        lambda t: t.body.append(t.new_tag("div", attrs={"class": "pagination"})),
    ],
)
def test_partial_filtered_or_unreviewed_native_tables_refuse(operation):
    with pytest.raises(ScorecardSourceError):
        acquire(mutate=lambda b: edit(b, operation))


@pytest.mark.parametrize(
    "kind,chamber,old,new",
    [
        ("members", "house", b"94%", b"93%"),
        ("members", "senate", b"Example Alpha", b"Changed Name"),
        ("key-votes", "house", b"Cloture Motion Rejected", b"Changed result"),
        ("key-votes", "senate", b"Synthetic action 1", b"Changed title"),
    ],
)
def test_stable_reread_checks_native_values_and_all_index_context(kind, chamber, old, new):
    with pytest.raises(ScorecardSourceError, match="reread"):
        acquire(
            reread=lambda b: b.__setitem__(
                agc._url(kind, chamber, "119"), b[agc._url(kind, chamber, "119")].replace(old, new)
            )
        )


@pytest.mark.parametrize(
    "url,old,new",
    [
        (agc.INDEX, b"Synthetic construction", b"Changed construction"),
        (agc.STYLE, b"none", b"block"),
    ],
)
def test_publisher_guide_and_name_display_are_selected_evidence(url, old, new):
    with pytest.raises(ScorecardSourceError):
        acquire(reread=lambda b: b.__setitem__(url, b[url].replace(old, new)))


@pytest.mark.parametrize("options", [{"status": 404}, {"status": 403}, {"budget": 11}])
def test_failure_does_not_produce_a_zero_scorecard_snapshot(options):
    with pytest.raises(ScorecardSourceError):
        acquire(**options)


def test_incomplete_html_and_unknown_edition_refuse():
    with pytest.raises(ScorecardSourceError, match="incomplete"):
        acquire(
            mutate=lambda b: b.__setitem__(
                agc._url("members", "house", "119"), b[agc._url("members", "house", "119")].replace(b"</html>", b"")
            )
        )
    with pytest.raises(ScorecardSourceError, match="selection"):
        agc.acquire_scorecard(replace(agc.edition("119"), year="2025"), None)
