"""The documented-versus-observed enumeration gate.

Three kinds of test: the gate passes on the committed inputs, it fires when an input is broken, and the pinned
publisher facts are re-derived from sample-data/source-domains/ on every run -- so the assertions are about the
publisher's own document, not a list somebody typed."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.sources.source_domains import (
    ACCEPTED_DOMAIN_FINDINGS,
    DEFAULT_SOURCE_DOMAIN_DIR,
    DOMAIN_KEYS,
    FINDING_KINDS,
    OBSERVED_SNAPSHOT_FILENAME,
    UNDOCUMENTED,
    SourceDomainError,
    documented_domains,
    domain_findings,
    load_capture_manifest,
    load_observed_snapshot,
    openapi_schema_enum,
    read_capture,
    stale_accepted_findings,
    unrecorded_findings,
    xsd_documented_options,
)

ROOT = Path(__file__).resolve().parents[1]
DOMAIN_DIR = ROOT / DEFAULT_SOURCE_DOMAIN_DIR
TOOL = ROOT / "scripts" / "check_source_domain_drift.py"


@pytest.fixture(scope="module")
def documented():
    return documented_domains(DOMAIN_DIR)


@pytest.fixture(scope="module")
def snapshot():
    return load_observed_snapshot(DOMAIN_DIR)


@pytest.fixture(scope="module")
def findings(documented, snapshot):
    return domain_findings(documented, snapshot.domains)


# --- the gate itself --------------------------------------------------------


def test_every_finding_is_recorded(findings):
    """The gate's pass condition: nothing drifted that the ledger does not account for."""

    unrecorded = unrecorded_findings(findings)
    assert unrecorded == (), [finding.identifier for finding in unrecorded]


def test_the_ledger_holds_nothing_stale(findings):
    """The other half: an accepted finding the data stopped producing must be deleted, not kept."""

    assert stale_accepted_findings(findings) == ()


def test_the_ledger_is_exactly_what_the_snapshot_produces(findings):
    """Set equality both directions, so the ledger cannot drift away from the data."""

    assert {(one.domain_key, one.kind, one.value) for one in ACCEPTED_DOMAIN_FINDINGS} == {
        (one.domain_key, one.kind, one.value) for one in findings
    }


def test_every_accepted_finding_states_a_reason():
    for entry in ACCEPTED_DOMAIN_FINDINGS:
        assert entry.kind in FINDING_KINDS
        assert entry.domain_key in DOMAIN_KEYS
        assert len(entry.reason) > 60, entry


def test_the_findings_are_the_seven_this_snapshot_carries(findings):
    """Pinned so a silent change in either half shows up as a number, not a shrug."""

    identifiers = sorted(finding.identifier for finding in findings)
    assert identifiers == [
        "regulations-gov-document-type/undocumented-value/Public Submission",
        "unified-agenda-priority-category/unobserved-value/Not Major",
        "unified-agenda-rin-status/undocumented-value/First Time Published in The Unified Agenda",
        "unified-agenda-rin-status/undocumented-value/Previously Published in The Unified Agenda",
        "unified-agenda-rin-status/unobserved-value/First time published in the Unified Agenda",
        "unified-agenda-rin-status/unobserved-value/Previously published in the Unified Agenda",
        "unified-agenda-rule-stage/unobserved-value/No Stage",
    ]


def test_public_submission_carries_its_row_support(findings):
    """The finding that matters most is a count, not an adjective."""

    (finding,) = [one for one in findings if one.value == "Public Submission"]
    assert finding.kind == UNDOCUMENTED
    assert finding.row_count == 373


def test_two_domains_agree_completely(findings):
    """Not every column drifts, and a gate that only ever finds drift is not a gate."""

    drifted = {finding.domain_key for finding in findings}
    assert "regulations-gov-docket-type" not in drifted
    assert "unified-agenda-major" not in drifted


# --- the gate fires ---------------------------------------------------------


def test_an_undocumented_value_that_is_not_recorded_fails(documented, snapshot):
    """Flip one observed value to something nobody documented: the gate must catch it."""

    domain = snapshot.domains["unified-agenda-major"]
    mutated = dict(snapshot.domains)
    mutated["unified-agenda-major"] = replace(domain, value_counts=(("Undecided", 865), ("Yes", 309), ("No", 2780)))
    unrecorded = unrecorded_findings(domain_findings(documented, mutated))
    assert [finding.identifier for finding in unrecorded] == [
        "unified-agenda-major/undocumented-value/Undecided",
        "unified-agenda-major/unobserved-value/Undetermined",
    ]


def test_a_documented_value_falling_out_of_the_data_fails(documented, snapshot):
    """Drop a value the publisher documents and we observe: that is news, not silence."""

    domain = snapshot.domains["regulations-gov-docket-type"]
    mutated = dict(snapshot.domains)
    mutated["regulations-gov-docket-type"] = replace(domain, value_counts=(("Nonrulemaking", 213858),))
    unrecorded = unrecorded_findings(domain_findings(documented, mutated))
    assert [finding.identifier for finding in unrecorded] == ["regulations-gov-docket-type/unobserved-value/Rulemaking"]


def test_a_ledger_entry_the_data_stopped_producing_fails(documented, snapshot):
    """Record the reverse: 'Public Submission' disappearing must not pass quietly."""

    domain = snapshot.domains["regulations-gov-document-type"]
    kept = tuple(one for one in domain.value_counts if one[0] != "Public Submission")
    mutated = dict(snapshot.domains)
    mutated["regulations-gov-document-type"] = replace(domain, value_counts=kept)
    stale = stale_accepted_findings(domain_findings(documented, mutated))
    assert [entry.value for entry in stale] == ["Public Submission"]


def test_a_domain_observed_on_the_wrong_column_fails(documented, snapshot):
    domain = snapshot.domains["unified-agenda-major"]
    mutated = dict(snapshot.domains)
    mutated["unified-agenda-major"] = replace(domain, column="rule_stage")
    with pytest.raises(SourceDomainError, match="observed on unified_agenda.rule_stage"):
        domain_findings(documented, mutated)


def test_an_unobserved_domain_fails(documented, snapshot):
    mutated = {key: value for key, value in snapshot.domains.items() if key != "unified-agenda-major"}
    with pytest.raises(SourceDomainError, match="domain coverage differs"):
        domain_findings(documented, mutated)


# --- the pinned publisher bytes ---------------------------------------------


def test_captures_verify_against_their_pins():
    captures = load_capture_manifest(DOMAIN_DIR)
    assert sorted(captures) == ["reginfo-rin-data-xsd", "regulations-gov-openapi-v4"]
    for capture in captures.values():
        assert len(read_capture(capture, root=DOMAIN_DIR)) == capture.byte_length
        assert capture.source_url.startswith("https://")


def test_a_mutated_capture_is_refused(tmp_path):
    shutil.copytree(DOMAIN_DIR, tmp_path / "domains")
    target = tmp_path / "domains" / "reginfo-rin-data-ver10262011.xsd"
    target.write_bytes(target.read_bytes().replace(b"No Stage", b"No stage"))
    with pytest.raises(SourceDomainError, match="hashes to"):
        documented_domains(tmp_path / "domains")


def test_regulations_gov_document_type_is_the_five_documented_values(documented):
    domain = documented["regulations-gov-document-type"]
    assert domain.values == ("Notice", "Rule", "Proposed Rule", "Supporting & Related Material", "Other")
    assert domain.locator.endswith("components.schemas.DocumentType.enum (lines 893-898)")
    assert "Public Submission" not in domain.values


def test_the_docket_type_enums_trailing_space_is_not_part_of_the_value(documented):
    """The capture writes ``- Nonrulemaking `` with a trailing space; a YAML scalar does not carry it."""

    assert documented["regulations-gov-docket-type"].values == ("Rulemaking", "Nonrulemaking")
    raw = (DOMAIN_DIR / "regulations-gov-openapi-v4-2026-08-03.yaml").read_text(encoding="utf-8")
    assert "        - Nonrulemaking \n" in raw


def test_unified_agenda_domains_come_from_documentation_prose_not_enumerations(documented):
    xsd = (DOMAIN_DIR / "reginfo-rin-data-ver10262011.xsd").read_bytes()
    assert b"xs:enumeration" not in xsd
    assert documented["unified-agenda-rule-stage"].values == (
        "Prerule Stage",
        "Proposed Rule Stage",
        "Final Rule Stage",
        "Long-Term Actions",
        "Completed Actions",
        "No Stage",
    )
    assert documented["unified-agenda-rin-status"].values == (
        "First time published in the Unified Agenda",
        "Previously published in the Unified Agenda",
    )
    assert documented["unified-agenda-major"].values == ("Yes", "No", "Undetermined")


def test_the_priority_category_sentence_lists_not_major_twice(documented):
    """The publisher's own duplicate is folded to one value and the raw count is kept."""

    domain = documented["unified-agenda-priority-category"]
    assert domain.values == (
        "Economically Significant",
        "Other Significant",
        "Substantive, Nonsignificant",
        "Routine and Frequent",
        "Info./Admin./Other",
        "Not Major",
    )
    assert (len(domain.values), domain.raw_option_count) == (6, 7)


def test_a_documented_list_that_grows_is_refused(tmp_path):
    """Counts are pinned per domain, so a publisher adding a value cannot land unnoticed."""

    shutil.copytree(DOMAIN_DIR, tmp_path / "domains")
    target = tmp_path / "domains" / "regulations-gov-openapi-v4-2026-08-03.yaml"
    target.write_bytes(
        target.read_bytes().replace(b"        - Other\n", b"        - Other\n        - Public Submission\n")
    )
    manifest_path = tmp_path / "domains" / "documented-enumeration-capture-manifest-v1.json"
    _repin(manifest_path, "regulations-gov-openapi-v4", target)
    with pytest.raises(SourceDomainError, match="parses 6 values from 6 options, pinned at 5"):
        documented_domains(tmp_path / "domains")


def test_an_openapi_schema_that_is_not_an_enum_is_refused():
    payload = b"components:\n  schemas:\n    DocumentType:\n      type: string\n      enum:\n        bogus: 1\n"
    with pytest.raises(SourceDomainError, match="non-item line"):
        openapi_schema_enum(payload, "DocumentType")


def test_openapi_schema_enum_reads_all_three_pinned_enums():
    openapi = (DOMAIN_DIR / "regulations-gov-openapi-v4-2026-08-03.yaml").read_bytes()
    assert openapi_schema_enum(openapi, "DocumentType", require_description=True) == (
        "Notice",
        "Rule",
        "Proposed Rule",
        "Supporting & Related Material",
        "Other",
    )
    assert openapi_schema_enum(openapi, "DocketType", require_description=True) == ("Rulemaking", "Nonrulemaking")
    assert openapi_schema_enum(openapi, "SubmitterType", require_description=True) == (
        "Anonymous",
        "Individual",
        "Organization",
    )


@pytest.mark.parametrize(
    ("payload", "kwargs", "message"),
    [
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      description: docket\n      enum:\n        - Rulemaking\n        - \n",
            {},
            "blank member",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      description: docket\n      enum:\n        - Rulemaking\n        -    \n",
            {},
            "blank member",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: integer\n      description: docket\n      enum:\n        - Rulemaking\n",
            {},
            "type: string",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      description: docket\n      enum:\n        - Rulemaking\n",
            {},
            "type: string",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      description:   \n      enum:\n        - Rulemaking\n",
            {},
            "blank description",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      enum:\n        - Rulemaking\n",
            {"require_description": True},
            "missing a description",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      nullable: true\n      enum:\n        - Rulemaking\n",
            {},
            "unsupported key",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      enum: [Rulemaking]\n",
            {},
            "block sequence",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      enum:\n        - Rulemaking\n      enum:\n        - Nonrulemaking\n",
            {},
            "repeats key",
        ),
        (
            b"paths:\n  other:\n    DocketType:\n      type: string\n      enum:\n        - Rulemaking\n",
            {},
            "0 times",
        ),
        (
            b"components:\n  schemas:\n    DocketType:\n      type: string\n      \n      enum:\n        - Rulemaking\n        - Rulemaking\n",
            {},
            "repeats an enum member",
        ),
        (b"\xff\xfe", {}, "not valid UTF-8"),
    ],
    ids=[
        "blank-member",
        "whitespace-member",
        "non-string-type",
        "missing-type",
        "blank-description",
        "missing-description-opt-in",
        "unsupported-key",
        "flow-enum",
        "duplicate-enum-key",
        "outside-components-schemas",
        "duplicate-member-with-blank-indent-line",
        "invalid-utf8",
    ],
)
def test_openapi_schema_enum_refuses_mutations(payload, kwargs, message):
    with pytest.raises(SourceDomainError, match=message):
        openapi_schema_enum(payload, "DocketType", **kwargs)


def test_openapi_schema_enum_allows_yaml_blank_lines_and_comments():
    """Valid YAML blank lines after enum and indented # comments inside a schema block parse cleanly."""
    between_schemas = (
        b"components:\n"
        b"  schemas:\n"
        b"    DocketType:\n"
        b"      # schema-level comment\n"
        b"      type: string\n"
        b"      description: the type of docket\n"
        b"      enum:\n"
        b"        # enum-level comment\n"
        b"        - Rulemaking\n"
        b"        - Nonrulemaking\n"
        b"\n"
        b"    OtherSchema:\n"
        b"      type: string\n"
    )
    assert openapi_schema_enum(between_schemas, "DocketType", require_description=True) == (
        "Rulemaking",
        "Nonrulemaking",
    )

    trailing_eof = (
        b"components:\n"
        b"  schemas:\n"
        b"    DocketType:\n"
        b"      type: string\n"
        b"      enum:\n"
        b"        - Rulemaking\n"
        b"        - Nonrulemaking\n"
        b"\n"
        b"   \n"
    )
    assert openapi_schema_enum(trailing_eof, "DocketType") == ("Rulemaking", "Nonrulemaking")


def test_xsd_documented_options_reads_all_twenty_unified_agenda_lists():
    """All 20 documented option lists in the pinned reginfo XSD parse verbatim, including RFA_REQUIRED and TTBL_ACTION."""
    xsd = (DOMAIN_DIR / "reginfo-rin-data-ver10262011.xsd").read_bytes()
    expected_counts = (
        ("RIN_INFOType", "PRIORITY_CATEGORY", 6, 7),
        ("RIN_INFOType", "RIN_STATUS", 2, 2),
        ("RIN_INFOType", "RULE_STAGE", 6, 6),
        ("RIN_INFOType", "MAJOR", 3, 3),
        ("RIN_INFOType", "UNFUNDED_MANDATE", 4, 4),
        ("RIN_INFOType", "EO_13771_DESIGNATION", 6, 6),
        ("RIN_INFOType", "RFA_SECTION_610_REVIEW", 4, 4),
        ("RIN_INFOType", "RPLAN_ENTRY", 2, 2),
        ("RIN_INFOType", "RFA_REQUIRED", 3, 3),
        ("RIN_INFOType", "SMALL_ENTITY", 6, 6),
        ("RIN_INFOType", "GOVT_LEVEL", 6, 6),
        ("RIN_INFOType", "FEDERALISM", 3, 3),
        ("RIN_INFOType", "ENERGY_AFFECTED", 3, 3),
        ("RIN_INFOType", "PRINT_PAPER", 3, 3),
        ("RIN_INFOType", "INTERNATIONAL_INTEREST", 3, 3),
        ("LEGAL_DLINE_INFOType", "DLINE_TYPE", 4, 4),
        ("LEGAL_DLINE_INFOType", "DLINE_ACTION_STAGE", 5, 5),
        ("TIMETABLEType", "TTBL_ACTION", 34, 35),
        ("RELATED_RINType", "RIN_RELATION", 5, 5),
        ("RELATED_AGENCYType", "AGENCY_RELATION", 2, 2),
    )
    total_distinct = 0
    for container_type, element_name, distinct_count, raw_count in expected_counts:
        values, raw = xsd_documented_options(xsd, element_name)
        scoped_values, scoped_raw = xsd_documented_options(xsd, element_name, container_type=container_type)
        assert (values, raw) == (scoped_values, scoped_raw)
        assert (len(values), raw) == (distinct_count, raw_count), element_name
        total_distinct += len(values)
    assert total_distinct == 110

    rfa_values, rfa_raw = xsd_documented_options(xsd, "RFA_REQUIRED")
    assert (rfa_values, rfa_raw) == (("Yes", "No", "Undetermined"), 3)
    ttbl_values, ttbl_raw = xsd_documented_options(xsd, "TTBL_ACTION")
    assert (len(ttbl_values), ttbl_raw) == (34, 35)
    assert "NPRM" in ttbl_values
    assert "Supplemental NPRM. FInal Action" in ttbl_values


def test_xsd_documented_options_refuses_prefix_drift_and_blank_options():
    xsd = (DOMAIN_DIR / "reginfo-rin-data-ver10262011.xsd").read_bytes()
    drifted_rfa = xsd.replace(
        b"Regulatory Flexibility Analysis Required. One of the following",
        b"Regulatory Flexibility Analysis. One of the following",
    )
    assert drifted_rfa != xsd
    with pytest.raises(SourceDomainError, match="prefix drifted"):
        xsd_documented_options(drifted_rfa, "RFA_REQUIRED")

    unexpected_prefix = xsd.replace(
        b'<xs:documentation>One of the following options: "Yes", "No" and "Undetermined".</xs:documentation>',
        b'<xs:documentation>Major flag. One of the following options: "Yes", "No" and "Undetermined".</xs:documentation>',
        1,
    )
    with pytest.raises(SourceDomainError, match="prefix drifted"):
        xsd_documented_options(unexpected_prefix, "MAJOR")

    with pytest.raises(SourceDomainError, match="complexType"):
        xsd_documented_options(xsd, "MAJOR", container_type="MISSINGType")

    blank_quoted = (
        b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        b'<xs:element name="MAJOR"><xs:annotation><xs:documentation>One of the following options: "Yes", "".</xs:documentation>'
        b"</xs:annotation></xs:element></xs:schema>"
    )
    with pytest.raises(SourceDomainError, match="blank option"):
        xsd_documented_options(blank_quoted, "MAJOR")

    blank_unquoted = (
        b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        b'<xs:element name="TTBL_ACTION"><xs:annotation><xs:documentation>One of the following: NPRM, , Final Rule.</xs:documentation>'
        b"</xs:annotation></xs:element></xs:schema>"
    )
    with pytest.raises(SourceDomainError, match="blank option"):
        xsd_documented_options(blank_unquoted, "TTBL_ACTION")

    unquoted_trailing = (
        b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        b'<xs:element name="MAJOR"><xs:annotation>'
        b'<xs:documentation>One of the following options: "Yes", "No", and Undetermined.</xs:documentation>'
        b"</xs:annotation></xs:element></xs:schema>"
    )
    with pytest.raises(SourceDomainError, match="unquoted option text"):
        xsd_documented_options(unquoted_trailing, "MAJOR")

    unclosed_quote = (
        b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        b'<xs:element name="MAJOR"><xs:annotation>'
        b'<xs:documentation>One of the following options: "Yes", "No", "Undetermined.</xs:documentation>'
        b"</xs:annotation></xs:element></xs:schema>"
    )
    with pytest.raises(SourceDomainError, match="unclosed quote"):
        xsd_documented_options(unclosed_quote, "MAJOR")

    # Padded expected_prefix is normalized to match the stripped documentation prefix.
    assert xsd_documented_options(
        xsd,
        "RFA_REQUIRED",
        expected_prefix="  Regulatory Flexibility Analysis Required.  ",
    ) == (("Yes", "No", "Undetermined"), 3)


def test_an_xsd_documentation_string_without_an_option_list_is_refused():
    payload = (
        b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        b'<xs:element name="MAJOR"><xs:annotation><xs:documentation>Free text.</xs:documentation>'
        b"</xs:annotation></xs:element></xs:schema>"
    )
    with pytest.raises(SourceDomainError, match="does not state an option list"):
        xsd_documented_options(payload, "MAJOR")


@pytest.mark.parametrize(
    "payload",
    [
        b'<!DOCTYPE schema [<!ENTITY x "y">]>\n<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"/>',
        (
            b'<!-- <a --><!DOCTYPE schema [<!ENTITY e "Yes">]>\n'
            b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            b'<xs:element name="MAJOR"><xs:annotation>'
            b'<xs:documentation>One of the following options: "&e;".</xs:documentation>'
            b"</xs:annotation></xs:element></xs:schema>"
        ),
        (
            b'<?pi <a ?><!DOCTYPE schema [<!ENTITY e "Yes">]>\n'
            b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            b'<xs:element name="MAJOR"><xs:annotation>'
            b'<xs:documentation>One of the following options: "&e;".</xs:documentation>'
            b"</xs:annotation></xs:element></xs:schema>"
        ),
        (
            '<?xml version="1.0" encoding="UTF-16"?>'
            '<!DOCTYPE schema [<!ENTITY e "Yes">]>'
            '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            '<xs:element name="MAJOR"><xs:annotation>'
            '<xs:documentation>One of the following options: "&e;".</xs:documentation>'
            "</xs:annotation></xs:element></xs:schema>"
        ).encode("utf-16"),
    ],
    ids=["plain-doctype", "comment-before-doctype", "pi-before-doctype", "utf16-doctype"],
)
def test_an_xsd_with_a_doctype_is_refused(payload):
    with pytest.raises(SourceDomainError, match="DOCTYPE"):
        xsd_documented_options(payload, "MAJOR")


# --- the observed snapshot's own provenance ---------------------------------


def test_the_snapshot_states_where_its_rows_came_from(snapshot):
    assert snapshot.observed_at == "2026-08-03T22:35:00Z"
    assert snapshot.producer_revision == "f1fcb8c9c8838071e9c45462799db788971baca4"
    sources = {str(one["table"]): one for one in snapshot.sources}
    assert sorted(sources) == ["dockets", "documents", "unified_agenda"]
    for table, source in sources.items():
        assert source["publisher_url"] == f"https://r2.spicy-regs.dev/{table}.parquet"
        assert str(source["bytes_digest"]).startswith("sha256:")
        assert int(source["byte_length"]) > 0
    assert sources["documents"]["row_count"] == 1_990_136
    assert sources["unified_agenda"]["row_count"] == 3_954


def test_the_snapshot_row_counts_add_up(snapshot):
    """Every row of a domain's table is either a value or a null; nothing is dropped."""

    for domain in snapshot.domains.values():
        assert sum(count for _, count in domain.value_counts) + domain.null_count == domain.row_count


def test_priority_category_is_the_one_nullable_domain(snapshot):
    """The XSD declares PRIORITY_CATEGORY minOccurs="0", so a null is documented, not drift."""

    nullable = {key for key, domain in snapshot.domains.items() if domain.null_count}
    assert nullable == {"unified-agenda-priority-category"}
    assert snapshot.domains["unified-agenda-priority-category"].null_count == 2


# --- the tool ---------------------------------------------------------------


def test_the_tool_passes_on_the_committed_inputs():
    result = subprocess.run([sys.executable, str(TOOL)], capture_output=True, text=True, cwd=ROOT, check=False)
    assert result.returncode == 0, result.stderr
    assert "6 documented domains" in result.stdout
    assert "7 findings" in result.stdout
    assert "UNRECORDED" not in result.stdout


def test_the_tool_refuses_to_write_a_snapshot_without_provenance():
    result = subprocess.run(
        [sys.executable, str(TOOL), "--observe", "--data-dir", ".", "--write-snapshot"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 2
    assert "a snapshot states its provenance" in result.stderr


def _repin(manifest_path: Path, key: str, capture_path: Path) -> None:
    """Re-pin one capture's digest and length so a mutation test reaches the parser."""

    import hashlib

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in payload["captures"]:
        if entry["key"] == key:
            body = capture_path.read_bytes()
            entry["bytes_digest"] = "sha256:" + hashlib.sha256(body).hexdigest()
            entry["byte_length"] = len(body)
    manifest_path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def test_the_snapshot_file_is_small_enough_to_read(snapshot):
    """A domain snapshot is a summary, not a copy of the table it summarizes."""

    assert (DOMAIN_DIR / OBSERVED_SNAPSHOT_FILENAME).stat().st_size < 16_384


def test_local_reobservation_preserves_values_nulls_and_file_provenance(tmp_path):
    import hashlib

    import pyarrow as pa
    import pyarrow.parquet as pq

    from scripts import check_source_domain_drift as diagnostic

    directory = tmp_path / "publisher's tables"
    directory.mkdir()
    tables = {}
    for domain in documented_domains(DOMAIN_DIR).values():
        tables.setdefault(domain.table, {})[domain.column] = [" Exact 'source' value ", None]
    for table, columns in tables.items():
        pq.write_table(pa.table(columns), directory / f"{table}.parquet")

    observed = diagnostic.observe(directory, observed_at="2026-09-11T00:00:00Z", producer_revision="a" * 40)

    assert observed.observed_at == "2026-09-11T00:00:00Z"
    assert observed.producer_revision == "a" * 40
    for domain in observed.domains.values():
        assert domain.value_counts == ((" Exact 'source' value ", 1),)
        assert domain.null_count == 1
        assert domain.row_count == 2
    for source in observed.sources:
        payload = (directory / f"{source['table']}.parquet").read_bytes()
        assert source["bytes_digest"] == "sha256:" + hashlib.sha256(payload).hexdigest()
        assert source["byte_length"] == len(payload)
        assert source["row_count"] == 2


def test_local_reobservation_closes_database_on_missing_input(tmp_path, monkeypatch):
    import duckdb

    from scripts import check_source_domain_drift as diagnostic

    connection = duckdb.connect()
    monkeypatch.setattr(diagnostic, "_connect", lambda: connection)
    with pytest.raises(SourceDomainError, match="lacks the published table"):
        diagnostic.observe(tmp_path, observed_at="2026-09-11T00:00:00Z", producer_revision="a" * 40)
    with pytest.raises(duckdb.ConnectionException, match="closed"):
        connection.execute("SELECT 1")
