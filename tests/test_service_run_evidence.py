"""No rule is met from evidence that lacks a part, says a fact twice or denies itself.

Findings F61-9 and F61-10. Every document here is the evidence of the conforming **synthetic**
run with something changed.
"""

from __future__ import annotations

import copy
import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import evidence_changes as changes
import pytest
import test_service_run as whole
from service_run_golden import VARIABLE

from l9_conformance.service import coherence, rules
from l9_conformance.service.declared import Declared, Surface

Doc = dict[str, Any]
Conforming = tuple[Doc, Declared, Path]
admitted_release = whole.admitted_release
conforming = whole.conforming
ALL = {"R1", "R2", "R3", "R4", "R5"}
SEEN = "observation"


def _put(*path: str | int, to: Any) -> Callable[[Doc], Doc]:
    return lambda document: changes.put(document, path, to)


def _out(*path: str | int) -> Callable[[Doc], Doc]:
    return lambda document: changes.without(document, path)


def _twice(*path: str | int, **other: Any) -> Callable[[Doc], Doc]:
    """The entry a second time, with other members when some are given."""

    def change(document: Doc) -> Doc:
        changed = changes.twice(document, path)
        changes.at(changed, path[:-1])[-1].update(other)
        return changed

    return change


def _question(asked: str, **other: Any) -> Callable[[Doc], Doc]:
    """The answer to one question a second time."""

    def change(document: Doc) -> Doc:
        places = [q["asked"] for q in document[SEEN]["questions"]]
        return _twice(SEEN, "questions", places.index(asked), **other)(document)

    return change


def _asked(asked: str, **other: Any) -> Callable[[Doc], Doc]:
    """Another fact about one question."""

    def change(document: Doc) -> Doc:
        changed = copy.deepcopy(document)
        next(q for q in changed[SEEN]["questions"] if q["asked"] == asked).update(other)
        return changed

    return change


def _named(*requests: tuple[str, str, str]) -> Callable[[Doc], Doc]:
    named = [dict(zip(("surface", "case", "call"), r, strict=True)) for r in requests]
    return _put("valid_requests", to=named)


def _no_server(document: Doc) -> Doc:
    there = document[SEEN]["installation"]["distributions"]
    left = [d for d in there if d["name"] != coherence.SERVER]
    return changes.put(document, (SEEN, "installation", "distributions"), left)


INSTALLED, START = (SEEN, "installation"), (SEEN, "start")
WITHOUT = (SEEN, "without_variable")
FAILURE = {"step": "build", "reason": "the bound bytes give no wheel", "about": None}
GOOD = ("spend", "spend.within_the_limit", "ask")
NOTHING = {"sha256": f"sha256:{'0' * 64}"}
# name -> (change, the rules that are then not decidable, those that are broken, a reason)
CASES: dict[str, tuple[Callable[[Doc], Doc], set[str], set[str], str]] = {
    # the course of the run
    "nothing_installed": (_put(*INSTALLED, to=None), ALL, set(), "what was installed"),
    "no_start": (_put(*START, to=None), ALL, set(), "nothing says how it started"),
    "installed_and_not": (_put(*INSTALLED, "failure", to=FAILURE), ALL, set(), "and as not ins"),
    "failed_for_no_reason": (_put(*INSTALLED, "outcome", to="failed"), ALL, set(), "says why"),
    "failed_and_started": (
        lambda d: _put(*INSTALLED, "failure", to=FAILURE)(
            _put(*INSTALLED, "outcome", to="failed")(d)
        ),
        ALL - {"R1"},
        {"R1"},
        "it was not installed, and is recorded as started",
    ),
    "no_server": (_no_server, ALL, set(), "no server the run can start"),
    "serves_and_ended": (_put(*START, "exit_code", to=1), ALL, set(), "as serving and as ended"),
    "serves_and_failed": (_put(*START, "exception", to="OSError"), ALL, set(), "and as ended"),
    "ended_without_a_code": (
        _put(*START, "outcome", to="ended"),
        ALL,
        set(),
        "nothing says that it did so by itself",
    ),
    "another_supplier": (_put("ports", 0, "supplied_by", to="x"), ALL, set(), "is supplied by"),
    "a_port_left_out": (_put("ports", to=[]), ALL, set(), "nothing says that urn:l9:synthetic"),
    "a_port_twice": (_twice("ports", 0), ALL, set(), "sign-in:1.0 is recorded twice"),
    # R1
    "no_stop": (_put(SEEN, "stop", to=None), {"R1"}, set(), "nothing says how it ended"),
    "a_package_left_out": (_out(*INSTALLED, "packages", 1), {"R1"}, set(), "which files were"),
    "a_package_twice": (_twice(*INSTALLED, "packages", 0), {"R1"}, set(), "are recorded twice"),
    "a_package_twice_otherwise": (
        _twice(*INSTALLED, "packages", 0, files=[]),
        set(),
        {"R1"},
        "installed files are not the bound ones",
    ),
    "an_unbound_package": (
        _twice(*INSTALLED, "packages", 0, product_ref="l9.stranger"),
        {"R1"},
        set(),
        "l9.stranger is recorded as installed, and is not bound",
    ),
    "a_file_twice": (
        _twice(*INSTALLED, "packages", 0, "files", 0),
        {"R1"},
        set(),
        "is recorded twice",
    ),
    "a_file_twice_otherwise": (
        _twice(*INSTALLED, "packages", 0, "files", 0, **NOTHING),
        set(),
        {"R1"},
        "installed files are not the bound ones",
    ),
    "a_distribution_twice": (
        _twice(*INSTALLED, "distributions", 0),
        {"R1"},
        set(),
        "the distribution l9-syn-core is recorded twice",
    ),
    # R2, R3: the answer of /health is read by both
    "health_not_asked": (_put(SEEN, "health", to=None), {"R2", "R3"}, set(), "gave no answer"),
    "health_silent": (
        _put(SEEN, "health", "status", to=None),
        {"R2", "R3"},
        set(),
        "/health gave no answer",
    ),
    "ready_not_asked": (_put(SEEN, "ready", to=None), {"R3"}, set(), "/ready gave no answer"),
    "without_twice": (_twice(*WITHOUT, 0), {"R3"}, set(), f"without {VARIABLE} is recorded twice"),
    "without_twice_otherwise": (
        _twice(*WITHOUT, 0, outcome="serving"),
        set(),
        {"R3"},
        f"it serves without {VARIABLE}",
    ),
    "without_another": (_twice(*WITHOUT, 0, name="OTHER"), {"R3"}, set(), "does not require"),
    "without_ends_without_a_code": (
        _put(*WITHOUT, 0, "exit_code", to=None),
        {"R3"},
        set(),
        "it neither ended by itself",
    ),
    "without_ends_by_a_signal": (
        _put(*WITHOUT, 0, "exit_code", to=-9),
        {"R3"},
        set(),
        "it neither ended by itself",
    ),
    # R4, R5
    "a_route_twice": (_twice(SEEN, "routes", 0), {"R4"}, set(), "the route POST /spend is rec"),
    "asked_twice": (_question("other_method"), {"R4"}, set(), "answer to other_method is recorded"),
    "asked_twice_otherwise": (
        _question("other_method", status=200),
        set(),
        {"R4"},
        "other_method: 200 and not 405",
    ),
    "valid_twice": (_question("valid_credential"), {"R4", "R5"}, set(), "is recorded twice"),
    "valid_twice_otherwise": (
        _question("valid_credential", status=422),
        {"R4", "R5"},
        set(),
        "so a refusal proves nothing",
    ),
    "a_stranger_twice": (_question("empty_credential"), {"R5"}, set(), "is recorded twice"),
    "a_stranger_let_in_first": (
        lambda d: _asked("empty_credential", status=200)(_question("empty_credential")(d)),
        set(),
        {"R5"},
        "empty_credential is answered 200",
    ),
    "a_stranger_let_in_last": (
        _question("empty_credential", status=200),
        set(),
        {"R5"},
        "empty_credential is answered 200",
    ),
    "asked_of_another": (
        _question("empty_credential", surface="other"),
        {"R5"},
        set(),
        "asked of other, which is not declared",
    ),
    "a_path_of_a_surface": (
        _question("undeclared_path", surface="spend"),
        {"R4"},
        set(),
        "undeclared_path is recorded as asked of spend",
    ),
    "a_credential_of_no_surface": (
        _question("empty_credential", surface=None),
        {"R5"},
        set(),
        "empty_credential is recorded as asked of no surface",
    ),
    "asked_otherwise": (
        _asked("empty_credential", method="GET"),
        {"R5"},
        set(),
        "empty_credential is recorded as asked with GET",
    ),
    "get_asked_otherwise": (
        _asked("other_method", method="POST"),
        {"R4"},
        set(),
        "other_method is recorded as asked with POST",
    ),
    "no_request_named": (_named(), {"R4", "R5"}, set(), "and nothing says which"),
    "a_request_twice": (_named(GOOD, GOOD), {"R4", "R5"}, set(), "is named twice"),
    "a_request_of_another": (
        _named(GOOD, ("other", *GOOD[1:])),
        {"R4", "R5"},
        set(),
        "named for other, which is not declared",
    ),
    "a_request_nobody_bound": (
        _named(("spend", "no_such_case", "ask")),
        {"R4", "R5"},
        set(),
        "the valid request is no call of the bound suite",
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_what_is_missing_or_denied_is_never_met(conforming: Conforming, name: str) -> None:
    evidence, said, _ = conforming
    change, undecided, broken, reason = CASES[name]
    changed = change(evidence)
    assert coherence.form(changed, rules.SCHEMA) is None  # the schema allows every one of them
    ends = rules.judge(changed, said)
    assert {r for r, e in ends.items() if e.end == "broken"} == broken
    assert {r for r, e in ends.items() if e.end == "not_decidable"} == undecided
    assert reason in "\n".join(r for e in ends.values() for r in e.reasons)


# ── what no run can write (notes 2 and 3 of the audit of #67) ────────────────

QUESTIONS = (*coherence.READ_BY,)
ANSWERS: dict[str, tuple[Callable[[int], Callable[[Doc], Doc]], set[str]]] = {
    "/health": (lambda n: _put(SEEN, "health", "status", to=n), {"R2", "R3"}),
    "/ready": (lambda n: _put(SEEN, "ready", "status", to=n), {"R3"}),
    **{
        asked: (lambda n, asked=asked: _asked(asked, status=n), {*coherence.READ_BY[asked]})
        for asked in QUESTIONS
    },
}


def _found(document: Doc, said: Declared, end: str) -> set[str]:
    assert coherence.form(document, rules.SCHEMA) is None
    return {r for r, e in rules.judge(document, said).items() if e.end == end}


def _why(document: Doc, said: Declared) -> str:
    return "\n".join(r for e in rules.judge(document, said).values() for r in e.reasons)


@pytest.mark.parametrize("status", [-9, 0, 99, 100, 1000])
@pytest.mark.parametrize("name", list(ANSWERS))
def test_a_status_no_answer_has_is_none(conforming: Conforming, name: str, status: int) -> None:
    evidence, said, _ = conforming
    change, undecided = ANSWERS[name]
    changed = change(status)(evidence)
    assert _found(changed, said, "broken") == set()
    assert _found(changed, said, "not_decidable") == undecided
    assert f"{name}: {status} is no status an answer can have" in _why(changed, said)


@pytest.mark.parametrize("status", [101, 999])
def test_a_status_an_odd_service_can_answer_is_read(conforming: Conforming, status: int) -> None:
    evidence, said, _ = conforming
    assert _found(_asked("empty_credential", status=status)(evidence), said, "met") == ALL
    changed = _put(SEEN, "ready", "status", to=status)(evidence)
    assert _found(changed, said, "broken") == {"R3"}


def _ends_with(code: int, *path: str | int, **other: Any) -> Callable[[Doc], Doc]:
    def change(document: Doc) -> Doc:
        changed = copy.deepcopy(document)
        changes.at(changed, path).update(exit_code=code, **other)
        return changed

    return change


ENDS: dict[str, tuple[tuple[Any, ...], dict[str, str], set[str]]] = {
    "the start": (START, {"outcome": "ended"}, ALL),
    "the start by a signal": (START, {"outcome": "ended_by_signal"}, ALL),
    f"the start without {VARIABLE}": ((*WITHOUT, 0), {}, {"R3"}),
    "the stop": ((SEEN, "stop"), {}, {"R1"}),
    "the stop of one that was killed": ((SEEN, "stop"), {"outcome": "killed"}, {"R1"}),
    "the stop of one that was gone": ((SEEN, "stop"), {"outcome": "gone_before"}, {"R1"}),
}


@pytest.mark.parametrize("code", [256, 1000, -65, -19])
@pytest.mark.parametrize("name", list(ENDS))
def test_an_exit_code_no_process_has_says_nothing(
    conforming: Conforming, name: str, code: int
) -> None:
    evidence, said, _ = conforming
    path, other, undecided = ENDS[name]
    changed = _ends_with(code, *path, **other)(evidence)
    assert _found(changed, said, "broken") == set()
    assert _found(changed, said, "not_decidable") == undecided
    assert f": {code} is no exit code a process can have" in _why(changed, said)


@pytest.mark.parametrize("code", [0, 3, 143, 255, -15, -9, -1, -64])
def test_a_service_that_leaves_when_told_may_leave_with_any_code(
    conforming: Conforming, code: int
) -> None:
    """One that ends by its SIGTERM has the code -15, one that handles it its own."""
    evidence, said, _ = conforming
    assert _found(_ends_with(code, SEEN, "stop")(evidence), said, "met") == ALL


@pytest.mark.parametrize("name", ["made_up", "print", "__doc__", ""])
def test_an_exception_is_compared_with_the_list_that_bounds_it(
    conforming: Conforming, name: str
) -> None:
    evidence, said, _ = conforming
    told = "the exception it names is no built-in one"
    changed = _put(*WITHOUT, 0, "exception", to=name)(evidence)
    assert _found(changed, said, "not_decidable") == {"R3"}
    assert f"the start without {VARIABLE}: {told}" in _why(changed, said)
    changed = _ends_with(3, *START, outcome="ended", exception=name)(evidence)
    assert _found(changed, said, "not_decidable") == ALL
    assert f"the start: {told}" in _why(changed, said)
    assert "made_up" not in _why(changed, said)
    known = _put(*WITHOUT, 0, "exception", to="KeyError")(evidence)
    assert _found(known, said, "met") == ALL


def test_a_document_of_another_form_breaks_nothing_by_such_a_number(
    conforming: Conforming,
) -> None:
    evidence, said, _ = conforming
    changed = _put("more", to=1)(_put(SEEN, "health", "status", to=0)(evidence))
    assert {e.end for e in rules.judge(changed, said).values()} == {"not_decidable"}


def test_a_silent_health_as_the_run_writes_it_leaves_r2_open(conforming: Conforming) -> None:
    """F61-10. Without an answer the run writes no identity either."""
    evidence, said, _ = conforming
    changed = changes.put(evidence, (SEEN, "health", "status"), None)
    changed[SEEN]["identity"] = None
    ends = rules.judge(changed, said)
    assert (ends["R2"].end, ends["R3"].end) == ("not_decidable", "not_decidable")


def test_a_closure_without_a_surface_has_nothing_asked(conforming: Conforming) -> None:
    evidence, said, _ = conforming
    bare = dataclasses.replace(said, surfaces=())
    changed = copy.deepcopy(evidence)
    changed["valid_requests"] = []
    seen = changed[SEEN]
    seen["questions"] = [q for q in seen["questions"] if q["surface"] is None]
    seen["routes"] = [r for r in seen["routes"] if r["method"] == "GET"]
    ends = rules.judge(changed, bare)
    assert {r for r, e in ends.items() if e.end == "not_decidable"} == {"R4", "R5"}
    assert all("declares no surface" in "\n".join(ends[r].reasons) for r in ("R4", "R5"))


def test_native_code_that_is_listed_is_counted(conforming: Conforming) -> None:
    """Whether an end by itself is held against the service depends on the count."""
    evidence, said, _ = conforming
    path, digest = "l9_syn_service/fast.so", f"sha256:{'1' * 64}"
    files = {**said.composition.subject_files, path: digest}
    more = dataclasses.replace(
        said, composition=dataclasses.replace(said.composition, subject_files=files)
    )
    changed = copy.deepcopy(evidence)
    installation = changed[SEEN]["installation"]
    installation["packages"][0]["files"].append({"path": path, "sha256": digest})
    for counted, end in ((0, "not_decidable"), (1, "met")):
        installation["native_files"] = counted
        assert rules.judge(changed, more)["R1"].end == end


def test_what_has_no_lock_was_not_installed_from_it(conforming: Conforming) -> None:
    evidence, said, _ = conforming
    poor = dataclasses.replace(said, lock_digest=None)
    ends = rules.judge({**evidence, "subject": rules.subject(poor)}, poor)
    assert {e.end for e in ends.values()} == {"not_decidable"}
    assert all("the closure holds no lock" in "\n".join(e.reasons) for e in ends.values())


def test_a_reader_who_knows_less_finds_no_contradiction(conforming: Conforming) -> None:
    """A receipt states neither the entrypoint nor who supplies a port, nor any request."""
    evidence, said, _ = conforming
    cases = {key: (surface, None) for key, (surface, _) in said.cases.items()}
    less = dataclasses.replace(said, entrypoint=None, ports=(), cases=cases)
    assert {e.end for e in rules.judge(evidence, less).values()} == {"met"}


def test_a_request_that_needs_an_earlier_step_was_not_asked(conforming: Conforming) -> None:
    evidence, said, _ = conforming
    surface, request = said.cases[GOOD[1:]]
    cases = {GOOD[1:]: (surface, {**request, "amount": {"$from": "earlier"}})}
    ends = rules.judge(evidence, dataclasses.replace(said, cases=cases))
    assert {r for r, e in ends.items() if e.end == "not_decidable"} == {"R4", "R5"}


def test_every_surface_is_looked_at(conforming: Conforming) -> None:
    """A second one that nobody asked leaves both rules open, and is no fault of the first."""
    evidence, said, _ = conforming
    more = dataclasses.replace(said, surfaces=(*said.surfaces, Surface("more", (("x",),), None)))
    changed = changes.twice(evidence, (SEEN, "routes", 0))
    changed[SEEN]["routes"][-1]["path"] = "/more"
    ends = rules.judge(changed, more)
    assert {r for r, e in ends.items() if e.end == "not_decidable"} == {"R4", "R5"}


# ── every part, one after the other ──────────────────────────────────────────

# A start that ended without naming an exception is whole: a server can end with a code alone.
WHOLE_WITHOUT = {(*WITHOUT, 0, "exception")}


def _ends(document: Doc, said: Declared) -> set[str] | None:
    """The ends of the rules, or None when the document is refused as one about another closure."""
    try:
        return {e.end for e in rules.judge(document, said).values()}
    except rules.EvidenceOfAnother:
        return None


def test_no_part_can_be_taken_out_or_left_open_unnoticed(conforming: Conforming) -> None:
    evidence, said, _ = conforming
    places = list(changes.parts(evidence))
    assert len(places) > 100
    unnoticed: list[Any] = []
    for path in places:
        # Of an open list, as the toolchain is one, a part is not missed.
        if path[0] != "toolchain" and _ends(changes.without(evidence, path), said) == {"met"}:
            unnoticed.append(("out", path))
        if path in WHOLE_WITHOUT or changes.at(evidence, path) is None:
            continue
        if _ends(changes.put(evidence, path, None), said) == {"met"}:
            unnoticed.append(("open", path))
    assert unnoticed == []


def test_nothing_can_be_said_twice_unnoticed(conforming: Conforming) -> None:
    evidence, said, _ = conforming
    entries = [p for p in changes.parts(evidence) if isinstance(p[-1], int)]
    assert len(entries) > 20
    for path in entries:
        assert _ends(changes.twice(evidence, path), said) != {"met"}, path


def test_a_document_of_another_form_decides_nothing_and_raises_nothing(
    conforming: Conforming,
) -> None:
    evidence, said, _ = conforming
    for path in changes.parts(evidence):
        for value in (7, "x", [], {}, [None], {"x": None}, True):
            changed = changes.put(evidence, path, value)
            if coherence.form(changed, rules.SCHEMA):
                assert "met" not in (_ends(changed, said) or set()), (path, value)
    with pytest.raises(rules.EvidenceOfAnother):
        rules.judge({}, said)
