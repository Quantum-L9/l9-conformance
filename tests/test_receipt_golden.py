"""Golden receipts: packaging (L1) must not change what a receipt says.

``tests/golden/*.json`` were produced by this module's builders at b9d8153, the last
commit before the catalog and receipt schema became package data. The test reruns the
same deterministic inputs with the current code and requires the normalized receipt to
be byte-identical (canonical JSON) to the golden one.

Normalization removes only what cannot be identical by construction:

* ``producer_identity.code_digest`` hashes the producer's own source bytes, so any code
  change moves it (and with it ``receipt_digest`` / ``receipt_identity``). Its algorithm
  and path labels are pinned separately by ``test_producer_digest_labels_are_stable``.
* JUnit report digests (``cases[].record_digest``, ``case_records[].junit_digest``): the
  report carries a wall-clock timestamp and hostname.

Regenerate (only ever at a commit whose receipt behaviour is the reference):
``python tests/test_receipt_golden.py --write``.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

if __name__ == "__main__":  # direct regeneration run: import the checkout's package
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from l9_conformance.digests import file_set_digest, sha256_canonical, sha256_file
from l9_conformance.runner import ClosureRunRequest, RunRequest, run, run_closure

HERE = Path(__file__).resolve().parent
GOLDEN_DIR = HERE / "golden"
CLOSURE_FIXTURE = HERE.parent / "testdata/compiled-closures/l9-state-711da68"
NOW = datetime(2026, 12, 4, 0, 0, 0, tzinfo=UTC)
FAKE_REV = "0" * 40
REPRODUCTION = "golden"
CORE_PROFILE = "l9.fixture-profile/core@1"
# sha256 of catalog/fixture-profile-core-1.yaml (SHA256SUMS line 1; published bytes).
CORE_PROFILE_DIGEST = "sha256:3d2cb01a2b872215a3e2298b4e3b3d7ae99ecf867d6486f5730a3f98aba2bb2f"
# Normalization placeholders (not digests, so they can never collide with one).
PRODUCER = "<producer code digest: varies with producer source bytes>"
JUNIT = "<junit report digest: report carries a timestamp and hostname>"

SUITE = (
    "import toy_node\n\n\n"
    "def test_pass():\n    assert toy_node.add(1, 2) == 3\n\n\n"
    "def test_fail():\n    assert toy_node.add(1, 2) == 4\n"
)


def _synthetic_request(root: Path) -> RunRequest:
    """A synthetic IR (test-only, encodes no L9 law) that binds a published catalog profile."""
    artifact = root / "artifact"
    artifact.mkdir()
    (artifact / "toy_node.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    manifest = root / "artifact-manifest.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "schema": "l9-conformance/synthetic-node-manifest@0",
                "files": [{"path": "toy_node.py", "sha256": sha256_file(artifact / "toy_node.py")}],
            }
        ),
        encoding="utf-8",
    )
    suite = root / "suite"
    suite.mkdir()
    (suite / "test_toy.py").write_text(SUITE, encoding="utf-8")
    fixture_ir = root / "fixture-ir.yaml"
    fixture_ir.write_text("schema: synthetic-fixture-ir@0\nsynthetic: true\n", encoding="utf-8")

    def replay(oid: str, test: str) -> dict[str, Any]:
        return {
            "id": oid,
            "verification_class": "fixture_replay",
            "required": True,
            "cases": [{"case_id": f"{oid}/{test}", "nodeid": f"test_toy.py::{test}"}],
        }

    ir_doc: dict[str, Any] = {
        "schema": "l9-conformance/synthetic-conformance-ir@0",
        "synthetic": True,
        "ir_ref": "synthetic://toy-node/conformance-ir",
        "subject": {"product_ref": "synthetic://toy-node"},
        "fixture_ir": {"ref": "synthetic://toy-node/fixture-ir", "digest": sha256_file(fixture_ir)},
        "profiles": [{"ref": CORE_PROFILE, "digest": CORE_PROFILE_DIGEST}],
        "canonical_authority": {
            "repository": "Quantum-L9/.github",
            "revision": FAKE_REV,
            "admitted": False,
        },
        "semantic_source_digests": [],
        "execution_plan": {"mode": "fixture_replay", "isolation": "fresh_subject_per_case"},
        "rendered_suite": {
            "files": [{"path": "test_toy.py", "sha256": sha256_file(suite / "test_toy.py")}]
        },
        "obligations": [replay("ob/pass", "test_pass"), replay("ob/fail", "test_fail")],
    }
    ir_path = root / "ir.yaml"
    ir_path.write_text(yaml.safe_dump(ir_doc, sort_keys=True), encoding="utf-8")
    return RunRequest(
        ir_path=ir_path,
        ir_digest=sha256_file(ir_path),
        fixture_ir_path=fixture_ir,
        suite_dir=suite,
        artifact_dir=artifact,
        artifact_manifest_path=manifest,
        artifact_manifest_digest=sha256_file(manifest),
        source_revision=FAKE_REV,
        bound_source_digest="sha256:" + "1" * 64,
        timeout_seconds=60.0,
        reproduction=REPRODUCTION,
    )


def build_receipts(work: Path) -> dict[str, dict[str, Any]]:
    """Receipts for the golden inputs, from the package's default catalog and schema."""
    synthetic_root = work / "synthetic"
    synthetic_root.mkdir()
    synthetic = run(_synthetic_request(synthetic_root), now=NOW)
    shutil.copytree(CLOSURE_FIXTURE, work / "closure-fixture")
    closure = run_closure(
        ClosureRunRequest(
            closure_path=work / "closure-fixture" / "closure" / "closure.json",
            product_root=work / "closure-fixture" / "product",
            reproduction=REPRODUCTION,
        ),
        now=NOW,
    )
    return {"synthetic": synthetic, "closure": closure}


def normalize(receipt: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(receipt))
    out.pop("receipt_digest")
    out.pop("receipt_identity")
    out["producer_identity"]["code_digest"] = PRODUCER
    for obligation in out["observation_or_outcome"]["obligations"]:
        for case in obligation["cases"]:
            if "record_digest" in case:
                case["record_digest"] = JUNIT
    for record in out["verification_basis"]["case_records"]:
        if record["junit_digest"] is not None:
            record["junit_digest"] = JUNIT
    return out


def _canonical(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def test_receipts_are_identical_to_the_pre_packaging_golden(tmp_path: Path) -> None:
    receipts = build_receipts(tmp_path)
    for name, receipt in receipts.items():
        golden_text = (GOLDEN_DIR / f"{name}.json").read_text(encoding="utf-8")
        golden = json.loads(golden_text)
        current = normalize(receipt)
        assert _canonical(current) == golden_text, name
        assert sha256_canonical(current) == sha256_canonical(golden), name


def test_golden_inputs_exercise_the_packaged_catalog() -> None:
    golden = json.loads((GOLDEN_DIR / "synthetic.json").read_text(encoding="utf-8"))
    assert golden["governing_coordinates"]["profiles"] == [
        {"ref": CORE_PROFILE, "digest": CORE_PROFILE_DIGEST}
    ]
    verdicts = {
        o["obligation_id"]: o["verdict"] for o in golden["observation_or_outcome"]["obligations"]
    }
    assert verdicts == {"ob/pass": "pass", "ob/fail": "fail"}


# The producer file set code_digest hashes at b9d8153 (labels, in digest order).
BASELINE_PRODUCER_LABELS = (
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
# sha256 of schemas/conformance-receipt-1.schema.json at b9d8153.
BASELINE_SCHEMA_DIGEST = "sha256:dbc12d09b187f5eb89be6c66a84a2ad0ca34d1b2eccdd90d0f2199386b10bf08"


def test_producer_digest_labels_are_stable() -> None:
    """code_digest: b9d8153 algorithm and exactly its label and file set.

    CTO ruling (spec item 3): code_digest may differ only through changed bytes of those
    files, never through a changed label or file set, even though the schema now lives
    in the package.
    """
    import l9_conformance
    from l9_conformance import receipt, runner

    package = Path(l9_conformance.__file__).resolve().parent
    files = {f"l9_conformance/{p.name}": p for p in sorted(package.glob("*.py"))}
    files["schemas/conformance-receipt-1.schema.json"] = receipt.SCHEMA_PATH
    assert tuple(files) == BASELINE_PRODUCER_LABELS
    expected = [{"path": label, "sha256": sha256_file(path)} for label, path in files.items()]
    assert runner._producer_digest() == file_set_digest(expected)  # pyright: ignore[reportPrivateUsage]


def test_schema_bytes_are_the_published_bytes() -> None:
    """The moved receipt schema is byte-identical to b9d8153's (its digest is in code_digest)."""
    from l9_conformance import receipt

    assert sha256_file(receipt.SCHEMA_PATH) == BASELINE_SCHEMA_DIGEST


def _write() -> None:
    GOLDEN_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        for name, receipt in build_receipts(Path(work)).items():
            (GOLDEN_DIR / f"{name}.json").write_text(_canonical(normalize(receipt)), "utf-8")


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        raise SystemExit("usage: python tests/test_receipt_golden.py --write")
    _write()
