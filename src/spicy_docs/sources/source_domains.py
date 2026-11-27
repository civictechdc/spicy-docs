"""Compare published column values with pinned publisher documentation.

A source domain is a publisher's documented value list for one column. Values
are parsed from exact captures in sample-data/source-domains/, whose manifest
pins the digest, size, URL, and observation time. Re-pinning exposes changes.

Drift has two directions:
- Undocumented: observed values missing from the publisher's list.
- Unobserved: listed values absent from this snapshot, possibly because its
  scope is bounded or the publisher retired a value.

ACCEPTED_DOMAIN_FINDINGS records a reason for each accepted difference. New
findings and accepted findings that disappear both fail the check.

The reginfo.gov XSD uses unrestricted xs:string fields. Its lists appear in
xs:documentation prose, so the parser refuses unrecognized wording. Parsing is
offline; I/O is limited to the manifest, captures, and observed snapshot.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from xml.etree.ElementTree import Element

from spicy_docs.reading.xml import parse_xml

DEFAULT_SOURCE_DOMAIN_DIR = Path("sample-data/source-domains")
CAPTURE_MANIFEST_FILENAME = "documented-enumeration-capture-manifest-v1.json"
OBSERVED_SNAPSHOT_FILENAME = "observed-domain-snapshot-2026-08-03.json"

CAPTURE_MANIFEST_FORMAT_VERSION = "spicyregs-source-domains/capture-v1"
OBSERVED_SNAPSHOT_FORMAT_VERSION = "spicyregs-source-domains/observed-v1"

_XSD_NS = "{http://www.w3.org/2001/XMLSchema}"


class SourceDomainError(Exception):
    """A capture failed verification, or a publisher document drifted from its captured shape."""


# --- pinned publisher captures ----------------------------------------------


@dataclass(frozen=True)
class DocumentedEnumerationCapture:
    """One exact publisher document that states a controlled value list."""

    key: str
    publisher: str
    states: str
    path: str
    media_type: str
    bytes_digest: str
    byte_length: int
    source_url: str
    observed_at: str
    publisher_revision: str


_CAPTURE_FIELDS = frozenset(
    {
        "byte_length",
        "bytes_digest",
        "key",
        "media_type",
        "observed_at",
        "path",
        "publisher",
        "publisher_revision",
        "source_url",
        "states",
    }
)


def load_capture_manifest(root: Path | str = DEFAULT_SOURCE_DOMAIN_DIR) -> dict[str, DocumentedEnumerationCapture]:
    """Read the capture manifest, keyed by capture key. Does not read the captures themselves."""

    path = Path(root) / CAPTURE_MANIFEST_FILENAME
    try:
        manifest = json.loads(path.read_bytes())
    except (OSError, ValueError) as error:
        raise SourceDomainError(f"capture manifest {path} is unreadable: {error}") from error
    if not isinstance(manifest, Mapping) or manifest.get("format_version") != CAPTURE_MANIFEST_FORMAT_VERSION:
        raise SourceDomainError(f"capture manifest {path} is not {CAPTURE_MANIFEST_FORMAT_VERSION}")
    captures: dict[str, DocumentedEnumerationCapture] = {}
    for entry in manifest.get("captures") or ():
        if not isinstance(entry, Mapping) or set(entry) != _CAPTURE_FIELDS:
            raise SourceDomainError(f"capture manifest {path} carries a drifted capture entry")
        key = str(entry["key"])
        if key in captures:
            raise SourceDomainError(f"capture manifest {path} repeats capture key {key!r}")
        captures[key] = DocumentedEnumerationCapture(
            key=key,
            publisher=str(entry["publisher"]),
            states=str(entry["states"]),
            path=str(entry["path"]),
            media_type=str(entry["media_type"]),
            bytes_digest=str(entry["bytes_digest"]),
            byte_length=int(entry["byte_length"]),
            source_url=str(entry["source_url"]),
            observed_at=str(entry["observed_at"]),
            publisher_revision=str(entry["publisher_revision"]),
        )
    if not captures:
        raise SourceDomainError(f"capture manifest {path} names no captures")
    return captures


def read_capture(capture: DocumentedEnumerationCapture, *, root: Path | str = DEFAULT_SOURCE_DOMAIN_DIR) -> bytes:
    """Return the capture's bytes, refusing any file whose digest or length differs."""

    path = Path(root) / capture.path
    try:
        payload = path.read_bytes()
    except OSError as error:
        raise SourceDomainError(f"capture {capture.key} is missing at {path}: {error}") from error
    if len(payload) != capture.byte_length:
        raise SourceDomainError(f"capture {capture.key} is {len(payload)} bytes, pinned at {capture.byte_length}")
    digest = "sha256:" + hashlib.sha256(payload).hexdigest()
    if digest != capture.bytes_digest:
        raise SourceDomainError(f"capture {capture.key} hashes to {digest}, pinned at {capture.bytes_digest}")
    return payload


# --- parsing the regulations.gov OpenAPI document ---------------------------

# The capture is OpenAPI 3.0 YAML with two-space indentation throughout: a
# schema name sits at indent 4 under ``components.schemas``, its keys at 6, and
# an enum's items at 8. We scan those three indents rather than take a YAML
# dependency, the way the reader for any other pinned capture parses only the
# shape it pinned. Anything else in the block is refused rather than skipped.
_OPENAPI_SCHEMA_INDENT = 4
_OPENAPI_KEY_INDENT = 6
_OPENAPI_ITEM_INDENT = 8
_OPENAPI_ALLOWED_SCHEMA_KEYS = frozenset({"type", "description", "enum"})


def openapi_schema_enum(
    payload: bytes,
    schema_name: str,
    *,
    require_description: bool = False,
) -> tuple[str, ...]:
    """Return the ``enum`` members of one ``components.schemas`` entry, in source order.

    Trailing whitespace is not part of a plain YAML scalar, and the capture has
    one value that carries it (``Nonrulemaking ``), so each member is right-
    stripped. Nothing else is normalized: ``Supporting & Related Material``
    keeps its literal ampersand because that is what the API returns.

    Refuses non-UTF-8 payloads, schemas outside ``components.schemas``,
    non-string ``type``, duplicate or unsupported schema keys, blank
    descriptions, blank or duplicate enum members, and inline flow enums. Pass
    ``require_description=True`` to also require a ``description`` key.
    """

    try:
        lines = payload.decode("utf-8").splitlines()
    except UnicodeDecodeError as error:
        raise SourceDomainError(f"openapi capture is not valid UTF-8: {error}") from error

    header = " " * _OPENAPI_SCHEMA_INDENT + schema_name + ":"
    starts: list[int] = []
    in_components = False
    in_schemas = False
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line[0].isspace():
            in_components = line.rstrip() == "components:"
            in_schemas = False
            continue
        if in_components and line.startswith("  ") and not line[2].isspace():
            in_schemas = line.rstrip() == "  schemas:"
            continue
        if in_schemas and line.rstrip() == header:
            starts.append(index)

    if len(starts) != 1:
        raise SourceDomainError(f"openapi capture declares schema {schema_name!r} {len(starts)} times, expected once")

    values: list[str] = []
    seen_keys: set[str] = set()
    schema_type: str | None = None
    has_description = False
    in_enum = False
    for line in lines[starts[0] + 1 :]:
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line.startswith(" " * (_OPENAPI_SCHEMA_INDENT + 1)):
            break  # dedented out of the schema block
        if (
            len(line) > _OPENAPI_KEY_INDENT
            and line.startswith(" " * _OPENAPI_KEY_INDENT)
            and not line[_OPENAPI_KEY_INDENT].isspace()
        ):
            key, sep, raw_value = line[_OPENAPI_KEY_INDENT:].partition(":")
            if not sep or not key:
                raise SourceDomainError(f"openapi schema {schema_name!r} carries a malformed line {line!r}")
            if key in seen_keys:
                raise SourceDomainError(f"openapi schema {schema_name!r} repeats key {key!r}")
            seen_keys.add(key)
            if key not in _OPENAPI_ALLOWED_SCHEMA_KEYS:
                raise SourceDomainError(f"openapi schema {schema_name!r} carries an unsupported key {key!r}")
            if key == "type":
                schema_type = raw_value.strip()
                in_enum = False
            elif key == "description":
                if not raw_value.strip():
                    raise SourceDomainError(f"openapi schema {schema_name!r} states a blank description")
                has_description = True
                in_enum = False
            else:
                if raw_value.strip():
                    raise SourceDomainError(f"openapi schema {schema_name!r} enum must be a block sequence")
                in_enum = True
            continue
        if in_enum:
            item = " " * _OPENAPI_ITEM_INDENT + "- "
            if not line.startswith(item):
                raise SourceDomainError(f"openapi schema {schema_name!r} enum carries a non-item line {line!r}")
            member = line[len(item) :].rstrip()
            if not member:
                raise SourceDomainError(f"openapi schema {schema_name!r} enum contains a blank member")
            values.append(member)
        else:
            raise SourceDomainError(f"openapi schema {schema_name!r} carries an unexpected line {line!r}")

    if schema_type != "string":
        raise SourceDomainError(f"openapi schema {schema_name!r} must declare type: string, got {schema_type!r}")
    if require_description and not has_description:
        raise SourceDomainError(f"openapi schema {schema_name!r} is missing a description")
    if not values:
        raise SourceDomainError(f"openapi schema {schema_name!r} states no enum members")
    if len(set(values)) != len(values):
        raise SourceDomainError(f"openapi schema {schema_name!r} repeats an enum member")
    return tuple(values)


# --- parsing the reginfo.gov Unified Agenda XSD -----------------------------

# Every controlled Unified Agenda field is declared ``<xs:restriction
# base="xs:string"/>`` with no facets; the value list exists only as this
# sentence in the element's xs:documentation. Nineteen lists quote their
# values (which lets "Substantive, Nonsignificant" survive despite its comma);
# TTBL_ACTION omits the word "options" and writes an unquoted comma list; and
# RFA_REQUIRED opens with one pinned field-description sentence before
# "One of the following options:".
_XSD_OPTIONS_PATTERN = re.compile(
    r"^(?P<prefix>.*?)One of the following(?P<options>\s+options)?:\s*(?P<body>.+)$",
    re.DOTALL,
)
_XSD_QUOTED_OPTION = re.compile(r'"([^"]*)"')
_XSD_QUOTED_SEPARATOR_SPLIT = re.compile(r"[\s,.]+")
_XSD_QUOTED_ALLOWED_CONNECTORS = frozenset({"and", "or"})
_XSD_DOCUMENTED_PREFIXES: Mapping[str, str] = MappingProxyType(
    {"RFA_REQUIRED": "Regulatory Flexibility Analysis Required."}
)

# Delegate XML parsing to the shared bounded Expat reader so DOCTYPE/entity
# guards cannot be bypassed by comments, processing instructions, or UTF-16.
_MAX_XSD_BYTES = 4 * 1024 * 1024
_MAX_XSD_DEPTH = 64


def _parse_xsd(payload: bytes) -> Element:
    try:
        return parse_xml(
            payload,
            max_bytes=_MAX_XSD_BYTES,
            error_type=ValueError,
            label="reginfo XSD",
            allow_external_doctype=False,
            max_depth=_MAX_XSD_DEPTH,
        )
    except ValueError as error:
        raise SourceDomainError(str(error)) from error


def xsd_documented_options(
    payload: bytes,
    element_name: str,
    *,
    container_type: str | None = None,
    expected_prefix: str | None = None,
    quoted: bool | None = None,
) -> tuple[tuple[str, ...], int]:
    """Return one element's documented options and the raw count the sentence lists.

    The sentence is publisher prose, and this publisher's prose repeats itself:
    ``PRIORITY_CATEGORY`` lists ``Not Major`` twice and ``TTBL_ACTION`` lists
    ``NPRM`` twice. A literal duplicate is folded into one value — inventing a
    second meaning for it would be worse — and the raw count is returned
    alongside so a caller can pin both numbers.

    Handles all 20 Unified Agenda documented option lists, including
    ``RFA_REQUIRED`` (whose pinned opening sentence is verified verbatim) and
    ``TTBL_ACTION`` (whose ``One of the following:`` unquoted comma list is
    parsed verbatim). Pass ``container_type``, ``expected_prefix``, or
    ``quoted`` to pin those expectations explicitly.
    """

    root = _parse_xsd(payload)
    scope: Element = root
    if container_type is not None:
        complex_types = [
            element for element in root.findall(f"./{_XSD_NS}complexType") if element.get("name") == container_type
        ]
        if len(complex_types) != 1:
            raise SourceDomainError(
                f"reginfo XSD declares complexType {container_type!r} {len(complex_types)} times, expected once"
            )
        scope = complex_types[0]
    matches = [element for element in scope.iter(f"{_XSD_NS}element") if element.get("name") == element_name]
    if len(matches) != 1:
        raise SourceDomainError(f"reginfo XSD declares element {element_name!r} {len(matches)} times, expected once")
    documentation = matches[0].find(f"{_XSD_NS}annotation/{_XSD_NS}documentation")
    if documentation is None or not (documentation.text or "").strip():
        raise SourceDomainError(f"reginfo XSD element {element_name!r} carries no documentation string")
    sentence = (documentation.text or "").strip()
    match = _XSD_OPTIONS_PATTERN.match(sentence)
    if match is None:
        raise SourceDomainError(f"reginfo XSD element {element_name!r} does not state an option list: {sentence!r}")
    prefix = match.group("prefix").strip()
    allowed_prefix = (
        _XSD_DOCUMENTED_PREFIXES.get(element_name, "") if expected_prefix is None else expected_prefix.strip()
    )
    if prefix != allowed_prefix:
        raise SourceDomainError(
            f"reginfo XSD element {element_name!r} documentation prefix drifted: "
            f"expected {allowed_prefix!r}, got {prefix!r}"
        )
    body = match.group("body").strip().rstrip(".").strip()
    use_quoted = (match.group("options") is not None) if quoted is None else quoted
    if use_quoted:
        if body.count('"') % 2 != 0:
            raise SourceDomainError(f"reginfo XSD element {element_name!r} has an unclosed quote in its option list")
        quoted_raw = _XSD_QUOTED_OPTION.findall(body)
        if not quoted_raw:
            raise SourceDomainError(f"reginfo XSD element {element_name!r} quotes no options")
        remainder = _XSD_QUOTED_OPTION.sub(" ", body)
        stray = [
            token
            for token in _XSD_QUOTED_SEPARATOR_SPLIT.split(remainder)
            if token and token.casefold() not in _XSD_QUOTED_ALLOWED_CONNECTORS
        ]
        if stray:
            raise SourceDomainError(
                f"reginfo XSD element {element_name!r} carries unquoted option text: {' '.join(stray)!r}"
            )
        raw = [value.strip() for value in quoted_raw]
        if any(not value for value in raw):
            raise SourceDomainError(f"reginfo XSD element {element_name!r} quotes a blank option")
    else:
        if not body:
            raise SourceDomainError(f"reginfo XSD element {element_name!r} lists no options")
        raw = [part.strip() for part in body.split(",")]
        if any(not value for value in raw):
            raise SourceDomainError(f"reginfo XSD element {element_name!r} lists a blank option")
    folded: list[str] = []
    for value in raw:
        if value not in folded:
            folded.append(value)
    return tuple(folded), len(raw)


# --- the register -----------------------------------------------------------


@dataclass(frozen=True)
class DocumentedDomain:
    """One published column, the values its publisher documents, and where it says so."""

    key: str
    table: str
    column: str
    capture_key: str
    locator: str
    values: tuple[str, ...]
    raw_option_count: int


@dataclass(frozen=True)
class _DomainDeclaration:
    key: str
    table: str
    column: str
    capture_key: str
    locator: str
    element: str
    expected_values: int
    expected_raw_options: int


# Check columns with both a pinned value list and an observed population.
# Exclusions:
# - submitterType (OpenAPI L905-911): the snapshot has no comments table.
# - TTBL_ACTION (XSD L441-448): observed timetable actions behave as free text,
#   so the documented list is unsuitable for this gate.
# - federal_register.document_type: no publisher list is pinned here.
_DECLARATIONS: tuple[_DomainDeclaration, ...] = (
    _DomainDeclaration(
        key="regulations-gov-document-type",
        table="documents",
        column="document_type",
        capture_key="regulations-gov-openapi-v4",
        locator="components.schemas.DocumentType.enum (lines 893-898)",
        element="DocumentType",
        expected_values=5,
        expected_raw_options=5,
    ),
    _DomainDeclaration(
        key="regulations-gov-docket-type",
        table="dockets",
        column="docket_type",
        capture_key="regulations-gov-openapi-v4",
        locator="components.schemas.DocketType.enum (lines 902-904)",
        element="DocketType",
        expected_values=2,
        expected_raw_options=2,
    ),
    _DomainDeclaration(
        key="unified-agenda-rule-stage",
        table="unified_agenda",
        column="rule_stage",
        capture_key="reginfo-rin-data-xsd",
        locator="RIN_INFOType/RULE_STAGE xs:documentation (line 66)",
        element="RULE_STAGE",
        expected_values=6,
        expected_raw_options=6,
    ),
    _DomainDeclaration(
        key="unified-agenda-priority-category",
        table="unified_agenda",
        column="priority_category",
        capture_key="reginfo-rin-data-xsd",
        locator="RIN_INFOType/PRIORITY_CATEGORY xs:documentation (line 50)",
        element="PRIORITY_CATEGORY",
        expected_values=6,
        expected_raw_options=7,
    ),
    _DomainDeclaration(
        key="unified-agenda-rin-status",
        table="unified_agenda",
        column="rin_status",
        capture_key="reginfo-rin-data-xsd",
        locator="RIN_INFOType/RIN_STATUS xs:documentation (line 58)",
        element="RIN_STATUS",
        expected_values=2,
        expected_raw_options=2,
    ),
    _DomainDeclaration(
        key="unified-agenda-major",
        table="unified_agenda",
        column="major",
        capture_key="reginfo-rin-data-xsd",
        locator="RIN_INFOType/MAJOR xs:documentation (line 74)",
        element="MAJOR",
        expected_values=3,
        expected_raw_options=3,
    ),
)

DOMAIN_KEYS: tuple[str, ...] = tuple(declaration.key for declaration in _DECLARATIONS)


def documented_domains(root: Path | str = DEFAULT_SOURCE_DOMAIN_DIR) -> dict[str, DocumentedDomain]:
    """Parse every documented domain out of the pinned publisher captures.

    Counts are pinned per domain: a publisher that adds or drops a documented
    value changes the capture, which changes its digest, which this refuses to
    read until the new capture is pinned deliberately.
    """

    captures = load_capture_manifest(root)
    payloads: dict[str, bytes] = {}
    domains: dict[str, DocumentedDomain] = {}
    for declaration in _DECLARATIONS:
        capture = captures.get(declaration.capture_key)
        if capture is None:
            raise SourceDomainError(f"domain {declaration.key} names unpinned capture {declaration.capture_key!r}")
        if capture.key not in payloads:
            payloads[capture.key] = read_capture(capture, root=root)
        payload = payloads[capture.key]
        if capture.media_type == "application/yaml":
            values = openapi_schema_enum(payload, declaration.element)
            raw_options = len(values)
        else:
            values, raw_options = xsd_documented_options(payload, declaration.element)
        if len(values) != declaration.expected_values or raw_options != declaration.expected_raw_options:
            raise SourceDomainError(
                f"domain {declaration.key} parses {len(values)} values from {raw_options} options, "
                f"pinned at {declaration.expected_values} from {declaration.expected_raw_options}"
            )
        domains[declaration.key] = DocumentedDomain(
            key=declaration.key,
            table=declaration.table,
            column=declaration.column,
            capture_key=capture.key,
            locator=f"{capture.path} {declaration.locator}",
            values=values,
            raw_option_count=raw_options,
        )
    return domains


# --- the observed half ------------------------------------------------------


@dataclass(frozen=True)
class ObservedDomain:
    """The distinct values one published column actually carries, with row support."""

    key: str
    table: str
    column: str
    value_counts: tuple[tuple[str, int], ...]
    null_count: int
    row_count: int

    @property
    def values(self) -> tuple[str, ...]:
        return tuple(value for value, _ in self.value_counts)


@dataclass(frozen=True)
class ObservedSnapshot:
    """One dated observation of every domain column, and the tables it was drawn from."""

    observed_at: str
    producer_revision: str
    sources: tuple[Mapping[str, object], ...]
    domains: dict[str, ObservedDomain]


def load_observed_snapshot(
    root: Path | str = DEFAULT_SOURCE_DOMAIN_DIR,
    *,
    filename: str = OBSERVED_SNAPSHOT_FILENAME,
) -> ObservedSnapshot:
    """Read the checked-in observed snapshot."""

    path = Path(root) / filename
    try:
        payload = json.loads(path.read_bytes())
    except (OSError, ValueError) as error:
        raise SourceDomainError(f"observed snapshot {path} is unreadable: {error}") from error
    if not isinstance(payload, Mapping) or payload.get("format_version") != OBSERVED_SNAPSHOT_FORMAT_VERSION:
        raise SourceDomainError(f"observed snapshot {path} is not {OBSERVED_SNAPSHOT_FORMAT_VERSION}")
    domains: dict[str, ObservedDomain] = {}
    for entry in payload.get("domains") or ():
        key = str(entry["key"])
        if key in domains:
            raise SourceDomainError(f"observed snapshot {path} repeats domain key {key!r}")
        domains[key] = ObservedDomain(
            key=key,
            table=str(entry["table"]),
            column=str(entry["column"]),
            value_counts=tuple((str(value), int(count)) for value, count in entry["value_counts"]),
            null_count=int(entry["null_count"]),
            row_count=int(entry["row_count"]),
        )
    if not domains:
        raise SourceDomainError(f"observed snapshot {path} observes no domains")
    return ObservedSnapshot(
        observed_at=str(payload["observed_at"]),
        producer_revision=str(payload["producer_revision"]),
        sources=tuple(payload.get("sources") or ()),
        domains=domains,
    )


# --- the diff ---------------------------------------------------------------

UNDOCUMENTED = "undocumented-value"
UNOBSERVED = "unobserved-value"
FINDING_KINDS = (UNDOCUMENTED, UNOBSERVED)


@dataclass(frozen=True)
class DomainFinding:
    """One value that the publisher's list and our data disagree about."""

    domain_key: str
    kind: str
    value: str
    row_count: int | None

    @property
    def identifier(self) -> str:
        return f"{self.domain_key}/{self.kind}/{self.value}"


def domain_findings(
    documented: Mapping[str, DocumentedDomain],
    observed: Mapping[str, ObservedDomain],
) -> tuple[DomainFinding, ...]:
    """Diff each documented domain against its observation, in both directions."""

    if set(documented) != set(observed):
        missing = sorted(set(documented) - set(observed))
        extra = sorted(set(observed) - set(documented))
        raise SourceDomainError(f"domain coverage differs; unobserved={missing} undeclared={extra}")
    findings: list[DomainFinding] = []
    for key in sorted(documented):
        declared = documented[key]
        seen = observed[key]
        if (seen.table, seen.column) != (declared.table, declared.column):
            raise SourceDomainError(
                f"domain {key} is declared on {declared.table}.{declared.column} "
                f"but observed on {seen.table}.{seen.column}"
            )
        counts = dict(seen.value_counts)
        for value, count in seen.value_counts:
            if value not in declared.values:
                findings.append(DomainFinding(key, UNDOCUMENTED, value, count))
        for value in declared.values:
            if value not in counts:
                findings.append(DomainFinding(key, UNOBSERVED, value, None))
    return tuple(findings)


# --- the closed ledger of accepted findings ---------------------------------


@dataclass(frozen=True)
class AcceptedFinding:
    """One recorded finding: what it is, and why it is a finding rather than an error."""

    domain_key: str
    kind: str
    value: str
    reason: str


# Every finding the 2026-08-03 snapshot produces, each with the reason it is
# recorded rather than fixed. The ledger is closed in both directions: an
# unrecorded finding fails the gate, and so does a recorded finding the data no
# longer produces, because an exception nothing exercises is a claim nobody
# checked. The captures and their pins live in sample-data/source-domains/.
ACCEPTED_DOMAIN_FINDINGS: tuple[AcceptedFinding, ...] = (
    AcceptedFinding(
        domain_key="regulations-gov-document-type",
        kind=UNDOCUMENTED,
        value="Public Submission",
        reason=(
            "regulations.gov returns this documentType on 373 document rows and labels it in its own web UI, "
            "but the pinned v4 OpenAPI DocumentType enum lists only five values and does not include it. "
            "The publisher's documentation is incomplete; the data is not wrong."
        ),
    ),
    AcceptedFinding(
        domain_key="unified-agenda-rin-status",
        kind=UNDOCUMENTED,
        value="First Time Published in The Unified Agenda",
        reason=(
            "Title-cased in the data, sentence-cased in the schema documentation "
            '("First time published in the Unified Agenda"). Same value, different bytes: an exact-match '
            "consumer built from the documentation matches no row at all."
        ),
    ),
    AcceptedFinding(
        domain_key="unified-agenda-rin-status",
        kind=UNDOCUMENTED,
        value="Previously Published in The Unified Agenda",
        reason=(
            "The other half of the same casing drift; the schema documents "
            '"Previously published in the Unified Agenda".'
        ),
    ),
    AcceptedFinding(
        domain_key="unified-agenda-rin-status",
        kind=UNOBSERVED,
        value="First time published in the Unified Agenda",
        reason="The sentence-cased documented spelling occurs on no row; the data carries the title-cased form.",
    ),
    AcceptedFinding(
        domain_key="unified-agenda-rin-status",
        kind=UNOBSERVED,
        value="Previously published in the Unified Agenda",
        reason="The sentence-cased documented spelling occurs on no row; the data carries the title-cased form.",
    ),
    AcceptedFinding(
        domain_key="unified-agenda-rule-stage",
        kind=UNOBSERVED,
        value="No Stage",
        reason=(
            "The snapshot holds one semiannual edition (202510), and an edition states only the stages its "
            "RINs are in. Absence here is edition-boundedness, not a retired value."
        ),
    ),
    AcceptedFinding(
        domain_key="unified-agenda-priority-category",
        kind=UNOBSERVED,
        value="Not Major",
        reason=(
            "Absent from edition 202510 for the same reason as No Stage. The XSD documentation also lists "
            "this value twice, which is the publisher's own typo rather than two categories."
        ),
    ),
)


def unrecorded_findings(findings: Sequence[DomainFinding]) -> tuple[DomainFinding, ...]:
    """Findings the ledger does not account for — the gate's failure condition."""

    recorded = {(entry.domain_key, entry.kind, entry.value) for entry in ACCEPTED_DOMAIN_FINDINGS}
    return tuple(finding for finding in findings if (finding.domain_key, finding.kind, finding.value) not in recorded)


def stale_accepted_findings(findings: Sequence[DomainFinding]) -> tuple[AcceptedFinding, ...]:
    """Ledger entries the data no longer produces — the other half of the gate."""

    observed = {(finding.domain_key, finding.kind, finding.value) for finding in findings}
    return tuple(
        entry for entry in ACCEPTED_DOMAIN_FINDINGS if (entry.domain_key, entry.kind, entry.value) not in observed
    )
