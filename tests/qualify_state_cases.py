"""Cases for ``.github/workflows/qualify-state.yml`` and ``scripts/qualify_state_verdict.py``.

Not a test module of its own: every test module must be listed in Repo.mk
(tests/test_repo_test_paths.py), and Repo.mk is held by another open change. Until this
file can be listed as ``tests/test_qualify_state_workflow.py``, tests/test_rehearse.py (the
other script suite in the pull-request selection) re-exports these functions so they run.

The receipts built here are SYNTHETIC: just the fields the verdict reads. They are judged
by the pure :func:`qualify_state_verdict.judge`; receipt verification is exercised on a
real receipt elsewhere (tests/test_qualifiers_runtime.py) and in the workflow run itself.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from qualify_state_verdict import NOT_BOUND, RUNTIME_LAW, Run, judge, main

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "qualify-state.yml"

REVISION = "3dedde16c91026d2265746195bcc0208eda5fd4c"
MANIFEST = "sha256:" + "61" * 32
EVIDENCE = "sha256:" + "77" * 32
STATIC_LAWS = ("STATE-DOMAIN-001", "STATE-PROVIDER-001", "STATE-BIRTH-001")

type Doc = dict[str, Any]


def _closure() -> Doc:
    return {
        "product_ref": "l9.state",
        "source_revision": REVISION,
        "artifact_manifest_digest": MANIFEST,
    }


def _receipt(runtime_status: str, *, evidence: str | None = None) -> Doc:
    qualifications = [
        {"law_ref": law, "status": "qualified", "detail": "no finding"} for law in STATIC_LAWS
    ]
    qualifications.append({"law_ref": RUNTIME_LAW, "status": runtime_status, "detail": "detail"})
    receipt: Doc = {
        "exact_subject_ref": {
            "product_ref": "l9.state",
            "implementation": {"source_revision": REVISION},
            "node_artifact": {"manifest_digest": MANIFEST},
        },
        "governing_coordinates": {},
        "observation_or_outcome": {
            "overall_verdict": "unresolved",
            "birth_gate": {"birth_passable": runtime_status not in ("failed", "error")},
            "obligations": [
                {"obligation_id": "obl.replay", "verdict": "pass"},
                {"obligation_id": f"obl.{RUNTIME_LAW}", "verdict": "unresolved"},
            ],
            "qualifications": qualifications,
        },
    }
    if evidence is not None:
        receipt["governing_coordinates"]["runtime_evidence"] = {
            "bound_digest": evidence,
            "digest": evidence,
        }
    return receipt


def _run(
    receipt: Doc | None,
    *,
    expect: str = "qualified",
    exit_code: int = 1,
    evidence: str | None = None,
    **changes: Any,
) -> Run:
    fields: dict[str, Any] = {
        "expect": expect,
        "exit_code": exit_code,
        "state_revision": REVISION,
        "receipt": receipt,
        "closure": _closure(),
        "evidence_digest": evidence,
        "evidence_file_digest": evidence,
    }
    return Run(**(fields | changes))


def _with_evidence(status: str) -> Run:
    return _run(_receipt(status, evidence=EVIDENCE), evidence=EVIDENCE)


def test_verdict_qualified_with_evidence_is_ok() -> None:
    verdict = judge(_with_evidence("qualified"))
    assert verdict.ok, verdict.problems
    assert "runtime evidence bound" in verdict.headline
    assert verdict.notes == []


def test_verdict_without_evidence_is_ok_and_says_evidence_is_not_bound() -> None:
    verdict = judge(_run(_receipt("unqualified")))
    assert verdict.ok, verdict.problems
    assert NOT_BOUND in verdict.headline
    assert any(NOT_BOUND in note for note in verdict.notes)


@pytest.mark.parametrize("status", ["unqualified", "error", "failed", "maybe"])
def test_verdict_with_evidence_fails_unless_budget_law_is_qualified(status: str) -> None:
    verdict = judge(_with_evidence(status))
    assert not verdict.ok
    assert any(RUNTIME_LAW in problem for problem in verdict.problems)


@pytest.mark.parametrize("status", ["error", "failed"])
def test_verdict_without_evidence_still_fails_on_error_or_failed(status: str) -> None:
    assert not judge(_run(_receipt(status))).ok


def test_verdict_fails_when_a_static_law_is_not_qualified() -> None:
    receipt = _receipt("unqualified")
    receipt["observation_or_outcome"]["qualifications"][0]["status"] = "unqualified"
    verdict = judge(_run(receipt))
    assert not verdict.ok
    assert any(STATIC_LAWS[0] in problem for problem in verdict.problems)


@pytest.mark.parametrize("exit_code", [2, 1, 0, 3])
def test_verdict_no_receipt_fails_when_qualification_is_expected(exit_code: int) -> None:
    assert not judge(_run(None, exit_code=exit_code)).ok


def test_verdict_birth_passable_false_fails() -> None:
    receipt = _receipt("qualified", evidence=EVIDENCE)
    receipt["observation_or_outcome"]["birth_gate"]["birth_passable"] = False
    verdict = judge(_run(receipt, evidence=EVIDENCE))
    assert not verdict.ok
    assert any("birth_passable" in problem for problem in verdict.problems)


@pytest.mark.parametrize("outcome", ["fail", "error", "skipped"])
def test_verdict_failed_errored_or_unknown_obligation_fails(outcome: str) -> None:
    receipt = _receipt("qualified", evidence=EVIDENCE)
    receipt["observation_or_outcome"]["obligations"][0]["verdict"] = outcome
    assert not judge(_run(receipt, evidence=EVIDENCE)).ok


@pytest.mark.parametrize(
    "path",
    [
        ("exact_subject_ref", "node_artifact", "manifest_digest"),
        ("exact_subject_ref", "implementation", "source_revision"),
        ("exact_subject_ref", "product_ref"),
        ("governing_coordinates", "runtime_evidence", "digest"),
        ("governing_coordinates", "runtime_evidence", "bound_digest"),
    ],
)
@pytest.mark.parametrize("change", ["other", "missing"])
def test_verdict_subject_or_evidence_mismatch_fails(path: tuple[str, ...], change: str) -> None:
    receipt = _receipt("qualified", evidence=EVIDENCE)
    holder = receipt
    for key in path[:-1]:
        holder = holder[key]
    if change == "missing":
        del holder[path[-1]]
    else:
        holder[path[-1]] = "sha256:" + "00" * 32
    verdict = judge(_run(receipt, evidence=EVIDENCE))
    assert not verdict.ok
    assert any(path[-1] in problem for problem in verdict.problems)


def test_verdict_fails_on_missing_fields_and_unverified_receipt() -> None:
    good = _receipt("qualified", evidence=EVIDENCE)
    for section in ("exact_subject_ref", "observation_or_outcome"):
        receipt = copy.deepcopy(good)
        del receipt[section]
        assert not judge(_run(receipt, evidence=EVIDENCE)).ok
    for key in ("birth_gate", "obligations", "qualifications"):
        receipt = copy.deepcopy(good)
        del receipt["observation_or_outcome"][key]
        assert not judge(_run(receipt, evidence=EVIDENCE)).ok
    assert not judge(_run(good, evidence=EVIDENCE, verification_error="digest mismatch")).ok
    assert not judge(_run(good, evidence=EVIDENCE, closure=None)).ok
    assert not judge(_run(good, evidence=EVIDENCE, evidence_file_digest="sha256:" + "00" * 32)).ok
    assert not judge(_run(good, evidence=EVIDENCE, state_revision="f" * 40)).ok
    # A receipt that binds evidence the caller did not supply is not a no-evidence run.
    assert not judge(_run(good)).ok


def test_verdict_expected_refusal() -> None:
    refused = judge(_run(None, expect="refused-or-error", exit_code=2, evidence=EVIDENCE))
    assert refused.ok, refused.problems
    assert "refused" in refused.headline
    # No receipt without a refusal is unknown, never the expected outcome.
    for exit_code in (0, 1, 3):
        run = _run(None, expect="refused-or-error", exit_code=exit_code, evidence=EVIDENCE)
        assert not judge(run).ok
    # A refusal that left a receipt behind is inconsistent.
    stale = _run(_receipt("error"), expect="refused-or-error", exit_code=2, evidence=EVIDENCE)
    assert not judge(stale).ok


@pytest.mark.parametrize(
    ("status", "ok"),
    [("error", True), ("unqualified", True), ("qualified", False), ("failed", False)],
)
def test_verdict_expected_non_qualification(status: str, ok: bool) -> None:
    run = _run(_receipt(status, evidence=EVIDENCE), expect="refused-or-error", evidence=EVIDENCE)
    assert judge(run).ok is ok
    unverified = _run(
        _receipt(status, evidence=EVIDENCE),
        expect="refused-or-error",
        evidence=EVIDENCE,
        verification_error="digest mismatch",
    )
    assert not judge(unverified).ok


def test_verdict_cli_fails_closed_on_absent_or_unparsable_receipt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "closure").mkdir()
    (tmp_path / "closure" / "closure.json").write_text(json.dumps(_closure()), encoding="utf-8")
    summary = tmp_path / "summary.md"
    base = ["--work", str(tmp_path), "--state-revision", REVISION, "--summary", str(summary)]
    assert main([*base, "--exit-code", "1", "--expect", "qualified"]) == 1
    assert main([*base, "--exit-code", "2", "--expect", "refused-or-error"]) == 0
    (tmp_path / "receipt.json").write_text("{not json", encoding="utf-8")
    assert main([*base, "--exit-code", "1", "--expect", "qualified"]) == 1
    assert main([*base, "--exit-code", "1", "--expect", "refused-or-error"]) == 1
    assert main([*base, "--exit-code", "2", "--expect", "refused-or-error"]) == 1
    # A synthetic receipt does not verify, so it qualifies nothing.
    (tmp_path / "receipt.json").write_text(json.dumps(_receipt("unqualified")), encoding="utf-8")
    assert main([*base, "--exit-code", "1", "--expect", "qualified"]) == 1
    assert "does not verify" in capsys.readouterr().out
    assert "## L9 State qualification" in summary.read_text(encoding="utf-8")


# --- the workflow file -----------------------------------------------------------------


def _workflow() -> Doc:
    return cast(Doc, yaml.safe_load(WORKFLOW.read_text(encoding="utf-8")))


def _steps() -> list[Doc]:
    jobs = cast(dict[str, Doc], _workflow()["jobs"])
    assert list(jobs) == ["qualify"]
    return cast(list[Doc], jobs["qualify"]["steps"])


def test_workflow_is_dispatch_only_with_the_declared_inputs() -> None:
    # PyYAML reads the bare key `on` as the boolean True (YAML 1.1).
    workflow = cast(dict[object, Doc], _workflow())
    triggers = workflow[True]
    assert list(triggers) == ["workflow_dispatch"]
    inputs = cast(dict[str, Doc], triggers["workflow_dispatch"]["inputs"])
    assert set(inputs) == {
        "state-revision",
        "fault-witness-run-id",
        "runtime-evidence-digest",
        "expect",
    }
    assert inputs["state-revision"]["required"] is True
    assert inputs["fault-witness-run-id"]["required"] is False
    assert inputs["runtime-evidence-digest"]["required"] is False
    assert inputs["expect"]["type"] == "choice"
    assert inputs["expect"]["default"] == "qualified"
    assert inputs["expect"]["options"] == ["qualified", "refused-or-error"]


def test_workflow_permissions_are_minimal() -> None:
    workflow = _workflow()
    assert workflow["permissions"] == {}
    job = cast(Doc, workflow["jobs"]["qualify"])
    assert job["permissions"] == {"contents": "read"}
    assert "services" not in job  # the replay runs on the in-memory store


def test_workflow_actions_are_pinned_to_full_commit_shas() -> None:
    uses = [cast(str, step["uses"]) for step in _steps() if "uses" in step]
    assert len(uses) >= 4
    for reference in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}", reference), reference


def test_workflow_run_blocks_interpolate_no_expression() -> None:
    runs = [cast(str, step["run"]) for step in _steps() if "run" in step]
    assert runs
    for script in runs:
        assert "${{" not in script, script
    # The inputs reach the shell only as environment variables, validated first.
    first = _steps()[0]
    assert "uses" not in first
    for pattern in ("^[0-9a-f]{40}$", "^[0-9]{1,20}$", "^sha256:[0-9a-f]{64}$"):
        assert pattern in first["run"]
    env = cast(dict[str, str], _workflow()["jobs"]["qualify"]["env"])
    assert env["STATE_REVISION"] == "${{ inputs.state-revision }}"
    assert env["FAULT_WITNESS_RUN_ID"] == "${{ inputs.fault-witness-run-id }}"
    assert env["RUNTIME_EVIDENCE_DIGEST"] == "${{ inputs.runtime-evidence-digest }}"
    assert env["EXPECT"] == "${{ inputs.expect }}"


def test_workflow_has_the_three_read_only_checkouts() -> None:
    checkouts = [
        cast(Doc, step["with"])
        for step in _steps()
        if cast(str, step.get("uses", "")).startswith("actions/checkout@")
    ]
    by_repository = {cast(str | None, c.get("repository")): c for c in checkouts}
    assert set(by_repository) == {None, "Quantum-L9/l9-state", "Quantum-L9/.github"}
    assert len(checkouts) == 3
    for checkout in checkouts:
        assert checkout["persist-credentials"] is False
    assert "token" not in by_repository[None]
    assert by_repository["Quantum-L9/l9-state"]["ref"] == "${{ inputs.state-revision }}"
    assert by_repository["Quantum-L9/.github"]["ref"] == "${{ steps.pins.outputs.authority }}"


def test_workflow_uses_one_secret_for_cross_repository_reads_only() -> None:
    text = "\n".join(
        line for line in WORKFLOW.read_text(encoding="utf-8").splitlines() if "#" not in line[:8]
    )
    assert set(re.findall(r"secrets\.(\w+)", text)) == {"GH_TOKEN"}
    holders = [step["name"] for step in _steps() if "secrets." in json.dumps(step)]
    assert holders == [
        "Check out Quantum-L9/l9-state at the revision to qualify (read-only)",
        "Check out Quantum-L9/.github at the locked authority revision (read-only)",
        "Fetch the runtime evidence (l9-deploy Fault Witness artifact)",
    ]


def test_workflow_runs_the_existing_cli_then_the_verdict_and_uploads_records() -> None:
    steps = {cast(str, step["name"]): step for step in _steps()}
    run = cast(str, steps["Run l9-conformance-run --qualify"]["run"])
    assert "l9-conformance-run" in run and "--qualify" in run
    assert '--runtime-evidence-digest "$RUNTIME_EVIDENCE_DIGEST"' in run
    judge_step = cast(str, steps["Judge the run"]["run"])
    assert "conformance/scripts/qualify_state_verdict.py" in judge_step
    assert (ROOT / "scripts" / "qualify_state_verdict.py").is_file()
    evidence = steps["Fetch the runtime evidence (l9-deploy Fault Witness artifact)"]
    assert evidence["if"] == "inputs.fault-witness-run-id != ''"
    assert "evidence/runtime-evidence.fault-witness.json" in evidence["run"]
    assert 'name="fault-witness-$FAULT_WITNESS_RUN_ID"' in evidence["run"]
    upload = steps["Upload the records"]
    assert upload["if"] == "always()"
    assert upload["with"]["name"] == "state-qualification-${{ github.run_id }}"
