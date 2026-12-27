#!/usr/bin/env python3
"""Derive a rehearsal ``l9.conformance-closure/v3`` from what the compiler emits today.

The compiler emits ``l9.conformance-closure/v2`` and no v3 (ADR-003 states what it has to emit).
Until it does, this script rearranges its outputs into the v3 form so the runner can be exercised
on a real product. It is product-independent and reads everything from a plan::

    build_composed_closure.py <plan.yaml> <output directory>

    # A. a core: the compiler's v2 closure and the package it compiled
    v2_closure: <birth-closure output>/conformance/closure.json
    package: <compiled package tree>
    archetype_ref: <the product topology's archetype>
    authority_status: admitted | candidate_not_admitted      # default: candidate_not_admitted

    # B. a composed subject whose behaviour is witnessed by the product's own witness suite
    package: <compiled package tree>
    archetype_ref: ...
    kind: dependency | service
    source_revision: <repo>@<40 hex>
    source_roots: [<trees overlaid on the package's modules: product-authored source>]
    consumed: {<product_ref>: <compiled package tree>}
    witness: {files: [<module file>, ...], module: <name>, registry: <name>}
    obligations:                 # one entry per document that states obligations
      - {document: <file>, list: <key>, id: <key>, statement: <key>, witnesses: <key>}
      - {..., of_port: true}     # requirements of a port, not of the subject

The closure names this script as its ``compiler``: a rehearsal closure is never presented as the
compiler's. Everything it states is verified again by the runner, so a wrong rearrangement is
refused, not believed.

A requirement of a port becomes two obligations, because one witness run cannot evidence both.
That the subject behaves as witnessed with a port that conforms is fixture replay
(``<id>#with-a-conforming-port``). That a provider conforms is external runtime evidence
(``<id>``) and stays unresolved: the witnesses run against the product's own reference ports.

A witness an obligation names that the suite does not hold becomes an
unresolved case; an obligation that names none becomes an unresolved obligation. Witnesses that no
stated obligation names are kept in the run under one obligation labelled as this script's own.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, cast

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from l9_conformance import ir_v1
from l9_conformance.composed import authority
from l9_conformance.digests import sha256_bytes, sha256_canonical, sha256_file

BUILDER: Final = {"name": "l9-conformance/rehearsal-closure-builder", "version": "1"}
MANIFEST: Final = "evidence/artifact-manifest.yaml"
BUILDER_DIGEST: Final = sha256_file(Path(__file__))
# This script's own label, not law: it keeps such witnesses in the run instead of dropping them.
UNATTRIBUTED: Final = "l9-conformance/rehearsal-closure-builder#unattributed-witnesses"
VERDICT_RULE: Final = "pass_only_when_every_witness_case_executes_and_every_assertion_holds"


def _write(path: Path, document: Any) -> str:
    data = (json.dumps(document, indent=1, sort_keys=True) + "\n").encode()
    path.write_bytes(data)
    return sha256_bytes(data)


def _yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_bytes())


def _schemas(authority_revision: str, status: str) -> dict[str, Any]:
    """The schema binding: the recorded release's own digests when one is recorded."""
    release = authority.release_at(authority_revision)
    if release is None:
        raise SystemExit(f"{authority_revision} is not a recorded release; no schema to bind")
    return {
        "authority_status": status,
        "binding_ref": "l9.binding/conformance-closure@1",
        "schemas": {
            "conformance_ir": {
                "ref": "l9.conformance-ir/v1",
                "digest": release.schemas["l9.conformance-ir/v1"],
            },
            "fixture_ir": {
                "ref": "l9.fixture-ir/v1",
                "digest": release.schemas["l9.fixture-ir/v1"],
            },
        },
        "source": {
            "release": release.version,
            "release_status": "ADMITTED",
            "repository": release.repository,
            "revision": release.revision,
        },
    }


def _bind_packages(plan: Mapping[str, Any], out: Path) -> dict[str, Any]:
    package = Path(plan["package"])
    shutil.copytree(package, out / "package")
    manifest = _yaml(package / MANIFEST)
    consumed: list[dict[str, Any]] = []
    trees = cast(Mapping[str, str], plan.get("consumed") or {})
    for i, record in enumerate(cast(list[dict[str, Any]], manifest.get("consumed_packages") or [])):
        directory = f"consumed/{i}"
        shutil.copytree(trees[record["product_ref"]], out / directory)
        consumed.append({**record, "dir": directory})
    return {
        "package": {"dir": "package", "manifest_digest": sha256_canonical(manifest)},
        "consumed_packages": consumed,
    }


def from_v2(plan: Mapping[str, Any], out: Path) -> dict[str, Any]:
    """Case A. Only what v2 cannot say is added; every other binding is the compiler's."""
    source = Path(plan["v2_closure"])
    v2 = cast(dict[str, Any], json.loads(source.read_bytes()))
    for key in ("ir", "fixture_ir"):
        shutil.copyfile(source.parent / v2[key], out / v2[key])
    shutil.copyfile(source.parent / v2["subject"]["manifest"], out / v2["subject"]["manifest"])
    for tree in (v2["suite_dir"], v2["subject"]["dir"]):
        shutil.copytree(source.parent / tree, out / tree)
    status = str(plan.get("authority_status", authority.CANDIDATE))
    return {
        **v2,
        "authority_status": status,
        "schema_binding": _schemas(v2["authority_revision"], status),
        "subject": {**v2["subject"], "archetype_ref": plan["archetype_ref"]},
    }


def _subject(plan: Mapping[str, Any], manifest: Mapping[str, Any], out: Path) -> dict[str, Any]:
    subject = out / "subject"
    root = manifest["emission"]["package_layout"]["package_dir"][""]
    shutil.copytree(Path(plan["package"]) / root, subject)
    for extra in cast(list[str], plan.get("source_roots") or []):
        for path in sorted(Path(extra).rglob("*.py")):
            target = subject / path.relative_to(extra)
            if target.exists():
                raise SystemExit(f"{path} would replace a compiled module")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    files = [
        {"path": p.relative_to(subject).as_posix(), "sha256": sha256_file(p)}
        for p in sorted(subject.rglob("*"))
        if p.is_file()
    ]
    document = {
        "schema": "l9-conformance/source-subject-manifest@0",
        "source_revision": plan["source_revision"],
        "source_path": root,
        "packages": sorted({f["path"].split("/", 1)[0] for f in files}),
        "files": files,
    }
    (out / "subject-manifest.yaml").write_text(yaml.safe_dump(document, sort_keys=False))
    return {
        "kind": plan["kind"],
        "archetype_ref": plan["archetype_ref"],
        "dir": "subject",
        "manifest": "subject-manifest.yaml",
        "manifest_digest": sha256_file(out / "subject-manifest.yaml"),
    }


def _registered(files: list[Path]) -> set[str]:
    """The witness names the suite holds, read from its source, never by running it."""
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    return set(re.findall(r"^@witness\(\s*[\"']([^\"']+)[\"']", text, re.MULTILINE))


def _laws(plan: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The stated obligations in document order: law ref, statement, class, witnesses, source."""
    laws: list[dict[str, Any]] = []
    for keys in cast(list[dict[str, Any]], plan["obligations"]):
        document = Path(keys["document"])
        source = {"artifact": document.name, "digest": sha256_file(document)}
        for item in cast(list[dict[str, Any]], _yaml(document).get(keys["list"]) or []):
            ref, statement = str(item[keys["id"]]), str(item[keys["statement"]])
            law = {
                "ref": ref,
                "statement": statement,
                "class": "fixture_replay",
                "witnesses": [str(w) for w in cast(list[Any], item.get(keys["witnesses"]) or [])],
                "source": source,
            }
            if keys.get("of_port"):
                laws.append({**law, "class": "external_runtime_evidence", "witnesses": []})
                if not law["witnesses"]:
                    continue
                law["ref"] = f"{ref}#with-a-conforming-port"
                law["statement"] = (
                    f"The subject behaves as witnessed with a port where: {statement}"
                )
            laws.append(law)
    return laws


def _obligation(law: Mapping[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": f"obl.{law['ref']}",
        "subject_class": "product_invariant",
        "governing_refs": [law["ref"]],
        "observable_semantics": law["statement"],
        "verification_class": law["class"],
        "witnessed_by": law["witnesses"],
        "disposition": "executable" if law["witnesses"] else "unresolved",
    }
    if law["witnesses"]:
        entry["execution_plan"] = {
            "mode": "fixture_replay",
            "isolation": "fresh_subject_per_case",
            "verdict_rule": VERDICT_RULE,
            "cases": law["witnesses"],
        }
    return entry


def _unresolved(law: Mapping[str, Any]) -> dict[str, str]:
    external = law["class"] == "external_runtime_evidence"
    return {
        "obligation_ref": f"obl.{law['ref']}",
        "result": "unresolved",
        "reason": "no runtime evidence about the provider of this port"
        if external
        else "the product names no witness for this obligation",
    }


def from_witnesses(plan: Mapping[str, Any], out: Path) -> dict[str, Any]:
    """Case B. One obligation per duty the product states, witnessed by the cases it names."""
    manifest = _yaml(Path(plan["package"]) / MANIFEST)
    product, revision = manifest["product_ref"], manifest["authority_revision"]
    laws = _laws(plan)
    files = [Path(f) for f in plan["witness"]["files"]]
    held = _registered(files)
    named = {w for law in laws for w in law["witnesses"]}
    if held - named:
        laws.append(
            {
                "ref": UNATTRIBUTED,
                "statement": "The witnesses no stated obligation of the product names hold.",
                "class": "fixture_replay",
                "witnesses": sorted(held - named),
                "source": {"artifact": "the bound witness suite", "digest": BUILDER_DIGEST},
            }
        )
        named |= held
    closure_digest = sha256_canonical({"package": sha256_canonical(manifest), "obligations": laws})
    common = {
        "compiler": {"compiler_version": BUILDER["version"]},
        "closure_digest": closure_digest,
    }
    base = {
        "authority_revision": revision,
        "compilation_profile_ref": "l9.compilation/product-build@1",
    }
    fixture_ir: dict[str, Any] = {
        "schema": "l9.fixture-ir/v1",
        "subject": {"product_ref": product, "closure_digest": closure_digest},
        "authority": {**base, "stage": "fixtures"},
        "interface_surface": {"actions": []},
        "law_index": [
            {
                "law_ref": law["ref"],
                "law_kind": "product_invariant",
                "statement": law["statement"],
                "verification_class": law["class"],
                "source": law["source"],
            }
            for law in laws
        ],
        "fixture_cases": [],
        "provenance": common,
        "unresolved": [],
    }
    fixture_digest = sha256_canonical(fixture_ir)
    conformance_ir: dict[str, Any] = {
        "schema": "l9.conformance-ir/v1",
        "subject": {
            "product_ref": product,
            "closure_digest": closure_digest,
            "fixture_ir_digest": fixture_digest,
        },
        "authority": {**base, "stage": "conformance"},
        "fixture_profile": {"status": "absent", "profile_refs": []},
        "obligations": [_obligation(law) for law in laws],
        "unresolved": [_unresolved(law) for law in laws if not law["witnesses"]],
        "provenance": {**common, "fixture_ir_digest": fixture_digest},
    }
    _write(out / "fixture-ir.json", fixture_ir)
    ir_digest = _write(out / "conformance-ir.json", conformance_ir)
    suite = out / "suite"
    suite.mkdir()
    for path in files:
        shutil.copyfile(path, suite / path.name)
    index = {
        "binding": ir_v1.LOCAL_WITNESS_LAYOUT,
        "product_ref": product,
        "closure_digest": closure_digest,
        "module": plan["witness"]["module"],
        "registry": plan["witness"]["registry"],
        "port_evidence": "reference_ports",
        "cases": [
            {"id": w, "disposition": "executable", "witness": w}
            if w in held
            else {
                "id": w,
                "disposition": "unresolved",
                "blocked_by": ["the bound witness suite holds no witness of this name"],
            }
            for w in sorted(named)
        ],
    }
    _write(suite / ir_v1.LOCAL_WITNESS_INDEX_FILE, index)
    status = str(plan.get("authority_status", authority.CANDIDATE))
    return {
        "product_ref": product,
        "ir": "conformance-ir.json",
        "ir_digest": ir_digest,
        "fixture_ir": "fixture-ir.json",
        "fixture_ir_digest": fixture_digest,
        "suite_dir": "suite",
        "suite_files": [
            {"path": p.name, "sha256": sha256_file(p)} for p in sorted(suite.iterdir())
        ],
        "suite_binding": ir_v1.LOCAL_WITNESS_LAYOUT,
        "source_revision": plan["source_revision"],
        "profile_refs": [],
        "fixture_case_sets": [],
        "authority_revision": revision,
        "authority_status": status,
        "schema_binding": _schemas(revision, status),
        "product_manifest_closure_digest": closure_digest,
        "subject": _subject(plan, manifest, out),
    }


def build(plan: Mapping[str, Any], out: Path) -> Path:
    out.mkdir(parents=True)
    body = from_v2(plan, out) if "v2_closure" in plan else from_witnesses(plan, out)
    closure = {
        **body,
        **_bind_packages(plan, out),
        "schema": "l9.conformance-closure/v3",
        "compiler": BUILDER,
    }
    _write(out / "closure.json", closure)
    return out / "closure.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    path = build(cast(Mapping[str, Any], _yaml(args.plan)), args.output)
    print(f"{path} {sha256_file(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
