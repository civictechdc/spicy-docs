"""Retained House revisions and failure boundaries; no network or OCR."""

from hashlib import sha256
from pathlib import Path

import pytest

from spicy_docs.reading.atom import ATOM, read_atom_feed
from spicy_docs.sources.congress.house_floor import HouseFloorFeedError, parse_house_floor_feed

FIXTURE = Path(__file__).parent / "fixtures/house_floor/retained-entries.xml"


def atom(body, **kwargs):
    return read_atom_feed(body, max_bytes=100_000, error_type=ValueError, label="test feed", **kwargs)


def test_atom_namespaces_order_extensions_and_exact_spans():
    body = b'<a:feed xmlns:a="http://www.w3.org/2005/Atom" xmlns:x="urn:other"><a:entry><a:id>same</a:id><x:entry>kept</x:entry></a:entry><a:entry><a:id>same</a:id></a:entry></a:feed>'
    result = atom(body)
    assert len(result.entries) == 2
    assert [e.findtext(ATOM + "id") for e in result.entries] == ["same", "same"]
    assert result.entries[0].findtext("{urn:other}entry") == "kept"
    assert body[slice(*result.entry_spans[result.entries[1]])] == b"<a:entry><a:id>same</a:id></a:entry>"


@pytest.mark.parametrize(
    "body",
    [
        b"<feed/>",
        b'<feed xmlns="urn:wrong"/>',
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>',
        b'<!DOCTYPE feed [<!ENTITY x "bad">]><feed xmlns="http://www.w3.org/2005/Atom">&x;</feed>',
    ],
)
def test_atom_refuses_incomplete_wrong_namespace_and_entities(body):
    with pytest.raises(ValueError):
        atom(body)


def test_atom_empty_and_entry_bound():
    assert atom(b'<feed xmlns="http://www.w3.org/2005/Atom"/>', max_entries=0).entries == ()
    with pytest.raises(ValueError, match="more entries"):
        atom(b'<feed xmlns="http://www.w3.org/2005/Atom"><entry/></feed>', max_entries=0)


def test_retained_revisions_and_literal_values():
    body = FIXTURE.read_bytes()
    feed = parse_house_floor_feed(body)
    assert feed.feed_id == "uuid:c5818e03-e1c4-4b05-aef3-14d1f0e14321"
    assert feed.updated == "2026-09-15T11:20:35-04:00"
    first, revised, last = feed.entries
    assert first.entry_id == "uuid:b49e42d9-cea0-42be-8d6f-42c5b1283733"
    assert first.weekly_url == revised.weekly_url
    assert first.entry_id != revised.entry_id
    assert first.entry_sha256 == "sha256:2a551547a303add0810d4358d4069780f2b4173d571a155ffb59d93c3dc18bb9"
    assert revised.entry_sha256 == "sha256:3b68c27bc5e9e0c96f5da5251fdd5f9c7e68bf2a40306f1c2fe15179c0431d09"
    assert last.entry_sha256 == "sha256:d4a25eb113b3985568dabd06373db1ae5c507c44ca71c1be699b32413a711aab"
    assert last.updated == "2026-09-15T11:20:41-04:00"  # Later than the feed's own timestamp.
    assert last.week_date == "2026-09-14"
    assert "PFAS Action Act of 2019" in first.content_html
    assert len(last.links) == 89
    for entry in feed.entries:
        assert entry.entry_sha256 == "sha256:" + sha256(body[entry.source_start : entry.source_end]).hexdigest()
        assert entry.content_sha256 == "sha256:" + sha256(entry.content_html.encode()).hexdigest()
    assert first.links[1].href == "Download.aspx?file=/billsthisweek/20200106/20200106.xml"
    assert (
        first.links[1].resolved_url
        == "http://docs.house.gov/floor/Download.aspx?file=/billsthisweek/20200106/20200106.xml"
    )


def test_repeated_ids_do_not_collapse_revisions():
    body = FIXTURE.read_bytes().replace(
        b"uuid:d84cabd9-0011-484c-9cb9-50c7c2a253cb", b"uuid:b49e42d9-cea0-42be-8d6f-42c5b1283733"
    )
    feed = parse_house_floor_feed(body)
    assert len(feed.entries) == 3
    assert feed.entries[0].entry_id == feed.entries[1].entry_id
    assert feed.entries[0].entry_sha256 != feed.entries[1].entry_sha256


def test_retained_malformed_target_has_a_separate_corroborated_repair():
    body = (FIXTURE.parent / "retained-link-repair.xml").read_bytes()
    target = "https://www.govinfo.gov/content/pkg/CPRT-118HPRT52431/pdf/CPRT-118HPRT52431.pdf"
    first, next_entry = parse_house_floor_feed(body).entries
    link = first.links[20]
    assert link.href == "/" + target
    assert link.resolved_url == "http://docs.house.gov/" + target
    assert link.repair_url == target
    assert link.repair_basis == "remove_leading_slash_exact_target_stated_in_feed"
    assert next_entry.links[13].href == target and next_entry.links[13].repair_url is None
    # Without another literal statement, do not guess a target from malformed syntax.
    without_control = body[: body.rfind(b"<entry>")] + b"</feed>"
    assert parse_house_floor_feed(without_control).entries[0].links[20].repair_url is None


def test_explicit_content_base_and_unfetchable_link_are_preserved():
    body = FIXTURE.read_bytes().replace(
        b'<content type="html">', b'<content type="html" xml:base="https://docs.house.gov/explicit/">', 1
    )
    body = body.replace(b'href="Download.aspx?', b'href="javascript:alert(1)?', 1)
    first = parse_house_floor_feed(body).entries[0]
    assert first.links[1].base_url == "https://docs.house.gov/explicit/"
    assert first.links[1].href.startswith("javascript:")
    assert first.links[1].resolved_url is None


@pytest.mark.parametrize(
    "before,after",
    [
        (b"Majority Leader and the Committee on Rules", b"unrelated publisher"),
        (b"</feed>", b""),
        (b'<content type="html">', b'<content type="text">'),
        (b"date=2020-01-06", b"date=2020-99-99"),
    ],
)
def test_house_shape_refusals_do_not_return_partial_records(before, after):
    with pytest.raises(HouseFloorFeedError):
        parse_house_floor_feed(FIXTURE.read_bytes().replace(before, after, 1))


def test_table_rows_keep_history_and_empty_observations():
    from spicy_docs.schemas.house_floor_tables import HOUSE_FLOOR_TABLES, shape_house_floor_feed

    body = FIXTURE.read_bytes()
    feed = parse_house_floor_feed(body)
    rows = shape_house_floor_feed(
        feed, source_uri="https://docs.house.gov/BillsThisWeek-RSS.xml", observed_at="2026-10-15T00:00:00Z"
    )
    assert len(rows["house_floor_entries"]) == 3
    assert len(rows["house_floor_links"]) == 104
    for name, contract in HOUSE_FLOOR_TABLES.items():
        for row in rows[name]:
            assert set(row) == set(contract.columns)
    later = shape_house_floor_feed(
        feed, source_uri="https://docs.house.gov/BillsThisWeek-RSS.xml", observed_at="2026-10-16T00:00:00Z"
    )
    assert rows["house_floor_feeds"][0]["capture_id"] != later["house_floor_feeds"][0]["capture_id"]
    empty = parse_house_floor_feed(body[: body.index(b"<entry>")] + b"</feed>")
    observed = shape_house_floor_feed(
        empty, source_uri="https://docs.house.gov/BillsThisWeek-RSS.xml", observed_at="2026-10-16T00:00:00Z"
    )
    assert observed["house_floor_feeds"][0]["entry_count"] == "0"
    assert observed["house_floor_entries"] == []
