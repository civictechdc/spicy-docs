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
SYNTHETIC_PAST_SCORES = {
    ("house", "118", "P000197"): (("119th", "20%"), ("105th and Prior", "35%")),
    ("house", "119", "P000197"): (("118th", "40%"), ("105th and Prior", "35%")),
    ("house", "119", "B001323"): (),
    ("senate", "119", "C001098"): (("118th", "75%"), ("113th", "45%")),
}


@pytest.fixture(autouse=True)
def synthetic_population(monkeypatch):
    monkeypatch.setattr(
        agc,
        "REVIEWED_COUNTS",
        {(c, h): (2 if h == "house" else 1, 2) for c in agc.CONGRESSES for h in ("house", "senate")},
    )
    monkeypatch.setattr(
        agc,
        "PROFILE_PAST_SCORE_PERIODS",
        {selection: tuple(period for period, _ in rows) for selection, rows in SYNTHETIC_PAST_SCORES.items()},
    )
    monkeypatch.setattr(agc, "PROFILE_SPONSORSHIP_COUNTS", dict.fromkeys(agc.PROFILE_SPONSORSHIP_COUNTS, 2))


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


def acquire_key_vote(*, mutate=None, reread=None, reader=agc):
    selected = agc.key_vote_edition()
    first = bodies("119")
    index_url = agc._url("key-votes", "senate", "119")
    tree = BeautifulSoup(first[index_url], "html.parser")
    row = tree.select_one("tbody tr")
    assert row is not None
    row["onclick"] = "document.location='" + selected.source_url + "'"
    for cell, text in zip(row.select("td"), ["H.R.1", selected.title, "Yes", "Passed"], strict=True):
        cell.string = text
    first[index_url] = str(tree).encode()
    first[selected.source_url] = (FIXTURE / "key-vote.html").read_bytes()
    if mutate:
        mutate(first)
    second = dict(first)
    if reread:
        reread(second)
    calls = []
    seen = set()

    def fetch(url):
        value = second if url in seen else first
        seen.add(url)
        return CapturedBodyResponse(url, url, 200, "text/html", "2026-10-19T00:00:00Z", value[url])

    def capture(response, *, stage):
        calls.append((response, stage))
        return {"capture_id": "synthetic-detail-" + str(len(calls))}

    result = reader.acquire_scorecard(selected, ScorecardContext(fetch, capture, max_requests=8))
    return result.tables, calls


def edit_key_vote(values, operation):
    url = agc.key_vote_edition().source_url
    tree = BeautifulSoup(values[url], "lxml")
    operation(tree)
    values[url] = str(tree).encode()


def test_selected_key_vote_preserves_metric_free_actions_and_native_party_totals():
    tables, calls = acquire_key_vote()
    assert len(calls) == 8
    assert len(tables["scorecard_items"]) == 1
    assert not tables["scorecard_metrics"] and not tables["scorecard_metric_items"]
    assert not tables["scorecard_member_ratings"]
    results = tables["scorecard_member_item_results"]
    assert [row["action_text"] for row in results] == ["Yes", "No", "No", "No"]
    assert all(row["metric_id"] is None and row["result_text"] is None for row in results)
    member = tables["scorecard_members"][0]
    assert member["member_name"] == "Example Alpha"
    assert json.loads(member["identifiers_json"]) == [{"scheme": "agc", "value": "A100001"}]
    item = tables["scorecard_items"][0]
    assert item["publisher_position_text"] == "Yes" and item["roll_number_text"] is None
    declared = json.loads(tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert declared["party_tallies"][-1] == ["total", "1", "3", "0", "0"]
    assert "selected Senate H.R.1 item only" in tables["scorecard_snapshots"][0]["rendition_selection_rule"]


@pytest.mark.parametrize(
    "operation",
    [
        lambda t: t.select("#myTable tbody tr")[-1].decompose(),
        lambda t: t.select("#myTable tbody tr")[-1].replace_with(t.select("#myTable tbody tr")[0].__copy__()),
        lambda t: t.select_one("#myTable tbody tr").__setitem__(
            "onclick", "document.location='https://agcscorecard.voxara.net/members-senate/A100001?congress=118'"
        ),
        lambda t: setattr(t.select_one("#myTable tbody tr td:nth-of-type(5)"), "string", "No"),
        lambda t: setattr(t.select_one("#myTable tbody tr td:nth-of-type(2)"), "string", "Hidden exclusion"),
        lambda t: setattr(t.select_one("#myTables tbody tr td:nth-of-type(2)"), "string", "2"),
        lambda t: setattr(t.select_one("h4"), "string", "A different bill"),
        lambda t: t.select_one("#myTable").append(t.new_tag("tfoot")),
        lambda t: t.select_one("#myTable tbody tr").__setitem__("data-note", "Unreviewed"),
        lambda t: t.select_one("#myTables tbody tr").decompose(),
    ],
)
def test_selected_key_vote_refuses_incomplete_mismatched_or_unreviewed_grids(operation):
    with pytest.raises(ScorecardSourceError):
        acquire_key_vote(mutate=lambda bodies: edit_key_vote(bodies, operation))


def test_selected_key_vote_refuses_missing_or_ambiguous_index_binding():
    def change_index(values):
        url = agc._url("key-votes", "senate", "119")
        values[url] = values[url].replace(b"One Big Beautiful Bill Act", b"Changed action")

    with pytest.raises(ScorecardSourceError, match="native index"):
        acquire_key_vote(mutate=change_index)


def test_selected_key_vote_refuses_changed_detail_on_reread():
    with pytest.raises(ScorecardSourceError, match="reread"):
        acquire_key_vote(
            reread=lambda values: edit_key_vote(
                values, lambda t: setattr(t.select_one("div.h5"), "string", "Changed explanation")
            )
        )


def test_selected_key_vote_names_optional_parser_requirement(monkeypatch):
    import bs4

    original = bs4.builder.builder_registry.lookup

    def unavailable(*features):
        return None if "lxml" in features else original(*features)

    monkeypatch.setattr(bs4.builder.builder_registry, "lookup", unavailable)
    with pytest.raises(ScorecardSourceError, match=r"html,reconstruct"):
        acquire_key_vote()


def test_selected_key_vote_reread_allows_sorting_ties_with_primary_locators_preserved():
    def reverse(tree):
        body = tree.select_one("#myTable tbody")
        for row in reversed(body.select("tr")):
            body.append(row.extract())

    tables, _ = acquire_key_vote(reread=lambda values: edit_key_vote(values, reverse))
    first = tables["scorecard_members"][0]
    assert first["publisher_member_id"] == "A100001"
    assert first["source_path"] == "#myTable > tbody > tr:nth-of-type(1)"


def test_selected_key_vote_named_reader_binds_evidence_version_and_exact_scope():
    reader = agc.AgcKeyVoteReader()
    tables, _ = acquire_key_vote(reader=reader)
    assert reader.parser_version == tables["scorecard_snapshots"][0]["parser_version"] == "agc-selected-key-vote/1"
    assert reader.list_scorecards(None) == (agc.key_vote_edition(),)
    with pytest.raises(ScorecardSourceError, match="exact qualified selection"):
        reader.acquire_scorecard(agc.edition("119"), None)


def acquire_profile(
    selection=("house", "119", "P000197"), *, mutate=None, named=False, past_scores=False, sponsorships=False
):
    chamber, congress, member_id = selection
    factory = agc.profile_past_score_edition if past_scores else agc.profile_vote_edition
    if sponsorships:
        factory = agc.profile_sponsorship_edition
    selected = factory(*selection)
    values = bodies(congress)
    members_url = agc._url("members", chamber, congress)
    values[members_url] = values[members_url].replace(
        b"A100001" if chamber == "house" else b"C100003", member_id.encode()
    )
    index = BeautifulSoup(values[agc._url("key-votes", chamber, congress)], "html.parser")
    rows = []
    for number, row in enumerate(index.select("tbody > tr")):
        fields = [node.get_text(strip=True) for node in row.select("td")]
        fields.insert(3, "Yes" if number == 0 else "No")
        cells = "".join(
            ("<td>" if i < 2 else '<td class="text-center">') + field + "</td>" for i, field in enumerate(fields)
        )
        rows.append(
            f'<tr class="noncurrent" scope="row" style="cursor:pointer" onclick="{row["onclick"]}">{cells}</tr>'
        )
    values[selected.source_url] = (
        (FIXTURE / "profile-votes.html")
        .read_text()
        .replace(
            "PAST_ROWS",
            "".join(
                f"<tr><td>{period}</td><td>{value}</td></tr>" for period, value in SYNTHETIC_PAST_SCORES[selection]
            ),
        )
        .replace("ROWS", "".join(rows))
        .replace("STATE", "AK" if chamber == "house" else "CA")
        .replace("NATIVE_CHAMBER", "U.S. House of Representatives" if chamber == "house" else "U.S. Senate")
        .encode()
    )
    if sponsorships:
        tree = BeautifulSoup(values[selected.source_url], "lxml")
        section = BeautifulSoup(
            (FIXTURE / "profile-sponsorships.html")
            .read_text()
            .replace("BILL_PREFIX", "H.R." if chamber == "house" else "S.")
            .replace("DETAIL_PREFIX", "hr" if chamber == "house" else "s")
            .replace("CHAMBER", chamber),
            "lxml",
        ).select_one("section.voting-record")
        tree.select_one("#sponsorships").find_parent("section", class_="voting-record").replace_with(section)
        values[selected.source_url] = str(tree).encode()
    if mutate:
        mutate(values, selected)
    calls = []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(url, url, 200, "text/html", "2026-10-05T02:00:00Z", values[url])

    context = ScorecardContext(
        fetch, lambda response, stage: {"capture_id": "profile-" + str(len(calls))}, max_requests=5
    )
    reader = (agc.AgcProfilePastScoreReader() if past_scores else agc.AgcProfileVoteReader()) if named else agc
    if sponsorships and named:
        reader = agc.AgcProfileSponsorshipReader()
    return reader.acquire_scorecard(selected, context).tables, calls


@pytest.mark.parametrize("selection", agc.PROFILE_VOTE_SELECTIONS)
def test_selected_profile_votes_bind_all_index_items_without_scores_or_repeated_capture(selection):
    tables, calls = acquire_profile(selection, named=True)
    scorecard = tables["scorecards"][0]
    assert scorecard["scorecard_id"] == agc.profile_vote_edition(*selection).scorecard_id
    assert scorecard["publisher_edition_key"] is None
    native = BeautifulSoup((FIXTURE / "profile-votes.html").read_text(), "lxml")
    assert [heading.get_text() for heading in native.select(scorecard["source_path"])] == ["Voting Record"]
    member = tables["scorecard_members"][0]
    assert member["publisher_member_id"] == selection[2]
    assert member["period_text"] == selection[1] + "th Congress"
    assert [row["action_text"] for row in tables["scorecard_member_item_results"]] == ["Yes", "No"]
    assert len({row["item_id"] for row in tables["scorecard_items"]}) == 2
    assert all(row["congress_text"] == selection[1] for row in tables["scorecard_items"])
    assert all(
        row[field] is None
        for row in tables["scorecard_member_item_results"]
        for field in ("metric_id", "result_text", "contribution_text", "counts_toward_metric")
    )
    assert (
        not tables["scorecard_metrics"]
        and not tables["scorecard_member_ratings"]
        and not tables["scorecard_metric_items"]
    )
    assert len(calls) == len(set(calls)) == 5
    snapshot = tables["scorecard_snapshots"][0]
    assert snapshot["parser_version"] == agc.PROFILE_VOTE_PARSER_VERSION
    assert snapshot["observed_at"] == "2026-10-05T02:00:00Z"
    assert "One retained profile observation" in snapshot["completeness_rule"]
    if selection[0] == "house":
        assert member["district"] == "Senate"
        context = next(
            row
            for row in tables["scorecard_methodologies"]
            if row["methodology_id"] == "selected-profile-voting-record"
        )
        assert json.loads(context["methodology_text"])["native_affiliation_text"] == "Republican | AK - 11"


def edit_profile(values, selected, operation):
    tree = BeautifulSoup(values[selected.source_url], "lxml")
    operation(tree)
    values[selected.source_url] = str(tree).encode()


@pytest.mark.parametrize(
    "operation",
    [
        lambda t: t.select("#myTable tbody tr")[-1].decompose(),
        lambda t: t.select("#myTable tbody tr")[-1].replace_with(t.select_one("#myTable tbody tr").__copy__()),
        lambda t: setattr(t.select_one(".main-bio h2"), "string", "Another member"),
        lambda t: setattr(t.select_one(".main-bio h3"), "string", "U.S. Senate"),
        lambda t: setattr(t.select_one("#myTable td"), "string", "H.R.999"),
        lambda t: setattr(t.select("#myTable td")[2], "string", "Changed position"),
        lambda t: setattr(t.select("#myTable td")[3], "string", "Unreviewed action"),
        lambda t: setattr(t.select("#myTable td")[4], "string", "Changed outcome"),
        lambda t: t.select_one("#myTable").append(t.new_tag("tfoot")),
        lambda t: t.select_one("#home > section").append("Exclusion note"),
        lambda t: t.body.append(t.new_tag("a", attrs={"rel": "next"})),
    ],
)
def test_profile_missing_ambiguous_or_changed_source_shapes_refuse(operation):
    with pytest.raises(ScorecardSourceError):
        acquire_profile(mutate=lambda values, selected: edit_profile(values, selected, operation))


def test_profile_requires_exact_native_member_route_and_qualified_selection():
    def change_period(values, selected):
        url = agc._url("members", "house", "119")
        values[url] = values[url].replace(b"P000197?congress=119", b"P000197?congress=118")

    with pytest.raises(ScorecardSourceError):
        acquire_profile(mutate=change_period)
    with pytest.raises(ScorecardSourceError, match="not been qualified"):
        agc.profile_vote_edition("house", "119", "Z999999")
    with pytest.raises(ScorecardSourceError, match="exact qualified"):
        agc.AgcProfileVoteReader().acquire_scorecard(
            replace(agc.profile_vote_edition("house", "119", "P000197"), congress="118"), None
        )


@pytest.mark.parametrize("selection", SYNTHETIC_PAST_SCORES)
def test_profile_past_scores_keep_explicit_periods_without_historical_identity_inference(selection):
    tables, calls = acquire_profile(selection, past_scores=True, named=True)
    scorecard = tables["scorecards"][0]
    assert scorecard["publisher_edition_key"] is None
    assert scorecard["congress_text"] is None and scorecard["chamber_scope_text"] is None
    assert scorecard["title"] == scorecard["edition_label_text"] == "Past Scores"
    assert len(calls) == len(set(calls)) == 4
    assert not any("key-votes" in url for url in calls)
    snapshot = tables["scorecard_snapshots"][0]
    assert snapshot["observed_at"] == "2026-10-05T02:00:00Z"
    assert snapshot["parser_version"] == agc.PROFILE_PAST_SCORE_PARSER_VERSION
    assert json.loads(snapshot["source_declared_counts_json"]) == {}
    member = tables["scorecard_members"][0]
    assert member["publisher_member_id"] == selection[2]
    assert json.loads(member["identifiers_json"]) == [{"scheme": "agc", "value": selection[2]}]
    assert all(member[field] is None for field in ("party", "state", "district", "chamber_text", "period_text"))
    metrics = tables["scorecard_metrics"]
    ratings = tables["scorecard_member_ratings"]
    assert [
        (metric["period_text"], rating["value_text"]) for metric, rating in zip(metrics, ratings, strict=True)
    ] == list(SYNTHETIC_PAST_SCORES[selection])
    assert all(metric["name"] == "Session Score" and metric["value_unit_text"] == "%" for metric in metrics)
    assert all(
        metric[field] is None
        for metric in metrics
        for field in ("chamber_text", "cohort_text", "is_primary", "scale_text")
    )
    for number, (metric, rating) in enumerate(zip(metrics, ratings, strict=True), 1):
        assert metric["metric_id"] == rating["metric_id"]
        assert rating["publisher_member_key"] == member["publisher_member_key"]
        assert metric["source_path"].endswith(f"#myTables > tbody > tr:nth-of-type({number}) > td:nth-of-type(1)")
        assert rating["source_path"].endswith(f"#myTables > tbody > tr:nth-of-type({number}) > td:nth-of-type(2)")
        assert str(rating["value_number"]) == rating["value_text"].removesuffix("%")
    assert not any(
        tables[table]
        for table in (
            "scorecard_items",
            "scorecard_metric_items",
            "scorecard_metric_components",
            "scorecard_member_item_results",
        )
    )
    native = BeautifulSoup(
        (FIXTURE / "profile-votes.html")
        .read_text()
        .replace("STATE", "AK" if selection[0] == "house" else "CA")
        .replace("NATIVE_CHAMBER", "U.S. House of Representatives" if selection[0] == "house" else "U.S. Senate"),
        "lxml",
    )
    assert [node.get_text() for node in native.select(scorecard["source_path"])] == ["Past Scores"]
    context = next(
        row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "selected-profile-past-scores"
    )
    located = native.select(context["source_path"])
    assert len(located) == 2
    located_text = " ".join(node.get_text(" ", strip=True) for node in located)
    facts = json.loads(context["methodology_text"])
    assert all(
        facts[field] in located_text
        for field in ("native_name", "native_affiliation_text", "native_chamber_text", "tab")
    )
    assert all(label in located_text for label in facts["headers"])
    if not SYNTHETIC_PAST_SCORES[selection]:
        assert json.loads(context["methodology_text"])["rows"] == []


@pytest.mark.parametrize(
    "operation",
    [
        lambda s: s.select_one("#myTables").decompose(),
        lambda s: s.select_one("#myTables tbody tr").decompose(),
        lambda s: s.select_one("#myTables tbody").append(s.select_one("#myTables tbody tr").__copy__()),
        lambda s: setattr(s.select_one("#myTables th"), "string", "Year"),
        lambda s: setattr(s.select_one("#myTables td"), "string", "105th"),
        lambda s: setattr(s.select_one("#myTables td:nth-of-type(2)"), "string", "101%"),
        lambda s: setattr(s.select_one("#myTables td:nth-of-type(2)"), "string", "35"),
        lambda s: setattr(s.select_one('a[href="#menu1"]'), "string", "Lifetime Scores"),
        lambda s: s.select_one("#myTables td").attrs.update(title="Unqualified detail"),
        lambda s: setattr(s.select_one(".main-bio h2"), "string", "Wrong Member"),
    ],
)
def test_profile_past_scores_refuse_changed_scope_or_unreviewed_rows(operation):
    def change(values, selected):
        native = BeautifulSoup(values[selected.source_url], "lxml")
        operation(native)
        values[selected.source_url] = str(native).encode()

    with pytest.raises(ScorecardSourceError):
        acquire_profile(past_scores=True, mutate=change)


def test_profile_past_scores_exact_selection_and_public_dispatch():
    assert acquire_profile(past_scores=True)[0]["scorecard_member_ratings"]
    with pytest.raises(ScorecardSourceError):
        agc.AgcProfilePastScoreReader().acquire_scorecard(
            replace(agc.profile_past_score_edition("house", "119", "P000197"), congress="119"), None
        )
    with pytest.raises(ScorecardSourceError):
        agc.profile_past_score_edition("house", "119", "Z999999")


def test_empty_profile_past_scores_refuses_an_unqualified_new_rating():
    def change(values, selected):
        native = BeautifulSoup(values[selected.source_url], "lxml")
        row = BeautifulSoup("<tr><td>118th</td><td>0%</td></tr>", "html.parser").tr
        native.select_one("#myTables tbody").append(row)
        values[selected.source_url] = str(native).encode()

    with pytest.raises(ScorecardSourceError):
        acquire_profile(("house", "119", "B001323"), past_scores=True, mutate=change)


@pytest.mark.parametrize("selection", agc.PROFILE_SPONSORSHIP_COUNTS)
def test_profile_sponsorships_preserve_literals_and_unknown_periods(selection):
    tables, calls = acquire_profile(selection, sponsorships=True, named=True)
    assert len(calls) == len(set(calls)) == 4
    assert not any("key-votes" in url for url in calls)
    scorecard = tables["scorecards"][0]
    assert scorecard["scorecard_id"] == agc.profile_sponsorship_edition(*selection).scorecard_id
    assert all(
        scorecard[field] is None
        for field in ["publisher_edition_key", "year_text", "congress_text", "chamber_scope_text"]
    )
    native = BeautifulSoup((FIXTURE / "profile-sponsorships.html").read_text(), "lxml")
    assert len(native.select(scorecard["source_path"])) == 1
    member = tables["scorecard_members"][0]
    assert member["publisher_member_id"] == selection[2]
    assert all(member[field] is None for field in ["party", "state", "district", "chamber_text", "period_text"])
    assert json.loads(member["identifiers_json"]) == [{"scheme": "agc", "value": selection[2]}]
    results = tables["scorecard_member_item_results"]
    assert [row["action_text"] for row in results] == ["None", "Co-sponsor"]
    assert [row["title"] for row in tables["scorecard_items"]] == [
        "Example reform of 2025",
        "Example construction bill",
    ]
    for number, (item, result) in enumerate(zip(tables["scorecard_items"], results, strict=True), 1):
        assert item["item_id"] == result["item_id"]
        assert item["publisher_position_text"] == ("Support" if number == 1 else "Oppose")
        assert item["position_source_path"] == item["source_path"] + " > td:nth-of-type(3)"
        assert result["source_path"] == f"#sponsorships > tbody > tr:nth-of-type({number}) > td:nth-of-type(4)"
        assert all(
            item[field] is None
            for field in [
                "congress_text",
                "chamber_text",
                "session_text",
                "item_date_text",
                "roll_number_text",
                "publisher_item_id",
            ]
        )
        assert all(result[field] is None for field in ["metric_id", "counts_toward_metric", "contribution_text"])
    assert not any(tables[name] for name in ["scorecard_metrics", "scorecard_member_ratings", "scorecard_metric_items"])
    methodology = next(
        row for row in tables["scorecard_methodologies"] if row["methodology_id"] == "selected-profile-sponsorships"
    )
    context = json.loads(methodology["methodology_text"])
    source = BeautifulSoup((FIXTURE / "profile-votes.html").read_text(), "lxml")
    located = source.select(methodology["source_path"])
    assert len(located) == 2
    assert located[0].select_one("h2").get_text() == context["native_name"]
    assert located[1].select_one("h3").get_text() == agc.PROFILE_SPONSORSHIP_TITLE
    assert context["explanation"] == agc.PROFILE_SPONSORSHIP_GUIDE
    assert len({row["url"] for row in context["rows"]}) == 2
    snapshot = tables["scorecard_snapshots"][0]
    assert json.loads(snapshot["source_declared_counts_json"]) == {}
    assert snapshot["parser_version"] == agc.PROFILE_SPONSORSHIP_PARSER_VERSION


@pytest.mark.parametrize(
    "operation",
    [
        lambda t: t.select_one("#sponsorships").decompose(),
        lambda t: t.select("#sponsorships tbody tr")[-1].decompose(),
        lambda t: t.select("#sponsorships tbody tr")[-1].replace_with(
            t.select_one("#sponsorships tbody tr").__copy__()
        ),
        lambda t: setattr(t.select_one("#sponsorships th"), "string", "Changed column"),
        lambda t: setattr(t.select("#sponsorships td")[3], "string", ""),
        lambda t: setattr(t.select("#sponsorships td")[3], "string", "Sponsor"),
        lambda t: setattr(t.select("#sponsorships td")[0], "string", "H.R.999"),
        lambda t: t.select_one("#sponsorships tr.noncurrent").__setitem__("hidden", ""),
        lambda t: t.select("#sponsorships td")[2].__setitem__("class", "text-center bill-oppose"),
        lambda t: t.select_one("#sponsorships").parent.append("Unreviewed exclusion"),
        lambda t: setattr(t.select_one(".main-bio h2"), "string", "Different member"),
    ],
)
def test_profile_sponsorships_refuse_missing_changed_or_unreviewed_source(operation):
    with pytest.raises(ScorecardSourceError):
        acquire_profile(sponsorships=True, mutate=lambda values, selected: edit_profile(values, selected, operation))


def test_profile_sponsorships_public_dispatch_and_exact_selection():
    assert acquire_profile(sponsorships=True)[0]["scorecard_member_item_results"]
    with pytest.raises(ScorecardSourceError, match="not been qualified"):
        agc.profile_sponsorship_edition("house", "118", "P000197")
    with pytest.raises(ScorecardSourceError, match="exact qualified selection"):
        agc.AgcProfileSponsorshipReader().acquire_scorecard(
            replace(agc.profile_sponsorship_edition("house", "119", "P000197"), congress="119"), None
        )
