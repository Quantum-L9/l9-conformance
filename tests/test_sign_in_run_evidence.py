"""No sign-in is qualified by evidence that lacks a part, says a fact twice or denies itself.

Finding F64-2. Every document here is the evidence of the honest **synthetic** run with
something changed. It is skipped where no PostgreSQL server is installed.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any

import evidence_changes as changes
import pytest
import test_sign_in_run as whole
from sign_in_run_golden import PORT

from l9_conformance.service import coherence, rules
from l9_conformance.service.declared import Declared
from l9_conformance.service.run_probe import Stopped
from l9_conformance.sign_in import records, run_probe
from l9_conformance.sign_in.result import Result, worst

Doc = dict[str, Any]
Honest = tuple[Doc, Declared, list[str]]
Change = Callable[[Doc], Doc]
admitted_release = whole.admitted_release
postgresql = whole.postgresql
honest = whole.honest
STATUS = whole._status  # pyright: ignore[reportPrivateUsage]
ENTRY = ("ports", 0)
STARTS = (*ENTRY, "starts")
STOPPED = {"step": "look", "reason": "the disk is full", "about": None}


def _put(*path: str | int, to: Any) -> Change:
    return lambda document: changes.put(document, path, to)


def _out(*path: str | int) -> Change:
    return lambda document: changes.without(document, path)


def _twice(*path: str | int, **other: Any) -> Change:
    def change(document: Doc) -> Doc:
        changed = changes.twice(document, path)
        changes.at(changed, path[:-1])[-1].update(other)
        return changed

    return change


def _both(*several: Change) -> Change:
    def change(document: Doc) -> Doc:
        for one in several:
            document = one(document)
        return document

    return change


LET_IN = _put(*STARTS, 0, "answers", "no algorithm", to="true")
# name -> (change, the status, a reason)
CASES: dict[str, tuple[Change, str, str]] = {
    # what is missing
    "no_installation": (_put("installation", to=None), "unqualified", "what was installed"),
    "no_database": (_out("servers", 0), "unqualified", "which postgresql was started"),
    "no_issuer": (_out("servers", 1), "unqualified", "sign-in-issuer was started"),
    "no_contract": (
        _put(*ENTRY, "behavior_contract_digests", to=[]),
        "unqualified",
        "nothing says what the behavior contract is",
    ),
    "no_store": (
        _put(*ENTRY, "store_document_digest", to=None),
        "unqualified",
        "nothing says what the store document is",
    ),
    "no_file": (
        _put(*ENTRY, "adapter_files", to=[]),
        "unqualified",
        "nothing says what a file of the store is",
    ),
    "no_port": (_put("ports", to=[]), "unqualified", "says nothing about this port"),
    "a_start_left_out": (_out(*STARTS, 1), "unqualified", "nothing says why"),
    "stopped": (
        _put("stopped", to=STOPPED),
        "unqualified",
        "recorded as stopped at look: the disk",
    ),
    "port_stopped": (_put(*ENTRY, "stopped", to=STOPPED), "unqualified", "stopped at look"),
    "answers_and_no_end": (
        _put(*STARTS, 1, "outcome", to="too_slow"),
        "unqualified",
        "the start issuer_stopped has answers, and the service did not answer in the time",
    ),
    # what cannot both hold
    "no_answers": (_put(*STARTS, 0, "answers", to=None), "error", "no answer is recorded"),
    "answered_and_failed": (
        _put(*STARTS, 0, "exception", to="OSError"),
        "error",
        "issuer_runs is recorded as answered and as failed",
    ),
    "no_keys": (
        _put(*STARTS, 0, "issuer_answered", "keys", to=0),
        "error",
        "the issuer gave no key to anybody",
    ),
    "no_metadata": (
        _put(*STARTS, 0, "issuer_answered", "metadata", to=0),
        "error",
        "the issuer gave no key to anybody",
    ),
    "a_port_twice": (_twice(*ENTRY), "error", f"{PORT} is recorded twice"),
    "another_port": (_twice(*ENTRY, port_ref="x"), "error", "x is no sign-in the closure lets"),
    "a_start_twice": (_twice(*STARTS, 1), "error", "the start issuer_stopped is recorded twice"),
    "a_server_twice": (_twice("servers", 0), "error", "the server postgresql is recorded twice"),
    "another_operation": (_put(*ENTRY, "operation", to="x"), "error", "through another operation"),
    "another_contract": (
        _put(*ENTRY, "behavior_contract_digests", to=[f"sha256:{'0' * 64}"]),
        "error",
        "the behavior contract is not the bound one",
    ),
    "another_store": (
        _put(*ENTRY, "store_document_digest", to=f"sha256:{'0' * 64}"),
        "error",
        "the store document is not the bound one",
    ),
    "another_file": (
        _put(*ENTRY, "adapter_files", 0, "sha256", to=f"sha256:{'0' * 64}"),
        "error",
        "a file of the store is not the bound one",
    ),
    "a_stranger_installed": (
        _twice("installation", "distributions", 0, name="stray"),
        "error",
        "recorded as what is bound, and its distributions are others",
    ),
    "a_distribution_twice": (
        _twice("installation", "distributions", 0),
        "error",
        "is recorded twice",
    ),
    # a credential that was let in decides first, wherever it stands
    "let_in_first": (_both(_twice(*STARTS, 0), LET_IN), "failed", "it let in: no algorithm"),
    "let_in_last": (
        lambda d: changes.put(
            changes.twice(d, (*STARTS, 0)), (*STARTS, 3, "answers", "no algorithm"), "true"
        ),
        "failed",
        "it let in: no algorithm",
    ),
    "let_in_by_the_first_port": (_both(_twice(*ENTRY), LET_IN), "failed", "let in: no algorithm"),
    "let_in_before_it_stopped": (_both(LET_IN, _put("stopped", to=STOPPED)), "failed", "let in"),
    "let_in_and_no_end": (
        _both(LET_IN, _put(*STARTS, 0, "outcome", to="ended")),
        "failed",
        "it let in: no algorithm",
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_what_is_missing_or_denied_is_never_qualified(honest: Honest, name: str) -> None:
    evidence, declared, _ = honest
    change, status, reason = CASES[name]
    changed = change(evidence)
    assert coherence.form(changed, run_probe.SCHEMA) is None
    result = STATUS(changed, declared)
    assert result.status == status
    assert reason in "\n".join(result.reasons)


@pytest.mark.parametrize("which", [0, 1, 2])
def test_a_start_recorded_twice_is_read_twice(honest: Honest, which: int) -> None:
    """Both ways round, in every start."""
    evidence, declared, _ = honest
    doubled = changes.twice(evidence, (*STARTS, which))
    for place in (which, 3):
        changed = changes.put(doubled, (*STARTS, place, "answers", "no end"), "true")
        assert STATUS(changed, declared).status == "failed"


def test_what_the_closure_cannot_give_was_not_run(honest: Honest) -> None:
    evidence, declared, _ = honest
    poor = dataclasses.replace(declared, lock_digest=None)
    result = STATUS({**evidence, "subject": rules.subject(poor)}, poor)
    assert result.status == "error"
    assert "the closure holds no lock" in result.reasons[0]


def test_a_reader_who_knows_no_behavior_finds_no_contradiction(
    honest: Honest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A receipt states the stores and the declaration of the sign-in, and no behavior."""
    evidence, declared, _ = honest
    manifest = records.manifest(declared)
    stated = {k: v for k, v in manifest["emission"].items() if k != records.BEHAVIOR}

    def less(_: Any) -> Any:
        return {**manifest, "emission": stated}

    monkeypatch.setattr(records, "manifest", less)
    assert STATUS(evidence, declared).status == "qualified"
    another = changes.put(evidence, (*ENTRY, "behavior_contract_digests"), [])
    assert STATUS(another, declared).status == "unqualified"


def test_a_port_no_contract_states_was_not_asked(
    honest: Honest, monkeypatch: pytest.MonkeyPatch
) -> None:
    evidence, declared, _ = honest

    def nothing(*_: Any) -> Any:
        raise Stopped("records", "no bound contract states its operation", PORT)

    monkeypatch.setattr(records, "operation_of", nothing)
    assert STATUS(evidence, declared).status == "error"


def test_the_worst_of_several_decides() -> None:
    good, open_ = Result("qualified", ()), Result("unqualified", ("a",))
    error, failed = Result("error", ("b",)), Result("failed", ("c",))
    assert worst([good, good]) == good
    assert worst([good, open_]) == open_
    assert worst([open_, error, good]) == error
    assert worst([error, failed, Result("failed", ("c", "d"))]) == Result("failed", ("c", "d"))


# ── every part, one after the other ──────────────────────────────────────────


GOOD = ("qualified",)


def _ends(document: Doc, declared: Declared) -> str | None:
    try:
        return STATUS(document, declared).status
    except rules.EvidenceOfAnother:
        return None


def _may_be_absent(evidence: Doc, path: changes.Path) -> bool:
    """The toolchain is written as far as the tools were found. A lock can hold a distribution for
    another platform, so one that is locked and not bound need not be installed."""
    locked = path[:2] == ("installation", "distributions") and len(path) == 3
    return path[0] == "toolchain" or (locked and changes.at(evidence, path)["name"] == "uvicorn")


def test_no_part_can_be_taken_out_or_left_open_unnoticed(honest: Honest) -> None:
    evidence, declared, _ = honest
    places = list(changes.parts(evidence))
    assert len(places) > 200
    unnoticed: list[Any] = []
    for path in places:
        nothing = changes.at(evidence, path) is None
        if (
            not _may_be_absent(evidence, path)
            and _ends(changes.without(evidence, path), declared) in GOOD
        ):
            unnoticed.append(("out", path))
        if not nothing and _ends(changes.put(evidence, path, None), declared) in GOOD:
            unnoticed.append(("open", path))
    assert unnoticed == []


def test_nothing_can_be_said_twice_unnoticed(honest: Honest) -> None:
    evidence, declared, _ = honest
    entries = [p for p in changes.parts(evidence) if isinstance(p[-1], int)]
    assert len(entries) > 8
    unnoticed = [p for p in entries if _ends(changes.twice(evidence, p), declared) in GOOD]
    assert unnoticed == []


def test_a_document_of_another_form_decides_nothing_and_raises_nothing(honest: Honest) -> None:
    evidence, declared, _ = honest
    places = [p for p in changes.parts(evidence) if p[-2:-1] != ("answers",)]
    for path in places:
        for value in (7, "x", [], {}, [None], {"x": None}, True):
            changed = changes.put(evidence, path, value)
            if coherence.form(changed, run_probe.SCHEMA):
                assert _ends(changed, declared) not in GOOD, (path, value)
    with pytest.raises(rules.EvidenceOfAnother):
        run_probe.judge({}, declared)
