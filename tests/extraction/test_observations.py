"""Shared observations retain provider order and distinguish inspected from measured geometry."""

from spicy_docs.extraction import (
    Box,
    FullPage,
    Observation,
    PageContent,
    PageResult,
    Raster,
    Recognition,
    TableCell,
    TableObservation,
    TextBlock,
)
from spicy_docs.reconstruction.evidence import EvidenceDocument, evidence_from_pages


def test_unplaced_ocr_reaches_evidence_without_inventing_geometry():
    class Backend:
        def recognize(self, image):
            return Recognition("Heading\nBody", {"backend": "injected"}, {"answer": "original"})

    class Page:
        def render(self):
            return Raster(b"image", 10, 10)

    content = FullPage(Backend()).extract(Page())
    assert content.blocks[0].box is None
    assert content.observations[0].inspected_region == Box()
    assert content.observations[0].raw == {"answer": "original"}
    evidence = evidence_from_pages([PageResult({"page": 1}, content)])
    assert evidence.blocks[0].text == "Heading\nBody"
    assert evidence.blocks[0].box is None
    assert evidence.blocks[0].runs[0].font is None
    assert evidence.blocks[0].runs[0].bold is None
    assert EvidenceDocument.from_json(evidence.to_json()) == evidence


def test_shared_evidence_preserves_provider_order_and_does_not_merge_columns():
    blocks = (
        TextBlock("left", Box(0, 0.5, 0.4, 0.6), observation="full"),
        TextBlock("right", Box(0.6, 0, 1, 0.1), observation="full"),
    )
    observation = Observation("full", "left\nright", {}, {}, blocks)
    evidence = evidence_from_pages([PageResult({"page": 1}, PageContent(blocks, (observation,)))])
    assert [block.text for block in evidence.blocks] == ["left", "right"]


def test_provider_tables_preserve_unknown_empty_and_merged_cell_metadata():
    table = TableObservation(
        1,
        None,
        1,
        2,
        (("", None),),
        ((None, None),),
        raw={"cells": "original"},
        cell_details=(TableCell(0, 0, "", column_span=2, column_header=True),),
    )
    result = Recognition("", {}, {}, tables=(table,))
    assert result.tables[0].cells == (("", None),)
    assert result.tables[0].cell_details[0].column_span == 2


def test_generic_native_provider_does_not_require_pymupdf_raw():
    blocks = (TextBlock("native provider", observation="native"),)
    observation = Observation("native", "native provider", {"backend": "custom"}, {"original": True}, blocks)
    evidence = evidence_from_pages([PageResult({"page": 1}, PageContent(blocks, (observation,)))])
    assert evidence.blocks[0].text == "native provider"
    assert evidence.blocks[0].runs[0].bold is None


def test_duplicate_native_text_geometry_keeps_distinct_observed_styles():
    box = Box(0.1, 0.1, 0.2, 0.2)
    blocks = (TextBlock("A", box, observation="native"), TextBlock("A", box, observation="native"))
    raw = {
        "blocks": [{"lines": [{"spans": [{"text": "A", "font": "one"}]}, {"spans": [{"text": "A", "font": "two"}]}]}]
    }
    observation = Observation("native", "A\nA", {"backend": "pymupdf"}, raw, blocks)
    evidence = evidence_from_pages([PageResult({"page": 1}, PageContent(blocks, (observation,)))])
    assert [block.runs[0].font for block in evidence.blocks] == ["one", "two"]


def test_regional_insertion_preserves_native_column_order():
    import io

    from PIL import Image

    from spicy_docs.extraction import NativeWithRegions

    boxes = (Box(0.1, 0.1, 0.4, 0.2), Box(0.1, 0.6, 0.4, 0.7), Box(0.6, 0.1, 0.9, 0.2), Box(0.6, 0.6, 0.9, 0.7))
    blocks = tuple(
        TextBlock(text, box)
        for text, box in zip(("left first", "left last", "right first", "right last"), boxes, strict=True)
    )

    class Backend:
        def recognize(self, image):
            return Recognition("recognized right first", {}, {})

    class Page:
        number, has_native_layer = 1, True

        def native(self):
            return Recognition("\n".join(block.text for block in blocks), {"backend": "fixture"}, {}, blocks)

        def render(self):
            image = Image.new("RGB", (100, 100), "white")
            out = io.BytesIO()
            image.save(out, format="PNG")
            return Raster(out.getvalue(), 100, 100)

    result = NativeWithRegions(Backend(), {1: [Box(0.5, 0, 1, 0.3)]}).extract(Page())
    assert result.text == "left first\nleft last\nrecognized right first\nright last"
    assert result.blocks[2].box is None
