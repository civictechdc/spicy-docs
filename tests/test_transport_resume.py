"""Continuity, interruption and native-reader replay regressions."""

import hashlib
import json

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
    for count, following in [(3, None), (2, first)]:
        with pytest.raises(ResumeError):
            progress.commit(
                url=next_url, next_url=following, capture_sha256=PIN, declared_count=count, observed_at="bad"
            )
    assert json.loads(progress.path.read_text())["next_url"] == next_url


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
    state = json.loads(progress.path.read_text())
    assert state["terminal_observed"] and not state["complete"]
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
        assert not json.loads(progress.path.read_text())["complete"]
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
