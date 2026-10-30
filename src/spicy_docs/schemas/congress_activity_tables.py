"""``amendments``, ``press_releases``, ``roll_call_votes`` and ``member_votes``, each identity a correction the
placement study called for.

``amendments`` keys on the amendment's own publisher identity rather than the amended bill's; ``press_releases`` keys on
``sha256(chamber, link)`` because BillTrax's 255-byte URL prefix collided on long paths; ``roll_call_votes`` folds the
Clerk's and Senate's count names onto four published columns (:data:`TALLY_COLUMNS`).  ``member_votes`` keys on the
file-stated ``member_key``, not the bioguide, because a Senate bioguide comes from the crosswalk and roughly four of
ninety-nine voters on any one roll call do not resolve.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from types import MappingProxyType
from typing import Any

from spicy_docs.schemas.congress_index_tables import nomination_id
from spicy_docs.schemas.tables import (
    VALUE_KEY,
    Reference,
    Row,
    digest,
    flag,
    joined,
    json_column,
    natural_key,
    table_contract,
    text,
)
from spicy_docs.schemas.tables import bill_id as bill_key

_DOCUMENT_PART_SPLIT_RE = re.compile(r"[-/.]")
_DOCUMENT_PN_PREFIX_RE = re.compile(r"^pn\s*", re.IGNORECASE)


def document_nomination_id(
    doc_type: object,
    number: object,
    doc_congress: object,
    vote_congress: object = None,
) -> str | None:
    """Canonical ``nomination_id`` for a Senate ``PN`` document entry, or ``None``."""
    if not isinstance(doc_type, str) or doc_type.strip().upper() != "PN":
        return None
    if isinstance(number, bool) or number is None:
        return None
    raw_number = _DOCUMENT_PN_PREFIX_RE.sub("", str(number).strip())
    if not raw_number:
        return None
    effective_congress = doc_congress if doc_congress not in (None, "") else vote_congress
    parts = _DOCUMENT_PART_SPLIT_RE.split(raw_number)
    if len(parts) == 1:
        return nomination_id(effective_congress, parts[0], None)
    if len(parts) == 2:
        return nomination_id(effective_congress, parts[0], parts[1])
    return None

AMENDMENTS = table_contract(
    "amendments",
    references=(Reference(("sponsor_bioguide_id",), "members", ("bioguide_id",)),),
    grain="One row per amendment, as the Congress.gov amendment list route states it.",
    identity=("congress", "amendment_type", "amendment_number"),
    version_column="update_date",
    columns={
        "amendment_id": "Natural key: congress, lowercase amendment type and number joined with hyphens.",
        "congress": "The numbered Congress this amendment belongs to.",
        "amendment_type": "The publisher's amendment type, lowercased (samdt, hamdt, suamdt).",
        "amendment_number": "The amendment's number within its Congress and type.",
        "purpose": "The publisher's stated purpose of the amendment.",
        "description": "The publisher's description of the amendment.",
        "proposed_date": "The date the amendment was proposed, where the publisher states one.",
        "submitted_date": "The date the amendment was submitted, where the publisher states one.",
        "chamber": "The chamber the amendment was offered in.",
        "update_date": "The publisher's updateDate; the merge prefers the larger value.",
        "latest_action_date": "Date of the publisher's latestAction entry on this amendment.",
        "latest_action_text": "Text of the publisher's latestAction entry on this amendment.",
        "sponsor_bioguide_id": "Bioguide id of the first sponsor the publisher lists.",
        "sponsor_full_name": "Full name of that sponsor, exactly as the publisher spells it.",
        "sponsor_party": (
            "The sponsor's party as the list route states it: a one-letter code (D, R, I); NULL for the House "
            "amendments the Rules Committee sponsors, which name no party."
        ),
        "amended_bill_id": "Natural key of the bill this amendment amends, where it amends a bill.",
        "amended_amendment_id": "Natural key of the amendment this amendment amends, where it amends one.",
        "url": "The publisher's own URL for this amendment.",
    },
)

PRESS_RELEASES = table_contract(
    "press_releases",
    references=(Reference(("bill_id",), "congress_bills", ("bill_id",)),),
    grain="One row per item in one appropriations committee press-release feed capture.",
    identity=("release_id",),
    version_column="observed_at",
    key_spelling=VALUE_KEY,
    columns={
        "release_id": "Digest of the chamber and the item's full link; replaces a truncated-URL unique key.",
        "chamber": "Which committee feed this item came from.",
        "feed_url": "The feed address the capture requested.",
        "channel_title": "The channel title, which is also the proof the requested feed answered.",
        "channel_link": "The channel link, checked against the publisher's own host.",
        "channel_description": "The channel description as the publisher wrote it.",
        "channel_language": "The channel language tag.",
        "channel_copyright": "The channel copyright line, which only the Senate feed states.",
        "channel_docs": "The channel docs URL, which only the Senate feed states.",
        "channel_last_build_date": "The channel lastBuildDate, which only the Senate feed states.",
        "channel_ttl": "The channel ttl: the publisher's own polling contract.",
        "channel_skip_days": "The channel skipDays, unit-separator joined; NULL where the channel states none.",
        "channel_skip_hours": "The channel skipHours, unit-separator joined; NULL where the channel states none.",
        "item_index": "Zero-based position of this item in the captured channel.",
        "title": "The item title in full, never truncated to a display length.",
        "link": "The item's full link.",
        "guid": "The item's guid, where it carries one.",
        "guid_is_permalink": "The guid's isPermaLink, defaulting to true when the attribute is absent.",
        "description": "The item's raw HTML description exactly as the publisher wrote it, untruncated.",
        "description_text": "That description read as plain text, not a truncated excerpt.",
        "description_chars": "Character length of description_text.",
        "pub_date": "The item's pubDate exactly as the publisher spelled it, wrong zone abbreviation included.",
        "pub_date_instant": (
            "That pubDate parsed to an instant under RFC 822's fixed abbreviation table.  A zone label is taken at "
            "its word: the Senate feed stamps `EST` all year, so a summer release reads -05:00, an hour off its "
            "clock time."
        ),
        "author": "The item's author, which the Senate feed states as a shared mailbox.",
        "creator": "The item's dc:creator, which the House feed states as a named staffer.",
        "categories_json": "Every category the item lists, as a JSON array.",
        "enclosure_url": "The enclosure URL, where the item carries one.",
        "enclosure_length": "The enclosure length in bytes, where the item states one.",
        "enclosure_type": "The enclosure media type, where the item states one.",
        "observed_at": "When the feed was captured; the merge prefers the larger value.",
        "bill_id": "The bill this release names, where a bill-number pattern matched.",
        "match_rule": (
            "Which release-matching rule fired: a rule's name where it found a bill, `unmatched` where the matching "
            "pass ran and found none; NULL where no matching pass ran, which says nothing about whether the release "
            "names a bill."
        ),
        "matched_field": "Which field the mention was found in; the Senate feed can only ever match on title.",
        "matched_text": "The exact text that matched, so a false positive is readable from the row.",
    },
)

#: Each publisher's own count name, folded onto the four published columns.
#: The Clerk says ``not-voting-total`` and the Senate says ``absent`` for the
#: same bucket; the published column is ``not_voting``, and ``RollCallVote.tallies``
#: still carries whichever word the publisher used, so nothing is lost by the
#: fold -- it is stated here rather than left to a reader to guess.
TALLY_COLUMNS: Mapping[str, str] = MappingProxyType(
    {
        "yea-total": "yea",
        "yeas": "yea",
        "nay-total": "nay",
        "nays": "nay",
        "present-total": "present",
        "present": "present",
        "not-voting-total": "not_voting",
        "absent": "not_voting",
    }
)

ROLL_CALL_VOTES = table_contract(
    "roll_call_votes",
    references=(Reference(("bill_id",), "congress_bills", ("bill_id",)),),
    grain="One row per roll call: the publisher's own tally, and the bill it refers to.",
    identity=("congress", "chamber", "session", "roll_number"),
    version_column="vote_date",
    columns={
        "vote_id": "Natural key: congress, chamber, session and roll number joined with hyphens.",
        "congress": "The numbered Congress the roll call belongs to.",
        "chamber": "house or senate.",
        "session": "The session number within that Congress.",
        "roll_number": "The roll-call number within that session.",
        "vote_date": "The chamber's literal date; sorts as text, not by time (see `vote_day`).",
        "source_url": "The publisher's own URL for this roll call.",
        "question": "The question put to the chamber, as the publisher states it.",
        "result": "The stated result of the roll call.",
        "yea": "Yea votes, from the Clerk's yea-total or the Senate's yeas; a blank Senate count reads 0 (see present).",
        "nay": "Nay votes, from the Clerk's nay-total or the Senate's nays; a blank Senate count reads 0 (see present).",
        "present": (
            "Present votes, as each publisher counts them. A Senate count element the file leaves empty or omits "
            "(`<present/>`) reads 0, which is what the Senate means by it: 119-senate-1-15 states 50 yeas, 50 nays "
            "and empty present and absent, 100 positions."
        ),
        "not_voting": (
            "Members not voting: the Clerk's not-voting-total, or the Senate's absent, folded to one column. A blank "
            "Senate `<absent/>` reads 0, as for present."
        ),
        "tallies_json": (
            "The overall totals the publisher stated, under the publisher's own names, as a JSON object; the "
            "Clerk's totals by party are party_totals_json. Candidate elections keep literal choice labels here and "
            "leave the four ordinary tally columns NULL."
        ),
        "member_vote_count": "How many member positions the file carried; the member_votes row count for this roll call.",
        "bill_id": (
            "The bill this roll call refers to: from a bill action's recorded-vote reference, a vote-list reference, "
            "or the vote file's own statement of its measure."
        ),
        "match_rule": (
            "Which vote-matching rule named that bill: bill_action_recorded_vote (the bill's own action records this "
            "roll call), house_vote_legislation (Congress.gov's House vote list), vote_file_legislation (the vote file "
            "names the bill: the Clerk's legis-num, or the Senate's document or amended document), or unmatched."
        ),
        "match_action_index": "Position of the action whose recordedVote named this roll call, where one did.",
        "match_url": "The reference URL the match was read from.",
        "conflict_count": "How many later references disagreed with the one that won; kept, never dropped.",
        "tally_kind": "positions for ordinary totals, candidates for native named-choice totals; NULL on legacy or linkage-only rows.",
        "documents_json": "Ordered Senate document objects with native congress, type, number, nomination_id, name, title and short_title; [] for captured votes without documents, NULL for legacy or linkage-only rows. Numbers retain publisher spelling, including nomination suffixes; nomination_id carries {congress}-pn-{number}[-{part}] on PN documents and NULL otherwise.",
        "amendments_json": "Ordered Senate amendment objects with native number, to_amendment_number, to_amendment_to_amendment_number, to_document_number, to_document_short_title and purpose; [] for captured votes without amendments, NULL for legacy or linkage-only rows. Repeated empty-ID blocks remain separate observations; no document pairing is inferred.",
        "vote_day": (
            "The chamber's own printed vote date as an ISO day (YYYY-MM-DD) in Eastern local time, which sorts where "
            "vote_date does not and is never the UTC day of a Congress.gov recordedVotes date; NULL where the file "
            "prints no date, on linkage-only rows, and on rows published before this column until a host backfills "
            "them."
        ),
        "legis_num": (
            "The Clerk's own legis-num as the House vote file states it (H R 3354, H RES 682, QUORUM); empty when a "
            "captured Clerk file states none; NULL on Senate rows, linkage-only rows and House rows captured before "
            "this column."
        ),
        "clerk_body_element": (
            "Which element of the Clerk's file names the voting body, `committee` or `chamber`; both read "
            "'U.S. House of Representatives', so the element is the fact.  The Clerk files 3,830 of its 22,512 "
            "roll calls of 1990-2026 under <committee>, all from 2007 on: 3,791 amendment votes, 29 motions for "
            "the committee to rise or calls in committee, 5 rulings of the chair, 3 vacated votes and 2 House "
            "questions (a passage, a recommittal).  It calls none a Committee of the Whole vote; that is the "
            "inference.  NULL on Senate rows, linkage-only rows and rows captured before this column."
        ),
        "vote_desc": (
            "The Clerk's own vote-desc as the House vote file states it, most often the measure's title (\"PRECIP "
            "Act\"); 13,780 of the Clerk's 22,512 files of 1990-2026 state one.  On the five roll calls the House "
            "vacated by unanimous consent before recording a position (112-1-484, 112-2-327, 113-2-275, "
            "114-1-300, 114-2-44) it is the file's statement of what happened (\"This vote was vacated by "
            'unanimous consent on 4-Jun-2015."), and the row has zero tallies, member_vote_count 0 and no '
            "member_votes rows.  A vote vacated after its positions were recorded publishes as any other: 110-2-640 "
            '(2008) lists 433 members and says "Proceedings on Roll Call 640 were vacated by unanimous consent."  '
            "Empty when a captured Clerk file states none; NULL on Senate rows, linkage-only rows and House rows "
            "captured before this column."
        ),
        "vote_question_text": (
            "The Senate's full question text as the file states it, the amendment and the measure named in words "
            "(On the Amendment S.Amdt. 2360 to H.R. 1), so it names the amendment voted on even when the "
            "amendment block is empty (119-2-180 and 119-2-182 name SA 5823 only here and in vote_title). Empty "
            "when a captured Senate file states none; NULL on House rows, linkage-only rows and Senate rows "
            "captured before this column."
        ),
        "vote_title": (
            "The Senate's vote title as the file states it (`Amdt. No. 2360, as Amended`). Empty when a captured "
            "Senate file states none; NULL on House rows, linkage-only rows and Senate rows captured before this "
            "column."
        ),
        "majority_requirement": (
            "The majority the Senate file states the question needed: `1/2`, `3/5` or `2/3`. Empty when a captured "
            "Senate file states none; NULL on House rows, linkage-only rows and Senate rows captured before this "
            "column."
        ),
        "modify_date": (
            "The Senate file's own modify_date literal (`July 1, 2025,  12:57 PM`), when the publisher last changed "
            "it; sorts as text. Empty when a captured Senate file states none; NULL on House rows, linkage-only "
            "rows and Senate rows captured before this column."
        ),
        "tie_breaker_by_whom": (
            "Who cast the tie-breaking vote, as the Senate's tie_breaker block names them "
            "(`Vice President of the United States`): the reason a 50-50 roll call reads Agreed to. NULL when the "
            "vote was not tied (the block is present and empty), on House rows, linkage-only rows and Senate rows "
            "captured before this column."
        ),
        "tie_breaker_vote": ("The tie-breaking vote as cast (`Yea`); NULL wherever tie_breaker_by_whom is."),
        "party_totals_json": (
            "The Clerk's totals by party, as a JSON array in the file's order: each object the party as the Clerk "
            "names it (Republican, Democratic, Independent; member_votes.party spells the same parties R, D and I) "
            "and its yea-total, nay-total, present-total and not-voting-total. [] when a captured Clerk file states "
            "none (a Speaker election). NULL on Senate rows, whose files state none; on linkage-only rows; and on "
            "House rows captured before this column until they are read again."
        ),
    },
)

MEMBER_VOTES = table_contract(
    "member_votes",
    references=(Reference(("bioguide_id",), "members", ("bioguide_id",)),),
    grain="One row per member's position on one roll call.",
    identity=("congress", "chamber", "session", "roll_number", "member_key"),
    version_column="vote_date",
    columns={
        "vote_id": "The roll call this position belongs to, as roll_call_votes keys it.",
        "congress": "The numbered Congress the roll call belongs to.",
        "chamber": "house or senate.",
        "session": "The session number within that Congress.",
        "roll_number": "The roll-call number within that session.",
        "member_key": (
            "The file-stated id: `lis:` plus the LIS id on a Senate record, the bare bioguide id on a House "
            "one, and `name:` plus the publisher's name where the file states neither (every Clerk file of "
            "1990-2002). A Senate bioguide comes from the crosswalk and does not always resolve, so keying on it "
            "would split one member's votes across two rows; an identity column also cannot be null, which the "
            "design's bioguide key would have been. A `name:` key identifies the row within its roll call, not a "
            "person: across 1990-2002 at least 21 of the Clerk's labels name two different members (Jones (NC), "
            "Allen, Schiff, Wilson, McHugh, Smith (WA)...), so a person is the host's crosswalk, never this key. "
            "Congress, member_name, party and state do not identify one either: one Congress can seat a successor "
            "of the same surname, party and state (where the Clerk states bioguide ids, 5 such keys name two: 109th "
            "Matsui D-CA, 110th Carson D-IN, 112th Payne D-NJ, 117th Letlow R-LA, 119th Grijalva D-AZ; in 1990-2002 "
            "the 105th's Capps and Bono (CA) and the 107th's Shuster (PA) show it as a gap inside the Congress), so "
            "the crosswalk adds vote_date, checked against each member's service dates."
        ),
        "bioguide_id": (
            "The voting member's bioguide id: stated by the publisher on a House row (the Clerk's name-id, from "
            "2003), and filled by the host's crosswalk at merge time on a Senate row, whose file states only lis_id "
            "(members.lis_id resolves it); NULL where neither supplies one."
        ),
        "lis_id": "The voting member's Senate LIS id, which only the Senate file carries.",
        "member_name": "The member's name exactly as the roll-call source spells it.",
        "party": "The member's party as the roll-call source states it.",
        "state": (
            "The member's state as the roll-call source states it. On a House row `XX` is the Clerk's marking for "
            "the non-voting delegates and the Resident Commissioner, on the roll calls they voted in: 2,169 of the "
            "Clerk's 22,512 of 1990-2026 (1993-1994, 2007-2010, 2019-2020 and from 2022; none in 2021), every one "
            "an amendment vote or a "
            "motion in committee (to rise, to strike or limit debate, a call in committee, a ruling of the chair), "
            "filed under <committee> "
            "(clerk_body_element on roll_call_votes) from 2007 and under <chamber> in 1993-1994.  Kept as "
            "stated, not mapped to a territory."
        ),
        "position": "The member's position exactly as the publisher spelled it (Yea, Aye, Not Voting...).",
        "position_normalized": "That position folded onto yea, nay, present or not_voting; NULL for a named candidate choice.",
        "vote_date": "The chamber's literal date; sorts as text, not by time (see roll_call_votes `vote_day`).",
    },
)


def _amendment_id(congress: object, amendment_type: object, number: object) -> str:
    return natural_key(congress, amendment_type, number)


def _amended(record: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    value = record.get(key)
    return value if isinstance(value, Mapping) else None


def _foreign_key(amended: Mapping[str, Any] | None) -> str | None:
    """The natural key of the measure an amendment amends, or NULL.

    A bill and an amendment spell their keys the same way -- congress, lowercase
    type, number -- so one builder serves both columns.  A partial reference
    answers NULL rather than a key with ``None`` inside it, which would look
    like a row that exists.
    """
    if amended is None:
        return None
    congress, amended_type, number = (amended.get(name) for name in ("congress", "type", "number"))
    if congress is None or amended_type is None or number is None:
        return None
    return _amendment_id(congress, amended_type, number)


def shape_amendment(record: Mapping[str, Any]) -> Row:
    """One ``amendments`` row from the amendment list route's exact publisher dict.

    ``status`` is dropped rather than published: BillTrax hardcoded it to
    ``"Proposed"`` at every write, so the column said nothing about any row.
    """
    latest = record.get("latestAction")
    latest = latest if isinstance(latest, Mapping) else {}
    sponsors = record.get("sponsors")
    sponsor = sponsors[0] if isinstance(sponsors, list) and sponsors and isinstance(sponsors[0], Mapping) else {}
    amended_bill = _amended(record, "amendedBill")
    amended_amendment = _amended(record, "amendedAmendment")
    amendment_type = record.get("type")
    return {
        "amendment_id": _amendment_id(record.get("congress"), amendment_type, record.get("number")),
        "congress": text(record.get("congress")),
        "amendment_type": None if amendment_type is None else str(amendment_type).lower(),
        "amendment_number": text(record.get("number")),
        "purpose": text(record.get("purpose")),
        "description": text(record.get("description")),
        "proposed_date": text(record.get("proposedDate")),
        "submitted_date": text(record.get("submittedDate")),
        "chamber": text(record.get("chamber")),
        "update_date": text(record.get("updateDate")),
        "latest_action_date": text(latest.get("actionDate")),
        "latest_action_text": text(latest.get("text")),
        "sponsor_bioguide_id": text(sponsor.get("bioguideId")),
        "sponsor_full_name": text(sponsor.get("fullName")),
        "sponsor_party": text(sponsor.get("party")),
        "amended_bill_id": _foreign_key(amended_bill),
        "amended_amendment_id": _foreign_key(amended_amendment),
        "url": text(record.get("url")),
    }


def press_release_id(chamber: str, link: str) -> str:
    """The identity C7 replaced a truncated-URL unique key with."""
    identity = digest(joined((chamber, link)))
    assert identity is not None  # digest answers None only for a None input
    return identity


def shape_press_release(
    release: object,
    channel: object,
    *,
    feed: object,
    observed_at: str,
    match: object | None = None,
) -> Row:
    """One ``press_releases`` row: the item, the channel around it, and the bill it names.

    Every channel-level field BillTrax dropped entirely is a column here, and
    neither the title nor the body is shortened.  ``match`` is a
    ``ReleaseMatch`` or ``None`` when no matching pass ran.
    """
    return {
        "release_id": press_release_id(release.chamber, release.link),
        "chamber": text(release.chamber),
        "feed_url": text(feed.url),
        "channel_title": text(channel.title),
        "channel_link": text(channel.link),
        "channel_description": text(channel.description),
        "channel_language": text(channel.language),
        "channel_copyright": text(channel.copyright),
        "channel_docs": text(channel.docs),
        "channel_last_build_date": text(channel.last_build_date),
        "channel_ttl": text(channel.ttl),
        "channel_skip_days": joined(channel.skip_days) or None,
        "channel_skip_hours": joined(str(hour) for hour in channel.skip_hours) or None,
        "item_index": text(release.index),
        "title": text(release.title),
        "link": text(release.link),
        "guid": text(release.guid),
        "guid_is_permalink": flag(release.guid_is_permalink),
        "description": text(release.description),
        "description_text": text(release.description_text),
        "description_chars": text(None if release.description_text is None else len(release.description_text)),
        "pub_date": text(release.pub_date),
        "pub_date_instant": (None if release.pub_date_instant is None else release.pub_date_instant.isoformat()),
        "author": text(release.author),
        "creator": text(release.creator),
        "categories_json": json_column(list(release.categories)),
        "enclosure_url": text(release.enclosure_url),
        "enclosure_length": text(release.enclosure_length),
        "enclosure_type": text(release.enclosure_type),
        "observed_at": text(observed_at),
        "bill_id": None if match is None or match.bill is None else bill_key(match.bill),
        "match_rule": text(None if match is None else match.rule),
        "matched_field": text(None if match is None else match.matched_field),
        "matched_text": text(None if match is None else match.matched_text),
    }


def vote_id(vote: object) -> str:
    """Natural key for one roll call: congress, chamber, session, roll number."""
    return f"{vote.congress}-{vote.chamber}-{vote.session}-{vote.roll_number}"


def folded_tally(tallies: Mapping[str, Any] | None) -> dict[str, Any]:
    """Fold one publisher's own count names onto the four published columns.

    A count name neither publisher uses is ignored rather than guessed at: the
    unfolded mapping stays on the source record, so a new bucket shows up as a
    missing column here and not as a number in the wrong one.
    """
    folded: dict[str, Any] = {}
    for name, value in (tallies or {}).items():
        column = TALLY_COLUMNS.get(name)
        if column is not None:
            folded[column] = value
    return folded


def shape_roll_call_vote(
    vote: object,
    *,
    match: object = None,
    tally: Mapping[str, Any] | None = None,
    member_vote_count: int | None = None,
    source_url: str | None = None,
    question: str | None = None,
    result: str | None = None,
    vote_date: str | None = None,
    action_index: int | None = None,
    conflict_count: int | None = None,
) -> Row:
    """One ``roll_call_votes`` row: the publisher's roll call, and the bill it refers to.

    ``vote`` carries the four identity fields -- a ``VoteKey``, or the ``RollCallVote`` itself, whose own question,
    result, date and source_url are read unless the caller overrides them, so a linkage-only row leaves them NULL.
    ``tally`` is folded here rather than on the source record, and ``action_index``/``conflict_count`` are passed in
    because ``VoteMatch`` carries neither.

    ``vote_day`` is the record's own ``day``, which the source reader parses from the chamber's printed date; this
    stdlib leaf cannot re-read a literal, so it is NULL wherever ``vote_date`` is not that record's own date -- a
    ``VoteKey`` whose date falls back to the match's UTC instant, or a caller's differing override.
    """
    tally_kind = getattr(vote, "tally_kind", None)
    counts = {} if tally_kind == "candidates" else folded_tally(tally)
    publisher = getattr(vote, "publisher", None)
    # Only a captured record of that chamber's file carries the chamber's own fields: a VoteKey (linkage-only row)
    # and the other chamber's record both read None, which the contract documents as NULL.
    clerk, senate = publisher == "clerk", publisher == "senate-lis"
    tie_breaker = getattr(vote, "tie_breaker", None) if senate else None

    def senate_field(name: str) -> str | None:
        return (getattr(vote, name, None) or "") if senate else None

    def related_objects(plural: str, singular: str, fields: tuple[str, ...]) -> str | None:
        if not hasattr(vote, plural) and not hasattr(vote, singular):
            return None
        records = getattr(vote, plural, ())
        single = getattr(vote, singular, None)
        if not records and single is not None:
            records = (single,)
        return json_column([{field: getattr(record, field) for field in fields} for record in records])

    def senate_documents() -> str | None:
        if not hasattr(vote, "documents") and not hasattr(vote, "document"):
            return None
        records = getattr(vote, "documents", ())
        single = getattr(vote, "document", None)
        if not records and single is not None:
            records = (single,)
        return json_column(
            [
                {
                    "congress": getattr(record, "congress"),
                    "type": getattr(record, "type"),
                    "number": getattr(record, "number"),
                    "nomination_id": document_nomination_id(
                        getattr(record, "type"),
                        getattr(record, "number"),
                        getattr(record, "congress"),
                        getattr(vote, "congress", None),
                    ),
                    "name": getattr(record, "name"),
                    "title": getattr(record, "title"),
                    "short_title": getattr(record, "short_title"),
                }
                for record in records
            ]
        )

    documents_json = senate_documents()
    amendments_json = related_objects(
        "amendments",
        "amendment",
        (
            "number",
            "to_amendment_number",
            "to_amendment_to_amendment_number",
            "to_document_number",
            "to_document_short_title",
            "purpose",
        ),
    )

    def stated(given: object, own: str, matched: str | None = None) -> object:
        if given is not None:
            return given
        from_vote = getattr(vote, own, None)
        return from_vote if from_vote is not None else getattr(match, matched or own, None)

    return {
        "vote_id": vote_id(vote),
        "congress": text(vote.congress),
        "chamber": text(vote.chamber),
        "session": text(vote.session),
        "roll_number": text(vote.roll_number),
        "vote_date": text(stated(vote_date, "date")),
        "source_url": text(stated(source_url, "source_url", "url")),
        "question": text(stated(question, "question")),
        "result": text(stated(result, "result")),
        "yea": text(counts.get("yea")),
        "nay": text(counts.get("nay")),
        "present": text(counts.get("present")),
        "not_voting": text(counts.get("not_voting")),
        "tallies_json": json_column(dict(tally or {})),
        "member_vote_count": text(member_vote_count),
        "bill_id": None if match is None or match.bill is None else bill_key(match.bill),
        "match_rule": text(None if match is None else match.rule),
        "match_action_index": text(action_index),
        "match_url": text(None if match is None else match.url),
        "conflict_count": text(conflict_count),
        "tally_kind": text(tally_kind),
        "documents_json": documents_json,
        "amendments_json": amendments_json,
        "vote_day": getattr(vote, "day", None) if vote_date in (None, getattr(vote, "date", None)) else None,
        "legis_num": (getattr(vote, "legis_num", None) or "") if clerk else None,
        "clerk_body_element": _clerk_body_element(vote),
        "vote_desc": (getattr(vote, "vote_desc", None) or "") if clerk else None,
        "vote_question_text": senate_field("vote_question_text"),
        "vote_title": senate_field("vote_title"),
        "majority_requirement": senate_field("majority_requirement"),
        "modify_date": senate_field("modify_date"),
        "tie_breaker_by_whom": text(None if tie_breaker is None else tie_breaker.by_whom),
        "tie_breaker_vote": text(None if tie_breaker is None else tie_breaker.tie_breaker_vote),
        "party_totals_json": (
            json_column([{"party": total.party, **total.counts} for total in getattr(vote, "party_totals", ())])
            if clerk
            else None
        ),
    }


def _clerk_body_element(vote: object) -> str | None:
    """``committee`` where the Clerk file names its voting body in ``<committee>``, ``chamber`` where in ``<chamber>``.

    Only a Clerk record carries either, so a Senate or linkage-only row reads ``None``.
    """
    if getattr(vote, "committee_raw", None) is not None:
        return "committee"
    return "chamber" if getattr(vote, "chamber_raw", None) is not None else None


def member_key(member: object) -> str:
    """The non-null identity part ``member_votes`` keys on: ``lis:`` plus the LIS id for a Senate record, the bare
    bioguide id for a House one, and ``name:`` plus the publisher's own name only where the file states neither.

    The file-stated id wins over the best id available because preferring a crosswalk bioguide would give a member who
    does not resolve (roughly four of ninety-nine voters on any one roll call) ``name:...`` on one run and a bioguide on
    the next, turning one vote into two permanent rows.

    ``name:`` identifies the row within one roll call, which names a member once, and never a person: the Clerk's
    labels of 1990-2002 are last names disambiguated only within a Congress, and at least 21 name two different
    members over those years (``Jones (NC)``, ``McHugh`` and ``Smith (WA)`` in one state, ``Allen``, ``Schiff`` and
    ``Wilson`` across two). Nor does (congress, name, party, state): a successor of the same surname, party and state
    can sit in the same Congress (109th Matsui, 110th Carson, 112th Payne, 117th Letlow, 119th Grijalva, each two
    bioguide ids; the 105th's Capps and Bono and the 107th's Shuster before 2003). A host crosswalks persons on
    those four and the vote date, checked against each member's service dates; the key does not move.
    """
    lis = member.lis_id
    if lis:
        return f"lis:{lis}"
    bioguide = member.bioguide_id
    if bioguide:
        return str(bioguide)
    return f"name:{member.name}"


def shape_member_vote(member: object, *, vote: object, vote_date: str | None = None) -> Row:
    """One ``member_votes`` row: how one member voted on one roll call.

    ``position`` keeps the publisher's own word -- the Clerk spells Aye/No on
    some recorded votes and Yea/Nay on others -- and ``position_normalized``
    carries the fold the reader already computed, so a count and a quotation
    are both answerable from the row.
    """
    return {
        "vote_id": vote_id(vote),
        "congress": text(vote.congress),
        "chamber": text(vote.chamber),
        "session": text(vote.session),
        "roll_number": text(vote.roll_number),
        "member_key": member_key(member),
        "bioguide_id": text(member.bioguide_id),
        "lis_id": text(member.lis_id),
        "member_name": text(member.name),
        "party": text(member.party),
        "state": text(member.state),
        "position": text(member.vote),
        "position_normalized": text(member.vote_normalized),
        "vote_date": text(vote_date if vote_date is not None else getattr(vote, "date", None)),
    }


__all__ = [
    "AMENDMENTS",
    "MEMBER_VOTES",
    "PRESS_RELEASES",
    "ROLL_CALL_VOTES",
    "TALLY_COLUMNS",
    "document_nomination_id",
    "folded_tally",
    "member_key",
    "press_release_id",
    "shape_amendment",
    "shape_member_vote",
    "shape_press_release",
    "shape_roll_call_vote",
    "vote_id",
]
