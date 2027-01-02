"""R1 to R5: what follows from the evidence of a service run and the bound declarations.

Every rule collects what was seen to be wrong and what was not seen. Something wrong makes it
``broken``, whatever else is open. Otherwise something open makes it ``not_decidable``. Only a rule
with neither is ``met``. Nothing here runs anything, so a reader can derive the ends again.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from packaging.utils import canonicalize_version

from l9_conformance.service.declared import Declared, distribution

End = Literal["met", "broken", "not_decidable"]
# The statuses the target binding gives the outcome classes of a behavior: the request reached it.
OUTCOMES: Final = frozenset({200, 422, 500, 503})
INVALID: Final = (
    *("absent_credential", "empty_credential"),
    *("changed_credential", "replaced_credential"),
)

Doc = Mapping[str, Any]


class EvidenceOfAnother(ValueError):
    """The evidence is about another closure."""


@dataclass
class Findings:
    wrong: list[str] = field(default_factory=lambda: [])
    open: list[str] = field(default_factory=lambda: [])


@dataclass(frozen=True)
class Ended:
    end: End
    reasons: tuple[str, ...]


def _excuse(start: Doc, native_files: int) -> str | None:
    """Why a start that ended by itself says nothing about the service; None when it does."""
    refused = [name for name, count in start["refused"].items() if count]
    if refused:
        return f"it asked for what the run does not give it ({', '.join(refused)})"
    if native_files:
        return "native code is installed, whose connections the run cannot see"
    return None


def why(record: Doc) -> str:
    about = f" ({record['about']})" if record["about"] else ""
    return f"{record['step']}: {record['reason']}{about}"


def _serving(seen: Doc) -> str | None:
    """None when the service served; otherwise why nothing it says can be judged."""
    if seen["stopped"]:
        return f"the run stopped at {why(seen['stopped'])}"
    if seen["start"] is None or seen["start"]["outcome"] != "serving":
        return "it did not serve; R1 says why"
    return None


def runs_by_itself(seen: Doc, declared: Declared, found: Findings) -> None:
    installation, start, stop = seen["installation"], seen["start"], seen["stop"]
    if installation and installation["outcome"] == "failed":
        found.wrong.append(why(installation["failure"]))
        return
    if installation:
        as_bound(installation, declared, found)
    if seen["stopped"]:
        found.open.append(str(_serving(seen)))
        return
    if start["outcome"] == "ended":
        what = f"it ended by itself before it served ({start['exception'] or 'no exception'})"
        _by_itself(what, start, installation, found)
    elif start["outcome"] == "ended_by_signal":
        found.open.append("a signal ended it before it served")
    elif start["outcome"] == "no_answer":
        found.open.append("it gave no answer in the time the run waits")
    elif stop["outcome"] == "killed":
        found.wrong.append("it did not end when it was told to")
    elif stop["outcome"] == "gone_before" and stop["exit_code"] < 0:
        found.open.append("a signal ended it before it was told to end")
    elif stop["outcome"] == "gone_before":
        _by_itself("it ended by itself while it was asked", start, installation, found)


def _by_itself(what: str, start: Doc, installation: Doc, found: Findings) -> None:
    excuse = _excuse(start, installation["native_files"])
    (found.open if excuse else found.wrong).append(f"{what}; {excuse}" if excuse else what)


def as_bound(installation: Doc, declared: Declared, found: Findings) -> None:
    held = {
        p["product_ref"]: {f["path"]: f["sha256"] for f in p["files"]}
        for p in installation["packages"]
    }
    for product_ref, files in declared.files().items():
        installed = held.get(product_ref, {})
        differs = sorted(p for p in files | installed if files.get(p) != installed.get(p))
        if differs:
            found.wrong.append(f"{product_ref}: installed files are not the bound ones: {differs}")
    present = {distribution(d["name"], d["version"]) for d in installation["distributions"]}
    own = declared.own_distributions()
    if unknown := sorted(present - own - declared.locked):
        found.wrong.append(f"distributions neither bound nor locked: {unknown}")
    if absent := sorted(own - present):
        found.wrong.append(f"bound distributions are not installed: {absent}")


def identity(declared: Declared) -> dict[str, str | None]:
    """The members of /health the target binding maps, as the closure states them."""
    return {
        "product_ref": declared.product_ref,
        "runtime_identity_ref": declared.runtime_identity,
        "version": declared.version,
    }


def same(name: str, answered: Any, declared: str) -> bool:
    if name == "version" and isinstance(answered, str):
        return canonicalize_version(answered) == canonicalize_version(declared)
    return answered == declared


def names_its_runtime(seen: Doc, declared: Declared, found: Findings) -> None:
    if reason := _serving(seen):
        found.open.append(reason)
        return
    answer: Doc = seen["identity"] or {}
    for name, value in identity(declared).items():
        if value is None:
            found.open.append(f"the closure states no {name}")
        elif not same(name, answer.get(name), value):
            found.wrong.append(f"/health answers another {name} than {value}")


def lives_and_is_ready(seen: Doc, declared: Declared, found: Findings) -> None:
    if reason := _serving(seen):
        found.open.append(reason)
        return
    excuse = _excuse(seen["start"], 0)
    for name in ("health", "ready"):
        status = seen[name]["status"]
        if status is None:
            found.open.append(f"/{name} gave no answer")
        elif status != 200 and name == "ready" and status == 503 and excuse:
            found.open.append(f"/ready answers 503; {excuse}")
        elif status != 200:
            found.wrong.append(f"/{name} answers {status} after the start")
    tried = {w["name"]: w for w in seen["without_variable"]}
    for name in declared.required_environment:
        start = tried.get(name)
        if start and start["outcome"] == "serving":
            found.wrong.append(f"it serves without {name}")
        elif not start or start["outcome"] != "ended":
            found.open.append(f"without {name} it neither ended by itself nor answered")
        elif excuse := _excuse(start, 0):
            found.open.append(f"without {name} it ended by itself; {excuse}")


def _asked(seen: Doc, surface: str | None) -> dict[str, int | None]:
    return {q["asked"]: q["status"] for q in seen["questions"] if q["surface"] == surface}


def _expect(found: Findings, statuses: Mapping[str, int | None], what: str, status: int) -> None:
    answer = statuses.get(what)
    if answer is None:
        found.open.append(f"{what}: no answer")
    elif answer != status:
        found.wrong.append(f"{what}: {answer} and not {status}")


def serves_what_it_declares(seen: Doc, declared: Declared, found: Findings) -> None:
    if reason := _serving(seen):
        found.open.append(reason)
        return
    _expect(found, _asked(seen, None), "undeclared_path", 404)
    for surface in declared.surfaces:
        statuses, mine = _asked(seen, surface.id), Findings()
        _expect(mine, statuses, "other_method", 405)
        _expect(mine, statuses, "body_is_not_json", 400)
        status = statuses.get("valid_credential")
        if status is None:
            mine.open.append("no complete request was answered")
        elif status not in OUTCOMES:
            mine.wrong.append(f"a complete request is answered {status} and reaches no behavior")
        found.wrong += [f"{surface.id}: {w}" for w in mine.wrong]
        found.open += [f"{surface.id}: {o}" for o in mine.open]
    if seen["routes"] is None:
        found.open.append("the application has no readable route table")
        return
    table = {(r["method"], r["path"]) for r in seen["routes"]}
    for method, path in sorted(table - declared.routes()):
        found.wrong.append(f"it has the route {method} {path}, which nothing declares")
    for method, path in sorted(declared.routes() - table):
        found.wrong.append(f"it has no route {method} {path}")


def lets_no_stranger_in(seen: Doc, declared: Declared, found: Findings) -> None:
    if reason := _serving(seen):
        found.open.append(reason)
        return
    for surface in declared.surfaces:
        statuses = _asked(seen, surface.id)
        for what in INVALID:
            if statuses.get(what) == 200:
                found.wrong.append(f"{surface.id}: {what} is answered 200")
        if surface.credential_unknown:
            found.open.append(f"{surface.id}: {surface.credential_unknown}")
        elif statuses.get("valid_credential") != 200:
            found.open.append(
                f"{surface.id}: no valid request was answered 200, so a refusal proves nothing"
            )
        elif unanswered := [w for w in INVALID if statuses.get(w) is None]:
            found.open.append(f"{surface.id}: no answer to {', '.join(unanswered)}")


RULES: Final[Mapping[str, Callable[[Doc, Declared, Findings], None]]] = {
    "R1": runs_by_itself,
    "R2": names_its_runtime,
    "R3": lives_and_is_ready,
    "R4": serves_what_it_declares,
    "R5": lets_no_stranger_in,
}


def subject(declared: Declared) -> dict[str, Any]:
    """What an evidence document names as the thing it is about."""
    package = declared.composition.package
    return {
        "product_ref": package.product_ref,
        "package_manifest_digest": package.manifest_digest,
        "subject_manifest_digest": declared.subject_manifest_digest,
        "lock_digest": declared.lock_digest,
        "consumed_packages": [
            {"product_ref": p.product_ref, "manifest_digest": p.manifest_digest}
            for _, p in declared.composition.consumed
        ],
    }


def judge(evidence: Doc, declared: Declared) -> dict[str, Ended]:
    """The end of each rule, with every reason."""
    if evidence["subject"] != subject(declared):
        raise EvidenceOfAnother("the evidence names another subject than the closure")
    ends: dict[str, Ended] = {}
    for rule, look in RULES.items():
        found = Findings()
        look(evidence["observation"], declared, found)
        if found.wrong:
            ends[rule] = Ended("broken", tuple(found.wrong))
        elif found.open:
            ends[rule] = Ended("not_decidable", tuple(found.open))
        else:
            ends[rule] = Ended("met", ())
    return ends
