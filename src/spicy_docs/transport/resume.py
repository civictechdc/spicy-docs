"""Durable caller-owned byte and traversal checkpoints; no source selection.

Requests, retries and source admission remain with existing acquisition clients.
A checkpoint proves custody and continuity, never publisher-wide completeness.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from rulespec_artifacts import LocalBlobWriter

from spicy_docs.transport import byte_range
from spicy_docs.transport.credentials import CredentialRefusedError, scrub_credential, scrub_record


class ResumeError(ValueError):
    """A retained checkpoint or a response cannot establish safe continuity."""


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _url(value: str) -> str:
    if not isinstance(value, str):
        raise ResumeError("checkpoint requires a credential-free HTTPS locator")
    parts = urlsplit(value)
    secrets = {
        "api_key",
        "apikey",
        "api-key",
        "key",
        "token",
        "access_token",
        "x-amz-credential",
        "x-amz-signature",
        "x-amz-security-token",
    }
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.fragment
        or any(k.lower() in secrets for k, _ in parse_qsl(parts.query))
    ):
        raise ResumeError("checkpoint requires a credential-free HTTPS locator")
    return value


def write_json_atomic(path: Path, value: dict) -> None:
    """Replace ``path`` with ``value`` as one JSON line; a crash leaves the old file or the new, never a torn one."""
    descriptor, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    with os.fdopen(descriptor, "w") as output:
        json.dump(value, output, sort_keys=True)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    temporary.replace(path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _load(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ResumeError("checkpoint is missing or unreadable") from error
    if not isinstance(value, dict):
        raise ResumeError("checkpoint must be a JSON object")
    return value


def _sha(value: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None:
        raise ResumeError("expected a SHA-256 identity")
    return value


def _reason(error: Exception, api_keys: tuple[str, ...]) -> str:
    """One scrubbed line; scrub before truncating, or a key prefix can survive."""
    return scrub_credential(str(error), *api_keys).replace("\n", " ")[:500]


class PartialDownload:
    """One retained entity version, exclusively owned by a caller holding its run lock.

    Responses use the standard HTTPX shape (status_code, url, headers,
    iter_raw). Pass an already-open streaming response; this class makes no
    requests and never follows redirects or forwards credentials.
    """

    def __init__(self, directory: Path, *, selection_sha256: str, max_bytes: int):
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ResumeError("max_bytes must be a positive integer")
        self.directory = directory
        self.selection = _sha(selection_sha256)
        self.max_bytes = max_bytes
        self.partial = directory / "partial.bin"
        self.receipt = directory / "partial.json"
        directory.mkdir(parents=True, exist_ok=True)

    def _state(self) -> dict:
        state = _load(self.receipt)
        if state.get("selection_sha256") != self.selection or state.get("max_bytes") != self.max_bytes:
            raise ResumeError("partial selection or byte budget changed")
        offset = state.get("bytes")
        if type(offset) is not int or not 0 <= offset <= self.max_bytes:
            raise ResumeError("invalid checkpoint byte offset")
        if self.partial.is_symlink() or not self.partial.is_file() or self.partial.stat().st_size < offset:
            raise ResumeError("retained partial is missing or shorter than its checkpoint")
        # A crash may leave an uncommitted suffix. Validate the committed prefix
        # before truncating that suffix; never silently bless changed local bytes.
        digest = hashlib.sha256()
        with self.partial.open("rb") as source:
            remaining = offset
            while remaining:
                chunk = source.read(min(remaining, 1024 * 1024))
                digest.update(chunk)
                remaining -= len(chunk)
        if "sha256:" + digest.hexdigest() != state.get("sha256"):
            raise ResumeError("retained partial prefix hash changed")
        if self.partial.stat().st_size > offset:
            with self.partial.open("r+b") as output:
                output.truncate(offset)
        return state

    def headers(self) -> dict[str, str]:
        """Require a strong version before requesting the exact remaining range."""
        state = self._state()
        if state["complete"]:
            raise ResumeError("download is already complete")
        if not state["etag"]:
            raise ResumeError(
                "safe range resume requires a strong original ETag; retain this attempt and start another"
            )
        return {"Accept-Encoding": "identity", "Range": f"bytes={state['bytes']}-", "If-Match": state["etag"]}

    def consume(self, response, *, requested_url: str, observed_at: str) -> dict:
        """Admit framing before appending; checkpoint a durable prefix on interruption."""
        requested_url = _url(requested_url)
        resolved = _url(str(response.url))
        status = response.status_code
        if status in {401, 403}:
            raise CredentialRefusedError(f"acquisition HTTP {status} access refused")
        if status == 412:
            raise ResumeError("entity version precondition failed")

        def header(name):
            values = response.headers.get_list(name)
            if len(values) > 1:
                raise ResumeError("repeated response framing header")
            return values[0].strip() if values else None

        if (header("Content-Encoding") or "identity").lower() != "identity":
            raise ResumeError("range transfer requires identity encoding")
        etag = header("ETag")
        strong = etag if etag and re.fullmatch(r'"[\x21\x23-\x7e\x80-\xff]*"', etag) else None
        length = header("Content-Length")
        if length is not None and re.fullmatch(r"[0-9]+", length) is None:
            raise ResumeError("invalid Content-Length")
        length = int(length) if length is not None else None
        content_range = header("Content-Range")
        if self.receipt.exists():
            state = self._state()
            if state["complete"]:
                raise ResumeError("download is already complete")
            if requested_url != state["requested_url"] or resolved != state["resolved_url"]:
                raise ResumeError("response locator differs from retained entity")
            if not state["etag"] or strong != state["etag"] or status != 206:
                raise ResumeError("resume requires HTTP 206 and the original strong ETag")
            stated = byte_range.content_range(content_range)
            if stated is None:
                raise ResumeError("resume requires numeric Content-Range")
            start, end, total = stated
            if (
                start != state["bytes"]
                or end != total - 1
                or total <= start
                or (state["total"] is not None and total != state["total"])
                or (length is not None and length != total - start)
            ):
                raise ResumeError("range does not cover the exact retained remainder")
            state["total"] = total
        else:
            if status != 200 or content_range is not None:
                raise ResumeError("initial transfer requires HTTP 200 without Content-Range")
            if self.partial.exists():
                raise ResumeError("unreceipted partial exists; retain it and choose another attempt directory")
            state: dict[str, Any] = {
                "format": "partial-download-v1",
                "selection_sha256": self.selection,
                "requested_url": requested_url,
                "resolved_url": resolved,
                "etag": strong,
                "total": length,
                "bytes": 0,
                "max_bytes": self.max_bytes,
                "sha256": "sha256:" + hashlib.sha256(b"").hexdigest(),
                "complete": False,
                "observations": [],
            }
            self.partial.touch(exist_ok=False)
        if state["total"] is not None and state["total"] > self.max_bytes:
            raise ResumeError("entity exceeds the selected byte budget")
        state["observations"].append({"observed_at": observed_at, "status": status, "offset": state["bytes"]})
        write_json_atomic(self.receipt, state)
        with self.partial.open("ab") as output:
            try:
                for chunk in response.iter_raw():
                    if state["bytes"] + len(chunk) > self.max_bytes:
                        raise ResumeError("response exceeded the selected byte budget")
                    if state["total"] is not None and state["bytes"] + len(chunk) > state["total"]:
                        raise ResumeError("response exceeded its stated entity length")
                    output.write(chunk)
                    state["bytes"] += len(chunk)
                if state["bytes"] == 0 or (state["total"] is not None and state["bytes"] != state["total"]):
                    raise ResumeError("response ended before its complete entity length")
                state["complete"] = True
            finally:
                output.flush()
                os.fsync(output.fileno())
                state["sha256"] = _digest(self.partial)
                write_json_atomic(self.receipt, state)
        return state

    def finish(self, *, store: Path, expected_sha256: str, expected_size: int) -> dict:
        """Validate the complete original and reuse the maintained blob writer."""
        state = self._state()
        if not state["complete"] or state["bytes"] != expected_size or state["sha256"] != _sha(expected_sha256):
            raise ResumeError("complete entity differs from selected size or digest")
        with self.partial.open("rb") as source:
            result = LocalBlobWriter(store).put(
                iter(lambda: source.read(1024 * 1024), b""),
                max_bytes=self.max_bytes,
                expected_digest=expected_sha256,
                expected_size=expected_size,
            )
        return {
            "sha256": result.digest,
            "bytes": result.byte_size,
            "blob_path": result.object_key,
            "reused": result.reused,
            "receipt": str(self.receipt),
        }


class TraversalCheckpoint:
    """Retain validated page pins and continuation without claiming a frozen crawl.

    Caller validates pages through the existing source reader before committing.
    Resume must replay retained pages through that reader's count/identity checks;
    a changing publisher requires a new traversal, preserving the old one.

    The file is an append-only journal, so a walk of n pages writes O(n) bytes:
    an atomically created header line, then one fsynced JSON line per page,
    failure, refusal or completion. ``state`` is the fold of those lines, and
    reopening folds them again. A final line that is unterminated or unreadable
    is the crash tail of an append that never returned, so it is dropped; any
    unreadable line before it refuses. Hold the caller's exclusive run lock: the
    journal assumes one writer, and opening an existing journal writes (it
    truncates a torn tail), so never open one only to inspect a live attempt.
    """

    FORMAT = "traversal-checkpoint-v2"
    _PAGE_KEYS = frozenset({"url", "next_url", "sha256", "declared_count", "observed_at"})

    def __init__(self, path: Path, *, selection_sha256: str, first_url: str):
        self.path = path
        selection = _sha(selection_sha256)
        first_url = _url(first_url)
        self.state: dict[str, Any] = {
            "selection_sha256": selection,
            "first_url": first_url,
            "next_url": first_url,
            "pages": [],
            "complete": False,
            "failures": [],
        }
        self._urls: set[str] = set()
        self._size: int | None = None  # None: the file may hold a partial line, so no record may follow it
        if path.exists():
            self._recover()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            # One line, so the journal's first record lands whole or not at all.
            write_json_atomic(path, {"format": self.FORMAT, "selection_sha256": selection, "first_url": first_url})
            self._size = path.stat().st_size

    def _recover(self) -> None:
        try:
            data = self.path.read_bytes()
        except OSError as error:
            raise ResumeError("checkpoint is missing or unreadable") from error
        *lines, tail = data.split(b"\n")
        try:
            header = json.loads(lines[0])
        except (IndexError, ValueError) as error:
            raise ResumeError("checkpoint is missing or unreadable") from error
        found = header.get("format") if isinstance(header, dict) else None
        if found == "traversal-checkpoint-v1":
            raise ResumeError(
                "whole-file traversal checkpoint (v1) is no longer read; retain it and start another attempt"
            )
        if found != self.FORMAT:
            raise ResumeError("unrecognized traversal checkpoint format")
        if header.get("selection_sha256") != self.state["selection_sha256"] or (
            header.get("first_url") != self.state["first_url"]
        ):
            raise ResumeError("traversal selection changed")
        records = lines[1:]
        torn = len(tail)
        for index, line in enumerate(records, start=1):
            try:
                record = json.loads(line)
            except ValueError:
                if index < len(records) or tail:
                    raise ResumeError(f"checkpoint journal line {index + 1} is unreadable") from None
                torn = len(line) + 1  # a terminated but unreadable final line is torn too
                break
            self._apply(*self._check(record))
        self._size = len(data) - torn
        if torn:
            with self.path.open("r+b") as output:
                output.truncate(self._size)
                os.fsync(output.fileno())

    def _check(self, record: Any) -> tuple[str, Any]:
        """Admit one record against the folded state, mutating nothing."""
        if not isinstance(record, dict) or len(record) != 1:
            raise ResumeError("malformed checkpoint record")
        ((kind, value),) = record.items()
        state = self.state
        if kind == "page":
            if not isinstance(value, dict) or value.keys() != self._PAGE_KEYS:
                raise ResumeError("malformed checkpoint page")
            url = _url(value["url"])
            _sha(value["sha256"])
            if state["complete"] or url != state["next_url"]:
                raise ResumeError("page differs from the pending continuation")
            next_url = value["next_url"]
            if next_url is not None:
                next_url = _url(next_url)
                if next_url == url or next_url in self._urls:
                    raise ResumeError("traversal repeats a continuation")
                if urlsplit(next_url).netloc != urlsplit(state["first_url"]).netloc:
                    raise ResumeError("continuation leaves the selected host")
            if state["pages"] and value["declared_count"] != state["pages"][0]["declared_count"]:
                raise ResumeError("declared count changed; retain this traversal and start another")
        elif kind == "failure":
            if not isinstance(value, dict) or value.keys() != {"pending_url", "reason"}:
                raise ResumeError("malformed checkpoint failure")
        elif kind == "refusal":
            if not isinstance(value, dict) or not state["failures"]:
                raise ResumeError("checkpoint refusal has no failure to describe")
        elif kind == "complete":
            if value is not True or not state["pages"] or state["next_url"] is not None:
                raise ResumeError("checkpoint completes before its terminal page")
        else:
            raise ResumeError("unrecognized checkpoint record")
        return kind, value

    def _apply(self, kind: str, value: Any) -> None:
        state = self.state
        if kind == "page":
            state["pages"].append(value)
            self._urls.add(value["url"])
            state["next_url"] = value["next_url"]
        elif kind == "failure":
            state["failures"].append(value)
        elif kind == "refusal":
            state["failures"][-1]["refusal"] = value
        if kind != "refusal":
            state["complete"] = kind == "complete"

    def _append(self, line: bytes) -> None:
        """Write one durable line; a failed write is rolled back so no partial line precedes the next record.

        If the rollback fails too, this instance refuses every later record; the next open drops the torn tail.
        """
        if self._size is None:
            raise ResumeError("checkpoint journal is in an unknown state; reopen it")
        with self.path.open("ab", buffering=0) as output:
            try:
                if output.write(line) != len(line):
                    raise OSError("short checkpoint write")
                os.fsync(output.fileno())
            except BaseException:
                size, self._size = self._size, None
                output.truncate(size)
                self._size = size
                raise
        self._size += len(line)

    def _record(self, record: dict) -> None:
        line = (json.dumps(record, sort_keys=True) + "\n").encode()
        kind, value = self._check(json.loads(line))  # exactly what reopening will fold
        self._append(line)
        self._apply(kind, value)

    def commit(
        self, *, url: str, next_url: str | None, capture_sha256: str, declared_count: int | None, observed_at: str
    ) -> None:
        """Advance only after the caller retains and validates the exact page bytes."""
        page = {
            "url": url,
            "next_url": next_url,
            "sha256": capture_sha256,
            "declared_count": declared_count,
            "observed_at": observed_at,
        }
        self._record({"page": page})

    def _record_failure(self, error: Exception, api_keys: tuple[str, ...]) -> None:
        """Keep a scrubbed failure beside the pending continuation; the traversal is not complete."""
        self._record({"failure": {"pending_url": self.state["next_url"], "reason": _reason(error, api_keys)}})

    def _attach_refusal(self, refusal: dict, api_keys: tuple[str, ...]) -> None:
        """Describe the exact refused capture of the latest failure."""
        self._record({"refusal": scrub_record(refusal, *api_keys)})

    def track(self, pages: Iterable, *, retain_capture: Callable, api_keys: tuple[str, ...] = ()) -> Iterator:
        """Commit page custody, then complete only after the original iterator validates exhaustion.

        ``retain_capture`` durably retains exact source bytes before returning.
        It is not invoked for already-pinned prefix pages. Early consumer exit
        leaves the traversal incomplete, including after a terminal page yield.
        """
        prefix = list(self.state["pages"])
        observed = 0
        try:
            for page in pages:
                if page.page_index != observed:
                    raise ResumeError("reader page order differs from checkpoint")
                if observed < len(prefix):
                    if (
                        page.capture.requested_url != prefix[observed]["url"]
                        or page.sha256 != prefix[observed]["sha256"]
                    ):
                        raise ResumeError("reader prefix differs from retained capture")
                else:
                    retain_capture(page.capture)
                    self.commit(
                        url=page.capture.requested_url,
                        next_url=page.next_url,
                        capture_sha256=page.sha256,
                        declared_count=page.declared_count,
                        observed_at=page.capture.observed_at,
                    )
                observed += 1
                yield page
        except Exception as error:
            self._record_failure(error, api_keys)
            raise
        if observed < len(prefix) or not observed or self.state["next_url"] is not None:
            raise ResumeError("reader ended without validating the selected terminal traversal")
        if not self.state["complete"]:
            self._record({"complete": True})

    def verify_captures(self, captures: Iterable[Path]) -> None:
        """Check ordered local capture bytes before resuming validation or requests."""
        paths = list(captures)
        if len(paths) != len(self.state["pages"]):
            raise ResumeError("retained page selection differs from the checkpoint")
        for path, page in zip(paths, self.state["pages"], strict=True):
            if _digest(path) != page["sha256"]:
                raise ResumeError("retained page bytes changed")

    def replay_transport(self, captures: Iterable[Path] | None, live, *, open_blob=None):
        """Replay a verified GET prefix through the original reader before live HTTP.

        Callers pass local files or open each original by its digest from a
        retained blob store. POST needs request-body pins and is unsupported.
        The caller owns the live transport lifecycle. Local attempts bypass
        network pacing; live continuation keeps ordinary pacing.
        """
        import httpx

        pages = list(self.state["pages"])  # commits must not extend the replay prefix
        if open_blob is None:
            paths = list(captures or ())
            self.verify_captures(paths)

            def open_page(index):
                return paths[index].open("rb")

        else:
            if captures is not None:
                raise ResumeError("pass retained capture paths or a blob opener")

            def open_page(index):
                return open_blob(pages[index]["sha256"])

        checkpoint = self

        class VerifiedStream(httpx.SyncByteStream):
            def __init__(self, index):
                self.index = index

            def __iter__(self):
                digest = hashlib.sha256()
                with open_page(self.index) as source:
                    for chunk in iter(lambda: source.read(64 * 1024), b""):
                        digest.update(chunk)
                        yield chunk
                if "sha256:" + digest.hexdigest() != pages[self.index]["sha256"]:
                    raise ResumeError("retained page bytes changed before replay")

        class PrefixTransport(httpx.BaseTransport):
            def __init__(self):
                self.index = 0

            def replay_response(self, request):
                """Return pinned local bytes; None leaves live dispatch to the client."""
                if request.method != "GET":
                    raise ResumeError("retained-prefix replay supports GET only")
                if self.index < len(pages):
                    page = pages[self.index]
                    if str(request.url) != page["url"]:
                        raise ResumeError("reader request differs from retained prefix")
                    index = self.index
                    self.index += 1
                    return httpx.Response(
                        200,
                        headers={"Content-Type": "application/json"},
                        stream=VerifiedStream(index),
                        request=request,
                        extensions={"spicy_docs_retained_observed_at": page["observed_at"]},
                    )
                if (
                    self.index == len(pages)
                    and pages
                    and (checkpoint.state["complete"] or str(request.url) != checkpoint.state["next_url"])
                ):
                    raise ResumeError("live request differs from checkpoint continuation")
                return None

            def handle_request(self, request):
                retained = self.replay_response(request)
                if retained is not None:
                    return retained
                self.index += 1
                return live.handle_request(request)

        return PrefixTransport()


class RetainedGetTraversal:
    """Use the original family walker with durable captures and native membership evidence.

    This consumer composes existing family readers, checkpoints and blob storage.
    It qualifies the observed selected traversal, never inventory stability or
    publisher deletion. Hold an exclusive caller run lock for ``directory``.
    """

    def __init__(self, directory: Path, *, selection: dict, first_url: str, max_page_bytes: int):
        if type(max_page_bytes) is not int or max_page_bytes <= 0:
            raise ResumeError("max_page_bytes must be positive")
        if scrub_record(selection) != selection:
            raise ResumeError("selection must not retain credentials")
        self.directory = directory
        self.max_page_bytes = max_page_bytes
        selection_bytes = json.dumps(selection, sort_keys=True, separators=(",", ":")).encode()
        self.selection_pin = "sha256:" + hashlib.sha256(selection_bytes).hexdigest()
        directory.mkdir(parents=True, exist_ok=True)
        manifest = directory / "selection.json"
        if manifest.exists():
            if _load(manifest) != selection:
                raise ResumeError("retained traversal selection changed")
        else:
            write_json_atomic(manifest, selection)
        self.selection = selection
        self.progress = TraversalCheckpoint(
            directory / "checkpoint.json", selection_sha256=self.selection_pin, first_url=first_url
        )
        self.store = directory / "captures"
        self.writer = LocalBlobWriter(self.store)

    @staticmethod
    def _immutable_metadata(path: Path, value: dict) -> None:
        encoded = (json.dumps(value, sort_keys=True) + "\n").encode()
        if path.exists():
            if path.is_symlink() or path.read_bytes() != encoded:
                raise ResumeError("retained metadata differs from its content identity")
        else:
            write_json_atomic(path, value)

    def _verify_metadata(self) -> None:
        for name in ("capture-receipts", "qualifications"):
            folder = self.directory / name
            for path in folder.glob("*.json"):
                value = _load(path)
                name_pin = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
                if path.stem != name_pin:
                    raise ResumeError("retained metadata content identity changed")
                self._immutable_metadata(path, value)

    def run(
        self,
        *,
        reader_factory: Callable,
        walk: Callable,
        identity: Callable,
        live_transport,
        source_identity: str,
        api_keys: tuple[str, ...] = (),
    ) -> dict:
        """Walk from the first URL, validating retained prefix and all source checks.

        ``reader_factory(transport)`` returns the original context-managed family
        reader. ``walk(reader, first_url)`` returns its native page iterator, with
        the selected whole-walk bounds. ``identity(row)`` states the source's
        native identity, not a downstream table's interpretation.
        """
        if self.selection.get("source_identity") != source_identity:
            raise ResumeError("source identity differs from selected traversal")
        self._verify_metadata()
        paths = [self.store / "sha256" / p["sha256"][7:] for p in self.progress.state["pages"]]
        transport = self.progress.replay_transport(paths, live_transport)
        # Native/count checks may refuse after source page parsing but before
        # yielding to the consumer. Keep one bounded raw attempt for that case.
        from dataclasses import replace

        import httpx

        from spicy_docs.reading.refusals import RefusedResponse, attach_refused_response, retain_refused_response

        last_attempt: dict[str, Any] = {}
        byte_bound = self.max_page_bytes

        class ObservedTransport(httpx.BaseTransport):
            def replay_response(self, request):
                last_attempt.clear()
                response = transport.replay_response(request)
                return None if response is None else self._observe(request, response)

            def handle_request(self, request):
                last_attempt.clear()
                return self._observe(request, transport.handle_request(request))

            def _observe(self, request, response):
                last_attempt.clear()
                last_attempt.update(url=str(request.url), body=bytearray(), complete=False)
                last_attempt["media_type"] = response.headers.get("Content-Type", "application/octet-stream")
                original = response.stream

                class ObservedStream(httpx.SyncByteStream):
                    def __iter__(self):
                        for chunk in original:
                            if len(last_attempt["body"]) + len(chunk) <= byte_bound:
                                last_attempt["body"].extend(chunk)
                            else:
                                last_attempt["over_bound"] = True
                            yield chunk
                        last_attempt["complete"] = True

                    def close(self):
                        original.close()

                response.stream = ObservedStream()
                return response

        native_ids: set[str] = set()

        def retain(capture):
            if capture.method != "GET" or capture.request_body is not None or capture.content_encoding != "identity":
                raise ResumeError("retained consumer supports identity-encoded GET captures only")
            self.writer.put(
                [capture.body],
                max_bytes=self.max_page_bytes,
                expected_digest=capture.sha256,
                expected_size=capture.byte_size,
            )
            receipt = {
                "requested_url": capture.requested_url,
                "resolved_url": capture.resolved_url,
                "status_code": capture.status_code,
                "content_type": capture.content_type,
                "observed_at": capture.observed_at,
                "sha256": capture.sha256,
                "bytes": capture.byte_size,
            }
            receipt_name = hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest() + ".json"
            receipts = self.directory / "capture-receipts"
            receipts.mkdir(exist_ok=True)
            path = receipts / receipt_name
            self._immutable_metadata(path, receipt)

        try:
            with reader_factory(ObservedTransport()) as reader:

                def checked_pages():
                    for page in walk(reader, self.progress.state["first_url"]):
                        for row in page.records:
                            value = identity(row)
                            if not isinstance(value, str) or not value or value != value.strip() or value in native_ids:
                                raise ResumeError("native inventory identity is missing, padded or repeated")
                            native_ids.add(value)
                        yield page

                for _page in self.progress.track(checked_pages(), retain_capture=retain, api_keys=api_keys):
                    pass
        except Exception as error:
            if (
                not isinstance(error, CredentialRefusedError)
                and last_attempt.get("complete")
                and not last_attempt.get("over_bound")
            ):
                attach_refused_response(
                    error,
                    RefusedResponse(
                        last_attempt["url"],
                        "traversal-validation",
                        bytes(last_attempt["body"]),
                        last_attempt["media_type"],
                    ),
                )
            refusal = getattr(error, "refused_response", None)
            if (
                isinstance(refusal, RefusedResponse)
                and refusal.response_bytes is not None
                and any(key and key.encode() in refusal.response_bytes for key in api_keys)
            ):
                error.__dict__["refused_response"] = replace(
                    refusal,
                    response_bytes=None,
                    unavailable_reason="credential echoed in response; bytes not retained",
                )
            receipt = retain_refused_response(
                error,
                store=self.store,
                max_bytes=self.max_page_bytes,
                credential=api_keys[0] if api_keys else "",
            )
            state = self.progress.state
            # track normally records the reason. Factory/admission failures can
            # happen before it starts, so retain an actionable failure there too.
            if (
                state["complete"]
                or not state["failures"]
                or state["failures"][-1]["reason"] != _reason(error, api_keys)
            ):
                self.progress._record_failure(error, api_keys)
            if receipt is not None:
                self.progress._attach_refusal(receipt, api_keys)
            raise
        report = {
            "format": "retained-get-traversal-qualification-v1",
            "source_identity": source_identity,
            "selection_sha256": self.selection_pin,
            "consumer_code_sha256": _digest(Path(__file__)),
            "selection": self.selection,
            "status": "complete-observed-traversal",
            "inventory_stable": False,
            "native_identity_count": len(native_ids),
            "native_identity_set_sha256": "sha256:"
            + hashlib.sha256(json.dumps(sorted(native_ids)).encode()).hexdigest(),
            "checkpoint_sha256": _digest(self.progress.path),
            "pages": self.progress.state["pages"],
            "failures": self.progress.state["failures"],
            "limits": "Original family reader completed and native identity membership checked. No frozen publisher population, semantic update watermark or deletion is proved.",
        }
        report_name = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest() + ".json"
        reports = self.directory / "qualifications"
        reports.mkdir(exist_ok=True)
        self._immutable_metadata(reports / report_name, report)
        return report
