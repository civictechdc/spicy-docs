"""Synthetic original-source tables; publisher bytes and model responses stay private."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from zipfile import ZipFile, ZipInfo

import pytest

from spicy_docs.sources.scorecards import ntu
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/ntu/synthetic.json").read_text())


def index(*, house=1, senate=1):
    return (
        f'<h1>Rates Congress</h1><a href="{ntu.PDF}">2025 PDF</a>'
        f'<a href="{ntu.WORKBOOK}">Roll calls</a><p>first session of the 119th Congress.</p>'
        f'<div class="Section0">United States Senate and House</div><div class="Section0">'
        f"NTU assigned a weight to each roll call. A total of {senate} Senate and {house} House votes.</div>"
    ).encode()


def catalog(rows, number, *, total=None, range_override=None):
    start, end = (number - 1) * 2 + 1, min(number * 2, len(rows))
    label = range_override or f"Items {start} - {end} of {len(rows) if total is None else total}"
    body = (
        f'<span class="pagination-items">{label}</span><ul class="pagination"><li class="active">'
        f'<a>{number}</a></li></ul><table class="table-block"><tr>'
        + "".join(f"<th>{name}</th>" for name in ("Name", "Chamber", "State", "Year", "Score"))
        + "</tr>"
    )
    for row in rows[start - 1 : end]:
        body += (
            f'<tr><td><a class="linkedname" href="/ratecongress/legislator/{escape(row["slug"])}">'
            f"{escape(row['name'])}</a><span>{row['party']}</span>"
            f'<div id="mobileOnly">{row["state_name"]} - {row["chamber"]}</div></td>'
            + "".join(f"<td>{escape(row[field])}</td>" for field in ("chamber", "state", "year", "score"))
            + "</tr>"
        )
    return (body + "</table>").encode()


def workbook(changes=None):
    cells = {
        "A1": "House Roll Call",
        "B1": "NTU Position",
        "C1": "Weight",
        "E1": "Senate Roll Call",
        "F1": "NTU Position",
        "G1": "Weight",
        "A2": "17",
        "B2": "y",
        "C2": "2.00",
        "E2": "17",
        "F2": "n",
        "G2": "1",
    }
    cells.update(changes or {})
    buffer = BytesIO()
    # ZipInfo's fixed 1980 timestamp keeps every build byte-identical; a bare
    # name stamps the clock, and the reader's reread compares bytes.
    with ZipFile(buffer, "w") as archive:
        archive.writestr(
            ZipInfo("xl/workbook.xml"),
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="r1"/></sheets></workbook>',
        )
        archive.writestr(
            ZipInfo("xl/_rels/workbook.xml.rels"),
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        source = "".join(
            f'<c r="{coordinate}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for coordinate, value in cells.items()
            if value is not None
        )
        archive.writestr(
            ZipInfo("xl/worksheets/sheet1.xml"),
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">'
            + source
            + '</row><row r="1000"><c r="A1000"/></row></sheetData></worksheet>',
        )
    return buffer.getvalue()


def acquire(monkeypatch, *, payload=None, change=None, status=200, policy="hash_only", observation_id=None):
    payload = deepcopy(payload or fixture())
    pdf = b"%PDF-1.7\nSynthetic only; never a publisher fixture.\n%%EOF"
    pin = sha256(pdf).hexdigest()
    data = {
        "format_version": "ntu-qualified-2025/1",
        "source_sha256": pin,
        "members": payload["members"],
        "member_counts": {"House": 1, "Senate": 1},
    }
    qualified = json.dumps(data).encode()
    monkeypatch.setattr(ntu, "SOURCE_SHA256", pin)
    monkeypatch.setattr(ntu, "QUALIFIED_SHA256", sha256(qualified).hexdigest())
    calls, captures, seen = [], [], {}

    def fetch(url):
        if url == ntu.INDEX:
            kind, body, media = "index", index(), "text/html"
        elif url == ntu.PDF:
            kind, body, media = "pdf", pdf, "application/pdf"
        elif url == ntu.WORKBOOK:
            kind, body, media = (
                "workbook",
                workbook(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        elif url.startswith(ntu.CATALOG):
            number = int(parse_qs(urlsplit(url).query).get("page", ["1"])[0])
            kind, body, media = f"catalog:{number}", catalog(payload["catalog"], number), "text/html"
        else:
            pytest.fail("Unexpected source route")
        seen[kind] = seen.get(kind, 0) + 1
        if change:
            body = change(kind, seen[kind], body)
        calls.append(url)
        return CapturedBodyResponse(url, url, status, media, "2026-10-04T00:00:00Z", body)

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": uuid4().hex}

    retained = []

    def retain(document, body, *, stage):
        retained.append((document, body, stage))
        return {"observation_id": observation_id or str(uuid4())}

    context = ScorecardContext(fetch, capture, evidence_policy=policy)
    result = ntu.NTUReader(qualified, retain).acquire_scorecard(ntu.EDITION, context)
    return result, calls, captures, retained


def test_complete_source_family_preserves_na_native_chamber_and_exact_weights(monkeypatch):
    result, calls, captures, retained = acquire(monkeypatch)
    validate_scorecard_bundle(result.tables)
    assert len(calls) == len(captures) == 10
    assert len(retained) == 1
    assert len(result.tables["scorecard_members"]) == 2
    assert len(result.tables["scorecard_metrics"]) == 4
    assert len(result.tables["scorecard_member_ratings"]) == 4
    member = next(r for r in result.tables["scorecard_members"] if r["publisher_member_key"] == "other-example")
    assert member["chamber_text"] == "House"
    assert json.loads(member["notes_text"])["pdf_chamber_text"] == "United States Senate"
    assert not any(r["publisher_member_key"] == "former-person" for r in result.tables["scorecard_members"])
    ratings = {(r["publisher_member_key"], r["metric_id"]): r for r in result.tables["scorecard_member_ratings"]}
    assert ratings["example member", "house:score"]["value_text"] == "94%"
    assert ratings["example member", "house:score"]["value_number"] == "94"
    assert ratings["example member", "house:grade"]["value_number"] is None
    assert ratings["other-example", "senate:score"]["value_text"] == "N/A"
    assert ratings["other-example", "senate:score"]["value_number"] is None
    assert all("observation=" in r["source_path"] for r in ratings.values())
    assert {r["item_id"] for r in result.tables["scorecard_items"]} == {"House:17", "Senate:17"}
    assert {r["publisher_position_text"] for r in result.tables["scorecard_items"]} == {"y", "n"}
    assert {r["weight_number"] for r in result.tables["scorecard_metric_items"]} == {"2.00", "1"}
    assert result.tables["scorecard_member_item_results"] == []
    counts = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["catalog_rows"] == 4
    assert counts["catalog_latest_year_partitions"] == {"2023": 1, "2024": 1, "2025": 2}
    assert counts["catalog_pdf_chamber_disagreements"] == 1
    assert counts["source_na_scores"] == 1


@pytest.mark.parametrize("kind", ["index", "pdf", "workbook", "catalog:1", "catalog:2"])
def test_all_selected_values_require_stable_reread(monkeypatch, kind):
    def change(target, number, body):
        if target == kind and number == 2:
            if kind == "index":
                return body.replace(b"NTU assigned", b"Publisher assigned")
            if kind.startswith("catalog"):
                return body.replace(b"House", b"Senate")
            return body + b"changed"
        return body

    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, change=change)


@pytest.mark.parametrize("status", [404, 403, 429, 500])
def test_http_failure_refuses_without_empty_bundle(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(monkeypatch, status=status)


@pytest.mark.parametrize("failure", ["duplicate", "missing", "score", "context", "header", "range", "total"])
def test_catalog_must_be_complete_unique_and_reconcile_to_pdf(monkeypatch, failure):
    payload = fixture()
    if failure == "duplicate":
        payload["catalog"][1] = deepcopy(payload["catalog"][0])
    elif failure == "missing":
        payload["catalog"][0]["year"] = "2024"
    elif failure == "score":
        payload["catalog"][0]["score"] = "93%"
    elif failure == "context":
        payload["catalog"][0]["state_name"] = "Other State"

    def change(kind, number, body):
        if kind == "catalog:2":
            if failure == "header":
                return body.replace(b"<th>Year</th>", b"<th>Unknown</th>")
            if failure == "range":
                return body.replace(b"Items 3 - 4", b"Items 2 - 4")
            if failure == "total":
                return body.replace(b"of 4", b"of 5")
        return body

    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, payload=payload, change=change)


@pytest.mark.parametrize(
    "change",
    [
        {"A1": "Votes"},
        {"A2": None},
        {"B2": "Yea"},
        {"C2": "2%"},
        {"A3": "17", "B3": "y", "C3": "1"},
        {"A4": "18", "B4": "y", "C4": "1"},
        {"D3": "new item"},
    ],
)
def test_workbook_source_shape_and_eof_checks(monkeypatch, change):
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, change=lambda kind, n, body: workbook(change) if kind == "workbook" else body)


def test_pinned_observations_and_private_retention_are_required(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="reviewed observations"):
        ntu.acquire_scorecard(ntu.EDITION, ScorecardContext(unused_fetch, lambda r: {}))
    with pytest.raises(ScorecardSourceError, match="privately"):
        acquire(monkeypatch, observation_id="not-uuid4")
    with pytest.raises(ScorecardSourceError, match="qualification pin"):
        ntu._qualified(b"{}")


def test_wrong_edition_refuses_and_stable_source_slug_encodes_url_only(monkeypatch):
    with pytest.raises(ScorecardSourceError, match="2025"):
        ntu.acquire_scorecard(replace(ntu.EDITION, year="2024"), ScorecardContext(unused_fetch, lambda r: {}))
    result, _, _, _ = acquire(monkeypatch)
    member = next(r for r in result.tables["scorecard_members"] if r["publisher_member_key"] == "example member")
    assert json.loads(member["notes_text"])["publisher_profile_url"].endswith("example%20member")


@pytest.mark.parametrize("policy", ["hash_only", "metadata_only"])
def test_evidence_policy_is_preserved_without_observation_bytes(monkeypatch, policy):
    result, _, _, _ = acquire(monkeypatch, policy=policy)
    snapshot = result.tables["scorecard_snapshots"][0]
    assert snapshot["evidence_policy"] == policy
    assert "Synthetic only" not in json.dumps(result.tables)
    assert "observation_sha256" not in json.dumps(result.tables)


def unused_fetch(url):
    raise AssertionError("Invalid scopes must refuse before source acquisition")


def test_historical_duplicate_profile_links_do_not_replace_current_source_locator(monkeypatch):
    payload = fixture()
    historical = deepcopy(payload["catalog"][0])
    historical.update(year="1996", score="34%")
    payload["catalog"][3] = historical
    result, _, _, _ = acquire(monkeypatch, payload=payload)
    member = next(r for r in result.tables["scorecard_members"] if r["publisher_member_key"] == "example member")
    assert member["source_url"] == ntu.CATALOG
    roles = json.loads(result.tables["scorecard_snapshots"][0]["capture_roles_json"])
    assert "catalog-page:1" in next(r["field_groups"] for r in roles if r["capture_id"] == member["capture_id"])
    counts = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["catalog_rows"] == 4
    assert counts["catalog_unique_profile_links"] == 3


@pytest.mark.parametrize("literal", ["0", "NA", "n/a", "n.a."])
def test_historical_catalog_score_spellings_do_not_change_current_values(monkeypatch, literal):
    payload = fixture()
    payload["catalog"][1]["score"] = literal
    result, _, _, _ = acquire(monkeypatch, payload=payload)
    assert len(result.tables["scorecard_member_ratings"]) == 4
    assert not any(r["publisher_member_key"] == "former-person" for r in result.tables["scorecard_member_ratings"])


@pytest.mark.parametrize("fault", ["grade", "state", "annotation", "evidence", "counts"])
def test_reviewed_semantic_shape_is_validated_before_acquisition(monkeypatch, fault):
    payload = fixture()
    data = {
        "format_version": "ntu-qualified-2025/1",
        "source_sha256": ntu.SOURCE_SHA256,
        "members": payload["members"],
        "member_counts": {"House": 1, "Senate": 1},
    }
    if fault == "counts":
        data["member_counts"]["House"] = 2
    elif fault == "evidence":
        data["members"][0]["evidence"]["physical_page"] = 16
    else:
        data["members"][0]["record"][fault + "_text"] = {
            "grade": "invented",
            "state": "",
            "annotation": "source prose",
        }[fault]
    body = json.dumps(data).encode()
    monkeypatch.setattr(ntu, "QUALIFIED_SHA256", sha256(body).hexdigest())
    with pytest.raises(ScorecardSourceError, match="incomplete or inconsistent"):
        ntu._qualified(body)
