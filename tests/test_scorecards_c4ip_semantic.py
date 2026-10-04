"""Pinned semantic replay refuses changed source facts and incomplete editions."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import c4ip
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in c4ip.TABLE_ROWS.items():
        for number in range(count):
            members.append(
                {
                    "chamber": "Senate" if page <= 30 else "House",
                    "record": {
                        "first_name_text": "Synthetic",
                        "last_name_text": f"Member {page}-{number}",
                        "state_text": "CA",
                        "district_text": None if page <= 30 else "0",
                        "party_text": "Example party",
                        "grade_text": "C-",
                    },
                    "evidence": {"physical_page": page},
                }
            )
    return {
        "format_version": "c4ip-qualified-first-edition/1",
        "source_sha256": c4ip.SOURCE_SHA256,
        "source_page_count": 46,
        "members": members,
        "component_definitions": [
            {"record": f"Dimension {number}: Synthetic component", "evidence": {"physical_page": 19}}
            for number in range(1, 4)
        ],
        "methodology": [
            {"record": f"Synthetic method page {page}", "evidence": {"physical_page": page}} for page in range(18, 23)
        ],
    }


def test_semantic_member_records_preserve_literal_grade_and_district():
    report = c4ip._semantic_report(facts(), str(uuid4()))
    assert len(report.grades) == sum(c4ip.TABLE_ROWS.values())
    assert {row["grade"] for row in report.grades} == {"C-"}
    assert {row["district"] for row in report.grades if row["chamber"] == "House"} == {"0"}
    assert "Data Annex" in report.missing_source_text


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_member",
        "duplicate_member",
        "wrong_page",
        "wrong_chamber",
        "numeric_grade",
        "missing_component",
        "missing_method_page",
    ],
)
def test_semantic_shape_refuses_partial_or_changed_facts(mutation):
    data = facts()
    if mutation == "missing_member":
        data["members"].pop()
    elif mutation == "duplicate_member":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "wrong_page":
        data["members"][0]["evidence"]["physical_page"] = 31
    elif mutation == "wrong_chamber":
        data["members"][0]["chamber"] = "House"
    elif mutation == "numeric_grade":
        data["members"][0]["record"]["grade_text"] = "94%"
    elif mutation == "missing_component":
        data["component_definitions"].pop()
    elif mutation == "missing_method_page":
        data["methodology"].pop()
    with pytest.raises(ScorecardSourceError, match="edition shape"):
        c4ip._semantic_report(data, str(uuid4()))


def test_reader_refuses_changed_pdf_or_asset_before_private_retention(monkeypatch):
    source = b"%PDF-1.7 synthetic\n%%EOF"
    monkeypatch.setattr(c4ip, "SOURCE_SHA256", sha256(source).hexdigest())
    body = json.dumps(facts()).encode()
    monkeypatch.setattr(c4ip, "QUALIFIED_SHA256", sha256(body).hexdigest())
    retained = []

    def retain(document, exact_bytes, **kwargs):
        retained.append(exact_bytes)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    reader = c4ip.C4IPReader(body, retain)
    result = reader.acquire_scorecard(c4ip.EDITION, context)
    assert len(result.tables["scorecard_member_ratings"]) == sum(c4ip.TABLE_ROWS.values())
    assert len(result.tables["scorecard_methodologies"]) == 2
    assert retained == [body]
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        c4ip.C4IPReader(body + b" ", retain).acquire_scorecard(c4ip.EDITION, context)
    assert retained == [body]
    context.fetch = lambda url: CapturedBodyResponse(
        url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", source + b"changed"
    )
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        reader.acquire_scorecard(c4ip.EDITION, context)
    assert retained == [body]


def test_original_index_accepts_publisher_download_fragment():
    context = ScorecardContext(
        lambda url: CapturedBodyResponse(
            url, url, 200, "text/html", "2026-10-04T00:00:00Z", f'<a href="{c4ip.URL}#new_tab">Download</a>'.encode()
        ),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    assert c4ip.list_scorecards(context) == (c4ip.EDITION,)
