"""Invented bounded profile fixtures; no retained publisher body is committed."""

import json
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import bipac as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def installed(monkeypatch):
    profiles = {
        k: {**v, "heading": "Senator Invented  Member " + k + "  (" + v["party"] + ")", "name": "Invented  Member " + k}
        for k, v in reader.PROFILES.items()
    }
    bodies = {}
    for identifier, p in profiles.items():
        cop = ""
        for congress, count in zip(p["cop_congresses"], p["cop_rows"], strict=True):
            cop += "<table><tr><td>Key COP Senate Votes - " + congress + "th Congress</td></tr>"
            cop += (
                "<tr><td>Invented separate COP action</td><td>Y</td><td><img alt='Voted WITH the preferred position' src='/images/check.gif'></td></tr>"
                * (count - 1)
            )
            cop += "</table>"
        symbol = (
            "<table><tr><td>Symbol Key:</td></tr>" + "<tr><td>Invented symbol definition</td></tr>" * 5 + "</table>"
        )
        pairs = "".join(
            "<tr><td>" + label + "</td></tr><tr><td><img src='/images/bluebar.jpg' width='999'>(007%)</td></tr>"
            for label in reader.OTHER_LABELS
        )
        identity = (
            "<table><tr><td><span class='p2_head'>Alaska U.S. Senate</span>"
            "<a href='/incumbent_detail.asp?g=cop&leg_id_num=" + identifier + "&amp;cmte=y'>committee</a></td></tr>"
            "<tr><td><span class='p2_normal'><strong>" + p["heading"] + "</strong></span>"
            "<a href='/write_step_one.asp?g=cop&amp;leg_id_num="
            + identifier
            + "&amp;type=0&amp;state=AK'>Write</a></td></tr>"
            "<tr><td>Invented contact context</td></tr></table>"
        )
        body = (
            "<html><head><title>Incumbent Information</title><title>Conoco Phillips - Voter Information Center</title></head>"
            "<body><div class='left-col'>"
            + identity
            + cop
            + symbol
            + "<p><span class='p2_subhead'>Other Ratings:</span><a href='/incumbent_detail.asp?g=cop&amp;leg_id_num="
            + identifier
            + "&amp;show=history'>history</a>"
            "<a href='/page.asp?content=ratings_organizations&amp;g=cop&amp;parent=BIPAC'>meaning</a><table>"
            "<tr><td><img src='/images/scale.gif' alt='Vote rating scale'></td></tr>"
            + pairs
            + "<tr><td><img src='/images/scale_bottom.gif'></td></tr></table></p></div>"
            "<div id='footer'>Copyright © Conoco Phillips, 2013</div></body></html>"
        ).encode()
        bodies[reader._url(identifier)] = body
        p["sha256"] = sha256(body).hexdigest()
    monkeypatch.setattr(reader, "PROFILES", profiles)
    return bodies


def acquire(bodies, edition=None, *, fault=None, status=200, redirect=None, retained_captures=None):
    edition = edition or reader.EDITIONS[0]
    calls = []
    captures = [] if retained_captures is None else retained_captures

    def fetch(url):
        calls.append(url)
        body = bodies[url]
        if fault:
            body = fault(body, len(calls))
        return CapturedBodyResponse(url, redirect or url, status, "text/html", "2026-10-05T19:29:11+00:00", body)

    def capture(response, *, stage):
        captures.append((response.status_code, stage))
        return {"capture_id": str(uuid4())}

    context = ScorecardContext(fetch, capture)
    assert reader.list_scorecards(context) == reader.EDITIONS and calls == []
    result = reader.acquire_scorecard(edition, context)
    return result, calls, captures


@pytest.mark.parametrize("edition", reader.EDITIONS)
def test_one_profile_preserves_literal_rating_identity_and_separate_context(monkeypatch, edition):
    bodies = installed(monkeypatch)
    result, calls, _ = acquire(bodies, edition)
    tables = result.tables
    validate_scorecard_bundle(tables)
    assert calls == [edition.source_url] * 2
    assert (
        len(tables["scorecard_members"])
        == len(tables["scorecard_member_ratings"])
        == len(tables["scorecard_metrics"])
        == 1
    )
    rating = tables["scorecard_member_ratings"][0]
    assert rating["value_text"] == "(007%)" and rating["value_number"] == "007"
    assert rating["notes_text"] is None and rating["rank_text"] is None
    metric = tables["scorecard_metrics"][0]
    assert metric["name"] == "BIPAC, 2012:" and metric["scale_text"] is None
    assert metric["value_unit_text"] == "percent" and metric["is_primary"] is None and metric["methodology_id"] is None
    member = tables["scorecard_members"][0]
    identifier = member["publisher_member_id"]
    native_table = len(reader.PROFILES[identifier]["cop_congresses"]) + 3
    assert metric["source_path"] == reader.TABLE + "[" + str(native_table) + "]/tr[4]/td[1]"
    assert rating["source_path"] == reader.TABLE + "[" + str(native_table) + "]/tr[5]/td[1]"
    assert member["publisher_member_key"] == "tenant:cop:leg_id_num:" + identifier
    assert member["member_name"] == "Invented  Member " + identifier
    assert json.loads(member["identifiers_json"]) == [
        {"scheme": "bipac.net:tenant", "value": "cop"},
        {"scheme": "bipac.net:leg_id_num", "value": identifier},
    ]
    assert member["period_text"] is None and member["notes_text"] is None
    edition_row = tables["scorecards"][0]
    assert edition_row["year_text"] == "2012" and edition_row["publisher_edition_key"] is None
    assert edition_row["congress_text"] is None and edition_row["timespan_text"] is None
    assert edition_row["published_at_text"] is None and edition_row["updated_at_text"] is None
    assert edition_row["series_id"] == "bipac:single-original-cop-tenant-profile"
    context = json.loads(tables["scorecard_methodologies"][0]["methodology_text"])
    assert context["tenant"] == "cop" and context["leg_id_num"] == identifier
    assert context["archived_profile_timestamp_text"] == reader.PROFILES[identifier]["timestamp"]
    assert "007%" in context["other_ratings"]["html"] and 'width="999"' in context["other_ratings"]["html"]
    assert "National Retail Federation, 2011:" in context["other_ratings"]["text"]
    assert len(context["adjacent_COP_context"]) == len(reader.PROFILES[identifier]["cop_congresses"]) + 1
    assert all(
        not tables[n]
        for n in [
            "scorecard_items",
            "scorecard_metric_items",
            "scorecard_metric_components",
            "scorecard_member_item_results",
        ]
    )
    snapshot = tables["scorecard_snapshots"][0]
    assert snapshot["completeness_status"] == "complete"
    assert json.loads(snapshot["source_declared_counts_json"]) == {}
    assert "one exact original cop tenant profile leg_id_num=" + identifier in snapshot["completeness_rule"]
    assert "No annual roster" in snapshot["completeness_rule"]


@pytest.mark.parametrize(
    "fault",
    [
        "missing-label",
        "duplicate-label",
        "wrong-year",
        "wrong-tenant",
        "wrong-member",
        "wrong-heading",
        "wrong-state",
        "missing-value",
        "broken-pair",
        "missing-scale-boundary",
        "extra-rating",
        "missing-history",
        "wrong-explanation",
        "missing-cop-table",
        "wrong-cop-author",
        "missing-cop-row",
        "wrong-footer",
        "truncated",
    ],
)
def test_repinned_partial_or_misattributed_profile_refuses(monkeypatch, fault):
    bodies = installed(monkeypatch)
    edition = reader.EDITIONS[0]
    old, new = {
        "missing-label": (b"BIPAC, 2012:", b""),
        "duplicate-label": (b"Associated General Contractors, 2012:", b"BIPAC, 2012:"),
        "wrong-year": (b"BIPAC, 2012:", b"BIPAC, 2014:"),
        "wrong-tenant": (b"g=cop&amp;leg_id_num=11600", b"g=other&amp;leg_id_num=11600"),
        "wrong-member": (b"leg_id_num=11600", b"leg_id_num=99999"),
        "wrong-heading": (b"Invented  Member 11600", b"Different Member"),
        "wrong-state": (b"Alaska U.S. Senate", b"Texas U.S. Senate"),
        "missing-value": (b"(007%)", b""),
        "broken-pair": (b"<tr><td>Associated General Contractors, 2012:</td></tr>", b""),
        "missing-scale-boundary": (b"/images/scale_bottom.gif", b"/other.gif"),
        "extra-rating": (
            b"<tr><td><img src='/images/scale_bottom.gif'",
            b"<tr><td>Extra organization, 2012:</td></tr><tr><td>(3%)</td></tr><tr><td><img src='/images/scale_bottom.gif'",
        ),
        "missing-history": (b"&amp;show=history", b"&amp;show=other"),
        "wrong-explanation": (b"parent=BIPAC", b"parent=other"),
        "missing-cop-table": (
            b"<table><tr><td>Key COP Senate Votes - 113th Congress",
            b"<tr><td>Key COP Senate Votes - 113th Congress",
        ),
        "wrong-cop-author": (b"Key COP Senate Votes", b"Key BIPAC Senate Votes"),
        "missing-cop-row": (
            b"<tr><td>Invented separate COP action</td><td>Y</td><td><img alt='Voted WITH the preferred position' src='/images/check.gif'></td></tr>",
            b"",
        ),
        "wrong-footer": ("Copyright © Conoco Phillips, 2013".encode(), b"Other publisher"),
        "truncated": (b"</html>", b""),
    }[fault]
    body = bodies[edition.source_url].replace(old, new, 1)
    assert body != bodies[edition.source_url]
    bodies[edition.source_url] = body
    reader.PROFILES["11600"]["sha256"] = sha256(body).hexdigest()
    with pytest.raises(ScorecardSourceError):
        acquire(bodies)


@pytest.mark.parametrize("reread", [False, True])
def test_exact_original_drift_refuses_before_closing_profile(monkeypatch, reread):
    bodies = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="changed"):
        acquire(bodies, fault=lambda b, n: b + b"changed" if n == (2 if reread else 1) else b)


@pytest.mark.parametrize("status", [401, 403, 404, 502])
def test_http_failures_preserve_prior_scope_and_capture_refusal(monkeypatch, status):
    bodies = installed(monkeypatch)
    captures = []
    with pytest.raises(ScorecardSourceError):
        acquire(bodies, status=status, retained_captures=captures)
    assert captures == [(status, "bipac:single-profile")]


def test_wrong_scope_and_redirect_are_not_single_profile_success(monkeypatch):
    bodies = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="named"):
        reader.acquire_scorecard("2012-complete-annual", None)
    with pytest.raises(ScorecardSourceError, match="custody"):
        acquire(bodies, redirect=reader.EDITIONS[1].source_url)


def test_different_original_profiles_keep_distinct_scope_and_native_identity(monkeypatch):
    bodies = installed(monkeypatch)
    left, _, _ = acquire(bodies, reader.EDITIONS[0])
    right, _, _ = acquire(bodies, reader.EDITIONS[1])
    assert left.scorecard_id != right.scorecard_id
    assert (
        left.tables["scorecard_members"][0]["publisher_member_key"]
        != right.tables["scorecard_members"][0]["publisher_member_key"]
    )
