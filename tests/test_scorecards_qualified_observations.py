"""Reviewed PDF facts require exact input pins and private retention."""

from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards.common import ScorecardSourceError, SourceDocument
from spicy_docs.sources.scorecards.qualified_observations import require_reviewed_pdf, retain_qualified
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


def reviewed_document(body=PDF, url="https://example.org/report.pdf"):
    return SourceDocument(
        "reviewed-capture", CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", body)
    )


def test_reviewed_pdf_reuses_exact_final_url_cached_capture_digest_and_pdf_guard():
    source = reviewed_document()
    require_reviewed_pdf(
        source, source_url=source.url, source_sha256=sha256(PDF).hexdigest(), message="publisher refusal"
    )
    assert source.response.sha256 == "sha256:" + sha256(PDF).hexdigest()


@pytest.mark.parametrize(
    "body,url,pin",
    [
        (PDF, "https://example.org/other.pdf", sha256(PDF).hexdigest()),
        (PDF, "https://example.org/report.pdf", "0" * 64),
        (b"<html>credential-shaped challenge</html>", "https://example.org/report.pdf", None),
        (b"%PDF-1.7 missing trailer", "https://example.org/report.pdf", None),
    ],
)
def test_reviewed_pdf_guard_preserves_publisher_refusal_and_hides_provider_details(body, url, pin):
    with pytest.raises(ScorecardSourceError) as error:
        require_reviewed_pdf(
            reviewed_document(body, url),
            source_url="https://example.org/report.pdf",
            source_sha256=pin or sha256(body).hexdigest(),
            message="publisher refusal",
        )
    assert str(error.value) == "publisher refusal"


def test_reviewed_pdf_preserves_an_explicit_larger_trailer_window():
    body = b"%PDF-1.7\n%%EOF\n" + b"x" * 1500
    source = reviewed_document(body)
    with pytest.raises(ScorecardSourceError, match="publisher refusal"):
        require_reviewed_pdf(
            source, source_url=source.url, source_sha256=sha256(body).hexdigest(), message="publisher refusal"
        )
    require_reviewed_pdf(
        source,
        source_url=source.url,
        source_sha256=sha256(body).hexdigest(),
        message="publisher refusal",
        trailer_window=4096,
    )
