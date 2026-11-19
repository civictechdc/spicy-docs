"""Extraction API contract: native and injected-backend observations carry source sha256 and page metadata,
tables are off unless requested, and page or region selection is validated before any backend call. Reader
injection is lazy and closes with the stream. NativeOrOcr keeps a sane native layer and recognizes the rest,
recording which and why; raw RGB rendering skips the PNG and crops stay raw.
"""

import math
import runpy
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from spicy_docs.extraction import (
    RAW_RGB,
    Box,
    DefaultReader,
    DocumentExtractor,
    ExtractionError,
    FullPage,
    NativeGeometryError,
    NativeOrOcr,
    NativeText,
    NativeWithRegions,
    Raster,
    Recognition,
    TableObservation,
    TextBlock,
    control_characters,
)
from spicy_docs.extraction.gpo_normalize import normalize_gpo_pages
from spicy_docs.transport.credentials import CredentialRefusedError


def png(size=(100, 80)):
    out = BytesIO()
    Image.new("RGB", size, "white").save(out, format="PNG")
    return out.getvalue()


def pdf(*, rotation=0):
    with pymupdf.open() as document:
        page = document.new_page(width=300, height=400)
        page.insert_text((30, 40), "Native heading")
        page.insert_text((30, 340), "Keep this sentence.")
        page.insert_image(pymupdf.Rect(30, 80, 270, 160), stream=png())
        page.set_rotation(rotation)
        document.new_page(width=300, height=400)
        return document.tobytes()


def pdf_with_table():
    """A one-page PDF with a drawn two-column, two-row grid PyMuPDF's line-based ``find_tables`` detects: an
    account label column and an amount column, the shape ``docs/sources/govinfo-bodies.md`` measures against
    ``htm``'s 841/190 intact appropriations rows."""
    with pymupdf.open() as document:
        page = document.new_page(width=300, height=200)
        x0, y0, x1, y1 = 20, 20, 280, 180
        xm, ym = 150, 100
        for start, end in (
            ((x0, y0), (x1, y0)),
            ((x0, ym), (x1, ym)),
            ((x0, y1), (x1, y1)),
            ((x0, y0), (x0, y1)),
            ((xm, y0), (xm, y1)),
            ((x1, y0), (x1, y1)),
        ):
            page.draw_line(start, end)
        page.insert_text((30, 50), "Account")
        page.insert_text((160, 50), "Amount")
        page.insert_text((30, 140), "Widgets")
        page.insert_text((160, 140), "100")
        return document.tobytes()


class Backend:
    def __init__(self, text="Image observation"):
        self.text, self.images = text, []

    def recognize(self, image):
        self.images.append(image)
        return Recognition(
            self.text, {"backend": "test"}, {"original": self.text}, (TextBlock(self.text, Box(0.1, 0.2, 0.8, 0.9)),)
        )


def test_native_pdf_source_identity_and_blank_control():
    source = pdf()
    results = list(DocumentExtractor(NativeText()).extract(source, media_type="application/pdf"))
    assert results[0].text == "Native heading\nKeep this sentence."
    assert results[0].metadata["source_sha256"] == sha256(source).hexdigest()
    assert results[0].metadata["page"] == 1
    assert results[0].content.observations[0].raw["blocks"]
    assert results[1].text == ""
    assert results[1].metadata["page"] == 2
    assert not results[0].content.observations[0].images


def test_default_extractor_selects_docling_and_preserves_300_dpi_raster():
    from spicy_docs.extraction import Docling

    extractor = DocumentExtractor()
    assert isinstance(extractor.strategy, FullPage)
    assert isinstance(extractor.strategy.backend, Docling)
    assert extractor.reader.dpi == 300
    with extractor.reader.open(pdf(), "application/pdf") as document:
        raster = document.page(1).render()
    with Image.open(BytesIO(raster.data)) as image:
        assert image.info["dpi"] == pytest.approx((300, 300), abs=0.01)
    # An explicit strategy keeps the existing reader default unless a reader is supplied.
    assert DocumentExtractor(NativeText()).reader.dpi == 200


def test_tables_option_is_off_by_default():
    source = pdf_with_table()
    results = list(DocumentExtractor(NativeText()).extract(source, media_type="application/pdf"))
    assert results[0].tables == ()
    # Text extraction is unaffected either way: the observation stays beside it.
    assert "Account" in results[0].text
    assert "Amount" in results[0].text


def test_table_observation_is_built_from_a_drawn_two_column_table():
    source = pdf_with_table()
    results = list(DocumentExtractor(NativeText(), tables=True).extract(source, media_type="application/pdf"))
    tables = results[0].tables
    assert len(tables) == 1
    table = tables[0]
    assert isinstance(table, TableObservation)
    assert table.page == 1
    assert table.row_count == 2
    assert table.column_count == 2
    assert table.cells == (("Account", "Amount"), ("Widgets", "100"))
    assert len(table.cell_boxes) == 2 and all(len(row) == 2 for row in table.cell_boxes)
    assert all(box is None or isinstance(box, Box) for row in table.cell_boxes for box in row)
    # The table sits within the page's normalized bounds and is not merged into the text.
    assert 0 <= table.bbox.x0 < table.bbox.x1 <= 1
    assert 0 <= table.bbox.y0 < table.bbox.y1 <= 1
    assert table.confidence is None
    assert results[0].text == "Account\nAmount\nWidgets\n100"


GPO_PDF_TABLE_FIXTURES = Path(__file__).parents[1] / "fixtures/gpo_pdf_tables"


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_table_boxes_locate_their_printed_cells_after_page_rotation(rotation):
    with pymupdf.open(stream=pdf_with_table(), filetype="pdf") as document:
        document[0].set_rotation(rotation)
        source = document.tobytes()
    (result,) = DocumentExtractor(NativeText(), tables=True).extract(source, media_type="application/pdf")
    found = []
    with pymupdf.open(stream=source, filetype="pdf") as document:
        page = document[0]
        for table in result.tables:
            for cells, boxes in zip(table.cells, table.cell_boxes, strict=True):
                for cell, box in zip(cells, boxes, strict=True):
                    if not cell:
                        continue
                    assert box is not None
                    displayed = pymupdf.Rect(
                        box.x0 * page.rect.width,
                        box.y0 * page.rect.height,
                        box.x1 * page.rect.width,
                        box.y1 * page.rect.height,
                    )
                    assert page.get_textbox(displayed * page.derotation_matrix).strip() == cell
                    found.append(cell)
    assert sorted(found) == ["100", "Account", "Amount", "Widgets"]


def test_rotated_original_senate_table_box_contains_its_governing_heading():
    fixture = Path(__file__).parents[1] / "fixtures/senate_expenditures/2011-ledger-review.pdf"
    source = fixture.read_bytes()
    assert sha256(source).hexdigest() == "8dd72a695bb1718c47d35e39aa2fbd172ae0485fc00ed8d12d7941f239f87b8a"
    (result,) = DocumentExtractor(NativeText(), tables=True).extract(source, media_type="application/pdf", pages=[1])
    table = result.tables[0]
    box = table.cell_boxes[0][6]
    assert box is not None
    with pymupdf.open(stream=source, filetype="pdf") as document:
        page = document[0]
        displayed = pymupdf.Rect(
            box.x0 * page.rect.width,
            box.y0 * page.rect.height,
            box.x1 * page.rect.width,
            box.y1 * page.rect.height,
        )
        text = page.get_textbox(displayed * page.derotation_matrix)
    assert all(label in text for label in ("NET FUNDS", "AVAILABLE AS", "OF", "04/01/2011", "($)"))


def test_table_detection_preserves_the_original_cropped_page_geometry_and_text():
    fixture = Path(__file__).parents[1] / "fixtures/senate_expenditures/2021-no-year-context-review.pdf"
    source = fixture.read_bytes()
    with DefaultReader().open(source, "application/pdf") as document:
        page = document.page(3)
        before = page.native()
        image_before = page.render()
        tables = page.find_tables()
        assert page.native() == before
        assert page.render() == image_before
    assert len(tables) == 1
    assert tables[0].bbox.x1 < 1 and tables[0].bbox.y1 < 1
    assert any(cell and "18,000,000.00" in cell for row in tables[0].cells for cell in row)


def test_table_observation_on_a_real_committee_report_page():
    """Pinned to page 11 of CRPT-113srpt77 (sha256 asserted; provenance in fixtures/gpo_pdf_tables/README.md),
    an "Office of the Secretary and Executive Management" account table. GPO rules only the header, the
    fifteen-account body block and the total, so PyMuPDF's line-based ``find_tables`` reports three ruled rows
    with newline-joined multi-account cells, not fifteen account rows; docs/sources/govinfo-bodies.md
    reconstructs the per-account rows from that geometry, and a cell is ``None`` exactly where its box is ``None``."""
    fixture = GPO_PDF_TABLE_FIXTURES / "CRPT-113srpt77.page11.pdf"
    source = fixture.read_bytes()
    assert sha256(source).hexdigest() == "54264b3e646aaf814f99e2d768975609bcfc9fd4fb7e61ec6efab1571bb31dfc"

    results = list(DocumentExtractor(NativeText(), tables=True).extract(source, media_type="application/pdf"))
    assert len(results) == 1
    tables = results[0].tables
    assert len(tables) == 1
    table = tables[0]
    assert table.row_count == 3
    assert table.column_count == 4
    assert len(table.cells) == 3 and all(len(row) == 4 for row in table.cells)
    assert len(table.cell_boxes) == 3 and all(len(row) == 4 for row in table.cell_boxes)

    header, body, total = table.cells
    assert header[0] == ""
    assert header[1] == "Fiscal year 2013\nenacted 1"
    assert header[2] == "Fiscal year 2014\nbudget request"
    assert header[3] == "Committee\nrecommendations"

    # 15 accounts plus the body cell's own trailing "Total," label line --
    # GPO rules no boundary between them, so both live in this one cell; the
    # separately-ruled total row below carries the matching total amounts.
    accounts = body[0].split("\n")
    assert len(accounts) == 16
    assert accounts[0].startswith("Immediate Office of the Secretary ")
    assert accounts[-1].startswith("Total, Office of the Secretary and Executive Management")
    enacted = body[1].split("\n")
    assert len(enacted) == 15 and enacted[0] == "4,280" and enacted[-1] == "( 3 )"

    assert total == (None, "129,827", "126,554", "123,600")
    # The model docstring's invariant: a cell is None exactly where its box
    # is None (no cell region there at all, not a zero-sized one) -- pinned
    # on the total row's own empty first cell and checked over every cell.
    assert table.cell_boxes[2][0] is None
    assert all(
        (cell is None) == (box is None)
        for row_cells, row_boxes in zip(table.cells, table.cell_boxes, strict=True)
        for cell, box in zip(row_cells, row_boxes, strict=True)
    )
    assert table.confidence is None
    # Recovering per-account rows from this geometry (label first cell, amount
    # last cell) is a measurement-time reconstruction over these newline-split
    # cells, not something the frozen record does itself -- see
    # docs/sources/govinfo-bodies.md, "Table geometry recovered from the PDF".


def test_image_and_pdf_share_backend_and_override_api():
    backend = Backend()
    extractor = DocumentExtractor(NativeText())
    source = pdf()
    results = list(extractor.extract(source, media_type="application/pdf", overrides={2: FullPage(backend)}))
    assert "Native heading" in results[0].text
    assert results[1].text == "Image observation"
    assert len(backend.images) == 1
    image = next(DocumentExtractor(FullPage(backend)).extract(png(), media_type="image/png"))
    assert image.text == results[1].text
    assert image.metadata["geometry"]["display_size"] == [100, 80]
    assert backend.images[-1].width == 100  # Images are not upscaled to PDF DPI.
    with pytest.raises(ExtractionError, match="native extraction"):
        next(extractor.extract(png(), media_type="image/png"))


@pytest.mark.parametrize("pages", [[], [0], [3], [1, 1], [True], [1.0]])
def test_invalid_selection_is_rejected_before_recognition(pages):
    backend = Backend()
    with pytest.raises(ValueError):
        list(DocumentExtractor(FullPage(backend)).extract(pdf(), media_type="application/pdf", pages=pages))
    assert not backend.images


def test_reader_is_injected_lazy_and_closed_on_generator_close():
    events = []

    class Page:
        number, geometry, has_native_layer = 1, {}, True

        def native(self):
            events.append("native")
            return Recognition("x", {}, {}, (TextBlock("x", Box()),))

        def render(self):
            pytest.fail("native mode must not render")

    class Reader:
        @contextmanager
        def open(self, source, media_type):
            class Document:
                page_count = 1_000_000_000

                def page(self, number):
                    events.append(number)
                    return Page()

            events.append("open")
            try:
                yield Document()
            finally:
                events.append("close")

    stream = DocumentExtractor(NativeText(), reader=Reader()).extract(b"input", media_type="application/pdf")
    assert events == []
    assert next(stream).text == "x"
    stream.close()
    assert events == ["open", 1, "native", "close"]


def test_regions_keep_native_and_retain_replaced_observation():
    backend = Backend()
    region = Box(0, 0, 1, 0.18)
    result = next(
        DocumentExtractor(NativeWithRegions(backend, {1: [region]})).extract(
            pdf(), media_type="application/pdf", pages=[1]
        )
    )
    assert result.text == "Image observation\nKeep this sentence."
    assert result.content.observations[0].text == "Native heading\nKeep this sentence."
    assert len(result.content.observations) == 2
    block = result.content.blocks[0]
    actual_crop = backend.images[0].box
    assert block.box == actual_crop.place(Box(0.1, 0.2, 0.8, 0.9))
    assert block.observation == "region-1"
    assert result.content.observations[1].raw == {"original": "Image observation"}


@pytest.mark.parametrize("error_type", [ExtractionError, CredentialRefusedError])
def test_later_region_failure_retains_earlier_observations_without_completing_page(error_type):
    class FailsLater(Backend):
        def recognize(self, image):
            if self.images:
                raise error_type("second region failed")
            return super().recognize(image)

    regions = [Box(0, 0, 1, 0.2), Box(0, 0.5, 1, 0.7)]
    with pytest.raises(error_type) as error:
        next(
            DocumentExtractor(NativeWithRegions(FailsLater(), {2: regions})).extract(
                pdf(), media_type="application/pdf", pages=[2]
            )
        )
    observations = error.value.details["observations"]
    assert [o.id for o in observations] == ["native", "region-1"]
    assert observations[1].text == "Image observation"
    assert observations[1].images[0].data.startswith(b"\x89PNG")
    assert error.value.details["failed_image"].box.y0 >= 0.49


@pytest.mark.parametrize("regions", [[Box(0, 0, 1, 0.08)], [Box(0, 0, 1, 0.2), Box(0, 0.1, 1, 0.3)]])
def test_clipped_native_or_overlapping_regions_fail_before_model(regions):
    backend = Backend()
    with pytest.raises(ValueError):
        next(
            DocumentExtractor(NativeWithRegions(backend, {1: regions})).extract(
                pdf(), media_type="application/pdf", pages=[1]
            )
        )
    assert backend.images == []


def test_region_bound_is_enforced_and_accepts_its_limit():
    backend = Backend()
    boxes = [Box(0, i / 64, 1, (i + 1) / 64) for i in range(64)]
    # A one-pixel-per-strip render avoids introducing accidental rounding overlap.
    extractor = DocumentExtractor(NativeWithRegions(backend, {2: boxes}), reader=DefaultReader(dpi=72))
    with pymupdf.open() as document:
        document.new_page(width=64, height=64)
        document.new_page(width=64, height=64)
        source = document.tobytes()
    result = next(extractor.extract(source, media_type="application/pdf", pages=[2]))
    assert len(result.content.observations) == 65 and len(backend.images) == 64
    with pytest.raises(ValueError, match="at most 64"):
        next(
            DocumentExtractor(NativeWithRegions(backend, {2: boxes + [Box()]})).extract(
                source, media_type="application/pdf", pages=[2]
            )
        )
    assert len(backend.images) == 64


def test_empty_native_layer_can_receive_a_regional_observation():
    backend = Backend()
    result = next(
        DocumentExtractor(NativeWithRegions(backend, {2: [Box(0, 0, 1, 0.5)]})).extract(
            pdf(), media_type="application/pdf", pages=[2]
        )
    )
    assert result.text == "Image observation"


def test_crop_can_cross_native_whitespace_without_refusing_meaningful_region():
    with pymupdf.open() as document:
        page = document.new_page(width=300, height=400)
        page.insert_text((30, 40), " ")
        page.insert_text((30, 100), "Preserve this line")
        source = document.tobytes()
    result = next(
        DocumentExtractor(NativeWithRegions(Backend(), {1: [Box(0, 0, 1, 0.1)]})).extract(
            source, media_type="application/pdf"
        )
    )
    assert "Preserve this line" in result.text
    assert result.content.observations[0].text == " \nPreserve this line"


def text_pdf(*lines, image=False):
    """One page per line of text; an empty line is a page without text, and ``image`` draws a picture on each."""
    with pymupdf.open() as document:
        for line in lines:
            page = document.new_page(width=600, height=400)
            if line:
                page.insert_text((10, 40), line, fontsize=8)
            if image:
                page.insert_image(pymupdf.Rect(30, 80, 270, 160), stream=png())
        return document.tobytes()


def issue(observation):
    (found,) = [i for i in observation.issues if i.code.startswith("native-text-")]
    return found.code, found.message


PROSE = "A native sentence long enough to pass the default fifty character rule."


def test_native_or_ocr_keeps_a_sane_layer_and_recognizes_a_short_page_that_draws_an_image():
    backend = Backend()
    pages = list(
        DocumentExtractor(NativeOrOcr(backend)).extract(
            text_pdf(PROSE, "Caption", "", ""), media_type="application/pdf"
        )
    )
    kept = pages[0].content.observations
    assert pages[0].text == PROSE and [o.id for o in kept] == ["native"]
    assert issue(kept[0]) == ("native-text-kept", "60 non-space characters")
    assert pages[0].metadata["strategy"] == "NativeOrOcr"
    # Short text and no image: nothing to recognize, so the empty or short native layer stands.
    assert [p.text for p in pages[1:]] == ["Caption", "", ""]
    assert issue(pages[3].content.observations[0]) == (
        "native-text-kept",
        "0 non-space characters, under 50; images drawn: 0",
    )
    assert backend.images == []

    pages = list(
        DocumentExtractor(NativeOrOcr(backend)).extract(text_pdf("Caption", image=True), media_type="application/pdf")
    )
    native, full = pages[0].content.observations
    assert pages[0].text == "Image observation" and (native.id, full.id) == ("native", "full")
    assert native.text == "Caption" and not [i for i in native.issues if i.code.startswith("native-text-")]
    assert issue(full) == ("native-text-replaced", "7 non-space characters, under 50; images drawn: 1")
    assert full.images == (backend.images[0],) and backend.images[0].data.startswith(b"\x89PNG")


def test_native_or_ocr_without_require_images_recognizes_every_short_page():
    backend = Backend()
    page = next(
        DocumentExtractor(NativeOrOcr(backend, require_images=False, min_chars=8)).extract(
            text_pdf("Caption"), media_type="application/pdf"
        )
    )
    assert page.text == "Image observation"
    assert issue(page.content.observations[1]) == ("native-text-replaced", "7 non-space characters, under 8")
    with pytest.raises(ValueError, match="min_chars"):
        NativeOrOcr(backend, min_chars=-1)


def test_native_or_ocr_recognizes_a_garbled_layer_by_the_default_or_an_injected_rule():
    # MuPDF passes codes it cannot map through as characters; the shifted CID font of 15943874 put
    # "Please complete the following fields." in the native layer as below.
    shifted = text_pdf(PROSE + " OHDVH FRPSOHWH WKH IROORZLQJ ILHOGV\x11")
    backend = Backend()
    page = next(DocumentExtractor(NativeOrOcr(backend)).extract(shifted, media_type="application/pdf"))
    assert page.text == "Image observation"
    assert page.content.observations[0].text.endswith("ILHOGV\x11")
    assert issue(page.content.observations[1]) == (
        "native-text-replaced",
        "garbled native text: 1 control or replacement characters",
    )

    def no_vowels(native):
        words = native.text.split()
        return "no vowels" if words and not any(set(w.lower()) & set("aeiou") for w in words) else None

    strategy = NativeOrOcr(backend, garble=no_vowels)
    pages = list(
        DocumentExtractor(strategy).extract(text_pdf(PROSE, "XYZ QRST WRDS " * 5), media_type="application/pdf")
    )
    assert [p.text for p in pages] == [PROSE, "Image observation"]
    assert issue(pages[1].content.observations[1])[1] == "garbled native text: no vowels"
    # The default rule is a plain function over the native observation, for a caller to compose.
    assert control_characters(pages[0].content.observations[0]) is None


def test_native_or_ocr_judges_normalized_text_so_a_gpo_footer_alone_does_not_pass():
    # The footer of a GPO hearing page whose body is an inserted scan (126680a5 p557's, retyped): 50+ characters raw.
    footer = [
        "VerDate Nov 24 2008",
        "10:22 Feb 03, 2020",
        "Jkt 000000",
        "PO 00000",
        "Frm 00558",
        "Fmt 6601",
        "Sfmt 6602",
        "C:\\USERS\\WR47328\\DESKTOP\\39567",
        "WILDA",
    ]
    with pymupdf.open() as document:
        page = document.new_page(width=600, height=800)
        page.insert_image(pymupdf.Rect(60, 60, 540, 700), stream=png())
        for i, line in enumerate(footer):
            page.insert_text((30, 720 + 8 * i), line, fontsize=6)
        source = document.tobytes()
    backend = Backend()
    raw = next(DocumentExtractor(NativeOrOcr(backend)).extract(source, media_type="application/pdf"))
    assert raw.text.startswith("VerDate") and issue(raw.content.observations[0])[0] == "native-text-kept"

    def gpo(text):
        return normalize_gpo_pages([text])[0][0]

    page = next(DocumentExtractor(NativeOrOcr(backend, normalize=gpo)).extract(source, media_type="application/pdf"))
    native, full = page.content.observations
    assert page.text == "Image observation" and native.text.startswith("VerDate")  # Retained as read, not normalized.
    # The qualified normalizer retains unrecognized printer labels as source text.
    assert gpo(native.text) == "WILDA"
    assert issue(full) == ("native-text-replaced", "5 non-space characters after normalize, under 50; images drawn: 1")


def test_native_or_ocr_recognizes_image_input_and_retains_native_evidence_on_failure():
    backend = Backend()
    page = next(DocumentExtractor(NativeOrOcr(backend)).extract(png(), media_type="image/png"))
    (full,) = page.content.observations
    assert page.text == "Image observation" and issue(full) == ("native-text-replaced", "no native text layer")

    class Refuses(Backend):
        def recognize(self, image):
            raise ExtractionError("recognizer refused", details={"provider": "raw"})

    with pytest.raises(ExtractionError) as error:
        next(
            DocumentExtractor(NativeOrOcr(Refuses())).extract(
                text_pdf("Caption", image=True), media_type="application/pdf"
            )
        )
    assert [o.text for o in error.value.details["observations"]] == ["Caption"]
    assert error.value.details["failed_image"].width == math.ceil(600 * 200 / 72)
    assert error.value.details["failure"] == {"provider": "raw"}


@pytest.mark.parametrize("bbox,reason", [((30, 30, 30, 50), "zero_area"), ((900, 30, 920, 50), "outside_page")])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_native_geometry_refusal_is_specific_and_fallback_is_explicit(monkeypatch, bbox, reason, rotation):
    source = pdf(rotation=rotation)
    original = pymupdf.Page.get_text

    def misplaced(page, *args, **kwargs):
        raw = original(page, *args, **kwargs)
        raw["blocks"][0]["lines"][0]["bbox"] = bbox
        return raw

    monkeypatch.setattr(pymupdf.Page, "get_text", misplaced)
    backend = Backend()
    strict = DocumentExtractor(NativeOrOcr(backend))
    with pytest.raises(NativeGeometryError) as caught:
        next(strict.extract(source, media_type="application/pdf", pages=[1]))
    assert caught.value.reason == reason
    assert caught.value.details["page"] == 1
    assert caught.value.details["line"]["bbox"] == bbox
    assert backend.images == []

    strategy = NativeOrOcr(backend, native_geometry_fallback=(reason,))
    page = next(DocumentExtractor(strategy).extract(source, media_type="application/pdf", pages=[1]))
    refused, recognized = page.content.observations
    assert page.text == "Image observation"
    assert refused.text == "" and refused.raw == caught.value.details
    assert refused.issues[0].code == "native-geometry-refused"
    assert issue(recognized) == ("native-text-replaced", f"native text geometry refused: {reason}")

    other = "outside_page" if reason == "zero_area" else "zero_area"
    with pytest.raises(NativeGeometryError):
        next(
            DocumentExtractor(NativeOrOcr(backend, native_geometry_fallback=(other,))).extract(
                source, media_type="application/pdf", pages=[1]
            )
        )


def test_geometry_fallback_does_not_hide_unrelated_native_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise ExtractionError("unrelated font failure")

    monkeypatch.setattr(pymupdf.Page, "get_text", fail)
    backend = Backend()
    with pytest.raises(ExtractionError, match="unrelated font failure"):
        next(
            DocumentExtractor(NativeOrOcr(backend, native_geometry_fallback=("zero_area",))).extract(
                pdf(), media_type="application/pdf", pages=[1]
            )
        )
    assert backend.images == []
    with pytest.raises(ValueError, match="geometry fallback"):
        NativeOrOcr(backend, native_geometry_fallback=("all_errors",))


def test_raw_rgb_reader_hands_over_unencoded_pixels_and_crops_stay_raw():
    backend = Backend()
    reader = DefaultReader(dpi=72, raw_rgb=True)
    pdf_page = next(DocumentExtractor(FullPage(backend), reader=reader).extract(pdf(), media_type="application/pdf"))
    image = backend.images[0]
    assert image.media_type == RAW_RGB and (image.width, image.height) == (300, 400)
    assert len(image.data) == 300 * 400 * 3 and pdf_page.content.observations[0].images == (image,)
    with pymupdf.open(stream=pdf(), filetype="pdf") as document:
        assert image.data == document[0].get_pixmap(dpi=72, alpha=False).samples

    next(DocumentExtractor(FullPage(backend), reader=reader).extract(png(), media_type="image/png"))
    assert backend.images[1].media_type == RAW_RGB and backend.images[1].data == b"\xff" * (100 * 80 * 3)

    next(
        DocumentExtractor(NativeWithRegions(backend, {1: [Box(0, 0, 1, 0.18)]}), reader=reader).extract(
            pdf(), media_type="application/pdf", pages=[1]
        )
    )
    region = backend.images[2]
    assert region.media_type == RAW_RGB and len(region.data) == region.width * region.height * 3
    assert region.data == image.data[: len(region.data)]  # The top rows, uncut: a full-width crop.
    with pytest.raises(ValueError, match="width \\* height \\* 3"):
        Raster(b"\x00" * 5, 1, 2, media_type=RAW_RGB)


def test_raw_rgb_and_png_renders_share_a_pixel_digest_and_validate_as_ocr_views():
    """OCR views are identified by decoded pixels (``reading.ocr_observations``), so a raw render and its PNG are
    one image, and a crop of either validates against a page rendered either way."""
    from spicy_docs.extraction.pages import crop
    from spicy_docs.reading.ocr_observations import OcrRegion, OcrView, pixels_sha256, validate_view_image

    pages = {}
    for raw in (False, True):
        with DefaultReader(raw_rgb=raw).open(pdf(), "application/pdf") as document:
            pages[raw] = document.page(1).render()
    png_page, raw_page = pages[False], pages[True]
    assert png_page.media_type == "image/png" and raw_page.media_type == RAW_RGB
    assert pixels_sha256(raw_page) == pixels_sha256(png_page) == pixels_sha256(png_page.data)
    region, reading = Box(0, 0, 1, 0.18), Recognition("Native heading", {}, None)
    for page, cropped_from in ((raw_page, raw_page), (raw_page, png_page), (png_page, raw_page)):
        part = crop(cropped_from, region)
        assert pixels_sha256(part) == pixels_sha256(crop(png_page, region))
        validate_view_image(page, OcrView(OcrRegion("heading", part, ()), reading))
        altered = Raster(
            bytes([255 - part.data[0]]) + part.data[1:], part.width, part.height, part.box, part.media_type
        )
        with pytest.raises(ValueError, match="do not match"):
            validate_view_image(page, OcrView(OcrRegion("heading", altered, ()), reading))
    validate_view_image(png_page, OcrView(OcrRegion("page", raw_page, ()), reading))


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_native_coordinates_follow_display_rotation(rotation):
    result = next(
        DocumentExtractor(NativeText()).extract(pdf(rotation=rotation), media_type="application/pdf", pages=[1])
    )
    first, last = result.content.blocks
    assert result.metadata["geometry"]["rotation"] == rotation
    if rotation == 0:
        assert first.box.y1 < last.box.y0
    elif rotation == 90:
        assert first.box.x0 > last.box.x1
    elif rotation == 180:
        assert first.box.y0 > last.box.y1
    else:
        assert first.box.x1 < last.box.x0


def test_bounds_and_image_content_type():
    backend = Backend()
    with pytest.raises(ValueError, match="max_input_bytes"):
        next(DocumentExtractor(FullPage(backend), max_input_bytes=1).extract(png(), media_type="image/png"))
    with pytest.raises(ExtractionError, match="max_pixels"):
        next(
            DocumentExtractor(FullPage(backend), reader=DefaultReader(max_pixels=10)).extract(
                png(), media_type="image/png"
            )
        )
    with pytest.raises(ValueError, match="media type"):
        next(DocumentExtractor(FullPage(backend)).extract(png(), media_type="image/jpeg"))
    assert not backend.images


def test_image_orientation_transparency_and_multiple_frames():
    backend = Backend()
    stream = BytesIO()
    image = Image.new("RGBA", (30, 20), (0, 0, 0, 0))
    exif = image.getexif()
    exif[274] = 6
    image.save(stream, format="PNG", exif=exif)
    result = next(DocumentExtractor(FullPage(backend)).extract(stream.getvalue(), media_type="image/png"))
    assert result.metadata["geometry"]["original_size"] == [30, 20]
    assert result.metadata["geometry"]["display_size"] == [20, 30]
    with Image.open(BytesIO(backend.images[-1].data)) as rendered:
        assert rendered.getpixel((0, 0)) == (255, 255, 255)

    stream = BytesIO()
    Image.new("RGB", (30, 20), "red").save(
        stream, format="TIFF", save_all=True, append_images=[Image.new("RGB", (30, 20), "blue")]
    )
    results = list(DocumentExtractor(FullPage(backend)).extract(stream.getvalue(), media_type="image/tiff"))
    assert [r.metadata["page"] for r in results] == [1, 2]
    assert all(r.metadata["page_count"] == 2 for r in results)
    assert results[0].metadata["source_sha256"] == results[1].metadata["source_sha256"]
    for image, expected in zip(backend.images[-2:], [(255, 0, 0), (0, 0, 255)], strict=True):
        with Image.open(BytesIO(image.data)) as rendered:
            assert rendered.getpixel((0, 0)) == expected


def test_recognition_cannot_silently_drop_body_when_blocks_are_supplied():
    with pytest.raises(ValueError, match="complete recognition text"):
        Recognition("all the text", {}, {}, (TextBlock("some text"),))


def test_offline_example_exercises_native_and_injected_paths():
    example = runpy.run_path(str(Path(__file__).parents[2] / "examples/pdf_extraction.py"))
    results = example["run_example"]()
    assert results[0]["metadata"]["strategy"] == "NativeText"
    assert results[1]["metadata"]["strategy"] == "FullPage"
    assert results[1]["observations"][0]["configuration"]["backend"] == "example-test-double"


@pytest.mark.parametrize(
    ("payload", "expected_format"),
    [
        (b'\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN"><html><body>Not Found</body></html>', "XHTML"),
        (b"<html><body>404 Error Page</body></html>", "HTML5"),
        (b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>', "SVG"),
    ],
)
def test_default_reader_refuses_markup_fallback_when_opening_application_pdf(monkeypatch, payload, expected_format):
    """Regression for ss-n8eq (LoC dot-gov 6HTC5FVAQW3DVHYRD7PVJGBBQS7GRZTL): MuPDF opens HTML/XHTML/SVG
    under ``filetype='pdf'`` with ``is_pdf == False``; ``DefaultReader`` must close the MuPDF handle and
    refuse instead of extracting markup as a fake 1-page PDF."""
    import pymupdf

    from spicy_docs.extraction.body_text import rendition_text

    opened_docs: list[pymupdf.Document] = []
    real_open = pymupdf.open

    def tracking_open(*args, **kwargs):
        doc = real_open(*args, **kwargs)
        opened_docs.append(doc)
        return doc

    monkeypatch.setattr(pymupdf, "open", tracking_open)

    with pytest.raises(ExtractionError, match=expected_format) as err, DefaultReader().open(payload, "application/pdf"):
        pytest.fail("non-PDF markup entered DefaultReader PDF context")
    assert err.value.details == {"detected_format": expected_format}
    assert len(opened_docs) == 1
    assert opened_docs[0].is_closed is True

    with pytest.raises(ExtractionError, match=expected_format):
        rendition_text(payload, rendition="pdf")
    assert len(opened_docs) == 2
    assert opened_docs[1].is_closed is True


def test_corrupt_and_zero_page_pdfs_raise_extraction_error_while_empty_selection_stays_value_error():
    with (
        pytest.raises(ExtractionError, match="PDF could not be opened") as corrupt_err,
        DefaultReader().open(b"plain text not a pdf", "application/pdf"),
    ):
        pytest.fail("corrupt stream entered DefaultReader context")
    assert corrupt_err.value.__cause__ is not None

    # Truncated PDF stream (mirrors LoC dot-gov MDQ4BAARW6OTVBNBQE7BACYBNCCTWQDO):
    # MuPDF opens the header with zero pages, which DocumentExtractor refuses as
    # ExtractionError rather than blaming caller page selection with ValueError.
    zero_page_pdf = b"%PDF-1.5\n3 0 obj\n<</Type /Page\n/Parent 1 0 R\n>>\nendobj\n"
    with DefaultReader().open(zero_page_pdf, "application/pdf") as opened:
        assert opened.page_count == 0
    with pytest.raises(ExtractionError, match="no pages"):
        list(DocumentExtractor(NativeText()).extract(zero_page_pdf, media_type="application/pdf"))
    with pytest.raises(ValueError, match="at least one distinct page"):
        list(DocumentExtractor(NativeText()).extract(zero_page_pdf, media_type="application/pdf", pages=[]))
