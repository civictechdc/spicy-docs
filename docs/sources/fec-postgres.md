# Retained FEC PostgreSQL rows

Use `spicy_docs.sources.fec.postgres.derive_postgres_table` to decode a retained
`disclosure.ofec_committee_history` custom archive. Supply its original capture,
a binary stream and a new output directory. The function verifies the complete
original, then asks the maintained PostgreSQL `pg_restore` tool for its table of
contents, native schema and SQL text. It does not connect to a database or execute
SQL. It returns source and derived-output pins, native column names and types,
the tool version and the exact decoding arguments.

`pg_restore` must already be on `PATH`; the reader does not install or download
it. The tool must support `--restrict-key`, which fixes the otherwise randomized
psql guard text using the original digest. Replay requires the recorded tool
version and every generated output pin to match. Keep the original archive and
derivation receipt. Generated SQL is derived evidence and cannot replace the
original capture.

Select `postgres_row_scope(capture, derivation=receipt)` from
`spicy_docs.sources.fec.postgres_profile`, then pass
`iter_retained_postgres_rows(scope, blob_source=...)` to the existing publisher
with `FEC_POSTGRES_ROWS_PROFILE`. The profile reuses the positional row schema
and bounded page writer. It regenerates and checks the entire derivation before
emitting native COPY observations.

Each record keeps its ordinal, original archive digest, derived SQL digest and
byte range, raw COPY fields and separately decoded values. SQL `NULL` remains
`None`; empty text remains `""`; array text such as `"{}"` remains text. Numbers,
dates, booleans, arrays and text-search vectors retain their native spelling.
Column types describe the source schema; they do not authorize coercion or
current committee relationships. The supported schema reader is deliberately
limited to this native table's simple declarations and refuses unsupported
shapes. Exhaust the iterator to establish complete COPY termination and the
whole derived-stream digest.

The decoder follows PostgreSQL's [COPY text format](https://www.postgresql.org/docs/16/sql-copy.html#SQL-COPY-FILE-FORMATS)
and uses [pg_restore script output](https://www.postgresql.org/docs/16/app-pgrestore.html).
Source qualification receipts live outside the repository under
`~/Work/corpora/fec-corpus-completion-20260930/bulk/`. They compare the complete
retained COPY payload with the earlier export and independently compare decoded
values. These receipts qualify retained inputs, not unacquired dump history.
