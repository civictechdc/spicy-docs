"""Tesseract backend contract: pinned settings, refusal of a missing or other model before any engine loads, pixel
lines to normalized top-left boxes, and, with libtesseract and Homebrew's tessdata_fast, real recognition whose
identity names the exact model file and whose boxes land where the native layer and Apple Vision put the same line.
"""

import hashlib
import os
import platform
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from spicy_docs.extraction import DefaultReader, ExtractionError, Raster
from spicy_docs.extraction.ocr import _TESSDATA, AppleVision, Tesseract, _libtesseract


def raster(width=200, height=100):
    out = BytesIO()
    Image.new("RGB", (width, height), "white").save(out, format="PNG")
    return Raster(out.getvalue(), width, height)


def test_settings_are_pinned_models_and_text_page_segmentation_modes():
    backend = Tesseract()
    assert (backend.model, backend.language, backend.psm) == ("best", "eng", 3)
    assert backend.configuration()["engine_mode"] == "lstm-only"
    assert backend.configuration()["model_file"] is None  # Unknown until the engine reads the file.
    for bad in ({"model": "legacy"}, {"language": "deu"}):
        with pytest.raises(ValueError, match="no pinned Tesseract model"):
            Tesseract(**bad)
    for psm in (0, 1, 2, 12, 14, True, "3"):  # OSD needs a second model; 2 only segments.
        with pytest.raises(ValueError, match="page_segmentation_mode"):
            Tesseract(page_segmentation_mode=psm)


def test_missing_or_other_model_is_refused_naming_the_file_and_its_source(tmp_path, monkeypatch):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    with pytest.raises(
        ExtractionError, match="tessdata_best's eng.traineddata: pass tessdata_dir or set TESSDATA_PREFIX"
    ):
        Tesseract().recognize(raster())
    with pytest.raises(
        ExtractionError, match=r"eng.traineddata is unreadable .* from github.com/tesseract-ocr/tessdata_best"
    ):
        Tesseract(tessdata_dir=tmp_path).require_reproducible_identity()
    # A fast model where best was asked for is named as such, never loaded in its place.
    fast = b"a stand-in fast model"
    monkeypatch.setitem(_TESSDATA, ("eng", "fast"), (hashlib.sha256(fast).hexdigest(), len(fast)))
    (tmp_path / "eng.traineddata").write_bytes(fast)
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    with pytest.raises(
        ExtractionError, match="is not github.com/tesseract-ocr/tessdata_best's eng.traineddata but tessdata_fast's"
    ) as error:
        Tesseract().recognize(raster())
    assert error.value.details["bytes"] == len(fast)
    (tmp_path / "eng.traineddata").write_bytes(b"something else")
    with pytest.raises(ExtractionError, match="is not .*tessdata_best's eng.traineddata$"):
        Tesseract().recognize(raster())


def test_pixel_lines_become_normalized_top_left_blocks_and_raw_keeps_them():
    seen = []

    def engine(image):
        seen.append(image)
        return [
            ("Heading\n\n", 91.5, [20, 10, 180, 30]),
            ("  \n", 0.0, [0, 40, 5, 45]),
            ("1,500.00\n", 88.0, [40, 60, 120, 90]),
        ]

    backend = Tesseract(engine=engine)
    result = backend.recognize(image := raster())
    assert seen == [image]  # The raster itself; decoding is the engine's.
    assert result.text == "Heading\n1,500.00"  # Line endings dropped, a blank line not a block.
    heading = result.blocks[0]
    assert (heading.box.x0, heading.box.y0, heading.box.x1, heading.box.y1) == (0.1, 0.1, 0.9, 0.3)
    assert heading.confidence == pytest.approx(0.915)
    assert result.raw["detections"][1] == ("  \n", 0.0, [0, 40, 5, 45])  # Raw keeps every line as given.
    configuration = result.configuration
    assert configuration["engine_injected"] is True and configuration["version"] is None
    with pytest.raises(ValueError, match="no reproducible identity"):
        backend.require_reproducible_identity()


def _pinned_fast_dir():
    for directory in filter(None, (os.environ.get("TESSDATA_PREFIX"), "/opt/homebrew/share/tessdata")):
        model = Path(directory) / "eng.traineddata"
        if model.is_file() and hashlib.sha256(model.read_bytes()).hexdigest() == _TESSDATA["eng", "fast"][0]:
            return directory
    return None


def _has_libtesseract():
    try:
        return bool(_libtesseract())
    except ExtractionError:
        return False


FAST = _pinned_fast_dir()
needs_tesseract = pytest.mark.skipif(
    FAST is None or not _has_libtesseract(),
    reason="needs libtesseract 5 and tessdata_fast's eng.traineddata (Homebrew tesseract, or TESSDATA_PREFIX)",
)


def fixture_page():
    with pymupdf.open() as document:
        page = document.new_page(width=300, height=160)
        page.insert_text((20, 50), "Keep this sentence.", fontsize=20)
        page.insert_text((20, 120), "Paid 1,500.00 in 2026.", fontsize=16)
        return document.tobytes()


def render(raw_rgb):
    with DefaultReader(dpi=200, raw_rgb=raw_rgb).open(fixture_page(), "application/pdf") as document:
        page = document.page(1)
        return page.render(), page.native()


@needs_tesseract
def test_reads_png_and_raw_pixels_alike_with_one_engine_and_names_the_model_file():
    (png, _), (raw, _) = render(False), render(True)
    backend = Tesseract(model="fast", tessdata_dir=FAST)
    first, second = backend.recognize(png), backend.recognize(raw)
    assert first.text == second.text == "Keep this sentence.\nPaid 1,500.00 in 2026."
    assert first.raw == second.raw and all(0.5 < block.confidence <= 1 for block in first.blocks)
    handle = backend.engine.handle
    assert backend.recognize(png).text == first.text and backend.engine.handle == handle
    identity = backend.require_reproducible_identity()
    sha256, size = _TESSDATA["eng", "fast"]
    assert identity["model_file"] == {
        "sha256": sha256,
        "bytes": size,
        "source": "github.com/tesseract-ocr/tessdata_fast",
    }
    assert identity["version"].startswith("5.") and identity["machine"] and identity["model"] == "fast"
    assert identity["page_segmentation_mode"] == 3 and identity["engine_injected"] is False
    backend.close()
    assert backend.engine is None and backend.configuration()["model_file"] is None
    assert backend.recognize(raw).text == first.text  # A closed backend builds a new engine.


@needs_tesseract
def test_boxes_use_the_native_layers_coordinates():
    image, native = render(True)
    result = Tesseract(model="fast", tessdata_dir=FAST).recognize(image)
    assert len(result.blocks) == len(native.blocks) == 2
    for ocr, line in zip(result.blocks, native.blocks, strict=True):
        # Tesseract boxes the ink; PyMuPDF the font's full height. The ink sits inside the line's box.
        assert line.box.x0 - 0.02 <= ocr.box.x0 < ocr.box.x1 <= line.box.x1 + 0.02
        assert line.box.y0 - 0.02 <= ocr.box.y0 < ocr.box.y1 <= line.box.y1 + 0.02


@needs_tesseract
@pytest.mark.skipif(platform.system() != "Darwin" or find_spec("Vision") is None, reason="Apple Vision runs on macOS")
def test_boxes_agree_with_apple_vision_on_the_same_page():
    image, _ = render(True)
    ours = Tesseract(model="fast", tessdata_dir=FAST).recognize(image)
    vision = AppleVision(language_correction=False).recognize(image)
    assert ours.text == vision.text
    for a, b in zip(ours.blocks, vision.blocks, strict=True):
        assert (a.box.x0, a.box.y0, a.box.x1, a.box.y1) == pytest.approx(
            (b.box.x0, b.box.y0, b.box.x1, b.box.y1), abs=0.03
        )
