"""A synthetic composed product (``l9.conformance-closure/v3``, ADR-003), built per test.

Two tiny packages in the compiler's own package form: a core that decides, and an application
that consumes it through a port. The application's suite is a witness module with a reference
port. Everything is SYNTHETIC: no product, no compiler output, no L9 law of their own. The
authority revision and schema digests are the real recorded release's, because recognizing them
is what is under test.

:func:`core` and :func:`app` write a whole closure and compute every digest from the bytes
written, so a refusal is caused by the mutation a test makes and by nothing else. A mutation is a
function over the parsed document, applied before anything binds it.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import yaml

from l9_conformance.composed import authority
from l9_conformance.digests import sha256_bytes, sha256_canonical, sha256_file
from l9_conformance.node_artifact import PACKAGE_MANIFEST_SCHEMA

Doc = dict[str, Any]
Mutate = Callable[[Doc], None]

RELEASE: Final = next(iter(authority.releases().values()))
REVISION: Final = RELEASE.coordinate
DEPENDENCY_BINDING: Final = "l9.binding/python-dependency-package@2"
ARCHETYPE: Final = "l9.dependency-archetype/semantic-subsystem@1"
SERVICE_ARCHETYPE: Final = "l9.service-archetype/standalone-service@1"
CORE: Final = "l9.synthetic-core"
APP: Final = "l9.synthetic-app"
PROFILE: Final = "l9.fixture-profile/synthetic-composed-core@0"
SOURCE_REVISION: Final = "synthetic/composed@" + "0" * 40
CLOSURE_DIGEST: Final = "sha256:" + "5" * 64
REAL_CATALOG: Final = authority.catalog_index()
CRITERIA: Final = Path(authority.__file__).parents[1] / "qualifiers" / "criteria"

CORE_SOURCE: Final = """\
def judge(request):
    amount = request.get("amount")
    if not isinstance(amount, int):
        return {"accepted": False, "reason": "amount_missing"}
    return {"accepted": amount <= 10}
"""
APP_SOURCE: Final = """\
from l9_syn_core import judge


def spend(request, ports):
    verdict = judge(request)
    if verdict["accepted"]:
        ports["ledger"].append(request["amount"])
    return verdict
"""
WITNESSES: Final = """\
import l9_syn_app

WITNESSES = {}


def witness(name):
    return lambda f: WITNESSES.setdefault(name, f)


@witness("spend.within_the_limit_is_written")
def _within():
    ledger = []
    assert l9_syn_app.spend({"amount": 3}, {"ledger": ledger})["accepted"]
    assert ledger == [3]


@witness("spend.over_the_limit_writes_nothing")
def _over():
    ledger = []
    assert not l9_syn_app.spend({"amount": 11}, {"ledger": ledger})["accepted"]
    assert ledger == []
"""


def _none(_: Doc) -> None:
    return None


def write(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256_bytes(data)


def _json(document: Any) -> bytes:
    return (json.dumps(document, indent=1, sort_keys=True) + "\n").encode()


@dataclass
class Package:
    """One compiled package, in the compiler's form."""

    product: str
    import_package: str
    source: str
    surface: str
    ports: list[str] = field(default_factory=lambda: [])
    consumed: list[Doc] = field(default_factory=lambda: [])
    dependencies: list[str] = field(default_factory=lambda: [])
    binding: str = DEPENDENCY_BINDING
    version: str = "1.0.0"
    mutate: Mutate = _none

    @property
    def distribution(self) -> str:
        return self.import_package.replace("_", "-")

    @property
    def contracts(self) -> Doc:
        return {
            "contract_ref": f"urn:{self.product}:{self.surface}:1.0",
            "behavior_contract_ref": f"{self.product}.behavior/{self.surface}@1",
            "behavior_contract_digest": sha256_canonical([self.product, self.surface]),
        }

    def write(self, tree: Path) -> str:
        """Write the tree; return the canonical digest of its manifest."""
        name = self.import_package
        pyproject = (
            '[build-system]\nrequires = ["setuptools>=75"]\n'
            'build-backend = "setuptools.build_meta"\n\n'
            f'[project]\nname = "{self.distribution}"\nversion = "{self.version}"\n'
            f"dependencies = {json.dumps(self.dependencies)}\n\n"
            f'[tool.setuptools]\npackages = ["{name}"]\n'
            '[tool.setuptools.package-dir]\n"" = "src"\n'
        )
        init = f"from {name}.behavior import {self.surface}\n\n__all__ = ['{self.surface}']\n"
        digests = {
            rel: write(tree / rel, text.encode())
            for rel, text in {
                "pyproject.toml": pyproject,
                f"src/{name}/__init__.py": init,
                f"src/{name}/behavior.py": self.source,
            }.items()
        }
        contracts = self.contracts
        manifest: Doc = {
            "schema": PACKAGE_MANIFEST_SCHEMA,
            "product_ref": self.product,
            "authority_revision": REVISION,
            "binding_admission": "admitted",
            "target_binding": self.binding,
            "emission": {
                "import_package": name,
                "package_layout": {"package_dir": {"": "src"}, "packages": [name]},
                "artifacts": [{"path": p, "digest": d} for p, d in sorted(digests.items())],
                "generated_behavior": [
                    {
                        "surface": self.surface,
                        "exported_as": f"{name}:{self.surface}",
                        "behavior_contract_ref": contracts["behavior_contract_ref"],
                        "behavior_contract_digest": contracts["behavior_contract_digest"],
                        "ports": [{"port_ref": p, "supplied_by": "consumer"} for p in self.ports],
                    }
                ],
                "public_programmatic_surfaces": [
                    {
                        "id": self.surface,
                        "contract_ref": contracts["contract_ref"],
                        "capability_ref": f"{self.product}.capability/decide",
                    }
                ],
                "installable_artifact": {
                    "fields": {
                        "package_identity": {"value": self.distribution},
                        "version_declaration": {"value": self.version},
                    }
                },
            },
        }
        if self.consumed:
            manifest["consumed_packages"] = self.consumed
        self.mutate(manifest)
        write(tree / "evidence/artifact-manifest.yaml", yaml.safe_dump(manifest).encode())
        digest = sha256_canonical(manifest)
        receipt: Doc = {
            "schema": "l9.compiler-receipt/v1",
            "receipt_type": "l9.receipt/compilation@1",
            "operation": "target_artifacts",
            "exact_subject_ref": self.product,
            "output": {"digest": digest},
            "receipt_identity": "pending",
        }
        receipt["receipt_identity"] = "l9.receipt-instance/" + sha256_canonical(receipt)[7:]
        receipt["receipt_digest"] = sha256_canonical(receipt)
        write(tree / "evidence/compilation-receipt.yaml", yaml.safe_dump(receipt).encode())
        return digest

    def record(self, manifest_digest: str) -> Doc:
        """What a consumer's manifest records about this package."""
        return {
            "product_ref": self.product,
            "manifest_schema": PACKAGE_MANIFEST_SCHEMA,
            "manifest_digest": manifest_digest,
            "distribution": {"name": self.distribution, "version": self.version},
            "import_package": self.import_package,
            "capabilities": [
                {
                    "capability_ref": f"{self.product}.capability/decide",
                    "surfaces": [
                        {
                            "surface": self.surface,
                            "exported_as": f"{self.import_package}:{self.surface}",
                            **self.contracts,
                        }
                    ],
                }
            ],
        }


def core_package(**changes: Any) -> Package:
    package = Package(CORE, "l9_syn_core", CORE_SOURCE, "judge")
    return dataclasses.replace(package, **changes)


@dataclass
class Spec:
    kind: str = "dependency"
    archetype: str = ARCHETYPE
    status: str = "admitted"
    profile: bool = False  # bind the synthetic profile carrying core@2's two obligations
    extra_source: dict[str, str] = field(default_factory=lambda: {})
    package: Mutate = _none  # the subject's package manifest
    binding: str = DEPENDENCY_BINDING
    witnesses: str = WITNESSES
    index: Mutate = _none
    profile_ref: str = PROFILE  # what the IR names as its profile
    profile_laws: list[Doc] | None = None  # the laws of that profile; None: PROFILE_LAWS
    fixture_ir: str = "l9.fixture-ir/v1"
    drop_obligation: str | None = None  # a law whose IR obligation is left out
    closure: Mutate = _none  # last: closure.json itself
    ports: list[str] = field(default_factory=lambda: ["urn:l9:synthetic-app:port:ledger:1.0"])


def _criteria_law(name: str) -> Doc:
    law = yaml.safe_load((CRITERIA / name).read_bytes())["laws"][0]
    return {"law_ref": law["law_ref"], "statement": law["statement"]}


PROFILE_LAWS: Final = [
    {
        **_criteria_law("static-inspection-dependency-1.yaml"),
        "verification_class": "static_inspection",
    },
    {
        **_criteria_law("installation-dependency-1.yaml"),
        "verification_class": "external_runtime_evidence",
    },
]


def _finish(
    root: Path, spec: Spec, package: Package, cases: Mapping[str, list[str]], suite: Path
) -> Doc:
    """IRs, subject, package and the closure fields both products share."""
    out = root / "closure"
    laws: list[Doc] = [
        {"law_ref": ref, "statement": ref, "verification_class": "fixture_replay"} for ref in cases
    ]
    laws += copy.deepcopy(spec.profile_laws or PROFILE_LAWS) if spec.profile else []
    authority_block = {
        "authority_revision": REVISION,
        "compilation_profile_ref": "l9.compilation/product-build@1",
    }
    fixture_ir: Doc = {
        "schema": spec.fixture_ir,
        "subject": {"product_ref": package.product, "closure_digest": CLOSURE_DIGEST},
        "authority": {**authority_block, "stage": "fixtures"},
        "interface_surface": {"actions": []},
        "law_index": laws,
        "provenance": {"closure_digest": CLOSURE_DIGEST},
    }
    if spec.fixture_ir != "l9.fixture-ir/v1":
        fixture_ir["fixture_cases"] = []  # v2 requires the list
    write(out / "fixture-ir.json", _json(fixture_ir))
    obligations: list[Doc] = []
    for law in laws:
        if law["law_ref"] == spec.drop_obligation:
            continue
        seen = cases.get(law["law_ref"], [])
        entry: Doc = {
            "id": f"obl.{law['law_ref']}",
            "subject_class": "product_invariant",
            "governing_refs": [law["law_ref"]],
            "verification_class": law["verification_class"],
            "witnessed_by": seen,
            "disposition": "executable" if seen else "unresolved",
        }
        if seen:
            entry["execution_plan"] = {
                "mode": "fixture_replay",
                "isolation": "fresh_subject_per_case",
                "verdict_rule": (
                    "pass_only_when_every_witness_case_executes_and_every_assertion_holds"
                ),
                "cases": seen,
            }
        obligations.append(entry)
    refs = [spec.profile_ref] if spec.profile or spec.profile_ref != PROFILE else []
    ir = {
        "schema": "l9.conformance-ir/v1",
        "subject": {
            "product_ref": package.product,
            "closure_digest": CLOSURE_DIGEST,
            "fixture_ir_digest": sha256_canonical(fixture_ir),
        },
        "authority": {**authority_block, "stage": "conformance"},
        "fixture_profile": {"status": "declared" if refs else "absent", "profile_refs": refs},
        "obligations": obligations,
        "unresolved": [
            {"obligation_ref": o["id"], "result": "unresolved", "reason": "not replayable"}
            for o in obligations
            if o["disposition"] == "unresolved"
        ],
        "unknowns": [],
        "provenance": {
            "closure_digest": CLOSURE_DIGEST,
            "fixture_ir_digest": sha256_canonical(fixture_ir),
            "conformance_model_ref": "l9.conformance-model/global@1",
        },
    }
    package_digest = package.write(out / "package")
    subject = out / "subject"
    shutil.copytree(out / "package/src", subject)
    for rel, text in spec.extra_source.items():
        write(subject / rel, text.encode())
    files = [
        {"path": p.relative_to(subject).as_posix(), "sha256": sha256_file(p)}
        for p in sorted(subject.rglob("*"))
        if p.is_file()
    ]
    manifest = {
        "schema": "l9-conformance/source-subject-manifest@0",
        "source_revision": SOURCE_REVISION,
        "source_path": "src",
        "packages": sorted({str(f["path"]).split("/")[0] for f in files}),
        "files": files,
    }
    return {
        "schema": "l9.conformance-closure/v3",
        "product_ref": package.product,
        "ir": "conformance-ir.json",
        "ir_digest": write(out / "conformance-ir.json", _json(ir)),
        "fixture_ir": "fixture-ir.json",
        "fixture_ir_digest": sha256_canonical(fixture_ir),
        "suite_dir": "suite",
        "suite_files": [
            {"path": p.name, "sha256": sha256_file(p)} for p in sorted(suite.iterdir())
        ],
        "source_revision": SOURCE_REVISION,
        "profile_refs": refs,
        "fixture_case_sets": [],
        "authority_revision": REVISION,
        "authority_status": spec.status,
        "schema_binding": {
            "authority_status": spec.status,
            "binding_ref": "l9.binding/conformance-closure@1",
            "schemas": {
                key: {"ref": ref, "digest": RELEASE.schemas[ref]}
                for key, ref in (
                    ("conformance_ir", "l9.conformance-ir/v1"),
                    ("fixture_ir", spec.fixture_ir),
                )
            },
        },
        "product_manifest_closure_digest": CLOSURE_DIGEST,
        "compiler": {"name": "l9-conformance-synthetic-golden", "version": "0"},
        "subject": {
            "kind": spec.kind,
            "archetype_ref": spec.archetype,
            "dir": "subject",
            "manifest": "subject-manifest.yaml",
            "manifest_digest": write(
                out / "subject-manifest.yaml", yaml.safe_dump(manifest).encode()
            ),
        },
        "package": {"dir": "package", "manifest_digest": package_digest},
        "consumed_packages": [],
    }


def core(root: Path, spec: Spec | None = None) -> Path:
    """The core: a ``local-call/v2`` table over its own surface. Returns closure.json."""
    spec = spec or Spec()
    case: Doc = {
        "id": "judge.over_the_limit",
        "disposition": "executable",
        "source_law_refs": ["SYN-LIMIT"],
        "setup": [],
        "calls": [{"id": "call", "surface": "judge", "request": {"amount": 11}}],
        "assertions": [
            {
                "id": "refused",
                "law_ref": "SYN-LIMIT",
                "step": "call",
                "path": "accepted",
                "predicate": "equals",
                "operand": False,
            }
        ],
    }
    suite = root / "closure/suite"
    table = {
        "binding": "local-call/v2",
        "call_convention": "single_mapping_argument",
        "product_ref": CORE,
        "closure_digest": CLOSURE_DIGEST,
        "surfaces": {"judge": "l9_syn_core.behavior:judge"},
        "cases": [case],
    }
    write(suite / "l9_local_call_cases.json", _json(table))
    package = core_package(mutate=spec.package, binding=spec.binding)
    closure = _finish(root, spec, package, {"SYN-LIMIT": [case["id"]]}, suite)
    closure["suite_binding"] = "local-call/v2"
    spec.closure(closure)
    write(root / "closure/closure.json", _json(closure))
    return root / "closure/closure.json"


def app(
    root: Path,
    spec: Spec | None = None,
    *,
    bound_core: Package | None = None,
    recorded_core: Package | None = None,
) -> Path:
    """The application, composed with the core. ``bound_core`` is the tree the closure binds;
    ``recorded_core`` the one the application was compiled against (the same, by default)."""
    spec = spec or Spec()
    bound_core = bound_core or core_package()
    bound_digest = bound_core.write(root / "closure/consumed/0")
    recorded_core = recorded_core or bound_core
    recorded_digest = recorded_core.write(root / "recorded-core")
    record = recorded_core.record(recorded_digest)
    del bound_digest
    suite = root / "closure/suite"
    write(suite / "witnesses.py", spec.witnesses.encode())
    names = ["spend.within_the_limit_is_written", "spend.over_the_limit_writes_nothing"]
    index: Doc = {
        "binding": "local-witness/v1",
        "product_ref": APP,
        "closure_digest": CLOSURE_DIGEST,
        "module": "witnesses",
        "registry": "WITNESSES",
        "port_evidence": "reference_ports",
        "cases": [{"id": n, "disposition": "executable", "witness": n} for n in names],
    }
    spec.index(index)
    write(suite / "l9_witness_index.json", _json(index))
    package = Package(
        product=APP,
        import_package="l9_syn_app",
        source=APP_SOURCE,
        surface="spend",
        ports=spec.ports,
        consumed=[record],
        dependencies=["l9-syn-core==1.0.0"],
        binding=spec.binding,
        mutate=spec.package,
    )
    closure = _finish(root, spec, package, {"SYN-SPEND": names}, suite)
    closure["suite_binding"] = "local-witness/v1"
    closure["consumed_packages"] = [{**record, "dir": "consumed/0"}]
    spec.closure(closure)
    write(root / "closure/closure.json", _json(closure))
    return root / "closure/closure.json"


def catalog(root: Path, *, status: str = "candidate", scope: Doc | None = None) -> tuple[Path, str]:
    """A test-only catalog holding the synthetic profile; (index path, profile digest)."""
    profile = {
        "schema": "l9-conformance/fixture-profile@1",
        "id": PROFILE,
        "status": status,
        "conformance_class": "core",
        "synthetic": True,
        "scope": scope or {"product_kind": "dependency", "archetype_ref": ARCHETYPE},
        "obligations": [{"id": f"O-{i}", **law} for i, law in enumerate(PROFILE_LAWS)],
    }
    digest = write(root / "catalog/profile.yaml", yaml.safe_dump(profile).encode())
    index = {
        "profiles": [
            {"id": PROFILE, "status": status, "path": "catalog/profile.yaml", "digest": digest}
        ]
    }
    write(root / "catalog/INDEX.yaml", yaml.safe_dump(index).encode())
    return root / "catalog/INDEX.yaml", digest
