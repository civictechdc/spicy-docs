"""OOXML syntax must preserve displayed text and reject ambiguous references."""

from datetime import date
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


def styled_workbook(cells, *, styles=True, date1904=False):
    """Fixture: one sheet of number cells; cellXfs 0 General, 1 custom currency, 2 built-in 14, 3 custom date,
    4 built-in 46 duration."""
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        if styles:
            archive.writestr(
                "xl/styles.xml",
                f'<styleSheet xmlns="{namespace}"><numFmts count="2">'
                '<numFmt numFmtId="164" formatCode="&quot;$&quot;#,##0.00"/>'
                '<numFmt numFmtId="165" formatCode="[$-409]mmmm\\ d\\,\\ yyyy;@"/></numFmts>'
                '<cellXfs count="5"><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="14"/><xf numFmtId="165"/><xf numFmtId="46"/>'
                "</cellXfs></styleSheet>",
            )
        properties = '<workbookPr date1904="1"/>' if date1904 else ""
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{namespace}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'{properties}<sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{namespace}"><sheetData><row r="1">{cells}</row></sheetData></worksheet>',
        )
    return buffer.getvalue()


def test_custom_currency_format_resolves_without_rewriting_the_value():
    cell = literal_sheets(styled_workbook('<c r="A1" s="1"><v>1250.5</v></c>'))["Data"]["A1"]
    assert (cell.value, cell.number_format, cell.is_date, cell.date_value) == ("1250.5", '"$"#,##0.00', False, None)


def test_builtin_and_custom_date_formats_type_the_serial():
    cells = literal_sheets(styled_workbook('<c r="A1" s="2"><v>28125</v></c><c r="B1" s="3"><v>28125.75</v></c>'))
    first, second = cells["Data"]["A1"], cells["Data"]["B1"]
    assert (first.value, first.number_format, first.is_date) == ("28125", "mm-dd-yy", True)
    assert first.date_value == date(1976, 12, 31)
    assert (second.value, second.is_date, second.date_value) == ("28125.75", True, date(1976, 12, 31))


def test_date1904_workbook_uses_its_own_epoch():
    cell = literal_sheets(styled_workbook('<c r="A1" s="2"><v>26663</v></c>', date1904=True))["Data"]["A1"]
    assert cell.date_value == date(1976, 12, 31)


def test_unstyled_cells_take_the_default_style_and_strings_are_never_dates():
    cells = literal_sheets(styled_workbook('<c r="A1"><v>7</v></c><c r="B1" s="2" t="str"><v>x</v></c>'))["Data"]
    assert (cells["A1"].number_format, cells["A1"].is_date) == ("General", False)
    assert (cells["B1"].kind, cells["B1"].is_date) == ("str", False)


def test_workbook_without_styles_has_no_formats_and_does_not_raise():
    cell = literal_sheets(styled_workbook('<c r="A1" s="2"><v>28125</v></c>', styles=False))["Data"]["A1"]
    assert (cell.value, cell.number_format, cell.is_date, cell.date_value) == ("28125", None, False, None)


def test_style_index_outside_cell_formats_refuses():
    with pytest.raises(ScorecardSourceError):
        literal_sheets(styled_workbook('<c r="A1" s="9"><v>1</v></c>'))


@pytest.mark.parametrize("style", ["-1", "x", "5"])
def test_style_attribute_that_is_not_an_index_refuses(style):
    # A negative index would otherwise pick the last cell format through Python indexing.
    with pytest.raises(ScorecardSourceError):
        literal_sheets(styled_workbook(f'<c r="A1" s="{style}"><v>1</v></c>'))


@pytest.mark.parametrize("serial", ["99999999", "1e400", "-99999999"])
def test_date_serial_outside_the_calendar_keeps_its_value_without_a_date(serial):
    cell = literal_sheets(styled_workbook(f'<c r="A1" s="2"><v>{serial}</v></c>'))["Data"]["A1"]
    assert (cell.value, cell.is_date, cell.date_value) == (serial, True, None)


def test_duration_format_is_a_time_but_not_a_calendar_date():
    cell = literal_sheets(styled_workbook('<c r="A1" s="4"><v>100</v></c>'))["Data"]["A1"]
    assert (cell.value, cell.number_format, cell.is_date, cell.date_value) == ("100", "[h]:mm:ss", True, None)


def test_styles_with_declarations_refuse():
    body = styled_workbook('<c r="A1"><v>1</v></c>')
    buffer = BytesIO()
    with ZipFile(BytesIO(body)) as source, ZipFile(buffer, "w") as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == "xl/styles.xml":
                data = b'<!DOCTYPE x [<!ENTITY a "b">]>' + data
            target.writestr(info.filename, data)
    with pytest.raises(ScorecardSourceError, match="declarations"):
        literal_sheets(buffer.getvalue())
