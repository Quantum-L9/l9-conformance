"""The website subject (ADR-004): its compiled source, the build it yields, and its run.

A package of its own for the reason :mod:`l9_conformance.composed` is one: the top-level
producer file set is pinned. What these modules do is bound by :func:`code_digest` in every
receipt @5.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Final

from l9_conformance.digests import file_set_digest, sha256_file

PACKAGE_DIR: Final = Path(__file__).resolve().parent


@cache
def code_digest() -> str:
    """Digest of this package's source and of the pinned Foundation release record."""
    root = PACKAGE_DIR.parent.parent
    files = [
        *sorted(PACKAGE_DIR.glob("*.py")),
        PACKAGE_DIR.parent / "foundation" / "foundation-releases.yaml",
    ]
    return file_set_digest(
        [{"path": p.relative_to(root).as_posix(), "sha256": sha256_file(p)} for p in files]
    )
