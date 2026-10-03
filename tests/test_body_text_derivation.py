"""The body-text derivation version is pinned to the code it speaks for (round 5, DRY X4)."""

from __future__ import annotations

import pytest

from spicy_docs.extraction import BODY_TEXT_DERIVATION_VERSION, derivation, derivation_code_digest


def test_the_version_is_pinned_to_the_code_it_names() -> None:
    """A change to ``extraction`` or ``reading`` fails here. If what a rendition derives to can change, move
    ``BODY_TEXT_DERIVATION_VERSION`` (a host re-reads its held texts); if it cannot, re-pin the digest. Either way the
    commit says which."""
    assert (BODY_TEXT_DERIVATION_VERSION, derivation_code_digest()) == ("001", PINNED_DIGEST)


def test_the_digest_reads_code_and_data_files_only_and_moves_with_them(monkeypatch) -> None:
    files = derivation._code_files(derivation.files("spicy_docs.extraction"), "spicy_docs.extraction")
    names = [name for name, _ in files]
    assert "spicy_docs.extraction/body_text.py" in names and "spicy_docs.extraction/derivation.py" in names
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
    before = derivation_code_digest()
    real = derivation._code_files

    def edited(root, prefix):
        found = real(root, prefix)
        return [(name, raw + b"#" if name.endswith("gpo_normalize.py") else raw) for name, raw in found]

    monkeypatch.setattr(derivation, "_code_files", edited)
    assert derivation_code_digest() != before


def test_a_package_with_no_code_refuses_rather_than_digesting_nothing(monkeypatch) -> None:
    monkeypatch.setattr(derivation, "_code_files", lambda root, prefix: [])
    with pytest.raises(RuntimeError, match="holds no code file"):
        derivation_code_digest()


PINNED_DIGEST = "sha256:db76c608b1154cf62db303035d51c0627988d03b98dac2e2b9e69223fef9b61f"
