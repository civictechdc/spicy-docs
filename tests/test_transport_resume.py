"""Continuity, interruption and native-reader replay regressions."""

import hashlib
import io
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest

from spicy_docs.reading.paged_json import PagedJsonBudget, PagedJsonSourceError
from spicy_docs.sources.govinfo.discovery import GovInfoDiscoveryReader, package_granules_url
from spicy_docs.transport.credentials import CredentialRefusedError
from spicy_docs.transport.resume import PartialDownload, ResumeError, TraversalCheckpoint

PIN = "sha256:" + "a" * 64
URL = "https://files.example.test/data.csv"


def sha(body):
    return "sha256:" + hashlib.sha256(body).hexdigest()


class BrokenStream(httpx.SyncByteStream):
    def __iter__(self):
        yield b"abc"
        raise httpx.ReadError("interrupted")


def response(status=200, *, stream=None, body=b"abcdef", headers=None, url=URL):
    return httpx.Response(
        status,
        headers=headers or {"ETag": '"v1"', "Content-Length": "6"},
        stream=stream or httpx.ByteStream(body),
        request=httpx.Request("GET", url),
    )


def interrupted(tmp_path):
    transfer = PartialDownload(tmp_path, selection_sha256=PIN, max_bytes=10)
    with pytest.raises(httpx.ReadError):
        transfer.consume(response(stream=BrokenStream()), requested_url=URL, observed_at="first")
    assert transfer.partial.read_bytes() == b"abc"
    return transfer


def test_interrupted_resume_and_blob_writer(tmp_path):
    interrupted(tmp_path / "attempt")
    reloaded = PartialDownload(tmp_path / "attempt", selection_sha256=PIN, max_bytes=10)
    assert reloaded.headers() == {"Accept-Encoding": "identity", "Range": "bytes=3-", "If-Match": '"v1"'}
    state = reloaded.consume(
        response(206, body=b"def", headers={"ETag": '"v1"', "Content-Length": "3", "Content-Range": "bytes 3-5/6"}),
        requested_url=URL,
        observed_at="second",
    )
    assert state["complete"] and reloaded.partial.read_bytes() == b"abcdef"
    result = reloaded.finish(store=tmp_path / "store", expected_sha256=sha(b"abcdef"), expected_size=6)
    assert result["sha256"] == sha(b"abcdef")
    with pytest.raises(ResumeError, match="digest"):
        reloaded.finish(store=tmp_path / "store", expected_sha256=PIN, expected_size=6)


@pytest.mark.parametrize(
    "status,headers,url",
    [
        (200, {"ETag": '"v1"'}, URL),
        (206, {"ETag": '"v2"', "Content-Range": "bytes 3-5/6"}, URL),
        (206, {"ETag": '"v1"', "Content-Range": "bytes 2-5/6"}, URL),
        (206, {"ETag": '"v1"', "Content-Range": "bytes 3-6/7"}, URL),
        (206, {"ETag": '"v1"', "Content-Range": "bytes 3-5/6", "Content-Length": "4"}, URL),
        (206, {"ETag": '"v1"', "Content-Range": "bytes 3-5/6", "Content-Encoding": "gzip"}, URL),
        (206, {"ETag": '"v1"', "Content-Range": "bytes 3-5/6"}, URL + "?changed=1"),
        (412, {}, URL),
    ],
)
def test_bad_resumes_preserve_prefix(tmp_path, status, headers, url):
    transfer = interrupted(tmp_path)
    with pytest.raises(ResumeError):
        transfer.consume(response(status, headers=headers, url=url), requested_url=URL, observed_at="bad")
    assert transfer.partial.read_bytes() == b"abc"


@pytest.mark.parametrize("status", [401, 403])
def test_access_refusal_is_terminal(tmp_path, status):
    with pytest.raises(CredentialRefusedError):
        PartialDownload(tmp_path, selection_sha256=PIN, max_bytes=10).consume(
            response(status), requested_url=URL, observed_at="refused"
        )
    assert not (tmp_path / "partial.json").exists()


def test_changed_prefix_and_crash_tail(tmp_path):
    transfer = interrupted(tmp_path)
    with transfer.partial.open("ab") as out:
        out.write(b"uncommitted")
    assert transfer.headers()["Range"] == "bytes=3-"
    assert transfer.partial.read_bytes() == b"abc"
    transfer.partial.write_bytes(b"bad")
    with pytest.raises(ResumeError, match="hash"):
        transfer.headers()


def test_weak_etag_cannot_resume_and_selection_cannot_move(tmp_path):
    transfer = PartialDownload(tmp_path, selection_sha256=PIN, max_bytes=10)
    with pytest.raises(httpx.ReadError):
        transfer.consume(
            response(stream=BrokenStream(), headers={"ETag": 'W/"v1"', "Content-Length": "6"}),
            requested_url=URL,
            observed_at="first",
        )
    with pytest.raises(ResumeError, match="strong"):
        transfer.headers()
    with pytest.raises(ResumeError, match="selection"):
        PartialDownload(tmp_path, selection_sha256=sha(b"other"), max_bytes=10).headers()


def test_credentials_are_not_retained(tmp_path):
    transfer = PartialDownload(tmp_path, selection_sha256=PIN, max_bytes=10)
    with pytest.raises(ResumeError, match="credential"):
        transfer.consume(response(url=URL + "?api_key=secret"), requested_url=URL, observed_at="first")
    assert not transfer.receipt.exists()


def checkpoint(tmp_path):
    first = package_granules_url("CFR-2025-title1-vol1")
    next_url = first.replace("offsetMark=*", "offsetMark=two")
    body = json.dumps({"count": 2, "granules": [{"granuleId": "first"}], "nextPage": next_url}).encode()
    capture = tmp_path / "first.json"
    capture.write_bytes(body)
    progress = TraversalCheckpoint(tmp_path / "walk.json", selection_sha256=PIN, first_url=first)
    progress.commit(url=first, next_url=next_url, capture_sha256=sha(body), declared_count=2, observed_at="first")
    return progress, capture, first, next_url


def reopened(progress):
    """A fresh open of the same journal, as a resumed process sees it."""
    return TraversalCheckpoint(
        progress.path, selection_sha256=progress.state["selection_sha256"], first_url=progress.state["first_url"]
    )


@pytest.mark.parametrize(
    "native_id,count,expected", [("second", 2, None), ("first", 2, "repeats"), ("second", 3, "count")]
)
def test_prefix_replay_preserves_native_checks(tmp_path, native_id, count, expected):
    progress, capture, first, next_url = checkpoint(tmp_path)
    calls = []

    def live(request):
        calls.append(str(request.url))
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            stream=httpx.ByteStream(
                json.dumps({"count": count, "granules": [{"granuleId": native_id}], "nextPage": None}).encode()
            ),
        )

    transport = progress.replay_transport([capture], httpx.MockTransport(live))
    with GovInfoDiscoveryReader(
        budget=PagedJsonBudget(3, 4096, 1, 0), api_key="test-key", transport=transport
    ) as reader:
        if expected:
            with pytest.raises(PagedJsonSourceError, match=expected):
                list(reader.granules(first))
        else:
            assert [r["granuleId"] for p in reader.granules(first) for r in p.records] == ["first", "second"]
    assert calls == [next_url]


def test_replay_cannot_skip_prefix_or_accept_corruption(tmp_path):
    progress, capture, _, next_url = checkpoint(tmp_path)
    transport = progress.replay_transport([capture], httpx.MockTransport(lambda r: pytest.fail("unexpected network")))
    with pytest.raises(ResumeError, match="prefix"):
        transport.handle_request(httpx.Request("GET", next_url))
    capture.write_bytes(b"changed")
    with pytest.raises(ResumeError, match="changed"):
        progress.replay_transport([capture], httpx.MockTransport(lambda r: pytest.fail("unexpected network")))


def test_checkpoint_refuses_cycles_and_count_changes(tmp_path):
    progress, _, first, next_url = checkpoint(tmp_path)
    journal = progress.path.read_bytes()
    for count, following in [(3, None), (2, first)]:
        with pytest.raises(ResumeError):
            progress.commit(
                url=next_url, next_url=following, capture_sha256=PIN, declared_count=count, observed_at="bad"
            )
    assert progress.path.read_bytes() == journal
    assert reopened(progress).state["next_url"] == next_url


def test_terminal_page_is_not_complete_before_reader_exhaustion(tmp_path):
    first = package_granules_url("CFR-2025-title1-vol1")
    progress = TraversalCheckpoint(tmp_path / "walk.json", selection_sha256=PIN, first_url=first)
    body = json.dumps({"count": 2, "granules": [{"granuleId": "only"}], "nextPage": None}).encode()
    transport = httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body))
    )
    with (
        GovInfoDiscoveryReader(
            budget=PagedJsonBudget(2, 4096, 1, 0), api_key="test-key", transport=transport
        ) as reader,
        pytest.raises(PagedJsonSourceError, match="count"),
    ):
        list(progress.track(reader.granules(first), retain_capture=lambda c: None))
    state = reopened(progress).state
    assert state["next_url"] is None and state["pages"] and not state["complete"]
    assert state["failures"]


def test_track_completion_and_early_exit(tmp_path):
    progress, capture, first, _next_url = checkpoint(tmp_path)
    body = json.dumps({"count": 2, "granules": [{"granuleId": "second"}], "nextPage": None}).encode()
    live = httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body))
    )
    transport = progress.replay_transport([capture], live)
    retained = []
    with GovInfoDiscoveryReader(
        budget=PagedJsonBudget(3, 4096, 1, 0), api_key="test-key", transport=transport
    ) as reader:
        iterator = progress.track(reader.granules(first), retain_capture=retained.append)
        next(iterator)
        next(iterator)
        assert not reopened(progress).state["complete"]
        with pytest.raises(StopIteration):
            next(iterator)
    assert progress.state["complete"] and len(retained) == 1


def test_track_failure_scrubs_all_credentials(tmp_path):
    progress, _, _, _ = checkpoint(tmp_path)

    def failed():
        raise RuntimeError("token-one-secret token-two-secret api_key=third-secret")
        yield

    with pytest.raises(RuntimeError):
        list(progress.track(failed(), retain_capture=lambda c: None, api_keys=("token-one-secret", "token-two-secret")))
    receipt = progress.path.read_text()
    assert all(secret not in receipt for secret in ["token-one-secret", "token-two-secret", "third-secret"])
    assert not progress.state["complete"]


def test_retained_consumer_resumes_real_family_and_reuses_complete_capture(tmp_path):
    from spicy_docs.transport.resume import RetainedGetTraversal

    first = package_granules_url("CFR-2025-title1-vol1")
    following = first.replace("offsetMark=*", "offsetMark=second")
    selection = {"source_identity": "govinfo:CFR-2025-title1-vol1:granules", "first_url": first, "max_pages": 4}
    consumer = RetainedGetTraversal(tmp_path, selection=selection, first_url=first, max_page_bytes=4096)
    calls = []

    def initial(request):
        calls.append(str(request.url))
        if str(request.url) != first:
            raise ResumeError("injected interrupted continuation")
        body = json.dumps({"count": 2, "granules": [{"granuleId": "one"}], "nextPage": following}).encode()
        return httpx.Response(200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body))

    options = {
        "reader_factory": lambda t: GovInfoDiscoveryReader(
            budget=PagedJsonBudget(3, 4096, 1, 0), api_key="test-key", transport=t
        ),
        "walk": lambda r, u: r.granules(u, max_pages=4),
        "identity": lambda r: r["granuleId"],
        "source_identity": selection["source_identity"],
    }
    with pytest.raises(ResumeError, match="injected"):
        consumer.run(**options, live_transport=httpx.MockTransport(initial))
    assert not consumer.progress.state["complete"] and len(consumer.progress.state["pages"]) == 1

    def remaining(request):
        calls.append(str(request.url))
        assert str(request.url) == following
        body = json.dumps({"count": 2, "granules": [{"granuleId": "two"}], "nextPage": None}).encode()
        return httpx.Response(200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body))

    resumed = RetainedGetTraversal(tmp_path, selection=selection, first_url=first, max_page_bytes=4096)
    report = resumed.run(**options, live_transport=httpx.MockTransport(remaining))
    assert calls == [first, following, following]
    assert report["native_identity_count"] == 2 and report["inventory_stable"] is False
    assert len(report["pages"]) == 2 and report["failures"]
    assert len(list((tmp_path / "capture-receipts").glob("*.json"))) == 2
    replay = resumed.run(**options, live_transport=httpx.MockTransport(lambda r: pytest.fail("unexpected network")))
    assert replay["native_identity_set_sha256"] == report["native_identity_set_sha256"]
    assert list((tmp_path / "qualifications").glob("*.json"))


@pytest.mark.parametrize(
    "body",
    [
        b"{not-json",
        json.dumps(
            {"count": 2, "granules": [{"granuleId": "duplicate"}, {"granuleId": "duplicate"}], "nextPage": None}
        ).encode(),
        json.dumps({"count": 2, "granules": [{"granuleId": "only"}], "nextPage": None}).encode(),
    ],
)
def test_consumer_retains_refused_source_bytes(tmp_path, body):
    from spicy_docs.transport.resume import RetainedGetTraversal

    first = package_granules_url("CFR-2025-title1-vol1")
    selected = {"source_identity": "selected-granules", "first_url": first}
    consumer = RetainedGetTraversal(tmp_path, selection=selected, first_url=first, max_page_bytes=4096)
    options = {
        "reader_factory": lambda t: GovInfoDiscoveryReader(
            budget=PagedJsonBudget(2, 4096, 1, 0), api_key="test-key", transport=t
        ),
        "walk": lambda r, u: r.granules(u, max_pages=2),
        "identity": lambda r: r["granuleId"],
        "source_identity": selected["source_identity"],
    }
    transport = httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body))
    )
    with pytest.raises(PagedJsonSourceError):
        consumer.run(**options, live_transport=transport, api_keys=("test-key",))
    refusal = consumer.progress.state["failures"][-1]["refusal"]
    assert refusal["sha256"] == sha(body)
    assert (tmp_path / "captures" / "sha256" / sha(body)[7:]).read_bytes() == body
    assert not consumer.progress.state["complete"]


def test_consumer_never_retains_credential_echo(tmp_path):
    from spicy_docs.transport.resume import RetainedGetTraversal

    first = package_granules_url("CFR-2025-title1-vol1")
    selected = {"source_identity": "selected-granules", "first_url": first}
    consumer = RetainedGetTraversal(tmp_path, selection=selected, first_url=first, max_page_bytes=4096)
    body = b'{"secret":"test-key-secret"}'
    with pytest.raises(CredentialRefusedError):
        consumer.run(
            reader_factory=lambda t: GovInfoDiscoveryReader(
                budget=PagedJsonBudget(2, 4096, 1, 0), api_key="test-key-secret", transport=t
            ),
            walk=lambda r, u: r.granules(u, max_pages=2),
            identity=lambda r: r["granuleId"],
            source_identity=selected["source_identity"],
            api_keys=("test-key-secret",),
            live_transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body)
                )
            ),
        )
    assert not (tmp_path / "captures" / "sha256" / sha(body)[7:]).exists()
    assert "test-key-secret" not in consumer.progress.path.read_text()


@pytest.mark.parametrize("folder", ["capture-receipts", "qualifications"])
def test_consumer_refuses_changed_existing_metadata(tmp_path, folder):
    test_retained_consumer_resumes_real_family_and_reuses_complete_capture(tmp_path)
    path = next((tmp_path / folder).glob("*.json"))
    path.write_text("{}")
    from spicy_docs.transport.resume import RetainedGetTraversal

    first = package_granules_url("CFR-2025-title1-vol1")
    selected = {"source_identity": "govinfo:CFR-2025-title1-vol1:granules", "first_url": first, "max_pages": 4}
    consumer = RetainedGetTraversal(tmp_path, selection=selected, first_url=first, max_page_bytes=4096)
    with pytest.raises(ResumeError, match="metadata"):
        consumer.run(
            reader_factory=lambda t: pytest.fail("unexpected reader"),
            walk=lambda r, u: None,
            identity=lambda r: r["granuleId"],
            source_identity=selected["source_identity"],
            live_transport=httpx.MockTransport(lambda r: pytest.fail("unexpected network")),
        )


# -- The append-only journal ----------------------------------------------------


def page_url(number):
    return f"https://api.example.test/v1/items?page={number}"


def commit_page(progress, number, *, last=False):
    progress.commit(
        url=page_url(number),
        next_url=None if last else page_url(number + 1),
        capture_sha256=sha(str(number).encode()),
        declared_count=3,
        observed_at=f"t{number}",
    )


def new_journal(tmp_path, name="walk.json"):
    return TraversalCheckpoint(tmp_path / name, selection_sha256=PIN, first_url=page_url(1))


def fake_pages(numbers, *, last, fail_after=None):
    """Reader pages in the shape ``track`` admits; optionally fail after yielding ``fail_after`` of them."""
    for index, number in enumerate(numbers):
        if index == fail_after:
            raise RuntimeError("boom api_key=secret-key")
        yield SimpleNamespace(
            page_index=number - 1,
            capture=SimpleNamespace(requested_url=page_url(number), observed_at=f"t{number}"),
            sha256=sha(str(number).encode()),
            next_url=None if number == last else page_url(number + 1),
            declared_count=3,
        )


def test_commit_appends_one_line_and_rewrites_nothing(tmp_path):
    progress = new_journal(tmp_path)
    before = progress.path.read_bytes()
    assert before.count(b"\n") == 1
    growth = []
    for number in range(1, 201):
        commit_page(progress, number)
        after = progress.path.read_bytes()
        assert after.startswith(before) and after.count(b"\n") == number + 1
        growth.append(len(after) - len(before))
        before = after
    # The cost of a commit does not grow with the pages already committed.
    assert max(growth) - min(growth) <= 8


def test_reopening_folds_the_journal_to_the_live_state(tmp_path):
    progress = new_journal(tmp_path)
    commit_page(progress, 1)
    with pytest.raises(RuntimeError):
        list(
            progress.track(
                fake_pages([1, 2], last=3, fail_after=1), retain_capture=lambda c: None, api_keys=("secret-key",)
            )
        )
    progress._attach_refusal({"stage": "source-validation", "sha256": PIN}, ())
    assert [f["reason"] for f in progress.state["failures"]] == ["boom api_key=<redacted>"]
    retained = []
    assert [p.page_index for p in progress.track(fake_pages([1, 2, 3], last=3), retain_capture=retained.append)] == [
        0,
        1,
        2,
    ]
    assert len(retained) == 2 and progress.state["complete"]
    again = reopened(progress)
    assert again.state == progress.state
    assert again.state["failures"][0]["refusal"] == {"stage": "source-validation", "sha256": PIN}
    # A finished journal is not extended by replaying it.
    size = progress.path.stat().st_size
    assert [p.page_index for p in again.track(fake_pages([1, 2, 3], last=3), retain_capture=pytest.fail)] == [0, 1, 2]
    assert progress.path.stat().st_size == size


def test_a_crash_at_any_byte_recovers_exactly_the_whole_lines_before_it(tmp_path):
    source = new_journal(tmp_path, "source.json")
    commit_page(source, 1)
    source._record_failure(RuntimeError("interrupted"), ())
    source._attach_refusal({"stage": "source-validation"}, ())
    commit_page(source, 2)
    commit_page(source, 3, last=True)
    data = source.path.read_bytes()
    ends = [index + 1 for index, byte in enumerate(data) if byte == 0x0A]
    path = tmp_path / "crashed.json"

    def recovered(cut):
        path.write_bytes(data[:cut])
        return TraversalCheckpoint(path, selection_sha256=PIN, first_url=page_url(1))

    expected = {end: recovered(end).state for end in ends}
    assert [len(expected[end]["pages"]) for end in ends] == [0, 1, 1, 1, 2, 3]
    for cut in range(ends[0], len(data) + 1):
        whole = max(end for end in ends if end <= cut)
        assert recovered(cut).state == expected[whole], cut
        assert path.read_bytes() == data[:whole]  # the torn tail is gone, so the next append starts a line
    for cut in range(ends[0]):  # the header is created atomically, so a prefix of it is not a checkpoint
        with pytest.raises(ResumeError, match="unreadable"):
            recovered(cut)


def test_recovered_journal_takes_the_next_append(tmp_path):
    progress = new_journal(tmp_path)
    commit_page(progress, 1)
    with progress.path.open("ab") as output:
        output.write(b'{"page": {"declared_count": 3, "next_url": "https://api.exa')
    resumed = reopened(progress)
    assert [p["url"] for p in resumed.state["pages"]] == [page_url(1)]
    commit_page(resumed, 2)
    assert [p["url"] for p in reopened(progress).state["pages"]] == [page_url(1), page_url(2)]
    assert all(json.loads(line) for line in progress.path.read_text().splitlines())


def test_unreadable_lines_refuse_unless_they_are_the_final_line(tmp_path):
    progress = new_journal(tmp_path)
    commit_page(progress, 1)
    good = progress.path.read_bytes()
    progress.path.write_bytes(good + b"\x00\x00garbage\n")  # terminated, yet unreadable: torn
    assert len(reopened(progress).state["pages"]) == 1 and progress.path.read_bytes() == good
    progress.path.write_bytes(good + b"\x00\x00garbage\n" + good.splitlines()[1] + b"\n")
    with pytest.raises(ResumeError, match="line 3"):
        reopened(progress)
    progress.path.write_bytes(good + good.splitlines()[1] + b"\n")  # readable, but not the pending continuation
    with pytest.raises(ResumeError, match="pending continuation"):
        reopened(progress)
    progress.path.write_bytes(good + b'{"page": 1}\n')
    with pytest.raises(ResumeError, match="malformed"):
        reopened(progress)
    progress.path.write_bytes(good + b'{"complete": true}\n')
    with pytest.raises(ResumeError, match="terminal"):
        reopened(progress)


def test_process_death_between_append_and_fsync_keeps_the_written_line(tmp_path):
    path = tmp_path / "walk.json"
    script = """
import os, sys
from pathlib import Path
from spicy_docs.transport.resume import TraversalCheckpoint
pin, base = sys.argv[2], sys.argv[3]
progress = TraversalCheckpoint(Path(sys.argv[1]), selection_sha256=pin, first_url=base + "1")
synced = []
def die_on_third_fsync(fd):
    synced.append(fd)
    if len(synced) == 3:
        os._exit(7)
    real(fd)
real, os.fsync = os.fsync, die_on_third_fsync
for number in (1, 2, 3):
    progress.commit(url=base + str(number), next_url=base + str(number + 1), capture_sha256=pin,
                    declared_count=3, observed_at="t")
"""
    died = subprocess.run([sys.executable, "-c", script, str(path), PIN, page_url("")], check=False)
    assert died.returncode == 7
    # The third line reached the file before fsync returned; it is whole, so it counts and nothing is torn.
    resumed = TraversalCheckpoint(path, selection_sha256=PIN, first_url=page_url(1))
    assert [p["url"] for p in resumed.state["pages"]] == [page_url(1), page_url(2), page_url(3)]
    assert path.read_bytes().endswith(b"\n")


def test_failed_append_leaves_no_partial_line_and_no_state(tmp_path, monkeypatch):
    progress = new_journal(tmp_path)
    commit_page(progress, 1)
    journal = progress.path.read_bytes()
    real_fsync = os.fsync

    def refuse(fd):
        real_fsync(fd)
        raise OSError("disk full")

    with monkeypatch.context() as patched:
        patched.setattr(os, "fsync", refuse)
        with pytest.raises(OSError, match="disk full"):
            commit_page(progress, 2)
    assert progress.path.read_bytes() == journal and len(progress.state["pages"]) == 1
    commit_page(progress, 2)
    assert [p["url"] for p in reopened(progress).state["pages"]] == [page_url(1), page_url(2)]


def test_whole_file_checkpoint_is_refused_not_read(tmp_path):
    path = tmp_path / "walk.json"
    old = {
        "format": "traversal-checkpoint-v1",
        "selection_sha256": PIN,
        "first_url": page_url(1),
        "next_url": page_url(2),
        "pages": [
            {"url": page_url(1), "next_url": page_url(2), "sha256": PIN, "declared_count": 3, "observed_at": "t1"}
        ],
        "complete": False,
        "terminal_observed": False,
    }
    path.write_text(json.dumps(old, sort_keys=True) + "\n")
    before = path.read_bytes()
    with pytest.raises(ResumeError, match="no longer read"):
        TraversalCheckpoint(path, selection_sha256=PIN, first_url=page_url(1))
    path.write_text(json.dumps({**old, "format": "traversal-checkpoint-v9"}) + "\n")
    with pytest.raises(ResumeError, match="unrecognized"):
        TraversalCheckpoint(path, selection_sha256=PIN, first_url=page_url(1))
    path.write_bytes(before)
    with pytest.raises(ResumeError, match="no longer read"):
        TraversalCheckpoint(path, selection_sha256=PIN, first_url=page_url(1))
    assert path.read_bytes() == before


def test_changed_selection_refuses_a_journal(tmp_path):
    progress = new_journal(tmp_path)
    for pin, first in [(sha(b"other"), page_url(1)), (PIN, page_url(2))]:
        with pytest.raises(ResumeError, match="selection changed"):
            TraversalCheckpoint(progress.path, selection_sha256=pin, first_url=first)


def test_replayed_prefix_is_fixed_when_the_transport_is_made(tmp_path):
    first = package_granules_url("CFR-2025-title1-vol1")
    middle, last = (first.replace("offsetMark=*", f"offsetMark={name}") for name in ("two", "three"))
    body = b"{}"
    capture = tmp_path / "first.json"
    capture.write_bytes(body)
    progress = TraversalCheckpoint(tmp_path / "walk.json", selection_sha256=PIN, first_url=first)
    progress.commit(url=first, next_url=middle, capture_sha256=sha(body), declared_count=2, observed_at="first")
    live = []

    def serve(request):
        live.append(str(request.url))
        return httpx.Response(200, content=body)

    transport = progress.replay_transport([capture], httpx.MockTransport(serve))
    assert transport.handle_request(httpx.Request("GET", first)).status_code == 200 and live == []
    # State advances in place; the one retained prefix page must not grow with it.
    progress.commit(url=middle, next_url=last, capture_sha256=PIN, declared_count=2, observed_at="second")
    assert transport.handle_request(httpx.Request("GET", last)).status_code == 200 and live == [last]


def test_failure_and_refusal_writers_scrub_credentials(tmp_path):
    progress = new_journal(tmp_path)
    progress._record_failure(RuntimeError("bad token-secret"), ("token-secret",))
    progress._attach_refusal({"request_key": "https://x.example.test/?k=token-secret"}, ("token-secret",))
    assert "token-secret" not in progress.path.read_text()
    assert "token-secret" not in json.dumps(reopened(progress).state)


def test_failed_rollback_poisons_the_writer_and_the_next_open_repairs(tmp_path, monkeypatch):
    progress = new_journal(tmp_path)
    commit_page(progress, 1)
    good = progress.path.read_bytes()

    class HalfWriteNoRollback(io.FileIO):
        def write(self, data):
            super().write(data[: len(data) // 2])
            raise OSError("EIO on write")

        def truncate(self, size=None):
            raise OSError("EIO on truncate")

    real_open = type(progress.path).open
    monkeypatch.setattr(
        type(progress.path),
        "open",
        lambda self, mode="r", *a, **kw: (
            HalfWriteNoRollback(self, "a") if mode == "ab" else real_open(self, mode, *a, **kw)
        ),
    )
    with pytest.raises(OSError, match="EIO on truncate"):
        commit_page(progress, 2)
    assert len(progress.path.read_bytes()) > len(good)  # the partial line is on disk
    partial = progress.path.read_bytes()
    with pytest.raises(ResumeError, match="unknown state"):
        progress._record_failure(RuntimeError("later"), ())  # must not land after the partial line
    assert progress.path.read_bytes() == partial
    monkeypatch.undo()
    resumed = reopened(progress)  # the torn-tail rule repairs it
    assert progress.path.read_bytes() == good and len(resumed.state["pages"]) == 1
    commit_page(resumed, 2)
    assert [p["url"] for p in reopened(progress).state["pages"]] == [page_url(1), page_url(2)]


def test_checkpoint_opens_central_original_by_pin_before_following_live(tmp_path):
    progress, capture, first, next_url = checkpoint(tmp_path)
    opened, live_urls = [], []

    def open_blob(digest):
        opened.append(digest)
        return capture.open("rb")

    def live(request):
        live_urls.append(str(request.url))
        return httpx.Response(
            403,
            headers={"Content-Type": "application/json"},
            stream=httpx.ByteStream(b"{}"),
        )

    capture.write_bytes(capture.read_bytes() + b" ")
    transport = progress.replay_transport(None, httpx.MockTransport(live), open_blob=open_blob)
    with (
        GovInfoDiscoveryReader(
            budget=PagedJsonBudget(1, 4096, 1, 0), api_key="test-key", transport=transport
        ) as reader,
        pytest.raises(ResumeError, match="retained page bytes changed"),
    ):
        list(reader.granules(first))
    assert opened == [progress.state["pages"][0]["sha256"]]
    assert live_urls == []

    (tmp_path / "valid").mkdir()

    progress, capture, first, next_url = checkpoint(tmp_path / "valid")
    transport = progress.replay_transport(None, httpx.MockTransport(live), open_blob=open_blob)
    with GovInfoDiscoveryReader(
        budget=PagedJsonBudget(1, 4096, 1, 0), api_key="test-key", transport=transport
    ) as reader:
        pages = reader.granules(first)
        assert next(pages).capture.observed_at == "first"
        with pytest.raises(CredentialRefusedError):
            next(pages)
    assert live_urls == [next_url]
    assert not progress.state["complete"]
