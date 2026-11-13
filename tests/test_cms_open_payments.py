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


def test_csv_suffix_coordinates_and_exact_count():
    import csv
    import io

    from spicy_docs.sources.cms_open_payments import csv_url, iter_csv_summary

    selected = selection()
    d = json.loads(page(selected).body)
    row = d["results"][0]
    row["record_number"] = "47"
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(row)
    writer.writerow(row.values())
    writer.writerow([])
    raw = stream.getvalue().encode()
    descriptor = {
        "request_url": csv_url(selected, resource_id=next(iter(d["schema"])), offset=1, count=1),
        "sha256": "sha256:" + __import__("hashlib").sha256(raw).hexdigest(),
        "byte_size": len(raw),
        "observed_at": "2026-11-13T11:30:00+00:00",
    }
    rows = list(
        iter_csv_summary(
            io.BytesIO(raw), selected, descriptor, schema=d["schema"], total_count=2, offset=1, previous_number=46
        )
    )
    assert rows[0]["raw"] == row
    locator = rows[0]["source_locator"]
    assert raw[locator["byte_offset"] : locator["byte_offset"] + locator["byte_length"]].startswith(b"47,")
    assert locator["ordinal"] == 1 and locator["csv_record"] == 2
    with pytest.raises(OpenPaymentsError, match="unordered"):
        list(
            iter_csv_summary(
                io.BytesIO(raw), selected, descriptor, schema=d["schema"], total_count=2, offset=1, previous_number=47
            )
        )
    wrong = {**descriptor, "request_url": descriptor["request_url"].replace("value%5D=2024", "value%5D=2023")}
    with pytest.raises(OpenPaymentsError, match="identity"):
        list(iter_csv_summary(io.BytesIO(raw), selected, wrong, schema=d["schema"], total_count=2, offset=1))
    missing = stream.getvalue().splitlines()[0].encode() + b"\n"
    with pytest.raises(OpenPaymentsError, match="did not complete"):
        list(
            iter_csv_summary(
                io.BytesIO(missing),
                selected,
                {**descriptor, "byte_size": len(missing)},
                schema=d["schema"],
                total_count=2,
                offset=1,
            )
        )
