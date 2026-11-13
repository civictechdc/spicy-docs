"""Bounded original excerpts plus explicit mutations exercise the source boundary."""

import copy
import json
from pathlib import Path

import pytest

from spicy_docs.sources.cms_open_payments import (
    CATALOG_URL,
    OpenPaymentsError,
    iter_summary,
    page_url,
    read_page,
    select_summary,
)
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = json.loads((Path(__file__).parent / "fixtures/cms-open-payments.json").read_text())


def capture(url, data, *, status=200):
    return CapturedBodyResponse(
        url, url, status, "application/json", "2026-11-13T11:30:00+00:00", json.dumps(data).encode()
    )


def selection(level="recipients"):
    return select_summary(capture(CATALOG_URL, FIXTURE["catalog"]), aggregation_level=level, program_year=2024)


def page(selected, *, count=1, number="46", offset=0):
    data = copy.deepcopy(FIXTURE["examples"][selected.aggregation_level]["page"])
    data["count"] = count
    data["results"][0]["record_number"] = number
    return capture(page_url(selected, offset=offset, size=1), data)


@pytest.mark.parametrize("level", list(FIXTURE["examples"]))
def test_literal_native_summary_and_provenance(level):
    selected = selection(level)
    c = page(selected)
    rows = list(iter_summary(selected, [c], size=1))
    assert len(rows) == 1
    assert rows[0]["raw"] == json.loads(c.body)["results"][0]
    assert rows[0]["source_locator"]["response_sha256"] == c.sha256
    assert rows[0]["source_locator"]["json_pointer"] == "/results/0"
    assert rows[0]["selection"]["release"] == "P06302026_06032026"


def test_unknown_fields_and_empty_values_survive():
    selected = selection()
    d = json.loads(page(selected).body)
    d["results"][0].update(future_field=None, another_field="", source_correction="original label")
    row = next(iter_summary(selected, [capture(page_url(selected, size=1), d)], size=1))
    assert row["raw"]["future_field"] is None and row["raw"]["another_field"] == ""
    assert row["raw"]["source_correction"] == "original label"


@pytest.mark.parametrize("fault", ["wrong_year", "count_cut", "wrong_url", "html", "error", "missing_field"])
def test_source_risk_controls(fault):
    selected = selection()
    c = page(selected)
    d = json.loads(c.body)
    if fault == "wrong_year":
        d["results"][0]["program_year"] = "2023"
    if fault == "count_cut":
        d["count"] = 2
    if fault == "missing_field":
        del d["results"][0]["covered_recipient_npi"]
    if fault == "error":
        d = {"message": "unavailable", "status": 503}
    url = c.requested_url.replace("offset=0", "offset=1") if fault == "wrong_url" else c.requested_url
    mutated = capture(url, d)
    if fault == "html":
        mutated = CapturedBodyResponse(url, url, 200, "text/html", c.observed_at, b"<html>challenge</html>")
    with pytest.raises(OpenPaymentsError):
        list(iter_summary(selected, [mutated], size=1))


def test_repeated_occurrence_count_drift_and_missing_terminal_page():
    selected = selection()
    first = page(selected, count=2)
    with pytest.raises(OpenPaymentsError, match="did not complete"):
        list(iter_summary(selected, [first], size=1))
    with pytest.raises(OpenPaymentsError, match="Repeated or unordered"):
        list(iter_summary(selected, [first, page(selected, count=2, offset=1)], size=1))
    with pytest.raises(OpenPaymentsError, match="count or schema changed"):
        list(iter_summary(selected, [first, page(selected, count=3, number="47", offset=1)], size=1))


def test_empty_success_has_its_original_page_and_no_rows():
    selected = selection()
    d = json.loads(page(selected).body)
    d.update(count=0, results=[])
    assert list(iter_summary(selected, [capture(page_url(selected, size=1), d)], size=1)) == []
    with pytest.raises(OpenPaymentsError):
        list(iter_summary(selected, [], size=1))


def test_duplicate_json_keys_and_access_refusal_are_not_zero():
    selected = selection()
    url = page_url(selected, size=1)
    for c in [
        capture(url, {}, status=403),
        CapturedBodyResponse(url, url, 200, "application/json", "now", b'{"count":0,"count":1,"results":[]}'),
    ]:
        with pytest.raises(OpenPaymentsError):
            read_page(c, selected, size=1)
