import hashlib

import pytest

from spicy_docs.extraction import Box, PageContent, PageResult, TextBlock
from spicy_docs.sources.federal_register.historical_documents import (
    HistoricalFrDocumentError,
    HistoricalFrRegion,
    HistoricalFrSelection,
    read_historical_fr_document,
)

BODY = b"%PDF-1.5\nretained original\n%%EOF\n"
DIGEST = "sha256:" + hashlib.sha256(BODY).hexdigest()


def page(number, blocks, **metadata):
    return PageResult(
        {"page": number, "source_sha256": DIGEST[7:], "source_size_bytes": len(BODY), **metadata},
        PageContent(tuple(blocks), ()),
    )


class Extractor:
    def __init__(self, results):
        self.results = results
        self.request = None

    def extract(self, body, **kwargs):
        self.request = (body, kwargs)
        yield from self.results


def selection(*regions):
    return HistoricalFrSelection("FR-1939-11-17", "39-4239", tuple(regions))


def read(selected, results, **kwargs):
    return read_historical_fr_document(
        BODY, expected_sha256=DIGEST, selection=selected, extractor=Extractor(results), **kwargs
    )


def test_selection_order_and_original_page_evidence():
    left = HistoricalFrRegion(1, "4603", Box(0, 0, 0.5, 1))
    right = HistoricalFrRegion(1, "4603", Box(0.5, 0, 1, 1))
    second = HistoricalFrRegion(2, "4604", Box())
    first_page = page(1, [TextBlock("right", Box(0.6, 0.2, 0.9, 0.3)), TextBlock("left", Box(0.1, 0.2, 0.4, 0.3))])
    extractor = Extractor([page(2, [TextBlock("continued", Box())]), first_page])
    result = read_historical_fr_document(
        BODY, expected_sha256=DIGEST, selection=selection(left, right, second), extractor=extractor
    )
    assert result.text == "left\nright\ncontinued"
    assert result.regions[0].page_evidence is first_page
    assert result.regions[0].page_evidence.text == "right\nleft"
    assert extractor.request == (BODY, {"media_type": "application/pdf", "pages": (1, 2)})
    assert result.source_sha256 == DIGEST
    assert "require review" in result.qualification


@pytest.mark.parametrize(
    "blocks,message",
    [
        ([TextBlock("clipped", Box(0.4, 0.2, 0.6, 0.3))], "clips"),
        ([TextBlock("unlocated")], "lacks coordinates"),
        ([TextBlock("outside", Box(0.6, 0.2, 0.9, 0.3))], "no text"),
    ],
)
def test_unresolved_boundaries_refuse(blocks, message):
    with pytest.raises(HistoricalFrDocumentError, match=message):
        read(selection(HistoricalFrRegion(1, "4603", Box(0, 0, 0.5, 1))), [page(1, blocks)])


@pytest.mark.parametrize(
    "results,message",
    [
        ([], "every selected page"),
        ([page(2, [])], "unexpected"),
        ([page(1, []), page(1, [])], "repeated"),
        ([page(1, [], source_sha256="0" * 64)], "different source"),
        ([page(1, [], source_size_bytes=1)], "size differs"),
    ],
)
def test_incomplete_or_misattributed_page_evidence_refuses(results, message):
    with pytest.raises(HistoricalFrDocumentError, match=message):
        read(selection(HistoricalFrRegion(1, "4603", Box())), results)


def test_original_identity_and_input_text_bounds():
    selected = selection(HistoricalFrRegion(1, "4603", Box()))
    with pytest.raises(HistoricalFrDocumentError, match="digest differs"):
        read_historical_fr_document(BODY, expected_sha256="sha256:" + "0" * 64, selection=selected)
    with pytest.raises(HistoricalFrDocumentError, match="byte bound"):
        read(selected, [], max_bytes=1)
    with pytest.raises(HistoricalFrDocumentError, match="text bound"):
        read(selected, [page(1, [TextBlock("long", Box())])], max_characters=2)
    with pytest.raises(HistoricalFrDocumentError, match="positive integers"):
        read(selected, [], max_characters=False)


def test_overlap_refuses_and_printed_identifiers_remain_literal():
    region = HistoricalFrRegion(1, "4603 (caller declaration)", Box())
    with pytest.raises(HistoricalFrDocumentError, match="overlap"):
        selection(region, region)
    result = read(selection(region), [page(1, [TextBlock("OCR 82841", Box())])])
    assert result.text == "OCR 82841"
    assert result.selection.document_number == "39-4239"
    assert result.regions[0].selection.printed_page == "4603 (caller declaration)"


def test_late_extractor_failure_does_not_return_partial_document():
    class Failing:
        def extract(self, *args, **kwargs):
            yield page(1, [TextBlock("first", Box())])
            raise RuntimeError("backend failed after first page")

    with pytest.raises(RuntimeError, match="backend failed"):
        read_historical_fr_document(
            BODY,
            expected_sha256=DIGEST,
            selection=selection(HistoricalFrRegion(1, "4603", Box()), HistoricalFrRegion(2, "4604", Box())),
            extractor=Failing(),
        )
