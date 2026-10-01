"""Native PostgreSQL COPY fidelity, deterministic decoder pins and refusal-before-release."""

import hashlib
import io
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.fec import postgres, postgres_profile
from spicy_docs.sources.fec.postgres import decode_copy_field, decoder_arguments, postgres_copy_rows, schema_columns
from spicy_docs.sources.fec.postgres_profile import (
    FEC_POSTGRES_ROWS_PROFILE,
    iter_retained_postgres_rows,
    postgres_row_scope,
)
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER


def _pin(raw):
    return {"sha256": "sha256:" + hashlib.sha256(raw).hexdigest(), "byteSize": len(raw)}


def _fixture(body=b"\\N\t\t{}\n\\\\N\tline\\nnext\t{H0AA00001}\n"):
    original = b"synthetic archive decoded by the test seam"
    capture = {
        "requestUrl": "https://www.fec.gov/files/bulk-downloads/data-dump/schedules/ofec_committee_history.dump",
        "observedAt": "2026-09-30T12:00:00Z",
        "responseSha256": _pin(original)["sha256"],
        "byteSize": len(original),
        "representation": "opaque",
    }
    sql = (
        b"SET client_encoding = 'UTF8';\nCOPY disclosure.ofec_committee_history (a, b, c) FROM stdin;\n"
        + body
        + b"\\.\n-- done\n"
    )
    derivation = {
        "table": "disclosure.ofec_committee_history",
        "toolVersion": "pg_restore (PostgreSQL) fixture",
        "arguments": decoder_arguments(capture["responseSha256"]),
        "originalSha256": capture["responseSha256"],
        "outputs": {"toc": _pin(b"toc"), "schema": _pin(b"schema"), "data": _pin(sql)},
        "columns": [{"name": name, "sql_type": "text"} for name in "abc"],
    }
    return original, capture, sql, derivation


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"\\N", None),
        (b"", ""),
        (b"{}", "{}"),
        (b"\\\\N", "\\N"),
        (b"\\b\\f\\n\\r\\t\\v\\\\", "\b\f\n\r\t\v\\"),
        (b"\\101\\x42\\q", "ABq"),
        (b"\\303\\251", "é"),
        (b"0.1000", "0.1000"),
    ],
)
def test_copy_values_keep_native_distinctions(raw, expected):
    assert decode_copy_field(raw) == expected


@pytest.mark.parametrize("raw", [b"trailing\\", b"\\0", b"\\xff", b"\x00"])
def test_incomplete_or_invalid_text_refuses(raw):
    with pytest.raises((ValueError, UnicodeError)):
        decode_copy_field(raw)


def test_every_copy_row_keeps_raw_fields_values_and_exact_coordinates():
    _, capture, sql, derived = _fixture()
    rows = list(postgres_copy_rows(io.BytesIO(sql), derivation=derived))
    assert [row["values"] for row in rows] == [[None, "", "{}"], ["\\N", "line\nnext", "{H0AA00001}"]]
    assert rows[0]["fields"] == ["\\N", "", "{}"]
    for row in rows:
        ref = row["source"]
        assert (
            sql[ref["byte_offset"] : ref["byte_offset"] + ref["byte_length"]]
            == ("\t".join(row["fields"]) + "\n").encode()
        )
        assert ref["original_sha256"] == capture["responseSha256"]
        assert ref["sha256"] != capture["responseSha256"]


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.replace(b"\\.\n", b""),
        lambda b: b.replace(b"(a, b, c)", b"(a, c, b)"),
        lambda b: b.replace(b"UTF8", b"LATIN1"),
        lambda b: b.replace(b"\\N\t\t{}", b"\\N\t{}"),
        lambda b: b + b"COPY disclosure.ofec_committee_history (a, b, c) FROM stdin;\n\\.\n",
        lambda b: b[:-1],
    ],
)
def test_copy_structural_refusals_even_when_changed_bytes_are_pinned(change):
    _, _, sql, derived = _fixture()
    changed = change(sql)
    derived["outputs"]["data"] = _pin(changed)
    with pytest.raises(ValueError):
        list(postgres_copy_rows(io.BytesIO(changed), derivation=derived))


def test_changed_derived_stream_refuses_at_full_exhaustion():
    _, _, sql, derived = _fixture()
    with pytest.raises(ValueError, match="retained pin"):
        list(postgres_copy_rows(io.BytesIO(sql.replace(b"done", b"DONE")), derivation=derived))


def test_schema_native_names_and_types_come_from_the_dump():
    raw = b"CREATE TABLE disclosure.ofec_committee_history (\n    idx bigint,\n    cycle numeric(4,0),\n    candidate_ids text[]\n);\n"
    assert schema_columns(raw) == [
        {"name": "idx", "sql_type": "bigint"},
        {"name": "cycle", "sql_type": "numeric(4,0)"},
        {"name": "candidate_ids", "sql_type": "text[]"},
    ]
    for changed in (
        raw.replace(b"bigint", b"bigint DEFAULT 0"),
        raw.replace(b"cycle numeric", b"idx numeric"),
        raw + raw,
        raw.replace(b"disclosure", b"other"),
    ):
        with pytest.raises(ValueError):
            schema_columns(changed)


def _publish(tmp_path, monkeypatch, *, wrong=False):
    original, capture, sql, derivation = _fixture()
    scope = postgres_row_scope(capture, derivation=derivation, max_records_per_page=1)

    def decode(stream, *, capture, output_directory):
        assert stream.read() == original
        output_directory.mkdir()
        (output_directory / "data.sql").write_bytes(sql)
        return {**derivation, "toolVersion": "changed"} if wrong else derivation

    monkeypatch.setattr(postgres_profile, "derive_postgres_table", decode)
    store = LocalSourceNativeBlobStore(tmp_path / "blobs")
    store.put_blob(capture["responseSha256"], len(original), [original])
    profile = FEC_POSTGRES_ROWS_PROFILE
    release = SourceNativeReleasePublisher(
        profile, blob_store=store, clock=lambda: datetime(2026, 9, 30, 12, tzinfo=UTC)
    ).publish(
        iter_retained_postgres_rows(scope, blob_source=store),
        build=SourceNativeReleaseBuild(query_scope=scope, producer=PRODUCER, started_at="2026-09-30T11:00:00Z"),
        destination=tmp_path / "release",
    )
    reader = SourceNativeReleaseReader(
        LocalMemberSource(release.root),
        blob_source=store,
        profile=profile,
        expected_pin=release.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )
    return reader, original, capture


def test_original_only_acquisition_full_release_replay(tmp_path, monkeypatch):
    reader, original, capture = _publish(tmp_path, monkeypatch)
    rows = list(reader.iter_records())
    assert [x["record"]["record"]["values"] for x in rows] == [[None, "", "{}"], ["\\N", "line\nnext", "{H0AA00001}"]]
    assert reader.collection_outcome["acquisitionEvidenceCount"] == 1
    assert b"".join(reader.iter_evidence(capture["responseSha256"])) == original
    # SourceNativeReleasePublisher runs complete source replay before sealing.


def test_decoder_change_refuses_before_release(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="decoder outputs"):
        _publish(tmp_path, monkeypatch, wrong=True)
    assert not (tmp_path / "release").exists()


def test_scope_refuses_changed_decoder_arguments():
    _, capture, _, derived = _fixture()
    derived["arguments"] = {}
    with pytest.raises(ValueError, match="arguments"):
        postgres_row_scope(capture, derivation=derived)


class _Process:
    """Track process resources without invoking PostgreSQL or a shell."""

    def __init__(self, stdout, *, exit_code=0):
        self.stdout = stdout
        self.exit_code = exit_code
        self.returncode = None
        self.killed = False
        self.waits = 0

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True
        self.exit_code = -9

    def wait(self):
        self.waits += 1
        self.returncode = self.exit_code
        return self.returncode


def _mock_process(monkeypatch, stdout, *, exit_code=0, diagnostics=b""):
    process = _Process(stdout, exit_code=exit_code)
    calls = []

    def start(arguments, *, stdout, stderr):
        calls.append(arguments)
        assert stdout is postgres.subprocess.PIPE
        stderr.write(diagnostics)
        return process

    monkeypatch.setattr(postgres.subprocess, "Popen", start)
    return process, calls


def test_decoder_process_accepts_exact_bound_and_closes_stdout(tmp_path, monkeypatch):
    process, calls = _mock_process(monkeypatch, io.BytesIO(b"sql\n"))
    target = tmp_path / "data.sql"
    postgres._run(["--data-only", "archive.dump"], target, limit=4)
    assert target.read_bytes() == b"sql\n"
    assert calls == [["pg_restore", "--data-only", "archive.dump"]]
    assert process.waits == 1 and not process.killed and process.stdout.closed


@pytest.mark.parametrize("failure", ["overflow", "exit", "diagnostics", "read", "existing-output"])
def test_decoder_process_failure_refuses_and_closes_resources(tmp_path, monkeypatch, failure):
    class BrokenRead(io.BytesIO):
        def read(self, size=-1):
            raise OSError("synthetic pipe read failure")

    stdout = BrokenRead() if failure == "read" else io.BytesIO(b"sql\n")
    process, _ = _mock_process(
        monkeypatch,
        stdout,
        exit_code=1 if failure == "exit" else 0,
        diagnostics=b"synthetic warning\n" if failure == "diagnostics" else b"",
    )
    target = tmp_path / "data.sql"
    if failure == "existing-output":
        target.write_bytes(b"keep this existing evidence")
    expected = OSError if failure in {"read", "existing-output"} else ValueError
    with pytest.raises(expected):
        postgres._run(["--data-only", "archive.dump"], target, limit=3 if failure == "overflow" else 4)
    assert process.waits == 1 and process.stdout.closed
    assert process.killed is (failure in {"overflow", "read", "existing-output"})
    if failure == "existing-output":
        assert target.read_bytes() == b"keep this existing evidence"
    if failure == "overflow":
        assert target.stat().st_size <= 3


def _mock_derivation(monkeypatch, *, schema=None, version=b"pg_restore (PostgreSQL) fixture\n"):
    _, _, sql, _ = _fixture()
    schema = schema or b"CREATE TABLE disclosure.ofec_committee_history (\n    a text,\n    b text,\n    c text\n);\n"
    outputs = {"toc": b"native table of contents\n", "schema": schema, "data": sql}
    calls = []

    def tool_version(arguments, **kwargs):
        assert arguments == ["pg_restore", "--version"]
        assert kwargs == {"check": True, "capture_output": True, "timeout": 30}
        return SimpleNamespace(stdout=version)

    def decode(arguments, output, *, limit):
        calls.append(arguments)
        assert output.stem in outputs and len(outputs[output.stem]) <= limit
        assert postgres.Path(arguments[-1]).read_bytes() == _fixture()[0]
        output.write_bytes(outputs[output.stem])

    monkeypatch.setattr(postgres.subprocess, "run", tool_version)
    monkeypatch.setattr(postgres, "_run", decode)
    return outputs, calls


def test_derivation_short_reads_preserve_original_tool_and_output_pins(tmp_path, monkeypatch):
    class ShortReads(io.BytesIO):
        def read(self, size=-1):
            assert size > 0
            return super().read(min(size, 3))

    original, capture, _, _ = _fixture()
    outputs, calls = _mock_derivation(monkeypatch)
    receipt = postgres.derive_postgres_table(ShortReads(original), capture=capture, output_directory=tmp_path / "out")
    assert receipt["originalSha256"] == capture["responseSha256"]
    assert receipt["toolVersion"] == "pg_restore (PostgreSQL) fixture"
    assert receipt["columns"] == [{"name": name, "sql_type": "text"} for name in "abc"]
    assert receipt["outputs"] == {kind: _pin(raw) for kind, raw in outputs.items()}
    assert [call[:-1] for call in calls] == list(decoder_arguments(capture["responseSha256"]).values())
    assert all(not postgres.Path(call[-1]).exists() for call in calls)


@pytest.mark.parametrize("damage", ["digest", "short", "long", "version", "schema"])
def test_derivation_refuses_invalid_input_or_tool_output_without_receipt(tmp_path, monkeypatch, damage):
    original, capture, _, _ = _fixture()
    schema = b"CREATE TABLE other.table (\n    a text\n);\n" if damage == "schema" else None
    _, calls = _mock_derivation(
        monkeypatch,
        schema=schema,
        version=b"another executable\n" if damage == "version" else b"pg_restore (PostgreSQL) fixture\n",
    )
    if damage == "digest":
        capture["responseSha256"] = "sha256:" + "0" * 64
    elif damage == "short":
        original = original[:-1]
    elif damage == "long":
        original += b"x"
    with pytest.raises(ValueError):
        postgres.derive_postgres_table(io.BytesIO(original), capture=capture, output_directory=tmp_path / "out")
    if damage == "schema":
        assert len(calls) == 3
        assert all(not postgres.Path(call[-1]).exists() for call in calls)
    else:
        assert calls == []
