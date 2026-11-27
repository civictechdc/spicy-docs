"""Four loops over every registered contract, and the shaped rows they run against.

One property per loop, asserted in one place: internal consistency, round-trip through the column tuple, identity
uniqueness, and a description for every column. Rows come from real captures wherever one exists -- for the
host-shaped Regulations.gov tables and native legal-reference reads, rows read back from the host's publication, which
the native references also carry beside their shaped rows -- except two named borrowings (the
three-printing diff and a captured CRPT body under a CHRG identity), and the diff-dependent cases skip without the
``bill-diff`` extra."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import tempfile
from dataclasses import dataclass, fields, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from spicy_docs.extraction.body_text import rendition_text
from spicy_docs.extraction.gpo_normalize import GpoPageCleanup, normalize_gpo_pages
from spicy_docs.interpretation.bill_family import BillFamilyCapture, build_cbo_feed_cost_estimates
from spicy_docs.interpretation.cbo_estimates import read_cbo_estimate, recital_bill_id
from spicy_docs.interpretation.communication_rin import rin_from_report_nature
from spicy_docs.interpretation.release_matching import compile_bill_patterns, match_releases
from spicy_docs.interpretation.section_diff import diff_sections
from spicy_docs.interpretation.vote_matching import (
    index_vote_references,
    match_votes,
    recorded_vote_references,
)
from spicy_docs.schemas import TABLE_CONTRACTS, TableContract, TableContractError
from spicy_docs.schemas.activity_events import NO_SUBJECT, activity_events, snapshot_from_rows
from spicy_docs.schemas.committee_report_tables import (
    shape_committee_report,
    shape_committee_report_cbo_letter,
    shape_hearing_transcript,
    shape_report_section,
)
from spicy_docs.schemas.congress_activity_tables import (
    member_key,
    press_release_id,
    shape_amendment,
    shape_member_vote,
    shape_press_release,
    shape_roll_call_vote,
    vote_id,
)
from spicy_docs.schemas.congress_index_tables import (
    shape_committee_meeting,
    shape_house_communication,
    shape_nomination,
    shape_record_communication,
    shape_record_issue,
    shape_treaty,
)
from spicy_docs.schemas.cost_estimate_tables import (
    fold_cbo_cost_estimates,
    report_citation_parts,
    shape_cbo_cost_estimate,
)
from spicy_docs.schemas.legislator_tables import shape_member, shape_member_term
from spicy_docs.schemas.regulations import DOCUMENT, RECORD_TYPES
from spicy_docs.schemas.scorecard_tables import SCORECARD_TABLES
from spicy_docs.schemas.tables import (
    AT_JOINED_KEY,
    FEDERAL_REGISTER_RECORD_KEY,
    VALUE_KEY,
    bill_congress,
    bill_id,
    digest,
    joined,
    table_contract,
    text,
    value_key,
)
from spicy_docs.sources.agency_reports.report_blocks import parse_agency_blocks
from spicy_docs.sources.cbo import parse_cbo_cost_estimates_feed
from spicy_docs.sources.congress.bill_status import BillIdentity, parse_bill_status
from spicy_docs.sources.congress.bill_tree import engine_available
from spicy_docs.sources.congress.press_releases import PRESS_RELEASE_FEEDS, parse_press_release_feed
from spicy_docs.sources.congress.record_communications import parse_record_communications
from spicy_docs.sources.congress.votes import VoteLocator, parse_clerk_vote, parse_senate_vote
from spicy_docs.sources.govinfo.bodies import (
    PackageBodyIdentity,
    package_mods_locator,
    parse_package_id,
    validate_package_body,
    validate_package_mods,
    validate_package_summary,
)
from spicy_docs.sources.govinfo.body_acquisition import GovInfoBodyBudget, GovInfoPackageBody
from spicy_docs.sources.legislators import parse_legislators
from spicy_docs.transport.captured import CapturedBodyResponse
from tests.test_bill_family import (
    HR6028,
    OBSERVED_AT,
    ROW_TABLES,
    StubClassifier,
    StubDiffSummarizer,
    captured_pair_capture,
    family,
    modelled_family,
    status_for,
    three_printing_capture,
)

FIXTURES = Path(__file__).parent / "fixtures"


@dataclass(frozen=True, slots=True)
class ShapedCase:
    """One shaped row, the identity rebuilt independently of it, and its JSON columns.

    ``identity`` is built from the source record by hand, not read back out of
    the row: a round-trip that recomputes the key from the row it is checking
    would agree with itself whatever the shaper did.
    """

    contract: TableContract
    row: dict[str, Any]
    identity: tuple[str, ...]
    json_columns: dict[str, Any]


def _case(contract_name: str, row, identity, **json_columns) -> ShapedCase:
    return ShapedCase(TABLE_CONTRACTS[contract_name], row, tuple(identity), json_columns)


# ---------------------------------------------------------------------------
# The bill family: one real pair of captured printings, all three seams stubbed.
# ---------------------------------------------------------------------------


#: Every captured BILLSTATUS document, with what each one is here to reach.
#: H.R. 6028 carries no ``<committees>`` at all -- the publisher's ordinary
#: answer for a measure that took no committee action -- so the referral table
#: needs another bill; S. 5 is the only enacted one, so it is the only document
#: that fills the law-number and signing-provenance columns.  None of them needs
#: a printing, so none of them needs the diff engine.
BILLSTATUS_FIXTURES: tuple[tuple[str, BillIdentity], ...] = (
    ("status-119hres10.xml", BillIdentity(119, "hres", 10)),
    ("status-119hres214.xml", BillIdentity(119, "hres", 214)),
    ("status-119hres1376.xml", BillIdentity(119, "hres", 1376)),
    ("status-119s5.xml", BillIdentity(119, "s", 5)),
    ("status-119hr300.xml", BillIdentity(119, "hr", 300)),
)


def _activity_keys(key: str, committees: Any) -> list[tuple[str, ...]]:
    """Each activity's expected identity, walked here apart from the shaper: committee then its subcommittees."""
    keys: list[tuple[str, ...]] = []
    seen: dict[tuple[str, str, str], int] = {}

    def walk(items: Any) -> None:
        for committee in items:
            for activity in committee.activities:
                spelled = (committee.system_code, activity.name or "", activity.date or "")
                seen[spelled] = seen.get(spelled, 0) + 1
                keys.append((key, *spelled, str(seen[spelled])))
            walk(committee.subcommittees)

    walk(committees)
    return keys


def _billstatus_only_cases() -> list[ShapedCase]:
    """Every BILLSTATUS table, over every captured status document."""
    cases: list[ShapedCase] = []
    for name, identity in BILLSTATUS_FIXTURES:
        status = status_for(name, identity)
        tables = family(BillFamilyCapture(status=status, observed_at=OBSERVED_AT), diff=False)
        key = bill_id(identity)
        cases.append(_case("congress_bills", tables.bills[0], (key,), subjects_json=list(status.subjects)))
        for index, row in enumerate(tables.bill_actions):
            cases.append(_case("bill_actions", row, (key, str(index))))
        for row, committee in zip(tables.bill_committees, status.committees, strict=True):
            cases.append(_case("bill_committees", row, (key, committee.system_code)))
        for row, expected in zip(tables.bill_committee_activities, _activity_keys(key, status.committees), strict=True):
            cases.append(_case("bill_committee_activities", row, expected))
        for row, summary in zip(tables.bill_publisher_summaries, status.summaries, strict=True):
            cases.append(
                _case(
                    "bill_publisher_summaries",
                    row,
                    (key, summary.version_code, summary.action_date, summary.update_date),
                )
            )
    return cases


#: The four bounded BILLSTATUS excerpts the CBO index is measured on.  They
#: live apart from ``BILLSTATUS_FIXTURES`` because none of the captured status
#: documents above carries a ``<cboCostEstimates>`` element at all -- a bill
#: with a CBO estimate is 1,368 of the 118th's 16,213 -- and because these are
#: excerpts, not whole records (``tests/fixtures/cbo_cost_estimates/README.md``).
COST_ESTIMATE_FIXTURES: tuple[tuple[str, BillIdentity], ...] = (
    ("BILLSTATUS-118hr801.excerpt.xml", BillIdentity(118, "hr", 801)),
    ("BILLSTATUS-118hr3091.excerpt.xml", BillIdentity(118, "hr", 3091)),
    ("BILLSTATUS-118hr589.excerpt.xml", BillIdentity(118, "hr", 589)),
    ("BILLSTATUS-118s3139.excerpt.xml", BillIdentity(118, "s", 3139)),
)


def _cost_estimate_cases() -> list[ShapedCase]:
    """One row per folded estimate, over every bill whose BILLSTATUS names one."""
    cases: list[ShapedCase] = []
    for name, identity in COST_ESTIMATE_FIXTURES:
        status = parse_bill_status((FIXTURES / "cbo_cost_estimates" / name).read_bytes(), identity=identity)
        folded, unkeyable = fold_cbo_cost_estimates(status.cbo_cost_estimates)
        assert unkeyable == ()
        for entry in folded:
            cases.append(
                _case(
                    "cbo_cost_estimates",
                    shape_cbo_cost_estimate(identity, entry, report_citations=status.report_citations),
                    (bill_id(identity), entry.publication_id),
                    restatements_json=list(entry.restatements),
                    report_citations_json=[report_citation_parts(c) for c in status.report_citations],
                )
            )
    return cases


def _feed_item_cases() -> list[ShapedCase]:
    """Every item of the retained 119th feed excerpt, a blank suspension notice among them
    (``tests/fixtures/cbo/README.md``), through the same pass that shapes the feed's estimate rows."""
    feed = parse_cbo_cost_estimates_feed((FIXTURES / "cbo" / "cbo-119congress-cost-estimates.xml").read_bytes())
    tables = build_cbo_feed_cost_estimates(feed, 119)
    assert tables.refusals == ()
    return [_case("cbo_feed_items", row, (row["publication_id"],)) for row in tables.cbo_feed_items]


def _archive_card_cases() -> list[ShapedCase]:
    from spicy_docs.sources.cbo import card_row, parse_cbo_estimate_card
    from spicy_docs.sources.web_archive import read_warc_response

    cases = []
    for identifier in ("61780", "62049", "62545", "62720"):
        original = (FIXTURES / "cbo/archive" / f"cc-publication-{identifier}.warc.gz").read_bytes()
        response = read_warc_response(original)
        card = parse_cbo_estimate_card(response.payload, publication_id=identifier, archived_url=response.target_uri)
        cases.append(_case("cbo_estimate_cards", card_row(card), (identifier,)))
    return cases


def _family_cases() -> list[ShapedCase]:
    cases: list[ShapedCase] = []
    status = captured_pair_capture().status
    tables = modelled_family()
    changed = family(three_printing_capture(), pair_amounts=True)
    summarized = family(three_printing_capture(), summarize_diff=StubDiffSummarizer())

    key = bill_id(status.identity)
    cases.append(
        _case(
            "congress_bills",
            tables.bills[0],
            (key,),
            subjects_json=list(status.subjects),
            related_bills_json=[],
        )
    )
    for index, row in enumerate(tables.bill_actions):
        cases.append(_case("bill_actions", row, (key, str(index))))
    for row, summary in zip(tables.bill_publisher_summaries, status.summaries, strict=True):
        cases.append(
            _case(
                "bill_publisher_summaries", row, (key, summary.version_code, summary.action_date, summary.update_date)
            )
        )
    for row, printing in zip(tables.bill_versions, captured_pair_capture().versions, strict=True):
        cases.append(
            _case(
                "bill_versions",
                row,
                (key, printing.version_code, printing.source),
                offered_formats_json=[
                    {"url": link.url, "type": link.type, "package_id": link.package_id}
                    for link in printing.version.formats
                ],
                discarded_elements_json=dict(printing.document.discarded_elements),
            )
        )
    # Sections, and the two model tables keyed on them, are walked from the
    # parsed documents rather than read back out of the rows under test: the
    # stub labels every section, so one walk of the nodes gives every identity.
    sections = [
        (printing, seq, node)
        for printing in captured_pair_capture().versions
        for seq, node in enumerate(printing.document.sections)
    ]
    for row, (printing, seq, node) in zip(tables.bill_sections, sections, strict=True):
        cases.append(
            _case(
                "bill_sections",
                row,
                (key, printing.version_code, printing.source, str(seq)),
                match_path_json=list(node.match_path),
                display_path_json=list(node.display_path),
            )
        )
    for row, (printing, seq, _) in zip(tables.section_classifications, sections, strict=True):
        cases.append(
            _case(
                "section_classifications",
                row,
                (key, printing.version_code, printing.source, str(seq), StubClassifier().label),
            )
        )
    for row, printing in zip(tables.bill_summaries, captured_pair_capture().versions, strict=True):
        cases.append(
            _case(
                "bill_summaries",
                row,
                (key, printing.version_code, printing.source),
                top_provisions_json=["First provision", "Second provision"],
            )
        )

    # The diff identities are rebuilt from the pairs the builder was given and
    # from the engine's own records, recomputed here rather than read off the
    # rows: `seq` is the position of the correspondence in `diff_sections`'s
    # output, and `amount_index` the position of the pairing within its item.
    printings = three_printing_capture().versions
    diffed = [(printings[index], printings[index + 1]) for index in range(len(printings) - 1)]
    items_by_pair = {
        (older.version_code, newer.version_code): diff_sections(
            older.document,
            newer.document,
            from_version=older.version_code,
            to_version=newer.version_code,
            pair_amounts=True,
        ).items
        for older, newer in diffed
    }
    for row, (older, newer) in zip(changed.section_diffs, diffed, strict=True):
        cases.append(
            _case(
                "section_diffs",
                row,
                (key, older.version_code, older.source, newer.version_code, newer.source),
            )
        )
    item_cases = [
        (older, newer, seq, item)
        for older, newer in diffed
        for seq, item in enumerate(items_by_pair[(older.version_code, newer.version_code)])
    ]
    for row, (older, newer, seq, item) in zip(changed.section_diff_items, item_cases, strict=True):
        cases.append(
            _case(
                "section_diff_items",
                row,
                (key, older.version_code, older.source, newer.version_code, newer.source, str(seq)),
                match_path_json=list(item.match_path),
            )
        )
    amount_cases = [
        (older, newer, seq, amount_index)
        for older, newer, seq, item in item_cases
        for amount_index, _ in enumerate(() if item.financial is None else item.financial.pairs)
    ]
    for row, (older, newer, seq, amount_index) in zip(changed.financial_changes, amount_cases, strict=True):
        cases.append(
            _case(
                "financial_changes",
                row,
                (
                    key,
                    older.version_code,
                    older.source,
                    newer.version_code,
                    newer.source,
                    str(seq),
                    str(amount_index),
                ),
            )
        )
    for row, (older, newer) in zip(summarized.diff_summaries, diffed, strict=True):
        cases.append(
            _case(
                "diff_summaries",
                row,
                (key, older.version_code, older.source, newer.version_code, newer.source),
                key_changes_json=["A section's amount rose"],
            )
        )

    # A first run against an empty prior produces one event per row it found,
    # in table order: the bill, then each version, then each summary.  The
    # identities are rebuilt from those rows -- the events' own source records
    # -- rather than read back out of the events.
    prior = snapshot_from_rows()
    current = snapshot_from_rows(
        bills=tables.bills, bill_versions=tables.bill_versions, bill_summaries=tables.bill_summaries
    )
    expected_events = [
        ("bill_added", NO_SUBJECT, tables.bills[0]["introduced_date"]),
        *(
            ("version_added", joined(TABLE_CONTRACTS["bill_versions"].key(row)), row["version_date"])
            for row in tables.bill_versions
        ),
        *(
            ("summary_generated", joined(TABLE_CONTRACTS["bill_summaries"].key(row)), row["completed_at"])
            for row in tables.bill_summaries
        ),
    ]
    events = activity_events(prior, current, detected_at=OBSERVED_AT)
    for row, (event_type, subject, occurred) in zip(events, expected_events, strict=True):
        cases.append(_case("public_activity_events", row, (key, event_type, subject, occurred)))
    return cases


# ---------------------------------------------------------------------------
# The tables one publisher document each fills.
# ---------------------------------------------------------------------------


def _listing(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "listings" / name).read_text())


#: The fixture granules the backfilled rows are built from, with the Congress
#: and issue date the granule itself states. Identities are disjoint from the
#: 119th-Congress list page above, so the uniqueness loop sees both eras of one
#: table at once, which is the whole point of landing them in one contract.
_RECORD_SECTIONS: tuple[tuple[str, int, str], ...] = (
    ("CREC-2016-02-12-pt1-PgH815-4", 114, "2016-02-12"),
    ("CREC-2008-06-11-pt1-PgH5326-4", 110, "2008-06-11"),
    ("CREC-2004-06-16-pt1-PgH4278", 108, "2004-06-16"),
)


def _reconstructed_communication_cases() -> list[ShapedCase]:
    """``house_communications`` rows reconstructed from the entries the Record printed.

    The other era of the same contract: these are shaped from the committed
    CREC excerpts through the same parse rule the backfill runs
    (``tests/fixtures/record_communications/README.md``), so the round-trip,
    identity and description loops hold them to the same column tuple as the
    publisher-decomposed rows beside them.
    """
    cases: list[ShapedCase] = []
    for granule_id, congress, record_date in _RECORD_SECTIONS:
        body = (FIXTURES / "record_communications" / f"{granule_id}.excerpt.htm").read_bytes()
        entries = parse_record_communications(
            rendition_text(body, rendition="htm").text,
            package_id=granule_id.split("-pt")[0],
            granule_id=granule_id,
        )
        assert entries, granule_id
        for entry in entries:
            cases.append(
                _case(
                    "house_communications",
                    shape_record_communication(
                        entry,
                        congress=congress,
                        record_date=record_date,
                        rin=rin_from_report_nature(entry.report_nature),
                    ),
                    (str(congress), entry.communication_type, str(entry.number)),
                    committees_json=[{"name": name} for name in entry.committee_names],
                )
            )
    return cases


def _congress_index_cases() -> list[ShapedCase]:
    """The five Congress.gov index tables, each from a captured list page and, where one exists, a captured detail.

    Every list page here was captured at ``limit=3`` on 2026-09-19 and each detail is the
    publisher's answer for one of those rows, so where a row and a detail share an identity
    the shaper is given both -- the real pair a rollup hands it -- and the other rows shape
    list-only, with the detail's columns NULL rather than empty.  Meeting 119003 has a detail
    (the hearing's meeting, fetched for the hearing-to-meeting edge) and no list row, so it is
    shaped from its detail alone.
    """
    cases: list[ShapedCase] = []

    detail = _listing("congress-house-communication-detail.json")["houseCommunication"]
    detail_key = (detail["congress"], str(detail["communicationType"]["code"]).lower(), detail["number"])
    for row in _listing("congress-house-communication-list.json")["houseCommunications"]:
        code = str(row["communicationType"]["code"]).lower()
        paired = detail if (row["congress"], code, row["number"]) == detail_key else None
        rin = None if paired is None else rin_from_report_nature(paired.get("reportNature"))
        json_columns = (
            {}
            if paired is None
            else {
                "committees_json": paired["committees"],
                "matching_requirements_json": [entry["number"] for entry in paired["matchingRequirements"]],
            }
        )
        cases.append(
            _case(
                "house_communications",
                shape_house_communication(row, paired, rin=rin),
                (str(row["congress"]), code, str(row["number"])),
                **json_columns,
            )
        )
    cases += _reconstructed_communication_cases()

    meetings = {
        record["eventId"]: record
        for record in (
            _listing(name)["committeeMeeting"]
            for name in ("congress-committee-meeting-detail.json", "congress-committee-meeting-detail-119003.json")
        )
    }
    for row in _listing("congress-committee-meeting-list.json")["committeeMeetings"]:
        paired = meetings.pop(row["eventId"], None)
        json_columns = (
            {}
            if paired is None
            else {"bill_ids_json": [f"119-hr-{bill['number']}" for bill in paired["relatedItems"]["bills"]]}
        )
        cases.append(
            _case(
                "committee_meetings",
                shape_committee_meeting(row, paired),
                (str(row["congress"]), str(row["chamber"]).lower(), row["eventId"]),
                **json_columns,
            )
        )
    for event_id, record in meetings.items():
        cases.append(
            _case(
                "committee_meetings",
                shape_committee_meeting(record, record),
                (str(record["congress"]), str(record["chamber"]).lower(), event_id),
                hearing_jackets_json=[str(entry["jacketNumber"]) for entry in record["hearingTranscript"]],
                document_urls_json=[entry["url"] for entry in record["witnessDocuments"]]
                + [entry["url"] for entry in record["meetingDocuments"]],
            )
        )

    issue = _listing("congress-daily-congressional-record-detail.json")["issue"]
    for row in _listing("congress-daily-congressional-record-list.json")["dailyCongressionalRecord"]:
        paired = (
            issue
            if (row["volumeNumber"], row["issueNumber"]) == (issue["volumeNumber"], issue["issueNumber"])
            else None
        )
        json_columns = {} if paired is None else {"sections_json": paired["fullIssue"]["sections"]}
        cases.append(
            _case(
                "record_issues",
                shape_record_issue(row, paired),
                (str(row["volumeNumber"]), row["issueNumber"]),
                **json_columns,
            )
        )

    treaty = _listing("congress-treaty-detail.json")["treaty"][0]
    for row in _listing("congress-treaty-list.json")["treaties"]:
        paired = (
            treaty
            if (row["congressReceived"], row["number"]) == (treaty["congressReceived"], treaty["number"])
            else None
        )
        json_columns = {} if paired is None else {"titles_json": paired["titles"], "countries_json": ["Croatia"]}
        cases.append(
            _case(
                "treaties",
                shape_treaty(row, paired),
                (str(row["congressReceived"]), str(row["number"]), row["suffix"]),
                **json_columns,
            )
        )

    for record in _listing("congress-nomination-list.json")["nominations"]:
        cases.append(
            _case(
                "nominations",
                shape_nomination(record),
                (str(record["congress"]), record["citation"]),
                nomination_type_json=record["nominationType"],
            )
        )
    return cases


def _amendment_cases() -> list[ShapedCase]:
    records = json.loads((FIXTURES / "listings/congress-amendment-list.json").read_text())["amendments"]
    return [
        _case(
            "amendments",
            shape_amendment(record),
            (str(record["congress"]), str(record["type"]).lower(), str(record["number"])),
        )
        for record in records
    ]


#: Bills the captured House feed actually names in a release title, so the
#: match columns carry a real match rather than an unmatched row in every case.
RELEASE_BILLS = (
    BillIdentity(119, "hr", 6500),
    BillIdentity(119, "hr", 9770),
    BillIdentity(119, "hr", 8595),
)


def _press_release_cases() -> list[ShapedCase]:
    cases: list[ShapedCase] = []
    patterns = compile_bill_patterns((HR6028, BillIdentity(119, "s", 5), *RELEASE_BILLS))
    for chamber, name in (("house", "house-rss.xml"), ("senate", "senate-rss-press.xml")):
        feed = PRESS_RELEASE_FEEDS[chamber]
        channel = parse_press_release_feed((FIXTURES / "press_releases" / name).read_bytes(), feed)
        matches = {
            match.release_id: match
            for match in match_releases(
                [
                    {"release_id": release.link, "title": release.title, "excerpt": release.description_text}
                    for release in channel.releases
                ],
                patterns,
            )
        }
        for release in channel.releases:
            cases.append(
                _case(
                    "press_releases",
                    shape_press_release(
                        release,
                        channel,
                        feed=feed,
                        observed_at=OBSERVED_AT,
                        match=matches[release.link],
                    ),
                    (press_release_id(chamber, release.link),),
                    categories_json=list(release.categories),
                )
            )
    return cases


def _house_floor_cases() -> list[ShapedCase]:
    from spicy_docs.schemas.house_floor_tables import shape_house_floor_feed
    from spicy_docs.sources.congress.house_floor import FEED_URL, parse_house_floor_feed

    feed = parse_house_floor_feed((FIXTURES / "house_floor/retained-entries.xml").read_bytes())
    rows = shape_house_floor_feed(feed, source_uri=FEED_URL, observed_at=OBSERVED_AT)
    # Fixed identity of this retained fixture, source URL and OBSERVED_AT;
    # do not read it back out of the row whose identity is being checked.
    capture = "sha256:7b54c91986366bd1fa0febc2088b35ccbcf4118dba18aae180948bc02cd6cabc"
    cases = [_case("house_floor_feeds", rows["house_floor_feeds"][0], (capture,))]
    for entry_index, row in enumerate(rows["house_floor_entries"]):
        cases.append(_case("house_floor_entries", row, (capture, str(entry_index))))
    links = iter(rows["house_floor_links"])
    for entry_index, entry in enumerate(feed.entries):
        for link_index in range(len(entry.links)):
            cases.append(_case("house_floor_links", next(links), (capture, str(entry_index), str(link_index))))
    assert next(links, None) is None
    return cases


def _vote_cases() -> list[ShapedCase]:
    """Both captured roll-call files, with the bill linkage the status document states."""
    cases: list[ShapedCase] = []
    identity = BillIdentity(119, "s", 5)
    s5 = status_for("status-119s5.xml", identity)
    read = recorded_vote_references(identity, s5.actions)
    index = index_vote_references(read.references)
    by_key = {reference.vote: reference for reference in read.references}

    votes = (
        parse_clerk_vote(
            (FIXTURES / "congress_votes/clerk-roll240.xml").read_bytes(),
            VoteLocator(chamber="house", congress=119, session=1, roll_number=240),
        ),
        parse_senate_vote(
            (FIXTURES / "congress_votes/senate-vote-119-1-00001.xml").read_bytes(),
            VoteLocator(chamber="senate", congress=119, session=1, roll_number=1),
        ),
    )
    for vote in votes:
        matched = match_votes([vote.vote_key()], index)[0]
        reference = by_key.get(vote.vote_key())
        cases.append(
            _case(
                "roll_call_votes",
                shape_roll_call_vote(
                    vote,
                    match=matched,
                    tally=vote.tallies,
                    member_vote_count=len(vote.member_votes),
                    source_url=vote.source_url,
                    question=vote.question,
                    result=vote.result,
                    vote_date=vote.date,
                    action_index=None if reference is None else reference.action_index,
                    conflict_count=len(index.conflicts),
                ),
                (str(vote.congress), vote.chamber, str(vote.session), str(vote.roll_number)),
            )
        )
        for member in vote.member_votes:
            # Rebuilt from the member record, not read off the row: the LIS id
            # the Senate file states, else the bioguide the Clerk file states,
            # else the publisher's name.
            expected_key = f"lis:{member.lis_id}" if member.lis_id else (member.bioguide_id or f"name:{member.name}")
            cases.append(
                _case(
                    "member_votes",
                    shape_member_vote(member, vote=vote),
                    (
                        str(vote.congress),
                        vote.chamber,
                        str(vote.session),
                        str(vote.roll_number),
                        expected_key,
                    ),
                )
            )

    # The two captured roll-call files are not the two S. 5 names, so the
    # linkage columns above are NULL on both.  These are the rows S. 5's own
    # recordedVotes establish: a real bill-to-vote join with no tally, which is
    # the shape a run has whenever the reference lands before the file does.
    for reference in read.references:
        matched = match_votes([reference.vote], index)[0]
        cases.append(
            _case(
                "roll_call_votes",
                shape_roll_call_vote(
                    reference.vote,
                    match=matched,
                    action_index=reference.action_index,
                    conflict_count=len(index.conflicts),
                ),
                (
                    str(reference.vote.congress),
                    reference.vote.chamber,
                    str(reference.vote.session),
                    str(reference.vote.roll_number),
                ),
            )
        )
    return cases


def _legislator_cases() -> list[ShapedCase]:
    cases: list[ShapedCase] = []
    for roster, name in (
        ("current", "legislators-current-excerpt.json"),
        ("historical", "legislators-historical-excerpt.json"),
    ):
        people = parse_legislators((FIXTURES / "legislators" / name).read_bytes(), max_bytes=8_000_000)
        for person in people.records:
            cases.append(
                _case(
                    "members",
                    shape_member(person, roster=roster, observed_at=OBSERVED_AT),
                    (person.bioguide,),
                    fec_ids_json=list(person.fec),
                )
            )
            for index, term in enumerate(person.terms):
                cases.append(
                    _case(
                        "member_terms",
                        shape_member_term(term, bioguide_id=person.bioguide, term_index=index, observed_at=OBSERVED_AT),
                        (person.bioguide, str(index)),
                    )
                )
    return cases


CRPT = "CRPT-119hrpt1"
#: No CHRG body has been captured into this repository yet, so the hearing case
#: reuses the captured CRPT response under a CHRG identity.  It establishes the
#: two columns that differ and the chamber lookup; it establishes nothing about
#: what GovInfo serves for a hearing package.  The identity is the package the
#: captured hearing detail (jacket 64431) names in its own ``formats[].url``
#: stem, so the ``event_id`` that detail states is a real linkage on a
#: synthetic body.
CHRG = "CHRG-119hhrg64431"
HEARING_DETAIL = "congress-hearing-detail.json"


def _package_body(package_id: str) -> GovInfoPackageBody:
    bodies = FIXTURES / "govinfo_bodies"
    summary_bytes = (bodies / f"summary-{CRPT}.json").read_bytes()
    mods_bytes = (bodies / f"mods-{CRPT}.xml").read_bytes()
    body_bytes = (bodies / f"body-{CRPT}.htm").read_bytes()
    summary_url = f"https://api.govinfo.gov/packages/{CRPT}/summary"
    mods_url = f"https://api.govinfo.gov/packages/{CRPT}/mods"
    body_url = f"https://www.govinfo.gov/content/pkg/{CRPT}/html/{CRPT}.htm"
    identity = parse_package_id(package_id)
    body_identity: PackageBodyIdentity = replace(
        validate_package_body(
            body_bytes,
            package=CRPT,
            format="htm",
            content_type="text/html",
            final_url=body_url,
            max_bytes=1_000_000,
        ),
        identity=identity,
    )

    def capture(url: str, payload: bytes, media_type: str) -> CapturedBodyResponse:
        return CapturedBodyResponse(
            requested_url=url,
            resolved_url=url,
            status_code=200,
            content_type=media_type,
            observed_at=OBSERVED_AT,
            body=payload,
        )

    mods = validate_package_mods(mods_bytes, package=CRPT, final_url=mods_url, max_bytes=1_000_000)
    return GovInfoPackageBody(
        identity=identity,
        format="htm",
        preference=("xml", "htm", "txt"),
        offered_formats=("htm", "pdf"),
        summary=replace(
            validate_package_summary(summary_bytes, package=CRPT, final_url=summary_url, max_bytes=1_000_000),
            identity=identity,
        ),
        mods=replace(mods, identity=identity),
        body=body_identity,
        summary_capture=capture(summary_url, summary_bytes, "application/json"),
        mods_capture=capture(mods_url, mods_bytes, "application/xml"),
        body_capture=capture(body_url, body_bytes, "text/html"),
        request_count=3,
        budget=GovInfoBodyBudget(
            max_requests=3,
            max_body_bytes=1_000_000,
            max_metadata_bytes=1_000_000,
            timeout_seconds=5.0,
            min_request_interval_seconds=0.0,
        ),
        # A hearing states no parts; the report is its own one part.
        part=mods.parts[0] if package_id == CRPT else None,
    )


def _report_cases() -> list[ShapedCase]:
    text = (FIXTURES / "agency_reports/crpt-119hrpt105.txt").read_text()
    # ``page_count`` and ``text_sha256`` describe the extraction, not the
    # response, so the caller that ran the extraction supplies them.
    extracted = digest(text)
    # The CBO estimate columns need a report whose cover declares one, and the
    # captured CRPT package's own body does not; the finding therefore comes
    # from a retained recital body, the same borrowing hearing_transcripts
    # makes for want of a captured CHRG.
    estimate = read_cbo_estimate((FIXTURES / "cbo_estimates/CRPT-118hrpt53.txt").read_text())
    cases: list[ShapedCase] = [
        _case(
            "committee_reports",
            shape_committee_report(
                _package_body(CRPT),
                bill_id="119-hr-6028",
                page_count=12,
                text_sha256=extracted,
                estimate=estimate,
                recital_bill_id=recital_bill_id(estimate, 118),
            ),
            (CRPT, CRPT, _package_body(CRPT).summary.last_modified),
        ),
        *(
            _case(
                "committee_report_cbo_letters",
                shape_committee_report_cbo_letter(
                    letter, package_id=CRPT, part_id=CRPT, seq=seq, last_modified=OBSERVED_AT
                ),
                (CRPT, CRPT, OBSERVED_AT, str(seq)),
            )
            for seq, letter in enumerate(estimate.letters)
        ),
        _case(
            "hearing_transcripts",
            shape_hearing_transcript(
                _package_body(CHRG),
                page_count=12,
                text_sha256=extracted,
                event_id=_listing(HEARING_DETAIL)["hearing"]["associatedMeeting"]["eventId"],
            ),
            (CHRG, _package_body(CHRG).summary.last_modified),
        ),
    ]
    for seq, block in enumerate(parse_agency_blocks(text)):
        cases.append(
            _case(
                "report_sections",
                shape_report_section(block, package_id=CRPT, part_id=CRPT, seq=seq, last_modified=OBSERVED_AT),
                (CRPT, CRPT, OBSERVED_AT, str(seq)),
            )
        )
    return cases


# ---------------------------------------------------------------------------
# The first PDF-only family: two retained activity reports and what they cite.
# ---------------------------------------------------------------------------


def _activity_rows(package: str):
    """The shaped rows for one retained activity report, and the record behind them.

    ``tests/test_citations.py`` owns the fixture loading and the rules; this
    reuses it so the generic loop and the rule pins read one set of bytes.
    """
    from spicy_docs.interpretation.citations import CITATION_RULE_SET_VERSION
    from spicy_docs.schemas.document_citation_tables import (
        GOVINFO_PACKAGE,
        activity_report_stated_keys,
        document_provenance,
        shape_activity_report,
        shape_document_citation,
    )
    from tests.test_citations import body_for, citations_for, covered_for, mods_for, summary_for

    body, summary, mods, covered = body_for(package), summary_for(package), mods_for(package), covered_for(package)
    findings = citations_for(package)
    stated = activity_report_stated_keys(mods, covered)
    provenance = document_provenance(body, document_key=package, document_kind=GOVINFO_PACKAGE)
    document = shape_activity_report(
        summary, mods, body, findings, covered=covered, rule_set_version=CITATION_RULE_SET_VERSION
    )
    rows = [shape_document_citation(finding, provenance, stated_by_index=stated) for finding in findings]
    return document, rows, findings, mods


def _text_digest(package: str) -> str:
    """The fixture text's digest, computed here so the identity is not read off the row."""
    from tests.test_citations import body_for

    return digest(body_for(package).text)


#: One citation row per kind per package, plus the two committee rows that
#: differ in ``target_resolved``: every column path, without turning the
#: generic loop into five hundred near-identical cases.
#: ``test_every_citation_row_of_both_reports_keys_uniquely`` covers the rest.
def _document_citation_cases() -> list[ShapedCase]:
    from tests.test_citations import DENSE, TRUNCATED, summary_for

    cases: list[ShapedCase] = []
    for package in (DENSE, TRUNCATED):
        document, rows, findings, mods = _activity_rows(package)
        cases.append(
            _case(
                "house_activity_reports",
                document,
                # Rebuilt from the MODS and the package id, not read back out
                # of the row the case is checking.
                (package, summary_for(package).last_modified),
                associated_laws_json=[f"{law.congress}-{law.law_type}-{law.number}" for law in mods.laws],
                committees_json=[
                    {
                        "system_code": committee.authority_id,
                        "name": committee.name,
                        "chamber": committee.chamber,
                        "congress": committee.congress,
                    }
                    for committee in mods.committees
                ],
            )
        )
        chosen: dict[str, tuple[dict[str, str | None], object]] = {}
        for row, finding in zip(rows, findings, strict=True):
            chosen.setdefault(f"{finding.kind}:{finding.target_resolved}", (row, finding))
        for row, finding in chosen.values():
            cases.append(
                _case(
                    "document_citations",
                    row,
                    # Rebuilt from the finding and the fixture's own text,
                    # never read back out of the row.
                    (
                        "govinfo_package",
                        package,
                        _text_digest(package),
                        finding.kind,
                        finding.target_key,
                        str(finding.span_start),
                    ),
                )
            )
        cases.extend(_bill_committee_action_cases(package, findings))
    return cases


#: One action row per (phrasing, attachment class) per package: every column
#: path including the NULL ones a House hearing produces, without turning the
#: generic loop into four thousand near-identical cases.
#: ``test_bill_actions.py`` covers the rest, and
#: ``test_every_action_row_of_both_reports_keys_uniquely`` below covers identity
#: over the whole set.
def _bill_committee_action_cases(package: str, findings) -> list[ShapedCase]:
    from spicy_docs.interpretation.bill_actions import find_bill_actions
    from spicy_docs.interpretation.citations import CITATION_RULES_BY_NAME
    from spicy_docs.schemas.bill_action_tables import shape_bill_committee_action
    from spicy_docs.schemas.document_citation_tables import GOVINFO_PACKAGE, document_provenance
    from tests.test_citations import body_for

    body = body_for(package)
    provenance = document_provenance(body, document_key=package, document_kind=GOVINFO_PACKAGE)
    version = CITATION_RULES_BY_NAME["bill_number"].version
    reading = find_bill_actions(body.text, findings, committee_chamber="house")
    chosen: dict[str, object] = {}
    for action in reading.findings:
        chosen.setdefault(f"{action.phrasing}:{action.attachment}:{bool(action.billstatus_action_codes)}", action)
    cases: list[ShapedCase] = []
    for action in chosen.values():
        cases.append(
            _case(
                "bill_committee_actions",
                shape_bill_committee_action(action, provenance, citation_rule_version=version),
                # Rebuilt from the finding and the fixture's own text, never
                # read back out of the row the case is checking.
                (package, _text_digest(package), action.bill_id, action.phrasing, str(action.span_start)),
            )
        )
    return cases


# ---------------------------------------------------------------------------
# The budget volumes: the family whose print outruns its own index.
# ---------------------------------------------------------------------------


#: One document row per retained volume, plus one citation row per kind per
#: volume -- every column path, without turning the generic loop into a
#: thousand near-identical cases.  ``tests/test_budget_volumes.py`` owns the
#: fixture loading, the rules and the counts, so the two read one set of bytes.
def _budget_volume_cases() -> list[ShapedCase]:
    from tests.test_budget_volumes import VOLUMES, body_for, rows_for, summary_for

    cases: list[ShapedCase] = []
    for package in VOLUMES:
        document, rows, findings, mods = rows_for(package)
        cases.append(
            _case(
                "budget_volumes",
                document,
                # Rebuilt from the package id, not read back out of the row
                # the case is checking.
                (package, summary_for(package).last_modified),
                associated_laws_json=[f"{law.congress}-{law.law_type}-{law.number}" for law in mods.laws],
                associated_cfr_parts_json=[f"{part.title}-{part.part}" for part in mods.cfr_parts],
                associated_statutes_json=[f"{s.volume}-{s.pages}" for s in mods.statutes],
            )
        )
        chosen: dict[str, tuple[dict[str, str | None], object]] = {}
        for row, finding in zip(rows, findings, strict=True):
            chosen.setdefault(f"{finding.kind}:{row['stated_by_index']}", (row, finding))
        digested = digest(body_for(package).text)
        for row, finding in chosen.values():
            cases.append(
                _case(
                    "document_citations",
                    row,
                    # Rebuilt from the finding and the fixture's own text.
                    ("budget_volume", package, digested, finding.kind, finding.target_key, str(finding.span_start)),
                )
            )
    return cases


# The second PDF-only family: two bounded page ranges of two Senate volumes.
# ---------------------------------------------------------------------------


def _senate_expenditure_cases() -> list[ShapedCase]:
    """Every ruled row of both fixtures, with the identity rebuilt from the extraction.

    ``tests/test_senate_expenditures.py`` owns the fixture reading and the
    measured pins; this reuses it so the generic loop and the pins read one set
    of bytes.  All 114 rows run, not a selection: the whole point of the
    identity here is that a page, a table ordinal and a row ordinal are unique
    across two volumes that carry the same printed grid, and a bounded sample
    would not test that.
    """
    from tests.test_senate_expenditures import BOTH_GRIDS, SUMMARY_ONLY, identities_for, rows_for

    cases: list[ShapedCase] = []
    for fixture in (SUMMARY_ONLY, BOTH_GRIDS):
        rows, identities = rows_for(fixture), identities_for(fixture)
        for row, identity in zip(rows, identities, strict=True):
            cases.append(_case("senate_expenditures", row, identity))
    return cases


# ---------------------------------------------------------------------------
# The A8 laws tables and the A9 rosters: real captures, one law per row.
# ---------------------------------------------------------------------------


#: Public Law 119-1 (S. 5) is the same law as the retained BILLSTATUS fixture
#: and the retained USLM fixture, so the citation join runs between two real
#: captures of one law.
_LAW_RECORD = json.loads((FIXTURES / "listings/congress-law-119-1.json").read_text())
_LAW_USLM_BYTES = (FIXTURES / "uslm/plaw-119publ1.xml").read_bytes()


def _law_uslm():
    from spicy_docs.sources.govinfo.uslm import (
        PublicLawSelection,
        public_law_xml_locator,
        validate_public_law_xml,
    )

    selection = PublicLawSelection(119, "public", 1)
    return validate_public_law_xml(_LAW_USLM_BYTES, selection=selection, final_url=public_law_xml_locator(selection))


def _laws_cases() -> list[ShapedCase]:
    """The A8 tables: the laws list, the OLRC per-Congress rows, one act's Table III."""
    from spicy_docs.schemas.law_tables import shape_law, shape_law_code_section, shape_law_section, shape_table3_record
    from spicy_docs.sources.govinfo.law_text import read_law_sections
    from spicy_docs.sources.govinfo.uslm import PublicLawSelection, public_law_xml_locator
    from spicy_docs.sources.uscode import parse_table3_page
    from spicy_docs.sources.uscode.classification import parse_classification_table

    observed = "2026-09-19T00:00:00Z"
    cases = [
        _case(
            "laws",
            shape_law(
                _LAW_RECORD,
                _LAW_RECORD["laws"][0],
                uslm=_law_uslm(),
                # The fixture's own digest, computed here so it cannot drift from the file.
                uslm_sha256=digest(_LAW_USLM_BYTES.decode("utf-8")),
                uslm_observed_at=observed,
                uslm_outcome="captured",
            ),
            ("119", "public", "1"),
        )
    ]
    selection = PublicLawSelection(119, "public", 1)
    document = read_law_sections(_LAW_USLM_BYTES, selection=selection, final_url=public_law_xml_locator(selection))
    for seq, section in enumerate(document.sections):
        cases.append(
            _case(
                "law_sections",
                shape_law_section(section, document=document, observed_at=observed),
                ("119-public-1", str(seq)),
            )
        )
    table = parse_classification_table(
        (FIXTURES / "uscode/classification-tbl119pl_2nd-head.htm").read_bytes(), congress=119, session=2
    )
    for record in (table.records[0], next(r for r in table.records if r.link_volume is None)):
        cases.append(
            _case(
                "law_code_sections",
                shape_law_code_section(record, table=table, observed_at=observed),
                ("119", "2", str(record.seq)),
            )
        )
    page = parse_table3_page((FIXTURES / "uscode/table3-111_226-head.htm").read_bytes(), key="111-226")
    for seq, record in enumerate(page.records):
        cases.append(
            _case(
                "table3_records",
                shape_table3_record(record, page=page, seq=seq, observed_at=observed),
                ("111-226", str(seq)),
            )
        )
    return cases


def _roster_cases() -> list[ShapedCase]:
    """The A9 tables: the committee list and its folded detail, and one seat per file spelling."""
    from spicy_docs.schemas.roster_tables import shape_committee, shape_house_assignment, shape_senate_assignment
    from spicy_docs.sources.congress.committee_rosters import (
        house_system_code,
        parse_house_member_data,
        parse_senate_cvc,
    )

    observed = "2026-09-19T00:00:00Z"
    cases = [
        _case(
            "committees",
            shape_committee(
                json.loads((FIXTURES / "listings/congress-committee-list.json").read_text())["committees"][0]
            ),
            ("hsbu00",),
            subcommittees_json=[],
        )
    ]
    list_row = json.loads((FIXTURES / "listings/congress-committee-hsju00-list-row.json").read_text())
    detail = json.loads((FIXTURES / "listings/congress-committee-detail.json").read_text())["committee"]
    folded = shape_committee(list_row, detail)
    cases.append(
        _case(
            "committees",
            folded,
            (folded["system_code"],),
            subcommittees_json=[entry["systemCode"] for entry in detail.get("subcommittees", [])],
            history_json=detail.get("history", []),
        )
    )
    house = parse_house_member_data(
        (FIXTURES / "congress_rosters/memberdata-119-excerpt.xml").read_bytes(), congress=119, session=2
    )
    member = next(m for m in house.members if m.bioguide_id == "B001323")
    cases.append(
        _case(
            "committee_assignments",
            shape_house_assignment(member, member.assignments[0], roster=house, observed_at=observed),
            (str(house.congress), house_system_code(member.assignments[0].code), member.bioguide_id),
        )
    )
    sub_member = next(m for m in house.members if any(a.kind == "subcommittee" for a in m.assignments))
    sub = next(a for a in sub_member.assignments if a.kind == "subcommittee")
    cases.append(
        _case(
            "committee_assignments",
            shape_house_assignment(sub_member, sub, roster=house, observed_at=observed),
            (str(house.congress), sub.system_code, sub_member.bioguide_id),
        )
    )
    senate = parse_senate_cvc((FIXTURES / "congress_rosters/cvc-member-data-excerpt.xml").read_bytes())
    senator = senate.senators[0]
    cases.append(
        _case(
            "committee_assignments",
            shape_senate_assignment(senator, senator.committees[0], congress=119, roster=senate, observed_at=observed),
            ("119", senator.committees[0].system_code, senator.bioguide_id),
        )
    )
    from spicy_docs.schemas.roster_tables import shape_directory_assignment, shape_directory_entry
    from spicy_docs.sources.govinfo.directory_rosters import parse_directory_granule

    joint = parse_directory_granule(
        (FIXTURES / "govinfo_directory/CDIR-2014-02-18-HOUSECOMMITTEES-4.htm").read_bytes(),
        "CDIR-2014-02-18-HOUSECOMMITTEES-4",
        "joint",
    )
    seat = joint.seats[0]
    cases.append(
        _case(
            "committee_assignments",
            shape_directory_assignment(
                seat, congress="113", date_issued="2014-02-18", chamber="house", system_code="jsec00",
                parent_system_code=None, member={"bioguide_id": "B000755"}, rank=1, position="Chair",
                position_basis="printed", observed_at=observed,
            ),
            ("113", "jsec00", "B000755"),
        )
    )  # fmt: skip
    cases.append(
        _case(
            "committee_directory_entries",
            shape_directory_entry(
                congress="113", congress_basis="directory", granule_id=seat.granule_id, line=12, side="minority",
                date_issued="2014-02-18", kind="vacancy", context="Joint Economic Committee", text_printed="Vacant",
                note=None, observed_at=observed,
            ),
            ("113", seat.granule_id, "12", "minority"),
        )
    )  # fmt: skip
    return cases


# ---------------------------------------------------------------------------
# A2 reopened: the hearing-to-bill link table, over both of its sources.
# ---------------------------------------------------------------------------


def _hearing_bill_link_cases() -> list[ShapedCase]:
    """Every column path the link table has, from the retained records themselves.

    Two sources over one hearing, plus the one-to-many hearing on its own, so
    the case set carries a `held_on` row and a `noticed` row, a filled and a
    NULL `event_id`, and all three `evidence_rule` values.
    `tests/test_hearing_bill_links.py` owns the fixture loading and the rules;
    this reuses it so the generic loop and the rule assertions read one set of
    bytes.
    """
    from spicy_docs.interpretation.hearing_bill_links import agenda_links, cover_links
    from spicy_docs.schemas.hearing_bill_link_tables import shape_hearing_bill_link
    from spicy_docs.sources.congress.house_committee_repository import parse_house_committee_meeting
    from tests.test_hearing_bill_links import BOTH, EVENT, FIXTURES, MANY, mods_for

    meeting = parse_house_committee_meeting((FIXTURES / "meeting-115955.xml").read_bytes())
    links = [
        *cover_links(mods_for(MANY)),
        *cover_links(mods_for(BOTH), event_id=EVENT),
        *agenda_links(mods_for(BOTH), meeting),
    ]
    # One case per (source, evidence rule), not one per bill: the generic loop
    # asserts a shape, and `test_every_hearing_bill_link_row_keys_uniquely`
    # below covers identity over the whole set.
    chosen: dict[str, object] = {}
    for link in links:
        chosen.setdefault(f"{link.link_source}:{link.evidence_rule}:{link.event_id is None}", link)
    return [
        _case(
            "hearing_bill_links",
            shape_hearing_bill_link(link, last_modified=OBSERVED_AT),
            # Rebuilt from the finding, never read back out of the row.
            (link.package_id, OBSERVED_AT, link.bill_id, link.link_source),
        )
        for link in chosen.values()
    ]


# ---------------------------------------------------------------------------
# The Regulations.gov tables, over rows the host published.
# ---------------------------------------------------------------------------


#: The id each row of ``regulations_gov_tables/published-rows.json`` was selected by, in file order, written here by
#: hand rather than read back out of the row (the fixture's README states each selection).
_PUBLISHED_REGULATIONS_IDS: dict[str, tuple[str, ...]] = {
    "dockets": ("FAA-2016-6907", "ACF-2007-0125", "ACF-2008-0001"),
    "documents": (
        "FAA-2016-6907-0001",
        "ACF-2015-0002-0331",
        "DOE-HQ-2010-0016-0001",
        "ABMC-2017-0001-0001",
        "ABMC-2005-0001-0001",
        "ACF-2023-0002-0002",
        "BIS-2018-0002-4451",
    ),
    "comments": ("AHRQ-2025-0001-0411", "APHIS-2004-0018-0031"),
}


def _published_regulations_rows() -> dict[str, list[dict[str, str | None]]]:
    return json.loads((FIXTURES / "regulations_gov_tables" / "published-rows.json").read_text(encoding="utf-8"))


#: Contract columns the host has not published yet, per table: until it rewrites the table and the rows are re-read,
#: they are inserted as NULL (unread) at the contract's position, and nothing else is reordered or filled. Empty the
#: entry when the fixture is re-read, so the round-trip holds the published footer again.
_UNPUBLISHED_REGULATIONS_COLUMNS: dict[str, frozenset[str]] = {"comments": frozenset({"subtype", "duplicate_comments"})}


def _regulations_cases() -> list[ShapedCase]:
    """Retained published rows, each as the host's Parquet footer ordered it.

    The host shapes these rows, not a ``shape_*`` here, so the published row is the one under test: the round-trip
    loop compares its column order with the contract's and retains the selected identity. Only the columns named in
    ``_UNPUBLISHED_REGULATIONS_COLUMNS`` are inserted, as NULL; any other column the contract moves, adds or drops and
    the host does not fails there.
    """
    published = _published_regulations_rows()
    assert set(published) == set(_PUBLISHED_REGULATIONS_IDS)
    cases = []
    for table, identities in _PUBLISHED_REGULATIONS_IDS.items():
        pending = _UNPUBLISHED_REGULATIONS_COLUMNS.get(table, frozenset())
        columns = TABLE_CONTRACTS[table].columns
        for row, identity in zip(published[table], identities, strict=True):
            assert set(columns) - set(row) == pending and set(row) <= set(columns)
            assert [c for c in columns if c not in pending] == list(row), f"{table}: published order moved"
            assert columns[len(row) :] == tuple(c for c in columns if c in pending), f"{table}: pending not appended"
            cases.append(_case(table, {c: row.get(c) for c in columns} if pending else row, (identity,)))
    return cases


def _federal_register_cases() -> list[ShapedCase]:
    """A retained Federal Register API record (the SEC comments fixture), through the projection plus the host's ``rin``.

    The identity is the dated record as the fixture states it, written here rather than read back out of the row.
    """
    from spicy_docs.schemas.federal_register import project_federal_register_document

    line = (FIXTURES / "sec_comments" / "federal-register-documents.jsonl").read_text(encoding="utf-8").splitlines()[0]
    record = json.loads(line)["record"]
    columns = TABLE_CONTRACTS["federal_register"].columns
    # The contract inserts the host's ``rin`` ahead of the presidential columns
    # schema 1.2 appended, so shape each row in the contract's own order.
    row = {
        **project_federal_register_document(record),
        "rin": (record.get("regulation_id_numbers") or [None])[0],
    }
    row = {name: row[name] for name in columns}
    # A record read under source schema 1.2, with the Register's regulations.gov link and its correction list.
    body = (FIXTURES / "federal_register_documents" / "fr-shapes-2026-10-03.json").read_bytes()
    linked = next(item for item in json.loads(body)["results"] if item["document_number"] == "2026-12696")
    linked_shaped = {
        **project_federal_register_document(linked),
        "rin": linked["regulation_id_numbers"][0],
    }
    linked_row = {name: linked_shaped[name] for name in columns}
    return [
        _case("federal_register", row, ("2023-15200", "2023-07-18")),
        _case(
            "federal_register",
            linked_row,
            ("2026-12696", "2026-06-24"),
            regulations_dot_gov_info_json=linked["regulations_dot_gov_info"],
            corrections_json=[],
        ),
    ]


def _regulations_attribute_cases() -> list[ShapedCase]:
    """Retained Regulations.gov API detail records, each through its projection; the identity is the record's ``id``."""
    from spicy_docs.schemas.regulations_attribute_tables import (
        project_comment_attributes,
        project_docket_attributes,
        project_document_attributes,
    )

    folder = FIXTURES / "regulations_gov_attributes"
    documents = json.loads((folder / "documents.json").read_text(encoding="utf-8"))
    dockets = json.loads((folder / "dockets.json").read_text(encoding="utf-8"))
    # Comments: the retained Mirrulations comment objects, each read whole.
    comments = [
        json.loads(path.read_text(encoding="utf-8"))["data"]
        for path in sorted((FIXTURES / "regulations_gov_comments").glob("*.source.json"))
    ]
    return (
        [
            _case("document_attributes", project_document_attributes(r["id"], r["attributes"]), (r["id"],))
            for r in documents
        ]
        + [_case("docket_attributes", project_docket_attributes(r["id"], r["attributes"]), (r["id"],)) for r in dockets]
        + [
            _case("comment_attributes", project_comment_attributes(r["id"], r["attributes"]), (r["id"],))
            for r in comments
        ]
    )


def _gao_recommendation_cases() -> list[ShapedCase]:
    """The retained export excerpt's first record; its key digest written here from the number its text states."""
    import hashlib

    from spicy_docs.schemas.gao_recommendation_tables import shape_gao_recommendation
    from spicy_docs.sources.gao.recommendations import parse_recommendations_export

    body = (FIXTURES / "gao_recommendations" / "open-recs-2026-09-28-excerpt.csv").read_bytes()
    export = parse_recommendations_export(body)
    first = export.recommendations[0]
    row = shape_gao_recommendation(first, status_as_of=export.status_as_of, as_of=export.as_of)
    assert first.recommendation.endswith("(Recommendation 4)")
    parts = ("number", "gao-26-108061", "recommendation", "4", "department of state")
    identity = "sha256:" + hashlib.sha256("\x1f".join(parts).encode()).hexdigest()
    return [_case("gao_recommendations", row, (identity,))]


def _gao_decision_cases() -> list[ShapedCase]:
    """B-424129.2 from the retained August 2026 listing page 3, with the outcome its sentence reads as."""
    from spicy_docs.interpretation.gao_decisions import decision_outcome
    from spicy_docs.schemas.gao_decision_tables import shape_gao_decision
    from spicy_docs.sources.gao.month_in_review import GaoListingScope, collect_listing, parse_listing_page

    body = (FIXTURES / "listings" / "gao-month-in-review" / "2026-08-page-3.html").read_bytes()
    page = parse_listing_page(body, scope=GaoListingScope(2026, 8), page_index=3)
    _, decisions, _ = collect_listing([page])
    decision = next(item for item in decisions if item.product_number == "B-424129.2")
    row = shape_gao_decision(decision, outcome=decision_outcome(decision.status))
    assert (row["decision_status"], row["outcome"]) == ("We deny the protest.", "denied")
    return [
        _case(
            "gao_decisions",
            row,
            ("B-424129.2", "https://www.gao.gov/products/b-424129.2"),
            b_numbers_json=["B-424129.2"],
            topics_json=list(decision.topics),
        )
    ]


def _fec_committee_history_cases() -> list[ShapedCase]:
    """The retained cm24 sample's principal campaign committee, read and projected; its identity written here."""
    from rulespec_artifacts import LocalBlobSource

    from spicy_docs.schemas.fec_committee_history import project_committee_master_row
    from spicy_docs.sources.fec.committee_master import HEADER_URL, committee_master_url, iter_committee_master_rows

    folder = FIXTURES / "fec" / "committee_master"
    root = Path(tempfile.mkdtemp())

    def retained(name: str, url: str, representation: str) -> dict:
        raw = (folder / name).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        (root / "sha256").mkdir(exist_ok=True)
        (root / "sha256" / digest).write_bytes(raw)
        return {
            "requestUrl": url,
            "observedAt": "2026-09-27T01:00:00+00:00",
            "responseSha256": f"sha256:{digest}",
            "byteSize": len(raw),
            "representation": representation,
        }

    rows = list(
        iter_committee_master_rows(
            capture=retained("cm24.zip", committee_master_url(2024), "zip"),
            header_capture=retained("cm_header_file.csv", HEADER_URL, "opaque"),
            blob_source=LocalBlobSource(root),
            cycle=2024,
        )
    )
    return [_case("fec_committee_history", project_committee_master_row(rows[2]), ("C00002592", "2024"))]


# ---------------------------------------------------------------------------
# The native legal-reference tables: shaped from retained fragments, and as the host published them.
# ---------------------------------------------------------------------------

_USC_T1_SCOPE = "sha256:d4bb5775a933a894f457eca4fea165ccc9b1c39ec4b50c190833f4508611d8cd"
_USC_T1_INPUT = "sha256:d3228083661e8ad960658907809da6788939a2ebbe3ed48997484bf069004173"
_ECFR_T1_SCOPE = "sha256:ed5b5c65463fa70e2dd026a74046092befaf1b0f546417d3ad8ab0f9e320fd3f"
_ECFR_T1_INPUT = "sha256:fe18aad18e3b6e8fde18478d1f64d946bb9963bb74f1c164183627663c695c72"

#: The identity each row of ``native_legal_references/published-rows.json`` was selected at, in file order, written
#: here by hand rather than read back out of the row (the fixture's README states each selection).
_PUBLISHED_NATIVE_IDS: dict[str, tuple[tuple[str, ...], ...]] = {
    "native_legal_references": (
        *((_USC_T1_SCOPE, _USC_T1_INPUT, index) for index in ("0", "1", "3", "14", "15", "80", "94")),
        (_ECFR_T1_SCOPE, _ECFR_T1_INPUT, "0"),
        (_ECFR_T1_SCOPE, _ECFR_T1_INPUT, "2"),
        (_USC_T1_SCOPE, _USC_T1_INPUT, "71"),
    ),
    "native_legal_reference_reads": ((_USC_T1_SCOPE,), (_ECFR_T1_SCOPE,)),
}


def _published_native_reference_rows() -> dict[str, list[dict[str, str | None]]]:
    return json.loads((FIXTURES / "native_legal_references" / "published-rows.json").read_text(encoding="utf-8"))


def _native_reference_cases() -> list[ShapedCase]:
    """Every observation of the two retained fragments shaped and read, each fragment's read row, then the published rows.

    A shaped row's scope is rebuilt from a preimage written here and its input digest from the fixture's bytes; a
    published row keeps the footer's column order, so a column the contract moves fails the round-trip. The fragments'
    targets are looked up by a stub, since no fixture here holds a target table.
    """
    from functools import partial

    from spicy_docs.interpretation.native_legal_references import interpret_native_references
    from spicy_docs.reading.xml_text import read_xml_text_index
    from spicy_docs.schemas.native_reference_rows import (
        shape_ecfr_note,
        shape_legislative_reference,
        shape_native_reference_read,
        shape_uscode_reference,
        shape_uscode_source_credit,
    )
    from spicy_docs.sources.cfr.authority import scan_ecfr_authority_notes
    from spicy_docs.sources.govinfo.native_references import scan_statute_references
    from spicy_docs.sources.uscode.references import scan_uscode_references
    from tests.test_native_reference_rows import READ_SPAN_COLUMNS, SPAN_COLUMNS, no_target_tables

    cases: list[ShapedCase] = []
    for source_family, fixture, record, preimage, scan, callbacks in (
        (
            "uscode",
            "uscode/title-05-s423.xml",
            "/us/usc/t5/s423",
            b'["uscode","/us/usc/t5/s423",null]',
            scan_uscode_references,
            {"on_reference": shape_uscode_reference, "on_source_credit": shape_uscode_source_credit},
        ),
        (
            "ecfr",
            "cfr/ecfr-authority-title1-part18.xml",
            "retained:part18-fragment",
            b'["ecfr","retained:part18-fragment",null]',
            scan_ecfr_authority_notes,
            {"on_authority": shape_ecfr_note, "on_source": shape_ecfr_note},
        ),
        (
            "statute",
            "uslm/statute-137-excerpt.xml",
            "STATUTE-137",
            b'["statute","STATUTE-137",null]',
            scan_statute_references,
            {"on_reference": partial(shape_legislative_reference, source_family="statute")},
        ),
    ):
        body = (FIXTURES / fixture).read_bytes()
        scope = "sha256:" + hashlib.sha256(preimage).hexdigest()
        input_sha256 = "sha256:" + hashlib.sha256(body).hexdigest()
        text_index = read_xml_text_index(body, source_family=source_family)
        context = {"source_record_key": record, "input_sha256": input_sha256, "source_locator": f"retained:{fixture}"}
        rows: list[dict[str, Any]] = []

        def admit(shaper, rows=rows, context=context, text_index=text_index):
            return lambda observation: rows.append(
                shaper(
                    observation,
                    occurrence_index=len(rows),
                    text_span=text_index.span_for_xpath(observation.element.source_xpath),
                    **context,
                )
            )

        scan(body, **{name: admit(shaper) for name, shaper in callbacks.items()})
        read = interpret_native_references(
            rows,
            resolve=no_target_tables,
            text_indexes={(scope, input_sha256): text_index},
        )
        cases += [_case("native_legal_references", row, (scope, input_sha256, str(i))) for i, row in enumerate(read)]
        row = shape_native_reference_read(
            source_family=source_family,
            source_record_key=record,
            edition=None,
            input_sha256=input_sha256,
            source_locator=f"retained:{fixture}",
            source_bytes=len(body),
            occurrence_count=len(rows),
            manifest_sha256="sha256:" + hashlib.sha256(b"retained fragments").hexdigest(),
            text_rendition=text_index.rendition,
            text_offset_unit=text_index.offset_unit,
            text_rendition_sha256=text_index.rendition_sha256,
        )
        cases.append(_case("native_legal_reference_reads", row, (scope,)))
    published = _published_native_reference_rows()
    assert set(published) == set(_PUBLISHED_NATIVE_IDS)
    appended = {
        "native_legal_references": dict.fromkeys(SPAN_COLUMNS),
        "native_legal_reference_reads": dict.fromkeys(READ_SPAN_COLUMNS),
    }
    return cases + [
        _case(table, {**row, **appended[table]}, identity)
        for table, identities in _PUBLISHED_NATIVE_IDS.items()
        for row, identity in zip(published[table], identities, strict=True)
    ]


def _source_occurrence_cases() -> list[ShapedCase]:
    from spicy_docs.schemas.bill_tables import shape_bill_cosponsor
    from spicy_docs.schemas.legislator_tables import shape_member_party_affiliation
    from spicy_docs.sources.congress.bill_status import BillIdentity, parse_bill_status
    from spicy_docs.sources.legislators import parse_legislators

    body = (FIXTURES / "govinfo_bills/status-118hr1-cosponsors.xml").read_bytes()
    status = parse_bill_status(body, identity=BillIdentity(118, "hr", 1))
    row = shape_bill_cosponsor(status, cosponsor_index=0)
    result = [_case("bill_cosponsors", row, ("118-hr-1", status.input_sha256, "0"))]
    body = (FIXTURES / "legislators/legislators-historical-excerpt.json").read_bytes()
    roster = parse_legislators(body, max_bytes=len(body))
    member = roster.by_bioguide["T000254"]
    row = shape_member_party_affiliation(
        member, term_index=3, affiliation_index=0, input_sha256=roster.input_sha256, observed_at=OBSERVED_AT
    )
    result.append(_case("member_party_affiliations", row, (member.bioguide, roster.input_sha256, "3", "0")))
    return result


def _scorecard_cases() -> list[ShapedCase]:
    """Synthetic publisher-shaped rows; original third-party captures remain private.

    Exercise the actual source row builder and full bundle validator. Expected
    identities come from the fixture inputs, independently of the resulting rows.
    This checks table wiring, not qualification of a live publisher.
    """
    from tests.test_scorecards_common import bundle

    shaped = bundle()
    document = shaped.primary
    shaped.add(
        "scorecard_methodologies",
        document,
        "/methods/method-a",
        methodology_id="method-a",
        methodology_text="Synthetic disclosed method",
    )
    shaped.metric(document, "component-a", "Synthetic component", path="/metrics/component-a", primary=False)
    shaped.add(
        "scorecard_metric_components",
        document,
        "/metrics/annual/component-a",
        parent_metric_id="annual",
        component_metric_id="component-a",
    )
    tables = shaped.finish("Complete synthetic fixture scope; not a publisher edition claim").tables
    edition = "synthetic:2025"
    expected = {
        "scorecard_publishers": [("synthetic",)],
        "scorecards": [(edition,)],
        "scorecard_snapshots": [(shaped.snapshot_id,)],
        "scorecard_methodologies": [(edition, "method-a")],
        "scorecard_metrics": [(edition, "annual"), (edition, "component-a")],
        "scorecard_items": [(edition, "item-a")],
        "scorecard_metric_items": [(edition, "annual", "item-a", "participation-a")],
        "scorecard_metric_components": [(edition, "annual", "component-a")],
        "scorecard_members": [(edition, "member-a")],
        "scorecard_member_ratings": [(edition, "annual", "member-a")],
        "scorecard_member_item_results": [(edition, "item-a", "member-a", "result-a")],
    }
    return [
        _case(name, row, identity)
        for name, identities in expected.items()
        for row, identity in zip(tables[name], identities, strict=True)
    ]


def _fec_candidate_history_cases() -> list[ShapedCase]:
    """The retained cn26 sample's first candidate, read and projected; its identity written here."""
    from rulespec_artifacts import LocalBlobSource

    from spicy_docs.schemas.fec_candidate_history import project_candidate_master_row
    from spicy_docs.sources.fec.candidate_master import HEADER_URL, candidate_master_url, iter_candidate_master_rows

    folder = FIXTURES / "fec" / "candidate_master"
    root = Path(tempfile.mkdtemp())

    def retained(name: str, url: str, representation: str) -> dict:
        raw = (folder / name).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        (root / "sha256").mkdir(exist_ok=True)
        (root / "sha256" / digest).write_bytes(raw)
        return {
            "requestUrl": url,
            "observedAt": "2026-09-29T01:00:00+00:00",
            "responseSha256": f"sha256:{digest}",
            "byteSize": len(raw),
            "representation": representation,
        }

    rows = list(
        iter_candidate_master_rows(
            capture=retained("cn26.zip", candidate_master_url(2026), "zip"),
            header_capture=retained("cn_header_file.csv", HEADER_URL, "opaque"),
            blob_source=LocalBlobSource(root),
            cycle=2026,
        )
    )
    return [_case("fec_candidate_history", project_candidate_master_row(rows[0]), ("H0AL01055", "2026"))]


def all_cases() -> list[ShapedCase]:
    cases = (
        _source_occurrence_cases()
        + _billstatus_only_cases()
        + _amendment_cases()
        + _press_release_cases()
        + _house_floor_cases()
        + _vote_cases()
        + _legislator_cases()
        + _report_cases()
        + _congress_index_cases()
        + _laws_cases()
        + _roster_cases()
        + _document_citation_cases()
        + _budget_volume_cases()
        # --- B4: the CBO cost-estimate index, off the same BILLSTATUS document. ---
        + _cost_estimate_cases()
        + _feed_item_cases()
        + _archive_card_cases()
        # --- The build order's step 4: the Senate expenditure tables. ---
        + _senate_expenditure_cases()
        + _hearing_bill_link_cases()
        + _regulations_cases()
        + _federal_register_cases()
        + _regulations_attribute_cases()
        + _fec_committee_history_cases()
        + _native_reference_cases()
        + _gao_recommendation_cases()
        + _gao_decision_cases()
        + _fec_candidate_history_cases()
        + _scorecard_cases()
    )
    if engine_available():
        cases = _family_cases() + cases
    return cases


CASES = all_cases()


# ---------------------------------------------------------------------------
# Loop 1: every contract is internally consistent.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("contract", TABLE_CONTRACTS.values(), ids=lambda c: c.name)
def test_every_contract_is_internally_consistent(contract: TableContract) -> None:
    assert contract.name == contract.name.lower()
    assert len(set(contract.columns)) == len(contract.columns)
    assert set(contract.identity) <= set(contract.columns)
    assert contract.version_column is None or contract.version_column in contract.columns
    assert set(contract.descriptions) == set(contract.columns)
    assert contract.grain.strip()


def test_the_registry_is_keyed_by_each_contracts_own_name() -> None:
    assert all(name == contract.name for name, contract in TABLE_CONTRACTS.items())


def test_a_contract_that_names_a_column_it_does_not_have_refuses() -> None:
    with pytest.raises(TableContractError, match="identity column"):
        table_contract(
            "broken", grain="x.", identity=("missing",), version_column=None, columns={"present": "A column."}
        )
    with pytest.raises(TableContractError, match="version column"):
        table_contract(
            "broken", grain="x.", identity=("present",), version_column="missing", columns={"present": "A column."}
        )
    with pytest.raises(TableContractError, match="snake_case"):
        table_contract("Broken", grain="x.", identity=("a",), version_column=None, columns={"a": "A column."})


def test_at_joined_spells_a_composite_reversibly_and_refuses_what_it_cannot() -> None:
    from spicy_docs.schemas.tables import at_joined_key, federal_register_record_key

    assert at_joined_key(("119-hr-1", "ih", "govinfo", "3")) == "119-hr-1@ih@govinfo@3"
    # The Register's sealed spelling is the same bytes for its two components.
    assert at_joined_key(("00-111", "2000-01-18")) == federal_register_record_key(("00-111", "2000-01-18"))
    for parts, refusal in (
        (("only",), "composite identity"),
        (("a", ""), "empty identity component"),
        (("a@b", "c"), "holding '@'"),
        (("a", "b@"), "holding '@'"),
    ):
        with pytest.raises(TableContractError, match=refusal):
            at_joined_key(parts)
    with pytest.raises(TableContractError, match="spells a composite identity"):
        table_contract(
            "broken", grain="x.", identity=("a",), version_column=None, columns={"a": "A."}, key_spelling=AT_JOINED_KEY
        )
    row = dict.fromkeys(TABLE_CONTRACTS["fec_committee_history"].columns)
    row.update(committee_id="C00@1", cycle="2024")
    with pytest.raises(TableContractError, match="holding '@'"):
        TABLE_CONTRACTS["fec_committee_history"].spelled_key(row)


def test_a_key_spelling_refuses_what_it_cannot_spell() -> None:
    """``value/1`` spells one non-empty component; anything else refuses, at construction or per row."""
    two = {"a": "A column.", "b": "B column."}
    with pytest.raises(TableContractError, match="one-column identity"):
        table_contract(
            "broken", grain="x.", identity=("a", "b"), version_column=None, columns=two, key_spelling=VALUE_KEY
        )
    with pytest.raises(TableContractError, match="unknown key spelling"):
        table_contract("broken", grain="x.", identity=("a",), version_column=None, columns=two, key_spelling="value/2")
    undeclared = table_contract("plain", grain="x.", identity=("a",), version_column=None, columns=two)
    with pytest.raises(TableContractError, match="declares no key spelling"):
        undeclared.spelled_key({"a": "x", "b": None})
    with pytest.raises(TableContractError, match="one-column identity"):
        value_key(("x", "y"))

    documents = TABLE_CONTRACTS["documents"]
    row = dict.fromkeys(documents.columns)
    with pytest.raises(TableContractError, match="is null"):
        documents.spelled_key(row)
    row["document_id"] = ""
    with pytest.raises(TableContractError, match="empty"):
        documents.spelled_key(row)


@pytest.mark.parametrize("contract", TABLE_CONTRACTS.values(), ids=lambda c: c.name)
def test_a_single_column_identity_declares_value_1_and_a_composite_declares_none_yet(contract: TableContract) -> None:
    """DocSpec keys an admitted table only on a spelling this package declares (its decision 0007, ruling R6).

    A one-column identity is spelled as its value. A composite waits for a declared spelling, because one DocSpec
    chose would flip every occurrence and Engine id when this package later declared its own. The Federal Register keeps
    the spelling DocSpec's decision 0003 already sealed; a composite whose components can never hold ``@`` declares
    ``at-joined/1``, and each such declaration is listed here by name.
    """
    declared = {
        "federal_register": FEDERAL_REGISTER_RECORD_KEY,
        "bill_sections": AT_JOINED_KEY,
        "fec_committee_history": AT_JOINED_KEY,
        "fec_candidate_history": AT_JOINED_KEY,
        "native_legal_references": AT_JOINED_KEY,
        "house_floor_entries": AT_JOINED_KEY,
        "house_floor_links": AT_JOINED_KEY,
    }
    expected = VALUE_KEY if len(contract.identity) == 1 else declared.get(contract.name)
    assert contract.key_spelling == expected


# ---------------------------------------------------------------------------
# Loop 2: every shaped row round-trips through its own column tuple.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=lambda case: f"{case.contract.name}:{'|'.join(case.identity)}")
def test_every_shaped_row_round_trips_through_its_column_tuple(case: ShapedCase) -> None:
    contract, row = case.contract, case.row
    assert tuple(row) == contract.columns
    assert all(
        value is None or isinstance(value, str) for c, value in row.items() if contract.column_type(c) == "VARCHAR"
    )
    assert contract.key(row) == case.identity
    if contract.key_spelling == VALUE_KEY:
        # The member key DocSpec would admit is the rebuilt identity itself, byte for byte.
        assert contract.spelled_key(row) == case.identity[0]
    if contract.key_spelling == AT_JOINED_KEY:
        # The composite key is the rebuilt identity joined by "@", and splitting on "@" recovers it exactly.
        assert contract.spelled_key(row) == "@".join(case.identity)
        assert tuple(contract.spelled_key(row).split("@")) == case.identity
    # Every *_json column reads back as JSON (json.loads raises otherwise), and
    # the ones this case names read back as the record's own value.
    for column, value in row.items():
        if column.endswith("_json") and value is not None:
            json.loads(value)
    for column, expected in case.json_columns.items():
        assert json.loads(row[column]) == expected
    assert contract.checked(row) is row
    short = {name: value for name, value in row.items() if name != contract.columns[-1]}
    with pytest.raises(TableContractError):
        contract.checked(short)


def test_the_fixtures_reach_every_registered_contract() -> None:
    """A contract with no shaped row is a contract nothing has ever filled."""
    if not engine_available():
        pytest.skip("needs the 'bill-diff' extra: uv sync --extra bill-diff")
    covered = {case.contract.name for case in CASES}
    assert covered == set(TABLE_CONTRACTS)


# ---------------------------------------------------------------------------
# Loop 3: identity is unique over the fixtures.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted({case.contract.name for case in CASES}))
def test_identity_is_unique_over_the_fixtures(name: str) -> None:
    contract = TABLE_CONTRACTS[name]
    keys = [contract.key(case.row) for case in CASES if case.contract.name == name]
    assert len(set(keys)) == len(keys)


def test_every_citation_row_of_both_reports_keys_uniquely() -> None:
    """The loops above carry a bounded selection; identity has to hold over all of them.

    Both prints name the same bill many times -- CRPT-118hrpt968 names 179
    distinct bills in 267 mentions -- so this is what proves the span belongs
    in the identity rather than beside it.
    """
    from tests.test_citations import DENSE, TRUNCATED

    contract = TABLE_CONTRACTS["document_citations"]
    for package in (DENSE, TRUNCATED):
        _, rows, _, _ = _activity_rows(package)
        keys = [contract.key(contract.checked(row)) for row in rows]
        assert len(set(keys)) == len(keys) > 250


def test_a_multi_part_report_is_one_row_per_part_and_its_blocks_key_under_their_part() -> None:
    """CRPT-119hrpt455's two parts are two report rows, and block 0 of each is its own section row (decision 29).

    The record is the publisher's; each part row reuses the captured CRPT body under that part, since the contract
    reads the part off the acquisition result and nothing off the bytes.
    """
    package = "CRPT-119hrpt455"
    mods_bytes = (FIXTURES / f"govinfo_bodies/mods-{package}.xml").read_bytes()
    mods = validate_package_mods(
        mods_bytes, package=package, final_url=package_mods_locator(package), max_bytes=1_000_000
    )
    template = _package_body(package)
    reports, sections = TABLE_CONTRACTS["committee_reports"], TABLE_CONTRACTS["report_sections"]
    rows = [
        reports.checked(
            shape_committee_report(
                replace(template, mods=mods, part=part, body=replace(template.body, part_id=part.part_id)),
                bill_id=f"119-hr-{part.primary_bill.number}",
            )
        )
        for part in mods.parts
    ]
    assert [reports.key(row) for row in rows] == [
        (package, f"{package}-pt1", template.summary.last_modified),
        (package, f"{package}-pt2", template.summary.last_modified),
    ]
    assert [row["part_number"] for row in rows] == ["1", "2"]
    # A body naming no part would shape a NULL half-identity, which a merge drops without a word.
    with pytest.raises(ValueError, match="names no report part"):
        shape_committee_report(replace(template, part=None))
    block = parse_agency_blocks("SECTION 1. SHORT TITLE.\n\nThis Act may be cited.")[0]
    keys = [
        sections.key(
            sections.checked(
                shape_report_section(block, package_id=package, part_id=part.part_id, seq=0, last_modified=OBSERVED_AT)
            )
        )
        for part in mods.parts
    ]
    assert len(set(keys)) == 2


#: Columns the host adds to each Regulations.gov table, which the extract does not produce.
_REGULATIONS_HOST_COLUMNS: dict[str, frozenset[str]] = {
    "dockets": frozenset(),
    "documents": frozenset({"pdf_extraction_results_json"}),
    "comments": frozenset({"pdf_extraction_results_json"}),
}


def test_each_regulations_gov_table_publishes_its_extract_columns_in_the_extract_order() -> None:
    """Each published table is the extract's columns in the extract's order plus the host's own.

    A host column keeps the position it was appended at, so an extract column appended later (``comments.subtype``)
    follows it; the host column's order is otherwise the extract's.
    """
    for record_type in RECORD_TYPES.values():
        contract = TABLE_CONTRACTS[record_type.name]
        host = _REGULATIONS_HOST_COLUMNS[record_type.name]
        assert set(contract.columns) - set(record_type.schema) == host
        assert tuple(c for c in contract.columns if c not in host) == tuple(record_type.schema)


def test_the_published_document_row_is_the_extract_of_its_captured_record() -> None:
    """The keyed API detail of FAA-2016-6907-0001 (2026-09-14) and the host's published row (2026-09-28) agree on every
    column ``DOCUMENT.extract`` fills from the detail, each spelled through ``text``; the host's appended column is NULL.

    Two acquisitions of one record by different routes, the API and the host's Mirrulations ETL, so agreement shows the
    host publishes the extract's values unreformatted, not a row agreeing with itself. ``attachment_records_json`` is
    not from the detail: the host read the document's attachment relationship, which this capture lacks, so its
    published value is the records list, one of them withheld with no file formats.
    """
    record = json.loads((FIXTURES / "listings" / "regulations-gov-document-detail.json").read_text(encoding="utf-8"))
    extracted = {column: text(value) for column, value in DOCUMENT.extract(record).items()}
    (published,) = (
        row for row in _published_regulations_rows()["documents"] if row["document_id"] == "FAA-2016-6907-0001"
    )
    assert extracted["attachment_records_json"] is None  # No related response was read here.
    records = json.loads(published["attachment_records_json"])
    assert [(r["type"], r["attributes"]["restrictReasonType"]) for r in records] == [
        ("attachments", None),
        ("attachments", "Confidential Business Information"),
    ]
    from_detail = extracted.keys() - {"attachment_records_json"}
    assert {column: published[column] for column in from_detail} == {
        column: extracted[column] for column in from_detail
    }
    assert published.keys() - extracted.keys() == {"pdf_extraction_results_json"}
    assert published["pdf_extraction_results_json"] is None


def test_every_hearing_bill_link_row_keys_uniquely_and_the_sources_do_not_collide() -> None:
    """The bounded selection above keeps one row per rule; identity holds over all of them.

    Seven of the eight bills here are stated by both sources, which is the
    agreement this table exists to keep: with the source in the identity they
    are fourteen rows, and without it they would be seven, with one source's
    evidence overwriting the other's.
    """
    from spicy_docs.interpretation.hearing_bill_links import agenda_links, cover_links
    from spicy_docs.schemas.hearing_bill_link_tables import shape_hearing_bill_link
    from spicy_docs.sources.congress.house_committee_repository import parse_house_committee_meeting
    from tests.test_hearing_bill_links import BOTH, EVENT, FIXTURES, mods_for

    contract = TABLE_CONTRACTS["hearing_bill_links"]
    mods = mods_for(BOTH)
    meeting = parse_house_committee_meeting((FIXTURES / "meeting-115955.xml").read_bytes())
    links = (*cover_links(mods, event_id=EVENT), *agenda_links(mods, meeting))
    keys = [contract.key(contract.checked(shape_hearing_bill_link(link, last_modified=OBSERVED_AT))) for link in links]
    assert len(set(keys)) == len(keys) == 16
    assert len({(package, bill) for package, _modified, bill, _ in keys}) == 9


# ---------------------------------------------------------------------------
# Loop 4: every column has a description.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("contract", TABLE_CONTRACTS.values(), ids=lambda c: c.name)
def test_every_column_is_described_in_one_sentence(contract: TableContract) -> None:
    for column in contract.columns:
        sentence = contract.descriptions[column]
        assert sentence.strip(), column
        assert sentence.rstrip().endswith("."), column


#: The page that lists every contract: one table row each, stating its grain, identity and version column.
TABLES_PAGE = Path(__file__).parent.parent / "docs" / "tables.md"


def _tables_page_rows() -> dict[str, list[str]]:
    """Each row of the page's ``## The tables`` list, by the table it names, as its stripped cells."""
    section = TABLES_PAGE.read_text(encoding="utf-8").split("\n## The tables\n", 1)[1].split("\n## ", 1)[0]
    rows: dict[str, list[str]] = {}
    for line in section.splitlines():
        if line.startswith("| `"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            name = cells[0].strip("`")
            assert name not in rows, f"docs/tables.md lists {name} twice"
            rows[name] = cells
    return rows


def test_every_contract_has_its_row_on_the_tables_page() -> None:
    """A registered table missing from the page, or a row whose grain, identity or version column is not its
    contract's, fails here instead of going stale (``federal_register`` and ``fec_committee_history`` did)."""
    rows = _tables_page_rows()
    assert set(rows) == set(TABLE_CONTRACTS)
    for name, cells in rows.items():
        contract = TABLE_CONTRACTS[name]
        identity = ", ".join(f"`{column}`" for column in contract.identity)
        version = "none" if contract.version_column is None else f"`{contract.version_column}`"
        assert cells[1:4] == [contract.grain, identity, version], name


#: Where each table's values are produced, so a description naming one can be
#: held to it.  Every registered contract needs an entry: a new table has to say
#: which code fills it before its prose can be checked at all.
SOURCE = Path(__file__).parent.parent / "src" / "spicy_docs"
FILLED_BY: dict[str, tuple[str, ...]] = {
    **{
        name: ("schemas/house_floor_tables.py", "sources/congress/house_floor.py")
        for name in ("house_floor_feeds", "house_floor_entries", "house_floor_links")
    },
    "law_sections": ("schemas/law_tables.py", "sources/govinfo/law_text.py"),
    "fec_candidate_history": ("schemas/fec_candidate_history.py", "sources/fec/candidate_master.py"),
    "gao_decisions": (
        "schemas/gao_decision_tables.py",
        "sources/gao/month_in_review.py",
        "sources/gao/decision_pages.py",
        "interpretation/gao_decisions.py",
        "interpretation/gao_decision_outcomes.json",
    ),
    **{name: ("schemas/scorecard_tables.py", "sources/scorecards/common.py") for name in SCORECARD_TABLES},
    "bill_cosponsors": ("schemas/bill_tables.py", "sources/congress/bill_status.py"),
    "member_party_affiliations": ("schemas/legislator_tables.py", "sources/legislators.py"),
    "congress_bills": ("schemas/bill_tables.py", "interpretation/bill_stage.py", "interpretation/money_bills.py"),
    "bill_actions": ("schemas/bill_tables.py", "interpretation/bill_stage.py"),
    "bill_committees": ("schemas/bill_tables.py", "interpretation/money_bills.py"),
    "bill_committee_activities": ("schemas/bill_tables.py", "sources/congress/bill_status.py"),
    "bill_publisher_summaries": ("schemas/bill_tables.py",),
    "bill_versions": (
        "schemas/bill_version_tables.py",
        "interpretation/version_kind.py",
        "sources/congress/bill_versions.py",
        "extraction/gpo_normalize.py",
    ),
    "bill_sections": ("schemas/bill_version_tables.py",),
    "section_diffs": ("schemas/bill_diff_tables.py", "interpretation/section_diff.py"),
    "section_diff_items": ("schemas/bill_diff_tables.py", "interpretation/section_diff.py"),
    "financial_changes": ("schemas/bill_diff_tables.py", "interpretation/section_diff.py"),
    "section_classifications": ("schemas/bill_model_tables.py", "interpretation/section_classification.py"),
    "bill_summaries": ("schemas/bill_model_tables.py", "interpretation/bill_summaries.py"),
    "diff_summaries": ("schemas/bill_model_tables.py", "interpretation/bill_summaries.py"),
    "public_activity_events": ("schemas/activity_events.py",),
    "amendments": ("schemas/congress_activity_tables.py",),
    "press_releases": (
        "schemas/congress_activity_tables.py",
        "sources/congress/press_releases.py",
        "interpretation/release_matching.py",
    ),
    "roll_call_votes": (
        "schemas/congress_activity_tables.py",
        "sources/congress/votes.py",
        "interpretation/vote_matching.py",
    ),
    "member_votes": ("schemas/congress_activity_tables.py", "sources/congress/votes.py"),
    "members": ("schemas/legislator_tables.py", "sources/legislators.py"),
    "member_terms": ("schemas/legislator_tables.py", "sources/legislators.py"),
    "committee_reports": (
        "schemas/committee_report_tables.py",
        "sources/govinfo/bodies.py",
        # B4: the CBO estimate columns appended to the package row.
        "interpretation/cbo_estimates.py",
    ),
    "committee_report_cbo_letters": ("schemas/committee_report_tables.py", "interpretation/cbo_estimates.py"),
    "report_sections": ("schemas/committee_report_tables.py", "sources/agency_reports/report_blocks.py"),
    "hearing_transcripts": (
        "schemas/committee_report_tables.py",
        "sources/govinfo/bodies.py",
        "sources/congress/listing.py",
    ),
    # Wave 2, gaps A5, A7 and A10: the Congress.gov index tables.
    "house_communications": (
        "schemas/congress_index_tables.py",
        "interpretation/communication_rin.py",
        "sources/congress/record_communications.py",
    ),
    "committee_meetings": ("schemas/congress_index_tables.py",),
    "record_issues": ("schemas/congress_index_tables.py",),
    "treaties": ("schemas/congress_index_tables.py",),
    "nominations": ("schemas/congress_index_tables.py",),
    "laws": ("schemas/law_tables.py", "sources/govinfo/uslm.py"),
    "law_code_sections": ("schemas/law_tables.py", "sources/uscode/classification.py"),
    "table3_records": ("schemas/law_tables.py",),
    "committees": ("schemas/roster_tables.py",),
    "committee_assignments": ("schemas/roster_tables.py", "sources/congress/committee_rosters.py"),
    "committee_directory_entries": ("schemas/roster_tables.py", "sources/govinfo/directory_rosters.py"),
    # The rollup's build order, step 1: the shared link table over the densest
    # PDF-only family.
    "bill_committee_actions": ("schemas/bill_action_tables.py", "interpretation/bill_actions.py"),
    "document_citations": ("schemas/document_citation_tables.py", "interpretation/citations.py"),
    "house_activity_reports": (
        "schemas/document_citation_tables.py",
        "interpretation/citations.py",
        "sources/govinfo/bodies.py",
    ),
    # The revised build order's first family (B4): the budget volumes.
    "budget_volumes": (
        "schemas/budget_volume_tables.py",
        "interpretation/citations.py",
        "sources/govinfo/bodies.py",
    ),
    # The build order's step 4: the ruled-table contract over the Secretary of
    # the Senate's expenditure volumes.
    "senate_expenditures": ("schemas/senate_expenditure_tables.py",),
    # A2 reopened: one row per (hearing, bill, source), from two readers.
    "hearing_bill_links": (
        "schemas/hearing_bill_link_tables.py",
        "interpretation/hearing_bill_links.py",
        "sources/congress/house_committee_repository.py",
    ),
    # B4: the index CBO's own wall denies, read keyless out of BILLSTATUS and out of CBO's own per-Congress feed, which
    # a host reads for every Congress and merges.
    "cbo_cost_estimates": (
        "schemas/cost_estimate_tables.py",
        "sources/congress/bill_status.py",
        "sources/cbo.py",
    ),
    # Round 5: the same feed, every item, shaped in the pass that reads the feed's estimate rows.
    "cbo_feed_items": ("schemas/cost_estimate_tables.py", "sources/cbo.py", "interpretation/bill_family.py"),
    "cbo_estimate_cards": ("schemas/cbo_estimate_cards.py", "sources/cbo.py", "sources/cbo_pdf_cards.py"),
    # The host shapes these through its copy of the extract here and fills its text columns itself; ``_evidence`` adds
    # the rows it published and removes the contracts' own sentences.
    "dockets": ("schemas/regulations.py",),
    "documents": ("schemas/regulations.py",),
    "federal_register": ("schemas/federal_register.py", "sources/federal_register/native.py"),
    "document_attributes": ("schemas/regulations_attribute_tables.py",),
    "docket_attributes": ("schemas/regulations_attribute_tables.py",),
    "comment_attributes": ("schemas/regulations_attribute_tables.py",),
    "fec_committee_history": ("schemas/fec_committee_history.py", "sources/fec/committee_master.py"),
    "comments": ("schemas/regulations.py",),
    # Shaped and read here, with the host's target lookup inside target_candidates_json; ``_evidence`` adds the rows
    # the host published and removes the contracts' own sentences.
    "native_legal_references": (
        "schemas/native_reference_rows.py",
        "schemas/text_spans.py",
        "interpretation/native_legal_references.py",
        "sources/uscode/references.py",
        "sources/cfr/authority.py",
        "sources/congress/native_references.py",
        "sources/govinfo/native_references.py",
        "reading/xml_observations.py",
        "reading/xml_text.py",
    ),
    "native_legal_reference_reads": (
        "schemas/native_reference_rows.py",
        "schemas/text_spans.py",
        "reading/xml_text.py",
    ),
    "gao_recommendations": ("schemas/gao_recommendation_tables.py", "sources/gao/recommendations.py"),
}

#: A value a description names in backticks.  Prose that says a column carries
#: ``full_text_slug_empty_body`` is a claim about the data, and this is where it is
#: held to one: the string has to appear in the code that fills that column.
_BACKTICKED = re.compile(r"`([^`]+)`")


def test_every_contract_declares_where_its_values_come_from() -> None:
    assert set(FILLED_BY) == set(TABLE_CONTRACTS)


def _without_contract_prose(source: str) -> str:
    """``source`` with every contract's grain and column sentences removed, so a sentence cannot be its own evidence.

    The parser joins an implicitly concatenated literal into one constant, so each sentence is found whole.
    """
    prose = {contract.grain for contract in TABLE_CONTRACTS.values()}
    prose |= {sentence for contract in TABLE_CONTRACTS.values() for sentence in contract.descriptions.values()}
    segments = [
        ast.get_source_segment(source, node)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in prose
    ]
    for segment in segments:
        source = source.replace(segment, "")
    return source


def _evidence(contract: TableContract) -> str:
    """What a value a description names must appear in: the code that fills the table.

    For a table whose published rows are retained -- the Regulations.gov tables, which the host shapes, and the native
    legal-reference tables, whose lookup outcomes it supplies -- the contracts' own sentences are removed from the code,
    and the published rows stand beside it.
    """
    sources = [(SOURCE / path).read_text() for path in FILLED_BY[contract.name]]
    published = {**_published_regulations_rows(), **_published_native_reference_rows()}
    if contract.name not in published:
        return "\n".join(sources)
    rows = json.dumps(published[contract.name], ensure_ascii=False)
    return "\n".join([*map(_without_contract_prose, sources), rows])


def _unevidenced(contract: TableContract) -> list[str]:
    """Every ``column: value`` a description names in backticks that nothing filling the table produces."""
    evidence = _evidence(contract)
    return [
        f"{column}: {value}"
        for column in contract.columns
        for value in _BACKTICKED.findall(contract.descriptions[column])
        if value not in evidence
    ]


@pytest.mark.parametrize("contract", TABLE_CONTRACTS.values(), ids=lambda c: c.name)
def test_a_description_that_names_a_value_names_one_the_code_produces(contract: TableContract) -> None:
    """The floor under the data dictionary: a named value has to exist somewhere.

    A grep, deliberately: it cannot prove the column carries the value on any
    given row, only that the string is not invented. That is enough to catch the
    failure that matters here -- a sentence that survives a rename, or names a
    value a reader will then look for and never find. For a table shaped here the
    module read also holds the table's sentences, so a value named only in prose
    passes (``docs/tables.md``, "What the tests do not establish").
    """
    assert _unevidenced(contract) == []


def test_the_value_check_would_notice_an_invented_value() -> None:
    """The check above passes trivially if nothing is ever named, or if a sentence vouches for itself; prove neither
    where the check claims it."""
    filled = _evidence(TABLE_CONTRACTS["bill_versions"])
    assert "full_text_slug_empty_body" in filled
    assert "full_text_slug_empty_bodies" not in filled
    dockets = TABLE_CONTRACTS["dockets"]
    phrase = "sorts as it reads"
    assert phrase in dockets.descriptions["modify_date"] and phrase in (SOURCE / "schemas/regulations.py").read_text()
    assert phrase not in _evidence(dockets)
    invented = replace(dockets, descriptions={**dockets.descriptions, "rin": "Carries `Not Assigned` or `Unassigned`."})
    assert _unevidenced(invented) == ["rin: Unassigned"]


# ---------------------------------------------------------------------------
# The helpers the shapers lean on, checked directly.
# ---------------------------------------------------------------------------


def test_the_publishers_titles_and_related_bills_reach_their_own_columns() -> None:
    """H.R. 300 is the one captured status carrying both ``<titles>`` and ``<relatedBills>``."""
    identity = BillIdentity(119, "hr", 300)
    status = status_for("status-119hr300.xml", identity)
    row = family(BillFamilyCapture(status=status, observed_at=OBSERVED_AT), diff=False).bills[0]

    short = next(entry for entry in status.titles if entry.title_type == "Short Title(s) as Introduced")
    official = next(entry for entry in status.titles if entry.title_type == "Official Title as Introduced")
    # The short title is the short-title entry, not the first entry (a Display
    # Title here) and not the official one, which is a sentence.
    assert row["short_title"] == short.title
    assert row["short_title"] != official.title
    assert row["short_title"] != status.titles[0].title_type

    assert row["related_bill_count"] == str(len(status.related_bills))
    related = json.loads(row["related_bills_json"])
    assert [entry["number"] for entry in related] == [entry.number for entry in status.related_bills]
    # The publisher's relationship details are nested, not a JSON document
    # quoted inside a JSON document.
    assert related[0]["relationship_details"] == [{"identifiedBy": "CRS", "type": "Related bill"}]


BILL_STAGE_FIXTURES = FIXTURES / "bill_stage"


def test_a_short_title_for_portions_of_the_bill_is_not_the_bills_short_title() -> None:
    """H.R. 6719 lists first, newest stage first, a Senate-reported title for portions ("Stop Sextortion Act"); the
    bill's own short title, which its display title and the reported print carry, is "James T. Woods Act"."""
    identity = BillIdentity(119, "hr", 6719)
    status = parse_bill_status((BILL_STAGE_FIXTURES / "BILLSTATUS-119hr6719.xml").read_bytes(), identity=identity)
    assert status.titles[0].title_type == "Short Title(s) as Reported to Senate for portions of this bill"
    row = family(BillFamilyCapture(status=status, observed_at=OBSERVED_AT), diff=False).bills[0]
    display = next(entry.title for entry in status.titles if entry.title_type == "Display Title")
    assert row["short_title"] == display == "James T. Woods Act"


def test_a_measure_whose_short_titles_all_name_portions_has_no_short_title() -> None:
    """Every spelling of a portions type is skipped, the oldest included; a whole-measure title after them is kept."""
    from spicy_docs.schemas.bill_tables import _short_title

    def title(text: str, kind: str) -> SimpleNamespace:
        return SimpleNamespace(title=text, title_type=kind)

    portions = [
        title("Part One Act", "Short Title(s) as Introduced for portions of this bill"),
        title("Part Two Act", "Short Titles as Passed Senate for portions of this bill"),
        title("Part Three Act", "Other Short Titles for portions of a bill"),
        title("To do several things.", "Official Title as Introduced"),
    ]
    assert _short_title(portions) is None
    assert _short_title([*portions, title("Whole Act", "Short Title(s) as Introduced")]) == "Whole Act"


def test_every_portions_title_type_the_users_guide_lists_is_skipped() -> None:
    """The guide's table 6 is the publisher's own vocabulary; its spellings are not the XML's, so both are held."""
    from spicy_docs.schemas.bill_tables import PORTION_SHORT_TITLE_TYPES

    guide = (FIXTURES / "billstatus_codes" / "guide-2026-08-03.md").read_text()
    table = guide[guide.index("# 6. Title Type Possible Values") :]
    listed = {
        cells[2].strip()
        for line in table.splitlines()
        if (cells := line.split("|")) and len(cells) > 3 and "portions" in cells[2]
    }
    assert len(listed) == 8
    assert listed <= PORTION_SHORT_TITLE_TYPES
    assert all("portions of" in kind for kind in PORTION_SHORT_TITLE_TYPES)


def test_member_key_prefers_the_id_the_file_states_over_a_crosswalked_one() -> None:
    """A Senate bioguide comes from the crosswalk, so it cannot be the identity.

    The failure this precedence prevents: a member the crosswalk misses on one
    run and resolves on the next would get ``name:...`` once and a bioguide
    once -- one member's vote as two permanent rows.  The LIS id is on the page
    either way.
    """

    @dataclass(frozen=True, slots=True)
    class _Member:
        bioguide_id: str | None
        lis_id: str | None
        name: str

    senate = _Member(bioguide_id="M000133", lis_id="S1234", name="Murray (D-WA)")
    unresolved = replace(senate, bioguide_id=None)
    house = _Member(bioguide_id="C000266", lis_id=None, name="Cole")
    neither = _Member(bioguide_id=None, lis_id=None, name="Nobody")

    # The Senate member keys the same whether or not the crosswalk resolved.
    assert member_key(senate) == member_key(unresolved) == "lis:S1234"
    assert member_key(house) == "C000266"
    assert member_key(neither) == "name:Nobody"

    # And on the captured Senate file, with the drift made real: the same 99
    # votes read twice, once with a crosswalk and once without.  The crosswalk
    # resolves 3 of the 99 bioguide ids, and not one key moves.
    body = (FIXTURES / "congress_votes/senate-vote-119-1-00001.xml").read_bytes()
    locator = VoteLocator(chamber="senate", congress=119, session=1, roll_number=1)
    crosswalk = parse_legislators(
        (FIXTURES / "legislators/legislators-current-excerpt.json").read_bytes(), max_bytes=8_000_000
    )
    without = parse_senate_vote(body, locator)
    with_ids = parse_senate_vote(body, locator, crosswalk)

    resolved = [shape_member_vote(member, vote=with_ids) for member in with_ids.member_votes]
    unresolved = [shape_member_vote(member, vote=without) for member in without.member_votes]
    assert len(resolved) == 99
    assert sum(row["bioguide_id"] is not None for row in unresolved) == 0
    assert sum(row["bioguide_id"] is not None for row in resolved) == 3
    assert [row["member_key"] for row in resolved] == [row["member_key"] for row in unresolved]
    assert all(row["member_key"].startswith("lis:") for row in resolved)
    assert len({row["member_key"] for row in resolved}) == len(resolved)


def test_a_typed_column_takes_only_its_own_python_value() -> None:
    from datetime import UTC, date, datetime, timedelta, timezone

    from spicy_docs.schemas.tables import COLUMN_TYPES, table_contract

    typed = dict(
        zip(("flag", "small", "big", "ratio", "day", "local", "moment", "tags"), COLUMN_TYPES[1:], strict=True)
    )
    columns = {name: f"The {name}." for name in ("id", "note", *typed)}
    contract = table_contract(
        "typed", grain="One thing.", identity=("id",), version_column=None, columns=columns, types=typed
    )
    good = {
        "id": "a",
        "note": "n",
        "flag": False,
        "small": -(2**31),
        "big": 2**63 - 1,
        "ratio": 0.5,
        "day": date(2026, 9, 26),
        "local": datetime.fromisoformat("2026-09-26T12:00:00"),
        "moment": datetime(2026, 9, 26, tzinfo=UTC),
        "tags": ["x", "y"],
    }
    assert contract.checked(good) is good
    assert contract.checked(good | {"tags": ["x", None, "x"]})["tags"] == ["x", None, "x"]
    nulls = dict.fromkeys(good)
    assert contract.checked(nulls) is nulls  # NULL is a value of every type; identity is key()'s check
    assert [contract.column_type(c) for c in columns] == list(COLUMN_TYPES[:1] + COLUMN_TYPES)
    wrongs = (
        ("note", 1),
        ("flag", "true"),
        ("flag", 1),
        ("small", True),
        ("small", 2**31),
        ("big", 2**63),
        ("ratio", 1),
        ("day", datetime(2026, 9, 26, tzinfo=UTC)),
        ("local", datetime(2026, 9, 26, tzinfo=UTC)),
        ("moment", datetime.fromisoformat("2026-09-26T00:00:00")),
        ("moment", datetime(2026, 9, 26, tzinfo=timezone(timedelta(hours=-4)))),
        ("moment", "2026-09-26T00:00:00Z"),
        ("tags", ("x",)),
    )
    for column, wrong in wrongs:
        with pytest.raises(TableContractError, match=f"column {column!r} is"):
            contract.checked({**good, column: wrong})
    with pytest.raises(TableContractError, match="identity column 'id' is int, not str"):
        contract.key({**good, "id": 1})


@pytest.mark.parametrize(
    ("types", "refusal"),
    [
        ({"elsewhere": "BOOLEAN"}, "typed column 'elsewhere' is not a column"),
        ({"note": "FLOAT"}, "type must be one of"),
        ({"note": "VARCHAR"}, "type must be one of"),
        ({"id": "INTEGER"}, "identity column 'id' must be VARCHAR"),
        ({"tags_json": "VARCHAR[]"}, "VARCHAR\\[\\] column 'tags_json' must not be named"),
        ({"tags_json": "BOOLEAN"}, "BOOLEAN column 'tags_json' must not be named"),
        ([("note", "BOOLEAN")], "types must map columns to types"),
    ],
)
def test_a_type_map_refuses_what_it_cannot_mean(types: Any, refusal: str) -> None:
    from spicy_docs.schemas.tables import table_contract

    columns = {name: f"The {name}." for name in ("id", "note", "tags_json")}
    with pytest.raises(TableContractError, match=refusal):
        table_contract("typed", grain="One thing.", identity=("id",), version_column=None, columns=columns, types=types)


def test_a_null_identity_part_refuses_rather_than_keying_on_none() -> None:
    contract = TABLE_CONTRACTS["bill_publisher_summaries"]
    row = dict.fromkeys(contract.columns)
    row["bill_id"] = "119-hr-1"
    with pytest.raises(TableContractError, match="is null"):
        contract.key(row)


def test_one_truth_value_has_one_spelling_everywhere() -> None:
    from spicy_docs.schemas.tables import flag, text

    assert text(True) == flag(True) == "true"
    assert text(False) == flag(False) == "false"
    assert text(None) is flag(None) is None


def test_a_word_diff_over_the_cap_is_truncated_and_says_so() -> None:
    from spicy_docs.schemas.bill_diff_tables import _capped_json

    entries = tuple(f"token-{index}" for index in range(5_000))
    whole, truncated = _capped_json(entries, 10_000_000)
    assert truncated is False
    assert json.loads(whole) == list(entries)

    capped, truncated = _capped_json(entries, 1_000)
    assert truncated is True
    kept = json.loads(capped)
    assert kept == list(entries[: len(kept)])
    assert len(capped.encode("utf-8")) <= 1_000
    assert _capped_json(None, 1_000) == (None, None)


def test_the_gpo_cleanup_record_reaches_the_version_row() -> None:
    """``cleanup_json`` is processing provenance, and it has to survive shaping."""
    if not engine_available():
        pytest.skip("needs the 'bill-diff' extra: uv sync --extra bill-diff")
    from spicy_docs.schemas.bill_version_tables import shape_bill_version

    pages = json.loads((FIXTURES / "gpo_pdf_text/BILLS-119hr4727ih.json").read_text())
    _, record = normalize_gpo_pages(pages)
    printing = replace(captured_pair_capture().versions[0], cleanup=record, document=None)
    row = shape_bill_version(
        printing,
        identity=HR6028,
        kind=_KindStub(),
        kind_label="Full bill text",
        kind_warning=None,
    )
    assert row["cleanup_line_numbers"] == ("true" if record.line_numbers else "false")
    assert row["cleanup_hyphen_rejoins"] == str(record.hyphen_rejoin_count)
    # Field parity, not just page numbers: every GpoPageCleanup field has to
    # survive `_page_cleanup`, so a field added to the dataclass and never
    # wired into the shaper is caught here rather than silently dropped.
    field_names = {field.name for field in fields(GpoPageCleanup)}
    expected_pages = [{name: getattr(page, name) for name in field_names} for page in record.pages]
    assert json.loads(row["cleanup_json"]) == expected_pages
    assert TABLE_CONTRACTS["bill_versions"].checked(row) is row


def _printing(source: object) -> Any:
    """A listed printing with no body read, stated as supplied by ``source``."""
    from spicy_docs.interpretation.bill_family import BillVersionCapture
    from spicy_docs.sources.congress.bill_status import BillTextVersion

    version = BillTextVersion("Enrolled Bill", "", (), None)
    return BillVersionCapture(version=version, version_code="enrolled-bill", source=source)


@pytest.mark.parametrize("source", ["congress", "govinfo", "govinfo-pdf", "upload"])
def test_the_version_writer_writes_each_of_the_contracts_sources_as_given(source: str) -> None:
    from spicy_docs.schemas.bill_version_tables import BILL_VERSION_SOURCES, shape_bill_version

    assert source in BILL_VERSION_SOURCES and len(BILL_VERSION_SOURCES) == 4
    row = shape_bill_version(_printing(source), identity=HR6028, kind=_KindStub())
    assert row["source"] == source
    assert TABLE_CONTRACTS["bill_versions"].checked(row) is row


@pytest.mark.parametrize(
    "source",
    ["printing:8e57b369ae69518dafaef1fab68f93ccf48dc06968666e7c25b2d2beaf5af5a9", "scanned-fax", "GovInfo", "", None],
)
def test_the_version_writer_refuses_a_source_outside_the_contracts_values(source: object) -> None:
    """A fifth value is stopped where it enters, with the readers' own ``ValueError``, not when a later reader meets the
    row. No ``TableContractError``: the family build files that as one refused row and publishes a short table."""
    from spicy_docs.schemas.bill_version_tables import shape_bill_version

    with pytest.raises(ValueError, match="must state its source") as refusal:
        shape_bill_version(_printing(source), identity=HR6028, kind=_KindStub())
    assert repr(source) in str(refusal.value)
    assert not isinstance(refusal.value, TableContractError)


def test_every_section_row_carries_the_congress_its_bill_id_names() -> None:
    """``congress`` is a function of the identity, which stays as it was, so a row can live in one per-Congress file."""
    if not engine_available():
        pytest.skip("needs the 'bill-diff' extra: uv sync --extra bill-diff")
    rows = [case.row for case in CASES if case.contract.name == "bill_sections"]
    assert rows
    assert [row["congress"] for row in rows] == [row["bill_id"][: row["bill_id"].index("-")] for row in rows]
    assert TABLE_CONTRACTS["bill_sections"].identity == ("bill_id", "version_code", "source", "seq")


@pytest.mark.parametrize(("bill", "congress"), [("99-hr-1", "99"), ("119-hr-1", "119"), ("1000-sjres-12", "1000")])
def test_a_section_of_any_congress_carries_its_whole_prefix(bill: str, congress: str) -> None:
    """The fixtures are all three-digit Congresses, where a fixed-width slice would pass as well."""
    from spicy_docs.schemas.bill_version_tables import shape_bill_section

    node = SimpleNamespace(
        body_text="Sec. 1.",
        match_path=("sec. 1",),
        display_path=("Sec. 1",),
        element_id="id1",
        section_number="1",
        header_text="Short title",
        display_text="Sec. 1.",
        division_label=None,
        division_key=None,
        body_index=0,
    )
    row = shape_bill_section(
        node, bill_id=bill, version_code="introduced-in-house", source="govinfo", seq=0, version_date=None
    )
    assert (bill_congress(bill), row["congress"]) == (congress, congress)
    assert TABLE_CONTRACTS["bill_sections"].checked(row) is row


@pytest.mark.parametrize("key", ["", "119", "hr-1", "x119-hr-1", "١١٩-hr-1", "-hr-1"])
def test_a_bill_key_that_names_no_congress_refuses(key: str) -> None:
    with pytest.raises(TableContractError, match="does not begin with a Congress"):
        bill_congress(key)


@dataclass(frozen=True, slots=True)
class _KindStub:
    kind: str = "full_text"
    rule: str = "full_text_slug"
    section_count: int | None = None
    body_bytes: int | None = None


def test_an_activity_subject_id_is_the_versions_own_published_key() -> None:
    if not engine_available():
        pytest.skip("needs the 'bill-diff' extra: uv sync --extra bill-diff")
    tables = modelled_family()
    versions = {joined(TABLE_CONTRACTS["bill_versions"].key(row)) for row in tables.bill_versions}
    events = activity_events(
        snapshot_from_rows(),
        snapshot_from_rows(bills=tables.bills, bill_versions=tables.bill_versions),
        detected_at=OBSERVED_AT,
    )
    subjects = {row["subject_id"] for row in events if row["event_type"] == "version_added"}
    assert subjects == versions


def test_the_family_tables_and_the_registry_agree_on_names() -> None:
    """Every ``BillFamilyTables`` field is a registered table, under the same name."""
    names = {"congress_bills" if field == "bills" else field for field in ROW_TABLES}
    assert names <= set(TABLE_CONTRACTS)


def test_a_vote_id_and_a_release_id_are_stable_functions_of_their_parts() -> None:
    key = BillIdentity(119, "hr", 1)
    assert bill_id(key) == "119-hr-1"
    assert press_release_id("house", "https://x.invalid/a") == press_release_id("house", "https://x.invalid/a")
    assert press_release_id("house", "https://x.invalid/a") != press_release_id("senate", "https://x.invalid/a")

    @dataclass(frozen=True, slots=True)
    class _Key:
        congress: int = 119
        chamber: str = "house"
        session: int = 1
        roll_number: int = 23

    assert vote_id(_Key()) == "119-house-1-23"


def test_every_reference_names_a_registered_table_by_its_identity():
    from spicy_docs.schemas import TABLE_CONTRACTS

    references = [(c.name, r) for c in TABLE_CONTRACTS.values() for r in c.references]
    assert references, "the registry declares its cross-table references"
    for name, reference in references:
        parent = TABLE_CONTRACTS[reference.parent_table]
        assert reference.parent_columns == parent.identity, name
        assert set(reference.child_columns) <= set(TABLE_CONTRACTS[name].columns), name
    # The bridges DocSpec and Search read first.
    from spicy_docs.schemas import Reference

    for child in ("documents", "comments"):
        assert Reference(("docket_id",), "dockets", ("docket_id",)) in TABLE_CONTRACTS[child].references


def test_a_reference_must_name_its_own_columns_one_per_parent_column():
    import pytest

    from spicy_docs.schemas.tables import Reference, TableContractError, table_contract

    with pytest.raises(TableContractError, match="one child column per parent column"):
        Reference(("a", "b"), "parents", ("id",))
    with pytest.raises(TableContractError, match="are not columns"):
        table_contract(
            "children",
            grain="One row.",
            identity=("id",),
            version_column=None,
            columns={"id": "An id."},
            references=(Reference(("parent_id",), "parents", ("id",)),),
        )


def test_the_federal_register_contract_is_the_projection_plus_the_hosts_rin():
    """One column list: the published table is the projection's columns and the host's derived ``rin``."""
    from spicy_docs.schemas import TABLE_CONTRACTS
    from spicy_docs.schemas.federal_register import FEDERAL_REGISTER_COLUMNS, project_federal_register_document

    contract = TABLE_CONTRACTS["federal_register"]
    # Schema 1.2 (2026-10-20) appended ``president_json``, ``disposition_notes`` and
    # ``executive_order_notes`` to the projection; the contract appends them in turn,
    # after the host's ``rin``, so no column the table already published moves.
    appended = ("president_json", "disposition_notes", "executive_order_notes")
    assert FEDERAL_REGISTER_COLUMNS[-len(appended) :] == appended
    assert contract.columns == (*FEDERAL_REGISTER_COLUMNS[: -len(appended)], "rin", *appended)
    assert tuple(project_federal_register_document({})) == FEDERAL_REGISTER_COLUMNS
    assert contract.identity == ("document_number", "publication_date")
    # The spelling DocSpec's decision 0003 already sealed, so admitted Federal Register identities do not move.
    from spicy_docs.sources.federal_register.native import federal_register_source_record_id

    record = {"document_number": "00-111", "publication_date": "2000-01-18"}
    row = {**dict.fromkeys(contract.columns), **record}
    assert contract.spelled_key(row) == federal_register_source_record_id(record) == "00-111@2000-01-18"
    assert contract.key_spelling == "federal-register-source-record-id/1"  # DocSpec's recorded id and version
    # A number alone is not the dated identity, so no table references it; the host's joins watch fr_doc_num.
    assert not any(ref.parent_table == "federal_register" for c in TABLE_CONTRACTS.values() for ref in c.references)


def test_the_attribute_projections_type_what_the_publisher_states() -> None:
    from datetime import UTC, datetime

    from spicy_docs.schemas.regulations_attribute_tables import project_document_attributes

    rows = {
        case.row.get("document_id") or case.row.get("docket_id"): case.row for case in _regulations_attribute_cases()
    }
    cftc, epa = rows["CFTC-2026-0925-0001"], rows["EPA-HQ-OW-2008-0465-1709"]
    assert cftc["effective_date"] == datetime(2026, 5, 11, 4, tzinfo=UTC)
    assert (cftc["topics"], cftc["within_comment_period"], cftc["page_count"]) == (["Seals and Insignia"], False, 0)
    assert (epa["authors"], epa["author_date"]) == (["USEPA"], datetime(2009, 11, 5, 19, 18, tzinfo=UTC))
    assert rows["DOT-OST-2000-8082-0016"]["city"] == "Washington"
    assert rows["DOS-2026-0760"]["keywords"] == ["Rulemaking", "Request for comments", "arms export"]
    stated = {r["id"]: r for r in json.loads((FIXTURES / "regulations_gov_attributes" / "documents.json").read_text())}
    assert (
        json.loads(epa["display_properties_json"])
        == stated["EPA-HQ-OW-2008-0465-1709"]["attributes"]["displayProperties"]
    )

    refused = (
        ("receiveDate", "2025-06-25"),
        ("receiveDate", "2025-06-25T04:00:00+00:00"),
        ("receiveDate", "2025-06-25T04:00:00.5Z"),
        ("receiveDate", "2021-02-30T00:00:00Z"),
        ("receiveDate", "\uff12\uff10\uff12\uff11-01-01T00:00:00Z"),
        ("openForComment", "true"),
        ("openForComment", 1),
        ("pageCount", 2**31),
        ("topics", ["a", 1]),
        ("cfrPart", ["40", "41"]),
        ("cfrPart", 40),
        ("displayProperties", "labels"),
    )
    for attribute, stated in refused:
        with pytest.raises(TableContractError):
            project_document_attributes("X-1", {attribute: stated})
    for key in (None, ""):
        with pytest.raises(TableContractError):
            project_document_attributes(key, {})  # type: ignore[arg-type]


def test_each_attribute_column_is_its_api_attribute_in_snake_case_in_attribute_order() -> None:
    from spicy_docs.schemas.regulations_attribute_tables import attribute_of

    for name in ("document_attributes", "docket_attributes", "comment_attributes"):
        columns = TABLE_CONTRACTS[name].columns[1:]
        attributes = [attribute_of(column) for column in columns]
        # DocSpec's exporter names a column from its attribute this way; the projection reads the attribute back.
        assert [
            re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", a).lower() + ("_json" if c.endswith("_json") else "")
            for a, c in zip(attributes, columns, strict=True)
        ] == list(columns)
        if name != "comment_attributes":  # frozen as first published, then appended (test_comment_attributes)
            assert attributes == sorted(attributes)


def test_the_attribute_contracts_are_the_lanes_column_list() -> None:
    """The members are exported to the DocSpec lane's list, so each contract must match it column for column: name,
    order, type, identity, key spelling, reference and grain. Descriptions may differ: the list's capture counts are not
    carried into the contracts."""
    lane = json.loads((FIXTURES / "regulations_gov_attributes" / "contract-columns-v2.json").read_text())
    for table in lane["tables"]:
        contract = TABLE_CONTRACTS[table["name"]]
        assert [(c["name"], c["type"]) for c in table["columns"]] == [
            (column, contract.column_type(column)) for column in contract.columns
        ]
        assert (list(contract.identity), contract.key_spelling, contract.grain) == (
            table["identity"],
            table["key_spelling"],
            table["grain"],
        )
        (reference,) = contract.references
        assert (reference.parent_table, reference.parent_columns) == (
            table["reference"]["table"],
            (table["reference"]["column"],),
        )
