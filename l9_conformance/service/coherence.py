"""Whether an evidence document is the record of one run: what it lacks, and where it denies itself.

The rules read what was seen. They cannot know that a part is missing, that a fact is recorded twice
or that two facts exclude each other, and would take the rest for a whole run. Here each of these is
a reason that leaves the rules open that read the fact. Nothing here says that a service is broken.
"""

from __future__ import annotations

import builtins
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any, Final

from jsonschema import Draft202012Validator

from l9_conformance import resource_path
from l9_conformance.service.declared import Declared, canonical_name, is_complete

SERVER: Final = "uvicorn"  # what the launcher starts
NATIVE: Final = (".so", ".pyd", ".dylib")
ALL: Final = ("R1", "R2", "R3", "R4", "R5")
# Which rules read the answer to a question, and how it is asked.
READ_BY: Final[Mapping[str, tuple[str, ...]]] = {
    **dict.fromkeys(("undeclared_path", "other_method", "body_is_not_json"), ("R4",)),
    "valid_credential": ("R4", "R5"),
    **dict.fromkeys(
        ("absent_credential", "empty_credential", "changed_credential", "replaced_credential"),
        ("R5",),
    ),
}
# What a status can be: http.client takes 100 to 999 from a status line, and reads on after a 100.
STATUSES: Final = range(101, 1000)
# What an exit code can be: the byte a process ends with, or less than 0 the signal that ended it.
# These signals of Linux stop a process, let it go on or do nothing: CHLD, CONT, STOP, TSTP, TTIN,
# TTOU, URG, WINCH.
END_NOBODY: Final = (17, 18, 19, 20, 21, 22, 23, 28)
EXIT_CODES: Final = frozenset({*range(256), *(-n for n in range(1, 65) if n not in END_NOBODY)})

Doc = Mapping[str, Any]
Gaps = dict[str, list[str]]


def form(document: Any, schema: str) -> tuple[str, str] | None:
    """Where a document is not of its form, and the keyword that says so. The message of the
    validator can hold a value of the document; these cannot."""
    checker = Draft202012Validator(json.loads(resource_path(f"schemas/{schema}").read_bytes()))
    problem = next(iter(checker.iter_errors(document)), None)  # pyright: ignore[reportUnknownMemberType]
    return (problem.json_path, str(problem.validator)) if problem else None


def built_in(name: str) -> str | None:
    """The name of a built-in exception; None for any other text."""
    kind = getattr(builtins, name, None)
    return name if isinstance(kind, type) and issubclass(kind, BaseException) else None


def readable(seen: Doc) -> tuple[Doc, Gaps]:
    """What was seen without what no run can write, and for each rule that reads it why it is left
    out. Such an answer is none, and a start or a stop with such an end says nothing at all."""
    found: Gaps = {rule: [] for rule in ALL}

    def answer(about: str, entry: Doc | None, rules: Iterable[str]) -> Doc | None:
        if not entry or entry["status"] is None or entry["status"] in STATUSES:
            return entry
        for rule in rules:
            found[rule].append(f"{about}: {entry['status']} is no status an answer can have")
        return {**entry, "status": None}

    def end(about: str, entry: Doc | None, rules: Iterable[str]) -> Doc | None:
        if not entry:
            return entry
        code, exception = entry["exit_code"], entry.get("exception")
        odd: list[str] = []
        if code is not None and code not in EXIT_CODES:
            odd.append(f"{about}: {code} is no exit code a process can have")
        if exception is not None and built_in(exception) is None:
            odd.append(f"{about}: the exception it names is no built-in one")  # not repeated
        for rule in rules:
            found[rule] += odd
        return None if odd else entry

    left = {
        **seen,
        "start": end("the start", seen["start"], ALL),
        "health": answer("/health", seen["health"], ("R2", "R3")),
        "ready": answer("/ready", seen["ready"], ("R3",)),
        "without_variable": [
            start
            for start in seen["without_variable"]
            if end(f"the start without {start['name']}", start, ("R3",))
        ],
        "questions": [
            answer(f"{q['surface'] or 'the service'}: {q['asked']}", q, READ_BY[q["asked"]])
            for q in seen["questions"]
        ],
        "stop": end("the stop", seen["stop"], ("R1",)),
    }
    return left, found


def twice(names: Iterable[Any]) -> list[Any]:
    return [name for name, count in Counter(names).items() if count > 1]


def unfounded(declared: Declared) -> list[str]:
    """Why nothing of this closure can have been installed, whatever is recorded."""
    if declared.lock_digest is None:
        return ["the closure holds no lock, and the evidence says that it was installed"]
    return []


def distributions(installation: Doc) -> list[str]:
    found = twice(canonical_name(d["name"]) for d in installation["distributions"])
    return [f"the distribution {name} is recorded twice" for name in found]


def gaps(evidence: Doc, declared: Declared) -> Gaps:
    """Rule -> why it cannot be met from this document. A run that stopped leaves every rule open
    already, so nothing is added to it."""
    seen = evidence["observation"]
    found: Gaps = {rule: [] for rule in ALL}
    if seen["stopped"]:
        return found
    for reason in _ports(evidence["ports"], declared) + _course(seen, declared):
        for rule in ALL:
            found[rule].append(reason)
    if seen["installation"] and seen["installation"]["outcome"] == "installed":
        found["R1"] += installed(seen["installation"], declared)
    if seen["start"] and seen["start"]["outcome"] == "serving" and seen["stop"] is None:
        found["R1"].append("nothing says how it ended")
    found["R3"] += _without(seen["without_variable"], declared)
    routes: list[Doc] = seen["routes"] or []
    found["R4"] += [
        f"the route {method} {path} is recorded twice"
        for method, path in twice((r["method"], r["path"]) for r in routes)
    ]
    _questions(seen["questions"], declared, found)
    _requests(evidence["valid_requests"], seen["questions"], declared, found)
    if not declared.surfaces:
        for rule in ("R4", "R5"):
            found[rule].append("the closure declares no surface, so nobody was asked anything")
    return found


def _ports(ports: list[Doc], declared: Declared) -> list[str]:
    """Each port the closure names, once and with its supplier."""
    recorded = [(p["port_ref"], p["supplied_by"]) for p in ports]
    found = [f"{ref} is recorded twice" for ref in twice(ref for ref, _ in recorded)]
    lacking = sorted({*declared.ports} - {*recorded})
    return found + [f"nothing says that {ref} is supplied by {by}" for ref, by in lacking]


def _course(seen: Doc, declared: Declared) -> list[str]:
    """What holds for every rule: that this service was installed, and then started."""
    installation, start = seen["installation"], seen["start"]
    if installation is None:
        return ["nothing says what was installed"]
    if installation["outcome"] == "failed":
        return ["it was not installed, and is recorded as started"] if start else []
    found = unfounded(declared)
    if installation["failure"]:
        found.append("it is recorded as installed and as not installed")
    if start is None:
        return [*found, "nothing says how it started"]
    if SERVER not in {canonical_name(d["name"]) for d in installation["distributions"]}:
        found.append("no server the run can start is recorded as installed")
    if start["outcome"] == "serving" and (
        start["exit_code"] is not None or start["exception"] is not None
    ):
        found.append("its start is recorded as serving and as ended")
    return found


def ended_by_itself(start: Doc) -> bool:
    """Whether the exit code says the same. Without one, or with that of a signal, nothing does."""
    code = start["exit_code"]
    return code is not None and code >= 0


def installed(installation: Doc, declared: Declared) -> list[str]:
    """What the list of what was installed lacks, or says twice."""
    refs = [p["product_ref"] for p in installation["packages"]]
    bound = declared.files()
    found = [f"{ref}: nothing says which files were installed" for ref in bound if ref not in refs]
    found += [f"{ref} is recorded as installed, and is not bound" for ref in {*refs} - {*bound}]
    found += [f"the files of {ref} are recorded twice" for ref in twice(refs)]
    for package in installation["packages"]:
        found += [
            f"{package['product_ref']}: the file {path} is recorded twice"
            for path in twice(f["path"] for f in package["files"])
        ]
    native = [f for p in installation["packages"] for f in p["files"] if f["path"].endswith(NATIVE)]
    if len(native) > installation["native_files"]:
        found.append("more files of native code are listed than are counted")
    return sorted(found) + distributions(installation)


def _without(starts: list[Doc], declared: Declared) -> list[str]:
    names = [s["name"] for s in starts]
    found = [f"the start without {name} is recorded twice" for name in twice(names)]
    strange = sorted({*names} - {*declared.required_environment})
    return found + [f"a start without {n} is recorded, which it does not require" for n in strange]


def _questions(questions: list[Doc], declared: Declared, found: Gaps) -> None:
    surfaces = {s.id for s in declared.surfaces}

    def add(asked: str, reason: str) -> None:
        for rule in READ_BY[asked]:
            found[rule].append(reason)

    for surface, asked in twice((q["surface"], q["asked"]) for q in questions):
        add(asked, f"{surface or 'the service'}: the answer to {asked} is recorded twice")
    for question in questions:
        surface, asked = question["surface"], question["asked"]
        if (surface is None) != (asked == "undeclared_path"):
            add(asked, f"{asked} is recorded as asked of {surface or 'no surface'}")
        elif surface is not None and surface not in surfaces:
            add(asked, f"{asked} is recorded as asked of {surface}, which is not declared")
        if question["method"] != ("GET" if asked == "other_method" else "POST"):
            add(asked, f"{asked} is recorded as asked with {question['method']}")


def _requests(named: list[Doc], questions: list[Doc], declared: Declared, found: Gaps) -> None:
    """The valid request is a call of the bound suite. A refusal counts only beside that one."""
    surfaces = {s.id for s in declared.surfaces}
    asked = {q["surface"] for q in questions if q["asked"] == "valid_credential"}
    reasons = [
        f"{surface}: a complete request was answered, and nothing says which"
        for surface in sorted((asked & surfaces) - {r["surface"] for r in named})
    ]
    doubled = twice(r["surface"] for r in named)
    reasons += [f"{surface}: the valid request is named twice" for surface in doubled]
    for request in named:
        surface = request["surface"]
        called, document = declared.cases.get((request["case"], request["call"]), (None, None))
        if surface not in surfaces:
            reasons.append(f"a valid request is named for {surface}, which is not declared")
        elif called != surface:
            reasons.append(f"{surface}: the valid request is no call of the bound suite")
        elif surface in asked and not is_complete(document):
            reasons.append(f"{surface}: the valid request needs an earlier step, and was asked")
    for rule in READ_BY["valid_credential"]:
        found[rule] += reasons
