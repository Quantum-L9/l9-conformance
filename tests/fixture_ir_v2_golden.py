"""The ``l9.fixture-ir/v2`` golden closure (lane K2, admitted in Quantum-L9/.github v3.57.0).

When this golden was derived, no compiler emitted ``l9.fixture-ir/v2`` (candidate section
5.2), so the v2 golden is derived
from the real compiler closure ``testdata/compiled-closures/l9-state-711da68`` by one
deterministic transformation, and only the files it changes are committed under
``testdata/compiled-closures/l9-state-711da68-fixture-ir-v2/overlay``. :func:`assemble` lays the
v1 tree out and overlays them, which gives a complete closure. ``test_closure.py`` re-derives the
overlay and requires it to be byte-identical to the committed one.

The transformation is candidate section 4, witness P1, applied to this closure. The case
``state.create.transport_idempotency_key_must_match_operation`` gains
``when.context.idempotency_key``.
The literal is illustrative: the candidate leaves State's literal UNKNOWN. The fixture IR schema
becomes ``l9.fixture-ir/v2``. Every digest that binds a changed file is re-bound: the fixture IR
semantic digest in the conformance IR (subject and provenance) and in the closure, the conformance
IR raw digest, and the suite case table's raw digest. The closure's schema binding then names the
v2 schema at the digest of its candidate bytes, which are committed beside the overlay. Dispositions
are left exactly as the compiler wrote them: promoting a case or an obligation is the compiler's
and State's work, not a fixture of this repository.

Regenerate: ``uv run python tests/fixture_ir_v2_golden.py --write``.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any, Final

from l9_conformance.digests import sha256_canonical, sha256_file

ROOT: Final = Path(__file__).resolve().parents[1]
V1: Final = ROOT / "testdata/compiled-closures/l9-state-711da68"
V2: Final = ROOT / "testdata/compiled-closures/l9-state-711da68-fixture-ir-v2"
OVERLAY: Final = V2 / "overlay"
SCHEMA_FILE: Final = V2 / "fixture_ir_v2.schema.yaml"

FIXTURE_IR_V2: Final = "l9.fixture-ir/v2"
CASE_ID: Final = "state.create.transport_idempotency_key_must_match_operation"
# Illustrative only (candidate section 4, P1): differs from the case's request.operation_id.
IDEMPOTENCY_KEY: Final = "op.create.mismatch"
# Raw files the overlay replaces, relative to the closure directory.
CHANGED: Final = (
    "closure.json",
    "conformance-ir.json",
    "fixture-ir.json",
    "suite/l9_conformance_cases.json",
)


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: Path, document: Any) -> None:
    # The compiler's own JSON form (indent 1, sorted keys, trailing newline).
    path.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _key_case(cases: list[Any]) -> None:
    matched: list[dict[str, Any]] = [c for c in cases if c["id"] == CASE_ID]
    if len(matched) != 1:
        raise RuntimeError(f"expected exactly one {CASE_ID} case, found {len(matched)}")
    context: dict[str, Any] = matched[0]["when"]["context"]
    operation_id: Any = matched[0]["when"]["request"]["operation_id"]
    if operation_id == IDEMPOTENCY_KEY or "idempotency_key" in context:
        raise RuntimeError(f"{CASE_ID}: unexpected v1 context {context!r}")
    context["idempotency_key"] = IDEMPOTENCY_KEY


def derive(dest: Path) -> None:
    """Write the overlay files derived from the v1 closure into ``dest``."""
    src = V1 / "closure"
    for rel in CHANGED:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)

    fixture_ir = _load(src / "fixture-ir.json")
    if fixture_ir.get("schema") != "l9.fixture-ir/v1":
        raise RuntimeError("the source closure's fixture IR is not l9.fixture-ir/v1")
    fixture_ir["schema"] = FIXTURE_IR_V2
    _key_case(fixture_ir["fixture_cases"])
    _dump(dest / "fixture-ir.json", fixture_ir)
    fixture_digest = sha256_canonical(fixture_ir)

    table = _load(src / "suite/l9_conformance_cases.json")
    _key_case(table["cases"])
    _dump(dest / "suite/l9_conformance_cases.json", table)

    conformance_ir = _load(src / "conformance-ir.json")
    for block in ("subject", "provenance"):
        conformance_ir[block]["fixture_ir_digest"] = fixture_digest
    _dump(dest / "conformance-ir.json", conformance_ir)

    document = _load(src / "closure.json")
    document["fixture_ir_digest"] = fixture_digest
    document["ir_digest"] = sha256_file(dest / "conformance-ir.json")
    document["schema_binding"]["schemas"]["fixture_ir"] = {
        "digest": sha256_file(SCHEMA_FILE),
        "ref": FIXTURE_IR_V2,
    }
    for entry in document["suite_files"]:
        if entry["path"] == "l9_conformance_cases.json":
            entry["sha256"] = sha256_file(dest / "suite/l9_conformance_cases.json")
    _dump(dest / "closure.json", document)


def assemble(dest: Path) -> tuple[Path, Path]:
    """A complete v2 closure at ``dest``: the v1 tree with the committed overlay laid over it."""
    shutil.copytree(V1, dest)
    for rel in CHANGED:
        shutil.copyfile(OVERLAY / rel, dest / "closure" / rel)
    return dest / "closure" / "closure.json", dest / "product"


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        raise SystemExit("usage: tests/fixture_ir_v2_golden.py --write")
    derive(OVERLAY)
