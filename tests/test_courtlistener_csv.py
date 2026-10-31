"""Known-answer cases for the publisher's explicit PostgreSQL CSV dialect.

Source: https://github.com/freelawproject/courtlistener/blob/main/scripts/make_bulk_data.sh
It selects ESCAPE '\\', FORCE_QUOTE *, UTF-8, and a header. PostgreSQL's CSV
NULL is an unquoted empty field, not the text-format marker '\\N'.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from spicy_docs.sources.courtlistener import csv
from spicy_docs.sources.courtlistener.csv import CourtListenerCsvError, iter_postgres_csv


@pytest.mark.parametrize("chunk_size", [1, 2, 3, 7, 65536])
def test_native_values_survive_every_kind_of_chunk_boundary(monkeypatch, chunk_size):
    """Native values survive every chunk boundary, including escaped quotes and embedded newlines."""
    monkeypatch.setattr(csv, "_TEXT_CHUNK", chunk_size)
    body = (
        "id,empty,missing,text,marker\r\n"
        '"1","",,"café\\\\path \\"quoted\\"\r\nsecond line",\\N\r\n'
        '"2"," ",,"literal\\path","\\N"\n'
    ).encode()
    assert list(iter_postgres_csv(io.BytesIO(body))) == [
        ["id", "empty", "missing", "text", "marker"],
        ["1", "", None, 'café\\path "quoted"\r\nsecond line', "\\N"],
        ["2", " ", None, "literal\\path", "\\N"],
    ]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"", []),
        (b"\n", [[None]]),
        (b'""', [[""]]),
        (b",", [[None, None]]),
        (b"value,", [["value", None]]),
        (b"value,\n", [["value", None]]),
        (b"a\rb\rc\r", [["a"], ["b"], ["c"]]),
    ],
)
def test_record_endings_and_empty_fields(body, expected):
    """Record endings and unquoted empty fields read as None while a quoted empty stays text."""
    assert list(iter_postgres_csv(io.BytesIO(body))) == expected


@pytest.mark.parametrize("body", [b'"secret', b'"secret\\', b'"secret"tail', b'secret"', b'"a""b"'])
def test_malformed_quotes_fail_without_dumping_source_values(body):
    """Malformed quotes fail naming the record without dumping source values."""
    with pytest.raises(CourtListenerCsvError, match="CSV record 2") as exc:
        list(iter_postgres_csv(io.BytesIO(b"header\n" + body)))
    assert "secret" not in str(exc.value)


@pytest.mark.parametrize("body", [b"header\n\xff", b"header\n\xc3"])
def test_invalid_utf8_is_not_replaced(body):
    """Invalid UTF-8 is refused, never replacement-decoded."""
    with pytest.raises(CourtListenerCsvError, match="record 2: invalid UTF-8"):
        list(iter_postgres_csv(io.BytesIO(body)))


@pytest.mark.parametrize("suffix", [b'"unfinished', b"unfinished", b"partial\xc3", b"last,"])
def test_intentional_cutoff_discards_only_the_unfinished_record(suffix):
    """An intentional cutoff discards only the unfinished record."""
    assert list(iter_postgres_csv(io.BytesIO(b"header\ncomplete\n" + suffix), is_truncated=lambda: True)) == [
        ["header"],
        ["complete"],
    ]


def test_record_character_bound_includes_csv_syntax_and_embedded_newlines():
    """The record character bound counts CSV syntax and embedded newlines, and one over refuses."""
    body = b'"ab\nc",x\r\n'
    assert list(iter_postgres_csv(io.BytesIO(body), max_record_characters=8)) == [["ab\nc", "x"]]
    with pytest.raises(CourtListenerCsvError, match="record 1: exceeds 7 characters"):
        list(iter_postgres_csv(io.BytesIO(body), max_record_characters=7))


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_record_bounds_are_refused(limit):
    """Non-positive or non-integer record bounds are refused."""
    with pytest.raises(ValueError, match="positive integer"):
        list(iter_postgres_csv(io.BytesIO(b"a"), max_record_characters=limit))


def test_column_count_is_bounded_even_for_empty_fields():
    """Column count is bounded at 1024 even for empty fields."""
    assert len(next(iter_postgres_csv(io.BytesIO(b"," * 1023)))) == 1024
    with pytest.raises(CourtListenerCsvError, match="exceeds 1024 columns"):
        list(iter_postgres_csv(io.BytesIO(b"," * 1024)))


def _force_quote(value, rng):
    """The bulk exports' FORCE_QUOTE * encoding: NULL unquoted and empty, backslash-escaped quotes."""
    return "" if value is None else '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _doubled(value, rng):
    """PostgreSQL's CSV defaults: NULL unquoted and empty, quoted where needed (here also at random), quotes doubled."""
    if value is None:
        return ""
    if value == "" or any(char in value for char in ',"\r\n') or rng.random() < 0.3:
        return '"' + value.replace('"', '""') + '"'
    return value


@pytest.mark.parametrize("chunk_size", [1, 2, 3, 5, 64, 65536])
@pytest.mark.parametrize(("escape", "encode"), [("\\", _force_quote), ('"', _doubled)], ids=["backslash", "doubled"])
def test_random_publisher_values_round_trip_through_every_chunk_boundary(monkeypatch, chunk_size, escape, encode):
    """Escape pairs, lone backslashes, CR/LF and \\N survive the quoted fast path at any chunk split."""
    import random

    monkeypatch.setattr(csv, "_TEXT_CHUNK", chunk_size)
    rng = random.Random(20260922)
    pieces = ['"', "\\", '\\"', "\\\\", ",", "\n", "\r\n", "é", "\\N", "a", '<p id="x">', " ", '""']
    records = [
        [None if rng.random() < 0.1 else "".join(rng.choices(pieces, k=rng.randint(0, 12))) for _ in range(4)]
        for _ in range(300)
    ]
    body = "a,b,c,d\n" + "".join(",".join(encode(value, rng) for value in record) + "\n" for record in records)
    assert list(iter_postgres_csv(io.BytesIO(body.encode()), escape=escape)) == [["a", "b", "c", "d"], *records]


def test_a_backslash_before_other_text_stays_literal_inside_quotes():
    """Only a quote or backslash is escaped; the fast path keeps any other backslash, as the loop did."""
    assert list(iter_postgres_csv(io.BytesIO(b'h\n"a\\pb\\\nc\\\\\\"d"\n'))) == [["h"], ['a\\pb\\\nc\\"d']]


def test_the_default_dialect_still_reads_a_backslash_quote_as_a_quote():
    """The backslash dialect stays the default: ``\\"`` inside quotes is a quote, ``""`` is refused (above)."""
    assert list(iter_postgres_csv(io.BytesIO(b'"a\\"b"'))) == [['a"b']]


DOUBLED = {
    "null-and-empty": (b'1,"",,x\n', [["1", "", None, "x"]]),
    "doubled-quote": (b'1,"Xxxxxxxx ""XX"" Xxxxx, Xx."\n', [["1", 'Xxxxxxxx "XX" Xxxxx, Xx.']]),
    "only-a-quote": (b'1,""""\n', [["1", '"']]),
    "backslash-unquoted": (b"1,Xxxxxx ]\\\\ Xxxxxxx,a\\\n", [["1", "Xxxxxx ]\\\\ Xxxxxxx", "a\\"]]),
    "backslash-before-closing-quote": (b'1,"a\\",b\n', [["1", "a\\", "b"]]),
    "backslash-before-doubled-quote": (b'1,"a\\""b"\n', [["1", 'a\\"b']]),
    "newline-and-crlf-inside-quotes": (b'1,"a\nb\r\nc"\r\n2,\n', [["1", "a\nb\r\nc"], ["2", None]]),
}


@pytest.mark.parametrize(("body", "expected"), DOUBLED.values(), ids=DOUBLED.keys())
def test_doubled_quote_dialect_known_answers(body, expected):
    """With ESCAPE '"' a doubled quote is one quote, a backslash is text, and NULL stays distinct from ""."""
    assert list(iter_postgres_csv(io.BytesIO(body), escape='"')) == expected


@pytest.mark.parametrize("body", [b'"secret', b'"secret"tail', b'secret"', b'"secret""'])
def test_doubled_quote_dialect_refuses_malformed_quotes(body):
    """Unterminated values, text after a closing quote and a quote in an unquoted value are still refused."""
    with pytest.raises(CourtListenerCsvError, match="CSV record 2") as exc:
        list(iter_postgres_csv(io.BytesIO(b"header\n" + body), escape='"'))
    assert "secret" not in str(exc.value)


def test_a_doubled_quote_split_across_the_text_chunk_boundary(monkeypatch):
    """The first quote of a pair ends one 64 KiB chunk and the second opens the next."""
    value = "x" * (csv._TEXT_CHUNK - 4) + '"y'
    body = ("h\n" + '"' + value.replace('"', '""') + '"\n').encode()
    assert body.index(b'""') == csv._TEXT_CHUNK - 1
    assert list(iter_postgres_csv(io.BytesIO(body), escape='"')) == [["h"], [value]]
    monkeypatch.setattr(csv, "_TEXT_CHUNK", len(body))
    assert list(iter_postgres_csv(io.BytesIO(body), escape='"')) == [["h"], [value]]


@pytest.mark.parametrize("escape", ["'", "", "\\\\", None])
def test_unknown_escapes_are_refused(escape):
    """Only PostgreSQL's two CSV ESCAPE characters CourtListener uses are accepted; nothing is guessed."""
    with pytest.raises(ValueError, match="ESCAPE"):
        list(iter_postgres_csv(io.BytesIO(b"a"), escape=escape))


#: Real lines of objects/sha256/cb/cbea8540ac7cfc668788a92faf1cf9a62e22e3dbeb0ba830fd16ed6fa518ff43
#: (randoms/bankruptcy-dockets-2022-09-19.csv.bz2), by physical line: the header, 2 and 4 (NULL against
#: ""), 8998 28192 28927 34455 49754 52569 59616 70680 70898 103073 (doubled quotes, HTML inside a value)
#: and all 19 lines with a backslash, 115043 to 32348434. Where case_name_short, case_name or
#: case_name_full names an individual, its letters are same-case X/x placeholders; every quote,
#: backslash, comma, digit and length is as published. The raw visual review record names each line.
BANKRUPTCY_LINES = Path(__file__).parent / "fixtures" / "courtlistener" / "bankruptcy-dockets-2022-09-19-lines.csv"
#: id, case_name_short, case_name, date_terminated, assigned_to_id, referred_to_str, referred_to_id
BANKRUPTCY_ANSWERS = [
    ("28431070", "", "Xxxxx Xxxx XxXxxxx xxx Xxxx Xxxxx XxXxxxx", "2003-03-07", "8925", "", None),
    ("26575090", "", "Xxxxxxx Xxxxxxxxx xxx Xxxxx Xxxxxxxxx", "2001-07-24", None, "", None),
    ("27947140", "", 'Xxxxxxxx "XX" Xxxxxxxx, Xx.', "2015-07-15", None, "", None),
    ("26619976", 'Xxxxxx "Xxxxxx&xx Xxxxx', 'Xxxxxx "Xxxxxx&xx Xxxxx', "2004-12-22", None, "", None),
    (
        "59981746",
        "",
        'C.C. Westland Joint Venture <b><font color="red">Jointly Administered under 21-31948.</font></b>',
        "2021-12-14",
        None,
        "",
        None,
    ),
    ("27972104", "", 'Double"D" Express, Inc. v. Johnson', "1994-02-02", "9901", "", None),
    ("26640590", "", 'Netrail, Inc. v. Inktomi, Inc. ("Inktomi")', "2003-02-18", "10071", "", None),
    ("27978639", "", 'Health Delivery Systems, Inc. and "O" Company', "1995-03-22", None, "", None),
    ("26646211", 'Executive "Sweet" Inc.', 'Executive "Sweet" Inc.', "1996-10-07", "8990", "", None),
    ("26652593", "", 'Xxxxxx "X" Xxxxxxx xxx Xxxxxxx Xxxxx Xxxxxxx', "1998-02-27", None, "", None),
    (
        "6960685",
        "",
        'Xxxxx Xxxxx Xxxxxxxx xxx Xxxxxxx Xxxxxx Xxxxxxxx <x>XXXX XXXXXX. XXXXXX XXX <xxxx xxxxx="xxx">5:17XX-80596</xxxx>. XXXX XXXXXXXXXXX XXXXX XXXXXXXX XX XXXXXXXXXX XXXXXXXX.</x>',
        "2019-11-13",
        "8820",
        "",
        None,
    ),
    ("30258548", 'Xxxxxx "Xxx" Xxxx', 'Xxxxxx "Xxx" Xxxx', "1998-02-24", None, "", None),
    ("26680892", "", "Carematrix Corporation v. Herman\\Turner Group, LLC", "2004-06-10", None, "", None),
    ("36544161", "Xxxxxxxxxx", "Xxxxxxxxxx x. XXXXXXXXXX XXXXXXXX\\XXXXX XXXXXXX", "2014-11-10", "8966", "", None),
    ("42623512", "Xxxxxx ]\\\\ Xxxxxxx", "Xxxxxx ]\\\\ Xxxxxxx", "2015-07-01", "8861", "", None),
    ("43581386", "Xxxxxxx", "Xxxxxxx x. Xxxxxxxx\\Xxxxxxxx, Xxx.", "2017-11-07", "8905", "", None),
    ("43810461", "\\ Xxxxxxxxx Xxxxxx", "\\ Xxxxxxxxx Xxxxxx", "2017-08-21", "8864", "", None),
    ("45244669", "Xxxxxx x\\x\\x Xxxxxxx", "Xxxxxx x\\x\\x Xxxxxxx", "2014-04-16", "9881", "", None),
    ("49526008", "Xxxx", "Xxxx x. XXX\\Xxxxxxxxxx", "2006-02-17", "10200", "", None),
    ("55046985", "Xxxxxxx Xxxxxx\\ Xxxxxx", "Xxxxxxx Xxxxxx\\ Xxxxxx", "2005-01-04", "8742", "", None),
    ("55830542", "Xxx\\x Xxxxxxx", "Xxx\\x Xxxxxxx", "2004-12-08", "8793", "", None),
    ("55947365", "Xxxxxxx Xxxxxx\\ Xxxxxx", "Xxxxxxx Xxxxxx\\ Xxxxxx", "2006-04-14", "8747", "", None),
    ("57351305", "", "Xxxxxxx Xxxx-Xxxxxxx xxx \\ X. Xxxx-Xxxxxxx", "2015-02-17", "8883", "", None),
    ("6359027", "Xxxxxxx", "Xxxxxxx x. Xxxx Xxxx Xxxxxxxxxxx \\ Xxxxxx Xxxxxxxxxx Xxx", "2016-10-11", "8966", "", None),
    ("17184572", "", "Briarcliff Utilities, Inc.\\Lake Kiowa Utilities, Inc.", None, None, "", None),
    ("39533776", "Xxxx", "Xxxx x. Xxxxxx\\X.X. Xxx Xxxxxxxxxx", "2005-08-16", "9925", "", None),
    ("7150565", "", "Xxxxxx X Xxxxxxxxx\\Xxxxxxxxxxxx Xxxxx Xxxxxx", "2019-05-02", "8938", "", None),
    (
        "29141999",
        "",
        "Ames Merchandising Corporation v. VMBC\\Voice Mail Broadcasting Corp.",
        "2006-02-23",
        "10199",
        "",
        None,
    ),
    ("57788087", "Urban Properties\\Orlando, Inc.", "Urban Properties\\Orlando, Inc.", "2011-04-26", "8742", "", None),
    ("23966168", "", "Xxxx X. X. Xxxx Xxxxx Xxxxxxxxx XxXxxxxx\\", "1990-05-03", None, "", None),
    ("28384475", "Xxxxx", "Xxxxx x. X\\X Xxxxxx Xxxxxxx", "2004-06-24", None, "", None),
]


@pytest.mark.parametrize("chunk_size", [1, 7, 65536])
def test_real_bankruptcy_lines_decode_to_their_known_answers(monkeypatch, chunk_size):
    """Doubled quotes collapse, every backslash stays text, unquoted empties are NULL and "" stays ""."""
    monkeypatch.setattr(csv, "_TEXT_CHUNK", chunk_size)
    header, *records = iter_postgres_csv(io.BytesIO(BANKRUPTCY_LINES.read_bytes()), escape='"')
    assert len(header) == 18 and all(len(record) == 18 for record in records)
    picked = [(r[0], r[7], r[8], r[6], r[15], r[4], r[17]) for r in records]
    assert picked == BANKRUPTCY_ANSWERS


def test_the_backslash_dialect_refuses_the_bankruptcy_export():
    """Read with the bulk exports' dialect, the first doubled quote (line 8998 in the export) is refused."""
    with pytest.raises(CourtListenerCsvError, match="record 4: unexpected character after a closing quote"):
        list(iter_postgres_csv(io.BytesIO(BANKRUPTCY_LINES.read_bytes())))
