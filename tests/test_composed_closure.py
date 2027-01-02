"""Composed subjects (``l9.conformance-closure/v3``, receipt @4; ADR-003).

Closures are built per test by ``composed_closure_golden.py``: every digest in them is genuine,
so a refusal is caused by the mutation alone. A birth-passable case needs an admitted profile
ledger holding the synthetic profile; those tests replace the recorded releases for their own
process, which is the only way this repository can obtain one without claiming an admission.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import pytest
import yaml

from l9_conformance.composed import authority
from l9_conformance.digests import sha256_file
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput
from l9_conformance.receipt import (
    IDENTITY_PREFIX,
    ReceiptInvalid,
    body_digest,
    verify_consumed_receipts,
    verify_receipt,
)
from l9_conformance.runner import CATALOG_INDEX, ClosureRunRequest, RunnerRefusal, run_closure

Doc = dict[str, Any]
Spec = golden.Spec


def _run(closure_path: Path, **overrides: Any) -> Doc:
    base: Doc = {
        "closure_path": closure_path,
        "product_root": closure_path.parent,
        "catalog_index": CATALOG_INDEX,
    }
    receipt = run_closure(ClosureRunRequest(**{**base, **overrides}))
    verify_receipt(receipt)
    return receipt


def _refused(closure_path: Path, match: str, **overrides: Any) -> None:
    with pytest.raises(RunnerRefusal, match=match):
        _run(closure_path, **overrides)


def _outcome(receipt: Doc) -> Doc:
    return receipt["observation_or_outcome"]


def _gate(receipt: Doc) -> Doc:
    return _outcome(receipt)["birth_gate"]


def _reasons(receipt: Doc) -> str:
    return "\n".join(_gate(receipt)["reasons"])


def _cases(receipt: Doc) -> dict[str, tuple[str, str]]:
    return {
        c["case_id"]: (c["verdict"], c["detail"])
        for o in _outcome(receipt)["obligations"]
        for c in o["cases"]
    }


def _set(*path: str | int, value: Any) -> golden.Mutate:
    def mutate(document: Doc) -> None:
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


def _evidence(closure_path: Path, mutate: golden.Mutate = lambda _: None) -> EvidenceInput:
    """An installation-evidence document stating what a clean installation shows."""
    root = closure_path.parent
    document = json.loads(closure_path.read_text())
    trees = [root / "package", *(root / c["dir"] for c in document["consumed_packages"])]
    packages: list[Doc] = []
    distributions: list[Doc] = []
    surfaces: list[Doc] = []
    for tree in trees:
        manifest = yaml.safe_load((tree / "evidence/artifact-manifest.yaml").read_text())
        emission = manifest["emission"]
        fields = emission["installable_artifact"]["fields"]
        distributions.append(
            {
                "name": fields["package_identity"]["value"],
                "version": fields["version_declaration"]["value"],
            }
        )
        packages.append(
            {
                "product_ref": manifest["product_ref"],
                "package_manifest_digest": golden.sha256_canonical(manifest),
                "wheel_sha256": "sha256:" + "a" * 64,
                "installed_files": [
                    {"path": p.relative_to(tree / "src").as_posix(), "sha256": sha256_file(p)}
                    for p in sorted((tree / "src").rglob("*.py"))
                ],
            }
        )
        if tree == trees[0]:
            surfaces = [
                {"exported_as": b["exported_as"], "outcome": "callable"}
                for b in emission["generated_behavior"]
            ]
    evidence: Doc = {
        "schema": "l9-conformance/installation-evidence@1",
        "subject": {k: packages[0][k] for k in ("product_ref", "package_manifest_digest")},
        "producer": {"id": "synthetic", "code_digest": "sha256:" + "b" * 64},
        "toolchain": {"python": "3.12.0", "platform": "linux", "pip": "0", "setuptools": "0"},
        "observation": {
            "install_exit_code": 0,
            "install_detail": "installed",
            "distributions": distributions,
            "packages": packages,
            "surfaces": surfaces,
        },
    }
    mutate(evidence)
    path = root.parent / "runtime-evidence.json"
    path.write_text(json.dumps(evidence))
    return EvidenceInput(path, sha256_file(path))


@pytest.fixture
def ledger(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Replace the recorded releases with the real one, changed."""

    def replace(**changes: Any) -> None:
        index = changes.pop("catalog", None)
        if index is not None:
            monkeypatch.setattr(authority, "catalog_index", lambda: index)
        release = dataclasses.replace(golden.RELEASE, **changes)
        monkeypatch.setattr(authority, "releases", lambda: {release.coordinate: release})

    return replace


def _qualified_core(root: Path, ledger: Callable[..., None], spec: Spec | None = None) -> Doc:
    index, digest = golden.catalog(root)
    ledger(conformance_profiles={golden.PROFILE: digest}, catalog=index)
    path = golden.core(root, spec or Spec(profile=True))
    return _run(path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path))


# ── a compiled dependency (SCE-FPR-B09) ──────────────────────────────────────


def test_an_admitted_profile_with_every_obligation_met_is_birth_passable(
    tmp_path: Path, ledger: Callable[..., None]
) -> None:
    receipt = _qualified_core(tmp_path, ledger)
    assert receipt["evidence_grade"] == "canonical"
    assert _gate(receipt)["reasons"] == []
    assert _gate(receipt)["birth_passable"] is True
    assert {q["status"] for q in _outcome(receipt)["qualifications"]} == {"qualified"}
    # Qualification opens the gate; it does not turn an unreplayed obligation into a pass.
    assert _outcome(receipt)["overall_verdict"] == "unresolved"
    assert _outcome(receipt)["composition"]["verdict"] == "not_applicable"
    canonical = receipt["governing_coordinates"]["canonical_authority"]
    assert canonical["admitted"] is True
    assert canonical["release"]["release"] == golden.RELEASE.version


def _core_2(root: Path) -> tuple[Path, Path]:
    """The synthetic core under the real core@2, its cases pinned in a copy of the catalog as
    core@2 requires for every product; (closure path, index path)."""
    ref, cases = "l9.fixture-profile/core@2", {"ref": "urn:l9:synthetic:fixtures:1.0"}
    cases["digest"] = "sha256:" + "7" * 64
    index = root / "catalog/INDEX.yaml"
    shutil.copytree(golden.REAL_CATALOG.parent, index.parent)
    document = yaml.safe_load(index.read_text())
    document["product_fixture_sets"][ref].append({"product_ref": golden.CORE, **cases})
    index.write_text(yaml.safe_dump(document))

    def bind(closure: Doc) -> None:
        closure["fixture_case_sets"] = [
            {
                "profile_ref": ref,
                "fixture_case_ref": cases["ref"],
                "fixture_case_digest": cases["digest"],
            }
        ]

    return golden.core(root / "core", Spec(profile=True, profile_ref=ref, closure=bind)), index


def test_a_core_compiled_on_the_release_that_admits_core_2_is_birth_passable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v3.67.1 admits l9.fixture-profile/core@2; the record of releases is not patched."""
    path, index = _core_2(tmp_path / "before")
    rehearsal = _run(path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path))
    # Every obligation is met under v3.64.0 too; only the admission is missing there.
    assert _gate(rehearsal)["reasons"] == [
        "evidence grade is candidate_authority_rehearsal, not canonical"
    ]
    release = next(r for r in authority.releases().values() if r.version == "v3.67.1")
    monkeypatch.setattr(golden, "RELEASE", release)
    monkeypatch.setattr(golden, "REVISION", release.coordinate)
    path, index = _core_2(tmp_path / "after")
    receipt = _run(path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path))
    assert receipt["evidence_grade"] == "canonical"
    assert _gate(receipt)["reasons"] == []
    assert _gate(receipt)["birth_passable"] is True


def test_the_same_run_without_the_profile_in_the_ledger_is_a_rehearsal(tmp_path: Path) -> None:
    index, _ = golden.catalog(tmp_path)
    path = golden.core(tmp_path, Spec(profile=True))
    receipt = _run(path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path))
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
    assert _gate(receipt)["reasons"] == [
        "evidence grade is candidate_authority_rehearsal, not canonical"
    ]


def test_a_candidate_status_is_never_upgraded(tmp_path: Path, ledger: Callable[..., None]) -> None:
    receipt = _qualified_core(tmp_path, ledger, Spec(profile=True, status="candidate_not_admitted"))
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
    assert receipt["governing_coordinates"]["canonical_authority"]["admitted"] is False
    assert _gate(receipt)["birth_passable"] is False


def test_no_bound_profile_is_empty_coverage_and_blocks(tmp_path: Path) -> None:
    receipt = _run(golden.core(tmp_path))
    assert _outcome(receipt)["overall_verdict"] == "pass"
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
    assert "no bound profile declares an obligation" in _reasons(receipt)
    assert "required conformance class core has no profile" in _reasons(receipt)


def test_missing_installation_evidence_blocks(tmp_path: Path, ledger: Callable[..., None]) -> None:
    index, digest = golden.catalog(tmp_path)
    ledger(conformance_profiles={golden.PROFILE: digest}, catalog=index)
    receipt = _run(golden.core(tmp_path, Spec(profile=True)), catalog_index=index, qualify=True)
    assert _gate(receipt)["birth_passable"] is False
    assert "declared by a bound profile, unqualified" in _reasons(receipt)


@pytest.mark.parametrize(
    "mutate",
    [
        _set("observation", "install_exit_code", value=1),
        _set("observation", "distributions", 0, "version", value="9.9.9"),
        _set("observation", "surfaces", 0, "outcome", value="import_failed"),
        _set("observation", "surfaces", value=[]),
        _set("observation", "packages", value=[]),
        _set(
            "observation", "packages", 0, "installed_files", 0, "sha256", value="sha256:" + "c" * 64
        ),
    ],
)
def test_an_installation_that_differs_from_the_bound_package_is_not_qualified(
    tmp_path: Path, mutate: golden.Mutate
) -> None:
    index, _ = golden.catalog(tmp_path)
    path = golden.core(tmp_path, Spec(profile=True))
    receipt = _run(
        path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path, mutate)
    )
    record = next(
        q for q in _outcome(receipt)["qualifications"] if q["qualifier"]["id"].count("installation")
    )
    assert record["status"] == "failed"
    assert record["evidence"]["findings"]
    assert _gate(receipt)["birth_passable"] is False


def test_installation_evidence_about_another_package_is_an_error(tmp_path: Path) -> None:
    index, _ = golden.catalog(tmp_path)
    path = golden.core(tmp_path, Spec(profile=True))
    other = _set("subject", "package_manifest_digest", value="sha256:" + "d" * 64)
    receipt = _run(path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path, other))
    statuses = {q["status"] for q in _outcome(receipt)["qualifications"]}
    assert "error" in statuses


def test_a_gate_registration_in_the_subject_is_not_qualified(tmp_path: Path) -> None:
    index, _ = golden.catalog(tmp_path)
    source = {"l9_syn_core/extra.py": "def register_node(node):\n    return node\n"}
    path = golden.core(tmp_path, Spec(profile=True, extra_source=source))
    receipt = _run(path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path))
    record = next(
        q for q in _outcome(receipt)["qualifications"] if q["qualifier"]["id"].count("static")
    )
    assert record["status"] == "failed"
    subject = receipt["exact_subject_ref"]["subject"]
    assert subject["uncompiled_files"] == ["l9_syn_core/extra.py"]


# ── authority that cannot be verified ────────────────────────────────────────


def _other_revision(document: Doc) -> None:
    document["authority_revision"] = "Quantum-L9/.github@" + "1" * 40


def _other_schema(document: Doc) -> None:
    document["schema_binding"]["schemas"]["fixture_ir"]["digest"] = "sha256:" + "2" * 64


@pytest.mark.parametrize(
    ("spec", "match"),
    [
        (Spec(closure=_other_revision), "is not a recorded admitted release"),
        (Spec(closure=_other_schema), "admitted sha256:"),
        (Spec(status="approved"), "is not interpretable"),
        (Spec(kind="node", archetype="x"), "is not dependency or service"),
        (Spec(kind="library"), "is not dependency or service"),
        (Spec(archetype="l9.dependency-archetype/invented@1"), "is not in v"),
        (Spec(archetype=golden.SERVICE_ARCHETYPE), "is a service archetype"),
        (Spec(binding="l9.binding/python-service@1"), "is not a target binding"),
        (
            Spec(kind="service", archetype=golden.SERVICE_ARCHETYPE),
            "realizes product kind dependency",
        ),
        (Spec(package=_set("binding_admission", value="pending")), "binding_admission"),
        (Spec(package=_set("authority_revision", value="x@y")), "was compiled at"),
        (Spec(package=_set("product_ref", value="l9.other")), "is not the package product"),
        (
            Spec(closure=_set("package", "manifest_digest", value="sha256:" + "3" * 64)),
            "manifest digest mismatch",
        ),
        (Spec(closure=lambda d: d.pop("package")), "closure.package"),
        (Spec(closure=_set("extra", value=1)), "unknown fields"),
    ],
)
def test_an_unverifiable_subject_refuses(tmp_path: Path, spec: Spec, match: str) -> None:
    _refused(golden.core(tmp_path, spec), match)


def test_changed_package_bytes_refuse(tmp_path: Path) -> None:
    path = golden.core(tmp_path)
    module = path.parent / "package/src/l9_syn_core/behavior.py"
    module.write_text(module.read_text() + "\n# changed\n")
    _refused(path, "digest mismatch for src/l9_syn_core/behavior.py")


def test_the_pinned_release_record_must_be_the_packaged_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = golden.core(tmp_path)
    monkeypatch.setattr(authority, "RELEASES_DIGEST", "sha256:" + "0" * 64)
    authority.releases.cache_clear()
    try:
        _refused(path, "not the pinned one")
    finally:
        authority.releases.cache_clear()


# ── a product that consumes a compiled package (SCE-FPR-B19) ─────────────────


def _rebuild_core(**changes: Any) -> golden.Package:
    return golden.core_package(**changes)


def test_a_composed_product_runs_on_the_bound_core(tmp_path: Path) -> None:
    receipt = _run(golden.app(tmp_path))
    assert _outcome(receipt)["overall_verdict"] == "pass"
    composition = _outcome(receipt)["composition"]
    assert composition["verdict"] == "pass"
    assert [
        (c["product_ref"], c["imported_in_cases"]) for c in composition["consumed_packages"]
    ] == [(golden.CORE, 2)]
    # Traceable: the consumed package's own identity, capability, surface and contracts.
    consumed = receipt["exact_subject_ref"]["consumed_packages"][0]
    surface = consumed["capabilities"][0]["surfaces"][0]
    assert surface["contract_ref"] == f"urn:{golden.CORE}:judge:1.0"
    # Reference ports are recorded as such and never as a runtime result.
    assert _outcome(receipt)["runtime"]["ports"] == [
        {
            "port_ref": "urn:l9:synthetic-app:port:ledger:1.0",
            "exercised_by": "reference_ports",
            "runtime_verdict": "unresolved",
        }
    ]
    assert f"consumed package {golden.CORE}: no receipt of its own is bound" in _reasons(receipt)


def _service(root: Path, ledger: Callable[..., None]) -> Path:
    """The application stated as a service, under a hypothetical admitted service binding."""
    binding = "l9.binding/synthetic-service@0"
    bindings = {**golden.RELEASE.target_bindings, binding: "service"}
    ledger(target_bindings=bindings)
    return golden.app(
        root, Spec(kind="service", archetype=golden.SERVICE_ARCHETYPE, binding=binding)
    )


def test_a_service_runs_under_the_admitted_service_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v3.66.0 admits the first service target binding; no record is patched here."""
    release = next(r for r in authority.releases().values() if r.version == "v3.66.0")
    spec = Spec(
        kind="service",
        archetype=golden.SERVICE_ARCHETYPE,
        binding="l9.binding/python-http-service@1",
    )
    # v3.64.0, the release the golden names by default, does not know the binding.
    _refused(golden.app(tmp_path / "before", spec), "is not a target binding")
    monkeypatch.setattr(golden, "RELEASE", release)
    monkeypatch.setattr(golden, "REVISION", release.coordinate)
    receipt = _run(golden.app(tmp_path / "after", spec))
    canonical = receipt["governing_coordinates"]["canonical_authority"]
    assert canonical["release"]["release"] == "v3.66.0"
    assert receipt["governing_coordinates"]["required_conformance_classes"] == ["core", "runtime"]
    assert _gate(receipt)["birth_passable"] is False


def test_a_service_needs_its_classes_and_runtime_evidence_for_every_port(
    tmp_path: Path, ledger: Callable[..., None]
) -> None:
    receipt = _run(_service(tmp_path, ledger))
    assert receipt["exact_subject_ref"]["subject"]["kind"] == "service"
    assert _outcome(receipt)["overall_verdict"] == "pass"
    reasons = _reasons(receipt)
    assert "required conformance class core" in reasons
    assert "required conformance class runtime" in reasons
    assert "port urn:l9:synthetic-app:port:ledger:1.0: no runtime evidence" in reasons
    assert _gate(receipt)["birth_passable"] is False


def test_witnesses_that_never_import_the_core_leave_composition_unresolved(tmp_path: Path) -> None:
    names = ("spend.within_the_limit_is_written", "spend.over_the_limit_writes_nothing")
    witnesses = f"WITNESSES = {{n: (lambda: None) for n in {names!r}}}\n"
    receipt = _run(golden.app(tmp_path, Spec(witnesses=witnesses)))
    assert _outcome(receipt)["composition"]["verdict"] == "unresolved"
    assert "never imported by a case" in _reasons(receipt)


@pytest.mark.parametrize(
    ("body", "verdict", "detail"),
    [
        ("assert False, 'wrong'", "fail", "outcome record"),
        ("raise RuntimeError('broken')", "error", "outcome record"),
        ("raise SystemExit(0)", "error", "outcome record"),
        # A stand-in for the consumed core, wherever it comes from, is never evidence.
        (
            "import sys, types; sys.modules['l9_syn_core'] = types.ModuleType('l9_syn_core')",
            "error",
            "not imported from the package that is bound",
        ),
        ("import _pytest.legacypath, jsonschema", "error", "outside every bound package"),
    ],
)
def test_a_witness_verdict_is_only_about_the_bound_bytes(
    tmp_path: Path, body: str, verdict: str, detail: str
) -> None:
    source = golden.WITNESSES + f"\n\ndef _replaced():\n    {body}\n\n\n"
    source += 'WITNESSES["spend.over_the_limit_writes_nothing"] = _replaced\n'
    receipt = _run(golden.app(tmp_path, Spec(witnesses=source)))
    found = _cases(receipt)
    assert found["spend.within_the_limit_is_written"][0] == "pass"
    assert found["spend.over_the_limit_writes_nothing"][0] == verdict
    assert detail in found["spend.over_the_limit_writes_nothing"][1]


def test_bytes_edited_by_a_case_are_not_the_bound_bytes(tmp_path: Path) -> None:
    source = golden.WITNESSES + (
        "\n\ndef _edit():\n"
        "    import l9_syn_core\n"
        "    from pathlib import Path\n"
        "    p = Path(l9_syn_core.__file__)\n"
        "    p.chmod(0o644)\n"
        "    p.write_text('')\n\n\n"
        'WITNESSES["spend.over_the_limit_writes_nothing"] = _edit\n'
    )
    receipt = _run(golden.app(tmp_path, Spec(witnesses=source)))
    verdict, detail = _cases(receipt)["spend.over_the_limit_writes_nothing"]
    assert (verdict, "is not the bound bytes" in detail) == ("error", True)


SUBSTITUTE = golden.CORE_SOURCE.replace("<= 10", "<= 1000")


def test_a_substituted_core_refuses(tmp_path: Path) -> None:
    """The bound tree is a valid package of the same product, but not the one compiled against."""
    _refused(
        golden.app(
            tmp_path,
            bound_core=_rebuild_core(source=SUBSTITUTE),
            recorded_core=golden.core_package(),
        ),
        f"consumed package {golden.CORE}: package manifest digest mismatch",
    )


def test_a_stale_core_version_refuses(tmp_path: Path) -> None:
    _refused(
        golden.app(
            tmp_path,
            bound_core=_rebuild_core(version="0.9.0"),
            recorded_core=golden.core_package(),
        ),
        f"consumed package {golden.CORE}: package manifest digest mismatch",
    )


def _both(*path: str | int, value: Any) -> Spec:
    """The same false statement about the core in the manifest and in the closure."""
    return Spec(
        package=_set("consumed_packages", 0, *path, value=value),
        closure=_set("consumed_packages", 0, *path, value=value),
    )


def _add_twin(document: Doc) -> None:
    document["consumed_packages"].append(copy.deepcopy(document["consumed_packages"][0]))


SURFACE = ("capabilities", 0, "surfaces", 0)


@pytest.mark.parametrize(
    ("spec", "match"),
    [
        # Incompatible contracts, stated consistently by manifest and closure.
        (
            _both(*SURFACE, "contract_ref", value="urn:l9.synthetic-core:judge:2.0"),
            "not offered under the recorded contract",
        ),
        (
            _both(*SURFACE, "behavior_contract_digest", value="sha256:" + "4" * 64),
            "not offered under the recorded contract",
        ),
        (_both(*SURFACE, "surface", value="absent"), "not offered under the recorded contract"),
        (_both("capabilities", 0, "capability_ref", value="l9.x/y"), "is not of l9.x/y"),
        (_both("capabilities", value=[]), "consumes no capability"),
        (_both("distribution", value={"name": "l9-syn-core", "version": "2.0"}), "distribution is"),
        # The closure states something else than the subject's own manifest.
        (Spec(closure=_set("consumed_packages", value=[])), "are not the packages the subject was"),
        (Spec(closure=_add_twin), "ambiguous composition: product_ref"),
        (
            Spec(closure=_set("consumed_packages", 0, "dir", value="../..")),
            "relative and contained",
        ),
        (Spec(closure=_set("consumed_packages", 0, "note", value="x")), "fields must be exactly"),
        # The subject's own source carries the package it consumes.
        (Spec(extra_source={"l9_syn_core/__init__.py": ""}), "ambiguous composition"),
        # The witness index.
        (Spec(index=_set("port_evidence", value="runtime")), "starts no provider"),
        (Spec(index=_set("module", value="absent")), "is not a module of the bound suite"),
        (Spec(index=_set("closure_digest", value="sha256:" + "7" * 64)), "closure_digest is not"),
        (Spec(index=_set("cases", value=[])), "must not be empty"),
        (Spec(index=lambda d: d["cases"].pop()), "are not in the suite case table"),
        (Spec(index=lambda d: d["cases"].append(d["cases"][0])), "declared twice"),
    ],
)
def test_an_inexact_composition_refuses(tmp_path: Path, spec: Spec, match: str) -> None:
    _refused(golden.app(tmp_path, spec), match)


def test_a_suite_cannot_replace_the_import_guard(tmp_path: Path) -> None:
    path = golden.app(tmp_path)
    suite = path.parent / "suite"
    document = json.loads(path.read_text())
    (suite / "conftest.py").write_text("")
    document["suite_files"].append(
        {"path": "conftest.py", "sha256": sha256_file(suite / "conftest.py")}
    )
    path.write_text(json.dumps(document))
    _refused(path, "would replace the runner's own")


# ── the consumed package's own receipt ───────────────────────────────────────


@pytest.fixture
def core_receipt(tmp_path: Path, ledger: Callable[..., None]) -> tuple[Path, Doc]:
    receipt = _qualified_core(tmp_path / "core", ledger)
    path = tmp_path / "core-receipt.json"
    path.write_text(json.dumps(receipt))
    return path, receipt


def test_a_bound_core_receipt_is_recorded_and_verifies(
    tmp_path: Path, core_receipt: tuple[Path, Doc]
) -> None:
    path, own = core_receipt
    receipt = _run(golden.app(tmp_path / "app"), consumed_receipts=(path,))
    recorded = _outcome(receipt)["composition"]["consumed_packages"][0]["receipt"]
    assert recorded["receipt_identity"] == own["receipt_identity"]
    assert recorded["birth_passable"] is True
    assert "consumed package" not in _reasons(receipt)
    verify_consumed_receipts(receipt, [own])
    with pytest.raises(ReceiptInvalid, match="not the ones"):
        verify_consumed_receipts(receipt, [])


def test_a_core_receipt_that_is_not_birth_passable_blocks(tmp_path: Path) -> None:
    path = tmp_path / "core-receipt.json"
    path.write_text(json.dumps(_run(golden.core(tmp_path / "core"))))
    receipt = _run(golden.app(tmp_path / "app"), consumed_receipts=(path,))
    assert "its own receipt is not birth-passable" in _reasons(receipt)


def test_a_receipt_about_another_core_refuses(
    tmp_path: Path, core_receipt: tuple[Path, Doc]
) -> None:
    other = golden.app(tmp_path / "app", bound_core=_rebuild_core(source=SUBSTITUTE))
    _refused(other, "which the subject does not consume", consumed_receipts=(core_receipt[0],))


def test_two_receipts_for_one_core_refuse(tmp_path: Path, core_receipt: tuple[Path, Doc]) -> None:
    path, _ = core_receipt
    _refused(golden.app(tmp_path / "app"), "two receipts", consumed_receipts=(path, path))


def test_an_edited_core_receipt_refuses(tmp_path: Path, core_receipt: tuple[Path, Doc]) -> None:
    path, own = core_receipt
    _outcome(own)["birth_gate"]["reasons"] = ["edited"]
    path.write_text(json.dumps(own))
    _refused(golden.app(tmp_path / "app"), "core-receipt.json", consumed_receipts=(path,))


def test_a_core_receipt_nested_too_deeply_refuses(tmp_path: Path) -> None:
    path = tmp_path / "core-receipt.json"
    path.write_text("[" * 200_000)
    reason = "core-receipt.json: nested too deeply to be read"
    _refused(golden.app(tmp_path / "app"), reason, consumed_receipts=(path,))


# ── receipt @4: every derived statement is checked again ─────────────────────


@pytest.fixture(scope="module")
def composed(tmp_path_factory: pytest.TempPathFactory) -> Doc:
    return _run(golden.app(tmp_path_factory.mktemp("composed")))


def _resigned(receipt: Doc, mutate: golden.Mutate) -> Doc:
    """The receipt changed and re-identified, so only its content can give it away."""
    changed = copy.deepcopy(receipt)
    mutate(changed)
    changed["receipt_digest"] = body_digest(changed)
    changed["receipt_identity"] = IDENTITY_PREFIX + changed["receipt_digest"]
    return changed


def _drop_composed_code_digest(receipt: Doc) -> None:
    del receipt["producer_identity"]["composed_code_digest"]


OUTCOME = "observation_or_outcome"
COORDINATES = "governing_coordinates"


def test_the_composed_receipt_survives_re_identification(composed: Doc) -> None:
    verify_receipt(_resigned(composed, lambda _: None))


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        (_set("evidence_grade", value="canonical"), "canonical evidence_grade requires"),
        (_set(OUTCOME, "birth_gate", "reasons", value=["one reason"]), "birth_gate"),
        (_set(OUTCOME, "birth_gate", "birth_passable", value=True), "birth_gate"),
        (_set(OUTCOME, "composition", "consumed_packages", value=[]), "not derived from the case"),
        (
            _set(OUTCOME, "composition", "consumed_packages", 0, "imported_in_cases", value=9),
            "not derived from the case",
        ),
        (_set(OUTCOME, "runtime", "ports", value=[]), "not derived from the case"),
        (_set(OUTCOME, "runtime", "ports", 0, "runtime_verdict", value="pass"), "runtime_verdict"),
        (_set(OUTCOME, "runtime", "ports", 0, "exercised_by", value="provider"), "exercised_by"),
        (_set(COORDINATES, "required_conformance_classes", value=[]), "the archetype requires"),
        (
            _set(COORDINATES, "canonical_authority", "revision", value="1" * 40),
            "not a recorded admitted release",
        ),
        (_set(COORDINATES, "canonical_authority", "release", value=None), "not the recorded"),
        (_set("exact_subject_ref", "subject", "uncompiled_files", value=["x.py"]), "uncompiled"),
        (
            _set(
                "exact_subject_ref", "package", "modules", 0, "sha256", value="sha256:" + "8" * 64
            ),
            "not the bytes of the compiled package",
        ),
        (_set("exact_subject_ref", "package", "product_ref", value="l9.other"), "not the subject"),
        (_drop_composed_code_digest, "composed_code_digest"),
    ],
)
def test_a_composed_receipt_that_says_more_than_it_shows_is_invalid(
    composed: Doc, mutate: golden.Mutate, match: str
) -> None:
    with pytest.raises(ReceiptInvalid, match=match):
        verify_receipt(_resigned(composed, mutate))
