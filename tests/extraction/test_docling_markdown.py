"""Replay retained Markdown conversion losses and reject ambiguous generated table structure."""

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from spicy_docs.extraction import Docling, DoclingVlmSettings, ExtractionError, Raster

FIXTURES = Path(__file__).parents[1] / "fixtures" / "ocr_conversion"


def recognize_saved(source, *, monkeypatch):
    """Use a frozen response with the real adapter; never instantiate an inference engine."""
    from docling.backend.md_backend import MarkdownDocumentBackend
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.document import InputDocument

    stream = BytesIO(source.encode())
    input_document = InputDocument(
        path_or_stream=stream, filename="response.md", format=InputFormat.MD, backend=MarkdownDocumentBackend
    )
    parser = MarkdownDocumentBackend(in_doc=input_document, path_or_stream=stream)
    try:
        old_doc = parser.convert()
    finally:
        parser.unload()
    backend = Docling(settings=DoclingVlmSettings(model="ovisocr2", max_tokens=8192))
    monkeypatch.setattr(DoclingVlmSettings, "check_platform", lambda self: None)
    backend._converter = SimpleNamespace(
        convert=lambda *args, **kwargs: SimpleNamespace(
            status="SUCCESS",
            document=old_doc,
            pages=[{"predictions": {"vlm_response": {"text": source, "num_tokens": 1, "stop_reason": "stop"}}}],
        )
    )
    return backend.recognize(Raster(b"frozen-input-not-read", 1, 1))


def test_nested_html_table_preserves_program_and_surrounding_answers(monkeypatch):
    source = (FIXTURES / "lightonocr-audit-checklist.md").read_text()
    result = recognize_saved(source, monkeypatch=monkeypatch)
    assert len(result.tables) == 1
    assert result.tables[0].cells[1] == (
        "93.210",
        "Tribal Self Governance Program - IHS Compact/Funding Agreements",
        "Department of Health and Human Services",
    )
    assert result.text.index("Identification of major programs") < result.text.index("93.210")
    assert result.text.index("93.210") < result.text.index("2,436,617")
    assert "X yes" in result.text and "X no" in result.text
    assert result.raw["pages"][0]["predictions"]["vlm_response"]["text"] == source
    assert result.raw["upstream_document"]["tables"] == []
    assert result.tables[0].bbox is None


def test_malformed_markdown_keeps_rows_as_text_without_inventing_tables(monkeypatch):
    source = (FIXTURES / "glm-ocr-expense-table.md").read_text()
    result = recognize_saved(source, monkeypatch=monkeypatch)
    assert len(result.tables) == 1  # Only the first group has a valid separator row.
    assert result.text.index("20,872") < result.text.index("21,044") < result.text.index("83,391")
    assert "unstructured_pipe_rows" in result.raw["markdown_conversion"]["warnings"]


@pytest.mark.parametrize("model", ["lightonocr", "ovisocr2"])
def test_inconsistent_raw_headers_are_rejected_with_complete_evidence(monkeypatch, model):
    source = (FIXTURES / f"{model}-expense-table.md").read_text()
    with pytest.raises(ExtractionError, match="table") as exc:
        recognize_saved(source, monkeypatch=monkeypatch)
    assert exc.value.details["pages"][0]["predictions"]["vlm_response"]["text"] == source
    assert exc.value.details.get("conversion_error", {}).get("issues") or exc.value.details.get("table_error")


def test_explicit_empty_leading_header_keeps_column_association(monkeypatch):
    source = (FIXTURES / "nuextract3-expense-table.md").read_text()
    table = recognize_saved(source, monkeypatch=monkeypatch).tables[0]
    assert table.column_count == 6
    assert table.cells[0][0] == ""
    assert table.cells[0][1] == "Budget"
    assert table.cells[0][-1] == "Variance"
    assert table.cells[2][0] == "Personnel"
    assert table.cells[2][1] == "$ 408,894"


@pytest.mark.parametrize("wrapper", ["{}", "```markdown\n{}\n```"])
def test_valid_merged_headers_and_rowspans_remain_observations(monkeypatch, wrapper):
    source = """<table><thead><tr><th rowspan="2">Role</th><th colspan="2">Period</th></tr>
<tr><th>Start</th><th>End</th></tr></thead><tbody>
<tr><td rowspan="2">Travel</td><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr>
</tbody></table>"""
    result = recognize_saved(wrapper.format(source), monkeypatch=monkeypatch)
    assert result.tables[0].column_count == 3
    assert result.tables[0].row_count == 4
    assert result.tables[0].cells[-1] == (None, "3", "4")


def test_table_adaptation_failure_keeps_provider_pages_and_configuration(monkeypatch):
    from spicy_docs.extraction import docling

    def fail(document):
        raise ExtractionError("Docling table cell falls outside its stated grid", details={"table": "bad"})

    monkeypatch.setattr(docling, "adapt_tables", fail)
    with pytest.raises(ExtractionError, match="outside") as exc:
        recognize_saved("# Example\n\nPreserved response", monkeypatch=monkeypatch)
    assert exc.value.details["table_error"] == {"table": "bad"}
    assert "Preserved response" in exc.value.details["pages"][0]["predictions"]["vlm_response"]["text"]
    assert exc.value.details["configuration"]["vlm_model"]


def test_ragged_form_rows_keep_unknown_distinct_from_explicit_empty(monkeypatch):
    source = "<table><tr><td>Name</td><td>Teresa</td></tr><tr><td>Question</td><td>Yes</td><td></td></tr></table>"
    result = recognize_saved(source, monkeypatch=monkeypatch)
    assert result.tables[0].cells == (("Name", "Teresa", None), ("Question", "Yes", ""))
    assert result.raw["markdown_conversion"]["table_warnings"][0]["reason"] == "ragged_table_rows"


@pytest.mark.parametrize("row", ["| A | 123 | EXTRA |", "| A |"])
def test_gfm_does_not_silently_drop_extra_cells_or_invent_empty_values(monkeypatch, row):
    source = f"| Role | Value |\n| --- | --- |\n{row}"
    with pytest.raises(ExtractionError, match="table") as exc:
        recognize_saved(source, monkeypatch=monkeypatch)
    assert exc.value.details["conversion_error"]["issues"][0]["reason"] == "ragged_markdown_row"


def test_escaped_pipe_is_content_not_an_extra_column(monkeypatch):
    source = "| Role | Value |\n| --- | --- |\n| A\\|B | 123 |"
    result = recognize_saved(source, monkeypatch=monkeypatch)
    assert result.tables[0].cells[1] == ("A|B", "123")
