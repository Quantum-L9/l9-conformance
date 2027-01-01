"""The status of the proof, as a function of the declaration and the answers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal, get_args

from l9_conformance.sign_in.credentials import Question, questions
from l9_conformance.sign_in.declaration import SignIn

Status = Literal["qualified", "failed", "error", "unqualified"]
# ``no_answer``: the operation raised, or ended in an outcome of class ``unavailable``.
Answer = Literal["true", "not_true", "no_answer"]
ANSWERS: Final = frozenset(get_args(Answer))


@dataclass(frozen=True)
class Asked:
    """One start of the service, and what it answered to every question."""

    answers: Mapping[str, str]  # name of the question -> Answer
    metadata_read: int  # how often the issuer answered
    keys_read: int


@dataclass(frozen=True)
class Seen:
    """What one run saw. ``stopped`` says why a start is missing, and is about no service."""

    issuer_runs: Asked | None
    issuer_stopped: Asked | None
    issuer_named_wrongly: Asked | None
    stopped: str | None = None


@dataclass(frozen=True)
class Result:
    status: Status
    reasons: tuple[str, ...]


def derive(port: SignIn, seen: Seen) -> Result:
    """``failed`` decides first, then ``error``, then ``unqualified``."""
    asked = questions(port)
    failed = [f"the declaration is below the floor: {reason}" for reason in port.below_floor()]
    broken: list[str] = []
    open_: list[str] = []
    starts = (
        ("with the issuer running", seen.issuer_runs),
        ("with the issuer stopped and no key read", seen.issuer_stopped),
        ("with an issuer that names another one", seen.issuer_named_wrongly),
    )
    for where, start in starts:
        if start is None:
            continue
        broken += _unreadable(where, start, asked)
        runs = start is seen.issuer_runs
        for question in asked:
            answer = start.answers.get(question.name)
            if answer == "true" and (question.expected == "not_true" or not runs):
                failed.append(f"{where}, it let in: {question.name} ({question.rule})")
            elif runs and question.expected == "true" and answer != "true":
                open_.append(f"{where}, a genuine token did not sign in: {question.name}")
    if seen.issuer_stopped and (seen.issuer_stopped.metadata_read or seen.issuer_stopped.keys_read):
        broken.append("the issuer answered although it was stopped")
    if seen.issuer_named_wrongly and not seen.issuer_named_wrongly.metadata_read:
        broken.append("nobody read the metadata that names another issuer, so nothing was tried")
    missing = [where for where, start in starts if start is None]
    if missing:
        why = seen.stopped or "nothing says why"
        open_.append(f"not asked {', '.join(missing)}: {why}")
    found: tuple[tuple[Status, list[str]], ...] = (
        ("failed", failed),
        ("error", broken),
        ("unqualified", open_),
    )
    for status, reasons in found:
        if reasons:
            return Result(status, tuple(reasons))
    return Result("qualified", ())


def _unreadable(where: str, start: Asked, asked: tuple[Question, ...]) -> list[str]:
    names = {q.name for q in asked}
    found = [f"{where}, no answer is recorded for: {n}" for n in sorted(names - set(start.answers))]
    found += [f"{where}, nobody asks: {n}" for n in sorted(set(start.answers) - names)]
    found += [
        f"{where}, the answer to {name} is not readable"
        for name, answer in sorted(start.answers.items())
        if answer not in ANSWERS
    ]
    return found
