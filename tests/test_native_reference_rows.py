"""Native U.S. Code and eCFR observations shaped and read through their table contracts, held to the published rows."""

import hashlib
import io
import itertools
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from spicy_docs.interpretation.native_legal_references import (
    interpret_native_reference,
    interpret_native_references,
)
from spicy_docs.schemas import TABLE_CONTRACTS, TableContractError
from spicy_docs.schemas.native_reference_rows import (
    NATIVE_LEGAL_REFERENCE_READS,
    NATIVE_LEGAL_REFERENCE_RULE,
    NATIVE_LEGAL_REFERENCES,
    native_reference_scope_id,
    shape_ecfr_note,
    shape_native_reference_read,
    shape_uscode_reference,
    shape_uscode_source_credit,
)
from spicy_docs.schemas.tables import json_column
from spicy_docs.sources.cfr.authority import scan_ecfr_authority_notes
from spicy_docs.sources.uscode.references import scan_uscode_references

FIXTURES = Path(__file__).parent / "fixtures"
#: The columns the reading fills after shaping: what it read, the targets it found, and the rule it ran under.
READING_COLUMNS = ("interpretation_status", "target_candidates_json", "rule_version")
#: The character-offset columns appended under ``native-legal-reference/004`` beside positional XPath.
SPAN_COLUMNS = (
    "text_rendition",
    "text_offset_unit",
    "text_rendition_sha256",
    "text_span_start",
    "text_span_end",
    "span_text",
)
READ_SPAN_COLUMNS = ("text_rendition", "text_offset_unit", "text_rendition_sha256")


def no_target_tables(candidates: list[dict[str, object]], texts: dict[tuple[str, str], str]) -> list[dict[str, object]]:
    """A stub lookup for a fixture with no target tables: every candidate unchanged, marked as never looked up."""
    return [
        {**candidate, "target_status": "not_checked", "reason": "no_target_tables_in_fixture"}
        for candidate in candidates
    ]


def _published() -> dict[str, list[dict[str, Any]]]:
    return json.loads((FIXTURES / "native_legal_references/published-rows.json").read_text(encoding="utf-8"))


def _sha256(body: bytes) -> str:
    return "sha256:" + hashlib.sha256(body).hexdigest()


def test_native_uscode_occurrences_and_source_credit_keep_fragment_uncertainty() -> None:
    path = FIXTURES / "uscode/title-05-s423.xml"
    body = path.read_bytes()
    refs, credits = [], []
    scan = scan_uscode_references(body, on_reference=refs.append, on_source_credit=credits.append)
    assert (scan.references, scan.source_credits) == (30, 1)
    context = {
        "source_record_key": "/us/usc/t5/s423",
        "input_sha256": _sha256(body),
        "source_locator": "retained:title-05-s423.xml",
    }
    rows = [shape_uscode_reference(r, occurrence_index=i, **context) for i, r in enumerate(refs)]
    assert len(rows) == 30
    assert all(r["edition"] is None for r in rows)
    assert "/us/usc/t5/s401" in {r["href"] for r in rows}
    assert len({r["source_path"] for r in rows}) == 30
    for raw, row in zip(refs, rows, strict=True):
        assert json.loads(row["attributes_json"]) == raw.element.attributes
        assert len(json.loads(row["ancestors_json"])) == len(raw.ancestors)
    credit = shape_uscode_source_credit(credits[0], occurrence_index=0, **context)
    assert "117–286" in credit["text"] and "136 Stat. 4255" in credit["text"]
    assert credit["observation_kind"] == "source_credit"
    # The scope is the input's family, record key and stated edition, none of which the fragment states for itself.
    expected_scope = _sha256(b'["uscode","/us/usc/t5/s423",null]')
    assert {row["scope_id"] for row in [*rows, credit]} == {expected_scope}
    assert {row["source_family"] for row in [*rows, credit]} == {"uscode"}


def test_ecfr_authority_and_source_notes_keep_distinct_roles_and_complete_text() -> None:
    body = (FIXTURES / "cfr/ecfr-authority-title1-part18.xml").read_bytes()
    auth, source = [], []
    scan = scan_ecfr_authority_notes(body, on_authority=auth.append, on_source=source.append)
    context = {
        "source_record_key": "retained:part18-fragment",
        "input_sha256": "sha256:" + scan.input_sha256,
        "source_locator": "retained:ecfr-authority-title1-part18.xml",
    }
    a = shape_ecfr_note(auth[0], occurrence_index=0, **context)
    s = shape_ecfr_note(source[0], occurrence_index=1, **context)
    assert (a["observation_kind"], s["observation_kind"]) == ("authority", "source_note")
    assert a["cfr_title"] is a["edition"] is None  # the filename is not source metadata
    assert a["cfr_part"] == "18"
    assert "44 U.S.C. 1506" in a["text"] and "E.O. 10530" in a["text"]
    assert "37 FR 23609" in s["text"]
    assert a["text"] == "".join(json.loads(a["text_runs_json"]))
    assert a["source_path"] != s["source_path"]
    assert a["source_family"] == s["source_family"] == "ecfr"


def test_unknown_empty_and_absent_hrefs_are_preserved() -> None:
    # Synthetic controls, not newly qualified publisher shapes.
    body = b'<section><ref href="opaque:unknown#fragment"/><ref href=""/><ref/></section>'
    refs = []
    scan_uscode_references(body, on_reference=refs.append)
    rows = [
        shape_uscode_reference(
            r,
            source_record_key="synthetic",
            input_sha256=_sha256(body),
            source_locator="synthetic:test",
            occurrence_index=i,
        )
        for i, r in enumerate(refs)
    ]
    assert [r["href"] for r in rows] == ["opaque:unknown#fragment", "", None]


def _usc01() -> bytes:
    with zipfile.ZipFile(io.BytesIO((FIXTURES / "uscode/xml_usc01@119-103.zip").read_bytes())) as archive:
        return archive.read("usc01.xml")


#: The context the host's manifest stated for the U.S. Code input it published, written here.
_USC01_CONTEXT: dict[str, Any] = {
    "source_record_key": "/us/usc/t1",
    "edition": "119-103",
    "source_locator": "https://uscode.house.gov/download/releasepoints/us/pl/119/103/xml_usc01@119-103.zip",
}


def _usc01_rows() -> list[dict[str, str | None]]:
    """Every observation of the U.S. Code Title 1 release point the host published, shaped in the host's order.

    One ordinal per input over both kinds, in the order the scanner reports them: the host's callback counter.
    """
    body = _usc01()
    context = {**_USC01_CONTEXT, "input_sha256": _sha256(body)}
    rows: list[dict[str, str | None]] = []
    scan_uscode_references(
        body,
        on_reference=lambda o: rows.append(shape_uscode_reference(o, occurrence_index=len(rows), **context)),
        on_source_credit=lambda o: rows.append(shape_uscode_source_credit(o, occurrence_index=len(rows), **context)),
    )
    return rows


#: The rule the fixture's rows were published under, when spicy-regs read them. Re-read, every row of both tables names
#: ``NATIVE_LEGAL_REFERENCE_RULE``, ``/003`` (``docs/decisions.md``).
_PUBLISHED_RULE = "native-legal-reference/002"

#: The citation rules that moved after the fixture's rows were published, from the version they name to the one a
#: re-read names: 0.51.0 took ``usc_section`` and ``cfr_section`` from 003 to 004. A text candidate carries its own
#: rule's version, so re-read it names 004 and is otherwise the published candidate; over all 881 live rows that is 51
#: candidates in 31 eCFR notes, and no other candidate field moved (``docs/decisions.md``).
_MOVED_CITATION_RULES = {"usc_section": ("003", "005"), "cfr_section": ("003", "004")}


def _as_read_now(candidate: dict[str, Any]) -> dict[str, Any]:
    """A published candidate as the current citation rules name it: only a moved rule's version differs."""
    moved = _MOVED_CITATION_RULES.get(candidate.get("derivation_rule") or "")
    if moved is None or candidate.get("derivation_version") != moved[0]:
        return candidate
    return {**candidate, "derivation_version": moved[1]}


def test_the_moved_citation_rules_are_the_current_ones() -> None:
    """The statement above names the rules as they stand; a later version of either must restate it."""
    from spicy_docs.interpretation.citations import CITATION_RULES_BY_NAME

    assert {name: CITATION_RULES_BY_NAME[name].version for name in _MOVED_CITATION_RULES} == {
        name: moved[1] for name, moved in _MOVED_CITATION_RULES.items()
    }


def _replayed_lookup(published: list[dict[str, str | None]]):
    """A lookup that answers each candidate with the outcome the host published for it, after checking that the
    candidate is the published one on every field the reading writes, a moved citation rule's version aside.

    It cannot check the lookup's own fields, which come from the published rows; the reading's fields, their order and
    count, and the spelling of the column are what it holds.
    """
    outcomes = {
        outcome["occurrence_key"]: outcome
        for row in published
        for outcome in json.loads(row["target_candidates_json"] or "[]")
    }

    def lookup(candidates, texts):
        answered = []
        for candidate in candidates:
            outcome = _as_read_now(outcomes[candidate["occurrence_key"]])
            assert {field: outcome[field] for field in candidate} == candidate
            if "text_sha256" in candidate:
                assert texts[(candidate["document_kind"], candidate["document_key"])] == candidate["text_sha256"]
            answered.append(outcome)
        return answered

    return lookup


def test_the_shaped_and_read_us_code_rows_are_the_published_rows() -> None:
    """The published rows came from the archive's own ``usc01.xml``: shaping and the reading reproduce every column.

    A shaped row holds the reading's three columns NULL and every other column as published. Completed, it is the
    published row on all of them but two: ``rule_version`` names ``/003``, and ``target_candidates_json`` is spelled
    by ``json_column``, which re-spells only source credit 94's, whose ``Pub. L. 104–199`` the host wrote with a literal
    en dash.
    """
    shaped = {row["occurrence_index"]: row for row in _usc01_rows()}
    published = [row for row in _published()["native_legal_references"] if row["source_family"] == "uscode"]
    assert len(published) == 8
    mine = [shaped[row["occurrence_index"]] for row in published]
    for row, shaped_row in zip(published, mine, strict=True):
        assert list(shaped_row)[: len(row)] == list(row)
        assert list(shaped_row)[len(row) :] == list(SPAN_COLUMNS)
        assert {c: shaped_row[c] for c in row if c not in READING_COLUMNS} == {
            c: row[c] for c in row if c not in READING_COLUMNS
        }
        assert [shaped_row[c] for c in READING_COLUMNS] == [None, None, None]
        assert [shaped_row[c] for c in SPAN_COLUMNS] == [None] * len(SPAN_COLUMNS)
    completed = interpret_native_references(mine, resolve=_replayed_lookup(published))
    respelled = []
    moved = ("target_candidates_json", "rule_version")
    for row, done in zip(published, completed, strict=True):
        assert {c: done[c] for c in row if c not in moved} == {c: row[c] for c in row if c not in moved}
        assert (row["rule_version"], done["rule_version"]) == (_PUBLISHED_RULE, NATIVE_LEGAL_REFERENCE_RULE)
        read_now = [_as_read_now(candidate) for candidate in json.loads(row["target_candidates_json"] or "")]
        assert done["target_candidates_json"] == json_column(read_now)
        if done["target_candidates_json"] != row["target_candidates_json"]:
            respelled.append(row["occurrence_index"])
    assert respelled == ["94"]


def test_the_reading_reproduces_each_published_rows_reading() -> None:
    """Every published row, eCFR notes included, read again from its own observation columns.

    Each candidate is the published one but for a moved citation rule's version, which moves on eCFR note 0 alone.
    """
    published = _published()["native_legal_references"]
    stripped = [{**row, **dict.fromkeys(READING_COLUMNS), **dict.fromkeys(SPAN_COLUMNS)} for row in published]
    completed = interpret_native_references(stripped, resolve=_replayed_lookup(published))
    moved = []
    for row, done in zip(published, completed, strict=True):
        assert done["interpretation_status"] == row["interpretation_status"]
        assert (row["rule_version"], done["rule_version"]) == (_PUBLISHED_RULE, NATIVE_LEGAL_REFERENCE_RULE)
        candidates = json.loads(row["target_candidates_json"] or "")
        assert json.loads(done["target_candidates_json"] or "") == [_as_read_now(c) for c in candidates]
        moved += [(row["source_family"], row["occurrence_index"]) for c in candidates if _as_read_now(c) != c]
    assert moved == [("ecfr", "0")]
    assert {row["interpretation_status"] for row in completed} == {
        "unsupported_href",
        "native_statute_href",
        "native_section_href",
        "native_public_law_href",
        "partial_text_findings",
    }


def _reading(**row: str | None):
    base = dict.fromkeys(NATIVE_LEGAL_REFERENCES.columns)
    base.update(scope_id="sha256:" + "0" * 64, occurrence_index="7", source_family="uscode", source_record_key="r")
    base.update(row)
    return interpret_native_reference(base)


@pytest.mark.parametrize(
    ("tag", "href", "expected"),
    [
        ("{http://xml.house.gov/schemas/uslm/1.0}ref", "/us/usc/t26/s1400Z–1", ("usc_section", "26-1400z-1")),
        ("ref", "/us/usc/t5a/s2", ("usc_section", "5A-2")),
        ("{http://www.w3.org/1999/xhtml}a", "/us/stat/61/633", ("statutes_at_large", "61-633")),
        ("ref", "/us/pl/57/1", ("public_law", "57-public-1")),
        ("ref", "/us/pl/56/1", None),
        ("ref", "/us/usc/t1/s1/a", None),
        ("ref", "/us/usc/t1/s1#note", None),
        ("ref", "/us/act/1947-07-30/ch388/s1", None),
        ("{urn:unknown}ref", "/us/usc/t1/s1", None),
        ("ref", None, None),
    ],
)
def test_an_href_is_typed_only_in_its_exact_native_shapes(tag: str, href: str | None, expected) -> None:
    reading = _reading(observation_kind="native_reference", element_tag=tag, href=href)
    if expected is None:
        assert (reading.status, reading.candidates) == ("unsupported_href", ())
        return
    (candidate,) = reading.candidates
    assert (candidate["cite_kind"], candidate["target_key"]) == expected
    assert candidate["occurrence_key"] == "sha256:" + "0" * 64 + ":7:href"
    assert candidate["derivation_rule"] == "native-legal-exact-href/002"


def test_a_note_is_read_for_its_citations_and_a_part_stays_a_part() -> None:
    reading = _reading(observation_kind="authority", text="5 U.S.C. 301; 1 CFR part 18; 19 FR 2709.")
    assert reading.status == "partial_text_findings"
    kinds = [(c["cite_kind"], c["target_key"]) for c in reading.candidates]
    assert ("usc_section", "5-301") in kinds and ("federal_register_cite", "19-2709") in kinds
    assert ("cfr_part", "1-18") in kinds and not [k for k in kinds if k == ("cfr_section", "1-18")]
    assert [c["occurrence_key"] for c in reading.candidates] == [
        f"{'sha256:' + '0' * 64}:7:{i}" for i in range(len(kinds))
    ]
    assert {c["text_sha256"] for c in reading.candidates} == {_sha256(b"5 U.S.C. 301; 1 CFR part 18; 19 FR 2709.")}
    assert _reading(observation_kind="source_note", text="Unrelated prose.").status == "no_qualified_text_findings"


def _looked_up_rows() -> list[dict[str, Any]]:
    """Three href rows with one candidate each and a source credit with several, from the published archive."""
    rows = _usc01_rows()
    single = [row for row in rows if len(interpret_native_reference(row).candidates) == 1][:3]
    several = next(row for row in rows if len(interpret_native_reference(row).candidates) > 1)
    return [*single, several]


def _sort_in_place(candidates, texts):
    candidates.sort(key=lambda candidate: candidate["occurrence_key"], reverse=True)
    return candidates


def _pop_in_place(candidates, texts):
    candidates.pop(0)
    return candidates


def _rekey_in_place(candidates, texts):
    for candidate in candidates:
        candidate["occurrence_key"] = "x"
    return candidates


@pytest.mark.parametrize(
    "lookup",
    [
        _sort_in_place,
        _pop_in_place,
        _rekey_in_place,
        lambda candidates, texts: [{**c, "target_key": "WRONG"} for c in candidates],
        lambda candidates, texts: [{**c, "document_key": "WRONG"} for c in candidates],
        lambda candidates, texts: [{k: v for k, v in c.items() if k != "matched_text"} for c in candidates],
        lambda candidates, texts: [dict(c) for c in reversed(candidates)],
        lambda candidates, texts: [dict(c) for c in candidates][:-1],
        lambda candidates, texts: [{**c, "target_resolved": 1} if "target_resolved" in c else c for c in candidates],
        lambda candidates, texts: [
            {**c, "span_start": float(c["span_start"])} if "span_start" in c else c for c in candidates
        ],
        lambda candidates, texts: itertools.cycle(candidates),
        lambda candidates, texts: [*candidates, dict(candidates[0])],
    ],
    ids=[
        "sort-in-place",
        "pop-in-place",
        "rekey-in-place",
        "new-target-key",
        "new-document-key",
        "drop-a-field",
        "reversed-copy",
        "one-short",
        "true-as-1",
        "int-as-float",
        "endless",
        "one-extra",
    ],
)
def test_a_lookup_that_moves_loses_or_rewrites_a_candidate_refuses(lookup) -> None:
    """A lookup gets copies, so mutating them in place changes nothing it is checked against, and every outcome must
    keep its candidate's fields, type included: which candidate it is, and which row it lands in, are never the
    lookup's to choose. At most one outcome past the candidates is read, so an endless lookup refuses."""
    rows = _looked_up_rows()
    readings = [interpret_native_reference(row) for row in rows]
    with pytest.raises(TableContractError, match="one outcome per candidate"):
        interpret_native_references(rows, resolve=lookup)
    assert [interpret_native_reference(row) for row in rows] == readings
    control = interpret_native_references(rows, resolve=lambda candidates, texts: [dict(c) for c in candidates])
    assert [json.loads(row["target_candidates_json"] or "") for row in control] == [
        list(reading.candidates) for reading in readings
    ]


def test_the_lookup_is_required_so_every_row_carries_its_outcome() -> None:
    import inspect

    parameter = inspect.signature(interpret_native_references).parameters["resolve"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY and parameter.default is inspect.Parameter.empty


def test_two_rows_naming_one_observation_refuse_before_the_lookup() -> None:
    """Their identities differ in input_sha256 alone, so both are keyable, but their candidates would share keys."""
    (row,) = _looked_up_rows()[:1]
    twin = {**row, "input_sha256": "sha256:" + "1" * 64}
    asked = []
    with pytest.raises(TableContractError, match="two rows name observation"):
        interpret_native_references([row, twin], resolve=lambda candidates, texts: asked.append(1) or candidates)
    assert asked == []


def test_each_note_is_hashed_once_and_its_digest_reused(monkeypatch: pytest.MonkeyPatch) -> None:
    from spicy_docs.interpretation import native_legal_references as reading

    rows = _looked_up_rows()
    hashed: list[str] = []

    def counted(value):
        hashed.append(value)
        return json_column(value)  # any stable spelling; only the count matters here

    monkeypatch.setattr(reading, "digest", counted)
    texts_seen: list[dict] = []
    interpret_native_references(rows, resolve=lambda candidates, texts: texts_seen.append(texts) or candidates)
    notes = [row["text"] for row in rows if row["observation_kind"] != "native_reference"]
    assert hashed == notes and len(notes) == 1
    assert list(texts_seen[0].values()) == [json_column(notes[0])]


def test_every_rule_version_is_the_rule_constant_its_descriptions_name() -> None:
    for contract in (NATIVE_LEGAL_REFERENCES, NATIVE_LEGAL_REFERENCE_READS):
        sentence = contract.descriptions["rule_version"]
        assert f"`{NATIVE_LEGAL_REFERENCE_RULE}`" in sentence and "`NATIVE_LEGAL_REFERENCE_RULE`" in sentence
    rows = interpret_native_references(_looked_up_rows(), resolve=no_target_tables)
    assert {row["rule_version"] for row in rows} == {NATIVE_LEGAL_REFERENCE_RULE}
    # The published rows predate the move; the rule moved because their values do.
    published = _published()
    assert {row["rule_version"] for table in published.values() for row in table} == {_PUBLISHED_RULE}
    assert NATIVE_LEGAL_REFERENCE_RULE == "native-legal-reference/004"


def test_the_read_rows_are_the_published_read_rows() -> None:
    """The U.S. Code read from the archive's own bytes and count; the eCFR read from its published values. Each is the
    published row under the current rule, with the appended /004 rendition columns NULL when no text map is passed."""
    body = _usc01()
    published = {row["source_family"]: row for row in _published()["native_legal_reference_reads"]}
    manifest = published["uscode"]["manifest_sha256"]
    usc = shape_native_reference_read(
        source_family="uscode",
        input_sha256=_sha256(body),
        source_bytes=len(body),
        occurrence_count=len(_usc01_rows()),
        manifest_sha256=manifest,
        **_USC01_CONTEXT,
    )
    republished = {
        family: {**row, "rule_version": NATIVE_LEGAL_REFERENCE_RULE, **dict.fromkeys(READ_SPAN_COLUMNS)}
        for family, row in published.items()
    }
    assert {row["rule_version"] for row in published.values()} == {_PUBLISHED_RULE}
    assert list(usc.items()) == list(republished["uscode"].items())
    ecfr = published["ecfr"]
    stated = ("source_family", "source_record_key", "edition", "input_sha256", "source_locator", "manifest_sha256")
    counts = {"source_bytes": int(ecfr["source_bytes"] or ""), "occurrence_count": int(ecfr["occurrence_count"] or "")}
    ecfr_read = shape_native_reference_read(**{c: ecfr[c] for c in stated}, **counts)
    assert list(ecfr_read.items()) == list(republished["ecfr"].items())


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        ({"source_family": "cfr"}, "no native reference scanner"),
        ({"manifest_sha256": "0" * 64}, "manifest_sha256 must be spelled"),
        ({"source_bytes": -1}, "source_bytes must be a nonnegative integer"),
        ({"occurrence_count": "3"}, "occurrence_count must be a nonnegative integer"),
        ({"input_sha256": "sha256:" + "0" * 63}, "input_sha256 must be spelled"),
        ({"edition": ""}, "non-empty string or None"),
    ],
)
def test_the_read_shaper_refuses_what_would_publish_a_wrong_read(change: dict, refusal: str) -> None:
    good: dict[str, Any] = {
        "source_family": "ecfr",
        "source_record_key": "ecfr/title/1",
        "edition": None,
        "input_sha256": "sha256:" + "0" * 64,
        "source_locator": "synthetic:test",
        "source_bytes": 10,
        "occurrence_count": 0,
        "manifest_sha256": "sha256:" + "1" * 64,
    }
    assert shape_native_reference_read(**good)["unsupported_shapes_json"] == '["PARAUTH","SECAUTH"]'
    with pytest.raises(TableContractError, match=refusal):
        shape_native_reference_read(**{**good, **change})


def test_every_shaped_row_spells_its_member_key_reversibly() -> None:
    rows = _usc01_rows()
    keys = [NATIVE_LEGAL_REFERENCES.spelled_key(row) for row in rows]
    assert len(set(keys)) == len(rows)
    for row, key in zip(rows, keys, strict=True):
        assert tuple(key.split("@")) == (row["scope_id"], row["input_sha256"], row["occurrence_index"])


def test_the_scope_id_is_the_spelling_the_host_published() -> None:
    published = _published()
    for table in ("native_legal_references", "native_legal_reference_reads"):
        for row in published[table]:
            scope = native_reference_scope_id(row["source_family"], row["source_record_key"], row["edition"])
            assert scope == row["scope_id"]
    # Every published observation's scope is a published read's: the reference the contract declares holds here.
    reads = {row["scope_id"] for row in published["native_legal_reference_reads"]}
    assert {row["scope_id"] for row in published["native_legal_references"]} == reads
    assert [(r.child_columns, r.parent_table, r.parent_columns) for r in NATIVE_LEGAL_REFERENCES.references] == [
        (("scope_id",), "native_legal_reference_reads", ("scope_id",))
    ]
    # The preimage keeps a non-ASCII character literal, as the host minted it; json_column would escape it.
    assert native_reference_scope_id("uscode", "/us/usc/t1/§1", None) == _sha256(
        '["uscode","/us/usc/t1/§1",null]'.encode()
    )


def _one_reference():
    refs = []
    scan_uscode_references(b'<section><ref href="/us/usc/t1/s1"/></section>', on_reference=refs.append)
    return refs[0]


_GOOD: dict[str, Any] = {
    "source_record_key": "synthetic",
    "input_sha256": "sha256:" + "0" * 64,
    "source_locator": "synthetic:test",
    "occurrence_index": 0,
    "edition": None,
}


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        ({"source_record_key": ""}, "record key and locator"),
        ({"source_locator": ""}, "record key and locator"),
        ({"input_sha256": "0" * 64}, "sha256:"),
        ({"input_sha256": "sha256:" + "A" * 64}, "sha256:"),
        ({"input_sha256": "sha256:" + "0" * 63}, "sha256:"),
        ({"input_sha256": None}, "sha256:"),
        ({"occurrence_index": -1}, "nonnegative integer"),
        ({"occurrence_index": True}, "nonnegative integer"),
        ({"occurrence_index": "0"}, "nonnegative integer"),
        ({"edition": ""}, "non-empty string or None"),
    ],
)
def test_the_shapers_refuse_what_would_publish_a_wrong_scope_or_key(change: dict, refusal: str) -> None:
    reference = _one_reference()
    assert shape_uscode_reference(reference, **_GOOD)["href"] == "/us/usc/t1/s1"
    with pytest.raises(TableContractError, match=refusal):
        shape_uscode_reference(reference, **{**_GOOD, **change})


def test_an_ecfr_heading_is_not_a_note() -> None:
    headings = []
    scan_ecfr_authority_notes(
        (FIXTURES / "cfr/ecfr-authority-title1-part18.xml").read_bytes(), on_heading=headings.append
    )
    with pytest.raises(TableContractError, match="AUTH and SOURCE"):
        shape_ecfr_note(headings[0], **_GOOD)


def test_an_ecfr_note_refuses_an_empty_title_as_it_refuses_an_empty_edition() -> None:
    notes = []
    scan_ecfr_authority_notes(
        (FIXTURES / "cfr/ecfr-authority-title1-part18.xml").read_bytes(), on_authority=notes.append
    )
    assert shape_ecfr_note(notes[0], **_GOOD, title="1")["cfr_title"] == "1"
    assert shape_ecfr_note(notes[0], **_GOOD)["cfr_title"] is None
    with pytest.raises(TableContractError, match="title must be a non-empty string or None"):
        shape_ecfr_note(notes[0], **_GOOD, title="")


@pytest.mark.parametrize(
    ("column", "value", "refusal"),
    [
        ("scope_id", None, "is null"),
        ("input_sha256", "", "empty identity component"),
        ("occurrence_index", "0@1", "holding '@'"),
        ("scope_id", "sha256:a@b", "holding '@'"),
    ],
)
def test_the_observation_key_refuses_a_component_it_cannot_spell(column: str, value: str | None, refusal: str) -> None:
    row = dict(_published()["native_legal_references"][0])
    assert NATIVE_LEGAL_REFERENCES.spelled_key(row).count("@") == 2
    row[column] = value
    with pytest.raises(TableContractError, match=refusal):
        NATIVE_LEGAL_REFERENCES.spelled_key(row)


@pytest.mark.parametrize(("value", "refusal"), [(None, "is null"), ("", "empty identity value")])
def test_the_read_key_refuses_a_scope_it_cannot_spell(value: str | None, refusal: str) -> None:
    row = dict(_published()["native_legal_reference_reads"][0])
    assert NATIVE_LEGAL_REFERENCE_READS.spelled_key(row) == row["scope_id"]
    row["scope_id"] = value
    with pytest.raises(TableContractError, match=refusal):
        NATIVE_LEGAL_REFERENCE_READS.spelled_key(row)


def test_both_contracts_are_registered_under_their_published_names() -> None:
    assert TABLE_CONTRACTS["native_legal_references"] is NATIVE_LEGAL_REFERENCES
    assert TABLE_CONTRACTS["native_legal_reference_reads"] is NATIVE_LEGAL_REFERENCE_READS


def test_legislative_namespace_and_dtd_reference_typing_preserves_old_families():
    from spicy_docs.schemas.native_reference_rows import shape_legislative_reference
    from spicy_docs.sources.congress.native_references import scan_bill_references

    observations = []
    scan_bill_references(
        b'<bill xmlns:g="http://schemas.gpo.gov/xml/uslm"><g:ref href="/us/usc/t5/s1"/>'
        b'<external-xref legal-doc="usc" parsable-cite="usc/10/2802"/></bill>',
        on_reference=observations.append,
    )
    context = {
        "source_family": "bill",
        "source_record_key": "BILLS-119hr1ih",
        "edition": "ih",
        "input_sha256": "sha256:" + "a" * 64,
        "source_locator": "synthetic:control",
    }
    shaped = [shape_legislative_reference(o, occurrence_index=i, **context) for i, o in enumerate(observations)]
    assert interpret_native_reference(shaped[0]).candidates[0]["target_key"] == "5-1"
    assert interpret_native_reference(shaped[1]).candidates[0]["target_key"] == "10-2802"
    assert interpret_native_reference(shaped[1]).candidates[0]["matched_text"] == "usc/10/2802"
    assert shaped[1]["href"] is None
    assert interpret_native_reference({**shaped[0], "source_family": "uscode"}).status == "unsupported_href"
    for attributes in [
        {"legal-doc": "usc", "parsable-cite": "usc/10/2802/a"},
        {"legal-doc": "usc", "parsable-cite": "usc/10/2802-2803"},
        {"legal-doc": "cfr", "parsable-cite": "usc/10/2802"},
        {"parsable-cite": "usc/10/2802"},
    ]:
        assert (
            interpret_native_reference({**shaped[1], "attributes_json": json.dumps(attributes)}).status
            == "unsupported_href"
        )
    assert (
        interpret_native_reference({**shaped[1], "element_tag": "{urn:unknown}external-xref"}).status
        == "unsupported_href"
    )


def test_character_offset_spans_slice_exact_rendition_for_uscode_ecfr_and_statute() -> None:
    from spicy_docs.reading.xml_text import ECFR_RENDITION, TEXT_OFFSET_UNIT, USLM_RENDITION, read_xml_text_index

    # 1. U.S. Code fixture: repeated identical refs and source credit keep exact distinct spans beside source_path.
    usc_body = (FIXTURES / "uscode/title-05-s423.xml").read_bytes()
    usc_index = read_xml_text_index(usc_body, source_family="uscode")
    usc_sha = _sha256(usc_body)
    usc_rows: list[dict[str, str | None]] = []
    scan_uscode_references(
        usc_body,
        on_reference=lambda o: usc_rows.append(
            shape_uscode_reference(
                o,
                source_record_key="/us/usc/t5/s423",
                input_sha256=usc_sha,
                occurrence_index=len(usc_rows),
                source_locator="retained:title-05-s423.xml",
                text_span=usc_index.span_for_xpath(o.element.source_xpath),
            )
        ),
        on_source_credit=lambda o: usc_rows.append(
            shape_uscode_source_credit(
                o,
                source_record_key="/us/usc/t5/s423",
                input_sha256=usc_sha,
                occurrence_index=len(usc_rows),
                source_locator="retained:title-05-s423.xml",
                text_span=usc_index.span_for_xpath(o.element.source_xpath),
            )
        ),
    )
    completed_usc = interpret_native_references(
        usc_rows,
        resolve=no_target_tables,
        text_indexes={(usc_rows[0]["scope_id"] or "", usc_sha): usc_index},
    )
    repeated = [r for r in completed_usc if r["span_text"] == "section 415(a) of this title"]
    assert len(repeated) == 2
    assert repeated[0]["source_path"] != repeated[1]["source_path"]
    assert int(repeated[0]["text_span_end"] or "0") < int(repeated[1]["text_span_start"] or "0")
    for r in completed_usc:
        assert r["text_rendition"] == USLM_RENDITION and r["text_offset_unit"] == TEXT_OFFSET_UNIT
        assert r["text_rendition_sha256"] == usc_index.rendition_sha256
        s, e = int(r["text_span_start"] or "0"), int(r["text_span_end"] or "0")
        assert usc_index.text[s:e] == r["span_text"]
        for cand in json.loads(r["target_candidates_json"] or "[]"):
            cs, ce = cand["rendition_span_start"], cand["rendition_span_end"]
            expected = r["span_text"] if r["observation_kind"] == "native_reference" else cand["matched_text"]
            assert usc_index.text[cs:ce] == expected

    # 2. eCFR fixture: multi-block <AUTH><HED>+<PSPACE> maps each note citation past the inserted \n\n accurately.
    ecfr_body = (FIXTURES / "cfr/ecfr-authority-title1-part18.xml").read_bytes()
    ecfr_index = read_xml_text_index(ecfr_body, source_family="ecfr")
    ecfr_sha = _sha256(ecfr_body)
    ecfr_rows: list[dict[str, str | None]] = []
    scan_ecfr_authority_notes(
        ecfr_body,
        on_authority=lambda o: ecfr_rows.append(
            shape_ecfr_note(
                o,
                source_record_key="retained:part18",
                input_sha256=ecfr_sha,
                occurrence_index=len(ecfr_rows),
                source_locator="retained:ecfr-authority-title1-part18.xml",
                text_span=ecfr_index.span_for_xpath(o.element.source_xpath),
            )
        ),
        on_source=lambda o: ecfr_rows.append(
            shape_ecfr_note(
                o,
                source_record_key="retained:part18",
                input_sha256=ecfr_sha,
                occurrence_index=len(ecfr_rows),
                source_locator="retained:ecfr-authority-title1-part18.xml",
                text_span=ecfr_index.span_for_xpath(o.element.source_xpath),
            )
        ),
    )
    completed_ecfr = interpret_native_references(
        ecfr_rows,
        resolve=no_target_tables,
        text_indexes={(ecfr_rows[0]["scope_id"] or "", ecfr_sha): ecfr_index},
    )
    auth = completed_ecfr[0]
    assert auth["text_rendition"] == ECFR_RENDITION
    assert auth["span_text"] != auth["text"]  # \n\n inserted between <HED> and <PSPACE>
    cands = json.loads(auth["target_candidates_json"] or "[]")
    assert len(cands) >= 2
    for cand in cands:
        assert ecfr_index.text[cand["rendition_span_start"] : cand["rendition_span_end"]] == cand["matched_text"]


def test_text_span_and_rendition_validation_refuses_inconsistent_metadata() -> None:
    from spicy_docs.reading.xml_text import TEXT_OFFSET_UNIT, USLM_RENDITION, XmlTextSpan

    ref = _one_reference()
    good_sha = "sha256:" + "a" * 64
    empty_span = XmlTextSpan(USLM_RENDITION, TEXT_OFFSET_UNIT, good_sha, None, None, None, 0, 0)
    shaped = shape_uscode_reference(ref, **_GOOD, text_span=empty_span)
    assert (
        shaped["text_rendition"] == USLM_RENDITION and shaped["text_span_start"] is None and shaped["span_text"] is None
    )

    for bad_span in (
        XmlTextSpan("unknown/1", TEXT_OFFSET_UNIT, good_sha, 0, 1, "x", 0, 1),
        XmlTextSpan(USLM_RENDITION, "utf8_bytes", good_sha, 0, 1, "x", 0, 1),
        XmlTextSpan(USLM_RENDITION, TEXT_OFFSET_UNIT, "bad-digest", 0, 1, "x", 0, 1),
        XmlTextSpan(USLM_RENDITION, TEXT_OFFSET_UNIT, good_sha, 5, 5, "", 5, 5),
        XmlTextSpan(USLM_RENDITION, TEXT_OFFSET_UNIT, good_sha, 0, 4, "ab", 0, 4),
        XmlTextSpan(USLM_RENDITION, TEXT_OFFSET_UNIT, good_sha, 0, None, "a", 0, 1),
    ):
        with pytest.raises(TableContractError):
            shape_uscode_reference(ref, **_GOOD, text_span=bad_span)

    read_base: dict[str, Any] = {
        "source_family": "statute",
        "source_record_key": "STATUTE-137",
        "edition": None,
        "input_sha256": good_sha,
        "source_locator": "https://www.govinfo.gov/bulkdata/STATUTE/137/STATUTE-137.xml",
        "source_bytes": 100,
        "occurrence_count": 0,
        "manifest_sha256": good_sha,
    }
    ok_read = shape_native_reference_read(
        **read_base,
        text_rendition=USLM_RENDITION,
        text_offset_unit=TEXT_OFFSET_UNIT,
        text_rendition_sha256=good_sha,
    )
    assert ok_read["source_family"] == "statute" and ok_read["text_rendition"] == USLM_RENDITION
    with pytest.raises(TableContractError, match="provided together"):
        shape_native_reference_read(**read_base, text_rendition=USLM_RENDITION)
    with pytest.raises(TableContractError, match="text_offset_unit"):
        shape_native_reference_read(
            **read_base, text_rendition=USLM_RENDITION, text_offset_unit="bytes", text_rendition_sha256=good_sha
        )


def test_interpret_text_index_guards_and_legacy_20_column_rows() -> None:
    from spicy_docs.reading.xml_text import USLM_RENDITION, read_xml_text_index

    usc_body = (FIXTURES / "uscode/title-05-s423.xml").read_bytes()
    usc_index = read_xml_text_index(usc_body, source_family="uscode")
    other_index = read_xml_text_index(b"<ECFR><P>different</P></ECFR>", source_family="ecfr")
    usc_sha = _sha256(usc_body)
    refs: list[dict[str, str | None]] = []
    credits: list[dict[str, str | None]] = []
    scan_uscode_references(
        usc_body,
        on_reference=lambda o: refs.append(
            shape_uscode_reference(
                o,
                source_record_key="/us/usc/t5/s423",
                input_sha256=usc_sha,
                occurrence_index=len(refs),
                source_locator="retained:title-05-s423.xml",
                text_span=usc_index.span_for_xpath(o.element.source_xpath),
            )
        ),
        on_source_credit=lambda o: credits.append(
            shape_uscode_source_credit(
                o,
                source_record_key="/us/usc/t5/s423",
                input_sha256=usc_sha,
                occurrence_index=100 + len(credits),
                source_locator="retained:title-05-s423.xml",
                text_span=usc_index.span_for_xpath(o.element.source_xpath),
            )
        ),
    )

    # 1. Mismatched text_index digest must refuse on BOTH native_reference and text notes.
    with pytest.raises(TableContractError, match="rendition digest differs"):
        interpret_native_reference(refs[0], text_index=other_index)
    with pytest.raises(TableContractError, match="rendition digest differs"):
        interpret_native_reference(credits[0], text_index=other_index)

    # 2. A text note shaped without text_span must NOT emit orphaned rendition_span_start/end even with text_index.
    no_span_credit = {**credits[0], **dict.fromkeys(SPAN_COLUMNS)}
    reading_no_span = interpret_native_reference(no_span_credit, text_index=usc_index)
    assert reading_no_span.candidates
    assert all("rendition_span_start" not in c and "rendition_span_end" not in c for c in reading_no_span.candidates)

    # 3. Missing source_path or mismatched note text against text_index raises TableContractError (not KeyError/ValueError).
    with pytest.raises(TableContractError, match="missing from text_index"):
        interpret_native_reference({**credits[0], "source_path": "/*[1]/*[999]"}, text_index=usc_index)
    with pytest.raises(TableContractError, match="differs from text_index"):
        interpret_native_reference({**credits[0], "text": "tampered 5 U.S.C. 553"}, text_index=usc_index)

    # 4. Legacy 20-column /002 or /003 rows (missing all 6 /004 span columns) succeed in interpret_native_references.
    legacy_rows = [{k: v for k, v in row.items() if k not in SPAN_COLUMNS} for row in (refs[0], credits[0])]
    assert all(len(row) == 20 for row in legacy_rows)
    completed_legacy = interpret_native_references(legacy_rows, resolve=no_target_tables)
    assert len(completed_legacy) == 2
    for row in completed_legacy:
        assert row["rule_version"] == NATIVE_LEGAL_REFERENCE_RULE
        assert all(row[col] is None for col in SPAN_COLUMNS)
        for cand in json.loads(row["target_candidates_json"] or "[]"):
            assert "rendition_span_start" not in cand and "rendition_span_end" not in cand

    # 5. A partial subset of the 6 span columns must still be refused by NATIVE_LEGAL_REFERENCES.checked().
    partial_row = {**legacy_rows[0], "text_rendition": USLM_RENDITION}
    with pytest.raises(TableContractError):
        interpret_native_references([partial_row], resolve=no_target_tables)
