"""Receipt @6 and the birth gate of a service (ADR-008). NOT IN EFFECT: a draft for the owner.

One path derives everything. The run states what the bound closure declares (``facts``) and embeds
the evidence documents (``evidence``) in a receipt body. Every status follows from that body alone
(``ports``, ``receipt``), when the receipt is sealed and again whenever it is verified.

A service gets this receipt only when the caller asks for it. Without that it keeps receipt @4.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Final

from l9_conformance.digests import file_set_digest, sha256_file

PACKAGE_DIR: Final = Path(__file__).resolve().parent
# What the statuses in a receipt follow from, beside l9_conformance/composed and the qualifiers,
# whose digests a receipt records on their own.
CODE: Final = ("service_receipt", "service", "sign_in")


@cache
def code_digest() -> str:
    root = PACKAGE_DIR.parent
    return file_set_digest(
        [
            {"path": p.relative_to(root.parent).as_posix(), "sha256": sha256_file(p)}
            for name in CODE
            for p in sorted((root / name).glob("*.py"))
        ]
    )
