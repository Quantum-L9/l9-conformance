"""The composed subject (ADR-003): admitted-authority recognition, composition, installation.

A package of its own because the top-level producer file set is pinned (receipt ``code_digest``
labels, CTO ruling on lane L1). What these modules do is bound separately, by
:func:`code_digest`, in every receipt @4.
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
    files = [
        *sorted(PACKAGE_DIR.glob("*.py")),
        PACKAGE_DIR.parent / "foundation" / "foundation-releases.yaml",
    ]
    root = PACKAGE_DIR.parent.parent
    return file_set_digest(
        [{"path": p.relative_to(root).as_posix(), "sha256": sha256_file(p)} for p in files]
    )
