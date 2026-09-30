"""An archive session reuses verified metadata, never trust in a path or claimed digest."""

import io

import pytest

from spicy_docs.sources.fec import delimited
from tests.test_fec_bulk_release import _capture, _zip


def _read(raw, capture, ordinal=0, *, stream=None):
    with delimited.selected_stream(
        stream or io.BytesIO(raw),
        capture=capture,
        member={"ordinal": ordinal, "name": ("first", "second")[ordinal]},
        max_members=10,
        max_decoded_bytes=1000,
    ) as (decoded, _, digest):
        return decoded.read(), digest


def test_session_inspects_whole_archive_once_and_preserves_member_pins(monkeypatch):
    raw = _zip([("first", b"one\n"), ("second", b"two\n")])
    capture = _capture(raw)
    real = delimited.inspect_archive_stream
    calls = []

    def inspect(*args, **kwargs):
        calls.append(True)
        return real(*args, **kwargs)

    monkeypatch.setattr(delimited, "inspect_archive_stream", inspect)
    with delimited.verified_archive_session():
        first = _read(raw, capture)
        second = _read(raw, capture, 1)
        assert first[0] == b"one\n" and second[0] == b"two\n" and first[1] != second[1]
        assert len(calls) == 1
    _read(raw, capture)
    assert len(calls) == 2


def test_false_claimed_digest_cannot_reuse_inventory():
    raw = _zip([("first", b"one\n")])
    changed = _zip([("first", b"two\n")])
    capture = _capture(raw)
    with delimited.verified_archive_session():
        _read(raw, capture)
        with pytest.raises(ValueError, match="digest"):
            _read(changed, capture)


def test_mutation_during_member_read_refuses_when_context_closes():
    raw = _zip([("first", b"one\n")])
    capture = _capture(raw)
    stream = io.BytesIO(raw)
    with (
        delimited.verified_archive_session(),
        pytest.raises(ValueError, match="digest"),
        delimited.selected_stream(
            stream, capture=capture, member={"ordinal": 0, "name": "first"}, max_members=10, max_decoded_bytes=1000
        ) as (decoded, _, _),
    ):
        assert decoded.read() == b"one\n"
        stream.seek(-1, 2)
        stream.write(bytes([raw[-1] ^ 1]))


def test_new_stricter_expansion_bound_does_not_reuse_looser_verification():
    raw = _zip([("first", b"one\n")])
    capture = _capture(raw)
    with delimited.verified_archive_session():
        _read(raw, capture)
        with (
            pytest.raises(ValueError, match="decoded size"),
            delimited.selected_stream(
                io.BytesIO(raw),
                capture=capture,
                member={"ordinal": 0, "name": "first"},
                max_members=10,
                max_decoded_bytes=1,
            ),
        ):
            pass


def test_failed_whole_archive_inspection_never_enters_session(monkeypatch):
    raw = _zip([("first", b"one\n"), ("second", b"two\n")])
    capture = _capture(raw)
    real = delimited.inspect_archive_stream
    calls = 0

    def incomplete(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ValueError("unselected member failed its CRC")
        return real(*args, **kwargs)

    monkeypatch.setattr(delimited, "inspect_archive_stream", incomplete)
    with delimited.verified_archive_session():
        with pytest.raises(ValueError, match="unselected member"):
            _read(raw, capture)
        assert _read(raw, capture, 1)[0] == b"two\n"
    assert calls == 2


def test_cached_inventory_still_checks_selected_member_identity():
    raw = _zip([("first", b"one\n"), ("second", b"two\n")])
    capture = _capture(raw)
    with delimited.verified_archive_session():
        _read(raw, capture)
        with (
            pytest.raises(ValueError, match="member identity"),
            delimited.selected_stream(
                io.BytesIO(raw),
                capture=capture,
                member={"ordinal": 1, "name": "first"},
                max_members=10,
                max_decoded_bytes=1000,
            ),
        ):
            pass


def test_corrupt_unselected_payload_refuses_even_with_exact_original_pin():
    raw = _zip([("first", b"one\n"), ("second", b"two\n")])
    changed = raw.replace(b"two\n", b"bad\n", 1)
    with delimited.verified_archive_session(), pytest.raises(ValueError, match="CRC"):
        _read(changed, _capture(changed))
