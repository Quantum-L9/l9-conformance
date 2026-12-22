"""The synthetic Dependency golden closure (``l9.conformance-closure/v2``, ADR-002, issue #13).

No compiler emits ``l9.conformance-closure/v2`` yet, so this closure is SYNTHETIC and built
here: a tiny pure package (``l9_synthetic_dep``), a product fixture document, a
``local-call/v2`` case table, the fixture IR and conformance IR that bind them, and a test-only
catalog holding one obligation-bearing profile that pins the product's fixture set. Nothing in
it is L9 law, a product, or compiler output; the laws are the synthetic package's own.

:func:`build` writes the whole tree from one :class:`Spec`. Every digest is computed from the
bytes written, in dependency order, so a test that needs a variant mutates the spec and
rebuilds instead of re-binding digests by hand. The committed tree under
``testdata/dependency-closures/synthetic-dependency`` is ``build(default())``;
``test_dependency_closure.py`` requires a rebuild to be byte-identical.

Regenerate: ``uv run python tests/dependency_closure_golden.py --write``.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import yaml

from l9_conformance.digests import sha256_bytes, sha256_canonical, sha256_file

ROOT: Final = Path(__file__).resolve().parents[1]
GOLDEN: Final = ROOT / "testdata/dependency-closures/synthetic-dependency"

PRODUCT: Final = "l9.synthetic-dependency"
PACKAGE: Final = "l9_synthetic_dep"
SURFACE: Final = "summarize"
PROFILE: Final = "l9.fixture-profile/synthetic-dependency-core@0"
PROFILE_FILE: Final = "fixture-profile-synthetic-dependency-core-0.yaml"
FIXTURE_SET_REF: Final = "urn:l9:synthetic-dependency:fixtures:Summarize:1.0"
FIXTURE_SET_PATH: Final = "product/fixtures/SYNTHETIC_FIXTURE_CASES.yaml"
SOURCE_REVISION: Final = "synthetic/l9-synthetic-dependency@" + "0" * 40
AUTHORITY_REVISION: Final = "Quantum-L9/.github@" + "0" * 40
MANIFEST_CLOSURE_DIGEST: Final = "sha256:" + "5" * 64
VERDICT_RULE: Final = "pass_only_when_every_witness_case_executes_and_every_assertion_holds"

LAW_COUNT: Final = "SYN-COUNT-001"
LAW_IDEMPOTENT: Final = "SYN-IDEMP-001"
LAW_REJECT: Final = "SYN-REJECT-001"
LAWS: Final[dict[str, str]] = {
    LAW_COUNT: "summarize reports the number of whitespace-separated words of the text.",
    LAW_IDEMPOTENT: "Normalizing an already normalized text returns it unchanged.",
    LAW_REJECT: (
        "A request without a text string is rejected as a result with reason text_missing; "
        "nothing is raised."
    ),
}

API_SOURCE: Final = textwrap.dedent(
    '''\
    """Synthetic test subject: one pure function over one mapping argument."""


    def summarize(request):
        text = request.get("text")
        if not isinstance(text, str):
            return {"outcome": "rejected", "reason": "text_missing"}
        words = text.split()
        return {"outcome": "ok", "words": len(words), "normalized": " ".join(words).lower()}
    '''
)

FIXTURE_DOCUMENT: Final = textwrap.dedent(
    """\
    # SYNTHETIC product fixture document (test data; not a product, not law).
    schema: l9-conformance/synthetic-product-fixtures@0
    ref: urn:l9:synthetic-dependency:fixtures:Summarize:1.0
    cases:
      - id: summarize.counts_words
        law_refs: [SYN-COUNT-001]
      - id: summarize.normalizing_twice_changes_nothing
        law_refs: [SYN-IDEMP-001]
      - id: summarize.rejects_a_request_without_text
        law_refs: [SYN-REJECT-001]
    """
)

# The schema refs and digests of the real compiled closure (testdata/compiled-closures/
# l9-state-711da68 closure.json schema_binding); recorded by the runner, never dereferenced.
SCHEMA_BINDING: Final[dict[str, Any]] = {
    "authority_status": "candidate_not_admitted",
    "binding_ref": "l9.binding/conformance-closure@1",
    "schemas": {
        "conformance_ir": {
            "digest": "sha256:d944cd322867327198671abc6ff302d132929d2f9fde56f21fe49816b207a8d6",
            "ref": "l9.conformance-ir/v1",
        },
        "fixture_ir": {
            "digest": "sha256:8d9443ba1222171c06464af7279081e19f79be5e0ce2e172e22c08e18dff4a14",
            "ref": "l9.fixture-ir/v1",
        },
    },
}


def _step(step_id: str, request: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"id": step_id, "surface": SURFACE, "request": request, **extra}


def _assertion(
    assertion_id: str, law_ref: str, step: str, path: str, predicate: str, *operand: Any
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": assertion_id,
        "law_ref": law_ref,
        "step": step,
        "path": path,
        "predicate": predicate,
    }
    if operand:
        out["operand"] = operand[0]
    return out


def _cases() -> list[dict[str, Any]]:
    return [
        {
            "id": "summarize.counts_words",
            "disposition": "executable",
            "source_law_refs": [LAW_COUNT],
            "setup": [],
            "calls": [_step("call", {"text": "  Alpha beta\tGAMMA "})],
            "assertions": [
                _assertion("outcome", LAW_COUNT, "call", "outcome", "equals", "ok"),
                _assertion("words", LAW_COUNT, "call", "words", "equals", 3),
                _assertion("no_reason", LAW_COUNT, "call", "reason", "is_absent"),
            ],
        },
        {
            # Multi-step: the second call consumes the first call's result ($from) and the
            # assertion compares the two results ($observed).
            "id": "summarize.normalizing_twice_changes_nothing",
            "disposition": "executable",
            "source_law_refs": [LAW_IDEMPOTENT],
            "setup": [
                _step("first", {"text": "  Alpha beta\tGAMMA "}, precondition={"outcome": "ok"})
            ],
            "calls": [
                _step("second", {"text": {"$from": {"step": "first", "path": "normalized"}}})
            ],
            "assertions": [
                _assertion(
                    "unchanged",
                    LAW_IDEMPOTENT,
                    "second",
                    "normalized",
                    "equals",
                    {"$observed": {"step": "first", "path": "normalized"}},
                ),
                _assertion(
                    "literal", LAW_IDEMPOTENT, "second", "normalized", "equals", "alpha beta gamma"
                ),
            ],
        },
        {
            # Negative outcome: a typed result value, never a raised exception.
            "id": "summarize.rejects_a_request_without_text",
            "disposition": "executable",
            "source_law_refs": [LAW_REJECT],
            "setup": [],
            "calls": [_step("call", {"note": "no text here"})],
            "assertions": [
                _assertion("rejected", LAW_REJECT, "call", "outcome", "equals", "rejected"),
                _assertion("reason", LAW_REJECT, "call", "reason", "equals", "text_missing"),
                _assertion("no_count", LAW_REJECT, "call", "words", "is_absent"),
            ],
        },
    ]


def _obligation(law_ref: str, cases: list[str]) -> dict[str, Any]:
    return {
        "id": f"obl.{law_ref}",
        "subject_class": "product_invariant",
        "governing_refs": [law_ref],
        "observable_semantics": LAWS[law_ref],
        "verification_class": "fixture_replay",
        "disposition": "executable",
        "witnessed_by": cases,
        "execution_plan": {
            "cases": cases,
            "isolation": "fresh_subject_per_case",
            "mode": "fixture_replay",
            "verdict_rule": VERDICT_RULE,
        },
    }


@dataclass
class Spec:
    """Everything the closure is built from, before any digest is bound."""

    package_files: dict[str, str] = field(
        default_factory=lambda: {
            f"{PACKAGE}/__init__.py": '"""Synthetic test subject package."""\n',
            f"{PACKAGE}/api.py": API_SOURCE,
        }
    )
    manifest: dict[str, Any] = field(
        default_factory=lambda: {
            "schema": "l9-conformance/source-subject-manifest@0",
            "source_revision": SOURCE_REVISION,
            "source_path": "src",
            "packages": [PACKAGE],
        }
    )
    surfaces: dict[str, str] = field(default_factory=lambda: {SURFACE: f"{PACKAGE}.api:summarize"})
    cases: list[dict[str, Any]] = field(default_factory=_cases)
    table_extra: dict[str, Any] = field(default_factory=lambda: {})
    laws: dict[str, str] = field(default_factory=lambda: {ref: "fixture_replay" for ref in LAWS})
    gate_actions: list[dict[str, Any]] = field(default_factory=lambda: [])
    obligations: list[dict[str, Any]] = field(
        default_factory=lambda: [
            _obligation(LAW_COUNT, ["summarize.counts_words"]),
            _obligation(LAW_IDEMPOTENT, ["summarize.normalizing_twice_changes_nothing"]),
            _obligation(LAW_REJECT, ["summarize.rejects_a_request_without_text"]),
        ]
    )
    ir_unresolved: list[dict[str, Any]] = field(default_factory=lambda: [])
    profile_refs: list[str] = field(default_factory=lambda: [PROFILE])
    # (law_ref, verification_class) of each obligation the test profile carries.
    profile_obligations: list[tuple[str, str]] = field(
        default_factory=lambda: [(ref, "fixture_replay") for ref in LAWS]
    )
    profile_pins_fixture_set: bool = True
    # The product the test profile pins a fixture set for.
    profile_pins_product: str = PRODUCT
    fixture_document: str = FIXTURE_DOCUMENT
    # Overrides merged into closure.json last (a key mapped to None is removed).
    closure_overrides: dict[str, Any] = field(default_factory=lambda: {})
    # The fixture-case set the closure declares; None: derived from the fixture document.
    declared_fixture_digest: str | None = None


def default() -> Spec:
    return Spec()


def _json_bytes(document: Any) -> bytes:
    # The compiler's own JSON form (indent 1, sorted keys, trailing newline).
    return (json.dumps(document, indent=1, sort_keys=True) + "\n").encode()


def _yaml_bytes(document: Any) -> bytes:
    return yaml.safe_dump(document, sort_keys=True).encode()


def _write(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256_bytes(data)


def _profile(spec: Spec, fixture_digest: str) -> dict[str, Any]:
    profile: dict[str, Any] = {
        "schema": "l9-conformance/fixture-profile@1",
        "id": PROFILE,
        "status": "candidate",
        "lifecycle_stage": "candidate",
        "conformance_class": "core",
        "synthetic": True,
        "statement": "SYNTHETIC test profile for the Dependency golden closure. Not law.",
        "obligations": [
            {
                "id": f"O-SYN-{law_ref}",
                "law_ref": law_ref,
                "statement": LAWS.get(law_ref, "synthetic"),
                "verification_class": vclass,
            }
            for law_ref, vclass in spec.profile_obligations
        ],
    }
    if spec.profile_pins_fixture_set:
        profile["product_fixture_sets"] = {
            "sets": [
                {
                    "product_ref": spec.profile_pins_product,
                    "ref": FIXTURE_SET_REF,
                    "digest": fixture_digest,
                }
            ]
        }
    return profile


def build(dest: Path, spec: Spec | None = None) -> Path:
    """Write the closure tree under ``dest`` (which must not exist); return closure.json."""
    spec = copy.deepcopy(spec or default())
    dest.mkdir(parents=True)
    closure_dir = dest / "closure"
    fixture_digest = _write(dest / FIXTURE_SET_PATH, spec.fixture_document.encode())

    files = [
        {"path": rel, "sha256": _write(closure_dir / "subject" / rel, source.encode())}
        for rel, source in sorted(spec.package_files.items())
    ]
    manifest_digest = _write(
        closure_dir / "subject-manifest.yaml", _yaml_bytes({**spec.manifest, "files": files})
    )

    fixture_ir = {
        "schema": "l9.fixture-ir/v1",
        "subject": {"product_ref": PRODUCT, "closure_digest": MANIFEST_CLOSURE_DIGEST},
        "authority": {
            "authority_revision": AUTHORITY_REVISION,
            "compilation_profile_ref": "l9.compilation/product-build@1",
            "stage": "fixtures",
        },
        "interface_surface": {
            "actions": spec.gate_actions,
            "problem_contract_refs": [],
            "setup_ports": [],
            "forbidden_actions": [],
            "harness_controls": [],
            "harness_observations": [],
        },
        "law_index": [
            {
                "law_ref": law_ref,
                "law_kind": "product_invariant",
                "statement": LAWS.get(law_ref, "synthetic"),
                "verification_class": vclass,
                "source": {
                    "artifact": f"{PRODUCT}/invariants.yaml",
                    "revision": "synthetic",
                    "digest": "sha256:" + "6" * 64,
                },
            }
            for law_ref, vclass in sorted(spec.laws.items())
        ],
        "fixture_cases": [],
        "unresolved": [],
        "provenance": {"closure_digest": MANIFEST_CLOSURE_DIGEST},
    }
    _write(closure_dir / "fixture-ir.json", _json_bytes(fixture_ir))
    fixture_ir_digest = sha256_canonical(fixture_ir)

    table = {
        "binding": "local-call/v2",
        "call_convention": "single_mapping_argument",
        "product_ref": PRODUCT,
        "closure_digest": MANIFEST_CLOSURE_DIGEST,
        "surfaces": spec.surfaces,
        "cases": spec.cases,
        **spec.table_extra,
    }
    table_digest = _write(closure_dir / "suite/l9_local_call_cases.json", _json_bytes(table))

    conformance_ir = {
        "schema": "l9.conformance-ir/v1",
        "subject": {
            "product_ref": PRODUCT,
            "fixture_ir_digest": fixture_ir_digest,
            "closure_digest": MANIFEST_CLOSURE_DIGEST,
        },
        "authority": {
            "authority_revision": AUTHORITY_REVISION,
            "compilation_profile_ref": "l9.compilation/product-build@1",
            "stage": "conformance",
        },
        "fixture_profile": {
            "status": "declared" if spec.profile_refs else "absent",
            "profile_refs": spec.profile_refs,
        },
        "obligations": spec.obligations,
        "unresolved": spec.ir_unresolved,
        "unknowns": [],
        "provenance": {
            "closure_digest": MANIFEST_CLOSURE_DIGEST,
            "fixture_ir_digest": fixture_ir_digest,
            "conformance_model_ref": "l9.conformance-model/global@1",
        },
    }
    ir_digest = _write(closure_dir / "conformance-ir.json", _json_bytes(conformance_ir))

    closure: dict[str, Any] = {
        "schema": "l9.conformance-closure/v2",
        "product_ref": PRODUCT,
        "ir": "conformance-ir.json",
        "ir_digest": ir_digest,
        "fixture_ir": "fixture-ir.json",
        "fixture_ir_digest": fixture_ir_digest,
        "suite_dir": "suite",
        "suite_files": [{"path": "l9_local_call_cases.json", "sha256": table_digest}],
        "suite_binding": "local-call/v2",
        "source_revision": SOURCE_REVISION,
        "profile_refs": spec.profile_refs,
        "authority_revision": AUTHORITY_REVISION,
        "authority_status": "candidate_not_admitted",
        "schema_binding": SCHEMA_BINDING,
        "product_manifest_closure_digest": MANIFEST_CLOSURE_DIGEST,
        "compiler": {"name": "l9-conformance-synthetic-golden", "version": "0"},
        "subject": {
            "kind": "dependency",
            "dir": "subject",
            "manifest": "subject-manifest.yaml",
            "manifest_digest": manifest_digest,
        },
        "fixture_case_sets": [
            {
                "profile_ref": ref,
                "fixture_case_ref": FIXTURE_SET_REF,
                "fixture_case_digest": spec.declared_fixture_digest or fixture_digest,
            }
            for ref in spec.profile_refs
        ],
    }
    for key, value in spec.closure_overrides.items():
        if value is None:
            closure.pop(key, None)
        else:
            closure[key] = value
    _write(closure_dir / "closure.json", _json_bytes(closure))

    # A test-only catalog: <dest>/catalog/INDEX.yaml and its one profile.
    profile_digest = _write(
        dest / "catalog" / PROFILE_FILE, _yaml_bytes(_profile(spec, fixture_digest))
    )
    index = {
        "schema": "l9-conformance/profile-catalog@1",
        "owner": "l9-conformance (SYNTHETIC test catalog; never shipped)",
        "profiles": [
            {
                "id": PROFILE,
                "status": "candidate",
                "path": f"catalog/{PROFILE_FILE}",
                "digest": profile_digest,
            }
        ],
    }
    _write(dest / "catalog/INDEX.yaml", _yaml_bytes(index))
    return closure_dir / "closure.json"


def catalog_index(dest: Path) -> Path:
    return dest / "catalog" / "INDEX.yaml"


def tree(root: Path) -> dict[str, str]:
    """Every file under ``root`` (README excluded), by raw sha256."""
    return {
        p.relative_to(root).as_posix(): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name != "README.md"
    }


def main(argv: list[str]) -> int:
    if argv != ["--write"]:
        print(__doc__)
        return 2
    readme = (GOLDEN / "README.md").read_bytes() if (GOLDEN / "README.md").is_file() else None
    if GOLDEN.exists():
        shutil.rmtree(GOLDEN)
    build(GOLDEN)
    if readme is not None:
        (GOLDEN / "README.md").write_bytes(readme)
    print(f"wrote {GOLDEN.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
