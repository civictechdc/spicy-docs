"""Source spacing can recover words without removing explicit word boundaries."""

import json
from dataclasses import asdict

import pymupdf
import pytest

from spicy_docs.extraction import DefaultReader, DocumentExtractor, NativeText


def spaced_pdf(character_spacing=3):
    with pymupdf.open() as document:
        page = document.new_page(width=500, height=200)
        page.insert_text((30, 80), "Readable words", fontsize=12)
        reference = page.get_contents()[0]
        stream = document.xref_stream(reference)
        document.update_stream(reference, stream.replace(b"BT", f"BT\n{character_spacing} Tc".encode(), 1))
        return document.tobytes()


def extract(source, **options):
    return next(
        DocumentExtractor(NativeText(), reader=DefaultReader(**options)).extract(source, media_type="application/pdf")
    )


def test_source_spacing_restores_words_and_preserves_explicit_space_without_ocr(monkeypatch):
    def no_render(*_args, **_kwargs):
        pytest.fail("native spacing must not render or recognize")

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", no_render)
    source = spaced_pdf()
    baseline = extract(source)
    candidate = extract(source, native_inhibit_spaces=True)
    assert baseline.text == "R e a d a b l e w o r d s"
    assert candidate.text == "Readable words"
    old, new = baseline.content.observations[0], candidate.content.observations[0]
    assert new.configuration == {**old.configuration, "inhibit_spaces": True}
    assert "inhibit_spaces" not in old.configuration
    assert new.raw["blocks"][0]["lines"][0]["spans"][0]["text"] == "Readable words"
    assert json.loads(json.dumps(asdict(new)))["configuration"] == new.configuration
    assert all(block.box is not None for block in candidate.content.blocks)


def test_ordinary_source_spacing_is_unchanged():
    source = spaced_pdf(0)
    baseline = extract(source)
    candidate = extract(source, native_inhibit_spaces=True)
    assert candidate.text == baseline.text == "Readable words"
    assert candidate.content.blocks == baseline.content.blocks


def test_plain_text_geometry_fallback_uses_same_declared_spacing(monkeypatch):
    original = pymupdf.Page.get_text

    def zero_width_line(page, option="text", **kwargs):
        result = original(page, option, **kwargs)
        if option == "dict":
            result["blocks"][0]["lines"][0]["bbox"] = (30, 65, 30, 85)
        return result

    monkeypatch.setattr(pymupdf.Page, "get_text", zero_width_line)
    result = extract(spaced_pdf(), native_zero_area="plain_text", native_inhibit_spaces=True)
    assert result.text == "Readable words\n"
    observation = result.content.observations[0]
    assert observation.configuration["inhibit_spaces"] is True
    assert observation.raw["native_lines"]["configuration"]["inhibit_spaces"] is True
    assert observation.raw["native_lines"]["text"] == "Readable words"
    assert observation.raw["plain_text"] == result.text
    assert result.content.blocks[0].box is None


@pytest.mark.parametrize("value", ["true", 1, None])
def test_non_boolean_spacing_policy_is_refused(value):
    with pytest.raises(TypeError, match="native_inhibit_spaces"):
        DefaultReader(native_inhibit_spaces=value)
