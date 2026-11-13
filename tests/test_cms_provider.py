"""Source-shaped CMS provider controls and changed/truncated CSV failure cases."""

import csv
import hashlib
import io
import json
from copy import deepcopy
from pathlib import Path

import pytest

from spicy_docs.sources.cms import CATALOG_URL, PROVIDER_SERIES, CmsError, cms_selection, resolve_release
from spicy_docs.sources.cms_profile import cms_scope
from spicy_docs.sources.cms_provider import provider_records, provider_scope
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = json.loads((Path(__file__).parent / "fixtures/cms-provider.json").read_text())
NOW = "2026-11-13T12:00:00+00:00"


def sample(*, rows=None):
    rows = deepcopy(FIXTURE["rows"] if rows is None else rows)
    selected = resolve_release(FIXTURE["catalog"], series_title=PROVIDER_SERIES)

    def capture(url, value):
        return CapturedBodyResponse(url, url, 200, "application/json", NOW, json.dumps(value).encode())

    controls = [
        capture(CATALOG_URL, FIXTURE["catalog"]),
        capture(selected["dictionary_url"], FIXTURE["dictionary"]),
        capture(selected["api_url"] + "/stats", {"found_rows": len(rows), "total_rows": len(rows)}),
    ]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    body = output.getvalue().encode()
    url = next(d["downloadURL"] for d in FIXTURE["catalog"]["dataset"][0]["distribution"] if d["format"] == "CSV")
    scope = provider_scope(
        *controls,
        {
            "request_url": url,
            "response_sha256": "sha256:" + hashlib.sha256(body).hexdigest(),
            "byte_size": len(body),
            "observed_at": NOW,
        },
    )
    return scope, controls, body


def test_literal_csv_rows_and_release_selection():
    scope, controls, body = sample()
    rows = list(provider_records(io.BytesIO(body), scope=scope, dictionary=controls[1].body))
    assert [r["raw"] for r in rows] == FIXTURE["rows"]
    assert rows[0]["source_locator"]["csv_record"] == 2
    assert scope["selection"]["api_url"].endswith("4d0b2df0-1e99-4db7-a574-a571d99217f1/data")
    # The provider population is larger than the drug walk bound; CSV is explicit.
    stats = controls[2]
    controls[2] = CapturedBodyResponse(
        stats.requested_url,
        stats.resolved_url,
        200,
        "application/json",
        NOW,
        b'{"found_rows":1296739,"total_rows":1296739}',
    )
    assert cms_selection(*controls, series_title=PROVIDER_SERIES)["total_rows"] == 1296739
    with pytest.raises(CmsError, match="drug-spending policies"):
        cms_scope(scope["selection"], controls, [controls[2]])


@pytest.mark.parametrize("change", ["cut", "hash", "count", "header", "width", "dictionary", "url"])
def test_source_change_refuses(change):
    scope, controls, body = sample()
    dictionary = controls[1].body
    if change == "cut":
        body = body[:-10]
    elif change == "hash":
        scope["csv"]["response_sha256"] = "sha256:" + "0" * 64
    elif change == "count":
        scope["selection"]["total_rows"] += 1
    elif change == "header":
        body = body.replace(b"Rndrng_NPI", b"ChangedNPI", 1)
    elif change == "width":
        body = body.replace(b"1003000126,", b"1003000126,extra,", 1)
    elif change == "dictionary":
        dictionary += b" "
    else:
        scope["csv"]["request_url"] = "https://example.test/wrong.csv"
    with pytest.raises(CmsError):
        list(provider_records(io.BytesIO(body), scope=scope, dictionary=dictionary))
