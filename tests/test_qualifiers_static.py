"""SCE-UNBLOCK-01 G4: the independent static-inspection qualifier.

Covers qualified, failed, missing-evidence (unqualified), errored and tampered cases, the
receipt-level re-checks (``verify_receipt``) and the byte-level re-derivation
(``verify_qualifications``). Obligation verdicts are never touched by qualification.
"""

from __future__ import annotations

import ast
import copy
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import Closure

from l9_conformance import qualifiers, runner
from l9_conformance.digests import sha256_canonical, sha256_file
from l9_conformance.qualifiers import static_inspection
from l9_conformance.receipt import (
    BIRTH_GATE_RULE,
    BIRTH_GATE_RULE_QUALIFIED,
    ReceiptInvalid,
    birth_gate,
    body_digest,
    verify_qualifications,
    verify_receipt,
)

Build = Callable[[list[dict[str, Any]]], Closure]
ROOT = Path(__file__).resolve().parents[1]
CLOSURE_FIXTURE = ROOT / "testdata/compiled-closures/l9-state-711da68"
CRITERIA_FILE = (
    ROOT / "l9_conformance/qualifiers/criteria/static-inspection-authoritative-state-1.yaml"
)
STATIC_LAWS = ("STATE-DOMAIN-001", "STATE-PROVIDER-001", "STATE-BIRTH-001")
STATEMENTS = {
    "STATE-DOMAIN-001": "State core contains no domain-specific WorkItem/agent/business branches.",
    "STATE-PROVIDER-001": (
        "Public/domain contracts contain no storage-provider syntax or identifiers."
    ),
    "STATE-BIRTH-001": "l9-state never owns repository/node birth machinery.",
}


# ── helpers ────────────────────────────────────────────────────────────────


def _obligation(law: str | None, vclass: str = "static_inspection") -> dict[str, Any]:
    return {
        "obligation_id": f"obl.{law or 'X'}",
        "verification_class": vclass,
        "governing_laws": [] if law is None else [{"law_ref": law, "verification_class": vclass}],
    }


def _tree(tmp_path: Path, files: dict[str, str]) -> tuple[Path, list[dict[str, str]]]:
    root = tmp_path / "node"
    bound: list[dict[str, str]] = []
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        bound.append({"path": rel, "sha256": sha256_file(target)})
    return root, bound


def _qualify(
    root: Path,
    bound: list[dict[str, str]],
    law: str | None,
    *,
    product_ref: str = "l9.state",
    statements: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    return static_inspection.qualify_obligation(
        _obligation(law),
        product_ref=product_ref,
        artifact_dir=root,
        artifact_files=bound,
        law_statements=STATEMENTS if statements is None else statements,
    )


CLEAN = {
    "src/l9_state/__init__.py": '"""State core: names agent and MongoDB in a docstring only."""\n',
    "src/l9_state/models.py": "class StateRef:\n    tenant: str\n    object_id: str\n",
    "src/l9_state/adapters/mongodb.py": "import pymongo\nOPS = {'$set': 1}\n",
}


@pytest.fixture
def closure_copy(tmp_path: Path) -> Path:
    dest = tmp_path / "c711"
    shutil.copytree(CLOSURE_FIXTURE, dest)
    return dest


def _closure_request(root: Path, *, qualify: bool = True) -> runner.RunRequest:
    return runner.verify_closure(
        runner.ClosureRunRequest(
            closure_path=root / "closure/closure.json",
            product_root=root / "product",
            python_executable=sys.executable,
            qualify=qualify,
        )
    )


def _no_exec_case(case: Any, *args: Any, **kwargs: Any) -> runner.CaseOutcome:
    """Stand-in for case execution: these tests are about qualification, not replay."""
    return runner.CaseOutcome(case.case_id, "error", "not executed (qualification test)", 1, None)


@pytest.fixture
def qualified_receipt(closure_copy: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(runner, "run_case", _no_exec_case)
    return runner.run(_closure_request(closure_copy))


def _reseal(r: dict[str, Any]) -> dict[str, Any]:
    body = {k: v for k, v in r.items() if k not in ("receipt_identity", "receipt_digest")}
    digest = body_digest(body)
    return {
        **body,
        "receipt_digest": digest,
        "receipt_identity": f"l9-conformance/receipt:{digest}",
    }


def _records(r: dict[str, Any]) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], r["observation_or_outcome"]["qualifications"])


def _record(r: dict[str, Any], law: str) -> dict[str, Any]:
    return next(q for q in _records(r) if q["law_ref"] == law)


def _rebind_evidence(record: dict[str, Any]) -> None:
    record["evidence_digest"] = qualifiers.evidence_digest(record["evidence"])


def _regate(r: dict[str, Any]) -> None:
    outcome = r["observation_or_outcome"]
    outcome["birth_gate"] = birth_gate(outcome["obligations"], outcome.get("qualifications"))


# ── criteria ───────────────────────────────────────────────────────────────


def test_criteria_bytes_match_their_pin() -> None:
    ref, rel, pinned = static_inspection.CRITERIA["l9.state"]
    assert rel == "criteria/static-inspection-authoritative-state-1.yaml"
    assert sha256_file(CRITERIA_FILE) == pinned
    criteria = static_inspection.load_criteria("l9.state")
    assert criteria is not None and criteria.ref == ref
    assert set(criteria.laws) == set(STATIC_LAWS)
    for law, statement in STATEMENTS.items():
        assert criteria.laws[law]["statement"] == statement


def test_criteria_statements_are_the_catalog_law_statements() -> None:
    """The criteria bind exactly the law statements the candidate profiles already carry."""
    import yaml

    statements: dict[str, str] = {}
    for profile in (ROOT / "l9_conformance/catalog").glob("fixture-profile-authoritative-*.yaml"):
        doc = cast(dict[str, Any], yaml.safe_load(profile.read_text(encoding="utf-8")))
        for obligation in cast(list[dict[str, str]], doc.get("obligations") or []):
            statements[obligation["law_ref"]] = obligation["statement"]
    for law, statement in STATEMENTS.items():
        assert statements[law] == statement


def test_unpinned_criteria_bytes_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ref, _, _ = static_inspection.CRITERIA["l9.state"]
    monkeypatch.setitem(
        cast(dict[str, Any], static_inspection.CRITERIA),
        "l9.state",
        (ref, "criteria/static-inspection-authoritative-state-1.yaml", "sha256:" + "0" * 64),
    )
    static_inspection.load_criteria.cache_clear()
    try:
        root, bound = _tree(tmp_path, CLEAN)
        [record] = _qualify(root, bound, "STATE-DOMAIN-001")
    finally:
        static_inspection.load_criteria.cache_clear()
    assert record["status"] == "error"
    assert "pinned digest" in record["detail"]


# ── qualified / failed ─────────────────────────────────────────────────────


@pytest.mark.parametrize("law", STATIC_LAWS)
def test_clean_source_is_qualified(tmp_path: Path, law: str) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    [record] = _qualify(root, bound, law)
    assert record["status"] == "qualified", record
    evidence = record["evidence"]
    assert evidence["findings"] == [] and evidence["errors"] == []
    assert evidence["rules"]
    assert evidence["statement_digest"] == sha256_canonical(STATEMENTS[law])
    assert record["evidence_digest"] == qualifiers.evidence_digest(evidence)
    # adapters/ is out of scope for the core and contract laws; docstrings are never inspected.
    paths = {f["path"] for f in evidence["inspected_files"]}
    if law != "STATE-BIRTH-001":
        assert "src/l9_state/adapters/mongodb.py" not in paths


@pytest.mark.parametrize(
    ("law", "source", "rule_id"),
    [
        ("STATE-DOMAIN-001", "class WorkItem:\n    pass\n", "domain-term"),
        ("STATE-DOMAIN-001", "def route(kind):\n    return kind == 'agent'\n", "domain-term"),
        ("STATE-DOMAIN-001", "if business_unit:\n    pass\n", "domain-term"),
        ("STATE-PROVIDER-001", "MONGO_URI = 'x'\n", "provider-identifier"),
        ("STATE-PROVIDER-001", "from sqlalchemy import Table\n", "provider-identifier"),
        ("STATE-PROVIDER-001", "UPDATE = {'$set': {}}\n", "provider-query-syntax"),
        ("STATE-PROVIDER-001", "Q = 'SELECT id FROM state'\n", "provider-query-syntax"),
        ("STATE-BIRTH-001", "import l9_semantic_compiler.birth\n", "birth-import"),
        ("STATE-BIRTH-001", "def node_birth():\n    pass\n", "birth-name"),
    ],
)
def test_violation_is_failed_with_a_located_finding(
    tmp_path: Path, law: str, source: str, rule_id: str
) -> None:
    root, bound = _tree(tmp_path, {**CLEAN, "src/l9_state/core.py": source})
    [record] = _qualify(root, bound, law)
    assert record["status"] == "failed"
    findings = record["evidence"]["findings"]
    assert any(f["rule_id"] == rule_id and f["path"] == "src/l9_state/core.py" for f in findings)


def test_birth_module_path_is_failed(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, {**CLEAN, "src/l9_state/birth/package.py": "X = 1\n"})
    [record] = _qualify(root, bound, "STATE-BIRTH-001")
    assert record["status"] == "failed"
    assert {"rule_id": "birth-module", "path": "src/l9_state/birth/package.py", "line": 0,
            "match": "src/l9_state/birth/package.py"} in record["evidence"]["findings"]  # fmt: skip


def test_docstring_mentions_are_not_findings(tmp_path: Path) -> None:
    source = '"""Never an agent; never MongoDB; never birth."""\n\n\ndef f():\n    """agent"""\n'
    root, bound = _tree(tmp_path, {**CLEAN, "src/l9_state/core.py": source})
    for law in STATIC_LAWS:
        [record] = _qualify(root, bound, law)
        assert record["status"] == "qualified", (law, record["evidence"]["findings"])


def test_inspection_never_executes_product_code(tmp_path: Path) -> None:
    sentinel = tmp_path / "executed"
    source = f"open({str(sentinel)!r}, 'w').write('x')\nraise SystemExit(3)\n"
    root, bound = _tree(tmp_path, {**CLEAN, "src/l9_state/core.py": source})
    for law in STATIC_LAWS:
        _qualify(root, bound, law)
    assert not sentinel.exists()


# ── missing evidence: unqualified ──────────────────────────────────────────


def test_product_without_criteria_is_unqualified(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    [record] = _qualify(root, bound, "STATE-DOMAIN-001", product_ref="l9.other")
    assert record["status"] == "unqualified"
    assert record["qualifier"]["criteria_ref"] is None
    assert record["evidence"]["rules"] == []


def test_law_without_criteria_is_unqualified(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    [record] = _qualify(root, bound, "STATE-NOT-IN-CRITERIA-001")
    assert record["status"] == "unqualified"
    assert record["qualifier"]["criteria_ref"] is not None


def test_lawless_obligation_is_unqualified(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    [record] = _qualify(root, bound, None)
    assert record["status"] == "unqualified" and record["law_ref"] is None


# ── errors: never silently qualified ───────────────────────────────────────


def test_changed_law_statement_is_an_error_not_a_reinterpretation(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    changed = {**STATEMENTS, "STATE-DOMAIN-001": "State core may branch on agents."}
    [record] = _qualify(root, bound, "STATE-DOMAIN-001", statements=changed)
    assert record["status"] == "error"
    assert record["evidence"]["rules"] == []
    assert "differs" in record["detail"]


def test_missing_law_statement_is_an_error(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    [record] = _qualify(root, bound, "STATE-DOMAIN-001", statements={})
    assert record["status"] == "error"


def test_tampered_artifact_bytes_are_an_error(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    (root / "src/l9_state/models.py").write_text("class WorkItem: ...\n", encoding="utf-8")
    [record] = _qualify(root, bound, "STATE-DOMAIN-001")
    assert record["status"] == "error"
    assert "bound digest" in record["detail"]


def test_missing_and_unparseable_files_are_errors(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, {**CLEAN, "src/l9_state/bad.py": "def (:\n"})
    [record] = _qualify(root, bound, "STATE-DOMAIN-001")
    assert record["status"] == "error" and "unparseable" in record["detail"]
    root2, bound2 = _tree(tmp_path / "b", CLEAN)
    (root2 / "src/l9_state/models.py").unlink()
    [record2] = _qualify(root2, bound2, "STATE-DOMAIN-001")
    assert record2["status"] == "error" and "missing" in record2["detail"]


def test_empty_scope_is_an_error(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, {"README.md": "x\n"})
    [record] = _qualify(root, bound, "STATE-DOMAIN-001")
    assert record["status"] == "error"
    assert "scope" in record["detail"]


def test_uncontained_bound_path_is_an_error(tmp_path: Path) -> None:
    root, bound = _tree(tmp_path, CLEAN)
    bound.append({"path": "src/l9_state/../../../etc/x.py", "sha256": "sha256:" + "0" * 64})
    [record] = _qualify(root, bound, "STATE-DOMAIN-001")
    assert record["status"] == "error"


# ── birth gate ─────────────────────────────────────────────────────────────


def _open(oid: str) -> dict[str, Any]:
    return {
        "obligation_id": oid,
        "verification_class": "static_inspection",
        "required": True,
        "verdict": "unresolved",
        "cases": [],
        "governing_laws": [{"law_ref": oid, "verification_class": "static_inspection"}],
    }


def test_birth_gate_without_qualifications_is_unchanged() -> None:
    gate = birth_gate([_open("A")])
    assert gate["rule"] == BIRTH_GATE_RULE
    assert gate["birth_passable"] is True
    assert "qualification" not in gate["open_evidence_obligations"][0]


@pytest.mark.parametrize(
    ("status", "passable"),
    [("qualified", True), ("unqualified", True), ("failed", False), ("error", False)],
)
def test_birth_gate_distinguishes_qualification(status: str, passable: bool) -> None:
    gate = birth_gate([_open("A")], [{"obligation_id": "A", "status": status}])
    assert gate["rule"] == BIRTH_GATE_RULE_QUALIFIED
    assert gate["open_evidence_obligations"][0]["qualification"] == status
    assert gate["birth_passable"] is passable
    if not passable:
        assert gate["reasons"] == [f"A: qualification {status}"]


def test_birth_gate_open_obligation_without_record_is_unqualified() -> None:
    gate = birth_gate([_open("A")], [])
    assert gate["open_evidence_obligations"][0]["qualification"] == "unqualified"


# ── receipts: real closure, verify and re-derive ───────────────────────────


def test_closure_receipt_records_qualifications(qualified_receipt: dict[str, Any]) -> None:
    verify_receipt(qualified_receipt)
    outcome = qualified_receipt["observation_or_outcome"]
    static = [
        q for q in _records(qualified_receipt) if q["verification_class"] == "static_inspection"
    ]
    assert {q["law_ref"] for q in static} == set(STATIC_LAWS)
    for record in static:
        assert record["status"] == "qualified", record
    gate = {e["obligation_id"]: e for e in outcome["birth_gate"]["open_evidence_obligations"]}
    for law in STATIC_LAWS:
        assert gate[f"obl.{law}"]["qualification"] == "qualified"
    # No runtime evidence is bound to this run: the external law stays unqualified.
    assert gate["obl.STATE-BUDGET-002"]["qualification"] == "unqualified"
    # Qualification never rewrites a verdict.
    for obligation in outcome["obligations"]:
        if obligation["verification_class"] != "fixture_replay":
            assert obligation["verdict"] == "unresolved"


def test_closure_receipt_rederives_from_artifact_bytes(
    qualified_receipt: dict[str, Any], closure_copy: Path
) -> None:
    node = closure_copy / "closure/node"
    fixture = (closure_copy / "closure/fixture-ir.json").read_bytes()
    verify_qualifications(qualified_receipt, artifact_dir=node, fixture_ir_bytes=fixture)
    # Changed bytes in scope: the records no longer re-derive.
    target = node / "src/l9_state/models.py"
    target.write_text(target.read_text(encoding="utf-8") + "\nWORK_ITEM = 1\n", encoding="utf-8")
    with pytest.raises(ReceiptInvalid, match="does not re-derive"):
        verify_qualifications(qualified_receipt, artifact_dir=node, fixture_ir_bytes=fixture)


def test_default_run_carries_no_qualifications(
    closure_copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "run_case", _no_exec_case)
    receipt = runner.run(_closure_request(closure_copy, qualify=False))
    outcome = receipt["observation_or_outcome"]
    assert "qualifications" not in outcome
    assert outcome["birth_gate"]["rule"] == BIRTH_GATE_RULE


def _forge(r: dict[str, Any], mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    forged = copy.deepcopy(r)
    mutate(forged)
    return _reseal(forged)


def _set_status(r: dict[str, Any]) -> None:
    _record(r, "STATE-DOMAIN-001")["status"] = "failed"


def _drop_record(r: dict[str, Any]) -> None:
    outcome = r["observation_or_outcome"]
    outcome["qualifications"] = [q for q in _records(r) if q["law_ref"] != "STATE-BIRTH-001"]
    _regate(r)


def _drop_inspected_file(r: dict[str, Any]) -> None:
    record = _record(r, "STATE-PROVIDER-001")
    record["evidence"]["inspected_files"] = record["evidence"]["inspected_files"][1:]
    _rebind_evidence(record)


def _unbound_evidence(r: dict[str, Any]) -> None:
    _record(r, "STATE-DOMAIN-001")["evidence"]["findings"].append(
        {"rule_id": "domain-term", "path": "src/l9_state/models.py", "line": 1, "match": "x"}
    )


def _fake_finding(r: dict[str, Any]) -> None:
    record = _record(r, "STATE-DOMAIN-001")
    record["evidence"]["findings"].append(
        {"rule_id": "made-up", "path": "src/l9_state/models.py", "line": 1, "match": "x"}
    )
    record["status"] = "failed"
    _rebind_evidence(record)
    _regate(r)


def _swap_rules(r: dict[str, Any]) -> None:
    record = _record(r, "STATE-PROVIDER-001")
    record["evidence"]["rules"] = record["evidence"]["rules"][:1]
    _rebind_evidence(record)


def _other_criteria(r: dict[str, Any]) -> None:
    _record(r, "STATE-BIRTH-001")["qualifier"]["criteria_digest"] = "sha256:" + "1" * 64


def _qualify_replay(r: dict[str, Any]) -> None:
    outcome = r["observation_or_outcome"]
    replay = next(o for o in outcome["obligations"] if o["verification_class"] == "fixture_replay")
    record = copy.deepcopy(_record(r, "STATE-DOMAIN-001"))
    record["obligation_id"] = replay["obligation_id"]
    outcome["qualifications"].append(record)


def _gate_claims_qualified(r: dict[str, Any]) -> None:
    gate = r["observation_or_outcome"]["birth_gate"]
    for entry in gate["open_evidence_obligations"]:
        entry["qualification"] = "qualified"


def _pass_static(r: dict[str, Any]) -> None:
    for obligation in r["observation_or_outcome"]["obligations"]:
        if obligation["obligation_id"] == "obl.STATE-DOMAIN-001":
            obligation["verdict"] = "pass"


@pytest.mark.parametrize(
    "mutate",
    [
        _set_status,
        _drop_record,
        _drop_inspected_file,
        _unbound_evidence,
        _fake_finding,
        _swap_rules,
        _other_criteria,
        _qualify_replay,
        _gate_claims_qualified,
        _pass_static,
    ],
)
def test_tampered_qualifications_are_rejected(
    qualified_receipt: dict[str, Any], mutate: Callable[[dict[str, Any]], None]
) -> None:
    with pytest.raises(ReceiptInvalid):
        verify_receipt(_forge(qualified_receipt, mutate))


# ── synthetic closure through the full runner (real case execution) ────────


def test_synthetic_run_qualifies_lawless_static_obligation(make_closure: Build) -> None:
    closure = make_closure(
        [
            {
                "id": "O-static",
                "verification_class": "static_inspection",
                "required": True,
                "cases": [],
            },
            {
                "id": "O-pass",
                "verification_class": "fixture_replay",
                "required": True,
                "cases": [{"case_id": "O-pass/c", "nodeid": "test_toy.py::test_pass"}],
            },
        ]
    )
    receipt = runner.run(closure.request(qualify=True))
    verify_receipt(receipt)
    [record] = _records(receipt)
    assert record["obligation_id"] == "O-static" and record["status"] == "unqualified"
    obligations = receipt["observation_or_outcome"]["obligations"]
    verdicts = {o["obligation_id"]: o["verdict"] for o in obligations}
    assert verdicts == {"O-static": "unresolved", "O-pass": "pass"}


# ── independence and entry points ──────────────────────────────────────────


def test_qualifiers_import_no_compiler_runner_or_receipt_code() -> None:
    package = ROOT / "l9_conformance/qualifiers"
    for source in package.glob("*.py"):
        tree = ast.parse(source.read_bytes())
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert not module.startswith("l9_semantic_compiler"), (source, module)
                assert module not in ("l9_conformance.runner", "l9_conformance.receipt"), (
                    source,
                    module,
                )


def test_qualify_flag_only_where_it_is_honoured() -> None:
    assert runner.work_dir_parser(None, qualify_option=True).parse_args(["--qualify"]).qualify
    with pytest.raises(SystemExit):
        runner.work_dir_parser(None).parse_args(["--qualify"])


# ── receipt schema versions ────────────────────────────────────────────────


def test_qualified_run_emits_receipt_v2(qualified_receipt: dict[str, Any]) -> None:
    from l9_conformance import receipt as receipt_module

    assert qualified_receipt["schema"] == receipt_module.SCHEMA_ID_V2
    assert qualified_receipt["producer_identity"]["receipt_schema_digest"] == sha256_file(
        receipt_module.SCHEMA_V2_PATH
    )
    assert receipt_module.load_schema_v2()["$id"] == receipt_module.SCHEMA_ID_V2


def test_v1_receipt_cannot_carry_qualifications(qualified_receipt: dict[str, Any]) -> None:
    from l9_conformance import receipt as receipt_module

    def as_v1(r: dict[str, Any]) -> None:
        r["schema"] = receipt_module.SCHEMA_ID
        del r["producer_identity"]["receipt_schema_digest"]

    with pytest.raises(ReceiptInvalid, match="schema"):
        verify_receipt(_forge(qualified_receipt, as_v1))


def test_v2_receipt_requires_qualifications(qualified_receipt: dict[str, Any]) -> None:
    def strip(r: dict[str, Any]) -> None:
        del r["observation_or_outcome"]["qualifications"]

    with pytest.raises(ReceiptInvalid, match="schema"):
        verify_receipt(_forge(qualified_receipt, strip))


# ── auditor findings (L9-AUDIT-001; #14 @ 844a93b) ──────────────────────────
# Contributed by the independent auditor. Each criterion fails on the audited head: the
# qualifier records ``qualified`` for source its own pinned criteria declare forbidden, which
# is a pass claim without the evidence (L9-ASSURANCE-001,
# l9.contract/validation-and-correctness@1). Rule descriptions are quoted from
# criteria/static-inspection-authoritative-state-1.yaml.
#
# F1: the module path of a relative ImportFrom (level > 0) enters neither the import nor the
#     name facts, while the absolute spelling of the same import is a finding. l9-state
#     354a177 imports its own modules relatively throughout src/l9_state.
# F2: an f-string SQL statement escapes provider-query-syntax (only constant fragments are
#     matched, none of which is a whole statement).
# F3: a multi-line SQL statement with one column per line escapes provider-query-syntax.


def _audit_status(tmp_path: Path, rel: str, source: str, law: str) -> dict[str, Any]:
    root, bound = _tree(tmp_path, {rel: source})
    (record,) = _qualify(root, bound, law)
    return record


@pytest.mark.parametrize(
    ("law", "source", "rule_id"),
    [
        # provider-identifier: "No identifier, import, ... whose word components name a
        # storage provider or its client library."
        ("STATE-PROVIDER-001", "from .mongo import Store\n", "provider-identifier"),
        ("STATE-PROVIDER-001", "from .storage.redis import Cache\n", "provider-identifier"),
        # domain-term: "No identifier, import, ... whose word components contain a domain
        # term the law statement names (WorkItem, agent, business)."
        ("STATE-DOMAIN-001", "from .agent import run\n", "domain-term"),
        # birth-import: "No import of ... any module whose dotted name has a birth component."
        ("STATE-BIRTH-001", "from ..l9_state_node.birth import compose\n", "birth-import"),
    ],
)
def test_audit_f1_relative_import_is_inspected(
    tmp_path: Path, law: str, source: str, rule_id: str
) -> None:
    record = _audit_status(tmp_path, "src/l9_state/core.py", source, law)
    assert record["status"] == "failed", record["evidence"]
    assert any(f["rule_id"] == rule_id for f in record["evidence"]["findings"])


def test_audit_f1_relative_and_absolute_spelling_agree(tmp_path: Path) -> None:
    absolute = _audit_status(
        tmp_path / "abs",
        "src/l9_state/core.py",
        "from l9_state.mongo import Store\n",
        "STATE-PROVIDER-001",
    )
    relative = _audit_status(
        tmp_path / "rel", "src/l9_state/core.py", "from .mongo import Store\n", "STATE-PROVIDER-001"
    )
    assert absolute["status"] == "failed"
    assert relative["status"] == absolute["status"]


# provider-query-syntax: "No non-docstring string literal that is storage-provider query
# syntax (a MongoDB operator, or an SQL statement)."
@pytest.mark.parametrize(
    "source",
    [
        pytest.param("def q(table):\n    return f'SELECT * FROM {table}'\n", id="F2-fstring"),
        pytest.param("def q(t):\n    return f'DELETE FROM {t} WHERE id = 1'\n", id="F2-delete"),
        pytest.param(
            "Q = '''\nSELECT\n    id,\n    name\nFROM states\n'''\n", id="F3-multiline-columns"
        ),
    ],
)
def test_audit_f2_f3_sql_statement_literal_is_a_finding(tmp_path: Path, source: str) -> None:
    record = _audit_status(tmp_path, "src/l9_state/queries.py", source, "STATE-PROVIDER-001")
    assert record["status"] == "failed", record["evidence"]
    assert any(f["rule_id"] == "provider-query-syntax" for f in record["evidence"]["findings"])


def test_recorded_v1_receipt_still_verifies() -> None:
    """@2 is additive: a receipt recorded under @1 before qualification still verifies."""
    import json

    from l9_conformance import receipt as receipt_module

    recorded = (
        ROOT
        / "receipts/l9.state/970cb0ae9f403930629fe6e5e984d9f77abe1b2a594f4571eb63ebde336f2060.json"
    )
    receipt = json.loads(recorded.read_text(encoding="utf-8"))
    assert receipt["schema"] == receipt_module.SCHEMA_ID
    assert "qualifications" not in receipt["observation_or_outcome"]
    verify_receipt(receipt)
