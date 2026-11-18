"""OCR backend contract: RapidOCR, AppleVision and MLX accept injected engines, preserve raw detections and
confidence, convert Apple's bottom-left coordinates to top-left, and refuse partial MLX generation; Docling
converts a rendered page once per converter and refuses a failed conversion. On macOS, Apple Vision reads a PNG
and raw pixels alike through one reused request.
"""

import platform
import subprocess
import sys
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pymupdf
import pytest
from PIL import Image

from spicy_docs.extraction import RAW_RGB, Box, DefaultReader, ExtractionError, Raster
from spicy_docs.extraction.ocr import MLX, AppleVision, Docling, RapidOCR


def raster():
    out = BytesIO()
    Image.new("RGB", (100, 100), "white").save(out, format="PNG")
    return Raster(out.getvalue(), 100, 100)


def test_rapidocr_accepts_injected_engine_and_preserves_quad_confidence_and_text():
    class Engine:
        def __call__(self, data):
            assert data.startswith(b"\x89PNG")
            return [([[10, 20], [80, 20], [80, 40], [10, 40]], "900.00", 0.9)], [0.01]

    result = RapidOCR(engine=Engine()).recognize(raster())
    assert result.text == "900.00"
    assert result.blocks[0].box == Box(0.1, 0.2, 0.8, 0.4)
    assert result.blocks[0].confidence == 0.9
    assert result.raw["detections"][0]["points"][0] == [10, 20]
    assert result.configuration["engine_injected"] is True
    assert result.configuration["options"] is None  # An injected engine's settings are not inferred.
    with pytest.raises(ValueError, match="configure an injected"):
        RapidOCR(engine=Engine(), intra_op_num_threads=2)


def test_apple_bottom_left_coordinates_become_top_left_without_losing_raw():
    seen = []

    def engine(image):
        seen.append(image)
        return [("stamp", 0.8, [0.1, 0.6, 0.3, 0.2])]

    backend = AppleVision(language_correction=False, engine=engine)
    result = backend.recognize(image := raster())
    assert seen == [image]  # The raster itself: no decode or re-encode before the engine.
    assert result.text == "stamp"
    assert abs(result.blocks[0].box.y0 - 0.2) < 1e-9
    assert result.blocks[0].box.y1 == 0.4
    assert result.raw["detections"][0][2] == [0.1, 0.6, 0.3, 0.2]
    configuration = result.configuration
    assert configuration["language_correction"] is False and configuration["engine_injected"] is True
    assert configuration["request_revision"] is None and "macos_build" in configuration
    with pytest.raises(ValueError, match="no reproducible identity"):
        backend.require_reproducible_identity()


def rows_raster(height=300, width=4):
    """Raw RGB whose every pixel names its row (red + 256 * green), so an engine can tell where its strip starts."""
    return Raster(
        b"".join(bytes((r % 256, r // 256, 0)) * width for r in range(height)), width, height, media_type=RAW_RGB
    )


class PageOfLines:
    """A stand-in engine over a page of lines given in whole-image rows: whole lines read whole, cut lines garbled.

    ``jitter`` moves every box it reports in a strip starting at the given row, as Vision's boxes for the same line
    differ a little between strips.
    """

    def __init__(self, lines, jitter=None):
        self.lines, self.jitter, self.strips = lines, jitter or {}, []

    def __call__(self, strip):
        assert strip.media_type == RAW_RGB
        top, height = strip.data[0] + 256 * strip.data[1], strip.height
        self.strips.append((top, top + height))
        found = []
        for text, upper, lower in self.lines:
            if lower <= top or upper >= top + height:
                continue
            whole = upper >= top and lower <= top + height
            upper, lower = max(upper, top), min(lower, top + height)
            upper, lower = upper + self.jitter.get(top, 0), lower + self.jitter.get(top, 0)
            box = [0.1, (top + height - lower) / height, 0.8, (lower - upper) / height]
            found.append((text if whole else text[:2] + "~", 0.9, box))
        return found


def test_apple_vision_bands_read_each_line_once_in_order_and_drop_cut_copies():
    lines = [(f"line {i:02d}", 3 + 20 * i, 15 + 20 * i) for i in range(15)]  # 12 rows tall, every 20 rows
    engine = PageOfLines(lines)
    backend = AppleVision(bands=3, engine=engine)
    result = backend.recognize(rows_raster())
    assert result.text == "\n".join(text for text, _, _ in lines)
    assert engine.strips == [(0, 106), (94, 206), (194, 300)]  # Thirds, each 2% of 300 rows past a boundary.
    assert result.raw["band_rows"] == [[0, 106], [94, 206], [194, 300]]
    # Lines 4, 5, 9 and 10 reach past a strip edge; each is read whole by one strip and cut by the other.
    assert [d[0] for d in result.raw["overlap_duplicates"]] == ["li~"] * 4
    box = result.blocks[5].box  # Whole-image coordinates, top-left origin.
    assert (box.x0, box.y0, box.x1, box.y1) == pytest.approx((0.1, 103 / 300, 0.9, 115 / 300))
    assert result.configuration["bands"] == 3
    # A PNG of the same pixels is decoded once and banded the same way.
    out = BytesIO()
    Image.frombytes("RGB", (4, 300), rows_raster().data).save(out, format="PNG")
    assert AppleVision(bands=3, engine=PageOfLines(lines)).recognize(Raster(out.getvalue(), 4, 300)).text == result.text
    for bad in (0, 1.5):
        with pytest.raises(ValueError, match="bands"):
            AppleVision(bands=bad)


@pytest.mark.parametrize("jitter", [{0: 1, 94: -1}, {0: -1, 94: 1}])
def test_apple_vision_bands_keep_one_copy_of_a_line_on_a_boundary_whichever_way_its_boxes_differ(jitter):
    # Rows 97-103 are whole in both strips and centred on the boundary at 100: with +1/-1 each copy's centre falls in
    # the other strip's core, with -1/+1 each falls in its own. Either way, one copy.
    lines = [("above", 40, 52), ("boundary line", 97, 103), ("below", 150, 162)]
    result = AppleVision(bands=3, engine=PageOfLines(lines, jitter)).recognize(rows_raster())
    assert result.text == "above\nboundary line\nbelow"
    assert [d[0] for d in result.raw["overlap_duplicates"]] == ["boundary line"]


@pytest.mark.parametrize("upper,lower,edge_strip", [(1427, 1452, 1422), (1480, 1505, 689)])
@pytest.mark.parametrize("neighbor", ["absent", "same-line", "other-column"])
def test_apple_vision_bands_keep_unmatched_edge_lines_but_prefer_a_neighboring_complete_copy(
    upper, lower, edge_strip, neighbor
):
    # These whole-page rows reproduce the top/bottom edge cases in retained CT pilot pages 600/1100.
    # Each line is outside its strip's core and within 11 pixels of an internal edge on a 2200-row page.
    page = PageOfLines([("edge observation", upper, lower)])

    def engine(strip):
        found = page(strip)
        top = strip.data[0] + 256 * strip.data[1]
        if top == edge_strip:
            return found
        if neighbor == "absent":
            return []  # Vision can miss the line in the strip whose core contains it.
        return [
            ("neighbor observation", confidence, [0.95, box[1], 0.04, box[3]] if neighbor == "other-column" else box)
            for _, confidence, box in found
        ]

    result = AppleVision(bands=3, engine=engine).recognize(rows_raster(height=2200))
    assert result.raw["band_rows"] == [[0, 778], [689, 1511], [1422, 2200]]
    if neighbor == "same-line":
        assert result.text == "neighbor observation"
        assert [d[0] for d in result.raw["overlap_duplicates"]] == ["edge observation"]
    else:
        expected = ["edge observation"]
        if neighbor == "other-column":
            expected = (
                ["neighbor observation", "edge observation"]
                if edge_strip == 1422
                else ["edge observation", "neighbor observation"]
            )
        assert result.text.splitlines() == expected
        assert result.raw["overlap_duplicates"] == []
        edge = next(block for block in result.blocks if block.text == "edge observation")
        assert (edge.box.y0, edge.box.y1) == pytest.approx((upper / 2200, lower / 2200))


def test_apple_vision_edge_copy_yields_to_a_nonadjacent_overlapping_strip():
    # At 50 bands the fixed 2% overlap reaches beyond the adjacent strip. Strip 1 misses this line;
    # strip 0 sees it at its bottom edge and strip 2 keeps a complete non-edge reading.
    page = PageOfLines([("boundary line", 80, 85)])

    def engine(strip):
        top = strip.data[0] + 256 * strip.data[1]
        return page(strip) if (top, strip.height) in {(0, 88), (44, 132)} else []

    result = AppleVision(bands=50, engine=engine).recognize(rows_raster(height=2200))
    assert result.text == "boundary line"
    assert len(result.blocks) == 1
    assert [d[0] for d in result.raw["overlap_duplicates"]] == ["boundary line"]
    assert result.raw["detections"] == result.raw["overlap_duplicates"]


def test_apple_vision_refuses_a_host_without_vision(monkeypatch):
    monkeypatch.setattr("spicy_docs.extraction.ocr.platform.system", lambda: "Linux")
    backend = AppleVision()
    assert backend.configuration()["language_correction"] is True  # Settings are readable before any engine.
    for call in (lambda: backend.recognize(raster()), backend.require_reproducible_identity):
        with pytest.raises(ExtractionError, match="requires macOS"):
            call()


needs_vision = pytest.mark.skipif(
    platform.system() != "Darwin" or find_spec("Vision") is None,
    reason="Apple Vision runs on macOS with the pdf-apple extra",
)


@needs_vision
@pytest.mark.parametrize("language_correction", [True, False])
def test_apple_vision_reads_png_and_raw_pixels_alike_with_one_request(language_correction):
    with pymupdf.open() as document:
        page = document.new_page(width=300, height=120)
        page.insert_text((20, 60), "Keep this sentence.", fontsize=20)
        source = document.tobytes()
    rasters = []
    for raw in (False, True):
        with DefaultReader(dpi=200, raw_rgb=raw).open(source, "application/pdf") as document:
            rasters.append(document.page(1).render())
    backend = AppleVision(language_correction=language_correction)
    png, raw = (backend.recognize(image) for image in rasters)
    assert png.text == raw.text == "Keep this sentence."
    assert png.raw["detections"] == raw.raw["detections"] and png.blocks[0].confidence > 0
    request = backend.engine.request
    assert backend.recognize(rasters[0]).text == png.text and backend.engine.request is request
    identity = backend.require_reproducible_identity()
    assert identity["language_correction"] is language_correction and identity["engine_injected"] is False
    assert isinstance(identity["request_revision"], int) and identity["macos_build"]
    with pytest.raises(ValueError, match="languages must be among"):
        AppleVision(languages=("tlh",)).recognize(rasters[0])


def test_model_factories_are_configurable_and_lazy():
    lighton = MLX.lighton(max_tokens=100)
    table = MLX.glm(task="table", temperature=0.1)
    assert lighton.max_tokens == 100 and lighton.prompt == ""
    assert table.prompt == "Table Recognition:" and table.temperature == 0.1
    assert lighton._loaded is table._loaded is None


@pytest.mark.parametrize("finish_reason", ["stop", "length", None])
def test_mlx_uses_model_once_passes_image_and_refuses_partial_generation(monkeypatch, tmp_path, finish_reason):
    events = []
    mx = ModuleType("mlx.core")
    mx.random = SimpleNamespace(seed=lambda seed: events.append(("seed", seed)))
    mlx = ModuleType("mlx")
    mlx.core = mx
    vlm = ModuleType("mlx_vlm")

    def load(path):
        events.append(("load", path))
        return object(), object()

    def generate(model, processor, prompt, *, image, max_tokens, temperature):
        assert prompt == "formatted Table Recognition:"
        assert Path(image).read_bytes().startswith(b"\x89PNG")
        assert max_tokens == 8192 and temperature == 0
        yield SimpleNamespace(
            text='<input value="1500.00"/>', finish_reason=finish_reason, prompt_tokens=12, generation_tokens=8
        )

    vlm.load, vlm.stream_generate = load, generate
    prompts = ModuleType("mlx_vlm.prompt_utils")
    prompts.apply_chat_template = lambda processor, config, text, num_images: "formatted " + text
    utils = ModuleType("mlx_vlm.utils")
    utils.load_config = lambda path: {"model_type": "test"}
    for name, module in {
        "mlx": mlx,
        "mlx.core": mx,
        "mlx_vlm": vlm,
        "mlx_vlm.prompt_utils": prompts,
        "mlx_vlm.utils": utils,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    backend = MLX.glm(model=str(tmp_path), revision=None, task="table")
    if finish_reason == "stop":
        for _ in range(2):
            result = backend.recognize(raster())
            assert result.text == '<input value="1500.00"/>'
            assert result.raw["prompt_tokens"] == 12
            assert result.text_format == "html"
        assert sum(event[0] == "load" for event in events) == 1
        backend.close()
        assert backend._loaded is None
    else:
        with pytest.raises(ExtractionError, match="did not complete") as error:
            backend.recognize(raster())
        assert error.value.details["raw"]["text"] == '<input value="1500.00"/>'


@pytest.fixture
def docling_modules(monkeypatch):
    """A stand-in docling package: DocumentStream keeps what it was handed, Converter records creations."""
    from docling.datamodel import pipeline_options

    made, streams, built = [], [], []
    monkeypatch.setattr("spicy_docs.extraction.docling.platform.system", lambda: "Darwin")
    monkeypatch.setattr("spicy_docs.extraction.docling.platform.machine", lambda: "arm64")
    # This fixture tests converter lifecycle/identity with stand-in Docling modules.
    # Real saved-response conversion is covered in test_docling_markdown.py.
    monkeypatch.setattr(
        "spicy_docs.extraction.docling.convert_markdown",
        lambda text: (
            SimpleNamespace(export_to_markdown=lambda **options: text, export_to_dict=lambda: {"texts": []}),
            {"backend": "test-double"},
        ),
    )

    class DocumentStream:
        def __init__(self, *, name, stream):
            self.name, self.stream, self._read = name, stream, None
            streams.append(self)

        def probe(self):
            data = self.stream.read()
            self.stream.seek(0)
            return data

    class ImageFormatOption:
        def __init__(self, *, pipeline_options, pipeline_cls=None):
            built.append((pipeline_options, pipeline_cls))

    class Converter:
        def __init__(self, *, format_options=None):
            made.append(self)
            self.status_name = "SUCCESS"
            self.markdown, self.document = "# Report\n\n1500.00", {"texts": [{"text": "1500.00"}]}
            self.pages = [
                {
                    "predictions": {
                        "vlm_response": {
                            "text": "# Report\n\n1500.00",
                            "stop_reason": "unspecified",
                            "num_tokens": 8,
                        }
                    }
                }
            ]

        def convert(self, source, *, raises_on_error):
            assert raises_on_error is False
            return SimpleNamespace(
                status=SimpleNamespace(name=self.status_name),
                document=SimpleNamespace(
                    export_to_markdown=lambda **options: self.markdown, export_to_dict=lambda: self.document
                ),
                pages=self.pages,
            )

    base_models = ModuleType("docling.datamodel.base_models")
    converter_module = ModuleType("docling.document_converter")
    vlm_module = ModuleType("docling.pipeline.vlm_pipeline")
    vlm_module.VlmPipeline = type("VlmPipeline", (), {})
    base_models.DocumentStream, base_models.InputFormat = DocumentStream, SimpleNamespace(IMAGE="image")
    converter_module.DocumentConverter, converter_module.ImageFormatOption = Converter, ImageFormatOption
    for name, module in {
        "docling": ModuleType("docling"),
        "docling.datamodel": ModuleType("docling.datamodel"),
        "docling.datamodel.base_models": base_models,
        "docling.datamodel.pipeline_options": pipeline_options,
        "docling.document_converter": converter_module,
        "docling.pipeline.vlm_pipeline": vlm_module,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    return SimpleNamespace(
        made=made, streams=streams, built=built, Converter=Converter, VlmPipeline=vlm_module.VlmPipeline
    )


def test_docling_injected_converter_receives_png_and_retains_document(docling_modules):
    converter = docling_modules.Converter()
    backend = Docling(converter=converter)
    result = backend.recognize(raster())
    assert result.text == "# Report\n\n1500.00"
    assert result.raw["document"] == {"texts": [{"text": "1500.00"}]}
    assert result.raw["status"] == "SUCCESS"
    assert result.configuration["backend"] == "docling" and result.configuration["engine_injected"] is True
    # An injected converter's engines are not inferred.
    assert result.configuration["ocr_engine"] is None and result.configuration["table_engine"] is None
    assert docling_modules.streams[0].name == "page.png"
    assert docling_modules.streams[0].probe().startswith(b"\x89PNG")
    assert docling_modules.made == [converter]  # Only the injected instance; a default one is never constructed.


def test_docling_default_converter_loads_once_and_failure_is_refused(docling_modules):
    backend = Docling()
    for _ in range(2):
        assert backend.recognize(raster()).text == "# Report\n\n1500.00"
    assert len(docling_modules.made) == 1
    result = backend.recognize(raster())
    assert result.configuration["ocr_engine"] == "ocrmac"
    assert result.configuration["table_engine"] == "docling_tableformer"
    docling_modules.made[0].status_name = "FAILURE"
    with pytest.raises(ExtractionError, match="conversion failed") as error:
        backend.recognize(raster())
    assert error.value.details["status"] == "FAILURE"


@pytest.mark.parametrize("status", ["PARTIAL_SUCCESS", "PENDING", "STARTED", "UNKNOWN", None])
def test_docling_refuses_noncompleted_status_and_keeps_partial_text(docling_modules, status):
    converter = docling_modules.Converter()
    converter.status_name = status
    with pytest.raises(ExtractionError, match="did not complete") as error:
        Docling(converter=converter).recognize(raster())
    assert error.value.details["text"] == "# Report\n\n1500.00"
    assert error.value.details["document"]["texts"][0]["text"] == "1500.00"
    assert error.value.details["status"] == status


def test_docling_retained_identity_refuses_unknown_model_assets(docling_modules):
    with pytest.raises(ValueError, match="converter_identity"):
        Docling(converter=docling_modules.Converter()).require_reproducible_identity()
    with pytest.raises(ValueError, match="model_identity"):
        Docling().require_reproducible_identity()
    identity = {"model_artifacts_sha256": "caller-pinned"}
    assert Docling(model_identity=identity).require_reproducible_identity()["model_identity"] == identity


def test_docling_explicit_options_use_supported_installed_pipeline_fields():
    from spicy_docs.extraction.ocr import DoclingSettings

    options = DoclingSettings(
        ocr_engine="rapidocr",
        languages=("en",),
        table_mode="fast",
        document_timeout=30,
        ocr_scale=1.0,
        cell_matching=False,
    ).options()
    assert options.ocr_options.kind == "rapidocr"
    assert options.ocr_options.lang == ["en"] and options.ocr_options.scale == 1
    assert options.table_structure_options.mode.value == "fast"
    assert options.table_structure_options.do_cell_matching is False
    assert options.document_timeout == 30


def test_docling_table_keeps_blank_unknown_spans_headers_and_native_geometry():
    from spicy_docs.extraction.docling import adapt_tables

    table = {
        "data": {
            "num_rows": 2,
            "num_cols": 3,
            "table_cells": [
                {
                    "text": "Revenue",
                    "start_row_offset_idx": 0,
                    "end_row_offset_idx": 1,
                    "start_col_offset_idx": 0,
                    "end_col_offset_idx": 2,
                    "column_header": True,
                    "bbox": {"l": 4, "t": 5, "r": 40, "b": 50},
                },
                {
                    "text": "",
                    "start_row_offset_idx": 1,
                    "end_row_offset_idx": 2,
                    "start_col_offset_idx": 0,
                    "end_col_offset_idx": 1,
                },
                {
                    "text": "0",
                    "start_row_offset_idx": 1,
                    "end_row_offset_idx": 2,
                    "start_col_offset_idx": 1,
                    "end_col_offset_idx": 2,
                },
            ],
        }
    }
    (observed,) = adapt_tables({"tables": [table]})
    assert observed.cells == (("Revenue", None, None), ("", "0", None))
    assert observed.bbox is None and all(box is None for row in observed.cell_boxes for box in row)
    assert observed.cell_details[0].column_span == 2
    assert observed.cell_details[0].column_header is True
    assert observed.raw == table


def test_docling_partial_timeout_keeps_provider_diagnostics_and_parsed_pages(docling_modules):
    converter = docling_modules.Converter()
    document = SimpleNamespace(
        export_to_dict=lambda: {"texts": []},
        export_to_markdown=lambda **kwargs: "partial reading",
    )
    converter.convert = lambda source, **kwargs: SimpleNamespace(
        status=SimpleNamespace(name="PARTIAL_SUCCESS"),
        document=document,
        errors=[{"category": "timeout", "error_message": "deadline exceeded"}],
        pages=[{"page_no": 1, "parsed_page": {"textline_cells": [{"text": "partial reading"}]}}],
        timings={"ocr": {"times": [0.2]}},
        confidence={"mean_score": 0.4},
    )
    with pytest.raises(ExtractionError) as error:
        Docling(converter=converter).recognize(raster())
    raw = error.value.details
    assert raw["errors"][0]["category"] == "timeout"
    assert raw["pages"][0]["parsed_page"]["textline_cells"][0]["text"] == "partial reading"
    assert raw["timings"] == {"ocr": {"times": [0.2]}}
    assert raw["text"] == "partial reading"


@pytest.mark.parametrize("mutation", ["outside", "overlap", "inconsistent"])
def test_docling_refuses_ambiguous_or_invalid_table_relationships(mutation):
    from spicy_docs.extraction.docling import adapt_tables

    cell = {
        "text": "1500",
        "start_row_offset_idx": 0,
        "end_row_offset_idx": 1,
        "start_col_offset_idx": 0,
        "end_col_offset_idx": 2,
    }
    data = {"num_rows": 1, "num_cols": 2, "table_cells": [cell]}
    if mutation == "outside":
        cell["end_col_offset_idx"] = 3
    elif mutation == "overlap":
        data["table_cells"].append({**cell, "start_col_offset_idx": 1})
    else:
        cell["col_span"] = 1
    with pytest.raises(ExtractionError) as error:
        adapt_tables({"tables": [{"data": data}]})
    assert error.value.details["data"] == data


def test_docling_pydantic_confidence_nonfinite_scores_remain_explicit_json_evidence():
    import json

    from docling.datamodel.document import ConfidenceReport

    from spicy_docs.extraction.docling import _dump

    confidence = ConfidenceReport()
    raw = _dump(confidence)
    # Installed Docling reports NaN for scores with no observed samples.
    encoded = json.dumps(raw, allow_nan=False)
    assert "nonfinite_float" in encoded and "nan" in encoded
    assert _dump({"positive": float("inf"), "negative": -float("inf")}) == {
        "positive": {"nonfinite_float": "positive_infinity"},
        "negative": {"nonfinite_float": "negative_infinity"},
    }


def test_docling_identity_keeps_concrete_nested_provider_settings():
    from spicy_docs.extraction.ocr import DoclingSettings

    configured = Docling(
        settings=DoclingSettings(
            ocr_engine="rapidocr",
            languages=("en",),
            table_mode="fast",
            cell_matching=False,
        )
    ).configuration()["pipeline_options"]
    assert configured["table_structure_options"] == {"do_cell_matching": False, "mode": "fast"}
    assert configured["ocr_options"]["backend"] == "onnxruntime"
    assert configured["ocr_options"]["lang"] == ["en"]
    assert configured["layout_options"]["model_spec"]["repo_id"] == "docling-project/docling-layout-egret-large"
    assert configured["layout_options"]["model_spec"]["revision"] == "fff417c78abd6bab338c87706c95a8d79dc68f1e"


def test_docling_default_preserves_selected_ocr_layout_and_tables():
    from spicy_docs.extraction import DoclingSettings

    options = DoclingSettings().options()
    assert options.ocr_options.kind == "ocrmac"
    assert options.ocr_options.lang == ["en-US"]
    assert options.ocr_options.recognition == "accurate"
    assert options.ocr_options.mode.value == "full_page"
    assert options.ocr_options.scale == pytest.approx(300 / 72)
    assert options.layout_options.model_spec.repo_id == "docling-project/docling-layout-egret-large"
    assert not options.layout_options.skip_cell_assignment
    assert options.layout_options.create_orphan_clusters
    assert options.table_structure_options.kind == "docling_tableformer"
    assert options.table_structure_options.mode.value == "accurate"
    assert options.table_structure_options.do_cell_matching
    assert not any(
        (
            options.do_picture_description,
            options.do_chart_extraction,
            options.do_code_enrichment,
            options.do_formula_enrichment,
        )
    )


@pytest.mark.parametrize(
    "model,repo,revision",
    [
        ("glm-ocr", "mlx-community/GLM-OCR-bf16", "24f15402e83baa0a80eeeaecf5480e172abc6f2e"),
        ("lightonocr", "mlx-community/LightOnOCR-2-1B-bf16", "16e06849ba5c689f782473651914d6613d25d884"),
        ("qwen2.5-vl-3b", "mlx-community/Qwen2.5-VL-3B-Instruct-bf16", "33765717028a7f0514ea1d213035cddf4b32c500"),
        ("ovisocr2", "mlx-community/OvisOCR2-8bit", "703d23a97d7e6474c7b53e991d6606362d10773f"),
        ("nuextract3", "numind/NuExtract3-mlx-4bits", "29c38269f94054282bf9ea97a20dfc6bb8bbefea"),
    ],
)
def test_docling_vlm_selects_pipeline_and_retains_model_identity(docling_modules, model, repo, revision):
    from spicy_docs.extraction import DoclingVlmSettings

    backend = Docling(settings=DoclingVlmSettings(model=model))
    result = backend.recognize(raster())
    options, pipeline = docling_modules.built[0]
    assert pipeline is docling_modules.VlmPipeline
    assert options.vlm_options.engine_options.engine_type.value == "mlx"
    assert result.configuration["pipeline"] == "vlm"
    assert result.configuration["vlm_model"] == repo
    assert result.configuration["vlm_revision"] == revision
    assert options.images_scale == pytest.approx(300 / 72)
    assert options.vlm_options.scale == pytest.approx(300 / 72)
    assert options.vlm_options.model_spec.temperature == 0
    assert result.configuration["ocr_engine"] is None and result.configuration["table_engine"] is None
    assert result.raw["pages"][0]["predictions"]["vlm_response"]["text"] == result.text
    if model == "lightonocr":
        assert options.vlm_options.max_size == 1540
        assert options.vlm_options.model_spec.prompt == ""
    if model == "glm-ocr":
        assert options.vlm_options.model_spec.prompt == "Text Recognition:"
    if model == "ovisocr2":
        assert (
            "Preserve the original text without translation or paraphrasing." in options.vlm_options.model_spec.prompt
        )
    if model == "nuextract3":
        assert options.vlm_options.model_spec.prompt == ""


@pytest.mark.parametrize(
    "stop,count",
    [("unspecified", 9), ("length", 8), ("content_filter", 2), ("content_filtered", 2), ("inference_error", 0)],
)
def test_docling_vlm_refuses_incomplete_output_even_if_conversion_succeeded(docling_modules, stop, count):
    from spicy_docs.extraction import DoclingVlmSettings

    backend = Docling(settings=DoclingVlmSettings(max_tokens=8))
    # Eight MLX stream events may be seven tokens plus finalization, so equality alone is insufficient.
    backend.recognize(raster())
    prediction = docling_modules.made[0].pages[0]["predictions"]["vlm_response"]
    prediction.update(stop_reason=stop, num_tokens=count)
    with pytest.raises(ExtractionError, match="may be incomplete") as error:
        backend.recognize(raster())
    assert error.value.details["status"] == "SUCCESS"
    assert error.value.details["pages"][0]["predictions"]["vlm_response"] == prediction
    assert error.value.details["text"] == "# Report\n\n1500.00"


@pytest.mark.parametrize("pages", [[], [{"predictions": {"vlm_response": None}}]])
def test_docling_vlm_refuses_missing_raw_prediction(docling_modules, pages):
    from spicy_docs.extraction import DoclingVlmSettings

    backend = Docling(settings=DoclingVlmSettings())
    backend.recognize(raster())
    docling_modules.made[0].pages = pages
    with pytest.raises(ExtractionError, match="prediction"):
        backend.recognize(raster())


def test_docling_platform_requires_explicit_portable_choice(docling_modules, monkeypatch):
    from spicy_docs.extraction import DoclingSettings, DoclingVlmSettings

    monkeypatch.setattr("spicy_docs.extraction.docling.platform.system", lambda: "Linux")
    with pytest.raises(ExtractionError, match="requires macOS"):
        Docling().recognize(raster())
    with pytest.raises(ExtractionError, match="Apple Silicon"):
        Docling(settings=DoclingVlmSettings()).recognize(raster())
    assert not docling_modules.made
    result = Docling(settings=DoclingSettings(ocr_engine="rapidocr")).recognize(raster())
    assert result.configuration["ocr_engine"] == "rapidocr"
    assert result.configuration["pipeline"] == "standard"


def test_docling_options_do_not_mutate_upstream_presets():
    from docling.datamodel.pipeline_options import LayoutObjectDetectionOptions, VlmConvertOptions
    from docling.datamodel.vlm_engine_options import VlmEngineType

    from spicy_docs.extraction import DoclingSettings, DoclingVlmSettings

    before = VlmConvertOptions.from_preset("qwen").model_dump(mode="json")
    DoclingSettings().options()
    DoclingVlmSettings(model="qwen2.5-vl-3b", max_tokens=64).options()
    assert LayoutObjectDetectionOptions.from_preset("layout_egret_large").model_spec.revision == "main"
    after = VlmConvertOptions.from_preset("qwen")
    assert before == after.model_dump(mode="json")
    assert after.model_spec.get_revision(VlmEngineType.MLX) == "main"


def test_docling_vlm_scale_is_finite_positive_and_applies_to_both_options():
    from spicy_docs.extraction import DoclingVlmSettings

    for bad in (0, -1, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="image_scale"):
            DoclingVlmSettings(image_scale=bad)
    options = DoclingVlmSettings(model="ovisocr2", image_scale=2.5).options()
    assert options.images_scale == options.vlm_options.scale == 2.5


def test_docling_new_models_do_not_mutate_upstream_presets():
    from docling.datamodel.pipeline_options import VlmConvertOptions

    from spicy_docs.extraction import DoclingVlmSettings

    before = VlmConvertOptions.from_preset("glm_ocr").model_dump(mode="json")
    for model in ("ovisocr2", "nuextract3"):
        DoclingVlmSettings(model=model).options()
    assert VlmConvertOptions.from_preset("glm_ocr").model_dump(mode="json") == before


LEAK_PROBE = """
import resource
import pymupdf
from spicy_docs.extraction import DefaultReader
from spicy_docs.extraction.ocr import AppleVision
with pymupdf.open() as document:
    document.new_page(width=612, height=792).insert_text((72, 72), "Keep this sentence.", fontsize=12)
    source = document.tobytes()
with DefaultReader(dpi=200, raw_rgb=True).open(source, "application/pdf") as document:
    page, backend = document.page(1), AppleVision(language_correction=False)
    for _ in range(20):
        backend.recognize(page.render())
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    for _ in range(50):
        assert backend.recognize(page.render()).text == "Keep this sentence."
    print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before)
"""


@needs_vision
def test_apple_vision_does_not_keep_each_pages_pixels():
    """50 raw 200-DPI pages through one instance, in a fresh process so peak RSS starts low. The provider made with
    CGDataProviderCreateWithData leaked each 11 MB page here (533 MiB over 50); through NSData Vision's own caches
    settle within about 25 MiB over the first 100 pages."""
    completed = subprocess.run([sys.executable, "-c", LEAK_PROBE], capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stderr
    assert int(completed.stdout) < 32 * 2**20
