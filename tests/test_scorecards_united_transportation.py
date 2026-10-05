"""Bounded invented article context; no retained newsletter or publisher body is committed."""

import json
from dataclasses import replace
from hashlib import sha256
from html.parser import HTMLParser
from uuid import uuid4

import pytest
from bs4 import BeautifulSoup

from spicy_docs.sources.scorecards import ADAPTER_PUBLISHERS, get_adapter
from spicy_docs.sources.scorecards import united_transportation as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def installed(monkeypatch):
    paragraphs = ["Invented surrounding endorsement context " + str(n) for n in range(1, 17)]
    paragraphs[0] = reader.BYLINE
    paragraphs[8] = reader.STATEMENT
    html = (
        "<html><head><title>" + reader.TITLE + " - SMART Union</title>"
        "<link rel='canonical' href='" + reader.SOURCE_URL + "'>"
        "<meta property='article:published_time' content='" + reader.PUBLISHED + "' data-native='keep'>"
        "</head><body><article id='post-18264' data-native='keep'><header><h1 class='entry-title'>"
        + reader.TITLE
        + "</h1></header><p class='font-light'>"
        + reader.DATE
        + "</p>"
        "<div class='entry-content'>"
        + "".join("<p>" + p + "</p>" for p in paragraphs)
        + "</div></article></body></html>"
    ).encode()
    pdf = b"%PDF-1.4\nInvented pinned corroboration; not a parseable newspaper fixture.\n%%EOF\n"
    monkeypatch.setattr(reader, "HTML_SHA256", sha256(html).hexdigest())
    monkeypatch.setattr(reader, "PDF_SHA256", sha256(pdf).hexdigest())
    return {reader.SOURCE_URL: html, reader.PDF_URL: pdf}


def acquire(bodies, *, edition=None, fault=None, status=200, redirect=None, mime=None, max_requests=20, captures=None):
    calls = []
    captures = [] if captures is None else captures

    def fetch(url):
        calls.append(url)
        body = bodies[url]
        if fault:
            body = fault(url, body, len(calls))
        return CapturedBodyResponse(
            url,
            redirect or url,
            status,
            mime or ("application/pdf" if url == reader.PDF_URL else "text/html"),
            "2026-10-05T12:00:00+00:00",
            body,
        )

    def capture(response, *, stage):
        identifier = str(uuid4())
        captures.append((identifier, response.requested_url, response.status_code, stage))
        return {"capture_id": identifier}

    context = ScorecardContext(fetch, capture, max_requests=max_requests)
    assert reader.list_scorecards(context) == (reader.EDITION,) and calls == []
    return reader.acquire_scorecard(edition or reader.EDITION, context), calls, captures


def test_named_assessment_keeps_literal_value_retrospective_period_and_original_context(monkeypatch):
    result, calls, captures = acquire(installed(monkeypatch))
    t = result.tables
    validate_scorecard_bundle(t)
    assert calls == [reader.SOURCE_URL, reader.PDF_URL, reader.SOURCE_URL]
    assert len(t["scorecard_members"]) == len(t["scorecard_metrics"]) == len(t["scorecard_member_ratings"]) == 1
    rating = t["scorecard_member_ratings"][0]
    assert (rating["value_text"], rating["value_number"]) == ("97 percent", "97")
    assert rating["source_path"] == reader.ASSESSMENT_PATH and rating["source_url"] == reader.SOURCE_URL
    assert rating["rank_text"] is None and rating["notes_text"] is None
    metric = t["scorecard_metrics"][0]
    assert metric["name"] == "lifetime UTU Senate voting record"
    assert metric["period_text"] == "lifetime" and metric["chamber_text"] == "UTU Senate"
    assert metric["value_unit_text"] == "percent"
    assert metric["scale_text"] is None and metric["is_primary"] is None and metric["methodology_id"] is None
    member = t["scorecard_members"][0]
    assert member["member_name"] == "Vice President Biden"
    assert all(
        member[k] is None for k in ["publisher_member_id", "chamber_text", "period_text", "state", "district", "party"]
    )
    assert member["identifiers_json"] == "[]"
    card = t["scorecards"][0]
    assert card["year_text"] is None and card["congress_text"] is None and card["session_text"] is None
    assert card["published_at_text"] == "October 26, 2012" and card["timespan_text"] == "lifetime"
    assert card["publisher_edition_key"] == "18264" and card["updated_at_text"] is None
    assert t["scorecard_publishers"][0]["name"] == "United Transportation Union"
    assert t["scorecard_publishers"][0]["abbreviation"] == "UTU"
    assert (
        t["scorecard_publishers"][0]["homepage_url"] is None
        and t["scorecard_publishers"][0]["scorecard_index_url"] is None
    )
    periods = json.loads(card["periods_json"])
    assert periods == [
        {
            "occurrence_id": "native-lifetime",
            "kind": "explicit",
            "period_text": "lifetime",
            "source_path": reader.ASSESSMENT_PATH,
        }
    ]
    context = json.loads(t["scorecard_methodologies"][0]["methodology_text"])
    assert context["article_attributes"]["data-native"] == "keep"
    assert context["publication_metadata"]["attributes"]["data-native"] == "keep"
    assert context["assessment"]["text"] == reader.STATEMENT
    assert context["byline"]["text"] == reader.BYLINE
    assert "Invented surrounding endorsement context" not in json.dumps(context)
    assert "article" not in context
    assert "formula" in t["scorecard_methodologies"][0]["disclosure_status"]
    assert all(
        not t[k]
        for k in [
            "scorecard_items",
            "scorecard_metric_items",
            "scorecard_metric_components",
            "scorecard_member_item_results",
        ]
    )
    snapshot = t["scorecard_snapshots"][0]
    assert snapshot["evidence_policy"] == "hash_only" and snapshot["completeness_status"] == "complete"
    assert json.loads(snapshot["source_declared_counts_json"]) == {}
    ids = [c[0] for c in captures]
    assert json.loads(snapshot["capture_ids_json"]) == ids
    roles = json.loads(snapshot["capture_roles_json"])
    assert [r["role"] for r in roles] == ["primary", "corroboration", "corroboration"]
    assert roles[1]["field_groups"] == ["publisher", "assessment"]
    assert all(r["source_url"] == reader.SOURCE_URL for rows in t.values() for r in rows)
    assert "No annual roster" in snapshot["completeness_rule"]
    assert "no PDF-derived field or second rating" in snapshot["completeness_rule"]


@pytest.mark.parametrize(
    "fault",
    [
        "heading",
        "document-title",
        "canonical",
        "date",
        "metadata",
        "byline",
        "subject",
        "period",
        "value",
        "missing-context",
        "extra-assessment",
        "duplicate-content",
        "article-id",
        "article-end",
        "html-end",
        "encoding",
    ],
)
def test_repinned_source_identity_or_completeness_change_refuses(monkeypatch, fault):
    bodies = installed(monkeypatch)
    old, new = {
        "heading": (b"<h1 class='entry-title'>", b"<h2 class='entry-title'>"),
        "document-title": (b" - SMART Union</title>", b" - Another Source</title>"),
        "canonical": (("href='" + reader.SOURCE_URL + "'").encode(), b"href='https://www.smart-union.org/other/'"),
        "date": (reader.DATE.encode(), b"October 26, 2013"),
        "metadata": (reader.PUBLISHED.encode(), b"2013-10-26T16:33:29+00:00"),
        "byline": (reader.BYLINE.encode(), b"By Another Publisher"),
        "subject": (b"Vice President Biden, who", b"Serving Senator Biden, who"),
        "period": (b"lifetime UTU Senate", b"annual UTU Senate"),
        "value": (b"97 percent", b"98 percent"),
        "missing-context": (b"<p>Invented surrounding endorsement context 16</p>", b""),
        "extra-assessment": (b"</article>", b"<p>New rating 98 percent</p></article>"),
        "duplicate-content": (b"</article>", b"<div class='entry-content'></div></article>"),
        "article-id": (b"post-18264", b"post-11111"),
        "article-end": (b"</article>", b""),
        "html-end": (b"</html>", b""),
        "encoding": (b"Invented surrounding endorsement context 2", b"Invalid encoding\x80"),
    }[fault]
    if fault == "extra-assessment":
        old, new = b"</div></article>", b"<p>New voting record of 98 percent</p></div></article>"
    bodies[reader.SOURCE_URL] = bodies[reader.SOURCE_URL].replace(old, new, 1)
    monkeypatch.setattr(reader, "HTML_SHA256", sha256(bodies[reader.SOURCE_URL]).hexdigest())
    with pytest.raises(ScorecardSourceError):
        acquire(bodies)


@pytest.mark.parametrize("request_ordinal", [1, 2, 3])
def test_exact_source_drift_or_changed_reread_refuses(monkeypatch, request_ordinal):
    bodies = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="changed"):
        acquire(bodies, fault=lambda url, body, n: body + b"changed" if n == request_ordinal else body)


@pytest.mark.parametrize("status", [401, 403, 404, 502])
def test_http_failure_is_captured_and_never_becomes_empty_success(monkeypatch, status):
    captures = []
    with pytest.raises(ScorecardSourceError):
        acquire(installed(monkeypatch), status=status, captures=captures)
    assert len(captures) == 1 and captures[0][2:] == (status, "utu:named-article")


@pytest.mark.parametrize("fault", ["magic", "eof", "changed", "empty"])
def test_newsletter_corroboration_is_required_and_pinned(monkeypatch, fault):
    bodies = installed(monkeypatch)
    pdf = bodies[reader.PDF_URL]
    bodies[reader.PDF_URL] = {
        "magic": pdf.replace(b"%PDF-", b"%OTHER-"),
        "eof": pdf.replace(b"%%EOF", b""),
        "changed": pdf + b"changed",
        "empty": b"",
    }[fault]
    monkeypatch.setattr(reader, "PDF_SHA256", sha256(bodies[reader.PDF_URL]).hexdigest())
    with pytest.raises(ScorecardSourceError):
        acquire(bodies)


def test_wrong_scope_redirect_mime_and_budget_refuse(monkeypatch):
    bodies = installed(monkeypatch)
    with pytest.raises(ScorecardSourceError, match="named"):
        acquire(bodies, edition=replace(reader.EDITION, year="2012"))
    with pytest.raises(ScorecardSourceError, match="custody"):
        acquire(bodies, redirect=reader.PDF_URL)
    with pytest.raises(ScorecardSourceError, match="HTML"):
        acquire(bodies, mime="application/json")
    with pytest.raises(ScorecardSourceError, match="budget"):
        acquire(bodies, max_requests=2)


def test_source_scope_and_subject_keys_are_stable_across_snapshots(monkeypatch):
    bodies = installed(monkeypatch)
    left, _, _ = acquire(bodies)
    right, _, _ = acquire(bodies)
    assert left.snapshot_id != right.snapshot_id and left.scorecard_id == right.scorecard_id
    for table, field in [("scorecard_members", "publisher_member_key"), ("scorecard_metrics", "metric_id")]:
        assert left.tables[table][0][field] == right.tables[table][0][field]


def test_native_void_tag_nesting_and_svg_titles_keep_the_document_title(monkeypatch):
    bodies = installed(monkeypatch)
    html = bodies[reader.SOURCE_URL].replace(b"<head>", b"<head><meta name='robots' content='invented'>")
    html = html.replace(b"</body>", b"<svg><title>search</title></svg></body>")
    bodies[reader.SOURCE_URL] = html
    monkeypatch.setattr(reader, "HTML_SHA256", sha256(html).hexdigest())
    result, _, _ = acquire(bodies)
    context = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])
    assert context["title"]["text"] == reader.TITLE + " - SMART Union"
    assert context["title"]["source_path"] == "//head//title"


def test_nested_canonical_void_element_emits_only_raw_own_attributes(monkeypatch):
    bodies = installed(monkeypatch)
    html = (
        bodies[reader.SOURCE_URL]
        .replace(
            b"<link rel='canonical'",
            b"<link rel='preload' href='invented-image'><link rel='canonical' data-note='A &amp; B'",
        )
        .replace(
            b"</head>",
            b"<meta property='og:description' content='Unrelated endorsement prose'/>"
            b"<script>unrelatedTracking()</script><style>.unrelated-style {color:red}</style></head>",
        )
    )
    # Match the retained source: a non-self-closing preload precedes a
    # self-closing canonical link, which html.parser nests around later tags.
    html = html.replace(("href='" + reader.SOURCE_URL + "'>").encode(), ("href='" + reader.SOURCE_URL + "'/>").encode())
    canonical = BeautifulSoup(html, "html.parser").select_one('link[rel="canonical"]')
    assert len(canonical.find_all()) > 0
    bodies[reader.SOURCE_URL] = html
    monkeypatch.setattr(reader, "HTML_SHA256", sha256(html).hexdigest())
    result, _, _ = acquire(bodies)
    context = json.loads(result.tables["scorecard_methodologies"][0]["methodology_text"])

    class RawAttributes(HTMLParser):
        def handle_starttag(self, tag, attrs):
            values = dict(attrs)
            if tag == "link" and values.get("rel") == "canonical":
                values["rel"] = values["rel"].split()
                self.canonical = values
            if tag == "meta" and values.get("property") == "article:published_time":
                self.published = values

    original = RawAttributes()
    original.feed(html.decode())
    assert context["canonical"] == {
        "source_path": '//link[@rel="canonical"]',
        "attributes": original.canonical,
    }
    assert context["publication_metadata"] == {
        "source_path": '//meta[@property="article:published_time"]',
        "attributes": original.published,
    }
    assert "Unrelated endorsement prose" not in json.dumps(context)
    assert "unrelatedTracking" not in json.dumps(context)
    assert "unrelated-style" not in json.dumps(context)
    assert bodies[reader.SOURCE_URL] == html


def test_factory_keeps_original_utu_distinct_from_successor_smart():
    assert ADAPTER_PUBLISHERS["united_transportation"] == "united_transportation"
    assert get_adapter("united_transportation") is reader
    assert ADAPTER_PUBLISHERS["smart_transportation"] == "smart_transportation"
