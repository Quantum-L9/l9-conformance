"""Dependency closures (``l9.conformance-closure/v2``, ``local-call/v2``; ADR-002, issue #13).

The closure is the synthetic golden built by ``dependency_closure_golden.py``; a variant is a
mutated :class:`Spec` rebuilt in a temporary directory, so every digest in it is genuine and a
refusal is caused by the mutation alone. Nothing here is compiler output or L9 law.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import dependency_closure_golden as golden
import pytest

from l9_conformance import closure, ir_v1
from l9_conformance.composed import authority
from l9_conformance.digests import file_set_digest, sha256_canonical, sha256_file
from l9_conformance.local_call import test_l9_local_call as executor
from l9_conformance.receipt import (
    BIRTH_GATE_RULE_COVERAGE,
    IDENTITY_PREFIX,
    NO_PROFILE_OBLIGATION,
    SCHEMA_ID_V3,
    ReceiptInvalid,
    body_digest,
    verify_receipt,
)
from l9_conformance.runner import (
    CATALOG_INDEX,
    ClosureRunRequest,
    RunnerRefusal,
    run_closure,
    run_work_dir,
)

Mutate = Callable[[golden.Spec], None]
COUNT_CASE = "summarize.counts_words"
TWICE_CASE = "summarize.normalizing_twice_changes_nothing"
REJECT_CASE = "summarize.rejects_a_request_without_text"


def _build(tmp_path: Path, mutate: Mutate | None = None) -> Path:
    spec = golden.default()
    if mutate is not None:
        mutate(spec)
    golden.build(tmp_path / "built", spec)
    return tmp_path / "built"


def _request(root: Path, **overrides: Any) -> ClosureRunRequest:
    base: dict[str, Any] = {
        "closure_path": root / "closure" / "closure.json",
        "product_root": root / "absent-product",  # a dependency run reads no product root
        "catalog_index": golden.catalog_index(root),
    }
    base.update(overrides)
    return ClosureRunRequest(**base)


def _run(tmp_path: Path, mutate: Mutate | None = None) -> dict[str, Any]:
    return run_closure(_request(_build(tmp_path, mutate)))


def _refused(tmp_path: Path, mutate: Mutate, match: str) -> None:
    with pytest.raises(RunnerRefusal, match=match):
        _run(tmp_path, mutate)


def _obligations(receipt: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {o["obligation_id"]: o for o in receipt["observation_or_outcome"]["obligations"]}


def _case(spec: golden.Spec, case_id: str) -> dict[str, Any]:
    return next(c for c in spec.cases if c["id"] == case_id)


def _verdict(receipt: dict[str, Any], case_id: str) -> tuple[str, str]:
    for obligation in receipt["observation_or_outcome"]["obligations"]:
        for case in obligation["cases"]:
            if case["case_id"] == case_id:
                return case["verdict"], case["detail"]
    raise AssertionError(f"{case_id} not in receipt")


# ── the golden closure ───────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def receipt(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("golden") / "copy"
    shutil.copytree(golden.GOLDEN, root)
    return run_closure(_request(root))


def test_committed_golden_is_the_builder_s_output(tmp_path: Path) -> None:
    golden.build(tmp_path / "rebuilt")
    assert golden.tree(tmp_path / "rebuilt") == golden.tree(golden.GOLDEN)


def test_golden_loads_as_a_dependency_closure() -> None:
    loaded = closure.load(golden.GOLDEN / "closure" / "closure.json")
    assert loaded.schema == closure.CLOSURE_SCHEMA_V2
    assert loaded.subject_kind == closure.SUBJECT_DEPENDENCY
    assert loaded.suite_binding == "local-call/v2"
    assert loaded.driver is None
    assert [(s.profile_ref, s.ref) for s in loaded.fixture_case_sets] == [
        (golden.PROFILE, golden.FIXTURE_SET_REF)
    ]


def test_golden_runs_and_every_behavioural_case_passes(receipt: dict[str, Any]) -> None:
    verify_receipt(receipt)
    assert receipt["schema"] == SCHEMA_ID_V3
    outcome = receipt["observation_or_outcome"]
    assert outcome["overall_verdict"] == "pass"
    by_id = _obligations(receipt)
    assert list(by_id) == [f"obl.{law}" for law in golden.LAWS]
    for obligation in by_id.values():
        assert obligation["verdict"] == "pass"
        assert obligation["verification_class"] == "fixture_replay"
        assert [c["verdict"] for c in obligation["cases"]] == ["pass"]
    # The multi-step case and the negative-outcome case each ran to a verdict of their own.
    assert _verdict(receipt, TWICE_CASE) == ("pass", "outcome record: pass")
    assert _verdict(receipt, REJECT_CASE) == ("pass", "outcome record: pass")
    assert outcome["birth_gate"] == {
        "birth_passable": True,
        "reasons": [],
        "open_evidence_obligations": [],
        "rule": BIRTH_GATE_RULE_COVERAGE,
    }
    assert "qualifications" not in outcome
    # Candidate authority, unpublished profile: evidence only, never canonical.
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
    assert receipt["authority"]["is_admission"] is False


def test_receipt_names_the_dependency_subject_and_no_node_or_harness(
    receipt: dict[str, Any],
) -> None:
    doc = json.loads((golden.GOLDEN / "closure/closure.json").read_text(encoding="utf-8"))
    subject = receipt["exact_subject_ref"]
    assert "node_artifact" not in subject
    assert subject["subject"]["kind"] == "dependency"
    assert subject["subject"]["manifest_schema"] == "l9-conformance/source-subject-manifest@0"
    assert subject["subject"]["manifest_digest"] == doc["subject"]["manifest_digest"]
    assert subject["subject"]["packages"] == [golden.PACKAGE]
    assert {f["path"] for f in subject["subject"]["files"]} == {
        f"{golden.PACKAGE}/__init__.py",
        f"{golden.PACKAGE}/api.py",
    }
    assert subject["implementation"]["source_revision"] == golden.SOURCE_REVISION
    coordinates = receipt["governing_coordinates"]
    assert "harness" not in coordinates
    assert coordinates["conformance_closure"]["schema"] == "l9.conformance-closure/v2"
    assert coordinates["conformance_closure"]["suite_binding"] == "local-call/v2"
    assert coordinates["conformance_closure"]["digest"] == sha256_file(
        golden.GOLDEN / "closure/closure.json"
    )
    assert coordinates["rendered_suite"]["files"] == doc["suite_files"]
    limitations = receipt["verification_basis"]["isolation"]["limitations"]
    assert any("executor's own process" in text for text in limitations)


def test_receipt_binds_the_runner_s_own_executor(receipt: dict[str, Any]) -> None:
    bound = receipt["governing_coordinates"]["suite_executor"]
    shipped = Path(executor.__file__)
    assert bound["binding"] == "local-call/v2"
    assert bound["files"] == [
        {"path": ir_v1.LOCAL_CALL_EXECUTOR_FILE, "sha256": sha256_file(shipped)}
    ]
    assert bound["digest"] == file_set_digest(bound["files"])


def test_receipt_records_what_the_profile_requires(receipt: dict[str, Any]) -> None:
    doc = json.loads((golden.GOLDEN / "closure/closure.json").read_text(encoding="utf-8"))
    assert receipt["governing_coordinates"]["profile_coverage"] == [
        {
            "ref": golden.PROFILE,
            "declared_obligations": 3,
            "law_refs": list(golden.LAWS),
            "product_fixture_set": {
                "ref": golden.FIXTURE_SET_REF,
                "digest": doc["fixture_case_sets"][0]["fixture_case_digest"],
            },
        }
    ]
    assert doc["fixture_case_sets"][0]["fixture_case_digest"] == sha256_file(
        golden.GOLDEN / golden.FIXTURE_SET_PATH
    )


def _resealed(receipt: dict[str, Any], mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    forged = json.loads(json.dumps(receipt))
    mutate(forged)
    forged["receipt_digest"] = body_digest(forged)
    forged["receipt_identity"] = IDENTITY_PREFIX + forged["receipt_digest"]
    return forged


def test_a_resealed_receipt_cannot_drop_or_invent_profile_coverage(
    receipt: dict[str, Any],
) -> None:
    def drop(forged: dict[str, Any]) -> None:
        entry = forged["governing_coordinates"]["profile_coverage"][0]
        entry["law_refs"], entry["declared_obligations"] = [], 0

    with pytest.raises(ReceiptInvalid, match="birth_gate is not derived"):
        verify_receipt(_resealed(receipt, drop))

    def invent(forged: dict[str, Any]) -> None:
        entry = forged["governing_coordinates"]["profile_coverage"][0]
        entry["law_refs"].append("SYN-INVENTED-001")
        entry["declared_obligations"] += 1

    with pytest.raises(ReceiptInvalid, match="govern no recorded obligation"):
        verify_receipt(_resealed(receipt, invent))

    def unlist(forged: dict[str, Any]) -> None:
        forged["governing_coordinates"]["profile_coverage"] = []

    with pytest.raises(ReceiptInvalid, match="does not list exactly the bound profiles"):
        verify_receipt(_resealed(receipt, unlist))


def test_cli_runs_a_dependency_closure_without_a_product_directory(tmp_path: Path) -> None:
    work = tmp_path / "work"
    shutil.copytree(golden.GOLDEN, work)

    def run_with_test_catalog(request: ClosureRunRequest) -> dict[str, Any]:
        return run_closure(_request(work, timeout_seconds=request.timeout_seconds))

    assert not (work / "product" / "src").exists()
    assert run_work_dir(work, 60.0, "test", run_with_test_catalog) == 0
    written = json.loads((work / "receipt.json").read_text(encoding="utf-8"))
    verify_receipt(written)
    assert written["schema"] == SCHEMA_ID_V3


# ── Gate and Node evidence is refused for a dependency subject ───────────────


def _override(key: str, value: Any) -> Mutate:
    def mutate(spec: golden.Spec) -> None:
        spec.closure_overrides[key] = value

    return mutate


@pytest.mark.parametrize(
    "key",
    ["driver_factory", "artifact_dir", "artifact_manifest", "artifact_manifest_digest"],
)
def test_node_artifact_or_gate_driver_evidence_refuses(tmp_path: Path, key: str) -> None:
    _refused(tmp_path, _override(key, "node"), rf"closure\.{key}: Node artifact and Gate driver")


def test_a_fixture_ir_declaring_gate_actions_refuses(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.gate_actions.append(
            {
                "action_ref": "synthetic.summarize",
                "request_contract_ref": "urn:synthetic:Request:1.0",
                "result_contract_ref": "urn:synthetic:Result:1.0",
                "effect_class": "read_observation",
            }
        )

    _refused(tmp_path, mutate, "declares Gate actions for a dependency subject")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("context", {"tenant_ref": "t", "principal_ref": "p"}),
        ("kind", "interface_action"),
        ("operation", "state.create"),
    ],
)
def test_a_gate_shaped_step_refuses(tmp_path: Path, field: str, value: Any) -> None:
    def mutate(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)["calls"][0][field] = value

    _refused(tmp_path, mutate, rf"unknown fields \['{field}'\]; local-call/v2 carries in-process")


@pytest.mark.parametrize("field", ["given", "when", "expect", "observations"])
def test_a_gate_shaped_case_refuses(tmp_path: Path, field: str) -> None:
    def mutate(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)[field] = {}

    _refused(tmp_path, mutate, rf"unknown fields \['{field}'\]")


def test_a_node_manifest_is_not_a_dependency_subject(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.manifest.clear()
        spec.manifest["schema"] = "l9-conformance/synthetic-node-manifest@0"

    _refused(tmp_path, mutate, "a dependency subject is bound source, never a node artifact")


def test_subject_kind_must_be_dependency(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.closure_overrides["subject"] = {
            "kind": "node",
            "dir": "subject",
            "manifest": "subject-manifest.yaml",
            "manifest_digest": "sha256:" + "0" * 64,
        }

    _refused(tmp_path, mutate, r"subject\.kind 'node' is not dependency")


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        (_override("suite_binding", "pytest/v2"), "suite_binding is not local-call/v2"),
        (_override("subject", None), r"closure\.subject: expected mapping"),
        (_override("fixture_case_sets", None), r"closure\.fixture_case_sets: expected list"),
        (_override("unexpected", 1), r"unknown fields \['unexpected'\]"),
        (_override("schema", "l9.conformance-closure/v9"), "is not l9.conformance-closure/v1"),
        (_override("source_revision", "other/repo@" + "1" * 40), "source_revision"),
        (_override("authority_status", "approved"), "is not interpretable"),
        # ADR-003: ``admitted`` is a claim the recorded releases have to support.
        (_override("authority_status", "admitted"), "schema_binding.authority_status differs"),
    ],
)
def test_closure_field_tampering_refuses(tmp_path: Path, mutate: Mutate, match: str) -> None:
    _refused(tmp_path, mutate, match)


def test_a_surface_outside_the_bound_subject_refuses(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.surfaces[golden.SURFACE] = "json:loads"

    _refused(tmp_path, mutate, "is outside the bound subject packages")


def test_qualifiers_are_not_defined_for_a_dependency_subject(tmp_path: Path) -> None:
    root = _build(tmp_path)
    with pytest.raises(RunnerRefusal, match="no qualifier is defined for a dependency subject"):
        run_closure(_request(root, qualify=True))


# ── bound bytes ──────────────────────────────────────────────────────────────


def test_subject_tampering_refuses(tmp_path: Path) -> None:
    root = _build(tmp_path)
    api = root / "closure/subject" / golden.PACKAGE / "api.py"
    api.write_text(api.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    with pytest.raises(RunnerRefusal, match=r"digest mismatch for l9_synthetic_dep/api\.py"):
        run_closure(_request(root))


def test_unbound_subject_file_refuses(tmp_path: Path) -> None:
    root = _build(tmp_path)
    (root / "closure/subject" / golden.PACKAGE / "extra.py").write_text("X = 1\n")
    with pytest.raises(RunnerRefusal, match="unbound files present"):
        run_closure(_request(root))


def test_case_table_tampering_refuses(tmp_path: Path) -> None:
    root = _build(tmp_path)
    table = root / "closure/suite/l9_local_call_cases.json"
    table.write_text(table.read_text(encoding="utf-8").replace('"ok"', '"OK"'), encoding="utf-8")
    with pytest.raises(RunnerRefusal, match=r"digest mismatch for l9_local_call_cases\.json"):
        run_closure(_request(root))


def test_a_peer_supplied_test_module_refuses(tmp_path: Path) -> None:
    root = _build(tmp_path)
    (root / "closure/suite" / ir_v1.LOCAL_CALL_EXECUTOR_FILE).write_text("def test_case(): pass\n")
    with pytest.raises(RunnerRefusal, match="unbound files present"):
        run_closure(_request(root))


# ── case table shape ─────────────────────────────────────────────────────────


def _first_assertion(spec: golden.Spec) -> dict[str, Any]:
    return _case(spec, COUNT_CASE)["assertions"][0]


def _table_mutations() -> list[tuple[Mutate, str]]:
    def set_table(key: str, value: Any) -> Mutate:
        def mutate(spec: golden.Spec) -> None:
            spec.table_extra[key] = value

        return mutate

    def on_assertion(**fields: Any) -> Mutate:
        def mutate(spec: golden.Spec) -> None:
            assertion = _first_assertion(spec)
            for key, value in fields.items():
                if value is None:
                    assertion.pop(key, None)
                else:
                    assertion[key] = value

        return mutate

    def later_from(spec: golden.Spec) -> None:
        case = _case(spec, TWICE_CASE)
        case["setup"][0]["request"] = {"text": {"$from": {"step": "second", "path": "x"}}}

    def unknown_law(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)["source_law_refs"] = ["SYN-INVENTED-001"]

    def no_assertions(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)["assertions"] = []

    def duplicate_case(spec: golden.Spec) -> None:
        spec.cases.append(json.loads(json.dumps(_case(spec, COUNT_CASE))))

    def precondition_on_a_call(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)["calls"][0]["precondition"] = {"outcome": "ok"}

    def unknown_surface(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)["calls"][0]["surface"] = "other"

    def unresolved_without_reason(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)["disposition"] = "unresolved"

    observed_self = {"$observed": {"step": "call", "path": "outcome"}}
    return [
        (set_table("binding", "local-call/v1"), "binding is not local-call/v2"),
        (set_table("call_convention", "keyword_arguments"), "call_convention is not"),
        (set_table("product_ref", "l9.other"), "product_ref is not the closure product"),
        (set_table("closure_digest", "sha256:" + "0" * 64), "closure_digest"),
        (set_table("surfaces", {"summarize": "not a target"}), "is not module:callable"),
        (set_table("bindings", {}), r"unknown fields \['bindings'\]"),
        (on_assertion(predicate="result_contract_is"), "is unresolved, never executable"),
        (on_assertion(predicate="count_where"), "is unresolved, never executable"),
        (on_assertion(operand=None), "equals takes an operand"),
        (on_assertion(predicate="is_present"), "is_present takes no operand"),
        (on_assertion(step="nowhere"), "is not a step of the case"),
        (on_assertion(law_ref="SYN-REJECT-001"), "not one of the case's source_law_refs"),
        (on_assertion(operand=observed_self), "names the assertion's own target value"),
        (on_assertion(operand={"$from": {"step": "call", "path": ""}}), r"exactly \{\$observed"),
        (on_assertion(predicate="includes", operand=observed_self), "only in a relational"),
        (on_assertion(target={"kind": "step"}), r"unknown fields \['target'\]"),
        (later_from, "is not an earlier step of the case"),
        (unknown_law, "must be non-empty laws of the fixture IR law_index"),
        (no_assertions, "at least one call and assertion"),
        (duplicate_case, "is declared twice"),
        (precondition_on_a_call, r"unknown fields \['precondition'\]"),
        (unknown_surface, "is not a bound surface"),
        (unresolved_without_reason, r"blocked_by: expected list"),
    ]


@pytest.mark.parametrize(("mutate", "match"), _table_mutations())
def test_malformed_case_table_refuses(tmp_path: Path, mutate: Mutate, match: str) -> None:
    _refused(tmp_path, mutate, match)


def test_a_planned_case_must_be_in_the_case_table(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.cases.remove(_case(spec, REJECT_CASE))

    _refused(tmp_path, mutate, "are not in the suite case table")


# ── no false pass: profile coverage ──────────────────────────────────────────


def test_an_ir_that_omits_a_profile_obligation_refuses(tmp_path: Path) -> None:
    """The profile carries three laws; an IR that plans two would otherwise still pass."""

    def mutate(spec: golden.Spec) -> None:
        spec.obligations.pop()

    _refused(
        tmp_path,
        mutate,
        f"profile {golden.PROFILE} carries an obligation under {golden.LAW_REJECT} that no "
        "conformance IR obligation governs",
    )


def test_an_ir_cannot_meet_a_profile_obligation_under_another_class(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.profile_obligations[0] = (golden.LAW_COUNT, "static_inspection")

    _refused(tmp_path, mutate, f"verifies {golden.LAW_COUNT} by static_inspection")


def test_an_unreadable_profile_obligation_refuses(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.profile_obligations[0] = (golden.LAW_COUNT, "unresolved")

    _refused(tmp_path, mutate, "has no interpretable law_ref and verification_class")


def test_the_closure_must_be_lowered_from_the_fixture_set_the_profile_pins(
    tmp_path: Path,
) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.declared_fixture_digest = "sha256:" + "9" * 64

    _refused(tmp_path, mutate, "pins product fixture set")


def test_a_profile_that_pins_no_set_for_the_product_refuses(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.profile_pins_product = "l9.another-product"

    _refused(tmp_path, mutate, f"pins 0 product fixture sets for {golden.PRODUCT}")


def test_an_obligation_free_profile_never_makes_a_run_birth_passable(tmp_path: Path) -> None:
    """Every case passes, yet a profile that requires nothing proves nothing (core@1's shape)."""

    def mutate(spec: golden.Spec) -> None:
        spec.profile_obligations.clear()

    receipt = _run(tmp_path, mutate)
    verify_receipt(receipt)
    outcome = receipt["observation_or_outcome"]
    assert outcome["overall_verdict"] == "pass"
    assert outcome["birth_gate"]["birth_passable"] is False
    assert outcome["birth_gate"]["reasons"] == [NO_PROFILE_OBLIGATION]
    assert receipt["governing_coordinates"]["profile_coverage"][0]["declared_obligations"] == 0


def test_a_run_bound_to_no_profile_is_not_birth_passable(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        spec.profile_refs.clear()

    receipt = _run(tmp_path, mutate)
    verify_receipt(receipt)
    assert receipt["governing_coordinates"]["profile_coverage"] == []
    assert receipt["observation_or_outcome"]["birth_gate"]["reasons"] == [NO_PROFILE_OBLIGATION]


def test_the_published_core_profile_binds_no_dependency_run_to_a_pass(tmp_path: Path) -> None:
    """``l9.fixture-profile/core@1`` (real catalog) carries no obligation: it resolves, and the
    run is recorded, but it is not birth-passable."""

    def mutate(spec: golden.Spec) -> None:
        spec.profile_refs[:] = ["l9.fixture-profile/core@1"]

    root = _build(tmp_path, mutate)
    receipt = run_closure(_request(root, catalog_index=CATALOG_INDEX))
    verify_receipt(receipt)
    assert receipt["governing_coordinates"]["profile_coverage"] == [
        {"ref": "l9.fixture-profile/core@1", "declared_obligations": 0, "law_refs": []}
    ]
    assert receipt["observation_or_outcome"]["birth_gate"]["birth_passable"] is False


# ── missing evidence stays unresolved; a wrong result is never a pass ────────


def test_a_static_inspection_obligation_stays_unresolved_open_evidence(tmp_path: Path) -> None:
    law = "SYN-NOGATE-001"

    def mutate(spec: golden.Spec) -> None:
        spec.laws[law] = "static_inspection"
        spec.profile_obligations.append((law, "static_inspection"))
        spec.obligations.append(
            {
                "id": f"obl.{law}",
                "subject_class": "product_invariant",
                "governing_refs": [law],
                "observable_semantics": "synthetic",
                "verification_class": "static_inspection",
                "disposition": "unresolved",
                "witnessed_by": [],
            }
        )
        spec.ir_unresolved.append(
            {
                "obligation_ref": f"obl.{law}",
                "result": "unresolved",
                "reason": "verification class static_inspection is never proven by fixture replay",
            }
        )

    receipt = _run(tmp_path, mutate)
    verify_receipt(receipt)
    outcome = receipt["observation_or_outcome"]
    assert _obligations(receipt)[f"obl.{law}"]["verdict"] == "unresolved"
    assert _obligations(receipt)[f"obl.{law}"]["cases"] == []
    assert outcome["overall_verdict"] == "unresolved"
    assert outcome["birth_gate"]["birth_passable"] is True
    assert outcome["birth_gate"]["open_evidence_obligations"] == [
        {
            "obligation_id": f"obl.{law}",
            "law_refs": [law],
            "verification_classes": ["static_inspection"],
        }
    ]


def test_an_unresolved_case_is_never_executed_and_never_passes(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        case = _case(spec, COUNT_CASE)
        case["disposition"] = "unresolved"
        case["blocked_by"] = ["synthetic:evidence-missing"]
        # Were it executed, this call would raise: unresolved means not called.
        case["calls"][0]["surface"] = "no-such-surface"

    receipt = _run(tmp_path, mutate)
    verify_receipt(receipt)
    verdict, detail = _verdict(receipt, COUNT_CASE)
    assert (verdict, detail) == ("unresolved", "outcome record: unresolved")
    outcome = receipt["observation_or_outcome"]
    assert outcome["overall_verdict"] == "unresolved"
    assert outcome["birth_gate"]["birth_passable"] is False
    assert outcome["birth_gate"]["reasons"] == [
        f"obl.{golden.LAW_COUNT}: unresolved under a fixture_replay law"
    ]


def _source(body: str) -> Mutate:
    def mutate(spec: golden.Spec) -> None:
        spec.package_files[f"{golden.PACKAGE}/api.py"] = body

    return mutate


RAISES = "def summarize(request):\n    raise ValueError('text_missing')\n"
FORGED_EQUALITY = (
    "class Always(str):\n"
    "    def __eq__(self, other):\n"
    "        return True\n"
    "    __hash__ = str.__hash__\n\n\n"
    "def summarize(request):\n"
    "    return {'outcome': Always('x'), 'words': Always('x'), 'normalized': Always('x')}\n"
)
NOT_DATA = "def summarize(request):\n    return object()\n"
BOOLEAN_COUNT = (
    "def summarize(request):\n    return {'outcome': 'ok', 'words': True, 'normalized': 'a'}\n"
)
EXITS = "import os\n\n\ndef summarize(request):\n    os._exit(0)\n"


@pytest.mark.parametrize(
    ("source", "case_id", "verdict"),
    [
        # A raised exception is an error even where the fixture expects a rejection.
        (RAISES, REJECT_CASE, "error"),
        (RAISES, COUNT_CASE, "error"),
        # A result that redefines equality, or is not data at all, cannot forge a pass.
        (FORGED_EQUALITY, COUNT_CASE, "error"),
        (NOT_DATA, COUNT_CASE, "error"),
        # A subject that ends the process leaves no report: error, never pass.
        (EXITS, COUNT_CASE, "error"),
    ],
)
def test_a_misbehaving_subject_is_an_error_never_a_pass(
    tmp_path: Path, source: str, case_id: str, verdict: str
) -> None:
    receipt = _run(tmp_path, _source(source))
    verify_receipt(receipt)
    assert _verdict(receipt, case_id)[0] == verdict
    assert receipt["observation_or_outcome"]["overall_verdict"] == "error"
    assert receipt["observation_or_outcome"]["birth_gate"]["birth_passable"] is False


def test_a_wrong_result_fails(tmp_path: Path) -> None:
    receipt = _run(tmp_path, _source(BOOLEAN_COUNT))
    verify_receipt(receipt)
    # words is True where 3 is expected: a fail. The rejection case reads a reason that is
    # absent from this result: an error, which is not a pass either.
    assert _verdict(receipt, COUNT_CASE)[0] == "fail"
    assert _verdict(receipt, REJECT_CASE)[0] == "error"
    assert receipt["observation_or_outcome"]["overall_verdict"] == "fail"


def test_a_boolean_never_equals_a_number(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        _source(BOOLEAN_COUNT)(spec)
        _case(spec, COUNT_CASE)["assertions"][1]["operand"] = 1

    assert _verdict(_run(tmp_path, mutate), COUNT_CASE)[0] == "fail"


def test_a_setup_precondition_that_does_not_hold_is_an_error(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        _case(spec, TWICE_CASE)["setup"][0]["precondition"] = {"outcome": "rejected"}

    receipt = _run(tmp_path, mutate)
    assert _verdict(receipt, TWICE_CASE)[0] == "error"
    assert _verdict(receipt, COUNT_CASE)[0] == "pass"


def test_an_absent_relational_path_is_an_error(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        _case(spec, COUNT_CASE)["assertions"][1]["path"] = "missing.path"

    assert _verdict(_run(tmp_path, mutate), COUNT_CASE)[0] == "error"


def test_an_absent_from_path_is_an_error(tmp_path: Path) -> None:
    def mutate(spec: golden.Spec) -> None:
        request = _case(spec, TWICE_CASE)["calls"][0]["request"]
        request["text"]["$from"]["path"] = "missing"

    assert _verdict(_run(tmp_path, mutate), TWICE_CASE)[0] == "error"


# ── the executor's evaluation rules ──────────────────────────────────────────


def test_executor_equality_is_over_plain_data_only() -> None:
    assert executor.same(1, 1.0)
    assert not executor.same(True, 1)
    assert not executor.same(0, False)
    assert not executor.same("1", 1)
    assert executor.same({"a": [1, {"b": None}]}, {"a": [1, {"b": None}]})
    assert not executor.same({"a": 1}, {"a": 1, "b": 2})
    assert not executor.same([1, 2], [2, 1])


@pytest.mark.parametrize(
    ("assertion", "expected"),
    [
        ({"path": "n", "predicate": "greater_than", "operand": 1}, "pass"),
        ({"path": "n", "predicate": "less_than", "operand": 1}, "fail"),
        ({"path": "n", "predicate": "greater_than", "operand": "1"}, "error"),
        ({"path": "tags", "predicate": "includes", "operand": "a"}, "pass"),
        ({"path": "tags", "predicate": "excludes", "operand": "a"}, "fail"),
        ({"path": "n", "predicate": "includes", "operand": 2}, "error"),
        ({"path": "tags.0", "predicate": "equals", "operand": "a"}, "pass"),
        ({"path": "tags.5", "predicate": "is_absent"}, "pass"),
        ({"path": "tags.5", "predicate": "is_present"}, "fail"),
        ({"path": "tags.5", "predicate": "is_null"}, "fail"),
        ({"path": "none", "predicate": "is_null"}, "pass"),
        ({"path": "tags.5", "predicate": "not_equals", "operand": "a"}, "error"),
        ({"path": "n", "predicate": "equals"}, "error"),
        ({"path": "n", "predicate": "result_contract_is", "operand": "x"}, "error"),
        (
            {
                "path": "n",
                "predicate": "equals",
                "operand": {"$observed": {"step": "other", "path": "n"}},
            },
            "pass",
        ),
        (
            {
                "path": "n",
                "predicate": "equals",
                "operand": {"$observed": {"step": "other", "path": "gone"}},
            },
            "error",
        ),
        (
            {
                "path": "tags",
                "predicate": "includes",
                "operand": {"$observed": {"step": "other", "path": "n"}},
            },
            "error",
        ),
    ],
)
def test_executor_assertion_evaluation(assertion: dict[str, Any], expected: str) -> None:
    results = {"s": {"n": 2, "tags": ["a", "b"], "none": None}, "other": {"n": 2}}
    assert executor.evaluate({"id": "a", "step": "s", **assertion}, results) == expected


def test_executor_refuses_a_module_outside_the_bound_subject(tmp_path: Path) -> None:
    table: dict[str, Any] = {
        "surfaces": {"s": "json:loads"},
        "cases": [
            {
                "id": "c",
                "disposition": "executable",
                "setup": [],
                "calls": [{"id": "call", "surface": "s", "request": {}}],
                "assertions": [{"id": "a", "step": "call", "path": "", "predicate": "is_present"}],
            }
        ],
    }
    verdict, detail = executor.execute(table, "c", tmp_path)
    assert verdict == "error"
    assert "was not imported from the bound subject" in detail
    assert executor.execute(table, "absent", tmp_path)[0] == "error"


@pytest.mark.parametrize("fixture_ir", ["l9.fixture-ir/v1", "l9.fixture-ir/v2"])
def test_an_admitted_v2_closure_may_bind_either_fixture_ir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fixture_ir: str
) -> None:
    """Receipt @3 shares the authority check that refused every admitted v2 fixture IR in 0.4.0."""
    release = next(iter(authority.releases().values()))
    monkeypatch.setattr(golden, "AUTHORITY_REVISION", release.coordinate)
    root = _build(tmp_path)
    path = root / "closure" / "closure.json"
    document = json.loads(path.read_text())
    fixtures, ir = (path.parent / document[key] for key in ("fixture_ir", "ir"))
    content = {**json.loads(fixtures.read_text()), "schema": fixture_ir}
    fixtures.write_text(json.dumps(content))
    ir.write_text(ir.read_text().replace(document["fixture_ir_digest"], sha256_canonical(content)))
    document["fixture_ir_digest"] = sha256_canonical(content)
    document["ir_digest"] = sha256_file(ir)
    schemas = {"conformance_ir": "l9.conformance-ir/v1", "fixture_ir": fixture_ir}
    document["authority_status"] = "admitted"
    document["schema_binding"]["authority_status"] = "admitted"
    document["schema_binding"]["schemas"] = {
        key: {"ref": ref, "digest": release.schemas[ref]} for key, ref in schemas.items()
    }
    path.write_text(json.dumps(document))

    receipt = run_closure(_request(root))

    verify_receipt(receipt)
    assert receipt["schema"] == "l9-conformance/conformance-receipt@3"
    assert receipt["governing_coordinates"]["canonical_authority"]["admitted"] is True
    # Its profile is synthetic, so an admitted authority alone does not make the run canonical.
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
