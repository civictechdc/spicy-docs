"""The body-text derivation version is pinned to the code it speaks for (round 5, DRY X4)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from spicy_docs.extraction import BODY_TEXT_DERIVATION_VERSION, derivation, derivation_code_digest, rendition_text


def test_the_version_is_pinned_to_the_code_it_names() -> None:
    """A change to a module of the derivation fails here. If what a rendition derives to can change, move
    ``BODY_TEXT_DERIVATION_VERSION`` (a host re-reads its held texts); if it cannot, re-pin the digest. Either way the
    commit says which."""
    assert (BODY_TEXT_DERIVATION_VERSION, derivation_code_digest()) == ("006", PINNED_DIGEST)


def test_the_derivation_is_the_modules_body_text_imports_inside_extraction_and_reading() -> None:
    """Narrowed in round 5 from the two whole packages: an unrelated reader (``reading.rss``) or this module never
    re-pins it. ``api`` is reached only by a function-level import in ``body_text``, and ``reading.markup``'s import of
    ``transport.source_acquirer`` (byte bounds) is not followed."""
    assert derivation.derivation_modules() == (
        "spicy_docs.extraction.api",
        "spicy_docs.extraction.body_text",
        "spicy_docs.extraction.docling",
        "spicy_docs.extraction.docling_assets",
        "spicy_docs.extraction.docling_markdown",
        "spicy_docs.extraction.font_glyphs",
        "spicy_docs.extraction.gpo_normalize",
        "spicy_docs.extraction.model",
        "spicy_docs.extraction.pages",
        "spicy_docs.reading.markup",
        "spicy_docs.reading.xml",
    )


def test_the_digest_moves_with_a_derivation_module_and_not_with_another(monkeypatch) -> None:
    before = derivation_code_digest()
    real = derivation._source

    class Edited:
        def __init__(self, source):
            self.source, self.name = source, source.name

        def read_bytes(self):
            return self.source.read_bytes() + b"#"

        def read_text(self, encoding="utf-8"):
            return self.source.read_text(encoding=encoding)

    def edited(target):
        def source(name):
            found = real(name)
            return Edited(found) if found is not None and name == target else found

        return source

    monkeypatch.setattr(derivation, "_source", edited("spicy_docs.extraction.gpo_normalize"))
    assert derivation_code_digest() != before
    monkeypatch.setattr(derivation, "_source", edited("spicy_docs.reading.rss"))
    assert derivation_code_digest() == before


def test_a_new_import_widens_the_derivation_without_a_list_to_update(monkeypatch) -> None:
    real = derivation._imported

    def with_rss(module, source, packages):
        found = real(module, source, packages)
        return found | {"spicy_docs.reading.rss"} if module == derivation.DERIVATION_ROOT else found

    monkeypatch.setattr(derivation, "_imported", with_rss)
    assert "spicy_docs.reading.rss" in derivation.derivation_modules()


def test_a_module_with_no_source_refuses_rather_than_digesting_nothing(monkeypatch) -> None:
    monkeypatch.setattr(derivation, "_source", lambda module: None)
    with pytest.raises(RuntimeError, match="has no source file"):
        derivation_code_digest()


# Version "003" (unreleased, branch wf/pdf-extraction-glyphs): native PDF text maps GPO
# symbol-font glyphs by font (font_glyphs) and flags codes a font's Unicode map omits. Re-pinned
# within 003 when the unmapped-code check became fail-open (a malformed font dictionary is flagged
# instead of aborting the document), and again for the owner's 2026-10-31 answers (the AGsddV01
# cover ornament is dropped; issues carry a box); 003 has not shipped, so no host holds texts under it.
# Table geometry now uses a private page copy to preserve display coordinates.
# body_text leaves tables=False and does not supply the new table_strategy or
# reviewed font mappings. Their defaults preserve the existing detector and
# FONT_GLYPHS mapping, so these opt-in extensions keep body-text version 003.
# Raw RGB rasters (DefaultReader(raw_rgb=True), RAW_RGB) are opt-in too: body_text reads native text
# through the default PNG reader, and rendition_text over 82 archive PDFs digested identically before
# and after (congressional-tech pdf-text-native-or-ocr-20261108). So is NativeOrOcr with Page.image_count:
# body_text never selects it, and NativeText's output is unchanged (the same 82-PDF digest), nor
# does NativeOrOcr's optional normalize step reach it.
# The ss-wxrf reader fix re-pins without moving the version: the HTML reader matches an end tag through a per-name index
# (same stack as the backward scan it replaces), and the htm branch bounds depth by events, so a body
# past 256 unclosed tags reads instead of refusing. No text a host holds can change: rendition_text over
# the 252 HTML fixtures this suite read at 9b9aca02 digested identically after (ss-wxrf); only bodies
# that refused before (CRPT-112hrpt747, CRPT-118hrpt963) gain a text.
# Version "004" (ss-uxon): the htm branch leaves out script, CSS, noscript and template content (the Ways and Means
# fixture: 30,973 characters under 003, 4,038 under 004) and breaks a line where a block-level element would glue two
# texts. What reads the same under both, and so what a host need not re-read, is in docs/decisions.md.
# Native zero-area retention is explicit reader configuration; body_text still
# constructs the strict default reader. Default outcomes, including refusals,
# matched the f9c63544 reader on retained geometry cases and the GPO table fixture
# (CT geometry-reconciliation-20261113/native-plain-candidate/receipt.json).
# The House-feed and empty-internal-subset readers change shared XML source bytes,
# but the subset option is explicit and body_text keeps its strict default. The
# retained strict rendition comparison is recorded in CT's archive-release
# ocr-recovery-20261113/repairs/shared-feed-upstream-20261113/pr27-ci-correction/.
# Inferred-space suppression is also explicit reader configuration. body_text's
# DocumentExtractor(NativeText()) constructs the default reader with the option
# false; its flags and output stay unchanged. Native-spacing controls cover both
# that default and explicit word boundaries. Only opt-in callers change readings.
# Version "006": PDF GPO cleanup preserves content after VerDate footers and
# ordinary prose bullets while gating bill-stage bullets on GPO evidence; XML and
# USLM prose normalization is scoped to qualified bill, House amendment-doc and
# USLM vocabularies, accepts empty internal DOCTYPE subsets, keeps unknown field
# boundaries and drops indentation spaces before punctuation; HTML normalizes
# prose outside local pre blocks, handles print EOF markers before block breaks,
# and decodes under declared-or-windows-1252 (with body_text forwarding the
# retained body_capture.content_type so transport charsets reach rendition_text);
# both markup paths normalize CRLF/CR to LF at the reading boundary; PDF native
# extraction refuses inverted or non-finite boxes as invalid_box, and
# DefaultReader.open(..., "application/pdf") refuses non-PDF markup streams and
# zero-page containers (ss-n8eq). TXT derives the same text as 005, but
# RenditionCleanup adds source_encoding and encoding_basis (None outside htm),
# so no 005 record is reused unchanged.
PINNED_DIGEST = "sha256:28da8253541cb1da22c11102644c19ef45380282e76dae8da826164dd28050dd"


def test_equivalence_keeps_unaffected_reads_and_invalidates_changed_renditions():
    from spicy_docs.extraction import DERIVATION_READS_AS
    from spicy_docs.extraction.body_text import RENDITION_DERIVATIONS

    assert DERIVATION_READS_AS["004"] == ("003", frozenset({"pdf", "xml", "uslm", "txt"}))
    assert DERIVATION_READS_AS["005"] == ("004", frozenset({"pdf", "txt"}))
    assert DERIVATION_READS_AS["006"] == ("005", frozenset())
    assert "pdf" not in DERIVATION_READS_AS["006"][1]
    assert all(renditions <= set(RENDITION_DERIVATIONS) for _, renditions in DERIVATION_READS_AS.values())


def test_txt_text_matches_005_while_serialized_record_adds_encoding_fields() -> None:
    from spicy_docs.extraction import DERIVATION_READS_AS

    sample = rendition_text(b"``Quote''  \r\n\x1a", rendition="txt", media_type="text/plain")
    sample_005_record = (
        '{"element_line_breaks": 0, "end_of_text_markers": 1, "line_endings_normalized": 1, '
        '"markup_elements": 0, "markup_events": 0, "metadata_element_chars": 0, '
        '"quote_pairs_collapsed": 2, "text_events": 0, "trailing_space_lines": 1, "whitespace_only_lines": 0}'
    )
    sample_006_record = json.dumps(asdict(sample.record), sort_keys=True)
    assert sample.text == '"Quote"\n'
    assert sample_006_record != sample_005_record
    assert json.loads(sample_006_record) == json.loads(sample_005_record) | {
        "source_encoding": None,
        "encoding_basis": None,
    }

    cdir_bytes = (Path(__file__).parent / "fixtures/govinfo_bodies/body-CDIR-2026-02-20.excerpt.txt").read_bytes()
    cdir = rendition_text(cdir_bytes, rendition="txt", media_type="text/plain")
    cdir_005_record = (
        '{"element_line_breaks": 0, "end_of_text_markers": 0, "line_endings_normalized": 111, '
        '"markup_elements": 0, "markup_events": 0, "metadata_element_chars": 0, '
        '"quote_pairs_collapsed": 0, "text_events": 0, "trailing_space_lines": 52, "whitespace_only_lines": 0}'
    )
    cdir_006_record = json.dumps(asdict(cdir.record), sort_keys=True)
    assert hashlib.sha256(cdir.text.encode()).hexdigest() == (
        "a9e4d367b05f775c3d4ca3264d97e848f01c9943c57a12afe8e317085dfa22f1"
    )
    assert cdir_006_record != cdir_005_record
    assert json.loads(cdir_006_record) == json.loads(cdir_005_record) | {
        "source_encoding": None,
        "encoding_basis": None,
    }
    assert "txt" not in DERIVATION_READS_AS["006"][1]
