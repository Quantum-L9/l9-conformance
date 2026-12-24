"""SCE-UNBLOCK-01 G5: the external-runtime-evidence qualifier and its digest-bound input.

Covers qualified, failed, missing-evidence (absent and unbound: unqualified), malformed,
mismatched and tampered evidence, receipt-level re-checks and byte-level re-derivation.
The obligation verdict stays ``unresolved`` in every case.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from l9_conformance import qualifiers, runner
from l9_conformance.digests import sha256_bytes, sha256_canonical, sha256_file
from l9_conformance.qualifiers import runtime_evidence
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput
from l9_conformance.receipt import (
    ReceiptInvalid,
    birth_gate,
    body_digest,
    verify_qualifications,
    verify_receipt,
)

ROOT = Path(__file__).resolve().parents[1]
CLOSURE_FIXTURE = ROOT / "testdata/compiled-closures/l9-state-711da68"
LAW = "STATE-BUDGET-002"
OID = "obl.STATE-BUDGET-002"
STATEMENT = (
    "Provider retries, transaction retries, commit attempts, and reconciliation never outlive "
    "ExecutionBudget."
)
INPUT_SCHEMA = ROOT / "l9_conformance/schemas/runtime-evidence-1.schema.json"
CRITERIA_FILE = (
    ROOT / "l9_conformance/qualifiers/criteria/runtime-evidence-authoritative-state-1.yaml"
)


@pytest.fixture
def closure_copy(tmp_path: Path) -> Path:
    dest = tmp_path / "c711"
    shutil.copytree(CLOSURE_FIXTURE, dest)
    return dest


def _request(root: Path, evidence: EvidenceInput | None, *, qualify: bool = True) -> Any:
    return runner.verify_closure(
        runner.ClosureRunRequest(
            closure_path=root / "closure/closure.json",
            product_root=root / "product",
            python_executable=sys.executable,
            qualify=qualify,
            runtime_evidence=evidence,
        )
    )


def _no_exec_case(case: Any, *args: Any, **kwargs: Any) -> runner.CaseOutcome:
    """Stand-in for case execution: these tests are about qualification, not replay."""
    return runner.CaseOutcome(case.case_id, "error", "not executed (qualification test)", 1, None)


def _subject(root: Path) -> dict[str, str]:
    request = _request(root, None)
    return {
        "product_ref": "l9.state",
        "source_revision": request.source_revision,
        "node_artifact_manifest_digest": request.artifact_manifest_digest,
    }


def _document(
    root: Path,
    attempts: list[dict[str, Any]] | None = None,
    *,
    budget_ms: int = 1000,
    statement: str = STATEMENT,
) -> dict[str, Any]:
    return {
        "schema": "l9-conformance/runtime-evidence@1",
        "subject": _subject(root),
        "producer": {"id": "telemetry-export/test", "kind": "staging_telemetry"},
        "collection": {"from": "2026-12-01T00:00:00Z", "to": "2026-12-02T00:00:00Z"},
        "laws": [
            {
                "law_ref": LAW,
                "statement_digest": sha256_canonical(statement),
                "observations": [
                    {
                        "operation_id": "op-1",
                        "budget_ms": budget_ms,
                        "attempts": attempts
                        if attempts is not None
                        else [
                            {"kind": "provider_retry", "started_ms": 10, "ended_ms": 200},
                            {"kind": "commit_attempt", "started_ms": 200, "ended_ms": 900},
                        ],
                    }
                ],
            }
        ],
    }


def _write(tmp_path: Path, document: Any, name: str = "runtime-evidence.json") -> Path:
    path = tmp_path / name
    text = document if isinstance(document, str) else json.dumps(document, sort_keys=True)
    path.write_text(text, encoding="utf-8")
    return path


def _bound(path: Path) -> EvidenceInput:
    return EvidenceInput(path, sha256_file(path))


def _run(
    root: Path, evidence: EvidenceInput | None, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    monkeypatch.setattr(runner, "run_case", _no_exec_case)
    return runner.run(_request(root, evidence))


def _budget_record(receipt: dict[str, Any]) -> dict[str, Any]:
    records = receipt["observation_or_outcome"]["qualifications"]
    return next(q for q in records if q["law_ref"] == LAW)


def _gate_entry(receipt: dict[str, Any]) -> dict[str, Any]:
    gate = receipt["observation_or_outcome"]["birth_gate"]
    return next(e for e in gate["open_evidence_obligations"] if e["obligation_id"] == OID)


def _verdict(receipt: dict[str, Any]) -> str:
    obligations = receipt["observation_or_outcome"]["obligations"]
    return next(o["verdict"] for o in obligations if o["obligation_id"] == OID)


@pytest.fixture
def evidence_file(closure_copy: Path, tmp_path: Path) -> Path:
    return _write(tmp_path, _document(closure_copy))


@pytest.fixture
def qualified(
    closure_copy: Path, evidence_file: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    return _run(closure_copy, _bound(evidence_file), monkeypatch)


# ── published input schema and criteria ────────────────────────────────────


def test_input_schema_is_published_in_the_package() -> None:
    assert runtime_evidence.INPUT_SCHEMA_PATH.resolve() == INPUT_SCHEMA.resolve()
    schema = json.loads(INPUT_SCHEMA.read_text(encoding="utf-8"))
    assert schema["$id"] == runtime_evidence.INPUT_SCHEMA_REF
    assert runtime_evidence.input_schema_digest() == sha256_file(INPUT_SCHEMA)


def test_criteria_bytes_match_their_pin() -> None:
    _, _, pinned = runtime_evidence.CRITERIA["l9.state"]
    assert sha256_file(CRITERIA_FILE) == pinned
    criteria = runtime_evidence.load_criteria("l9.state")
    assert criteria is not None and criteria.laws[LAW]["statement"] == STATEMENT


def test_example_document_validates(closure_copy: Path) -> None:
    assert runtime_evidence.input_schema_errors(_document(closure_copy)) == []


# ── qualified ──────────────────────────────────────────────────────────────


def test_bound_evidence_within_budget_is_qualified(
    qualified: dict[str, Any], evidence_file: Path
) -> None:
    verify_receipt(qualified)
    record = _budget_record(qualified)
    assert record["status"] == "qualified", record
    evidence = record["evidence"]
    assert evidence["governed_attempts"] == 2 and evidence["observed_operations"] == 1
    assert evidence["producer"] == {"id": "telemetry-export/test", "kind": "staging_telemetry"}
    coordinate = qualified["governing_coordinates"]["runtime_evidence"]
    assert coordinate == evidence["input"]
    assert coordinate["digest"] == coordinate["bound_digest"] == sha256_file(evidence_file)
    assert coordinate["schema_digest"] == sha256_file(INPUT_SCHEMA)
    assert _gate_entry(qualified)["qualification"] == "qualified"
    assert _verdict(qualified) == "unresolved"


def test_qualified_receipt_rederives_from_the_evidence_bytes(
    qualified: dict[str, Any], closure_copy: Path, evidence_file: Path, tmp_path: Path
) -> None:
    node = closure_copy / "closure/node"
    fixture = (closure_copy / "closure/fixture-ir.json").read_bytes()
    verify_qualifications(
        qualified, artifact_dir=node, fixture_ir_bytes=fixture, runtime_evidence_path=evidence_file
    )
    with pytest.raises(ReceiptInvalid, match="exactly when"):
        verify_qualifications(qualified, artifact_dir=node, fixture_ir_bytes=fixture)
    other = _write(tmp_path, _document(closure_copy, budget_ms=5000), "other.json")
    with pytest.raises(ReceiptInvalid, match="does not re-derive"):
        verify_qualifications(
            qualified, artifact_dir=node, fixture_ir_bytes=fixture, runtime_evidence_path=other
        )


# ── failed ─────────────────────────────────────────────────────────────────


def test_attempt_outliving_its_budget_is_failed(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = [
        {"kind": "transaction_retry", "started_ms": 100, "ended_ms": 400},
        {"kind": "reconciliation", "started_ms": 900, "ended_ms": 1200},
    ]
    path = _write(tmp_path, _document(closure_copy, attempts))
    receipt = _run(closure_copy, _bound(path), monkeypatch)
    verify_receipt(receipt)
    record = _budget_record(receipt)
    assert record["status"] == "failed"
    assert record["evidence"]["findings"] == [
        {
            "rule_id": "attempts-within-budget",
            "operation_id": "op-1",
            "kind": "reconciliation",
            "started_ms": 900,
            "ended_ms": 1200,
            "budget_ms": 1000,
        }
    ]
    gate = receipt["observation_or_outcome"]["birth_gate"]
    assert gate["birth_passable"] is False
    assert f"{OID}: qualification failed" in gate["reasons"]
    assert _verdict(receipt) == "unresolved"


# ── missing evidence: open, never defaulted ────────────────────────────────


def test_absent_evidence_leaves_the_obligation_unqualified(
    closure_copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    receipt = _run(closure_copy, None, monkeypatch)
    verify_receipt(receipt)
    record = _budget_record(receipt)
    assert record["status"] == "unqualified"
    assert record["evidence"]["input"] is None
    assert "runtime_evidence" not in receipt["governing_coordinates"]
    assert _gate_entry(receipt)["qualification"] == "unqualified"


def test_unbound_evidence_is_not_read(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, "this is not even json")
    receipt = _run(closure_copy, EvidenceInput(path, None), monkeypatch)
    verify_receipt(receipt)
    record = _budget_record(receipt)
    assert record["status"] == "unqualified"
    assert "unbound" in record["detail"]
    coordinate = receipt["governing_coordinates"]["runtime_evidence"]
    assert coordinate["bound_digest"] is None and coordinate["digest"] is None


def test_evidence_without_observations_for_the_law_is_unqualified(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _document(closure_copy)
    document["laws"][0]["law_ref"] = "STATE-OTHER-001"
    path = _write(tmp_path, document)
    record = _budget_record(_run(closure_copy, _bound(path), monkeypatch))
    assert record["status"] == "unqualified"


# ── errors: malformed, mismatched, insufficient, tampered ──────────────────


def _error_detail(
    closure_copy: Path, monkeypatch: pytest.MonkeyPatch, evidence: EvidenceInput
) -> str:
    receipt = _run(closure_copy, evidence, monkeypatch)
    verify_receipt(receipt)
    record = _budget_record(receipt)
    assert record["status"] == "error", record
    assert _gate_entry(receipt)["qualification"] == "error"
    assert receipt["observation_or_outcome"]["birth_gate"]["birth_passable"] is False
    assert _verdict(receipt) == "unresolved"
    return str(record["detail"])


def test_tampered_evidence_bytes_are_an_error(
    closure_copy: Path, evidence_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bound = _bound(evidence_file)
    evidence_file.write_text(evidence_file.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert "bound digest" in _error_detail(closure_copy, monkeypatch, bound)


def test_missing_bound_evidence_file_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evidence = EvidenceInput(tmp_path / "absent.json", "sha256:" + "0" * 64)
    assert "missing" in _error_detail(closure_copy, monkeypatch, evidence)


def test_non_json_evidence_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, "{not json")
    assert "not JSON" in _error_detail(closure_copy, monkeypatch, _bound(path))


def test_schema_invalid_evidence_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _document(closure_copy)
    document["laws"][0]["observations"][0]["budget_ms"] = -1
    document["verdict"] = "pass"
    path = _write(tmp_path, document)
    assert "runtime-evidence@1" in _error_detail(closure_copy, monkeypatch, _bound(path))


def test_evidence_about_another_subject_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _document(closure_copy)
    document["subject"]["source_revision"] = "f" * 40
    path = _write(tmp_path, document)
    assert "different subject" in _error_detail(closure_copy, monkeypatch, _bound(path))


# A subject that is not the checked-in closure's: an earlier release of the same product.
EARLIER_REVISION = "0" * 40
EARLIER_MANIFEST_DIGEST = "sha256:" + "e" * 64
OTHER_SUBJECT_VALUES = {
    "product_ref": "l9.memory",
    "source_revision": EARLIER_REVISION,
    "node_artifact_manifest_digest": EARLIER_MANIFEST_DIGEST,
}


@pytest.mark.parametrize(
    "fields",
    [
        ("node_artifact_manifest_digest",),
        ("source_revision",),
        ("product_ref",),
        ("node_artifact_manifest_digest", "source_revision"),
        ("node_artifact_manifest_digest", "product_ref", "source_revision"),
    ],
    ids=lambda fields: "+".join(fields),
)
def test_subject_mismatch_names_exactly_the_fields_that_differ(
    closure_copy: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fields: tuple[str, ...],
) -> None:
    """Each subject field is compared on its own: one wrong field is enough, and only it is named.

    The node-digest-only row is the STATE-G5-BIND non-pass (#37): evidence for the right product
    and revision, collected against another node artifact manifest.
    """
    document = _document(closure_copy)
    for field in fields:
        assert document["subject"][field] != OTHER_SUBJECT_VALUES[field]
        document["subject"][field] = OTHER_SUBJECT_VALUES[field]
    assert runtime_evidence.input_schema_errors(document) == []
    path = _write(tmp_path, document)
    receipt = _run(closure_copy, _bound(path), monkeypatch)
    verify_receipt(receipt)
    record = _budget_record(receipt)
    expected = f"runtime evidence is about a different subject ({', '.join(fields)})"
    assert record["status"] == "error", record
    assert record["detail"] == expected
    assert record["evidence"]["errors"] == [expected]
    assert record["evidence"]["rules"] == [] and record["evidence"]["governed_attempts"] == 0
    assert _gate_entry(receipt)["qualification"] == "error"
    assert receipt["observation_or_outcome"]["birth_gate"]["birth_passable"] is False
    assert _verdict(receipt) == "unresolved"


def test_stale_evidence_from_an_earlier_release_is_refused(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Evidence that qualified an earlier release says nothing about this one.

    The document is valid, within budget and correctly bound by digest; only its subject is the
    earlier release (same product, older revision, older node manifest). A correct digest binds
    the bytes, never the subject, so it does not rescue the evidence, and the receipt stays about
    the verified closure subject rather than the one the evidence names.
    """
    current = _subject(closure_copy)
    stale = _document(closure_copy)
    stale["subject"]["source_revision"] = EARLIER_REVISION
    stale["subject"]["node_artifact_manifest_digest"] = EARLIER_MANIFEST_DIGEST
    assert runtime_evidence.input_schema_errors(stale) == []
    path = _write(tmp_path, stale)
    bound = _bound(path)

    # The same bytes do qualify the release they were collected for.
    (earlier,) = runtime_evidence.qualify_obligation(
        {
            "obligation_id": OID,
            "governing_laws": [{"law_ref": LAW, "verification_class": "external_runtime_evidence"}],
        },
        product_ref="l9.state",
        subject={"source_revision": EARLIER_REVISION, "manifest_digest": EARLIER_MANIFEST_DIGEST},
        loaded=runtime_evidence.load_input(bound),
        law_statements={LAW: STATEMENT},
    )
    assert earlier["status"] == "qualified", earlier["detail"]

    receipt = _run(closure_copy, bound, monkeypatch)
    verify_receipt(receipt)
    record = _budget_record(receipt)
    assert record["status"] == "error", record
    assert record["detail"] == (
        "runtime evidence is about a different subject "
        "(node_artifact_manifest_digest, source_revision)"
    )
    # The digest binding held (the bytes are the bound bytes) and still nothing was judged.
    coordinate = receipt["governing_coordinates"]["runtime_evidence"]
    assert coordinate["digest"] == coordinate["bound_digest"] == bound.digest
    assert record["evidence"]["input"] == coordinate
    assert record["evidence"]["rules"] == [] and record["evidence"]["observed_operations"] == 0
    assert _gate_entry(receipt)["qualification"] == "error"
    assert receipt["observation_or_outcome"]["birth_gate"]["birth_passable"] is False
    assert _verdict(receipt) == "unresolved"
    # The receipt names the verified closure subject and never the one the evidence claims.
    subject = receipt["exact_subject_ref"]
    assert subject["product_ref"] == current["product_ref"]
    assert subject["node_artifact"]["manifest_digest"] == current["node_artifact_manifest_digest"]
    text = json.dumps(receipt)
    assert current["source_revision"] in text
    assert EARLIER_REVISION not in text
    assert EARLIER_MANIFEST_DIGEST not in text


def test_evidence_for_another_statement_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _document(closure_copy, statement="Budgets are advisory."))
    assert "different law statement" in _error_detail(closure_copy, monkeypatch, _bound(path))


def test_insufficient_evidence_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _document(closure_copy, attempts=[]))
    assert "insufficient evidence" in _error_detail(closure_copy, monkeypatch, _bound(path))


def test_attempt_ending_before_it_starts_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = [{"kind": "commit_attempt", "started_ms": 500, "ended_ms": 100}]
    path = _write(tmp_path, _document(closure_copy, attempts))
    assert "ends before it starts" in _error_detail(closure_copy, monkeypatch, _bound(path))


# ── receipt tampering ──────────────────────────────────────────────────────


def _reseal(r: dict[str, Any]) -> dict[str, Any]:
    body = {k: v for k, v in r.items() if k not in ("receipt_identity", "receipt_digest")}
    digest = body_digest(body)
    return {
        **body,
        "receipt_digest": digest,
        "receipt_identity": f"l9-conformance/receipt:{digest}",
    }


def _forge(r: dict[str, Any], mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    forged = copy.deepcopy(r)
    mutate(forged)
    return _reseal(forged)


def _rebind(record: dict[str, Any]) -> None:
    record["evidence_digest"] = qualifiers.evidence_digest(record["evidence"])


def _regate(r: dict[str, Any]) -> None:
    outcome = r["observation_or_outcome"]
    outcome["birth_gate"] = birth_gate(outcome["obligations"], outcome["qualifications"])


def _drop_coordinate(r: dict[str, Any]) -> None:
    del r["governing_coordinates"]["runtime_evidence"]


def _other_input_digest(r: dict[str, Any]) -> None:
    r["governing_coordinates"]["runtime_evidence"]["digest"] = "sha256:" + "2" * 64


def _other_schema_digest(r: dict[str, Any]) -> None:
    new = "sha256:" + "3" * 64
    r["governing_coordinates"]["runtime_evidence"]["schema_digest"] = new
    record = _budget_record(r)
    record["evidence"]["input"]["schema_digest"] = new
    _rebind(record)


def _hide_overrun(r: dict[str, Any]) -> None:
    record = _budget_record(r)
    record["evidence"]["findings"] = [
        {
            "rule_id": "attempts-within-budget",
            "operation_id": "op-1",
            "kind": "commit_attempt",
            "started_ms": 1,
            "ended_ms": 2,
            "budget_ms": 1000,
        }
    ]
    record["status"] = "failed"
    _rebind(record)
    _regate(r)


def _claim_attempts_unjudged(r: dict[str, Any]) -> None:
    record = _budget_record(r)
    record["evidence"]["governed_attempts"] = 0
    _rebind(record)


def _rules_without_bytes(r: dict[str, Any]) -> None:
    record = _budget_record(r)
    record["evidence"]["input"]["digest"] = None
    r["governing_coordinates"]["runtime_evidence"]["digest"] = None
    _rebind(record)


def _status_only(r: dict[str, Any]) -> None:
    _budget_record(r)["status"] = "unqualified"


def _pass_verdict(r: dict[str, Any]) -> None:
    for obligation in r["observation_or_outcome"]["obligations"]:
        if obligation["obligation_id"] == OID:
            obligation["verdict"] = "pass"


@pytest.mark.parametrize(
    "mutate",
    [
        _drop_coordinate,
        _other_input_digest,
        _other_schema_digest,
        _hide_overrun,
        _claim_attempts_unjudged,
        _rules_without_bytes,
        _status_only,
        _pass_verdict,
    ],
)
def test_tampered_runtime_qualification_is_rejected(
    qualified: dict[str, Any], mutate: Callable[[dict[str, Any]], None]
) -> None:
    with pytest.raises(ReceiptInvalid):
        verify_receipt(_forge(qualified, mutate))


# ── runner and entry points ────────────────────────────────────────────────


def test_runtime_evidence_requires_a_qualifying_run(
    closure_copy: Path, evidence_file: Path
) -> None:
    with pytest.raises(runner.RunnerRefusal, match="qualifying run"):
        runner.run(_request(closure_copy, _bound(evidence_file), qualify=False))


def test_cli_digest_option_requires_qualify_and_a_sha256() -> None:
    with pytest.raises(SystemExit):
        runner.main(["--runtime-evidence-digest", "sha256:" + "0" * 64])
    parser = runner.work_dir_parser(None, qualify_option=True)
    with pytest.raises(SystemExit):
        parser.parse_args(["--qualify", "--runtime-evidence-digest", "deadbeef"])
    with pytest.raises(SystemExit):
        runner.work_dir_parser(None).parse_args(["--runtime-evidence-digest", "sha256:" + "0" * 64])


def test_work_dir_binds_the_fixed_evidence_file(closure_copy: Path, tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    path = _write(work, _document(closure_copy))
    digest = sha256_bytes(path.read_bytes())
    seen: list[runner.ClosureRunRequest] = []

    def capture(request: runner.ClosureRunRequest) -> dict[str, Any]:
        seen.append(request)
        raise runner.RunnerRefusal("captured")

    (work / "closure").mkdir()
    (work / "closure/closure.json").write_text("{}", encoding="utf-8")
    code = runner.run_work_dir(
        work, 30.0, "test", capture, qualify=True, runtime_evidence_digest=digest
    )
    assert code == 2
    assert seen[0].runtime_evidence == EvidenceInput(work / "runtime-evidence.json", digest)
    seen.clear()
    runner.run_work_dir(work, 30.0, "test", capture, qualify=True)
    evidence = cast(EvidenceInput, seen[0].runtime_evidence)
    assert evidence.digest is None  # present but unbound: recorded, never read
    seen.clear()
    runner.run_work_dir(work, 30.0, "test", capture, qualify=False)
    assert seen[0].runtime_evidence is None


# ── auditor observations (#15): one read, ordered collection window ───────


def test_runtime_evidence_is_read_once_and_that_read_is_bound(
    closure_copy: Path, evidence_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[EvidenceInput | None] = []
    original = runtime_evidence.load_input

    def counting(evidence: EvidenceInput | None) -> runtime_evidence.LoadedEvidence:
        calls.append(evidence)
        return original(evidence)

    monkeypatch.setattr(runtime_evidence, "load_input", counting)
    monkeypatch.setattr(runner, "load_runtime_evidence", counting)
    receipt = _run(closure_copy, _bound(evidence_file), monkeypatch)
    assert len(calls) == 1
    record = _budget_record(receipt)
    assert record["evidence"]["input"] == receipt["governing_coordinates"]["runtime_evidence"]
    assert record["evidence"]["input"]["digest"] == sha256_file(evidence_file)


def test_collection_window_ending_before_it_starts_is_an_error(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _document(closure_copy)
    document["collection"] = {"from": "2026-12-02T00:00:00Z", "to": "2026-12-01T00:00:00Z"}
    path = _write(tmp_path, document)
    assert "ends before it starts" in _error_detail(closure_copy, monkeypatch, _bound(path))


# ── auditor findings (L9-AUDIT-001; #15 @ 2066357) ──────────────────────────
# Contributed by the independent auditor; fails on the audited head.
#
# F4: an evidence document with two ``laws`` entries for the same law_ref is judged on the
#     first entry only (``next(...)`` in ``_judge_law``). An overrun recorded in the second
#     entry is never judged, and the record says ``qualified``. The input schema does not
#     forbid the duplicate, so the evidence the run read contains an observation that
#     violates the criteria, and the record claims none was found. Either judging every
#     entry (``failed``) or refusing the conflicting document (``error``) keeps the claim
#     inside the evidence (L9-UNKNOWN-001, L9-ASSURANCE-001); ``qualified`` does not.


def test_audit_f4_duplicate_law_entry_cannot_hide_an_overrun(
    closure_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    within = _document(closure_copy, [{"kind": "commit_attempt", "started_ms": 0, "ended_ms": 500}])
    overrun = _document(
        closure_copy, [{"kind": "commit_attempt", "started_ms": 0, "ended_ms": 5000}]
    )
    document = {**within, "laws": [*within["laws"], *overrun["laws"]]}
    path = _write(tmp_path, document)
    receipt = _run(closure_copy, _bound(path), monkeypatch)
    record = _budget_record(receipt)
    assert record["status"] in ("failed", "error"), record
    reasons = receipt["observation_or_outcome"]["birth_gate"]["reasons"]
    assert f"{OID}: qualification {record['status']}" in reasons
    assert _verdict(receipt) == "unresolved"


# ── CONF-G5-DRYRUN: State's #35 witness shape through the binding path (PLACEHOLDER) ──

PLACEHOLDER_DIR = ROOT / "testdata/runtime-evidence-placeholder"
PLACEHOLDER_FILE = PLACEHOLDER_DIR / "PLACEHOLDER.runtime-evidence.af7e1bd.budget-5000ms.json"
PLACEHOLDER_DIGEST = "sha256:87550200183e4d439bca18157cfa1b7843ccb964bc9a26f9155924b4ed4fbaee"
# The last qualified State run (B7 Run A), used as the placeholder's subject.
PLACEHOLDER_SUBJECT = {
    "source_revision": "af7e1bd948aa12c048d16eb8f9e291a611c61dd3",
    "manifest_digest": "sha256:29db32034deaa2a222c2e39dac25cf326b3c585e40f21a01eb81e9011ff3e2ea",
}
# The documented CLI dry run (l9-conformance-run --qualify --runtime-evidence-digest) over the
# rebuilt B7 work dir recorded this evidence digest for STATE-BUDGET-002.
PLACEHOLDER_EVIDENCE_DIGEST = (
    "sha256:08fab813e44c1b95f5ef31f0505f7b7420edfee9049324010d2a6e0c645c33d3"
)


def _placeholder_qualification(evidence: EvidenceInput | None) -> dict[str, Any]:
    (record,) = runtime_evidence.qualify_obligation(
        {
            "obligation_id": OID,
            "governing_laws": [{"law_ref": LAW, "verification_class": "external_runtime_evidence"}],
        },
        product_ref="l9.state",
        subject=PLACEHOLDER_SUBJECT,
        loaded=runtime_evidence.load_input(evidence),
        law_statements={LAW: STATEMENT},
    )
    return record


def test_g5_dryrun_placeholder_is_labelled_and_never_bound_as_evidence() -> None:
    assert sha256_file(PLACEHOLDER_FILE) == PLACEHOLDER_DIGEST
    document = json.loads(PLACEHOLDER_FILE.read_text(encoding="utf-8"))
    assert document["producer"]["id"].startswith("PLACEHOLDER G5-DRYRUN NOT-QUALIFICATION-EVIDENCE")
    assert "PLACEHOLDER" in PLACEHOLDER_FILE.name
    assert "NOT QUALIFICATION EVIDENCE" in (PLACEHOLDER_DIR / "README.md").read_text("utf-8")
    hex_digest = PLACEHOLDER_DIGEST.removeprefix("sha256:")
    citing = [
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "docs").rglob("*")
        if p.is_file()
        and p.suffix in {".json", ".yaml", ".yml"}
        and hex_digest in p.read_text(encoding="utf-8", errors="replace")
    ]
    assert citing == [], f"the placeholder is bound as evidence in {citing}"


def test_g5_dryrun_placeholder_drives_the_binding_path_to_qualified() -> None:
    """The witness's document shape is accepted end to end: schema, subject, statement, rules."""
    assert runtime_evidence.input_schema_errors(json.loads(PLACEHOLDER_FILE.read_text())) == []
    record = _placeholder_qualification(EvidenceInput(PLACEHOLDER_FILE, PLACEHOLDER_DIGEST))
    assert record["status"] == "qualified", record["detail"]
    assert record["detail"] == (
        "2 rule(s) executed over 171 observed operation(s), 1572 governed attempt(s); no finding"
    )
    assert record["evidence_digest"] == PLACEHOLDER_EVIDENCE_DIGEST
    assert record["evidence"]["input"]["digest"] == PLACEHOLDER_DIGEST
    assert record["evidence"]["input"]["bound_digest"] == PLACEHOLDER_DIGEST


def test_g5_dryrun_placeholder_observes_only_two_governed_kinds() -> None:
    """criteria limitations: a qualification attests only the attempt kinds observed."""
    document = json.loads(PLACEHOLDER_FILE.read_text(encoding="utf-8"))
    kinds: dict[str, int] = {}
    for observation in document["laws"][0]["observations"]:
        for attempt in observation["attempts"]:
            kinds[attempt["kind"]] = kinds.get(attempt["kind"], 0) + 1
    assert kinds == {"commit_attempt": 171, "transaction_retry": 1401}


def test_g5_dryrun_placeholder_unbound_is_not_read() -> None:
    record = _placeholder_qualification(EvidenceInput(PLACEHOLDER_FILE, None))
    assert record["status"] == "unqualified"
    assert record["detail"] == (
        "runtime evidence is present but unbound (no caller digest); it was not read"
    )


def test_g5_dryrun_placeholder_never_qualifies_another_subject(
    closure_copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bound to the checked-in compiler closure (State 711da68), the placeholder is an error."""
    receipt = _run(closure_copy, EvidenceInput(PLACEHOLDER_FILE, PLACEHOLDER_DIGEST), monkeypatch)
    record = _budget_record(receipt)
    assert record["status"] == "error"
    assert "different subject" in record["detail"]
    assert _verdict(receipt) == "unresolved"
