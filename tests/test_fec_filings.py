"""Literal filing syntax and source coordinates; fixtures are not valid reports."""

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest
from rulespec_artifacts import ArtifactVerificationError, LocalBlobWriter

from spicy_docs.sources.fec.delimited import delimited_rows
from spicy_docs.sources.fec.filings import (
    FilingEncodingError,
    TruncatedRecordError,
    _Lines,
    filing_body,
    filing_encoding,
    filing_records,
    filing_records_from_stream,
)

ENCODING_FIXTURES = Path(__file__).parent / "fixtures/fec/encoding"


def captured(tmp_path, raw):
    """A captured body response over the given bytes."""
    blob = LocalBlobWriter(tmp_path).put([raw], max_bytes=len(raw))
    return {"store": tmp_path, "sha256": blob.digest}


def test_literal_fields_unknown_forms_and_separate_text_bodies(tmp_path):
    """Literal fields, unknown record forms and separate text bodies keep exact case and byte coordinates."""
    raw = (
        b"HDR\x1cFEC\x1c8.5\x1cCaseSensitive\x1c1\x1c\x1c\n"
        b'F1N\x1cC00000001\x1c001\x1c0.1000\x1c\x1c"Quoted"\x1cEXTRA\n'
        b"NEWTYPE\x1cDo not drop me\n"
        b"TEXT\x1cC00000001\x1ctx\x1cparent\x1cSC/10\x1cExact  text \x1cunknown-extra\n"
        b"[BEGINTEXT]\r\nCase remains\r\n\r\n More text \n[ENDTEXT]\n"
        b"UNKNOWN\x1cstill here\n"
    )
    kwargs = captured(tmp_path, raw)
    rows = list(filing_records(**kwargs))
    assert rows[0]["fields"][3] == "CaseSensitive"
    assert rows[1]["fields"] == {
        "0": "F1N",
        "1": "C00000001",
        "2": "001",
        "3": "0.1000",
        "4": "",
        "5": '"Quoted"',
        "6": "EXTRA",
    }
    assert rows[2]["record_type"] == "NEWTYPE"
    assert rows[3]["field_count"] == 7
    assert "5" not in rows[3]["fields"]
    assert rows[3]["fields"]["6"] == "unknown-extra"
    assert filing_body(store=tmp_path, body=rows[3]["embedded_bodies"][0]) == "Exact  text "
    body = rows[4]["embedded_bodies"][0]
    assert filing_body(store=tmp_path, body=body) == "Case remains\r\n\r\n More text \n"
    assert raw[body["byte_offset"] : body["byte_offset"] + body["byte_length"]] == b"Case remains\r\n\r\n More text \n"
    assert rows[5]["record_type"] == "UNKNOWN"
    for row in [rows[0], rows[1], rows[2], rows[3], rows[5]]:
        ref = row["source"]
        assert raw[ref["byte_offset"] : ref["byte_offset"] + ref["byte_length"]].endswith(b"\n")


def test_csv_multiline_and_legacy_header_keep_case_and_byte_coordinates(tmp_path):
    """CSV multiline values and a legacy header keep case and byte coordinates."""
    raw = b'/* Header\nFEC_Ver_# = 2.02\nSoft_Name = MiXeD\n/* End Header\nF3A,"Mixed, Name","line one\nline two",0.00\nNEXT,"a ""quote""",\n'
    rows = list(filing_records(**captured(tmp_path, raw)))
    assert rows[0]["format_version"] == "2.02"
    assert "Soft_Name = MiXeD" in rows[0]["fields"]
    assert rows[1]["fields"] == {"0": "F3A", "1": "Mixed, Name", "2": "line one\nline two", "3": "0.00"}
    assert rows[2]["fields"] == {"0": "NEXT", "1": 'a "quote"', "2": ""}
    ref = rows[1]["source"]
    assert (
        raw[ref["byte_offset"] : ref["byte_offset"] + ref["byte_length"]]
        == b'F3A,"Mixed, Name","line one\nline two",0.00\n'
    )


@pytest.mark.parametrize("text", ["", 'Exact, "quoted"\r\nsecond line\n caf\u00e9 '])
@pytest.mark.parametrize("version", ["5.0", "5.1", "5.2", "5.3"])
def test_qualified_csv_text_lifts_only_narrative_and_resolves_exactly(tmp_path, text, version):
    """Qualified CSV text lifts only the narrative field and resolves to its exact byte range, with bounds refusing."""
    output = io.StringIO(newline="")
    expected = ["TEXT", "SB29", "parent-id", text, "", "unknown-extra"]
    csv.writer(output).writerow(expected)
    record = output.getvalue().encode()
    header = f"HDR,FEC,{version},Example\r\n".encode()
    raw = header + record + b"OTHER,untouched\r\n"
    rows = list(filing_records(**captured(tmp_path, raw), max_record_bytes=len(record)))
    row = rows[1]
    assert row["field_count"] == 6
    assert row["fields"] == {"0": "TEXT", "1": "SB29", "2": "parent-id", "4": "", "5": "unknown-extra"}
    (body,) = row["embedded_bodies"]
    assert body == {**row["source"], "field_index": 3, "delimiter": ","}
    assert body["byte_offset"] == len(header) and body["byte_length"] == len(record)
    assert raw[body["byte_offset"] : body["byte_offset"] + body["byte_length"]] == record
    assert filing_body(store=tmp_path, body=body, max_bytes=len(record)) == text
    assert rows[2]["fields"] == {"0": "OTHER", "1": "untouched"}
    with pytest.raises(ValueError, match="byte bound"):
        filing_body(store=tmp_path, body=body, max_bytes=len(record) - 1)
    with pytest.raises(ValueError, match="byte bound"):
        list(filing_records(**captured(tmp_path, raw), max_record_bytes=len(record) - 1))


@pytest.mark.parametrize("version", ["3", "3.00", "5.000", "5.20", "5.30", "6.1", "unqualified"])
def test_unqualified_csv_text_remains_positional(tmp_path, version):
    """Unqualified CSV text remains positional with no embedded body."""
    raw = f"HDR,FEC,{version}\nTEXT,SB29,parent,Narrative,,EXTRA\n".encode()
    row = list(filing_records(**captured(tmp_path, raw)))[1]
    assert row["embedded_bodies"] == []
    assert row["fields"] == {"0": "TEXT", "1": "SB29", "2": "parent", "3": "Narrative", "4": "", "5": "EXTRA"}


@pytest.mark.parametrize(
    "fragment",
    json.loads((Path(__file__).parent / "fixtures/fec/historical-text-fragments.json").read_text())["fragments"],
    ids=lambda fragment: fragment["declared_version"],
)
def test_genuine_historical_text_fragments_separate_and_preserve_body(tmp_path, fragment):
    """Historical text fragments separate and preserve the body with exact offsets and digests."""
    # Complete source pins and original offsets live with the exact fragments.
    # The fixture concatenates its header and one record, not a complete report.
    header, record = fragment["header"].encode(), fragment["record"].encode()
    rows = list(filing_records(**captured(tmp_path, header + record)))
    assert len(rows) == 2
    assert rows[0]["format_version"] == fragment["declared_version"]
    row = rows[1]
    assert row["field_count"] == 4 and row["fields"] == fragment["metadata_fields"]
    (body,) = row["embedded_bodies"]
    assert body["field_index"] == 3 and body["delimiter"] == ","
    assert body["byte_offset"] == len(header)
    assert body["byte_length"] == len(record) == fragment["record_bytes"]
    text = filing_body(store=tmp_path, body=body)
    assert hashlib.sha256(text.encode()).hexdigest() == fragment["body_sha256"]


@pytest.mark.parametrize("record", [b"TEXT,form,parent\n", b"text,form,parent,not-a-TEXT-record\n"])
def test_short_or_other_csv_record_does_not_invent_a_body(tmp_path, record):
    """A short or other CSV record invents no body."""
    row = list(filing_records(**captured(tmp_path, b"HDR,FEC,5.3\n" + record)))[1]
    assert row["embedded_bodies"] == []
    assert len(row["fields"]) == row["field_count"]


@pytest.mark.parametrize("raw", [b"TEXT,form,parent,body\nOTHER,row\n", b""])
def test_csv_body_reference_requires_exactly_one_record(tmp_path, raw):
    """A CSV body reference requires exactly one record."""
    kwargs = captured(tmp_path, raw or b"\n")
    body = {
        "sha256": kwargs["sha256"],
        "byte_offset": 0,
        "byte_length": len(raw),
        "encoding": "utf-8",
        "field_index": 3,
        "delimiter": ",",
    }
    with pytest.raises(ValueError, match="exactly one"):
        filing_body(store=tmp_path, body=body)


def test_csv_body_malformed_row_and_missing_field_refuse(tmp_path):
    """A malformed row or missing field in a CSV body refuses."""
    for raw, error in [(b'TEXT,form,parent,"unterminated\n', csv.Error), (b"TEXT,form,parent\n", ValueError)]:
        kwargs = captured(tmp_path, raw)
        body = {
            "sha256": kwargs["sha256"],
            "byte_offset": 0,
            "byte_length": len(raw),
            "encoding": "utf-8",
            "field_index": 3,
            "delimiter": ",",
        }
        with pytest.raises(error):
            filing_body(store=tmp_path, body=body)


def test_explicit_latin1_never_restarts_prior_records(tmp_path):
    """Explicit latin-1 never restarts prior records; with no 0x80-0x9F byte it reads the same text as cp1252."""
    raw = b"HDR\x1cP3.3\x1cExample\nF13N\x1cC00000001\nF132\x1cCAF\xc9\n"
    kwargs = captured(tmp_path, raw)
    stream = filing_records(**kwargs)
    assert next(stream)["format_version"] == "P3.3"
    assert next(stream)["record_type"] == "F13N"
    with pytest.raises(UnicodeDecodeError):
        next(stream)
    rows = list(filing_records(**kwargs, encoding="latin-1"))
    assert [r.get("record_type") for r in rows] == [None, "F13N", "F132"]
    assert rows[-1]["fields"]["1"] == "CAFÉ"


@pytest.mark.parametrize("delimiter,version,body_index", [("\x1c", "8.5", 5), (",", "5.2", 3)])
def test_explicit_cp1252_preserves_source_ranges_and_readable_bodies(tmp_path, delimiter, version, body_index):
    """Explicit cp1252 preserves source ranges and readable bodies, with latin-1 a distinct byte-preserving choice."""
    # Retained FEC-1998705/1998706 use 0x93/0x94 around Agreement; choosing
    # cp1252 is caller interpretation, not a publisher encoding declaration.
    header = f"HDR{delimiter}FEC{delimiter}{version}\n".encode()
    fields = ["TEXT", "parent", "source-id", "back", "schedule"][:body_index] + ["“Agreement”, café", "EXTRA"]
    output = io.StringIO(newline="")
    csv.writer(output).writerow(fields)
    line = (delimiter.join(fields) + "\r\n" if delimiter == "\x1c" else output.getvalue()).encode("cp1252")
    raw = header + line + b"[BEGINTEXT]\n\x93Exact\x94\r\n[ENDTEXT]\n"
    kwargs = captured(tmp_path, raw)
    default = filing_records(**kwargs)
    assert next(default)["kind"] == "header"
    with pytest.raises(UnicodeDecodeError):
        next(default)
    rows = list(filing_records(**kwargs, encoding="cp1252"))
    assert len(rows) == 3
    assert rows[1]["fields"][str(body_index + 1)] == "EXTRA"
    body = rows[1]["embedded_bodies"][0]
    assert body["encoding"] == "cp1252"
    assert body["byte_offset"] == len(header) and body["byte_length"] == len(line)
    assert filing_body(store=tmp_path, body=body) == "“Agreement”, café"
    bracketed = rows[2]["embedded_bodies"][0]
    text = filing_body(store=tmp_path, body=bracketed)
    assert text == "“Exact”\r\n"
    assert text.encode("cp1252") == raw[bracketed["byte_offset"] : bracketed["byte_offset"] + bracketed["byte_length"]]
    # A latin-1 declaration would read C1 controls where cp1252 reads quotes: it refuses at exhaustion.
    with pytest.raises(FilingEncodingError, match="declares latin-1"):
        list(filing_records(**kwargs, encoding="latin-1"))


def test_selected_encoding_never_replaces_undefined_bytes_or_guesses(tmp_path):
    """A selected encoding never replaces undefined bytes or guesses."""
    kwargs = captured(tmp_path, b"HDR\x1cFEC\x1c8.5\nUNKNOWN\x1c\x81\n")
    stream = filing_records(**kwargs, encoding="cp1252")
    assert next(stream)["kind"] == "header"
    with pytest.raises(UnicodeDecodeError):
        next(stream)
    assert list(filing_records(**kwargs, encoding="latin-1"))[1]["fields"]["1"] == "\x81"
    with pytest.raises(ValueError, match="select"):
        next(filing_records(**kwargs, encoding="utf-16"))


def test_record_bound_at_limit_and_csv_total_across_lines(tmp_path):
    """The record bound passes at the limit and the CSV total spans lines."""
    header = b"HDR\x1cFEC\x1c8.5\n"
    kwargs = captured(tmp_path, header + b"A\x1c" + b"x" * 61 + b"\n")
    assert list(filing_records(**kwargs, max_record_bytes=64))[-1]["fields"]["1"] == "x" * 61
    with pytest.raises(ValueError, match="byte bound"):
        list(filing_records(**kwargs, max_record_bytes=63))
    csv_input = captured(tmp_path, b'HDR,FEC,3.00\nA,"' + b"x" * 30 + b"\n" + b"x" * 30 + b'"\n')
    with pytest.raises(ValueError, match="byte bound"):
        list(filing_records(**csv_input, max_record_bytes=64))


def test_lines_request_only_the_remaining_record_budget():
    """Line reads request only the remaining record budget."""

    class Observed(io.BytesIO):
        def __init__(self, raw):
            super().__init__(raw)
            self.sizes = []

        def readline(self, size=-1):
            self.sizes.append(size)
            return super().readline(size)

    stream = Observed(b"first\nsecond\n" + b"x" * 1000)
    lines = _Lines(stream, "utf-8", 13)
    assert next(lines) == "first\n"
    assert next(lines) == "second\n"
    with pytest.raises(ValueError, match="byte bound"):
        next(lines)
    assert stream.sizes == [14, 8, 1]
    assert stream.tell() == 14


@pytest.mark.parametrize("tail", [b"[BEGINTEXT]\nmissing close\n", b"[END TEXT]\n"])
def test_broken_text_blocks_fail_without_invented_completed_body(tmp_path, tail):
    """Broken text blocks fail with no invented completed body."""
    stream = filing_records(**captured(tmp_path, b"HDR\x1cFEC\x1c8.5\n" + tail))
    assert next(stream)["kind"] == "header"
    with pytest.raises(ValueError, match="text block"):
        next(stream)


def test_bracketed_body_can_exceed_record_bound_without_accumulating(tmp_path):
    """A bracketed body may exceed the record bound without accumulating, while the read bound still refuses."""
    raw = b"HDR\x1cFEC\x1c8.5\n[BEGIN TEXT]\n" + b"body line\n" * 100 + b"[END TEXT]\n"
    rows = list(filing_records(**captured(tmp_path, raw), max_record_bytes=20))
    body = rows[1]["embedded_bodies"][0]
    assert body["byte_length"] == 1000
    with pytest.raises(ValueError, match="byte bound"):
        filing_body(store=tmp_path, body=body, max_bytes=999)
    assert filing_body(store=tmp_path, body=body, max_bytes=1000) == "body line\n" * 100


@pytest.mark.parametrize("raw", [b"", b"not a filing\n", b"/* Header\nFEC_Ver_# = 2.02\n"])
def test_unrecognized_and_unterminated_headers_refuse(tmp_path, raw):
    """Unrecognized and unterminated headers refuse."""
    # The writer does not accept an empty object; use a valid source blob whose
    # selected bytes are whitespace for the empty-header case.
    with pytest.raises((ValueError, StopIteration)):
        list(filing_records(**captured(tmp_path, raw or b"\n")))


def test_original_digest_is_checked_before_rows_are_emitted(tmp_path):
    """The original digest is checked before any row is emitted."""
    kwargs = captured(tmp_path, b"HDR\x1cFEC\x1c8.5\n")
    path = tmp_path / "sha256" / kwargs["sha256"].removeprefix("sha256:")
    path.write_bytes(b"changed source bytes")
    with pytest.raises(ArtifactVerificationError, match="invalid.member-digest"):
        next(filing_records(**kwargs))
    assert kwargs["sha256"] != "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def test_body_coordinates_cannot_escape_retained_bytes(tmp_path):
    """Body coordinates cannot escape the retained bytes."""
    kwargs = captured(tmp_path, b"HDR\x1cFEC\x1c8.5\n")
    body = {"sha256": kwargs["sha256"], "encoding": "utf-8", "byte_offset": 999, "byte_length": 0}
    with pytest.raises(ValueError, match="beyond"):
        filing_body(store=tmp_path, body=body)


# Pinned fact about the codec, written out so the test does not re-derive the implementation's set the same way.
CP1252_UNDEFINED = (0x81, 0x8D, 0x8F, 0x90, 0x9D)


@pytest.mark.parametrize(
    "source",
    json.loads((ENCODING_FIXTURES / "sources.json").read_bytes()),
    ids=lambda source: source["file"],
)
def test_retained_filings_decode_utf8_then_cp1252_without_c1_controls(tmp_path, source):
    """Retained originals choose UTF-8, then cp1252, and their parsed fields and bodies carry no C1 control."""
    raw = (ENCODING_FIXTURES / source["file"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == source["sha256"] and len(raw) == source["byte_size"]
    encoding = filing_encoding(io.BytesIO(raw))
    assert encoding == source["expected_encoding"]
    kwargs = captured(tmp_path, raw)
    rows = list(filing_records(**kwargs, encoding=encoding))
    text = []
    for row in rows:
        fields = row.get("fields", [])
        text.extend(fields.values() if isinstance(fields, dict) else fields)
        text.extend(filing_body(store=tmp_path, body=body) for body in row.get("embedded_bodies", []))
    joined = "\n".join(text)
    assert not any("\x80" <= character <= "\x9f" for character in joined)
    if source["expected_text"]:
        assert source["expected_text"] in joined


def test_order_guard_reads_utf8_where_cp1252_would_also_decode(tmp_path):
    """1987636 decodes under both; UTF-8 comes first, and a cp1252 declaration that reads mojibake refuses."""
    raw = (ENCODING_FIXTURES / "1987636.fec").read_bytes()
    assert "Committeeâ€™s" in raw.decode("cp1252")
    assert filing_encoding(io.BytesIO(raw)) == "utf-8"
    with pytest.raises(FilingEncodingError, match="declares cp1252, but its bytes read as utf-8"):
        list(filing_records(**captured(tmp_path, raw), encoding="cp1252"))


def test_latin1_declaration_refuses_where_cp1252_reads_the_intended_text(tmp_path):
    """1981885 declared latin-1 (the old fallback) refuses after its records, so the C1 text never completes."""
    raw = (ENCODING_FIXTURES / "1981885.fec").read_bytes()
    stream = filing_records(**captured(tmp_path, raw), encoding="latin-1")
    with pytest.raises(FilingEncodingError) as refused:
        list(stream)
    assert refused.value.declared == "latin-1"
    assert refused.value.utf8_offset == 376 and refused.value.cp1252_offset is None


@pytest.mark.parametrize(
    "fixture,decided,declared,expected",
    [("1981885.fec", "cp1252", "latin-1", "PAC’s"), ("1987636.fec", "utf-8", "cp1252", "Committee’s")],
)
def test_body_reference_that_changes_the_text_refuses(tmp_path, fixture, decided, declared, expected):
    """filing_body refuses a reference whose declaration reads other text than its bytes' decision (B1 text path)."""
    raw = (ENCODING_FIXTURES / fixture).read_bytes()
    rows = list(filing_records(**captured(tmp_path, raw), encoding=decided))
    bodies = [body for row in rows for body in row.get("embedded_bodies", [])]
    texts = [filing_body(store=tmp_path, body=body) for body in bodies]
    index = next(i for i, text in enumerate(texts) if expected in text)
    with pytest.raises(FilingEncodingError, match=f"declares {declared}"):
        filing_body(store=tmp_path, body={**bodies[index], "encoding": declared})


def test_latin1_body_reference_over_nbsp_alone_still_reads(tmp_path):
    """A latin-1 reference whose only high byte is 0xA0 (the senate 64/72/82.fec shape) reads as before."""
    raw = b"HDR\x1cFEC\x1c8.5\n[BEGINTEXT]\nA\xa0B\n[ENDTEXT]\n"
    rows = list(filing_records(**captured(tmp_path, raw), encoding="latin-1"))
    assert filing_body(store=tmp_path, body=rows[1]["embedded_bodies"][0]) == "A\u00a0B\n"


def test_latin1_override_body_reads_an_undefined_cp1252_byte_as_its_c1_control(tmp_path):
    """Over a byte cp1252 leaves undefined, a latin-1 range reads; the C1 control is the consumer's to refuse."""
    raw = b"HDR\x1cFEC\x1c8.5\n[BEGINTEXT]\nA\x81B\n[ENDTEXT]\n"
    assert filing_encoding(io.BytesIO(raw), override="latin-1") == "latin-1"
    rows = list(filing_records(**captured(tmp_path, raw), encoding="latin-1"))
    assert filing_body(store=tmp_path, body=rows[1]["embedded_bodies"][0]) == "A\x81B\n"


def test_undefined_cp1252_byte_needs_the_recorded_latin1_override():
    """Exactly the bytes cp1252 leaves undefined refuse automatically and read only through the latin-1 override."""
    for byte in range(0x80, 0x100):
        raw = b"HDR\x1cFEC\x1c8.5\nTEXT\x1c" + bytes([byte]) + b"\n"
        if byte not in CP1252_UNDEFINED:
            assert filing_encoding(io.BytesIO(raw)) == "cp1252"
            continue
        with pytest.raises(FilingEncodingError) as refused:
            filing_encoding(io.BytesIO(raw))
        assert refused.value.cp1252_offset == len(raw) - 2
        assert filing_encoding(io.BytesIO(raw), override="latin-1") == "latin-1"
    with pytest.raises(ValueError, match="override"):
        filing_encoding(io.BytesIO(b"HDR"), override="cp1252")


@pytest.mark.parametrize(
    "raw,expected",
    [
        (b"plain ascii\n", "utf-8"),
        ("caf\u00e9 \u2019\n".encode(), "utf-8"),
        (b"caf\xe9\n", "cp1252"),
    ],
)
def test_filing_encoding_decision(raw, expected):
    """The decision is strict UTF-8, then strict cp1252."""
    assert filing_encoding(io.BytesIO(raw), chunk_bytes=3) == expected


@pytest.mark.parametrize("raw", [b"abc", b"a\xa0", b"caf\xe9\xa0", "\u2019".encode(), b"\x92"])
def test_latin1_override_refuses_where_the_bytes_decide(raw):
    """An override applies only where cp1252 refuses; on bytes UTF-8 or cp1252 decide it is never recorded."""
    with pytest.raises(FilingEncodingError, match="applies only where cp1252 refuses"):
        filing_encoding(io.BytesIO(b"x" + raw + b"\n"), override="latin-1")


def test_utf8_split_across_chunks_and_truncated_tail():
    """A multibyte character split across chunks stays UTF-8; one cut off at the end is not UTF-8."""
    raw = "\u201cquoted\u201d".encode()
    assert filing_encoding(io.BytesIO(raw), chunk_bytes=1) == "utf-8"
    assert filing_encoding(io.BytesIO(raw[:-1]), chunk_bytes=1) == "cp1252"


def _delimited(raw, **options):
    """Rows of one in-memory delimited stream."""
    options = {
        "sha256": "unused",
        "encoding": "utf-8",
        "delimiter": ",",
        "quoting": "csv",
        "max_record_bytes": 64,
    } | options
    return delimited_rows(io.BytesIO(raw), **options)


def test_unterminated_delimited_tail_raises_typed_truncation():
    """A stream ending inside a quoted record raises TruncatedRecordError with the record's byte range."""
    rows = _delimited(b'a,b\n"c,d\n')
    assert next(rows)["fields"] == ["a", "b"]
    with pytest.raises(TruncatedRecordError) as truncated:
        next(rows)
    assert (truncated.value.byte_offset, truncated.value.byte_length) == (4, 5)
    assert isinstance(truncated.value, csv.Error) and isinstance(truncated.value, ValueError)


def test_complete_final_row_without_newline_and_midstream_errors_stay_untyped():
    """A final row without a newline parses; a mid-stream strict quoting error is not a truncation."""
    assert [row["fields"] for row in _delimited(b"a,b\nc,d")] == [["a", "b"], ["c", "d"]]
    with pytest.raises(csv.Error) as malformed:
        list(_delimited(b'"a"b,c\nx\n'))
    assert not isinstance(malformed.value, TruncatedRecordError)


def test_unterminated_quote_over_the_record_bound_keeps_the_byte_bound_error():
    """An unterminated quote longer than the record bound still refuses by its byte bound."""
    with pytest.raises(ValueError, match="byte bound") as refused:
        list(_delimited(b'a,"' + b"x\n" * 40, max_record_bytes=16))
    assert not isinstance(refused.value, TruncatedRecordError)


def test_unterminated_fec_csv_filing_record_raises_typed_truncation():
    """The FEC CSV filing path shares the typed truncation."""
    records = filing_records_from_stream(io.BytesIO(b'HDR,FEC,5.2\nF3,"open\n'), sha256="unused")
    assert next(records)["kind"] == "header"
    with pytest.raises(TruncatedRecordError) as truncated:
        next(records)
    assert (truncated.value.byte_offset, truncated.value.byte_length) == (12, 9)


@pytest.mark.parametrize(
    "raw,encoding",
    [(b"plain|ascii\n", "cp1252"), (b"caf\xe9|1\n", "latin-1")],
)
def test_delimited_declaration_that_reads_the_same_text_agrees(raw, encoding):
    """A delimited declaration agrees where it reads the same text as the decided encoding."""
    assert list(_delimited(raw, encoding=encoding, delimiter="|"))


@pytest.mark.parametrize(
    "raw,encoding",
    [("caf\u00e9|1\n".encode(), "cp1252"), (b"\x93q\x94|1\n", "latin-1")],
)
def test_delimited_declaration_that_changes_the_text_refuses(raw, encoding):
    """A delimited declaration that would read different text refuses at exhaustion."""
    with pytest.raises(FilingEncodingError):
        list(_delimited(raw, encoding=encoding, delimiter="|"))
