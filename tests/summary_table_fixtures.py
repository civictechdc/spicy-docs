"""Replay exact retained extraction observations, separately from original-PDF runs."""

import gzip
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from spicy_docs.extraction.model import Box, Observation, PageContent, PageResult, TableObservation, TextBlock
from spicy_docs.reading import summary_tables

FIXTURES = Path(__file__).parent / "fixtures/house_appendix_summaries"
PROVENANCE = json.loads((FIXTURES / "provenance.json").read_text())
BODY = (FIXTURES / PROVENANCE["fixture"]["file"]).read_bytes()
assert "sha256:" + hashlib.sha256(BODY).hexdigest() == PROVENANCE["fixture"]["sha256"]
CASES = json.loads(gzip.decompress(BODY))


def observation(case):
    blocks = tuple(TextBlock(**{**block, "box": Box(**block["box"])}) for block in case["native_blocks"])
    native = Observation("native", "\n".join(block.text for block in blocks), {}, None, blocks)
    tables = tuple(
        TableObservation(
            **{
                **table,
                "bbox": Box(**table["bbox"]),
                "cells": tuple(tuple(row) for row in table["cells"]),
                "cell_boxes": tuple(tuple(Box(**box) if box else None for box in row) for row in table["cell_boxes"]),
                "cell_details": (),
            }
        )
        for table in case["tables"]
    )
    return PageResult(case["metadata"], PageContent(blocks, (native,)), tables)


def replay(monkeypatch, reader, cases):
    pages = [case["source_page"] for case in cases]
    observed = [observation(case) for case in cases]

    def extract(_body, *, media_type, pages):
        assert media_type == "application/pdf" and pages == [page.metadata["page"] for page in observed]
        return iter(observed)

    monkeypatch.setattr(summary_tables, "DocumentExtractor", lambda *_args, **_kwargs: SimpleNamespace(extract=extract))
    return list(reader(b"offline retained extraction observations", pages=pages))
