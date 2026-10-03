"""Synthetic structured PDF observations: completeness, provenance and refusal boundaries."""

from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.extraction import (
    ExtractionError,
    Observation,
    PageContent,
    PageResult,
    TableObservation,
    TextBlock,
)
from spicy_docs.sources.scorecards import c4ip, humane
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, SourceDocument, pdf
from spicy_docs.transport.captured import CapturedBodyResponse

BODY = b"%PDF-1.7 synthetic scorecard input\n%%EOF"


def page(number, count, text="Synthetic observed text", tables=(), *, body=BODY):
    observed_tables = tuple(
        TableObservation(
            1,
            None,
            len(rows),
            len(rows[0]),
            tuple(tuple(row) for row in rows),
            tuple(tuple(None for _ in row) for row in rows),
        )
        for rows in tables
    )
    block = TextBlock(text, observation="full")
    observation = Observation(
        "full",
        text,
        {"backend": "docling", "model_identity_resolved": True, "converter_identity": {"fixture": "synthetic"}},
        {"status": "SUCCESS", "private_raw": "must not reach published rows"},
        (block,),
        tables=observed_tables,
    )
    return PageResult(
        {
            "page": number,
            "page_count": count,
            "media_type": "application/pdf",
            "source_sha256": sha256(body).hexdigest(),
            "source_size_bytes": len(body),
        },
        PageContent((block,), (observation,)),
        tuple(replace(t, page=number) for t in observed_tables),
    )


class Extractor:
    def __init__(self, pages, error=None):
        self.pages, self.error, self.closed = pages, error, False

    def extract(self, source, *, media_type):
        assert source == BODY and media_type == "application/pdf"
        try:
            yield from self.pages
            if self.error:
                raise self.error
        finally:
            self.closed = True


def context(pages, *, url=c4ip.URL, error=None, policy="hash_only"):
    retained = []
    response = CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-03T12:00:00Z", BODY)
    extractor = Extractor(pages, error)

    def private(source, observation, *, stage):
        retained.append((source, observation, stage))
        return {"extraction_id": str(uuid4())}

    ctx = ScorecardContext(
        lambda _: response,
        lambda *_, **__: {"capture_id": str(uuid4())},
        evidence_policy=policy,
        pdf_extractor=extractor,
        retain_extraction=private,
    )
    return ctx, SourceDocument("source-capture", response), retained, extractor


def test_structured_pdf_retains_raw_observations_privately_with_exact_page_and_cell_locators():
    rows = [["Member", "Grade"], ["Synthetic Member", "A+"]]
    ctx, source, retained, extractor = context([page(1, 1, tables=(rows,))])
    result = pdf(source, ctx, expected_pages=1)
    assert retained[0][1].content.observations[0].raw["private_raw"]
    assert result[0].tables[0].cells[1][1] == "A+"
    assert result[0].path(table=1, row=2, column=2).endswith("/observation[full]/table[1]/row[2]/column[2]")
    assert "private_raw" not in repr(result)
    assert extractor.closed


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "reordered",
        "count",
        "wrong_source",
        "wrong_size",
        "native_tables",
        "partial",
        "unidentified",
        "native",
        "text_mismatch",
    ],
)
def test_structured_pdf_refuses_unproved_document_and_provider_output(fault):
    pages = [page(1, 2), page(2, 2)]
    if fault == "missing":
        pages.pop()
    elif fault == "duplicate":
        pages[1] = pages[0]
    elif fault == "reordered":
        pages.reverse()
    elif fault == "count":
        pages[1] = replace(pages[1], metadata={**pages[1].metadata, "page_count": 3})
    elif fault == "wrong_source":
        pages[0] = replace(pages[0], metadata={**pages[0].metadata, "source_sha256": "0" * 64})
    elif fault == "wrong_size":
        pages[0] = replace(pages[0], metadata={**pages[0].metadata, "source_size_bytes": 1})
    elif fault == "native_tables":
        pages[0] = replace(pages[0], tables=page(1, 2, tables=([["x"]],)).tables)
    elif fault == "text_mismatch":
        pages[0] = replace(pages[0], content=replace(pages[0].content, blocks=(TextBlock("different"),)))
    else:
        obs = pages[0].content.observations[0]
        if fault == "partial":
            obs = replace(obs, raw={"status": "PARTIAL_SUCCESS"})
        elif fault == "unidentified":
            obs = replace(obs, configuration={"backend": "docling"})
        else:
            obs = replace(obs, configuration={"backend": "pymupdf", "model_identity_resolved": True})
        pages[0] = replace(pages[0], content=replace(pages[0].content, observations=(obs,)))
    ctx, source, retained, extractor = context(pages)
    with pytest.raises(ScorecardSourceError):
        pdf(source, ctx, expected_pages=2)
    assert retained and extractor.closed


def test_provider_failure_is_typed_and_partial_output_never_succeeds_or_falls_back():
    cause = ExtractionError("private platform or model details")
    ctx, source, retained, extractor = context([page(1, 2)], error=cause)
    with pytest.raises(ScorecardSourceError, match="no alternate engine") as raised:
        pdf(source, ctx, expected_pages=2)
    assert raised.value.__cause__ is cause
    assert len(retained) == 1 and extractor.closed


@pytest.mark.parametrize("missing", ["pdf_extractor", "retain_extraction"])
def test_pdf_requires_host_selected_processing_and_private_retention(missing):
    ctx, source, _, _ = context([page(1, 1)])
    setattr(ctx, missing, None)
    with pytest.raises(ScorecardSourceError, match="injected Docling"):
        pdf(source, ctx)


def c4ip_pages():
    pages = [page(i, 46, "First Edition March 2024" if i == 1 else "Synthetic report text") for i in range(1, 47)]
    pages[17] = page(18, 46, "Method covers 116th through 118th Congress")
    pages[18] = page(19, 46, "Dimensions", tables=([[f"Dimension {i}: Synthetic dimension"] for i in range(1, 4)],))
    pages[19] = page(20, 46, "Footnote 17: separate stand-alone Data Annex accompanying this report")
    for number, count in c4ip.TABLE_ROWS.items():
        house = number >= 32
        header = ["First", "Last", "State"] + (["District"] if house else []) + ["Party", "Grade"]
        rows = [header]
        for i in range(count):
            rows.append([f"Synthetic {number}", f"Member {i}", "XX"] + ([str(i + 1)] if house else []) + ["X", "A+"])
        pages[number - 1] = page(number, 46, "Synthetic grade table", tables=(rows,))
    return pages


def test_c4ip_complete_report_scope_keeps_annex_limitation_and_private_provenance():
    ctx, _, retained, _ = context(c4ip_pages())
    result = c4ip.acquire_scorecard(c4ip.EDITION, ctx)
    assert len(retained) == 46
    assert len(result.tables["scorecard_member_ratings"]) == sum(c4ip.TABLE_ROWS.values())
    assert all(r["value_text"] == "A+" and r["value_number"] is None for r in result.tables["scorecard_member_ratings"])
    assert "Data Annex" in result.completeness_rule
    assert "unsupported" in result.tables["scorecard_methodologies"][0]["disclosure_status"]
    assert result.tables["scorecard_member_item_results"] == []
    assert "/extraction[" in result.tables["scorecard_member_ratings"][0]["source_path"]
    assert "private_raw" not in repr(result.tables)


@pytest.mark.parametrize(
    "fault", ["missing_page", "cut_senate", "cut_house", "missing_annex", "duplicate_member", "unknown_grade"]
)
def test_c4ip_report_refuses_incomplete_or_changed_source_scope(fault):
    pages = c4ip_pages()
    if fault == "missing_page":
        pages.pop()
    elif fault == "missing_annex":
        pages[19] = page(20, 46, "Annex statement disappeared")
    else:
        index = 27 if fault != "cut_house" else 31
        rows = [list(r) for r in pages[index].tables[0].cells]
        if fault.startswith("cut"):
            rows.pop()
        elif fault == "duplicate_member":
            rows[2] = rows[1]
        else:
            rows[1][-1] = "unknown"
        pages[index] = page(index + 1, 46, tables=(rows,))
    with pytest.raises(ScorecardSourceError):
        c4ip.acquire_scorecard(c4ip.EDITION, context(pages)[0])


def humane_pages():
    pages = [
        page(i, 20, "The 119th Congress, First Session Humane" if i == 1 else "Synthetic methodology")
        for i in range(1, 21)
    ]
    for number, count in humane.PAGE_MEMBERS.items():
        chamber = "Senate" if number < 12 else "House"
        headers = humane.HEADERS[chamber]
        rows = [["Synthetic State"] + [""] * len(headers)]
        for i in range(count):
            results = ["✓"] * (len(headers) - 1)
            if i == 0:
                results[0] = "★"
            score = "100+" if i == 0 else ("••" if i == 1 else "100")
            rows.append([f"Synthetic {number}-{i} (R)"] + results + [score])
        pages[number - 1] = page(number, 20, " ".join(headers) + f" Key to {chamber} Chart", tables=(rows,))
    return pages


def test_humane_complete_display_cells_preserve_suffix_exclusions_and_glyphs():
    ctx, _, retained, _ = context(humane_pages(), url=humane.URL, policy="metadata_only")
    result = humane.acquire_scorecard(humane.EDITION, ctx)
    assert len(retained) == 20
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"100+", "••", "100"}
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"✓", "★"}
    assert result.snapshot_id.startswith("scorecard-snapshot:")
    assert sha256(BODY).hexdigest() not in repr(result.tables)


@pytest.mark.parametrize(
    "fault", ["missing_page", "cut_senate", "cut_house", "missing_cell", "raw_font", "unsupported_glyph"]
)
def test_humane_refuses_missing_cells_truncated_chambers_and_undecoded_font_tokens(fault):
    pages = humane_pages()
    if fault == "missing_page":
        pages.pop()
    else:
        index = 11 if fault == "cut_house" else 5
        rows = [list(r) for r in pages[index].tables[0].cells]
        if fault.startswith("cut"):
            rows.pop()
        else:
            rows[1][1] = None if fault == "missing_cell" else ("ü" if fault == "raw_font" else "?")
        pages[index] = page(index + 1, 20, pages[index].text, tables=(rows,))
    with pytest.raises(ScorecardSourceError):
        humane.acquire_scorecard(humane.EDITION, context(pages, url=humane.URL)[0])


@pytest.mark.parametrize(
    "receipt",
    [
        {"extraction_id": "/private/corpus/page.json"},
        {"extraction_id": "not-an-id"},
        {"extraction_id": str(uuid4()).replace("-", "")},
        {},
        None,
    ],
)
def test_private_retention_receipt_cannot_leak_a_path_into_public_locators(receipt):
    ctx, source, _, _ = context([page(1, 1)])
    ctx.retain_extraction = lambda *_, **__: receipt
    with pytest.raises(ScorecardSourceError, match="opaque extraction_id"):
        pdf(source, ctx)


def test_callback_failure_is_typed_before_any_source_rows_escape():
    ctx, source, _, extractor = context([page(1, 1)])

    def refused(*_, **__):
        raise OSError("/private/corpus cannot be retained")

    ctx.retain_extraction = refused
    with pytest.raises(ScorecardSourceError) as raised:
        pdf(source, ctx)
    assert "/private/corpus" not in str(raised.value)
    assert isinstance(raised.value.__cause__, OSError) and extractor.closed


def test_resolved_flag_alone_does_not_prove_selected_model_identity():
    result = page(1, 1)
    obs = replace(result.content.observations[0], configuration={"backend": "docling", "model_identity_resolved": True})
    result = replace(result, content=replace(result.content, observations=(obs,)))
    ctx, source, _, _ = context([result])
    with pytest.raises(ScorecardSourceError, match="identified Docling"):
        pdf(source, ctx)


def test_later_page_from_another_source_refuses_whole_document():
    pages = [page(1, 2), page(2, 2, body=b"different source")]
    ctx, source, retained, _ = context(pages)
    with pytest.raises(ScorecardSourceError, match="selected source bytes"):
        pdf(source, ctx)
    assert len(retained) == 2
