# Resume caller-selected acquisition

`spicy_docs.transport.resume` retains progress for an explicitly selected run.
Existing acquisition clients own credentials, URL admission, pacing, retries and
source validation. Hold the caller's exclusive run lock while using these helpers.
Keep the selection manifest and code identity beside each checkpoint. Changing
selection, version or scope requires another attempt directory; retain the old
attempt and its refusal evidence.

## Interrupted originals

`PartialDownload` consumes an already-open HTTPX streaming response. Start with
HTTP 200 and identity encoding. On interruption, it retains a durable partial
file and `partial-download-v1` receipt: requested/resolved locators, selection
hash, byte budget, strong ETag when supplied, total length, committed prefix hash,
observation times and completion status. It never stores request headers or raw
exception text. Only credential-free HTTPS locators are retained.

```python
transfer = PartialDownload(attempt_dir, selection_sha256=selection_pin, max_bytes=byte_budget)
# Obtain response through the caller's approved HTTP transport.
transfer.consume(response, requested_url=selected_url, observed_at=capture_time)
# After interruption, request the same entity with these headers:
headers = transfer.headers()
# The caller restricts credentials to the approved host and validates redirects.
transfer.consume(resumed_response, requested_url=selected_url, observed_at=resume_time)
result = transfer.finish(store=blob_store, expected_sha256=original_pin, expected_size=original_size)
```

Resume requires the same requested and resolved URLs, the original strong ETag,
HTTP 206, identity encoding, and a numeric `Content-Range` covering the exact
remaining bytes with the same total. HTTP 401/403 and 412 stop. A weak/missing
ETag permits initial acquisition but cannot establish safe range resume; keep
that attempt and start another. Validate source-specific magic and native
identity with the existing family reader before treating the completed file as
an accepted source. `finish` requires the selected full digest and size and uses
`LocalBlobWriter`, including its verified local reuse. It does not delete partial
files or choose a published input.

A recovered file checks its committed prefix hash before discarding a suffix
left after a crash. The durable receipt advances on completion or a caught
interruption. An abrupt process death can lose progress since the last receipt;
those uncommitted suffix bytes never become trusted continuation. Streaming stays
bounded; prefix verification and final hashing read the file sequentially.

## Interrupted GET JSON traversals

`TraversalCheckpoint` records an explicit selection hash, first URL, ordered
page digest/URL/time/count/continuation observations and terminal status. `track`
marks completion only after normal exhaustion of the source iterator, including
its final count checks; a terminal page alone remains incomplete. Commit
only source-validated, durably retained captures. Failed requests do not advance
the continuation. `track` retains scrubbed failure reasons and the pending continuation in the
checkpoint. Preserve the source client's exact refused capture beside
the checkpoint and retry that same pending request after resolving its failure.
A terminal continuation describes an observed traversal, not a frozen publisher
population or a deletion signal.

The checkpoint file (`checkpoint.json`) is an append-only journal of JSON lines:
a header written atomically, then one fsynced line per committed page, failure,
refusal or completion, so a walk of n pages writes O(n) bytes (the whole-file
format rewrote every page on every commit, O(n²)). Reopening folds the lines back
into the same state. A crash can leave only a final line that is unterminated or
unreadable; opening drops it and the reader fetches that page again, while an
unreadable line anywhere earlier refuses. The journal assumes one writer, so
hold the run lock. A checkpoint kept by the earlier whole-file format
(`traversal-checkpoint-v1`) is refused by name rather than read; retain it and
start another attempt directory.

For resume, provide ordered retained capture paths to `replay_transport`, then
start the **original family reader at the original first URL**, with its original
whole-walk page/count/identity limits. The replay transport supplies verified
prefix bytes before forwarding the first pending continuation to the caller's
live transport. It rejects skipping the prefix. This preserves GovInfo native-ID
checks and the shared reader's counts, continuation loops and bounds.

```python
progress = TraversalCheckpoint(checkpoint_path, selection_sha256=selection_pin, first_url=first_url)
transport = progress.replay_transport(retained_page_paths, approved_live_transport)
with GovInfoDiscoveryReader(budget=whole_walk_budget, api_key=api_key, transport=transport) as reader:
    pages = reader.granules(first_url, max_pages=whole_walk_page_limit)
    for page in progress.track(pages, retain_capture=retain_exact_capture, api_keys=(api_key,)):
        consume_validated_page(page)
```

The caller owns the live transport lifecycle and retains validated source
captures and failure receipts. POST requests, request-body continuation, arbitrary
media types and semantic update watermarks are outside this helper's scope.
Keep page-byte pins in addition to selected URL/query and code pins. A moving
count or population requires a separate traversal; preserve previous evidence.
Count agreement alone cannot prove an unchanged population (see
[`paged_json.py`](../../src/spicy_docs/reading/paged_json.py)). Bulk/API correction,
amendment and deletion rules remain with the destination family owner.

## Resume an OpenFEC traversal

`FecClient.api(path, params=..., resume_dir=attempt_dir)` keeps a
`TraversalCheckpoint` in `attempt_dir`. Hold `exclusive_run(attempt_dir)` (an
`flock` that a dead process releases) around the client and iterator; `api`
refuses a caller that does not. Rerun with the same `store`: committed pages
replay from that store through the unchanged parse and continuation code without
a request, pacing or request budget, marked `via: "retained-checkpoint"`. The
selection pins the first URL, `max_pages` and the reader's code; a changed query,
reader, declared exact count or page bytes refuses. Command line:
`spicy-docs-fec api ... --resume-dir DIR`.

Each committed page appends one journal line, so `--resume-dir` costs the same per
page at any walk length.

FEC byte-range resume is not wired. `PartialDownload` needs an admitted streaming
response from `BoundedAcquirer`, which `FecClient.download` does not expose;
`download` keeps whole-file retry.

## Adopt the retained traversal consumer

`RetainedGetTraversal` composes the checkpoint, original family walker and
`LocalBlobWriter`. Supply an explicit source identity, selected query and bounds
with acquisition code pins. Its `run` takes the original reader factory, native
walker and native row identity function. It retains exact accepted and safe
refused captures, observation receipts and immutable qualification reports.
Existing capture receipts and reports are verified against their content
identities before reuse. Credential-echoed refused bodies are withheld.

```python
consumer = RetainedGetTraversal(run_dir, selection=selection, first_url=first_url, max_page_bytes=page_byte_limit)
report = consumer.run(
    reader_factory=lambda transport: GovInfoDiscoveryReader(
        budget=whole_walk_budget, api_key=api_key, transport=transport
    ),
    walk=lambda reader, url: reader.granules(url, max_pages=page_limit),
    identity=lambda row: row["granuleId"],
    live_transport=approved_live_transport,
    source_identity=selection["source_identity"],
    api_keys=(api_key,),
)
```

A successful report pins the selection, consumer code and checkpoint; lists exact
page digests, URLs, observed times, counts and continuations; records prior
failures; and hashes the checked native identity set. The consumer replays a
completed retained traversal without network requests. A native/count refusal
before page yield retains its safe bounded raw response through the maintained
refusal writer. The observer keeps at most one page's byte budget in memory.
Transport-incomplete or over-bound raw fallback bytes are not presented as a
complete response; the original source refusal metadata remains the authority.

`inventory_stable` remains false. This evidence establishes a completed observed
query with checked native membership, not a frozen publisher population. It
cannot authorize confirmed inventory removals. A destination owner must separately
qualify edition, correction, deletion and bulk/API update boundaries. A capture
selection keeps its original acquisition code pins; replay qualification also
records the current consumer code hash.

## Verification

`uv run --frozen pytest -q tests/test_transport_resume.py` checks byte continuity,
terminal refusals, changed versions/ranges, altered local bytes, crash suffixes,
credential-bearing locators and full-prefix replay through the GovInfo reader. For the
checkpoint journal they cut a journal at every byte (the recovered state is exactly
its whole lines), kill a process between append and fsync, fail an append, and refuse
a whole-file checkpoint.
These bounded offline cases qualify the helper's stated behavior. They do not
qualify historical source coverage, a production crawl or an entire table rebuild.
