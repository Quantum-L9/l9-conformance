"""l9-auditor-authored: lane L1 (l9c-packaging) audit of PR #8, finding F1.

CTO ruling on spec item 3 (receipt identity): the ``_producer_digest`` path-label set
must equal the b9d8153 set exactly, and a ``code_digest`` change is acceptable only
when it comes solely from changed ``.py`` bytes, never from a changed label or file set.

At b9d8153 the producer hashed exactly these labels. The pinned set is the contract;
it is not recomputed from whatever files the package holds now.
"""

from __future__ import annotations

from l9_conformance import runner
from l9_conformance.digests import file_set_digest, sha256_file

B9D8153_PRODUCER_LABELS = (
    "l9_conformance/__init__.py",
    "l9_conformance/closure.py",
    "l9_conformance/digests.py",
    "l9_conformance/harness.py",
    "l9_conformance/ir.py",
    "l9_conformance/ir_v1.py",
    "l9_conformance/node_artifact.py",
    "l9_conformance/receipt.py",
    "l9_conformance/runner.py",
    "schemas/conformance-receipt-1.schema.json",
)


def _current_label_set() -> set[str]:
    package = runner.PACKAGE_DIR
    labels = {f"l9_conformance/{p.name}" for p in package.glob("*.py")}
    labels.add("schemas/conformance-receipt-1.schema.json")
    return labels


def test_producer_file_set_is_the_b9d8153_set() -> None:
    """No producer file may be added or removed: the label set is pinned."""
    assert _current_label_set() == set(B9D8153_PRODUCER_LABELS)


def test_code_digest_covers_exactly_the_b9d8153_labels() -> None:
    """code_digest equals the digest of the pinned labels over today's bytes."""
    files = [
        {
            "path": label,
            "sha256": sha256_file(
                runner.SCHEMA_FILE
                if label.startswith("schemas/")
                else runner.PACKAGE_DIR / label.removeprefix("l9_conformance/")
            ),
        }
        for label in B9D8153_PRODUCER_LABELS
    ]
    assert runner._producer_digest() == file_set_digest(files)  # pyright: ignore[reportPrivateUsage]
