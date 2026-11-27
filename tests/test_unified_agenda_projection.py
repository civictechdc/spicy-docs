"""The one Unified Agenda field-path projection: RefSpec's rules, on publisher excerpts."""

import hashlib
import json
import time
from pathlib import Path

import pytest

from spicy_docs.sources.unified_agenda import UnifiedAgendaEdition
from spicy_docs.sources.unified_agenda.projection import (
    CONTINUATION_LABEL_FAMILIES,
    MANGLED_APOSTROPHE_EDITIONS,
    UnifiedAgendaAuthorityContinuation,
    UnifiedAgendaLegalDeadline,
    UnifiedAgendaRelatedRin,
    UnifiedAgendaTimetableEntry,
    legal_authority_continuations,
    project_unified_agenda_edition,
)
from spicy_docs.sources.unified_agenda.records import UnifiedAgendaSourceError

FIXTURES = Path(__file__).parent / "fixtures" / "unified_agenda"


def project(body, stem="202510", **kwargs):
    rows = []
    scan = project_unified_agenda_edition(body, edition=UnifiedAgendaEdition(stem), on_record=rows.append, **kwargs)
    return scan, rows


def edition(*records, publication="202510"):
    return (
        "<REGINFO_RIN_DATA>"
        + "".join(
            f"<RIN_INFO><RIN>{rin}</RIN><PUBLICATION><PUBLICATION_ID>{publication}</PUBLICATION_ID></PUBLICATION>"
            f"{fields}</RIN_INFO>"
            for rin, fields in records
        )
        + "</REGINFO_RIN_DATA>"
    ).encode()


def test_retained_edition_projects_its_citation_paths_beside_the_raw_record():
    body = (FIXTURES / "reginfo-rin-data-202510.xml").read_bytes()
    scan, rows = project(body)
    assert (scan.input_sha256, scan.input_bytes) == (hashlib.sha256(body).hexdigest(), len(body))
    assert (scan.publication_id, scan.record_count, scan.repaired_bytes) == ("202510", 2, 0)
    first = rows[0]
    assert (first.rin, first.publication_id) == ("0503-AA90", "202510")
    assert first.legal_authorities == ("5 U.S.C. 301", "42 U.S.C. 2000bb et seq")
    assert first.timetable[0].date_text == "11/00/2026"  # a projected month keeps its zero day
    assert first.legal_deadlines == ()
    assert first.parent_rin is None
    assert first.child_rins == ()
    assert first.legal_authority_continuations == ()
    assert [field.element.tag for field in first.record.fields if field.element.tag == "ABSTRACT"] == ["ABSTRACT"]


def test_whitespace_runs_and_lone_non_ascii_spaces_collapse_to_one_space():
    # Verbatim values: 0694-AC24 and 1076-AD97 (200004), 0579-AA83 (199910), 1018-AS49 (199510),
    # 1545-BS24 and 1210-AC27 (202510, thin space), 1615-AC75 (202510, narrow no-break space).
    fields = (
        "<CFR_LIST><CFR>15 CFR  730, 732, 734, 736, 740,</CFR><CFR>25  CFR 70</CFR>"
        "<CFR>26 CFR §§\u20091.530A-2</CFR><CFR>29 CFR \u20092520.104b-1(c)</CFR>"
        "<CFR>\n   </CFR><CFR/></CFR_LIST>"
        "<LEGAL_AUTHORITY_LIST><LEGAL_AUTHORITY>7 USC 164  to 167</LEGAL_AUTHORITY>"
        "<LEGAL_AUTHORITY>8 U.S.C. 1185 note (sec. 7209 of\u202fPub. L. 108-458)</LEGAL_AUTHORITY>"
        "<LEGAL_AUTHORITY>\t49 USC 44701 to\n 44702 </LEGAL_AUTHORITY></LEGAL_AUTHORITY_LIST>"
        "<TIMETABLE_LIST><TIMETABLE><TTBL_ACTION>NPRM  (Reopening of Comment Period)</TTBL_ACTION>"
        "<TTBL_DATE>09/09/1993</TTBL_DATE><FR_CITATION>58 FR  47428</FR_CITATION></TIMETABLE>"
        "<TIMETABLE><TTBL_ACTION>Final Action</TTBL_ACTION><FR_CITATION> </FR_CITATION></TIMETABLE>"
        "</TIMETABLE_LIST>"
    )
    [row] = project(edition(("0694-AC24", fields)))[1]
    assert row.cfr_references == (
        "15 CFR 730, 732, 734, 736, 740,",
        "25 CFR 70",
        "26 CFR §§ 1.530A-2",
        "29 CFR 2520.104b-1(c)",
    )
    assert row.legal_authorities == (
        "7 USC 164 to 167",
        "8 U.S.C. 1185 note (sec. 7209 of Pub. L. 108-458)",
        "49 USC 44701 to 44702",
    )
    assert row.timetable == (
        UnifiedAgendaTimetableEntry("NPRM (Reopening of Comment Period)", "09/09/1993", "58 FR 47428"),
        # An absent TTBL_DATE (3,818 entries in the retained editions) and a blank citation are both None.
        UnifiedAgendaTimetableEntry("Final Action", None, None),
    )


def test_related_rins_keep_source_order_repeats_and_cut_off_values():
    # 1904-AF61 (202404) lists 1904-AF53 at the first and third positions; 1125-AB08 (202004) states
    # " 1615-NYD" with the publisher's cut-off "Related t". Neither is deduplicated or shape-checked.
    [repeated] = project((FIXTURES / "record-202404-1904-AF61.xml").read_bytes(), "202404")[1]
    assert repeated.related_rins == (
        UnifiedAgendaRelatedRin("1904-AF53", "Related to"),
        UnifiedAgendaRelatedRin("1904-AF54", "Related to"),
        UnifiedAgendaRelatedRin("1904-AF53", "Previously reported as"),
    )
    [cut_off] = project((FIXTURES / "record-202004-1125-AB08.xml").read_bytes(), "202004")[1]
    assert cut_off.related_rins == (UnifiedAgendaRelatedRin("1615-NYD", "Related t"),)
    fields = (
        "<RELATED_RIN_LIST><RELATED_RIN><RIN>0694-AC24</RIN><RIN_RELATION> Merged  with</RIN_RELATION>"
        "</RELATED_RIN><RELATED_RIN><RIN_RELATION>Related to</RIN_RELATION></RELATED_RIN><OTHER/></RELATED_RIN_LIST>"
    )
    [self_reference, absent] = project(edition(("0694-AC24", fields), ("0694-AC25", "")))[1]
    assert self_reference.related_rins == (
        UnifiedAgendaRelatedRin("0694-AC24", "Merged with"),
        UnifiedAgendaRelatedRin(None, "Related to"),
    )
    assert absent.related_rins == ()


def test_legal_deadlines_preserve_order_exact_publisher_values_and_blank_fields():
    # Verbatim fragments from retained editions:
    # - 202510 (sha256:4dc85fe08251eed1499dee5f2a2f7e3fcf4717baf468409c1f884dd68782b75f, RIN 0648-BJ52)
    # - 200310 (sha256:618f87489050e147c35e0d0a3c810dfac8280c6b631dbd0a5ce633d7031eb058, RINs 0648-AL67, 0648-AR44)
    fields_bj52 = (
        "<LEGAL_DLINE_LIST>"
        "<LEGAL_DLINE_INFO>"
        "<DLINE_TYPE>Judicial</DLINE_TYPE>"
        "<DLINE_ACTION_STAGE>NPRM</DLINE_ACTION_STAGE>"
        "<DLINE_DATE>10/06/2020</DLINE_DATE>"
        "<DLINE_DESC>Court settlement agreement.  Submission of the proposed rule to the Federal Register October 6, 2020.</DLINE_DESC>"
        "</LEGAL_DLINE_INFO>"
        "<LEGAL_DLINE_INFO>"
        "<DLINE_TYPE>Statutory</DLINE_TYPE>"
        "<DLINE_ACTION_STAGE>Final</DLINE_ACTION_STAGE>"
        "<DLINE_DATE>07/15/2025</DLINE_DATE>"
        "<DLINE_DESC>Per a stipulated settlement agreement, the final rule must be submitted to the Office of the Federal Register on or before July 15, 2025.</DLINE_DESC>"
        "</LEGAL_DLINE_INFO>"
        "</LEGAL_DLINE_LIST>"
    )
    fields_nulldate = (
        "<LEGAL_DLINE_LIST>"
        "<LEGAL_DLINE_INFO>"
        "<DLINE_TYPE>Statutory</DLINE_TYPE><DLINE_ACTION_STAGE>Final</DLINE_ACTION_STAGE>"
        "<DLINE_DATE>nulldate</DLINE_DATE>"
        "<DLINE_DESC> Final regulations to be published within 30 days of end of NPRM comment period.</DLINE_DESC>"
        "</LEGAL_DLINE_INFO>"
        "<LEGAL_DLINE_INFO>"
        "<DLINE_TYPE/><DLINE_ACTION_STAGE/><DLINE_DATE>nulldate</DLINE_DATE><DLINE_DESC/>"
        "</LEGAL_DLINE_INFO>"
        "<LEGAL_DLINE_INFO>"
        "<DLINE_TYPE>None</DLINE_TYPE><DLINE_ACTION_STAGE>None</DLINE_ACTION_STAGE>"
        "<DLINE_DATE> </DLINE_DATE><DLINE_DESC/>"
        "</LEGAL_DLINE_INFO>"
        "</LEGAL_DLINE_LIST>"
    )
    rows = project(
        edition(("0648-BJ52", fields_bj52), ("0648-AL67", fields_nulldate), ("0503-AA90", "<LEGAL_DLINE_LIST/>"))
    )[1]
    assert rows[0].legal_deadlines == (
        UnifiedAgendaLegalDeadline(
            "Judicial",
            "NPRM",
            "10/06/2020",
            "Court settlement agreement. Submission of the proposed rule to the Federal Register October 6, 2020.",
        ),
        UnifiedAgendaLegalDeadline(
            "Statutory",
            "Final",
            "07/15/2025",
            "Per a stipulated settlement agreement, the final rule must be submitted to the Office of the Federal Register on or before July 15, 2025.",
        ),
    )
    assert rows[1].legal_deadlines == (
        UnifiedAgendaLegalDeadline(
            "Statutory",
            "Final",
            "nulldate",
            "Final regulations to be published within 30 days of end of NPRM comment period.",
        ),
        UnifiedAgendaLegalDeadline(None, None, "nulldate", None),
        UnifiedAgendaLegalDeadline("None", "None", None, None),
    )
    assert rows[2].legal_deadlines == ()


def test_parent_and_child_rins_preserve_hierarchy_order_and_empty_states():
    # Verbatim hierarchy from retained 200310 edition
    # (sha256:618f87489050e147c35e0d0a3c810dfac8280c6b631dbd0a5ce633d7031eb058, RINs 0910-AA04 and 0910-AD81).
    parent_fields = (
        "<CHILD_RIN_LIST>"
        "<CHILD_RIN><RIN>0910-AD81</RIN><RULE_TITLE>Current Good Mfg. Practices; Qual. Control Proc.; Quality Factors</RULE_TITLE></CHILD_RIN>"
        "<CHILD_RIN><RIN>0910-AD80</RIN><RULE_TITLE>Infant Form Cons Comp, Micro Test &amp; Recd Retention Req</RULE_TITLE></CHILD_RIN>"
        "<CHILD_RIN><RIN>0910-AD77</RIN><RULE_TITLE>Infant Formula Quality Factors</RULE_TITLE></CHILD_RIN>"
        "</CHILD_RIN_LIST>"
    )
    child_fields = "<PARENT_RIN>0910-AA04</PARENT_RIN>"
    empty_fields = "<PARENT_RIN>   </PARENT_RIN><CHILD_RIN_LIST><CHILD_RIN><RIN/></CHILD_RIN><CHILD_RIN><RULE_TITLE>No RIN</RULE_TITLE></CHILD_RIN></CHILD_RIN_LIST>"
    padded_fields = (
        "<PARENT_RIN> 0910-AA04 </PARENT_RIN>"
        "<CHILD_RIN_LIST><CHILD_RIN><RIN> 0910-AD81 </RIN></CHILD_RIN><OTHER><RIN>ignored</RIN></OTHER></CHILD_RIN_LIST>"
        "<CHILD_RIN_LIST><CHILD_RIN><RIN>0910-AD81</RIN></CHILD_RIN></CHILD_RIN_LIST>"
    )
    rows = project(
        edition(
            ("0910-AA04", parent_fields),
            ("0910-AD81", child_fields),
            ("0910-AD80", empty_fields),
            ("0910-AD77", padded_fields),
            ("0910-ZZ00", ""),
            publication="200310",
        ),
        "200310",
    )[1]
    assert (rows[0].parent_rin, rows[0].child_rins) == (None, ("0910-AD81", "0910-AD80", "0910-AD77"))
    assert (rows[1].parent_rin, rows[1].child_rins) == ("0910-AA04", ())
    assert (rows[2].parent_rin, rows[2].child_rins) == (None, ())
    # Repeated child RINs across containers survive in source order; foreign siblings are ignored.
    assert (rows[3].parent_rin, rows[3].child_rins) == ("0910-AA04", ("0910-AD81", "0910-AD81"))
    assert (rows[4].parent_rin, rows[4].child_rins) == (None, ())


def test_every_list_is_read_and_only_its_named_items():
    fields = (
        "<CFR_LIST><CFR>40 CFR 60</CFR><NOTE>not a citation</NOTE></CFR_LIST><CFR_LIST><CFR>40 CFR 63</CFR></CFR_LIST>"
        "<LEGAL_AUTHORITY_LIST/><LEGAL_AUTHORITY_LIST><LEGAL_AUTHORITY>42 USC 7401</LEGAL_AUTHORITY>"
        "</LEGAL_AUTHORITY_LIST>"
        "<LEGAL_DLINE_LIST><LEGAL_DLINE_INFO><DLINE_TYPE>Statutory</DLINE_TYPE><DLINE_TYPE>second</DLINE_TYPE>"
        "<DLINE_DATE>01/01/2026</DLINE_DATE></LEGAL_DLINE_INFO><OTHER><DLINE_TYPE>ignored</DLINE_TYPE></OTHER>"
        "</LEGAL_DLINE_LIST><LEGAL_DLINE_LIST><LEGAL_DLINE_INFO><DLINE_TYPE>Judicial</DLINE_TYPE></LEGAL_DLINE_INFO>"
        "</LEGAL_DLINE_LIST>"
        "<TIMETABLE_LIST><TIMETABLE><TTBL_ACTION>NPRM</TTBL_ACTION><TTBL_ACTION>second</TTBL_ACTION></TIMETABLE>"
        "<OTHER><TTBL_ACTION>not an entry</TTBL_ACTION></OTHER></TIMETABLE_LIST>"
        "<TIMETABLE_LIST><TIMETABLE><TTBL_ACTION>Final Rule</TTBL_ACTION></TIMETABLE></TIMETABLE_LIST>"
    )
    [row] = project(edition(("2060-AA00", fields)))[1]
    assert row.cfr_references == ("40 CFR 60", "40 CFR 63")
    assert row.legal_authorities == ("42 USC 7401",)
    assert row.legal_deadlines == (
        UnifiedAgendaLegalDeadline("Statutory", None, "01/01/2026", None),
        UnifiedAgendaLegalDeadline("Judicial", None, None, None),
    )
    # A repeated child inside one entry is read at its first occurrence, as both prior readers did.
    assert [entry.action for entry in row.timetable] == ["NPRM", "Final Rule"]


def test_the_2004_control_byte_is_repaired_in_memory_for_its_exact_approved_bytes(monkeypatch):
    path = FIXTURES / "record-200404-1084-AA00.xml"
    body = path.read_bytes()
    from spicy_docs.sources.unified_agenda import repair

    # Reduced excerpts require an isolated test-only approval; production accepts full originals only.
    with pytest.raises(UnifiedAgendaSourceError, match="exact approved original"):
        project(body, "200404")
    monkeypatch.setitem(
        repair._REPAIRS, "200404", (hashlib.sha256(body).hexdigest(), len(body), body.index(b"\x19"), "1084-AA00")
    )
    assert MANGLED_APOSTROPHE_EDITIONS == ("200404", "200410")
    scan, [row] = project(body, "200404")
    provenance = json.loads((FIXTURES / "records-provenance.json").read_text())
    assert scan.input_sha256 == next(item for item in provenance if item["fixture"] == path.name)["fixture_sha256"]
    assert (scan.input_bytes, scan.repaired_bytes) == (len(body), 1)
    abstract = next(field for field in row.record.fields if field.element.tag == "ABSTRACT")
    assert "Department\u2019s" in abstract.text
    assert row.legal_authorities[:2] == ("30 USC 601 to 604", "30 USC 611")
    assert row.timetable[0] == UnifiedAgendaTimetableEntry("NPRM", "07/00/2004", None)
    # The served bytes are unchanged and still refused where no repair was measured.
    assert body.count(b"\x19") == 1
    relabeled = body.replace(b"<PUBLICATION_ID>200404<", b"<PUBLICATION_ID>202510<")
    with pytest.raises(UnifiedAgendaSourceError, match="malformed"):
        project(relabeled, "202510")


def test_a_second_control_byte_in_a_2004_edition_is_refused_not_guessed():
    body = (
        (FIXTURES / "record-200404-1084-AA00.xml").read_bytes().replace(b"Department\x19s", b"Department\x19s\x19", 1)
    )
    assert body.count(b"\x19") == 2
    with pytest.raises(UnifiedAgendaSourceError, match="one measured 0x19"):
        project(body, "200404")


def test_the_repair_does_not_count_against_the_served_byte_bound(monkeypatch):
    body = (FIXTURES / "record-200404-1084-AA00.xml").read_bytes()
    from spicy_docs.sources.unified_agenda import repair

    monkeypatch.setitem(
        repair._REPAIRS, "200404", (hashlib.sha256(body).hexdigest(), len(body), body.index(b"\x19"), "1084-AA00")
    )
    assert project(body, "200404", max_bytes=len(body))[0].repaired_bytes == 1
    with pytest.raises(UnifiedAgendaSourceError, match="max_bytes"):
        project(body, "200404", max_bytes=len(body) - 1)


def test_retained_continuation_is_read_whole_and_stops_at_the_paragraph_mark():
    # 1115-AE47, Spring 1997: CFR cites precede the mark; the authorities after it are one comma list that a
    # citation grammar reads whole and misreads if split first.
    _, [row] = project((FIXTURES / "record-199704-1115-AE47.xml").read_bytes(), "199704")
    assert row.legal_authorities[-1] == "..."  # the boxes say more follow
    assert row.legal_deadlines == (
        UnifiedAgendaLegalDeadline(
            "Statutory",
            "Final",
            "03/01/1997",
            "The statute requires the Attorney General to promulgate implementing regulations by March 1, 1997.",
        ),
    )
    assert row.parent_rin is None and row.child_rins == ()
    [continuation] = row.legal_authority_continuations
    assert continuation.label_family == "additional-legal-authority"
    assert continuation.marker == "Additional Legal Authorities:"
    assert continuation.text.startswith("8 USC 1186b, 1187, 1201, 1203, 1221,")
    assert continuation.text.endswith("28 USC 509, 510, 1746; 31 USC 9701; 3 CFR, 1982 Comp., p. 166; 8 CFR part 2.")
    assert "8 CFR 232" not in continuation.text
    assert continuation.label_family in CONTINUATION_LABEL_FAMILIES


def continuation_texts(text):
    return [one.text for one in legal_authority_continuations(text)]


def test_a_continuation_stops_at_each_of_its_three_boundaries():
    # The paragraph mark: 3235-AG65, Fall 1995, the whole field.
    assert legal_authority_continuations(
        "LEGAL AUTHORITY CONT: 15 USC 77(g); 15 USC 77(j); 15 USC 77 (eee); 15 USC 77(ggg); 15 USC 77(nnn); "
        "15 USC 77(sss); 15 USC 78(d); 15 USC 78(ff); 15 USC 80a-20; 15 USC 80a-23; 15 USC 80b-4; 15 USC 80b-11 "
        "^PRFA:  N"
    ) == (
        UnifiedAgendaAuthorityContinuation(
            "legal-authority-cont",
            "LEGAL AUTHORITY CONT:",
            "15 USC 77(g); 15 USC 77(j); 15 USC 77 (eee); 15 USC 77(ggg); 15 USC 77(nnn); 15 USC 77(sss); "
            "15 USC 78(d); 15 USC 78(ff); 15 USC 80a-20; 15 USC 80a-23; 15 USC 80b-4; 15 USC 80b-11",
        ),
    )
    # The blank line: 3235-AH16, Spring 1999, shortened after the first CFR citation, with another field's
    # continuation behind it.
    assert continuation_texts(
        "LEGAL AUTHORITY CONT: 15 USC 78i; 15 USC 78o; 15 USC 78q; 15 USC 78w; 15 USC 78mm \n"
        "\nCFR CITATION CONT: 17 CFR 249.617 (Revision)"
    ) == ["15 USC 78i; 15 USC 78o; 15 USC 78q; 15 USC 78w; 15 USC 78mm"]
    # Another field's label, which no retained edition needs: the same two fields joined by a semicolon.
    assert continuation_texts("LEGAL AUTHORITY CONT: 15 USC 78i; 15 USC 78mm; CFR CITATION CONT: 17 CFR 249.617") == [
        "15 USC 78i; 15 USC 78mm;"
    ]
    # A field label behind the paragraph mark does not move the stop past the mark.
    assert continuation_texts("LEGAL AUTHORITY CONT: 42 USC 1395 ^PRFA: N ^PCFR CITATIONS CONT: 8 CFR 232") == [
        "42 USC 1395"
    ]
    # "continued" in prose is not a label, because a label ends in a colon.
    assert continuation_texts("LEGAL AUTHORITY CONT: 29 USC 1027, as continued by Pub. L. 104-191") == [
        "29 USC 1027, as continued by Pub. L. 104-191"
    ]


@pytest.mark.parametrize(
    ("text", "family", "marker"),
    [
        ("LEGAL AUTHORITIES CONT: 42 USC 1395", "legal-authority-cont", "LEGAL AUTHORITIES CONT:"),
        ("Legal Authority Continue......... 42 USC 1395", "legal-authority-cont", "Legal Authority Continue........."),
        ("Legal Authority (Continued) 42 USC 1395", "legal-authority-cont", "Legal Authority (Continued)"),
        ("Additional Legal Authorities 42 USC 1395", "additional-legal-authority", "Additional Legal Authorities"),
        (
            "Additional legal authority information: 42 USC 1395",
            "additional-legal-authority",
            "Additional legal authority information:",
        ),
        (
            "Continue from #8 Legal Authority........... 42 USC 1395",
            "additional-legal-authority",
            "Continue from #8 Legal Authority...........",
        ),
    ],
)
def test_each_measured_label_spelling_names_its_family(text, family, marker):
    assert legal_authority_continuations(text) == (UnifiedAgendaAuthorityContinuation(family, marker, "42 USC 1395"),)


def test_labels_that_do_not_continue_the_authority_list_are_not_read():
    # A label may follow anything and is read from its end: 0938-AG59, Fall 1996, the whole field.
    assert legal_authority_continuations(
        "HSQ-215 ^PLegal Authority (Continued) 42 USC 1395f(b) 42 USC 1395l 42 USC 1395ww"
    ) == (
        UnifiedAgendaAuthorityContinuation(
            "legal-authority-cont", "Legal Authority (Continued)", "42 USC 1395f(b) 42 USC 1395l 42 USC 1395ww"
        ),
    )
    for text in (
        "LEGAL AUTHORITY CONT: ^PRFA: N",  # a label with nothing behind it
        "",
        "STATUTORY DEADLINE CONT: 07/01/1997",  # other fields' continuations
        "CFR CITATIONS CONT: 8 CFR 232, 233",
        "Legal Authority: PL-105-33, sec 4505",  # restating is not continuing: opening of 0938-AI52, 199804
        "8. Legal Authority: OMB Circular A-110",  # opening of 1090-AA67, 199804
        "Additional authority DOT Order 5660.1A",  # 2125-AD78: never says "legal"
    ):
        assert legal_authority_continuations(text) == (), text


def test_a_label_two_patterns_read_is_read_once_by_the_one_that_starts_first():
    # Not in the retained editions; the only overlaps possible are "Additional ..." or "Continue from ..." followed
    # by a CONT label. The later reading is skipped, and its words stay in the text.
    assert legal_authority_continuations("Additional Legal Authorities Continued: 42 USC 1395") == (
        UnifiedAgendaAuthorityContinuation(
            "additional-legal-authority", "Additional Legal Authorities", "Continued: 42 USC 1395"
        ),
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("LEGAL AUTHORITY CONT: 42 USC 1395 a" + " " * 100_000 + "b", ["42 USC 1395 a b"]),
        ("LEGAL AUTHORITY CONT: 42 USC 1395 ^Pa" + " " * 100_000 + "b", ["42 USC 1395"]),
        ("AUTHORITY" + " " * 100_000 + "(" + " " * 100_000 + "x", []),
        ("Continue from" + " " * 100_000 + "#" + " " * 100_000 + "x", []),
    ],
    ids=["letter-then-spaces", "spaces-past-the-mark", "label-spaces-paren", "continue-from-spaces"],
)
def test_long_whitespace_runs_are_searched_in_linear_time(text, expected):
    # RefSpec's patterns took 5 s on 2,000 spaces behind one letter, growing as the cube; a record may hold 4 MiB.
    started = time.perf_counter()
    assert continuation_texts(text) == expected
    assert time.perf_counter() - started < 5


def test_continuations_read_every_additional_info_with_its_whitespace_intact():
    fields = (
        "<ADDITIONAL_INFO>LEGAL AUTHORITY CONT: 42 USC\n  1395\n\nRFA: N</ADDITIONAL_INFO>"
        "<ADDITIONAL_INFO>Additional Legal Authority: 5 USC 301</ADDITIONAL_INFO>"
    )
    [row] = project(edition(("0938-AG59", fields)))[1]
    assert [(one.label_family, one.text) for one in row.legal_authority_continuations] == [
        ("legal-authority-cont", "42 USC 1395"),
        ("additional-legal-authority", "5 USC 301"),
    ]


@pytest.mark.parametrize(
    ("body", "stem", "message"),
    [
        (edition(("0503-AA90", "")), "202504", "another edition"),
        (edition(("0503-AA90", ""), ("0503-AA90", "")), "202510", "repeats a RIN"),
        (b"<REGINFO_RIN_DATA><RIN_INFO><CFR_LIST/></RIN_INFO></REGINFO_RIN_DATA>", "202510", "exactly one RIN"),
        (b"<REGINFO_RIN_DATA/>", "202510", "no RIN_INFO"),
    ],
)
def test_projection_proves_identity_as_acquisition_does(body, stem, message):
    with pytest.raises(UnifiedAgendaSourceError, match=message):
        project(body, stem)


def test_legacy_file_stem_projects_the_edition_its_records_state():
    scan, [row] = project(edition(("0503-AA90", ""), publication="201210"), "2012")
    assert scan.publication_id == row.publication_id == "201210"


def test_invalid_arguments_and_callback_failures_refuse():
    body = edition(("0503-AA90", ""))
    with pytest.raises(UnifiedAgendaSourceError, match="UnifiedAgendaEdition"):
        project_unified_agenda_edition(body, edition="202510", on_record=list.append)
    with pytest.raises(UnifiedAgendaSourceError, match="callable"):
        project_unified_agenda_edition(body, edition=UnifiedAgendaEdition("202510"), on_record=None)
    with pytest.raises(UnifiedAgendaSourceError, match="max_bytes"):
        project(body.decode())
    failure = RuntimeError("receiver refused")

    def refuse(_row):
        raise failure

    with pytest.raises(RuntimeError) as raised:
        project_unified_agenda_edition(body, edition=UnifiedAgendaEdition("202510"), on_record=refuse)
    assert raised.value is failure
