"""Compiler closures (``l9.conformance-closure/v1``) and the birth gate.

Every closure here is real compiler output (``testdata/compiled-closures/l9-state-711da68``,
regenerated and checked by ``scripts/regen_compiled_closure.py --check``), copied into a
temporary directory; refusal tests mutate the copy. The pytest/v2 case mechanics (outcome
record, JUnit cross-check) are covered by ``test_ir_v1.py``.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import fixture_ir_v2_golden
import pytest
import run_conformance

from l9_conformance import closure
from l9_conformance.digests import sha256_canonical, sha256_file
from l9_conformance.receipt import (
    BIRTH_GATE_RULE,
    IDENTITY_PREFIX,
    ReceiptInvalid,
    birth_gate,
    body_digest,
    verify_receipt,
)
from l9_conformance.runner import ClosureRunRequest, RunnerRefusal, RunRequest, run, run_closure

FIXTURE = Path(__file__).resolve().parents[1] / "testdata/compiled-closures/l9-state-711da68"
AUTHORITY_REVISION = "31b4f4f699becb1437b4804c308650bbad60c00e"
STATIC = ("obl.STATE-DOMAIN-001", "obl.STATE-PROVIDER-001", "obl.STATE-BIRTH-001")
EXTERNAL = ("obl.STATE-BUDGET-002",)
HARNESS = "src/l9_state_conformance_harness"


def _copy(dest: Path) -> tuple[Path, Path]:
    shutil.copytree(FIXTURE, dest)
    return dest / "closure" / "closure.json", dest / "product"


@pytest.fixture
def compiled(tmp_path: Path) -> tuple[Path, Path]:
    return _copy(tmp_path / "fixture")


def _request(closure_json: Path, product: Path, **overrides: Any) -> ClosureRunRequest:
    base: dict[str, Any] = {"closure_path": closure_json, "product_root": product}
    base.update(overrides)
    return ClosureRunRequest(**base)


@pytest.fixture(scope="module")
def receipt(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    closure_json, product = _copy(tmp_path_factory.mktemp("run") / "fixture")
    return run_closure(_request(closure_json, product))


def _closure_doc(closure_json: Path) -> dict[str, Any]:
    return json.loads(closure_json.read_text(encoding="utf-8"))


def _rewrite(closure_json: Path, mutate: Callable[[dict[str, Any]], None]) -> None:
    doc = _closure_doc(closure_json)
    mutate(doc)
    closure_json.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def _obligations(receipt: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {o["obligation_id"]: o for o in receipt["observation_or_outcome"]["obligations"]}


# ── a full run of the compiled closure ───────────────────────────────────────


def test_compiled_closure_yields_a_verifiable_candidate_rehearsal_receipt(
    receipt: dict[str, Any],
) -> None:
    verify_receipt(receipt)
    doc = _closure_doc(FIXTURE / "closure" / "closure.json")
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
    assert receipt["authority"] == {
        "grants_semantic_authority": False,
        "grants_execution_authority": False,
        "is_admission": False,
    }
    subject = receipt["exact_subject_ref"]
    assert subject["product_ref"] == "l9.state"
    assert subject["node_artifact"]["manifest_digest"] == doc["artifact_manifest_digest"]
    assert subject["implementation"]["source_revision"] == "711da68"
    coordinates = receipt["governing_coordinates"]
    assert coordinates["canonical_authority"] == {
        "repository": "Quantum-L9/.github",
        "revision": AUTHORITY_REVISION,
        "admitted": False,
    }
    assert coordinates["conformance_ir"]["digest"] == doc["ir_digest"]
    assert coordinates["fixture_ir"]["semantic_digest"] == doc["fixture_ir_digest"]
    closure_block = coordinates["conformance_closure"]
    assert closure_block["digest"] == sha256_file(FIXTURE / "closure" / "closure.json")
    assert closure_block["authority_status"] == "candidate_not_admitted"
    assert {s["ref"] for s in coordinates["semantic_source_digests"]} == {
        "l9.conformance-ir/v1",
        "l9.fixture-ir/v1",
        "l9.harness-surface/v1",
    }
    assert coordinates["profiles"] == []


def test_harness_is_bound_per_ruling_d5_with_the_closure_driver(receipt: dict[str, Any]) -> None:
    doc = _closure_doc(FIXTURE / "closure" / "closure.json")
    bound = receipt["governing_coordinates"]["harness"]
    assert bound["root"] == HARNESS
    assert bound["driver_ref"] == doc["driver_factory"]["driver"]
    files = {f["path"]: f["sha256"] for f in bound["files"]}
    assert set(files) == {
        f"{HARNESS}/{n}" for n in ("__init__.py", "controls.py", "driver.py", "observations.py")
    }
    assert files[doc["driver_factory"]["module_path"]] == doc["driver_factory"]["digest"]


def test_every_ir_obligation_is_reported_and_none_unresolved_is_executed(
    receipt: dict[str, Any],
) -> None:
    conformance_ir = json.loads((FIXTURE / "closure/conformance-ir.json").read_text())
    by_id = _obligations(receipt)
    assert list(by_id) == [o["id"] for o in conformance_ir["obligations"]]
    for source in conformance_ir["obligations"]:
        out = by_id[source["id"]]
        assert out["required"] is True
        assert out["verification_class"] == source["verification_class"]
        assert out["governing_laws"] == [
            {"law_ref": ref, "verification_class": source["verification_class"]}
            for ref in source["governing_refs"]
        ]
        if source["disposition"] == "unresolved":
            assert out["verdict"] == "unresolved"
            assert out["cases"] == []
        else:
            assert sorted(c["case_id"] for c in out["cases"]) == sorted(
                source["execution_plan"]["cases"]
            )


def test_compiled_node_cannot_import_the_harness_so_every_case_is_an_error(
    receipt: dict[str, Any],
) -> None:
    """The compiled node lacks l9_state/retention.py (PROVENANCE.md): evidence, never a pass.

    Every case's detail is the suite's own outcome record for exactly one selected test,
    which shows per-case selection and the outcome record are wired end to end.
    """
    cases = [c for o in _obligations(receipt).values() for c in o["cases"]]
    assert cases
    assert {c["verdict"] for c in cases} == {"error"}
    assert {c["detail"] for c in cases} == {"outcome record: error"}
    assert receipt["observation_or_outcome"]["overall_verdict"] == "error"


def test_state_birth_gate_is_not_passable_and_lists_open_evidence(
    receipt: dict[str, Any],
) -> None:
    gate = receipt["observation_or_outcome"]["birth_gate"]
    assert gate["birth_passable"] is False
    assert gate["rule"] == BIRTH_GATE_RULE
    assert [o["obligation_id"] for o in gate["open_evidence_obligations"]] == [
        o for o in _obligations(receipt) if o in (*STATIC, *EXTERNAL)
    ]
    assert any("verdict error" in r for r in gate["reasons"])
    # IR-unresolved fixture_replay obligations are never passable.
    assert any(
        r.startswith("obl.STATE-IDEMP-001: unresolved under a fixture_replay law")
        for r in gate["reasons"]
    )
    for oid in (*STATIC, *EXTERNAL):
        assert _obligations(receipt)[oid]["verdict"] == "unresolved"  # never rewritten


def _work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, product: bool = True) -> Path:
    """A fixed-layout work directory holding the compiled closure (and its product)."""
    work = tmp_path / "work"
    shutil.copytree(FIXTURE / "closure", work / "closure")
    if product:
        shutil.copytree(FIXTURE / "product", work / "product")
    monkeypatch.setattr(run_conformance, "WORK_DIR", work)
    return work


def test_cli_reads_the_fixed_work_dir_and_exits_non_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = _work(tmp_path, monkeypatch)
    (work / "receipt.json").write_text("stale\n")
    assert run_conformance.main([]) == 1
    receipt = json.loads((work / "receipt.json").read_text())
    verify_receipt(receipt)
    assert receipt["verification_basis"]["reproduction"] == run_conformance.REPRODUCTION


@pytest.mark.parametrize(
    "argv",
    [
        ["--closure", "closure.json"],  # no path is ever taken from argv
        ["--out", "receipt.json"],
        ["--timeout", "0"],
        ["--timeout", "nan"],
    ],
)
def test_cli_takes_no_paths_and_validates_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> None:
    work = _work(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as exc:
        run_conformance.main(argv)
    assert exc.value.code == 2
    assert not (work / "receipt.json").exists()


@pytest.mark.parametrize("product", [True, False])
def test_cli_refusal_leaves_no_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, product: bool
) -> None:
    work = _work(tmp_path, monkeypatch, product=product)
    if product:
        (work / "closure" / "closure.json").unlink()  # no closure
    (work / "receipt.json").write_text("stale\n")
    assert run_conformance.main([]) == 2
    assert not (work / "receipt.json").exists()


# ── fail closed: every binding the closure names ─────────────────────────────


def _refused(closure_json: Path, product: Path, match: str, **overrides: Any) -> None:
    request = _request(closure_json, product, **overrides)
    with pytest.raises(RunnerRefusal, match=match):
        run_closure(request)


def _set(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(doc: dict[str, Any]) -> None:
        doc[key] = value

    return mutate


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        # An uninterpretable schema. v2 is interpretable since ADR-002 (a dependency subject);
        # a node closure relabelled v2 refuses for the Node evidence it carries.
        (_set("schema", "l9.conformance-closure/v3"), "is not l9.conformance-closure/v1"),
        (_set("schema", "l9.conformance-closure/v2"), "Node artifact and Gate driver evidence"),
        (_set("suite_binding", "pytest/v1"), "suite_binding"),
        (_set("authority_status", "admitted"), "not interpretable"),
        (_set("ir_digest", "sha256:" + "0" * 64), "conformance IR digest mismatch"),
        (_set("fixture_ir_digest", "sha256:" + "0" * 64), "fixture_ir_digest is not"),
        (_set("artifact_manifest_digest", "sha256:" + "0" * 64), "manifest digest mismatch"),
        (_set("product_ref", "l9.other"), "product_ref"),
        (_set("ir", "../closure/conformance-ir.json"), "relative and contained"),
        (_set("authority_revision", "Quantum-L9/.github@main"), "authority_revision"),
        (_set("profile_refs", ["l9.fixture-profile/unknown@1"]), "profile_refs differ"),
        (_set("source_revision", ""), "source_revision"),
    ],
)
def test_closure_field_tampering_refuses(
    compiled: tuple[Path, Path], mutate: Callable[[dict[str, Any]], None], match: str
) -> None:
    closure_json, product = compiled
    _rewrite(closure_json, mutate)
    _refused(closure_json, product, match)


def test_suite_file_tampering_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    test_file = closure_json.parent / "suite" / "test_l9_conformance.py"
    test_file.write_text(test_file.read_text() + "\n# drift\n")
    _refused(closure_json, product, "rendered suite: digest mismatch")


def test_unbound_suite_file_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    (closure_json.parent / "suite" / "test_extra.py").write_text("def test_x():\n    pass\n")
    _refused(closure_json, product, "unbound files present")


def test_conformance_ir_byte_change_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    path = closure_json.parent / "conformance-ir.json"
    path.write_bytes(path.read_bytes() + b"\n")
    _refused(closure_json, product, "conformance IR digest mismatch")


def test_fixture_ir_semantic_change_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    path = closure_json.parent / "fixture-ir.json"
    doc = json.loads(path.read_text())
    doc["fixture_cases"].pop()
    path.write_text(json.dumps(doc))
    _refused(closure_json, product, "fixture IR digest mismatch")


def test_fixture_ir_reformatting_is_not_a_semantic_change(compiled: tuple[Path, Path]) -> None:
    """The closure binds the fixture IR's semantic digest, as the conformance IR does."""
    closure_json, _ = compiled
    path = closure_json.parent / "fixture-ir.json"
    before = sha256_canonical(json.loads(path.read_text()))
    path.write_text(json.dumps(json.loads(path.read_text()), indent=4))
    bound = closure.load(closure_json)
    assert bound.fixture_ir_digest == before
    assert closure.law_index(bound)["STATE-DOMAIN-001"] == "static_inspection"


# ── fixture IR payload schema (K2, Quantum-L9/.github#304, admitted v3.57.0) ────


def _set_fixture_ir_schema(closure_json: Path, schema: str) -> None:
    path = closure_json.parent / "fixture-ir.json"
    doc = json.loads(path.read_text())
    doc["schema"] = schema
    path.write_text(json.dumps(doc))


def _set_fixture_ir_binding(ref: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(doc: dict[str, Any]) -> None:
        if ref is None:
            del doc["schema_binding"]["schemas"]["fixture_ir"]
        else:
            doc["schema_binding"]["schemas"]["fixture_ir"]["ref"] = ref

    return mutate


def test_v1_fixture_ir_is_accepted_and_carried_unchanged(
    compiled: tuple[Path, Path], receipt: dict[str, Any]
) -> None:
    """v1 closures verify exactly as before: the schema the suite binding carries is v1."""
    closure_json, _ = compiled
    bound = closure.load(closure_json)
    assert closure.FIXTURE_IR_SCHEMA == "l9.fixture-ir/v1"
    assert closure.FIXTURE_IR_SCHEMA in closure.FIXTURE_IR_SCHEMAS
    assert bound.fixture_ir_schema_ref == "l9.fixture-ir/v1"
    assert closure.fixture_ir_schema(bound) == "l9.fixture-ir/v1"
    assert closure.suite_binding(bound).fixture_ir_ref == "l9.fixture-ir/v1"
    assert receipt["governing_coordinates"]["fixture_ir"]["ref"] == "l9.fixture-ir/v1"


@pytest.mark.parametrize(
    "schema", ["l9.fixture-ir/v0", "l9.fixture-ir/v9", "l9.fixture-ir", 1, None]
)
def test_uninterpretable_fixture_ir_schema_refuses(
    compiled: tuple[Path, Path], schema: Any
) -> None:
    closure_json, product = compiled
    _set_fixture_ir_schema(closure_json, schema)
    with pytest.raises(closure.ClosureRefused, match=r"fixture IR schema .* is not one of"):
        closure.law_index(closure.load(closure_json))
    _refused(closure_json, product, r"fixture IR schema .* is not one of")


@pytest.mark.parametrize(
    ("ref", "match"),
    [
        ("l9.fixture-ir/v9", r"schemas\.fixture_ir\.ref 'l9\.fixture-ir/v9' is not one of"),
        ("", r"schemas\.fixture_ir\.ref: expected non-empty string"),
        (None, r"schemas\.fixture_ir: expected mapping"),
    ],
)
def test_closure_must_bind_an_interpretable_fixture_ir_schema(
    compiled: tuple[Path, Path], ref: Any, match: str
) -> None:
    closure_json, product = compiled
    _rewrite(closure_json, _set_fixture_ir_binding(ref))
    _refused(closure_json, product, match)


def test_fixture_ir_schema_must_be_the_closure_binding_s(
    compiled: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """With two interpretable schemas, a fixture IR whose schema is not the one the closure
    binds refuses, in both directions (the second schema here is a test-only const)."""
    closure_json, product = compiled
    other = "l9.fixture-ir/test-only"
    monkeypatch.setattr(
        closure, "FIXTURE_IR_SCHEMAS", frozenset({closure.FIXTURE_IR_SCHEMA, other})
    )
    _set_fixture_ir_schema(closure_json, other)
    _refused(closure_json, product, rf"fixture IR schema {re.escape(other)} is not the closure")
    _rewrite(closure_json, _set_fixture_ir_binding(other))
    _set_fixture_ir_schema(closure_json, closure.FIXTURE_IR_SCHEMA)
    _refused(closure_json, product, r"fixture IR schema l9\.fixture-ir/v1 is not the closure")


def test_node_artifact_tampering_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    service = closure_json.parent / "node" / "src" / "l9_state" / "service.py"
    service.write_text(service.read_text() + "\n# drift\n")
    _refused(closure_json, product, "node artifact: digest mismatch")


def test_node_birth_artifact_tampering_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    readme = closure_json.parent / "node" / "README.md"
    readme.write_text(readme.read_text() + "\ndrift\n")
    _refused(closure_json, product, r"node artifact: digest mismatch for README\.md")


def test_driver_module_tampering_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    driver = product / HARNESS / "driver.py"
    driver.write_text(driver.read_text() + "\n# drift\n")
    _refused(closure_json, product, "driver module digest mismatch")


def test_missing_harness_refuses(compiled: tuple[Path, Path], tmp_path: Path) -> None:
    closure_json, _ = compiled
    empty = tmp_path / "empty-product"
    empty.mkdir()
    _refused(closure_json, empty, "harness root directory .* is missing")


def test_harness_symlink_refuses(compiled: tuple[Path, Path], tmp_path: Path) -> None:
    closure_json, product = compiled
    outside = tmp_path / "outside.py"
    outside.write_text("X = 1\n")
    (product / HARNESS / "extra.py").symlink_to(outside)
    _refused(closure_json, product, "symlink")


def test_harness_bytecode_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    (product / HARNESS / "__pycache__").mkdir()
    _refused(closure_json, product, "bytecode directory")


def test_driver_module_must_be_the_file_the_spec_imports(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled

    def mutate(doc: dict[str, Any]) -> None:
        doc["driver_factory"]["driver"] = "l9_state_conformance_harness.controls:create_driver"

    _rewrite(closure_json, mutate)
    _refused(closure_json, product, "is not the file")


def test_source_revision_must_match_the_closure(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    _refused(closure_json, product, "source revision mismatch", source_revision="0" * 40)


def test_planned_case_must_be_in_the_suite_case_table(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled

    def mutate(doc: dict[str, Any]) -> None:
        for o in doc["obligations"]:
            if o.get("execution_plan"):
                o["execution_plan"]["cases"][0] = "state.not.in.the.table"
                o["witnessed_by"][0] = "state.not.in.the.table"
                break

    _rebind_ir(closure_json, mutate)
    _refused(closure_json, product, "not in the suite case table")


def _rebind_ir(closure_json: Path, mutate: Callable[[dict[str, Any]], None]) -> None:
    """Edit the IR consistently: rewrite its bytes and re-bind its digest in the closure."""
    ir_path = closure_json.parent / "conformance-ir.json"
    doc = json.loads(ir_path.read_text())
    mutate(doc)
    ir_path.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n")
    _rewrite(closure_json, _set("ir_digest", sha256_file(ir_path)))


def test_ir_unresolved_list_must_cover_unresolved_obligations(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled

    def mutate(doc: dict[str, Any]) -> None:
        doc["unresolved"] = [u for u in doc["unresolved"] if u["obligation_ref"] not in STATIC]

    _rebind_ir(closure_json, mutate)
    _refused(closure_json, product, "not listed in ir.unresolved")


def test_ir_cannot_promote_a_static_inspection_obligation(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled

    def mutate(doc: dict[str, Any]) -> None:
        for o in doc["obligations"]:
            if o["id"] == STATIC[0]:
                o["disposition"] = "executable"
        doc["unresolved"] = [u for u in doc["unresolved"] if u["obligation_ref"] != STATIC[0]]

    _rebind_ir(closure_json, mutate)
    _refused(closure_json, product, "executable requires fixture_replay")


def test_ir_cannot_relabel_a_law_verification_class(compiled: tuple[Path, Path]) -> None:
    """An obligation's class is its law's; relabelling one to dodge the birth gate refuses."""
    closure_json, product = compiled

    def mutate(doc: dict[str, Any]) -> None:
        for o in doc["obligations"]:
            if o["id"] == "obl.STATE-IDEMP-001":
                o["verification_class"] = "static_inspection"
                o.pop("execution_plan", None)

    _rebind_ir(closure_json, mutate)
    _refused(closure_json, product, "is not its law STATE-IDEMP-001's fixture_replay")


def test_bare_v1_ir_needs_its_closure_or_a_suite_binding(compiled: tuple[Path, Path]) -> None:
    closure_json, _ = compiled
    doc = _closure_doc(closure_json)
    base = closure_json.parent
    request = RunRequest(
        ir_path=base / doc["ir"],
        ir_digest=doc["ir_digest"],
        fixture_ir_path=base / doc["fixture_ir"],
        suite_dir=base / doc["suite_dir"],
        artifact_dir=base / doc["artifact_dir"],
        artifact_manifest_path=base / doc["artifact_manifest"],
        artifact_manifest_digest=doc["artifact_manifest_digest"],
        source_revision=doc["source_revision"],
    )
    with pytest.raises(RunnerRefusal, match="requires a digest-bound suite binding"):
        run(request)


def test_receipt_birth_gate_is_re_derived(receipt: dict[str, Any]) -> None:
    """A correctly sealed receipt whose birth gate is not its obligations' is refused."""
    forged = json.loads(json.dumps(receipt))
    forged["observation_or_outcome"]["birth_gate"]["birth_passable"] = True
    body = {k: v for k, v in forged.items() if k not in ("receipt_identity", "receipt_digest")}
    forged["receipt_digest"] = body_digest(body)
    forged["receipt_identity"] = IDENTITY_PREFIX + forged["receipt_digest"]
    with pytest.raises(ReceiptInvalid, match="birth_gate"):
        verify_receipt(forged)


# ── the birth-gate rule (CTO ruling) ──────────────────────────────────────────


def _ob(oid: str, verdict: str, *classes: str | None) -> dict[str, Any]:
    entry: dict[str, Any] = {"obligation_id": oid, "verdict": verdict}
    if classes:
        entry["governing_laws"] = [
            {"law_ref": f"{oid}-L{i}", "verification_class": c} for i, c in enumerate(classes)
        ]
    return entry


def test_birth_gate_passes_with_only_static_and_external_evidence_open() -> None:
    gate = birth_gate(
        [
            _ob("a", "pass", "fixture_replay"),
            _ob("s", "unresolved", "static_inspection"),
            _ob("e", "unresolved", "external_runtime_evidence"),
        ]
    )
    assert gate["birth_passable"] is True
    assert gate["reasons"] == []
    assert [o["obligation_id"] for o in gate["open_evidence_obligations"]] == ["s", "e"]


@pytest.mark.parametrize(
    ("obligation", "reason"),
    [
        (_ob("f", "fail", "fixture_replay"), "f: verdict fail"),
        (_ob("x", "error", "fixture_replay"), "x: verdict error"),
        (_ob("u", "unresolved", "fixture_replay"), "u: unresolved under a fixture_replay law"),
        (_ob("n", "unresolved", None), "n: unresolved and not mapped"),
        (_ob("m", "unresolved"), "m: unresolved and not mapped"),
        (
            _ob("mix", "unresolved", "static_inspection", "fixture_replay"),
            "mix: unresolved under a fixture_replay/static_inspection law",
        ),
    ],
)
def test_birth_gate_refuses(obligation: dict[str, Any], reason: str) -> None:
    gate = birth_gate([_ob("ok", "pass", "fixture_replay"), obligation])
    assert gate["birth_passable"] is False
    assert len(gate["reasons"]) == 1
    assert gate["reasons"][0].startswith(reason)


def test_birth_gate_with_no_obligations_is_not_passable() -> None:
    assert birth_gate([])["birth_passable"] is False


# ── l9.fixture-ir/v2 (K2, Quantum-L9/.github v3.57.0 admitted, main f2e8d0a) ──

V2_CASE = fixture_ir_v2_golden.CASE_ID
V2_LITERAL = fixture_ir_v2_golden.IDEMPOTENCY_KEY


@pytest.fixture
def compiled_v2(tmp_path: Path) -> tuple[Path, Path]:
    return fixture_ir_v2_golden.assemble(tmp_path / "fixture-v2")


@pytest.fixture(scope="module")
def receipt_v2(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    closure_json, product = fixture_ir_v2_golden.assemble(tmp_path_factory.mktemp("v2") / "f")
    return run_closure(_request(closure_json, product))


def test_v2_golden_overlay_is_derived_byte_identically(tmp_path: Path) -> None:
    fixture_ir_v2_golden.derive(tmp_path)
    for rel in fixture_ir_v2_golden.CHANGED:
        assert (tmp_path / rel).read_bytes() == (fixture_ir_v2_golden.OVERLAY / rel).read_bytes()


def test_v2_golden_pins_the_candidate_schema_bytes() -> None:
    schema = fixture_ir_v2_golden.SCHEMA_FILE
    assert sha256_file(schema) == (
        "sha256:e513d69947877ac90c1d533f080ec80ecf87ec6ddf901ffd7e4d733ef5e3550f"
    )
    text = schema.read_text(encoding="utf-8")
    assert "artifact_id: l9.schema/fixture-ir@2\n" in text
    assert "successor_of: l9.schema/fixture-ir@1\n" in text
    assert "    const: l9.fixture-ir/v2\n" in text
    assert text.count("idempotency_key:\n") == 4
    doc = _closure_doc(fixture_ir_v2_golden.OVERLAY / "closure.json")
    assert doc["schema_binding"]["schemas"]["fixture_ir"] == {
        "digest": sha256_file(schema),
        "ref": closure.FIXTURE_IR_V2_SCHEMA,
    }


def test_v1_golden_closure_is_unchanged_by_v2() -> None:
    """The v2 golden is an overlay; the v1 compiler closure keeps its own v1 bytes."""
    v1 = fixture_ir_v2_golden.V1 / "closure"
    assert json.loads((v1 / "fixture-ir.json").read_text())["schema"] == "l9.fixture-ir/v1"
    assert sha256_file(v1 / "closure.json") != sha256_file(
        fixture_ir_v2_golden.OVERLAY / "closure.json"
    )
    assert V2_LITERAL not in (v1 / "fixture-ir.json").read_text()


def test_v2_closure_is_accepted_and_carries_its_own_schema(compiled_v2: tuple[Path, Path]) -> None:
    closure_json, _ = compiled_v2
    bound = closure.load(closure_json)
    assert bound.fixture_ir_schema_ref == "l9.fixture-ir/v2"
    assert closure.fixture_ir_schema(bound) == "l9.fixture-ir/v2"
    assert closure.suite_binding(bound).fixture_ir_ref == "l9.fixture-ir/v2"
    assert closure.law_index(bound) == closure.law_index(
        closure.load(FIXTURE / "closure/closure.json")
    )


def test_v2_closure_yields_a_verifiable_receipt_with_the_same_coverage(
    receipt: dict[str, Any], receipt_v2: dict[str, Any]
) -> None:
    """Same obligations and verdicts as the v1 run: the case is kept, coverage is not reduced."""
    verify_receipt(receipt_v2)
    assert receipt_v2["evidence_grade"] == "candidate_authority_rehearsal"
    coordinates = receipt_v2["governing_coordinates"]
    assert coordinates["fixture_ir"]["ref"] == "l9.fixture-ir/v2"
    sources = {s["ref"]: s["digest"] for s in coordinates["semantic_source_digests"]}
    assert sources["l9.fixture-ir/v2"] == sha256_file(fixture_ir_v2_golden.SCHEMA_FILE)
    assert "l9.fixture-ir/v1" not in sources

    def verdicts(r: dict[str, Any]) -> dict[str, str]:
        return {oid: o["verdict"] for oid, o in _obligations(r).items()}

    assert verdicts(receipt_v2) == verdicts(receipt)


_RECORDING_DRIVER = """
import json, sys
sys.path.insert(0, sys.argv[1])
import test_l9_conformance as suite

class Recorder:
    calls = []
    def interface_action(self, operation, request, context):
        self.calls.append({"operation": operation, "context": context})
        return {}
    def result_contract(self, operation, result):
        return None

driver = Recorder()
suite._when(driver, suite._CASES[sys.argv[2]], {}, {})
print(json.dumps(driver.calls))
"""


def test_v2_idempotency_key_reaches_the_driver_through_the_bound_suite(
    compiled_v2: tuple[Path, Path], tmp_path: Path
) -> None:
    """The runner never reads context; the bound pytest/v2 suite hands the step's context,
    idempotency_key included, verbatim to driver.interface_action (the existing contract)."""
    closure_json, _ = compiled_v2
    script = tmp_path / "record.py"
    script.write_text(_RECORDING_DRIVER, encoding="utf-8")
    out = subprocess.run(
        [sys.executable, "-I", str(script), str(closure_json.parent / "suite"), V2_CASE],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
    )
    calls = json.loads(out.stdout)
    assert calls == [
        {
            "operation": "state.create",
            "context": {
                "budget_ms": 30000,
                "idempotency_key": V2_LITERAL,
                "principal_ref": "agent-a",
                "tenant_ref": "tenant-a",
            },
        }
    ]


def _v2_fixture(closure_json: Path) -> tuple[Path, dict[str, Any]]:
    path = closure_json.parent / "fixture-ir.json"
    return path, json.loads(path.read_text())


def _holder(doc: dict[str, Any], position: str) -> dict[str, Any]:
    """The first fixture-IR member at ``position`` that carries an invocation context."""
    for case in doc["fixture_cases"]:
        if position == "when" and "context" in case["when"]:
            return case["when"]
        candidates = {
            "given": case.get("given", {}).get("steps", []),
            "when.steps": case["when"].get("steps", []),
            "observations": case["expect"].get("observations", []),
        }.get(position, [])
        for member in candidates:
            if "context" in member:
                return member
    raise AssertionError(f"no context at {position}")


@pytest.mark.parametrize("position", ["given", "when", "when.steps", "observations"])
@pytest.mark.parametrize("value", [7, "", {"$from": {"step": "g1", "path": "operation_id"}}, None])
def test_v2_idempotency_key_must_be_a_non_empty_string_literal(
    compiled_v2: tuple[Path, Path], position: str, value: Any
) -> None:
    closure_json, product = compiled_v2
    path, doc = _v2_fixture(closure_json)
    _holder(doc, position)["context"]["idempotency_key"] = value
    path.write_text(json.dumps(doc))
    with pytest.raises(closure.ClosureRefused, match=r"idempotency_key: expected non-empty string"):
        closure.law_index(closure.load(closure_json))
    _refused(closure_json, product, r"idempotency_key: expected non-empty string")


@pytest.mark.parametrize("position", ["given", "when", "when.steps", "observations"])
def test_v2_idempotency_key_is_accepted_at_every_declared_position(
    compiled_v2: tuple[Path, Path], position: str
) -> None:
    closure_json, _ = compiled_v2
    path, doc = _v2_fixture(closure_json)
    _holder(doc, position)["context"]["idempotency_key"] = "op.any"
    path.write_text(json.dumps(doc))
    assert closure.law_index(closure.load(closure_json))


def test_v2_without_any_idempotency_key_is_accepted(compiled_v2: tuple[Path, Path]) -> None:
    """The term is optional (candidate P2)."""
    closure_json, _ = compiled_v2
    path, doc = _v2_fixture(closure_json)
    for case in doc["fixture_cases"]:
        case["when"].get("context", {}).pop("idempotency_key", None)
    path.write_text(json.dumps(doc))
    assert V2_LITERAL not in path.read_text()
    assert closure.law_index(closure.load(closure_json))


@pytest.mark.parametrize(
    ("document_schema", "binding_ref", "match"),
    [
        ("l9.fixture-ir/v1", None, r"l9\.fixture-ir/v1 is not the closure schema binding's"),
        (None, "l9.fixture-ir/v1", r"l9\.fixture-ir/v2 is not the closure schema binding's"),
    ],
)
def test_v2_document_and_binding_must_agree(
    compiled_v2: tuple[Path, Path], document_schema: str | None, binding_ref: str | None, match: str
) -> None:
    """A v1 document under a v2 binding, or a v2 document under a v1 binding, refuses (N4)."""
    closure_json, product = compiled_v2
    if document_schema is not None:
        _set_fixture_ir_schema(closure_json, document_schema)
    if binding_ref is not None:
        _rewrite(closure_json, _set_fixture_ir_binding(binding_ref))
    _refused(closure_json, product, match)
