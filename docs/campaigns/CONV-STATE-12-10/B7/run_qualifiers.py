#!/usr/bin/env python3
"""CONV-STATE-12-10 lane B7: run the unchanged G4 and G5 qualifiers over State; write the verdicts.

A run driver, not a qualifier. It adds no criteria, rule or status: it loads the compiler's node
artifact with ``l9_conformance.node_artifact.load`` (which verifies every file against the
manifest and the manifest against the caller's digest), reads the law statements with
``l9_conformance.qualifiers.law_index.statements`` from State's own fixture IR, and calls
``l9_conformance.qualifiers.qualify`` exactly as ``runner.qualify`` does, one obligation per
non-replay law (``obl.<law_ref>``). Each runtime-evidence binding is a separate G5 call, read once
with ``runtime_evidence.load_input``.

The output is deterministic JSON (sorted keys, no timestamps). Its sha256 is the receipt identity.

Usage (every path explicit; nothing is defaulted):

    run_qualifiers.py --node-dir <node> --manifest-digest sha256:<hex> \
        --fixture-ir <STATE_FIXTURE_CASES.yaml> --source-revision <40-hex> \
        --qualifier-commit <40-hex l9-conformance commit> --compiler <name@version> \
        [--evidence <id>=<path>=<sha256:hex|unbound|none>]... \
        --out <receipt.json>

Each evidence is judged against the run's own subject (``--source-revision`` and the verified
manifest digest), never against the subject the evidence names: the system under test does not
define the subject it is judged against.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from l9_conformance import node_artifact
from l9_conformance.digests import sha256_bytes, sha256_file
from l9_conformance.qualifiers import code_digest, law_index, qualify
from l9_conformance.qualifiers import runtime_evidence as runtime

PRODUCT_REF = "l9.state"
SCHEMA = "l9-conformance/state-qualification-run@0"
CLASSES = ("static_inspection", "external_runtime_evidence")


def _obligations(fixture_ir: bytes, vclass: str) -> list[dict[str, Any]]:
    document = yaml.safe_load(fixture_ir)
    out: list[dict[str, Any]] = []
    for entry in document["law_index"]:
        if entry.get("verification_class") == vclass:
            ref = str(entry["law_ref"])
            out.append(
                {
                    "obligation_id": f"obl.{ref}",
                    "verification_class": vclass,
                    "governing_laws": [{"law_ref": ref, "verification_class": vclass}],
                }
            )
    return out


def _binding(spec: str) -> tuple[str, runtime.EvidenceInput | None, dict[str, Any]]:
    ident, path, digest = spec.split("=", 2)
    if digest == "none":
        return ident, None, {"path": None, "bound_digest": None}
    bound = None if digest == "unbound" else digest
    p = Path(path)
    read = sha256_file(p) if p.is_file() else None
    return (
        ident,
        runtime.EvidenceInput(p, bound),
        {
            "path": p.name,
            "bound_digest": bound,
            "file_sha256": read,
        },
    )


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--node-dir", required=True, type=Path)
    ap.add_argument("--manifest-digest", required=True)
    ap.add_argument("--fixture-ir", required=True, type=Path)
    ap.add_argument("--source-revision", required=True)
    ap.add_argument("--qualifier-commit", required=True)
    ap.add_argument("--compiler", required=True)
    ap.add_argument("--evidence", action="append", default=[])
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)

    manifest = args.node_dir / "evidence" / "artifact-manifest.yaml"
    artifact = node_artifact.load(args.node_dir, manifest, args.manifest_digest)
    fixture_ir = args.fixture_ir.read_bytes()
    statements = law_index.statements(fixture_ir)
    subject = {"source_revision": args.source_revision, "manifest_digest": artifact.manifest_digest}

    def run(vclass: str, binding: runtime.EvidenceInput | None, subj: dict[str, str]) -> Any:
        return qualify(
            _obligations(fixture_ir, vclass),
            product_ref=PRODUCT_REF,
            artifact_dir=args.node_dir,
            artifact_files=artifact.files,
            law_statements=statements,
            subject=subj,
            loaded=runtime.load_input(binding),
        )

    g5: list[dict[str, Any]] = []
    for spec in args.evidence:
        ident, binding, coords = _binding(spec)
        g5.append(
            {
                "id": ident,
                "input": coords,
                "subject": subject,
                "records": run(CLASSES[1], binding, subject),
            }
        )
    receipt = {
        "schema": SCHEMA,
        "product_ref": PRODUCT_REF,
        "subject": {
            "source_revision": args.source_revision,
            "node_artifact_manifest_schema": artifact.manifest_schema,
            "node_artifact_manifest_digest": artifact.manifest_digest,
            "node_artifact_files": len(artifact.files),
            "compiler": args.compiler,
        },
        "inputs": {
            "fixture_ir": {"path": args.fixture_ir.name, "sha256": sha256_bytes(fixture_ir)},
        },
        "qualifier": {
            "l9_conformance_commit": args.qualifier_commit,
            "code_digest": code_digest(),
            "runtime_evidence_input_schema_digest": runtime.input_schema_digest(),
        },
        "g4_static_inspection": run(CLASSES[0], None, subject),
        "g5_runtime_evidence": g5,
    }
    data = (json.dumps(receipt, sort_keys=True, indent=1) + "\n").encode("utf-8")
    args.out.write_bytes(data)
    print(sha256_bytes(data))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
