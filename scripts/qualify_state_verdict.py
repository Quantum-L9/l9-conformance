#!/usr/bin/env python3
"""Judge one ``l9-conformance-run --qualify`` run over an L9 State closure.

This is the verdict step of ``.github/workflows/qualify-state.yml``. It runs nothing and
repairs nothing: it reads the work directory the runner used, re-verifies the receipt
with :func:`l9_conformance.receipt.verify_receipt_inputs` and
:func:`l9_conformance.receipt.verify_qualifications`, and decides whether the run meets
the stated expectation. The work directory has the runner's fixed layout::

    <work>/closure/closure.json      the compiler's conformance closure
    <work>/receipt.json              the runner's receipt (absent after a refusal)
    <work>/runtime-evidence.json     the bound runtime evidence (optional)

Expectations (``--expect``):

``qualified``
    A receipt exists and verifies; its subject is the closure's node artifact at the
    given State revision, product ``l9.state``; ``birth_passable`` is true; no obligation
    is ``fail`` or ``error``; every qualification is ``qualified``. Without runtime
    evidence, STATE-BUDGET-002 ``unqualified`` is accepted and reported as "runtime
    evidence not bound". With runtime evidence (``--evidence-digest``), STATE-BUDGET-002
    must be ``qualified`` and the receipt must record that evidence.

``refused-or-error``
    For negative runs. The runner refused (exit 2, no receipt), or a verified receipt
    records STATE-BUDGET-002 as ``error`` or ``unqualified``. ``qualified`` fails.

Anything unknown is a failure: a missing or unparseable receipt or closure, a missing
field, an unknown verdict or status, an unexpected exit code. Exit 0 when the
expectation is met, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, cast

RUNTIME_LAW: Final = "STATE-BUDGET-002"
PRODUCT_REF: Final = "l9.state"
EXPECT_QUALIFIED: Final = "qualified"
EXPECT_REFUSED: Final = "refused-or-error"
OBLIGATION_VERDICTS: Final = frozenset({"pass", "fail", "error", "unresolved"})
QUALIFICATION_STATUSES: Final = frozenset({"qualified", "failed", "error", "unqualified"})
NOT_BOUND: Final = "RUNTIME EVIDENCE NOT BOUND"
_DIGEST: Final = re.compile(r"sha256:[0-9a-f]{64}")
_REVISION: Final = re.compile(r"[0-9a-f]{40}")

type Doc = dict[str, Any]


@dataclass(frozen=True)
class Run:
    """Everything the verdict is judged from. ``None`` always means absent or unreadable."""

    expect: str
    exit_code: int
    state_revision: str
    receipt: Doc | None
    closure: Doc | None
    evidence_digest: str | None = None  # the digest the caller bound; None: no evidence run
    evidence_file_digest: str | None = None  # sha256 of <work>/runtime-evidence.json
    verification_error: str | None = None  # why the receipt did not verify
    load_errors: tuple[str, ...] = ()


@dataclass
class Verdict:
    ok: bool = False
    headline: str = ""
    problems: list[str] = field(default_factory=lambda: list[str]())
    notes: list[str] = field(default_factory=lambda: list[str]())


def _get(document: object, *path: str) -> object:
    """The value at ``path``, or ``None`` when any step is missing or not a mapping."""
    for key in path:
        if not isinstance(document, dict):
            return None
        document = cast(Doc, document).get(key)
    return document


def _records(document: Doc | None, key: str) -> list[Doc]:
    found = _get(document, "observation_or_outcome", key)
    if not isinstance(found, list):
        return []
    return [cast(Doc, item) for item in cast(list[object], found) if isinstance(item, dict)]


def _runtime_status(receipt: Doc | None) -> object:
    """STATE-BUDGET-002's status; ``None`` unless exactly one record names the law."""
    named = [
        record.get("status")
        for record in _records(receipt, "qualifications")
        if record.get("law_ref") == RUNTIME_LAW
    ]
    return named[0] if len(named) == 1 else None


def _require(problems: list[str], label: str, actual: object, expected: object) -> None:
    if actual != expected:
        problems.append(f"{label} is {actual!r}, expected {expected!r}")


def _judge_qualified(run: Run, verdict: Verdict) -> None:
    problems = verdict.problems
    problems.extend(run.load_errors)
    if run.exit_code == 2:
        problems.append("the runner refused the run (exit 2); no receipt was written")
    elif run.exit_code not in (0, 1):
        problems.append(f"unexpected runner exit code {run.exit_code}")
    if run.closure is None:
        problems.append("the conformance closure is missing or unreadable")
    if run.receipt is None:
        problems.append("no receipt: nothing was qualified")
        return
    if run.verification_error is not None:
        problems.append(f"the receipt does not verify: {run.verification_error}")
    receipt, closure = run.receipt, run.closure

    _require(problems, "closure product_ref", _get(closure, "product_ref"), PRODUCT_REF)
    _require(
        problems, "closure source_revision", _get(closure, "source_revision"), run.state_revision
    )
    subject = _get(receipt, "exact_subject_ref")
    _require(problems, "receipt subject product_ref", _get(subject, "product_ref"), PRODUCT_REF)
    _require(
        problems,
        "receipt subject source_revision",
        _get(subject, "implementation", "source_revision"),
        run.state_revision,
    )
    manifest = _get(closure, "artifact_manifest_digest")
    if not isinstance(manifest, str) or not _DIGEST.fullmatch(manifest):
        problems.append(f"closure artifact_manifest_digest is {manifest!r}, not a sha256 digest")
    _require(
        problems,
        "receipt subject node artifact manifest_digest",
        _get(subject, "node_artifact", "manifest_digest"),
        manifest,
    )

    overall = _get(receipt, "observation_or_outcome", "overall_verdict")
    if (run.exit_code == 0) != (overall == "pass"):
        problems.append(f"exit code {run.exit_code} disagrees with overall_verdict {overall!r}")
    passable = _get(receipt, "observation_or_outcome", "birth_gate", "birth_passable")
    if passable is not True:
        problems.append(f"birth_passable is {passable!r}, expected true")

    obligations = _records(receipt, "obligations")
    if not obligations:
        problems.append("the receipt records no obligations")
    for obligation in obligations:
        name, outcome = obligation.get("obligation_id"), obligation.get("verdict")
        if outcome not in OBLIGATION_VERDICTS:
            problems.append(f"obligation {name!r} has unknown verdict {outcome!r}")
        elif outcome in ("fail", "error"):
            problems.append(f"obligation {name!r} is {outcome}")

    qualifications = _records(receipt, "qualifications")
    if not qualifications:
        problems.append("the receipt records no qualifications (was the run made with --qualify?)")
    runtime = [q for q in qualifications if q.get("law_ref") == RUNTIME_LAW]
    if len(runtime) != 1:
        problems.append(f"expected exactly one {RUNTIME_LAW} qualification, found {len(runtime)}")
    with_evidence = run.evidence_digest is not None
    for record in qualifications:
        law, status = record.get("law_ref"), record.get("status")
        if status not in QUALIFICATION_STATUSES:
            problems.append(f"qualification {law!r} has unknown status {status!r}")
        elif status == "qualified":
            continue
        elif law == RUNTIME_LAW and status == "unqualified" and not with_evidence:
            verdict.notes.append(
                f"{NOT_BOUND}: {RUNTIME_LAW} is unqualified ({record.get('detail')}). "
                "This run qualifies the closure and the static laws only."
            )
        else:
            problems.append(f"qualification {law!r} is {status}: {record.get('detail')}")

    bound = _get(receipt, "governing_coordinates", "runtime_evidence")
    if with_evidence:
        _require(
            problems,
            "runtime evidence file sha256",
            run.evidence_file_digest,
            run.evidence_digest,
        )
        for key in ("bound_digest", "digest"):
            _require(
                problems,
                f"receipt runtime_evidence.{key}",
                _get(bound, key),
                run.evidence_digest,
            )
    elif bound is not None:
        problems.append("the receipt binds runtime evidence although none was supplied")

    if with_evidence:
        verdict.headline = (
            f"QUALIFIED: closure, static laws and {RUNTIME_LAW} (runtime evidence bound)"
        )
    else:
        verdict.headline = f"CLOSURE AND STATIC QUALIFICATION OK; {NOT_BOUND}"


def _judge_refused(run: Run, verdict: Verdict) -> None:
    problems = verdict.problems
    if run.exit_code == 2:
        if run.receipt is None and not any("receipt" in e for e in run.load_errors):
            verdict.headline = "EXPECTED REFUSAL: the runner refused the run (exit 2, no receipt)"
        else:
            problems.append("exit 2 (refused) but a receipt file is present")
        return
    if run.exit_code not in (0, 1):
        problems.append(f"unexpected runner exit code {run.exit_code}")
        return
    problems.extend(e for e in run.load_errors if "receipt" in e)
    if run.receipt is None:
        problems.append(
            f"exit {run.exit_code} without a readable receipt: neither refused nor judged"
        )
        return
    if run.verification_error is not None:
        problems.append(f"the receipt does not verify: {run.verification_error}")
    status = _runtime_status(run.receipt)
    if status in ("error", "unqualified"):
        verdict.headline = f"EXPECTED NON-QUALIFICATION: {RUNTIME_LAW} is {status}"
        details = [
            q.get("detail")
            for q in _records(run.receipt, "qualifications")
            if q.get("law_ref") == RUNTIME_LAW
        ]
        verdict.notes.append(f"{RUNTIME_LAW} {status}: {details[0]}")
    else:
        problems.append(
            f"{RUNTIME_LAW} qualification status is {status!r}; "
            "a negative run requires error or unqualified"
        )


def judge(run: Run) -> Verdict:
    """Decide whether ``run`` meets its expectation. Pure: reads nothing but ``run``."""
    verdict = Verdict()
    if not _REVISION.fullmatch(run.state_revision):
        verdict.problems.append(f"state revision {run.state_revision!r} is not 40 hex digits")
    if run.evidence_digest is not None and not _DIGEST.fullmatch(run.evidence_digest):
        verdict.problems.append(f"evidence digest {run.evidence_digest!r} is not sha256:<64 hex>")
    if run.expect == EXPECT_QUALIFIED:
        _judge_qualified(run, verdict)
    elif run.expect == EXPECT_REFUSED:
        _judge_refused(run, verdict)
    else:
        verdict.problems.append(f"unknown expectation {run.expect!r}")
    verdict.ok = not verdict.problems
    if not verdict.ok:
        verdict.headline = f"expectation {run.expect!r} not met"
    return verdict


def _load(path: Path, label: str, errors: list[str]) -> Doc | None:
    if not path.is_file():
        return None
    try:
        document = json.loads(path.read_bytes())
    except (OSError, ValueError) as exc:
        errors.append(f"{label} {path.name} is unreadable: {exc}")
        return None
    if not isinstance(document, dict):
        errors.append(f"{label} {path.name} is not a JSON object")
        return None
    return cast(Doc, document)


def _verify(work: Path, receipt: Doc, evidence: Path) -> str | None:
    """Re-derive the receipt from the work directory's bytes; the error text, or ``None``."""
    from l9_conformance.receipt import (
        ReceiptInvalid,
        verify_qualifications,
        verify_receipt_inputs,
    )

    closure_dir = work / "closure"
    binds_evidence = _get(receipt, "governing_coordinates", "runtime_evidence") is not None
    try:
        closure = json.loads((closure_dir / "closure.json").read_bytes())
        fixture_ir = (closure_dir / str(closure["fixture_ir"])).read_bytes()
        verify_receipt_inputs(
            receipt,
            ir_bytes=(closure_dir / str(closure["ir"])).read_bytes(),
            fixture_ir_bytes=fixture_ir,
        )
        verify_qualifications(
            receipt,
            artifact_dir=closure_dir / str(closure["artifact_dir"]),
            fixture_ir_bytes=fixture_ir,
            runtime_evidence_path=evidence if binds_evidence else None,
        )
    except ReceiptInvalid as exc:
        return str(exc)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def load_run(args: argparse.Namespace) -> Run:
    """Read the work directory and re-verify the receipt (when there is one)."""
    from l9_conformance.digests import sha256_file

    work = Path(args.work)
    errors: list[str] = []
    receipt = _load(work / "receipt.json", "receipt", errors)
    closure = _load(work / "closure" / "closure.json", "closure", errors)
    evidence = work / "runtime-evidence.json"
    return Run(
        expect=args.expect,
        exit_code=args.exit_code,
        state_revision=args.state_revision,
        receipt=receipt,
        closure=closure,
        evidence_digest=args.evidence_digest or None,
        evidence_file_digest=sha256_file(evidence) if evidence.is_file() else None,
        verification_error=None if receipt is None else _verify(work, receipt, evidence),
        load_errors=tuple(errors),
    )


def _cell(value: object) -> str:
    text = "—" if value is None or value == "" else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def render(run: Run, verdict: Verdict, facts: dict[str, object], cli_output: str) -> str:
    """The step summary (GitHub Markdown)."""
    receipt, closure = run.receipt, run.closure
    counts = Counter(str(o.get("verdict")) for o in _records(receipt, "obligations"))
    rows: list[tuple[str, object]] = [
        *facts.items(),
        ("State revision", run.state_revision),
        ("Expectation", run.expect),
        ("Runner exit code", run.exit_code),
        ("Authority revision (closure)", _get(closure, "authority_revision")),
        ("Closure artifact_manifest_digest", _get(closure, "artifact_manifest_digest")),
        (
            "Fixture-IR schema bound in the closure",
            _get(closure, "schema_binding", "schemas", "fixture_ir", "ref"),
        ),
        ("Runtime evidence sha256 (file)", run.evidence_file_digest),
        ("Runtime evidence digest (bound by caller)", run.evidence_digest),
        ("Receipt digest", _get(receipt, "receipt_digest")),
        ("Receipt verification", run.verification_error or ("verified" if receipt else None)),
        ("Overall verdict", _get(receipt, "observation_or_outcome", "overall_verdict")),
        ("birth_passable", _get(receipt, "observation_or_outcome", "birth_gate", "birth_passable")),
        (
            "Obligations per verdict",
            ", ".join(f"{count} {name}" for name, count in sorted(counts.items())),
        ),
    ]
    lines = [
        "## L9 State qualification",
        "",
        f"**{'OK' if verdict.ok else 'FAILED'} — {verdict.headline}**",
        "",
        *(f"- :warning: {note}" for note in verdict.notes),
        *(f"- :x: {problem}" for problem in verdict.problems),
        "",
        "| Item | Value |",
        "|---|---|",
        *(f"| {_cell(name)} | `{_cell(value)}` |" for name, value in rows),
        "",
        "| Law | Verification class | Status | Detail | evidence_digest |",
        "|---|---|---|---|---|",
        *(
            f"| {_cell(q.get('law_ref'))} | {_cell(q.get('verification_class'))} "
            f"| **{_cell(q.get('status'))}** | {_cell(q.get('detail'))} "
            f"| `{_cell(q.get('evidence_digest'))}` |"
            for q in _records(receipt, "qualifications")
        ),
        "",
        "A receipt is evidence only: it is not admission and grants no authority.",
        "",
    ]
    if receipt is None or not verdict.ok:
        lines += ["Runner output:", "", "```text", cli_output.strip()[-6000:], "```", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Judge one --qualify run over a State closure.")
    parser.add_argument("--work", required=True, help="the runner's work directory")
    parser.add_argument("--state-revision", required=True)
    parser.add_argument(
        "--exit-code", required=True, type=int, help="l9-conformance-run's exit code"
    )
    parser.add_argument("--expect", required=True, choices=[EXPECT_QUALIFIED, EXPECT_REFUSED])
    parser.add_argument("--evidence-digest", default="", help="sha256:<hex> the run bound, if any")
    parser.add_argument("--cli-output", help="file holding the runner's stdout and stderr")
    parser.add_argument("--summary", help="file to append the Markdown summary to")
    parser.add_argument(
        "--fact", action="append", default=[], metavar="NAME=VALUE", help="extra summary row"
    )
    args = parser.parse_args(argv)

    run = load_run(args)
    verdict = judge(run)
    output = ""
    if args.cli_output and Path(args.cli_output).is_file():
        output = Path(args.cli_output).read_text(encoding="utf-8", errors="replace")
    facts: dict[str, object] = {}
    for item in cast(list[str], args.fact):
        name, _, value = item.partition("=")
        facts[name] = value
    summary = render(run, verdict, facts, output)
    if args.summary:
        with Path(args.summary).open("a", encoding="utf-8") as handle:
            handle.write(summary + "\n")
    print(summary)
    if run.expect == EXPECT_REFUSED and run.exit_code == 2:
        print("Refusal text:\n" + output.strip())
    return 0 if verdict.ok else 1


if __name__ == "__main__":
    sys.exit(main())
