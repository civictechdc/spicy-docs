"""Bill DTD and USLM references retain native forms and bounded failures."""

import pytest

from spicy_docs.schemas.native_reference_rows import shape_legislative_reference, shape_native_reference_read
from spicy_docs.sources.congress.native_references import scan_bill_references


def test_bill_native_forms_and_family_identity():
    rows = []
    body = b"""<!DOCTYPE bill SYSTEM "https://invalid.example/bill.dtd"><bill>
    <section id="a"><external-xref legal-doc="usc" parsable-cite="usc/10/2802">10 USC 2802</external-xref>
    <ref href=""/><x:ref xmlns:x="urn:unknown" href="/us/usc/t5/s1"/></section></bill>"""
    result = scan_bill_references(body, on_reference=rows.append)
    assert result.references == 3
    assert rows[0].href is None and rows[1].href == ""
    assert rows[0].element.attributes == {"legal-doc": "usc", "parsable-cite": "usc/10/2802"}
    assert rows[2].element.tag == "{urn:unknown}ref"
    assert rows[0].ancestors[-1].attributes == {"id": "a"}
    context = {
        "source_family": "bill",
        "source_record_key": "BILLS-119hr1ih",
        "input_sha256": "sha256:" + "a" * 64,
        "source_locator": "synthetic:control",
        "edition": "ih",
    }
    shaped = shape_legislative_reference(rows[0], occurrence_index=0, **context)
    assert shaped["source_family"] == "bill" and shaped["href"] is None
    read = shape_native_reference_read(
        **context, source_bytes=len(body), occurrence_count=3, manifest_sha256="sha256:" + "b" * 64
    )
    assert read["scope_id"] == shaped["scope_id"]


@pytest.mark.parametrize(
    "body,kwargs",
    [
        (b"<bill><ref/><ref/></bill>", {"max_observations": 1}),
        (b"<bill/>", {"max_bytes": 1}),
        (b"<bill><section><ref/></section></bill>", {"max_depth": 2}),
        (b'<!DOCTYPE bill [<!ENTITY e "bad">]><bill>&e;</bill>', {}),
        (b"<bill><ref/></broken>", {}),
    ],
)
def test_bill_refuses_incomplete_or_capped_reads(body, kwargs):
    with pytest.raises(ValueError):
        scan_bill_references(body, **kwargs)


def test_bill_callback_failure_survives():
    error = RuntimeError("sink failure")

    def fail(_):
        raise error

    with pytest.raises(RuntimeError) as caught:
        scan_bill_references(b"<bill><ref/></bill>", on_reference=fail)
    assert caught.value is error
