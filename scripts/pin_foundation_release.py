#!/usr/bin/env python3
"""Pin, or re-check, the admitted Foundation releases the runner recognizes (ADR-003).

The runner accepts ``authority_status: admitted`` only for a release recorded in
``l9_conformance/foundation/foundation-releases.yaml``. This script is the only producer of
that record, and it decides nothing itself: the verdict is Quantum-L9/.github's own
``admission_runtime.evaluate_release`` replayed offline from that checkout's committed
evidence, and every other value is read from the release's admission merge commit.

    pin_foundation_release.py --authority-root <.github checkout>              check
    pin_foundation_release.py --authority-root <.github checkout> --pin vX.Y.Z  add a release

Checking re-derives every recorded release and compares it whole. Exit 0 when identical.
A release whose verdict is not ADMITTED is never written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, cast

import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
RECORD: Final = ROOT / "l9_conformance/foundation/foundation-releases.yaml"
REPOSITORY: Final = "Quantum-L9/.github"
RUNTIME_DIR: Final = ".claude/skills/l9-projection-admission/scripts"
RELEASES: Final = "docs/semantic-foundation"
# The canonical artifact ids of the IR schemas the runner interprets, and their files.
SCHEMAS: Final = {
    "l9.conformance-ir/v1": "semantics/conformance_ir.schema.yaml",
    "l9.fixture-ir/v1": "semantics/fixture_ir.schema.yaml",
    "l9.fixture-ir/v2": "semantics/fixture_ir_v2.schema.yaml",
}
HEADER: Final = """\
# Admitted Quantum-L9/.github Foundation releases this runner recognizes (ADR-003).
# Derived evidence, never authority: Quantum-L9/.github admits, this file records which
# admitted bytes were verified. Written and re-checked only by
# scripts/pin_foundation_release.py; its digest is pinned in l9_conformance/composed/authority.py.
"""
_EVALUATE: Final = """
import json, sys
sys.path.insert(0, sys.argv[1])
import admission_runtime as rt
from pathlib import Path
v = rt.evaluate_release(
    Path(sys.argv[2]), sys.argv[3], github=None, main_ref=sys.argv[4], ref=sys.argv[4])
print(json.dumps({"status": v.status, "reasons": v.reasons, "merge_commit": v.merge_commit,
    "subject_commit": v.subject_commit, "subject_digest": v.subject_digest}))
"""


class PinRefused(RuntimeError):
    """The release cannot be shown admitted, or its bytes do not verify."""


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _show(root: Path, revision: str, path: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(root), "show", f"{revision}:{path}"], capture_output=True, check=False
    )
    if proc.returncode != 0:
        raise PinRefused(f"{path} is not readable at {revision}")
    return proc.stdout


def _verdict(root: Path, version: str, main_ref: str) -> Mapping[str, Any]:
    proc = subprocess.run(
        [
            *(sys.executable, "-B", "-c", _EVALUATE, str(root / RUNTIME_DIR)),
            *(str(root), version, main_ref),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise PinRefused(f"{version}: the admission runtime did not decide: {proc.stderr[-400:]}")
    return cast(Mapping[str, Any], json.loads(proc.stdout.splitlines()[-1]))


def derive(root: Path, version: str, main_ref: str) -> dict[str, Any]:
    """The whole record of one release, from the owner's verdict and the admitted bytes."""
    verdict = _verdict(root, version, main_ref)
    if verdict["status"] != "ADMITTED" or not verdict["merge_commit"]:
        raise PinRefused(f"{version} is {verdict['status']}: {verdict['reasons']}")
    revision = str(verdict["merge_commit"])
    hashes_path = f"{RELEASES}/{version}/HASHES.sha256"
    decision_path = f"{RELEASES}/{version}/admission-decision.json"
    evidence_path = f"{RELEASES}/admission-evidence/{version}.json"
    hashes = _show(root, revision, hashes_path)
    listed = {
        line.split(maxsplit=1)[1].removeprefix("./"): "sha256:" + line.split(maxsplit=1)[0]
        for line in hashes.decode().splitlines()
        if line.strip()
    }

    def law(path: str) -> bytes:
        data = _show(root, revision, path)
        if listed.get(path) != _sha(data):
            raise PinRefused(f"{path} at {revision} is not the bytes {hashes_path} lists")
        return data

    def document(path: str) -> Mapping[str, Any]:
        return cast(Mapping[str, Any], yaml.safe_load(law(path)))

    kinds = document("semantics/product_kinds.yaml")
    admitted_kinds = [str(k) for k in cast(Any, kinds)["catalog_status"]["admitted_kinds"]]
    archetypes: dict[str, Any] = {}
    for kind in admitted_kinds:
        catalog = str(cast(Any, kinds)["kinds"][kind]["archetype_catalog"])
        for entry in cast(list[Any], document(f"semantics/{catalog}")["archetypes"]):
            requires = cast(Mapping[str, Any], entry.get("requires") or {})
            classes = cast(list[Any] | None, requires.get("conformance_classes"))
            archetypes[str(entry["id"])] = {
                "product_kind": kind,
                # null: the archetype states none. It is never read as "requires nothing".
                "conformance_classes": None if classes is None else [str(c) for c in classes],
            }
    bindings = {
        str(b["id"]): str(b["applies_to"]["product_kind"])
        for b in cast(list[Any], document("semantics/binding_catalog.yaml")["bindings"])
        if b.get("class") == "target" and "product_kind" in (b.get("applies_to") or {})
    }
    ledger = cast(Any, document("semantics/projection_profiles.yaml"))["source_classes"]
    return {
        "version": version,
        "repository": REPOSITORY,
        "revision": revision,
        "candidate_revision": str(verdict["subject_commit"]),
        "subject_digest": str(verdict["subject_digest"]),
        "decision": {
            "path": decision_path,
            "sha256": _sha(_show(root, revision, decision_path)),
        },
        "hashes": {"path": hashes_path, "sha256": _sha(hashes)},
        "admission_evidence": {
            "path": evidence_path,
            "sha256": _sha(_show(root, main_ref, evidence_path)),
        },
        "schemas": {ref: _sha(law(path)) for ref, path in SCHEMAS.items()},
        "product_kinds": admitted_kinds,
        "archetypes": archetypes,
        "target_bindings": bindings,
        "conformance_profiles": {
            str(p["id"]): str(p["digest"])
            for p in ledger["conformance_profiles"]["admitted_profiles"]
        },
    }


def render(releases: list[dict[str, Any]]) -> bytes:
    body = {"schema": "l9-conformance/foundation-releases@1", "releases": releases}
    return (HEADER + yaml.safe_dump(body, sort_keys=False, width=100)).encode()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--authority-root", type=Path, required=True)
    parser.add_argument("--main-ref", default="origin/main")
    parser.add_argument("--pin", metavar="VERSION")
    args = parser.parse_args(argv)
    root = args.authority_root.resolve()
    recorded: list[dict[str, Any]] = (
        yaml.safe_load(RECORD.read_bytes())["releases"] if RECORD.is_file() else []
    )
    versions = [str(r["version"]) for r in recorded]
    if args.pin and args.pin not in versions:
        versions.append(args.pin)
    try:
        data = render([derive(root, version, args.main_ref) for version in versions])
    except PinRefused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    if args.pin:
        RECORD.write_bytes(data)
        print(f"WROTE: {RECORD.relative_to(ROOT)} {_sha(data)}")
        return 0
    if not versions or RECORD.read_bytes() != data:
        print("FAIL: the record is not what the admitted releases derive to", file=sys.stderr)
        return 1
    print(f"PASS: {', '.join(versions)} admitted; record re-derived byte for byte")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
