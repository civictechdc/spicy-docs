"""Opt-in native text retention must not invent a location or hide unrelated failures."""

import json
import math
from dataclasses import asdict

import pymupdf
import pytest

from spicy_docs.extraction import DefaultReader, DocumentExtractor, ExtractionError, NativeText, NativeWithRegions
from spicy_docs.extraction.model import Box


def native_pdf(rotation=0, *, cropped=True):
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=500)
        page.insert_text((80, 120), "Before\nUnlocated\nAfter")
        if cropped:
            page.set_cropbox(pymupdf.Rect(50, 70, 350, 470))
        page.set_rotation(rotation)
        return document.tobytes()


def supplied_line_geometry(monkeypatch, coordinates, *, text="Unlocated", alpha=255):
    """Inject one native provider line; keep the real PDF's crop, rotation and fonts."""
    original = pymupdf.Page.get_text

    def read(page, option="text", **kwargs):
        raw = original(page, option, **kwargs)
        if option == "dict":
            line = raw["blocks"][0]["lines"][1]
            line["bbox"] = coordinates
            line["spans"][0].update(text=text, bbox=coordinates, alpha=alpha)
        return raw

    monkeypatch.setattr(pymupdf.Page, "get_text", read)


def extract(source, policy="refuse"):
    return next(
        DocumentExtractor(NativeText(), reader=DefaultReader(native_zero_area=policy)).extract(
            source, media_type="application/pdf"
        )
    )


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("cropped", [False, True])
@pytest.mark.parametrize("coordinates", [(40, 50, 40, 80), (40, 50, 80, 50), (40, 50, 40, 50)])
def test_in_page_zero_area_selects_plain_text_without_inventing_coordinates(
    monkeypatch, rotation, cropped, coordinates
):
    supplied_line_geometry(monkeypatch, coordinates)
    source = native_pdf(rotation, cropped=cropped)
    with pytest.raises(ExtractionError, match="native text falls outside displayed page bounds") as refused:
        extract(source)
    assert refused.value.details["bbox"] == coordinates

    def refuse_render(*_args, **_kwargs):
        pytest.fail("native retention must not render or invoke recognition")

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", refuse_render)
    result = extract(source, "plain_text")
    assert result.text == "Before\nUnlocated\nAfter\n"
    (retained,) = result.content.blocks
    assert retained.box is None and retained.observation == "native"
    (observation,) = result.content.observations
    assert observation.images == ()
    assert observation.id == "native" and observation.issues[0].code == "native-zero-area-plain-text"
    assert observation.raw["strict_geometry_refusal"] == {
        "error_type": "ExtractionError",
        "message": str(refused.value),
        "details": refused.value.details,
    }
    lines = observation.raw["native_lines"]
    assert lines["raw"]["blocks"][0]["lines"][1] == refused.value.details
    before, unlocated, after = lines["blocks"]
    assert before["box"] is not None and after["box"] is not None and unlocated["box"] is None
    (issue,) = [issue for issue in lines["issues"] if issue["code"] == "native-zero-area-unlocated"]
    assert issue["box"] is None and "line 1 (raw block 0, line 1)" in issue["message"]
    assert observation.configuration["native_geometry"] == {"zero_area": "plain_text", "version": 1}
    assert observation.configuration["representation"] == "text" and lines["configuration"]["representation"] == "lines"
    serialized = json.loads(json.dumps(asdict(observation), allow_nan=False))
    assert serialized["raw"]["native_lines"]["raw"]["blocks"][0]["lines"][1]["bbox"] == list(coordinates)
    assert serialized["raw"]["plain_text"] == result.text
    assert serialized["configuration"] == observation.configuration
    assert result.metadata["geometry"]["rotation"] == rotation
    assert result.metadata["geometry"]["cropbox"] == ([50, 70, 350, 470] if cropped else [0, 0, 400, 500])


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize(
    "coordinates",
    [
        (-1, 50, -1, 80),  # zero width outside the crop
        (310, 50, 310, 80),  # inside the media box but outside the displayed crop
        (40, -1, 40, 80),  # degenerate but only partly inside the page
        (310, 50, 330, 80),  # positive area outside the crop
        (80, 50, 40, 80),  # inverted x bounds
        (40, 80, 40, 50),  # inverted y bounds
        (math.inf, 50, math.inf, 80),
        (math.nan, 50, math.nan, 80),
    ],
)
def test_opt_in_does_not_rescue_outside_inverted_or_nonfinite_geometry(monkeypatch, rotation, coordinates):
    supplied_line_geometry(monkeypatch, coordinates)
    source = native_pdf(rotation)
    with pytest.raises((ExtractionError, ValueError)) as strict:
        extract(source)
    with pytest.raises(type(strict.value)) as opted_in:
        extract(source, "plain_text")
    assert str(opted_in.value) == str(strict.value)


def test_opt_in_records_policy_even_when_no_line_needs_it():
    source = native_pdf()
    strict = extract(source)
    retained = extract(source, "plain_text")
    assert retained.content.blocks == strict.content.blocks
    old, new = strict.content.observations[0], retained.content.observations[0]
    assert new.raw == old.raw and new.issues == old.issues
    assert "native_geometry" not in old.configuration
    assert new.configuration == {
        **old.configuration,
        "native_geometry": {"zero_area": "plain_text", "version": 1},
        "representation": "lines",
    }
    assert json.loads(json.dumps(asdict(new), allow_nan=False))["configuration"] == new.configuration


def test_unlocated_invisible_native_text_keeps_its_source_visibility_evidence(monkeypatch):
    supplied_line_geometry(monkeypatch, (40, 50, 40, 80), alpha=0)
    result = extract(native_pdf(), "plain_text")
    assert result.content.blocks[0].box is None
    assert result.content.observations[0].raw["native_lines"]["raw"]["blocks"][0]["lines"][1]["spans"][0]["alpha"] == 0


def test_conflicting_native_representations_remain_separate(monkeypatch):
    supplied_line_geometry(monkeypatch, (40, 50, 40, 80), text="dictionary fragment")
    result = extract(native_pdf(), "plain_text")
    assert result.text == "Before\nUnlocated\nAfter\n"
    assert result.content.observations[0].raw["native_lines"]["text"] == "Before\ndictionary fragment\nAfter"


def test_whitespace_only_degenerate_line_remains_omitted(monkeypatch):
    supplied_line_geometry(monkeypatch, (40, 50, 40, 80), text=" ")
    strict = extract(native_pdf())
    retained = extract(native_pdf(), "plain_text")
    assert retained.text == strict.text == "Before\nAfter"
    assert retained.content.observations[0].issues == strict.content.observations[0].issues


def test_regional_composition_still_refuses_unlocated_text_before_provider_call(monkeypatch):
    supplied_line_geometry(monkeypatch, (40, 50, 40, 80))

    class UnusedBackend:
        def recognize(self, _image):
            pytest.fail("regional composition must refuse before the provider call")

    extractor = DocumentExtractor(
        NativeWithRegions(UnusedBackend(), regions={1: [Box()]}),
        reader=DefaultReader(native_zero_area="plain_text"),
    )
    with pytest.raises(ExtractionError, match="regional composition requires native block coordinates"):
        next(extractor.extract(native_pdf(), media_type="application/pdf"))


def test_unrelated_native_provider_error_still_propagates(monkeypatch):
    def failed_read(*_args, **_kwargs):
        raise RuntimeError("provider could not decode page")

    monkeypatch.setattr(pymupdf.Page, "get_text", failed_read)
    with pytest.raises(RuntimeError, match="provider could not decode page"):
        extract(native_pdf(), "plain_text")


def test_unknown_zero_area_policy_is_refused():
    with pytest.raises(ValueError, match="native_zero_area"):
        DefaultReader(native_zero_area="guess_coordinates")
