"""Page streaming and composition, independent of recognition providers."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace

from spicy_docs.transport.credentials import CredentialRefusedError

from .model import (
    Box,
    DocumentReader,
    ExtractionError,
    ImageBackend,
    NativeGeometryError,
    Observation,
    Page,
    PageContent,
    PageResult,
    PageStrategy,
    ProcessingIssue,
    Raster,
    Recognition,
    TextBlock,
)


def _observation(id: str, recognition: Recognition, image: Raster | None = None) -> Observation:
    # Provider block coordinates are relative to the supplied image, not the PDF.
    blocks = recognition.blocks or ((TextBlock(recognition.text),) if recognition.text else ())
    blocks = tuple(
        replace(
            b,
            box=image.box.place(b.box) if image and b.box else b.box,
            inspected_region=image.box.place(b.inspected_region)
            if image and b.inspected_region
            else b.inspected_region,
            observation=id,
        )
        for b in blocks
    )
    return Observation(
        id,
        recognition.text,
        recognition.configuration,
        recognition.raw,
        blocks,
        recognition.images or ((image,) if image else ()),
        recognition.text_format,
        recognition.issues,
        image.box if image else recognition.inspected_region,
        tuple(
            replace(
                table,
                bbox=image.box.place(table.bbox) if image and table.bbox else table.bbox,
                cell_boxes=tuple(
                    tuple(image.box.place(box) if image and box else box for box in row) for row in table.cell_boxes
                ),
                cell_details=tuple(
                    replace(cell, box=image.box.place(cell.box) if image and cell.box else cell.box)
                    for cell in table.cell_details
                ),
            )
            for table in recognition.tables
        ),
    )


@dataclass(frozen=True)
class NativeText:
    """The PDF's own text layer as one observation; an image page is refused."""

    def extract(self, page: Page) -> PageContent:
        if not page.has_native_layer:
            raise ExtractionError("native extraction requires a PDF text layer; choose an image backend")
        observation = _observation("native", page.native())
        return PageContent(observation.blocks, (observation,))


@dataclass(frozen=True)
class FullPage:
    """Render the whole page once and recognize it with the backend."""

    backend: ImageBackend

    def extract(self, page: Page) -> PageContent:
        image = page.render()
        observation = _observation("full", self.backend.recognize(image), image)
        return PageContent(observation.blocks, (observation,))


#: C0 and C1 controls but tab and line breaks, and U+FFFD: characters a sane native layer does not carry.
_GARBLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]")


def control_characters(native: Observation) -> str | None:
    """The default garble rule: a control character other than a tab or line break, or U+FFFD, in the native text.

    MuPDF emits a code its font cannot map as the character itself, so a Type3 font numbered from zero (c9176f43)
    and a CID font whose Unicode map omits lowercase and punctuation (the Caesar-shifted form 15943874: letters land
    three places on, punctuation below U+0020) put C0 controls in the text. Over 660 pages of 82 archive PDFs those
    two documents' pages were the only ones with any. A dictionary-word share does not separate them: the shifted
    pages keep at least 0.79 while vote-record and reference pages fall to 0.46 (congressional-tech
    ``pdf-text-native-or-ocr-20261108``).
    """
    found = len(_GARBLE.findall(native.text))
    return f"{found} control or replacement characters" if found else None


@dataclass(frozen=True)
class NativeOrOcr:
    """The native text layer when it passes a sanity rule, else the whole page recognized by ``backend``.

    A page is recognized when it has no native layer (an image), when ``garble(native)`` returns a reason, or when
    its native text has fewer than ``min_chars`` non-space characters and, with ``require_images``, the page draws
    an image; a short page drawing none stays native (vector-drawn lettering then needs ``require_images=False``).
    ``garble`` takes the native observation and returns a reason or None; :func:`control_characters` is the
    default. ``normalize``, when given, maps the native text before ``garble`` and the count see it; the page text
    stays native. GPO normalization belongs there for GPO prints: a page whose body is an inserted scan keeps the
    ``VerDate``/``Frm``/``Fmt`` footer, 50 or more characters alone, and counting raw text missed 78% of those pages
    (7,606 of 9,793) in congressional-tech's 200-body census (``pdf-text-census-20261108``). The observation that
    supplies the page text records the path and its reason in a ``native-text-kept`` or ``native-text-replaced``
    issue; a replaced native layer stays the first observation. Passing the rule does not establish that a native
    layer is complete or correct.

    ``native_geometry_fallback`` opts into recognition for named native-geometry
    refusals (``zero_area`` or ``outside_page``). It is empty by default. The
    refusal and offending source line remain as a native observation; unrelated
    extraction errors still propagate. The caller qualifies fallback quality.
    """

    backend: ImageBackend
    _: KW_ONLY
    min_chars: int = 50
    require_images: bool = True
    garble: Callable[[Observation], str | None] = control_characters
    normalize: Callable[[str], str] | None = None
    native_geometry_fallback: tuple[str, ...] = ()

    def __post_init__(self):
        if self.min_chars < 0:
            raise ValueError("min_chars must be nonnegative")
        if set(self.native_geometry_fallback) - {"zero_area", "outside_page"}:
            raise ValueError("unknown native geometry fallback")

    def _route(self, page: Page, native: Observation | None) -> tuple[bool, str]:
        """Whether to recognize the page, and why."""
        if native is None:
            return True, "no native text layer"
        if self.normalize is not None:
            native = replace(native, text=self.normalize(native.text))
        garbled = self.garble(native)
        if garbled:
            return True, f"garbled native text: {garbled}"
        chars = len("".join(native.text.split()))
        count = f"{chars} non-space characters" + ("" if self.normalize is None else " after normalize")
        if chars >= self.min_chars:
            return False, count
        if not self.require_images:
            return True, f"{count}, under {self.min_chars}"
        images = page.image_count()
        return bool(images), f"{count}, under {self.min_chars}; images drawn: {images}"

    def extract(self, page: Page) -> PageContent:
        try:
            native = NativeText().extract(page).observations[0] if page.has_native_layer else None
        except NativeGeometryError as exc:
            if exc.reason not in self.native_geometry_fallback:
                raise
            why = str(exc)
            native = Observation(
                "native", "", {}, exc.details, (), issues=(ProcessingIssue("native-geometry-refused", why),)
            )
            recognize = True
        else:
            recognize, why = self._route(page, native)
        if native is not None and not recognize:
            kept = replace(native, issues=(*native.issues, ProcessingIssue("native-text-kept", why)))
            return PageContent(kept.blocks, (kept,))
        retained = () if native is None else (native,)
        image = page.render()
        try:
            recognized = _observation("full", self.backend.recognize(image), image)
        except (ExtractionError, CredentialRefusedError) as exc:
            exc.details = {"observations": retained, "failed_image": image, "failure": exc.details}
            raise
        issue = ProcessingIssue("native-text-replaced", why)
        recognized = replace(recognized, issues=(*recognized.issues, issue))
        return PageContent(recognized.blocks, (*retained, recognized))


def _default_backend() -> ImageBackend:
    """The stack's default recognizer: Docling with Apple Vision OCR (``DoclingSettings``' defaults)."""
    from .docling import Docling

    return Docling()


def _grown(regions: Sequence[Box], lines: Sequence[Box], image: Raster) -> tuple[Box, ...]:
    """Each region grown to every native line and other region its pixel-rounded crop touches.

    A flagged line's crop, rounded outward to pixels, can clip the line beside it ('Americans'
    under the flagged subject line of advocacy 72a970b3 p1); growing until no crop touches a line
    it does not contain, merging regions that meet, leaves a set the region path accepts. Each pass
    settles a region or strictly grows or merges one, so it ends; a pass is O(L + R) for L lines
    and R regions.
    """
    from .pages import rounded

    pending, settled = list(regions), []
    while pending:
        box = pending.pop()
        actual = rounded(box, image)
        clipped = [line for line in lines if line.intersects(actual) and not box.contains(line)]
        met = [r for r in pending + settled if rounded(r, image).intersects(actual)]
        if not met and not clipped:
            settled.append(box)
            continue
        pending = [r for r in pending if r not in met]
        settled = [r for r in settled if r not in met]
        for other in (*met, *clipped):
            box = box.union(other)
        pending.append(box)
    return tuple(sorted(settled, key=lambda r: (r.y0, r.x0)))


@dataclass(frozen=True)
class NativeWithRegions:
    """Native text plus one recognized observation per selected crop region.

    Selects at most 64 non-overlapping regions per page, checks pixel-rounded crop
    bounds before any paid model call, and requires native block coordinates; a
    region that clips a native text line is refused. A refusal during recognition
    carries the observations made so far, the failed raster and the failure.

    ``unmapped_glyphs=True`` also routes every native line with an ``unmapped-glyph-code``
    issue (a code its font's Unicode map omits, so the native text is wrong there): each
    such line's box, and any caller region, grows to the native lines its crop touches and
    regions that meet merge. A font whose check was skipped is not routed. Without a
    ``backend``, regions are read by the stack's default recognizer, Docling with Apple Vision.
    """

    backend: ImageBackend = field(default_factory=_default_backend)
    regions: Mapping[int, Sequence[Box]] = field(default_factory=dict)
    unmapped_glyphs: bool = False

    def extract(self, page: Page) -> PageContent:
        from .pages import crop

        native = NativeText().extract(page).observations[0]
        selected = tuple(self.regions.get(page.number, ()))
        flagged = (
            tuple(dict.fromkeys(i.box for i in native.issues if i.code == "unmapped-glyph-code" and i.box))
            if self.unmapped_glyphs
            else ()
        )
        if not selected and not flagged:
            return PageContent(native.blocks, (native,))
        if len(selected) > 64:
            raise ValueError("select at most 64 regions per page")
        if any(a.intersects(b) for i, a in enumerate(selected) for b in selected[i + 1 :]):
            raise ValueError("selected regions overlap")
        image = page.render()
        if flagged:
            lines = [b.box for b in native.blocks if b.box and b.text.strip()]
            selected = _grown((*selected, *flagged), lines, image)
            if len(selected) > 64:
                raise ValueError("unmapped-glyph lines and selected regions exceed 64 regions")
        crops = tuple(crop(image, box) for box in selected)
        # Check actual pixel-rounded crop bounds before any paid/model operation.
        actual = tuple(c.box for c in crops)
        if any(a.intersects(b) for i, a in enumerate(actual) for b in actual[i + 1 :]):
            raise ValueError("pixel-rounded regions overlap")
        kept = []
        for block in native.blocks:
            if block.box is None:
                if block.text:
                    raise ExtractionError("regional composition requires native block coordinates")
                continue
            intersects = [box for box in actual if box.intersects(block.box)]
            if intersects and not any(box.contains(block.box) for box in intersects):
                if block.text.strip():
                    raise ValueError("selected region clips a native text line")
                # PDF producers often emit whitespace lines across otherwise empty gaps.
                kept.append(block)
            elif not intersects:
                kept.append(block)
        observations = [native]
        for i, raster in enumerate(crops, 1):
            try:
                observation = _observation(f"region-{i}", self.backend.recognize(raster), raster)
            except (ExtractionError, CredentialRefusedError) as exc:
                exc.details = {"observations": tuple(observations), "failed_image": raster, "failure": exc.details}
                raise
            observations.append(observation)
            kept.extend(observation.blocks)
        # Insert each region at the first replaced native line, preserving the
        # provider's order within columns. Regions without a native anchor follow
        # native content in caller-selected order; geometry is not reading order.
        ordered = []
        pending = list(observations[1:])
        for block in native.blocks:
            for observation in tuple(pending):
                region = observation.inspected_region
                if region and block.box and region.contains(block.box):
                    ordered.extend(observation.blocks)
                    pending.remove(observation)
            if block in kept:
                ordered.append(block)
        for observation in pending:
            ordered.extend(observation.blocks)
            index = observations.index(observation)
            observations[index] = replace(
                observation,
                issues=(
                    *observation.issues,
                    ProcessingIssue(
                        "unanchored-region-order",
                        "Region has no replaced native line; appended in selected region order.",
                    ),
                ),
            )
        kept = ordered
        return PageContent(tuple(kept), tuple(observations))


class DocumentExtractor:
    """One API for PDFs and images; caller owns acquisition and result retention.

    Without a strategy, use Docling with Apple Vision, Egret Large and accurate
    TableFormer V1, rendering PDFs at 300 DPI. Explicit strategies remain injectable.
    Iterate to exhaustion or close the returned generator to release the document.
    A failure after earlier yielded pages does not make the whole document complete.
    ``tables=True`` runs PyMuPDF's ``find_tables()`` on each retained PDF page
    and attaches the result to ``PageResult.tables``, independent of ``strategy``
    and never merged into ``PageResult.text``; native detection adds nothing for
    image input, while provider-stated tables remain. It defaults to ``False`` so no existing
    caller's output changes, and adds roughly six times the whole-document wall
    time of ``tables=False`` for a recovery rate that depends entirely on whether
    the source PDF's tables are ruled.
    """

    def __init__(
        self,
        strategy: PageStrategy | None = None,
        *,
        reader: DocumentReader | None = None,
        max_input_bytes: int = 64 * 1024**2,
        tables: bool = False,
    ):
        if max_input_bytes < 1:
            raise ValueError("max_input_bytes must be positive")
        use_default = strategy is None
        if strategy is None:
            strategy = FullPage(_default_backend())
        if reader is None:
            from .pages import DefaultReader

            reader = DefaultReader(dpi=300 if use_default else 200)
        self.strategy, self.reader, self.max_input_bytes, self.tables = strategy, reader, max_input_bytes, tables

    def extract(
        self,
        source: bytes,
        *,
        media_type: str,
        pages: Sequence[int] | None = None,
        overrides: Mapping[int, PageStrategy] | None = None,
    ) -> Iterator[PageResult]:
        """Yield one result per selected page, in order; ``pages`` and ``overrides`` must name distinct in-range pages.

        ``media_type`` must be ``application/pdf`` or an image type, ``overrides``
        must be a subset of the selection, and each result's metadata carries the
        source digest, page geometry and the strategy used.
        """
        if not isinstance(source, bytes) or not source or len(source) > self.max_input_bytes:
            raise ValueError("source must be nonempty bytes within max_input_bytes")
        media_type = media_type.partition(";")[0].strip().lower()
        if media_type != "application/pdf" and not media_type.startswith("image/"):
            raise ValueError("expected application/pdf or an image media type")
        digest = hashlib.sha256(source).hexdigest()
        with self.reader.open(source, media_type) as document:
            if pages is None and document.page_count < 1:
                raise ExtractionError("document has no pages")
            selected = range(1, document.page_count + 1) if pages is None else tuple(pages)
            selected_members = selected if pages is None else set(selected)
            if not selected or len(selected_members) != len(selected):
                raise ValueError("select at least one distinct page")
            if pages is not None and any(type(n) is not int or not 1 <= n <= document.page_count for n in selected):
                raise ValueError("page selection is outside the document")
            if overrides and any(type(n) is not int or n not in selected_members for n in overrides):
                raise ValueError("page override is outside the selected pages")
            for number in selected:
                page = document.page(number)
                strategy = (overrides or {}).get(number, self.strategy)
                content = strategy.extract(page)
                yield PageResult(
                    {
                        "source_sha256": digest,
                        "source_size_bytes": len(source),
                        "media_type": media_type,
                        "page": number,
                        "page_count": document.page_count,
                        "geometry": page.geometry,
                        "strategy": type(strategy).__name__,
                        "coordinates": "normalized displayed page; top-left origin",
                    },
                    content,
                    tuple(
                        replace(table, page=number)
                        for observation in content.observations
                        for table in observation.tables
                    )
                    + (page.find_tables() if self.tables else ()),
                )
