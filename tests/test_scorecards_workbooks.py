"""OOXML syntax must preserve displayed text and reject ambiguous references."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from spicy_docs.sources.scorecards.common import ScorecardSourceError
from spicy_docs.sources.scorecards.workbooks import literal_sheets


def workbook(*, reference="0", duplicate_relationship=False, inline=False, formula=None):
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    text = '<r><rPr><b/></rPr><t>Literal </t></r><r><t>Member</t></r><rPh sb="0" eb="7"><t>pronunciation</t></rPh>'
    cell = f'<c r="A1" t="s"><v>{reference}</v></c>' if not inline else f'<c r="A1" t="inlineStr"><is>{text}</is></c>'
    if formula is not None:
        cell = '<c r="A1"><f' + formula + "</f><v>6.5</v></c>"
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("xl/sharedStrings.xml", f'<sst xmlns="{namespace}"><si>{text}</si></sst>')
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{namespace}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Members" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        relation = '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + relation
            + (relation if duplicate_relationship else "")
            + "</Relationships>",
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{namespace}"><sheetData><row r="1">{cell}</row></sheetData></worksheet>',
        )
    return buffer.getvalue()


@pytest.mark.parametrize("inline", [True, False])
def test_displayed_rich_text_excludes_phonetic_annotations(inline):
    cell = literal_sheets(workbook(inline=inline))["Members"]["A1"]
    assert cell.value == "Literal Member"
    assert cell.formula is None


@pytest.mark.parametrize("reference", ["-1", "+0", "0.0", "", "1"])
def test_invalid_shared_string_reference_refuses_instead_of_python_indexing(reference):
    with pytest.raises(ScorecardSourceError):
        literal_sheets(workbook(reference=reference))


def test_duplicate_relationship_identity_refuses_instead_of_overwriting():
    with pytest.raises(ScorecardSourceError, match="relationship identities"):
        literal_sheets(workbook(duplicate_relationship=True))


@pytest.mark.parametrize(
    ("formula", "text", "attributes"),
    [
        (' t="shared" si="7" ref="A1:A3">SUM(B1:D1)', "SUM(B1:D1)", (("t", "shared"), ("si", "7"), ("ref", "A1:A3"))),
        (' t="shared" si="7">', None, (("t", "shared"), ("si", "7"))),
        (">SUM(B1:D1)", "SUM(B1:D1)", ()),
    ],
)
def test_formula_node_attributes_survive_without_evaluating_followers(formula, text, attributes):
    cell = literal_sheets(workbook(formula=formula))["Members"]["A1"]
    assert cell.value == "6.5"
    assert cell.formula == text
    assert cell.formula_attributes == attributes


def test_absent_formula_remains_distinct_from_an_empty_formula_node():
    assert literal_sheets(workbook())["Members"]["A1"].formula_attributes is None
