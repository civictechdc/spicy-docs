"""Reviewed PDF facts require exact input pins and private retention."""

from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards.common import ScorecardSourceError, SourceDocument
from spicy_docs.sources.scorecards.qualified_observations import retain_qualified
from spicy_docs.transport.captured import CapturedBodyResponse

PDF = b"%PDF-1.7 synthetic source %%EOF"
FACTS = b'{"members":[{"name":"Example","grade":"A+"}]}'


def retain(callback, *, pdf=PDF, facts=FACTS):
    document = SourceDocument(
        "private-source",
        CapturedBodyResponse(
            "https://example.org/report.pdf",
            "https://example.org/report.pdf",
            200,
            "application/pdf",
            "2026-10-04T00:00:00Z",
            pdf,
        ),
    )
    return retain_qualified(
        document,
        facts,
        callback,
        source_sha256=sha256(PDF).hexdigest(),
        observations_sha256=sha256(FACTS).hexdigest(),
        stage="synthetic:qualified",
    )


def test_original_and_semantic_bytes_reach_private_writer():
    seen = []
    identifier = str(uuid4())

    def callback(document, body, *, stage):
        seen.append((document.body, body, stage))
        return {"observation_id": identifier}

    assert retain(callback) == identifier
    assert seen == [(PDF, FACTS, "synthetic:qualified")]


@pytest.mark.parametrize("change", [{"pdf": PDF + b"change"}, {"facts": FACTS + b" "}])
def test_changed_inputs_refuse_before_callback(change):
    seen = []
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        retain(lambda *args, **kw: seen.append(args), **change)
    assert not seen


@pytest.mark.parametrize("identity", [None, "", "arbitrary", "00000000-0000-1000-8000-000000000000"])
def test_invalid_private_identity_refuses(identity):
    with pytest.raises(ScorecardSourceError, match="retained privately"):
        retain(lambda *args, **kw: {"observation_id": identity})


def test_private_callback_error_text_is_suppressed():
    def callback(*args, **kw):
        raise RuntimeError("private bytes and credential must stay private")

    with pytest.raises(ScorecardSourceError) as error:
        retain(callback)
    assert "credential" not in str(error.value)
    assert error.value.__suppress_context__
