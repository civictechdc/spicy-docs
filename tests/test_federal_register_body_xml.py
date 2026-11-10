"""Authored XML fixtures isolate body identity checks from live availability."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pytest

from spicy_docs.sources.federal_register.body_sources import FederalRegisterBodySourceError
from spicy_docs.sources.federal_register.body_xml import (
    PublisherXmlIdentity,
    publisher_xml_locator,
    validate_publisher_xml,
)

_DOCUMENT_NUMBER = "2026-18670"
_PUBLICATION_DATE = "2026-09-11"
_URL = "https://www.federalregister.gov/documents/full_text/xml/2026/09/11/2026-18670.xml"
_MARKER = b"<FRDOC>[FR Doc. 2026-18670 Filed 9-10-26; 8:45 am]</FRDOC>"
_BODY = b"<RULE><P>Authored example.</P>" + _MARKER + b"</RULE>"
_SPLIT_MARKER = b"<FRDOC>[FR Doc. 2026-18670 </FRDOC>"
_FILED = b"<FILED>Filed 9-10-26; 11:15 am]</FILED>"
#: Reduced copies of three executive orders' publisher XML whose split markers were refused before 0.85.0 (README).
_REAL_SPLIT_MARKERS = Path(__file__).parent / "fixtures" / "federal_register_body_xml"
_REAL_SPLIT_DATES = {"2015-30191": "2015-11-25", "2017-23630": "2017-10-27", "2019-19895": "2019-09-12"}


def _validate(body: bytes, **changes: object) -> PublisherXmlIdentity:
    """Validate an authored XML body under the fixture identity."""
    arguments: dict[str, object] = {
        "source_document_number": _DOCUMENT_NUMBER,
        "publication_date": _PUBLICATION_DATE,
        "final_url": _URL,
        "max_bytes": 4096,
    }
    arguments.update(changes)
    return validate_publisher_xml(body, **arguments)  # type: ignore[arg-type]


@pytest.mark.parametrize("document_type", ["RULE", "PRORULE", "NOTICE", "PRESDOCU"])
def test_supported_xml_roots_prove_exact_document_identity(document_type: str) -> None:
    """Supported XML roots prove exact document identity and marker fields."""
    body = f"<{document_type}>".encode() + _MARKER + f"</{document_type}>".encode()

    assert asdict(_validate(body)) == {
        "source_document_number": _DOCUMENT_NUMBER,
        "marker_document_number": _DOCUMENT_NUMBER,
        "publication_date": _PUBLICATION_DATE,
        "document_type": document_type,
        "match_kind": "publisher-document-number",
    }


def test_presidential_marker_pairs_with_following_filed_sibling() -> None:
    """A presidential marker pairs with the following FILED sibling while the filing date stays literal."""
    body = b"<PRESDOCU><EXECORD>" + _SPLIT_MARKER + b"\n  " + _FILED + b"</EXECORD></PRESDOCU>"

    identity = _validate(body)

    assert identity.marker_document_number == _DOCUMENT_NUMBER
    # The URL says September 11; the separate September 10 filing date stays literal.
    assert identity.publication_date == "2026-09-11"
    assert identity.document_type == "PRESDOCU"


def _validate_real(document_number: str, body: bytes, **changes: object) -> PublisherXmlIdentity:
    """Validate a reduced real body under its own identity."""
    publication_date = _REAL_SPLIT_DATES[document_number]
    arguments: dict[str, object] = {
        "source_document_number": document_number,
        "publication_date": publication_date,
        "final_url": publisher_xml_locator(document_number, publication_date),
        "max_bytes": 8192,
    }
    arguments.update(changes)
    return validate_publisher_xml(body, **arguments)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("document_number", "marker", "filed"),
    [
        # Neither half carries a bracket.
        ("2015-30191", "FR Doc. 2015-30191 ", "Filed 11-24-15; 8:45 am"),
        # FILED states the date and time without "Filed" (eight of the ten measured orders).
        ("2017-23630", "[FR Doc. 2017-23630 ", "10-26-17; 11:15 am] "),
        # FILED repeats the document number where the date belongs; the time and bracket remain.
        ("2019-19895", "[FR Doc. 2019-19895 ", "2019-19895 8:45 am]"),
    ],
)
def test_the_measured_presidential_split_markers_prove_the_document(document_number, marker, filed) -> None:
    """Each real shape is accepted with the identity its FRDOC states; the fixture holds the shape named here."""
    body = (_REAL_SPLIT_MARKERS / f"{document_number}-reduced.xml").read_bytes()
    assert f"<FRDOC>{marker}</FRDOC>\n                <FILED>{filed}</FILED>".encode() in body

    assert asdict(_validate_real(document_number, body)) == {
        "source_document_number": document_number,
        "marker_document_number": document_number,
        "publication_date": _REAL_SPLIT_DATES[document_number],
        "document_type": "PRESDOCU",
        "match_kind": "publisher-document-number",
    }


@pytest.mark.parametrize("document_number", sorted(_REAL_SPLIT_DATES))
def test_a_measured_split_marker_still_refuses_a_cut_or_another_document(document_number: str) -> None:
    """Accepting the shape does not accept a body cut short, or one that proves a different document number."""
    body = (_REAL_SPLIT_MARKERS / f"{document_number}-reduced.xml").read_bytes()
    with pytest.raises(FederalRegisterBodySourceError, match="malformed"):
        _validate_real(document_number, body[: body.index(b"</EXECORD>")])
    other = document_number[:-1] + str((int(document_number[-1]) + 1) % 10)
    with pytest.raises(FederalRegisterBodySourceError, match="number differs"):
        _validate_real(
            document_number,
            body,
            source_document_number=other,
            final_url=publisher_xml_locator(other, _REAL_SPLIT_DATES[document_number]),
        )


@pytest.mark.parametrize(
    ("filed", "accepted"),
    [
        (b"2026-18670 8:45 am]", True),  # its own number where the date belongs, as 2019-19895 prints it
        (b"2026-99999 8:45 am]", False),
        (b"Filed 2026-18671; 8:45 am]", False),
        (b"E6-18670 8:45 am]", False),
        (b"Filed 10-26-2017; 11:15 am]", True),  # a date is not a number
    ],
)
def test_a_document_number_in_filed_must_be_the_one_frdoc_names(filed: bytes, accepted: bool) -> None:
    body = b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED>" + filed + b"</FILED></PRESDOCU>"
    if accepted:
        assert _validate(body).marker_document_number == _DOCUMENT_NUMBER
    else:
        with pytest.raises(FederalRegisterBodySourceError, match="FILED leaf names another document number"):
            _validate(body)


@pytest.mark.parametrize(
    "body",
    [
        b"<PRESDOCU><EXECORD>" + _SPLIT_MARKER + b"</EXECORD></PRESDOCU>",
        b"<RULE>" + _SPLIT_MARKER + _FILED + b"</RULE>",
        b"<PRESDOCU>" + _FILED + _SPLIT_MARKER + b"</PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<P>Other content</P>" + _FILED + b"</PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"Other text" + _FILED + b"</PRESDOCU>",
        b"<PRESDOCU><EXECORD>" + _SPLIT_MARKER + b"</EXECORD><OTHER>" + _FILED + b"</OTHER></PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED>Filed 9-10-26</FILED></PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED>Unrelated text]</FILED></PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED/></PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b'<FILED xmlns="urn:other">Filed 9-10-26]</FILED></PRESDOCU>',
        # The date without "Filed" needs the filing time beside it.
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED> 9-10-26]</FILED></PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED>Filed ]</FILED></PRESDOCU>",
        # A bracket closes only what FRDOC opened.
        b"<PRESDOCU><FRDOC>FR Doc. 2026-18670 </FRDOC>" + _FILED + b"</PRESDOCU>",
        b"<PRESDOCU><FRDOC>FR Doc. 2026-18670 </FRDOC><FILED> 9-10-26; 11:15 am]</FILED></PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED>Filed 9-10-26; 11:15 am</FILED></PRESDOCU>",
        b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED>9-10-26; 11:15 am] [x]</FILED></PRESDOCU>",
        # Only presidential XML splits its marker, bracketed or not.
        b"<NOTICE><FRDOC>FR Doc. 2026-18670 </FRDOC><FILED>Filed 9-10-26; 11:15 am</FILED></NOTICE>",
    ],
)
def test_incomplete_markers_require_the_presidential_filed_pair(body: bytes) -> None:
    """An incomplete presidential marker requires the paired FILED sibling."""
    with pytest.raises(FederalRegisterBodySourceError, match="paired FILED"):
        _validate(body)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"", "empty"),
        (b"<html><body>Access denied</body></html>", "root"),
        (b"<ROOT>" + _MARKER + b"</ROOT>", "root"),
        (b'<RULE xmlns="urn:other">' + _MARKER + b"</RULE>", "root"),
        (b'<x:RULE xmlns:x="urn:other">' + _MARKER + b"</x:RULE>", "root"),
        (b"<RULE><NOTICE>" + _MARKER + b"</NOTICE></RULE>", "nests document roots"),
        (b"<RULE><P>[FR Doc. 2026-18670]</P></RULE>", "no native FRDOC"),
        (b'<RULE><FRDOC xmlns="urn:other">[FR Doc. 2026-18670]</FRDOC></RULE>', "no native FRDOC"),
        (b"<RULE>" + _MARKER + _MARKER + b"</RULE>", "more than one"),
        (b"<RULE><FRDOC><FRDOC>[FR Doc. 2026-18670]</FRDOC></FRDOC></RULE>", "leaf"),
        (b"<RULE><FRDOC>[FR Doc. <E>2026-18670</E>]</FRDOC></RULE>", "leaf"),
        (b"<PRESDOCU>" + _SPLIT_MARKER + b"<FILED>Filed <E>9-10-26</E>]</FILED></PRESDOCU>", "leaf"),
        (b"<RULE><FRDOC/></RULE>", "marker is malformed"),
        (b"<RULE><FRDOC>2026-18670</FRDOC></RULE>", "marker is malformed"),
        (b"<RULE><FRDOC>Prefix [FR Doc. 2026-18670]</FRDOC></RULE>", "marker is malformed"),
        (b"<RULE><FRDOC>[FR Doc. 2026-18670] suffix</FRDOC></RULE>", "marker is malformed"),
        (b"<RULE><FRDOC>FR Doc. 2026-18670 Filed 9-10-26; 8:45 am]</FRDOC></RULE>", "marker is malformed"),
        (b"<PRESDOCU><FRDOC>FR Doc. 2026-18670]</FRDOC></PRESDOCU>", "marker is malformed"),
        (b"<RULE>" + _MARKER.replace(b"2026-18670", b"2026-18671") + b"</RULE>", "number differs"),
        (b"<RULE>" + _MARKER.replace(b"2026-18670", b"2026-186700") + b"</RULE>", "number differs"),
        (b"<RULE>" + _MARKER, "malformed"),
        (b"<RULE>" + _MARKER + b"</RULE>trailing garbage", "malformed"),
        (b"<RULE>&undefined;" + _MARKER + b"</RULE>", "malformed"),
    ],
)
def test_xml_success_shape_and_identity_refusals(body: bytes, message: str) -> None:
    """XML success-shape and identity refusals name the failed check."""
    with pytest.raises(FederalRegisterBodySourceError, match=message):
        _validate(body)


@pytest.mark.parametrize(
    "declaration",
    [
        b"<!DOCTYPE RULE>",
        b'<!DOCTYPE RULE SYSTEM "https://example.test/body.dtd">',
        b'<!DOCTYPE RULE [<!ENTITY substitute "2026-18670">]>',
        b'<!DOCTYPE RULE [<!ENTITY substitute SYSTEM "file:///tmp/private">]>',
        b'<!DOCTYPE RULE [<!ENTITY % external SYSTEM "https://example.test/body.dtd"> %external;]>',
    ],
)
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_dtd_and_entity_declarations_are_refused_before_expansion(declaration: bytes, encoding: str) -> None:
    """DTD and entity declarations are refused before expansion."""
    body = (declaration + _BODY).decode().encode(encoding)

    with pytest.raises(FederalRegisterBodySourceError, match="DTD and entity"):
        _validate(body)


def test_a_complete_marker_does_not_require_unrelated_filed_content() -> None:
    """A complete marker needs no unrelated FILED content."""
    body = b"<NOTICE>" + _MARKER + b"<FILED><P>Unrelated source content</P></FILED></NOTICE>"

    assert _validate(body).marker_document_number == _DOCUMENT_NUMBER


def test_xml_character_references_do_not_require_entity_declarations() -> None:
    """XML character references need no entity declarations and the bytes stay exact."""
    body = _BODY.replace(b"Authored example.", b"Literal &amp; &#xA7; example.")
    retained = body

    assert _validate(body, max_bytes=len(body)).marker_document_number == _DOCUMENT_NUMBER
    assert body is retained


def test_split_source_identity_is_not_aliased_to_a_printed_base() -> None:
    """A split source identity is not aliased to a printed base number."""
    source_number = _DOCUMENT_NUMBER + "-2"

    with pytest.raises(FederalRegisterBodySourceError, match="number differs"):
        _validate(
            _BODY,
            source_document_number=source_number,
            final_url=publisher_xml_locator(source_number, _PUBLICATION_DATE),
        )


@pytest.mark.parametrize(
    "url",
    [
        _URL.replace("https://", "http://"),
        _URL.replace("www.federalregister.gov", "example.test"),
        _URL.replace("www.federalregister.gov", "key@www.federalregister.gov"),
        _URL.replace("/xml/", "/html/"),
        _URL.replace("/2026/09/11/", "/2026/09/10/"),
        _URL.replace("2026-18670.xml", "2026-18671.xml"),
        _URL + "?download=1",
        _URL + "#fragment",
    ],
)
def test_final_url_must_bind_the_requested_date_and_number(url: str) -> None:
    """The final URL must bind the requested date and number."""
    with pytest.raises(FederalRegisterBodySourceError, match="final URL"):
        _validate(_BODY, final_url=url)


def test_locator_uses_exact_canonical_source_values() -> None:
    """The locator uses exact canonical source values."""
    assert publisher_xml_locator(_DOCUMENT_NUMBER, _PUBLICATION_DATE) == _URL


@pytest.mark.parametrize(
    ("number", "publication_date", "message"),
    [
        ("../escape", _PUBLICATION_DATE, "document_number"),
        ("2026-18670?key=private", _PUBLICATION_DATE, "document_number"),
        ("", _PUBLICATION_DATE, "document_number"),
        (42, _PUBLICATION_DATE, "document_number"),
        (_DOCUMENT_NUMBER, "2026-9-11", "publication_date"),
        (_DOCUMENT_NUMBER, "20260911", "publication_date"),
        (_DOCUMENT_NUMBER, "2026-02-30", "publication_date"),
        (_DOCUMENT_NUMBER, None, "publication_date"),
    ],
)
def test_invalid_source_values_are_refused(number: object, publication_date: object, message: str) -> None:
    """Invalid source values are refused."""
    with pytest.raises(FederalRegisterBodySourceError, match=message):
        publisher_xml_locator(number, publication_date)  # type: ignore[arg-type]
    with pytest.raises(FederalRegisterBodySourceError, match=message):
        _validate(_BODY, source_document_number=number, publication_date=publication_date)


@pytest.mark.parametrize("max_bytes", [0, -1, True, 1.5, "4096", None])
def test_byte_bound_must_be_a_positive_integer(max_bytes: object) -> None:
    """The byte bound must be a positive integer."""
    with pytest.raises(FederalRegisterBodySourceError, match="positive integer"):
        _validate(_BODY, max_bytes=max_bytes)


def test_body_must_fit_the_byte_bound_and_remain_exact_bytes() -> None:
    """The body must fit the byte bound and be exact bytes, not text."""
    with pytest.raises(FederalRegisterBodySourceError, match="exceeds"):
        _validate(_BODY, max_bytes=len(_BODY) - 1)
    with pytest.raises(FederalRegisterBodySourceError, match="exact bytes"):
        _validate(bytearray(_BODY))  # type: ignore[arg-type]
