"""The body-text derivation's own version: what a host keys a re-read of extracted text on.

``BODY_TEXT_DERIVATION_VERSION`` names the rules that turn a retained rendition into ``BodyText``: this package (the
PDF reader, ``gpo_normalize``, ``body_text``) and the ``reading`` package's markup readers it reads other renditions
through. It moves when what those rules produce can change, and only then, so a host's re-read key does not move on a
comment or a rename and does not depend on where SpicyDocs keeps its files. Until round 5 the host digested both
directories itself, which a moved directory silently turned into the digest of nothing.

:func:`derivation_code_digest` is the digest the code behind the version has. ``tests/test_body_text_derivation.py``
pins the two together, so a change to either package fails there until its author moves the version (the output can
change) or re-pins the digest as output-neutral, in the same commit.
"""

from __future__ import annotations

import hashlib
from importlib.resources import files
from importlib.resources.abc import Traversable

#: Moves when the body text a rendition derives to can change; see the module docstring.
BODY_TEXT_DERIVATION_VERSION = "001"
#: The packages the version speaks for, whole, so no module inside them is missed.
DERIVATION_PACKAGES: tuple[str, ...] = ("spicy_docs.extraction", "spicy_docs.reading")
#: The file kinds that are code or data: compiled caches and anything else are not the derivation.
DERIVATION_SUFFIXES: tuple[str, ...] = (".py", ".json", ".xsd")


def _code_files(root: Traversable, prefix: str) -> list[tuple[str, bytes]]:
    found: list[tuple[str, bytes]] = []
    for entry in root.iterdir():
        name = f"{prefix}/{entry.name}"
        if entry.is_dir():
            if entry.name != "__pycache__":
                found.extend(_code_files(entry, name))
        elif entry.name.endswith(DERIVATION_SUFFIXES):
            found.append((name, entry.read_bytes()))
    return found


def derivation_code_digest() -> str:
    """``sha256:`` over every code file of :data:`DERIVATION_PACKAGES`, by package-relative path then bytes.

    Read through the installed package, so a checkout and a built wheel of the same source agree; refuses rather than
    digesting nothing when a package holds no code file.
    """
    hasher = hashlib.sha256()
    for package in DERIVATION_PACKAGES:
        code = sorted(_code_files(files(package), package))
        if not code:
            raise RuntimeError(f"{package} holds no code file, so the body-text derivation cannot be digested")
        for name, raw in code:
            hasher.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
    return "sha256:" + hasher.hexdigest()


__all__ = ["BODY_TEXT_DERIVATION_VERSION", "DERIVATION_PACKAGES", "derivation_code_digest"]
