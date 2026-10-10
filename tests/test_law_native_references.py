"""Complete retained law references use distinct law scope and literal namespace."""

from pathlib import Path

import pytest

from spicy_docs.schemas.native_reference_rows import shape_legislative_reference
from spicy_docs.sources.govinfo.native_references import scan_law_references


def test_complete_law_literal_reference_rows():
    rows = []
    body = (Path(__file__).parent / "fixtures/uslm/plaw-119publ77.xml").read_bytes()
    result = scan_law_references(body, on_reference=rows.append)
    assert result.references == len(rows) and rows
    assert any(o.element.tag == "{http://schemas.gpo.gov/xml/uslm}ref" for o in rows)
    shaped = shape_legislative_reference(
        rows[0],
        source_family="law",
        source_record_key="119-public-77",
        occurrence_index=0,
        input_sha256="sha256:" + "a" * 64,
        source_locator="synthetic:control",
    )
    assert shaped["source_family"] == "law" and shaped["edition"] is None


def test_law_failures_and_successful_empty():
    assert scan_law_references(b"<pLaw/>").references == 0
    with pytest.raises(ValueError):
        scan_law_references(b"<pLaw><ref/></broken>")
    with pytest.raises(ValueError):
        scan_law_references(b"<pLaw><ref/><ref/></pLaw>", max_observations=1)
