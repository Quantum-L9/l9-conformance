"""The runtime profile of a service, its criteria and the service-run qualifier (ADR-005).

The services are the synthetic ones of ``test_service_run.py``, conforming and broken, each really
installed, started, asked and stopped once. Their evidence is then changed one fact at a time.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import pytest
import service_law_trace as law
import test_service_run as runs
import yaml
from check_catalog import check
from test_service_run import admitted_release, conforming

from l9_conformance import ir
from l9_conformance.composed import authority
from l9_conformance.digests import sha256_bytes, sha256_file
from l9_conformance.qualifiers import derive_status, evidence_digest, service_run
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput, LoadedEvidence
from l9_conformance.receipt import NO_PROFILE_OBLIGATION, verify_receipt
from l9_conformance.runner import ClosureRunRequest, RunnerRefusal, run_closure
from l9_conformance.service import coherence, declared, rules, run_probe

__all__ = ["admitted_release", "conforming"]

Doc = dict[str, Any]
Conforming = tuple[Doc, declared.Declared, Path]
Change = Callable[[Doc], None]

PROFILE = law.load(law.ROOT / law.RUNTIME_PROFILE)
CRITERIA = law.load(law.ROOT / law.RUNTIME_CRITERIA)
CORE = law.load(law.ROOT / law.PROFILE)
OBLIGATIONS = {o["rule"]: o for o in PROFILE["obligations"]}
STATEMENTS = {o["law_ref"]: o["statement"] for o in PROFILE["obligations"]}
LAWS = [
    {k: o[k] for k in ("law_ref", "statement", "verification_class")}
    for o in PROFILE["obligations"]
]
FIVE = ["R1", "R2", "R3", "R4", "R5"]
ARCH = "l9.arch-rule/product-kind-service@1.derive.architecture_obligations"


def _bound(root: Path, document: Any) -> EvidenceInput:
    """The document as the file a caller binds by its digest."""
    path = root / "service-run-evidence.json"
    path.write_bytes(document if isinstance(document, bytes) else json.dumps(document).encode())
    return EvidenceInput(path, sha256_file(path))


def _records(loaded: LoadedEvidence, said: declared.Declared, **changes: Any) -> dict[str, Doc]:
    """The one record of each of the profile's obligations, by the rule it carries."""
    out: dict[str, Doc] = {}
    for rule, obligation in OBLIGATIONS.items():
        (out[rule],) = service_run.qualify_obligation(
            {
                "obligation_id": obligation["id"],
                "governing_laws": [{"law_ref": obligation["law_ref"]}],
            },
            declared=said,
            loaded=loaded,
            law_statements=changes.get("statements", STATEMENTS),
        )
    return out


def _qualify(root: Path, document: Any, said: declared.Declared) -> dict[str, Doc]:
    return _records(service_run.load_input(_bound(root, document)), said)


def _statuses(records: dict[str, Doc]) -> dict[str, str]:
    return {rule: record["status"] for rule, record in records.items()}


def _all(status: str) -> dict[str, str]:
    return dict.fromkeys(FIVE, status)


def _changed(evidence: Doc, change: Change) -> Doc:
    changed = copy.deepcopy(evidence)
    change(changed)
    return changed


# ── one qualification for each obligation ────────────────────────────────────


def test_the_conforming_service_has_five_qualified(tmp_path: Path, conforming: Conforming) -> None:
    evidence, said, _ = conforming
    records = _qualify(tmp_path, evidence, said)
    assert _statuses(records) == _all("qualified")
    for rule, record in records.items():
        assert record["obligation_id"] == OBLIGATIONS[rule]["id"]
        assert record["law_ref"] == OBLIGATIONS[rule]["law_ref"]
        assert record["verification_class"] == "external_runtime_evidence"
        assert record["qualifier"]["id"] == service_run.QUALIFIER_ID
        assert record["qualifier"]["criteria_ref"] == CRITERIA["id"]
        assert record["qualifier"]["criteria_digest"] == sha256_file(
            law.ROOT / law.RUNTIME_CRITERIA
        )
        assert [r["kind"] for r in record["evidence"]["rules"]] == [rule]
        assert record["evidence"]["input"]["digest"] == sha256_bytes(json.dumps(evidence).encode())
        assert record["evidence"]["producer"] == evidence["producer"]
        assert record["evidence_digest"] == evidence_digest(record["evidence"])


@pytest.mark.parametrize("rule", FIVE)
def test_a_broken_version_fails_exactly_its_obligation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rule: str
) -> None:
    monkeypatch.setattr(run_probe, "STOP_SECONDS", 2.0)
    evidence, said = runs._run(tmp_path, runs.BROKEN[rule])  # pyright: ignore[reportPrivateUsage]
    records = _qualify(tmp_path, evidence, said)
    assert _statuses(records) == {**_all("qualified"), rule: "failed"}
    (finding, *_) = records[rule]["evidence"]["findings"]
    assert finding["rule_id"] == records[rule]["evidence"]["rules"][0]["id"]
    assert finding["detail"] in rules.judge(evidence, said)[rule].reasons


def _silent(seen: Doc) -> None:
    seen["identity"] = None  # read from the answer /health did not give


def _still_runs(seen: Doc) -> None:
    seen["without_variable"][0].update(exit_code=None, exception=None)


# Where one fact alone contradicts the rest: what a run records with it, and what that ends too.
WITH_IT: dict[str, tuple[Change, dict[str, str]]] = {
    "health_silent": (_silent, {"R2": "unqualified"}),
    "serves_without": (_still_runs, {}),
}


# Silence ends two rules, so it is none of the facts that end one.
SILENT = (
    runs._set("health", "status", to=None),  # pyright: ignore[reportPrivateUsage]
    "R3 not_decidable",
    "gave no answer",
)
FACTS = {**runs.ONE_FACT, "health_silent": SILENT}


@pytest.mark.parametrize("name", list(FACTS))
def test_every_end_of_a_rule_has_its_status(
    tmp_path: Path, conforming: Conforming, name: str
) -> None:
    """Each fact that ends one rule otherwise ends one obligation, with every reason of the rule."""
    evidence, said, _ = conforming
    change, expected, _ = FACTS[name]
    changed = _changed(evidence, lambda d: change(d["observation"]))
    rule, end = expected.split()
    others: dict[str, str] = {}
    if name in WITH_IT:
        assert _statuses(_qualify(tmp_path, changed, said)) == _all("error")
        with_it, others = WITH_IT[name]
        with_it(changed["observation"])
    status, kept = {
        "broken": ("failed", "findings"),
        "not_decidable": ("unqualified", "undecided"),
    }[end]
    records = _qualify(tmp_path, changed, said)
    assert _statuses(records) == {**_all("qualified"), **others, rule: status}
    told = [f["detail"] for f in records[rule]["evidence"][kept]]
    assert told == list(rules.judge(changed, said)[rule].reasons)
    assert told
    if end == "not_decidable":
        assert records[rule]["detail"] == "; ".join(told)
        assert records[rule]["evidence"]["rules"] == []


# ── missing evidence is never qualified ──────────────────────────────────────


def _lacks(part: str) -> Change:
    return lambda d: d["observation"].update({part: None})


def _failed_without_a_failure(document: Doc) -> None:
    _not_installed(document)
    document["observation"]["installation"]["failure"] = None


LACKING: dict[str, tuple[Change, str]] = {
    "installation": (_lacks("installation"), "the evidence lacks the installation"),
    "start": (_lacks("start"), "the evidence lacks the start"),
    "health": (_lacks("health"), "the evidence lacks /health"),
    "ready": (_lacks("ready"), "the evidence lacks /ready"),
    "stop": (_lacks("stop"), "the evidence lacks the stop"),
    "failure": (_failed_without_a_failure, "the evidence lacks the failure of the installation"),
}


@pytest.mark.parametrize("name", list(LACKING))
def test_a_document_that_lacks_a_part_leaves_all_five_unqualified(
    tmp_path: Path, conforming: Conforming, name: str
) -> None:
    evidence, said, _ = conforming
    change, reason = LACKING[name]
    records = _qualify(tmp_path, _changed(evidence, change), said)
    assert _statuses(records) == _all("unqualified")
    assert {r["detail"] for r in records.values()} == {reason}


def test_no_evidence_leaves_all_five_unqualified(tmp_path: Path, conforming: Conforming) -> None:
    evidence, said, _ = conforming
    records = _records(service_run.load_input(None), said)
    assert _statuses(records) == _all("unqualified")
    assert all("no runtime evidence input" in r["detail"] for r in records.values())
    unbound = EvidenceInput(_bound(tmp_path, evidence).path, None)
    records = _records(service_run.load_input(unbound), said)
    assert _statuses(records) == _all("unqualified")
    assert all("unbound" in r["detail"] for r in records.values())


def _stopped(document: Doc) -> None:
    nothing: Doc = dict.fromkeys(("installation", "start", "identity", "health", "ready", "stop"))
    document["observation"] = {
        **{**nothing, "routes": None, "questions": [], "without_variable": []},
        "stopped": {"step": "lock", "reason": "the package holds no uv.lock", "about": None},
    }


def test_a_run_that_could_not_go_on_leaves_all_five_unqualified(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    records = _qualify(tmp_path, _changed(evidence, _stopped), said)
    assert _statuses(records) == _all("unqualified")
    assert all("the package holds no uv.lock" in r["detail"] for r in records.values())


def _not_installed(document: Doc) -> None:
    _stopped(document)
    failure = {"step": "build", "reason": "the bound bytes give no wheel", "about": None}
    nothing: Doc = {"distributions": [], "packages": [], "native_files": 0}
    document["observation"].update(
        stopped=None, installation={"outcome": "failed", "failure": failure, **nothing}
    )


def _ended_at_once(document: Doc) -> None:
    seen = document["observation"]
    seen["start"].update(outcome="ended", exit_code=3)
    seen.update(dict.fromkeys(("identity", "health", "ready", "routes", "stop")))
    seen.update(questions=[], without_variable=[])


@pytest.mark.parametrize("change", [_not_installed, _ended_at_once])
def test_a_whole_record_of_a_run_that_came_less_far_is_judged(
    tmp_path: Path, conforming: Conforming, change: Change
) -> None:
    """What such a run never wrote is not missing: the service broke R1, the rest was not seen."""
    evidence, said, _ = conforming
    records = _qualify(tmp_path, _changed(evidence, change), said)
    assert _statuses(records) == {**_all("unqualified"), "R1": "failed"}


def _without_its_surface(document: Doc) -> None:
    document["valid_requests"] = []
    seen = document["observation"]
    seen["questions"] = [q for q in seen["questions"] if q["surface"] is None]
    seen["routes"] = [r for r in seen["routes"] if r["path"] != "/spend"]


def test_a_closure_without_a_surface_has_nothing_qualified(
    tmp_path: Path, conforming: Conforming
) -> None:
    """Every rule about each surface is met by none."""
    evidence, said, _ = conforming
    none = dataclasses.replace(said, surfaces=())
    changed = _changed(evidence, _without_its_surface)
    ends = {rule: ended.end for rule, ended in rules.judge(changed, none).items()}
    assert ends == {**_all("met"), "R4": "not_decidable", "R5": "not_decidable"}
    records = _qualify(tmp_path, changed, none)
    assert _statuses(records) == _all("unqualified")
    assert all("the closure declares no surface" in r["detail"] for r in records.values())
    _killed(changed)
    assert _statuses(_qualify(tmp_path, changed, none)) == {**_all("unqualified"), "R1": "failed"}


# ── what is no evidence at all ───────────────────────────────────────────────


def _another(key: str) -> Change:
    other: Doc = {"product_ref": "l9.another", "consumed_packages": []}
    return lambda d: d["subject"].update({key: other.get(key, "sha256:" + "0" * 64)})


@pytest.mark.parametrize("lacking", [False, True])
@pytest.mark.parametrize(
    "key",
    [
        *("product_ref", "package_manifest_digest", "subject_manifest_digest"),
        *("lock_digest", "consumed_packages"),
    ],
)
def test_evidence_of_another_closure_is_an_error(
    tmp_path: Path, conforming: Conforming, key: str, lacking: bool
) -> None:
    evidence, said, _ = conforming
    changed = _changed(evidence, _another(key))
    if lacking:
        _lacks("installation")(changed)
    records = _qualify(tmp_path, changed, said)
    assert _statuses(records) == _all("error")
    assert all("another subject" in r["detail"] for r in records.values())


def test_unreadable_evidence_is_an_error(tmp_path: Path, conforming: Conforming) -> None:
    evidence, said, _ = conforming
    for document, reason in {
        b"{": "is not JSON",
        b"[" * 200_000: "is not JSON: RecursionError",
        b"{}": "fails l9-conformance/service-run-evidence@1",
        json.dumps(_changed(evidence, _surrogate)).encode(): "is not Unicode",
        json.dumps({**evidence, "toolchain": {"\ud800": ""}}).encode(): "is not Unicode",
    }.items():
        records = _qualify(tmp_path, document, said)
        assert _statuses(records) == _all("error")
        assert all(reason in r["detail"] for r in records.values()), reason


def _surrogate(document: Doc) -> None:
    document["observation"]["routes"].append({"method": "GET", "path": "/\ud800"})


def test_other_bytes_than_the_bound_ones_are_an_error(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    bound = _bound(tmp_path, evidence)
    bound.path.write_bytes(bound.path.read_bytes() + b"\n")
    records = _records(service_run.load_input(bound), said)
    assert _statuses(records) == _all("error")


def _asked_twice(document: Doc) -> None:
    """A stranger got in once. The later answer would hide it."""
    questions = document["observation"]["questions"]
    at = next(i for i, q in enumerate(questions) if q["asked"] == "absent_credential")
    questions.insert(at, {**questions[at], "status": 200})


def _started_twice(document: Doc) -> None:
    starts = document["observation"]["without_variable"]
    starts.insert(0, {**starts[0], "outcome": "no_answer"})


def _package_twice(document: Doc) -> None:
    packages = document["observation"]["installation"]["packages"]
    packages.insert(0, {**packages[0], "files": []})


def _file_twice(document: Doc) -> None:
    files = document["observation"]["installation"]["packages"][0]["files"]
    files.insert(0, {**files[0], "sha256": "sha256:" + "0" * 64})


def _request_twice(document: Doc) -> None:
    requests = document["valid_requests"]
    requests.insert(0, {**requests[0], "case": "another"})


def _stray_request(surface: str, case: str | None = None) -> Change:
    """One more request, which nobody sent: for this surface, and a case that is or is not bound."""

    def change(document: Doc) -> None:
        requests = document["valid_requests"]
        requests.append({**requests[0], "surface": surface, "case": case or requests[0]["case"]})

    return change


def _no_request(document: Doc) -> None:
    document["valid_requests"] = []


def _request_of_another_suite(document: Doc) -> None:
    document["valid_requests"][0]["case"] = "another"


def _request_of_another_surface(document: Doc) -> None:
    document["valid_requests"][0]["surface"] = "another"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_asked_twice, "a question is recorded twice"),
        (_started_twice, "a start without a variable is recorded twice"),
        (_package_twice, "a package is recorded twice"),
        (_file_twice, "an installed file is recorded twice"),
        (
            _request_twice,
            "a valid request is recorded twice; "
            "spend: the valid request is no call of the bound suite",
        ),
        (_no_request, "spend: the valid request is no call of the bound suite"),
        (_request_of_another_suite, "spend: the valid request is no call of the bound suite"),
        (
            _request_of_another_surface,
            "another: the valid request is no call of the bound suite; "
            "spend: the valid request is no call of the bound suite",
        ),
        (
            _stray_request("stray", "no such case"),
            "stray: the valid request is no call of the bound suite",
        ),
    ],
)
def test_a_document_that_contradicts_itself_or_the_suite_is_an_error(
    tmp_path: Path, conforming: Conforming, change: Change, reason: str
) -> None:
    evidence, said, _ = conforming
    records = _qualify(tmp_path, _changed(evidence, change), said)
    assert _statuses(records) == _all("error")
    assert {r["detail"] for r in records.values()} == {reason}


def _seen(*path: str | int, to: Any) -> Change:
    """One fact of the observation said otherwise, and every other left as the run recorded it."""
    change = runs._set(*path, to=to)  # pyright: ignore[reportPrivateUsage]
    return lambda d: change(d["observation"])


def _put(asked: str, **other: Any) -> Change:
    def change(document: Doc) -> None:
        next(q for q in document["observation"]["questions"] if q["asked"] == asked).update(other)

    return change


def _every_stranger_by_get(document: Doc) -> None:
    for what in rules.INVALID:
        _put(what, method="GET", status=405)(document)


def _with(first: Change, second: Change) -> Change:
    def change(document: Doc) -> None:
        first(document)
        second(document)

    return change


def _ran(part: str) -> Change:
    """What a service that served has here, in a document that says the run never came to it."""
    return lambda d: d["observation"].update({part: ANSWER[part]})


def _no_server(document: Doc) -> None:
    held = document["observation"]["installation"]["distributions"]
    held[:] = [d for d in held if d["name"] != run_probe.SERVER]


def _stops_for_a_server(document: Doc) -> None:
    installed = document["observation"]["installation"]
    _stopped(document)
    reason = "the locked distributions hold no server the run can start"
    document["observation"].update(
        installation=installed, stopped={"step": "server", "reason": reason, "about": None}
    )


def _installed_and_stopped(document: Doc) -> None:
    installed = document["observation"]["installation"]
    _stopped(document)
    document["observation"]["installation"] = installed


def _added(*path: str, what: Any) -> Change:
    def change(document: Doc) -> None:
        at: Any = document
        for key in path:
            at = at[key]
        at.append(what)

    return change


INSTALLED = ("observation", "installation")
FAILURE = {"step": "build", "reason": "the bound bytes give no wheel", "about": None}
STOPPED = {"step": "lock", "reason": "the package holds no uv.lock", "about": None}
STRAY: Doc = {"product_ref": "l9.stray", "files": []}
NATIVE = {"product_ref": "l9.stray", "files": [{"path": "a.so", "sha256": "sha256:" + "0" * 64}]}
SIGNAL = {"outcome": "ended_by_signal", "exit_code": 1}
ANSWER: Doc = {
    "identity": {"product_ref": None, "runtime_identity_ref": None, "version": None},
    "health": {"status": 200, "milliseconds": 1},
    "ready": {"status": 200, "milliseconds": 1},
    "questions": [{"surface": None, "method": "POST", "asked": "undeclared_path", "status": 404}],
    "stop": {"outcome": "ended", "exit_code": 0},
    "routes": [{"method": "GET", "path": "/health"}],
    "without_variable": [
        {
            **{"name": runs.VARIABLE, "outcome": "ended", "exit_code": 1, "exception": None},
            **{"refused": {**runs.BUSY, "connection": 0}, "unready_seen": False},
        }
    ],
}
DENIED: dict[str, tuple[Change, str]] = {
    # how far the run came
    "failed_and_served": (
        _seen("installation", to={"outcome": "failed", "failure": FAILURE}),
        "the installation failed, and the run recorded",
    ),
    "installed_and_failed": (
        _seen("installation", "failure", to=FAILURE),
        "the installation is installed, and names a failure",
    ),
    "stopped_before_it_installed": (
        _installed_and_stopped,
        "the run stopped at lock, and recorded installation",
    ),
    "stopped_and_served": (_seen("stopped", to=STOPPED), "the run stopped at lock, and recorded"),
    **{
        f"ended_and_{part}": (
            _with(_ended_at_once, _ran(part)),
            f"the start is ended, and the run recorded {part}",
        )
        for part in ANSWER
    },
    "health_silent_with_an_identity": (
        _seen("health", "status", to=None),
        "/health gave no answer, and has an identity",
    ),
    # how a process ended
    "serving_with_an_exit_code": (_seen("start", "exit_code", to=1), "the start is serving, and"),
    "serving_with_an_exception": (
        _seen("start", "exception", to="ValueError"),
        "the start is serving, and",
    ),
    "ended_without_an_exit_code": (
        _with(_ended_at_once, _seen("start", "exit_code", to=None)),
        "the start is ended, and its exit code",
    ),
    "ended_with_a_signal": (
        _with(_ended_at_once, _seen("start", "exit_code", to=-9)),
        "the start is ended, and its exit code",
    ),
    "a_signal_without_one": (
        _with(_ended_at_once, lambda d: d["observation"]["start"].update(SIGNAL)),
        "the start is ended_by_signal, and its exit code",
    ),
    "a_signal_without_an_exit_code": (
        _with(
            _ended_at_once,
            lambda d: d["observation"]["start"].update({**SIGNAL, "exit_code": None}),
        ),
        "the start is ended_by_signal, and its exit code",
    ),
    "serves_without_and_ended": (
        _seen("without_variable", 0, "outcome", to="serving"),
        f"the start without {runs.VARIABLE} is serving, and",
    ),
    "without_an_unknown_variable": (
        _seen("without_variable", 0, "name", to="STRAY"),
        "STRAY is no variable the entrypoint requires",
    ),
    # who was asked what
    "strangers_by_get": (_every_stranger_by_get, "the run does not ask absent_credential by GET"),
    "one_stranger_by_get": (
        _put("replaced_credential", method="GET", status=405),
        "the run does not ask replaced_credential by GET",
    ),
    "the_other_method_by_post": (
        _put("other_method", method="POST"),
        "the run does not ask other_method by POST",
    ),
    "a_surface_nobody_declares": (
        _put("other_method", surface="stray"),
        "stray: the run does not ask other_method",
    ),
    "a_stranger_at_no_surface": (
        _put("absent_credential", surface=None),
        "None: the run does not ask absent_credential",
    ),
    # what was installed
    "a_distribution_twice": (
        _added(*INSTALLED, "distributions", what={"name": "Uvicorn", "version": "0"}),
        "a distribution is recorded twice",
    ),
    "a_package_nobody_bound": (
        _added(*INSTALLED, "packages", what=STRAY),
        "a package is installed that the closure does not bind",
    ),
    "native_code_not_counted": (
        _added(*INSTALLED, "packages", what=NATIVE),
        "more files of native code are listed than counted",
    ),
    "served_without_a_server": (_no_server, "it was started, and no server is installed"),
    "stopped_for_a_server_it_has": (
        _stops_for_a_server,
        "the run stopped for want of a server, and one is installed",
    ),
    "another_port": (
        _added(
            "ports",
            what={
                "port_ref": "stray",
                "supplied_by": "product",
                "server": "none_started_by_the_run",
            },
        ),
        "the ports are not those of the closure",
    ),
}


def _complete(document: Doc) -> None:
    """The members the schema asks for, where a change gave only those it is about."""
    installation = document["observation"]["installation"]
    nothing: Doc = {"distributions": [], "packages": [], "native_files": 0}
    if installation:
        for key, empty in nothing.items():
            installation.setdefault(key, empty)


@pytest.mark.parametrize("name", list(DENIED))
def test_a_fact_the_rest_of_the_document_or_the_closure_denies_is_an_error(
    tmp_path: Path, conforming: Conforming, name: str
) -> None:
    evidence, said, _ = conforming
    change, reason = DENIED[name]
    records = _qualify(tmp_path, _changed(evidence, _with(change, _complete)), said)
    assert _statuses(records) == _all("error")
    (told,) = {r["detail"] for r in records.values()}
    assert reason in told


@pytest.mark.parametrize("change", ["distributions", "packages", "native_files"])
def test_an_installation_that_failed_holds_nothing(
    tmp_path: Path, conforming: Conforming, change: str
) -> None:
    evidence, said, _ = conforming
    held = evidence["observation"]["installation"][change] or 1
    changed = _changed(evidence, _with(_not_installed, _seen("installation", change, to=held)))
    records = _qualify(tmp_path, changed, said)
    assert _statuses(records) == _all("error")
    assert all(f"the run recorded {change}" in r["detail"] for r in records.values())


def test_a_run_stopped_for_want_of_a_server_is_no_contradiction(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    changed = _changed(evidence, _with(_no_server, _stops_for_a_server))
    assert _statuses(_qualify(tmp_path, changed, said)) == _all("unqualified")


def test_a_start_whose_port_was_taken_keeps_the_end_of_its_process(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    taken = _with(_ended_at_once, _seen("start", "outcome", to="no_answer"))
    records = _qualify(tmp_path, _changed(evidence, taken), said)
    assert _statuses(records) == _all("unqualified")


@pytest.mark.parametrize("lacking", ["lock_digest", "entrypoint"])
def test_what_the_closure_gives_no_run_to_install_or_start_was_not_run(
    tmp_path: Path, conforming: Conforming, lacking: str
) -> None:
    evidence, said, _ = conforming
    changed = _changed(evidence, _nothing)
    if lacking == "lock_digest":
        changed["subject"]["lock_digest"] = None
    records = _qualify(tmp_path, changed, dataclasses.replace(said, **{lacking: None}))
    assert _statuses(records) == _all("error")
    assert all("no lock or no entrypoint" in r["detail"] for r in records.values())


def _asking(said: declared.Declared, request: Any) -> declared.Declared:
    return dataclasses.replace(said, cases={at: (s, request) for at, (s, _) in said.cases.items()})


NO_CREDENTIAL: list[Any] = [{}, {"session": ""}, {"session": 7}, [], "text"]


@pytest.mark.parametrize(
    ("request_", "first"),
    [
        ({"session": "held", "more": {"$from": "an earlier step"}}, "valid_credential"),
        *((r, "absent_credential") for r in NO_CREDENTIAL),
    ],
)
def test_a_question_the_bound_request_does_not_give_was_not_asked(
    tmp_path: Path, conforming: Conforming, request_: Any, first: str
) -> None:
    """An incomplete request is never sent, and one that holds no credential has no stranger."""
    evidence, said, _ = conforming
    assert {s.credential for s in said.surfaces} == {(("session",),)}
    assert _statuses(_qualify(tmp_path, evidence, _asking(said, {"session": "held"}))) == _all(
        "qualified"
    )
    records = _qualify(tmp_path, evidence, _asking(said, request_))
    assert _statuses(records) == _all("error")
    said_first = f"spend: the run does not ask {first} by POST here"
    assert all(r["detail"].startswith(said_first) for r in records.values())


def test_strangers_of_a_surface_whose_credential_is_unknown_were_not_sent(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    unknown = tuple(dataclasses.replace(s, credential_unknown="unknown") for s in said.surfaces)
    records = _qualify(tmp_path, evidence, dataclasses.replace(said, surfaces=unknown))
    assert _statuses(records) == _all("error")


TWICE = {
    "a_stranger_that_got_in": ('"asked": "absent_credential", ', '"status": 200, '),
    "the_same_value": ('"asked": "absent_credential", ', '"asked": "absent_credential", '),
    "the_mark": ('"synthetic": true', '"synthetic": false, '),
    "the_subject": ('"subject": {', '"subject": null, '),
    "the_observation": ('"observation": {', '"observation": null, '),
}


@pytest.mark.parametrize("name", list(TWICE))
def test_a_name_that_stands_twice_in_an_object_is_an_error(
    tmp_path: Path, conforming: Conforming, name: str
) -> None:
    """The last of the two is what a lenient reader keeps, and it is the one that looks right."""
    evidence, said, _ = conforming
    before, more = TWICE[name]
    text = json.dumps(evidence)
    assert text.count(before) == 1
    records = _qualify(tmp_path, text.replace(before, more + before).encode(), said)
    assert _statuses(records) == _all("error")
    assert all("a member twice" in r["detail"] for r in records.values())


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity"])
def test_a_number_json_does_not_have_is_an_error(
    tmp_path: Path, conforming: Conforming, number: str
) -> None:
    evidence, said, _ = conforming
    text = json.dumps(evidence).replace('"milliseconds": ', f'"milliseconds": {number}, "a": ', 1)
    records = _qualify(tmp_path, text.encode(), said)
    assert _statuses(records) == _all("error")
    assert all("a number that is not JSON" in r["detail"] for r in records.values())


def test_the_server_is_the_one_the_run_starts() -> None:
    assert service_run.SERVER == run_probe.SERVER
    assert service_run.SERVER_STEP == "server"


def test_a_request_nobody_sent_is_compared_too(tmp_path: Path, conforming: Conforming) -> None:
    """A surface nobody declares, with a call the suite does have; and a declared one, unasked."""
    evidence, said, _ = conforming
    (at, (_, request)) = next(iter(said.cases.items()))
    stray = {"surface": "stray", "case": "stray case", "call": at[1]}
    more = {**said.cases, ("stray case", at[1]): ("stray", request)}
    changed = _changed(evidence, lambda d: d["valid_requests"].append(stray))
    records = _qualify(tmp_path, changed, dataclasses.replace(said, cases=more))
    assert _statuses(records) == _all("error")

    def unasked(document: Doc) -> None:
        document["valid_requests"][0]["case"] = "no such case"
        document["observation"]["questions"] = []

    assert _statuses(_qualify(tmp_path, _changed(evidence, unasked), said)) == _all("error")


def test_a_request_whose_case_calls_another_surface_is_an_error(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    others = {at: ("another", request) for at, (_, request) in said.cases.items()}
    records = _qualify(tmp_path, evidence, dataclasses.replace(said, cases=others))
    assert _statuses(records) == _all("error")


# ── what a record says about itself ──────────────────────────────────────────


def _nothing(_: Doc) -> None:
    return None


def _killed(document: Doc) -> None:
    runs.ONE_FACT["killed"][0](document["observation"])


@pytest.mark.parametrize("synthetic", [True, False])
@pytest.mark.parametrize(
    "change",
    [
        _nothing,
        _killed,
        _stopped,
        _lacks("installation"),
        _another("product_ref"),
        _asked_twice,
    ],
    ids=["qualified", "failed", "stopped", "lacking", "another", "contradictory"],
)
def test_every_record_says_whether_the_service_is_synthetic(
    tmp_path: Path, conforming: Conforming, change: Change, synthetic: bool
) -> None:
    evidence, said, _ = conforming
    assert evidence["synthetic"] is True
    changed = _changed(evidence, change)
    changed["synthetic"] = synthetic
    loaded = service_run.load_input(_bound(tmp_path, changed))
    records = [
        *_records(loaded, said).values(),
        *_records(loaded, said, statements={}).values(),
        *(
            service_run.qualify_obligation(o, declared=said, loaded=loaded, law_statements={})[0]
            for o in (
                {"obligation_id": "o"},
                {"obligation_id": "o", "governing_laws": [{"law_ref": "unknown"}]},
            )
        ),
    ]
    assert len(records) == 12
    assert all(r["evidence"]["synthetic"] is synthetic for r in records)


def test_without_a_document_nothing_is_said_about_it(conforming: Conforming) -> None:
    records = _records(service_run.load_input(None), conforming[1])
    assert all(r["evidence"]["synthetic"] is None for r in records.values())


def test_a_record_names_the_code_its_end_follows_from(
    tmp_path: Path, conforming: Conforming, monkeypatch: pytest.MonkeyPatch
) -> None:
    evidence, said, _ = conforming
    before = _qualify(tmp_path, evidence, said)["R1"]["evidence"]["rules_digest"]
    for module in (rules, coherence, declared):
        changed = tmp_path / Path(str(module.__file__)).name
        changed.write_bytes(Path(str(module.__file__)).read_bytes() + b"\n")
        with monkeypatch.context() as patch:
            patch.setattr(module, "__file__", str(changed))
            after = _qualify(tmp_path, evidence, said)["R1"]["evidence"]["rules_digest"]
        assert after != before


def test_the_ends_are_those_of_the_service_rules(
    tmp_path: Path, conforming: Conforming, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The qualifier holds no rule of its own: another answer of ``judge`` is another status."""
    evidence, said, _ = conforming
    ends = {
        "R1": rules.Ended("met", ()),
        "R2": rules.Ended("broken", ("a", "b")),
        "R3": rules.Ended("not_decidable", ("c", "d")),
        "R4": rules.Ended("met", ()),
        "R5": rules.Ended("broken", ("e",)),
    }

    def judge(*_: Any) -> dict[str, rules.Ended]:
        return ends

    monkeypatch.setattr(rules, "judge", judge)
    records = _qualify(tmp_path, evidence, said)
    assert list(_statuses(records).values()) == [
        *("qualified", "failed", "unqualified", "qualified", "failed")
    ]
    assert [f["detail"] for f in records["R2"]["evidence"]["findings"]] == ["a", "b"]
    assert records["R3"]["detail"] == "c; d"


# ── the criteria ─────────────────────────────────────────────────────────────


def test_an_obligation_the_criteria_do_not_bind_is_never_qualified(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    loaded = service_run.load_input(_bound(tmp_path, evidence))
    changed = {ref: text + " Mostly." for ref, text in STATEMENTS.items()}
    for statements in ({}, changed):
        records = _records(loaded, said, statements=statements)
        assert _statuses(records) == _all("error")
    unknown = "l9.product-kinds/global@1#kinds.service.requires.unknown"
    for laws, reason in (
        ([], "obligation is not mapped to a law"),
        ([{"law_ref": unknown}], f"publishes no service-run criteria for {unknown}"),
    ):
        (record,) = service_run.qualify_obligation(
            {"obligation_id": "o", "governing_laws": laws},
            declared=said,
            loaded=loaded,
            law_statements=STATEMENTS,
        )
        assert record["status"] == "unqualified"
        assert reason in record["detail"]


@pytest.mark.parametrize("replaced", [None, b"{}", b"id: another\n"])
def test_criteria_that_are_not_the_pinned_ones_are_an_error(
    tmp_path: Path,
    conforming: Conforming,
    monkeypatch: pytest.MonkeyPatch,
    replaced: bytes | None,
) -> None:
    evidence, said, _ = conforming
    ref, _, digest = service_run.CRITERIA
    path = tmp_path / "criteria.yaml"
    if replaced is not None:
        path.write_bytes(replaced)
    monkeypatch.setattr(service_run, "CRITERIA", (ref, path.as_posix(), digest))
    assert _statuses(_qualify(tmp_path, evidence, said)) == _all("error")


def test_a_law_with_one_rule_open_is_not_judged(
    tmp_path: Path, conforming: Conforming, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Should a law ever have two rules, the one that is met does not carry the open one."""
    evidence, said, _ = conforming
    criteria = service_run.load_criteria()
    both = {
        ref: {**entry, "rules": [{"id": "a", "kind": "R1"}, {"id": "b", "kind": "R4"}]}
        for ref, entry in criteria.laws.items()
    }
    two = type(criteria)(criteria.ref, criteria.digest, both)
    monkeypatch.setattr(service_run, "load_criteria", lambda: two)
    change, _, reason = runs.ONE_FACT["no_table"]
    changed = _changed(evidence, lambda d: change(d["observation"]))
    records = _qualify(tmp_path, changed, said)
    assert _statuses(records) == _all("unqualified")
    assert all(reason in r["detail"] for r in records.values())
    runs.ONE_FACT["killed"][0](changed["observation"])
    records = _qualify(tmp_path, changed, said)
    assert _statuses(records) == _all("failed")
    for record in records.values():
        assert [f["rule_id"] for f in record["evidence"]["findings"]] == ["a"]
        assert [u["rule_id"] for u in record["evidence"]["undecided"]] == ["b"]
        assert len(record["evidence"]["rules"]) == 2


def test_the_criteria_name_each_rule_once_and_repeat_none() -> None:
    assert [[r["kind"] for r in entry["rules"]] for entry in CRITERIA["laws"]] == [
        [rule] for rule in rules.RULES
    ]
    assert all(set(r) == {"id", "kind"} for entry in CRITERIA["laws"] for r in entry["rules"])


# ── receipt @4 and its gate ──────────────────────────────────────────────────


def _closure(root: Path, *, bound: bool) -> tuple[Path, Path]:
    """The synthetic composed service, with the runtime profile or with none."""
    cases = {"ref": "urn:l9:synthetic:service-fixtures:1.0", "digest": "sha256:" + "7" * 64}
    index = root / "catalog/INDEX.yaml"
    shutil.copytree(golden.REAL_CATALOG.parent, index.parent)
    document = yaml.safe_load(index.read_text())
    document["product_fixture_sets"][law.RUNTIME_PROFILE_ID] = [
        {"product_ref": golden.APP, **cases}
    ]
    index.write_text(yaml.safe_dump(document))

    def declare(closure: Doc) -> None:
        closure["fixture_case_sets"] = [
            {
                "profile_ref": law.RUNTIME_PROFILE_ID,
                "fixture_case_ref": cases["ref"],
                "fixture_case_digest": cases["digest"],
            }
        ]

    spec = golden.Spec(
        kind="service",
        archetype=golden.SERVICE_ARCHETYPE,
        binding="l9.binding/python-http-service@1",
    )
    if bound:
        spec.profile, spec.profile_laws = True, LAWS
        spec.profile_ref, spec.closure = law.RUNTIME_PROFILE_ID, declare
    return golden.app(root / "service", spec), index


def _receipt(root: Path, *, bound: bool = True, evidence: EvidenceInput | None = None) -> Doc:
    path, index = _closure(root, bound=bound)
    receipt = run_closure(
        ClosureRunRequest(
            closure_path=path,
            product_root=path.parent,
            catalog_index=index,
            qualify=True,
            runtime_evidence=evidence,
        )
    )
    verify_receipt(receipt)
    return receipt


def test_under_receipt_4_the_five_stay_open_and_the_gate_closed(tmp_path: Path) -> None:
    before = _receipt(tmp_path / "before", bound=False)["observation_or_outcome"]["birth_gate"]
    receipt = _receipt(tmp_path / "after")
    assert receipt["schema"] == "l9-conformance/conformance-receipt@4"
    outcome = receipt["observation_or_outcome"]
    after = outcome["birth_gate"]
    assert before["birth_passable"] is after["birth_passable"] is False
    assert [q["status"] for q in outcome["qualifications"]] == ["unqualified"] * 5
    (coverage,) = receipt["governing_coordinates"]["profile_coverage"]
    assert coverage["conformance_class"] == "runtime"
    assert coverage["law_refs"] == list(STATEMENTS)
    gone = [r for r in before["reasons"] if r not in after["reasons"]]
    new = [r for r in after["reasons"] if r not in before["reasons"]]
    # One missing profile was two reasons. Each of its obligations is now a reason of its own.
    assert gone == [
        NO_PROFILE_OBLIGATION,
        "required conformance class runtime has no profile with an obligation",
    ]
    assert new == [f"obl.{ref}: declared by a bound profile, unqualified" for ref in STATEMENTS]
    assert "required conformance class core has no profile with an obligation" in after["reasons"]


def test_receipt_4_takes_no_service_run_evidence(tmp_path: Path, conforming: Conforming) -> None:
    receipt = _receipt(tmp_path / "service", evidence=_bound(tmp_path, conforming[0]))
    outcome = receipt["observation_or_outcome"]
    assert [q["status"] for q in outcome["qualifications"]] == ["unqualified"] * 5
    assert outcome["birth_gate"]["birth_passable"] is False


def test_a_service_without_pinned_cases_is_refused(tmp_path: Path) -> None:
    path, _ = _closure(tmp_path, bound=True)
    with pytest.raises(RunnerRefusal, match="pins 0 product fixture sets"):
        run_closure(
            ClosureRunRequest(
                closure_path=path, product_root=path.parent, catalog_index=golden.REAL_CATALOG
            )
        )


# ── the profile and the law ──────────────────────────────────────────────────


def test_the_profile_is_a_candidate_with_five_obligations_and_claims_no_admission() -> None:
    index = yaml.safe_load(golden.REAL_CATALOG.read_text())
    entry = next(p for p in index["profiles"] if p["id"] == law.RUNTIME_PROFILE_ID)
    assert entry["status"] == PROFILE["status"] == "candidate"
    assert entry["conformance_class"] == PROFILE["conformance_class"] == "runtime"
    assert PROFILE["scope"] == CORE["scope"]
    assert len(PROFILE["membership"]) == 1
    assert [o["rule"] for o in PROFILE["obligations"]] == list(rules.RULES) == FIVE
    assert {o["verification_class"] for o in PROFILE["obligations"]} == {
        "external_runtime_evidence"
    }
    assert "external_runtime_evidence" in ir.VERIFICATION_CLASSES
    assert PROFILE["publication"]["admitted"] is False
    assert PROFILE["draft"]["status"] == "draft_not_admitted"
    for release in authority.releases().values():
        assert law.RUNTIME_PROFILE_ID not in release.conformance_profiles
    assert check(law.ROOT) == []


def test_every_obligation_cites_its_law_and_every_settled_meaning_an_obligation() -> None:
    """R4 and R5 stand on one rule of the binding each; the others on a law and what realizes it."""
    ids = {o["id"] for o in PROFILE["obligations"]}
    cited = [c.get("obligation") for c in PROFILE["obligation_source"]["cited_rules"]]
    assert {c for c in cited if c} == ids
    settled = {
        PROFILE[name]["resolves"]: PROFILE[name]["obligation"]
        for name in ("invalid_credential_ruling", "runtime_identity_ruling")
    }
    assert set(settled.values()) <= ids
    assert set(settled) == {"U-SERVICE-RUNTIME-3", "U-SERVICE-RUNTIME-4"}


DECIDED = "decided by the compiler CTO under delegated authority (2027-01-02)"


@pytest.mark.parametrize("profile", [CORE, PROFILE], ids=["core", "runtime"])
def test_nothing_is_open_in_a_service_profile_and_each_ruling_says_who_decided(
    profile: Doc,
) -> None:
    """Each meaning once open is settled once. The Foundation's check refuses an open one."""
    assert profile["unresolved"] == []
    rulings = [profile[k] for k in profile if k.endswith(("_ruling", "_requirements_scope"))]
    name = profile["conformance_class"].upper()
    settled = [f"U-SERVICE-{name}-{n}" for n in range(1, len(rulings) + 1)]
    assert sorted(r["resolves"] for r in rulings) == settled
    assert {r["ruled_by"] for r in rulings} == {f"l9-conformance (ADR-005; {DECIDED})"}


def test_the_least_that_is_asked_is_what_the_run_asks() -> None:
    """The ruling names the four kinds of credential in words, and the rules hold them by name."""
    kinds = [name.removesuffix("_credential") for name in rules.INVALID]
    assert f"({', '.join(kinds)})" in PROFILE["invalid_credential_ruling"]["statement"]


def _law_root(root: Path) -> Path:
    """The lists the profile traces to, in the shape of the law files (not their bytes)."""
    unassigned = PROFILE["kind_requirements_scope"]["unassigned_requirements"]
    member = {rule: o["law_source"]["member"] for rule, o in OBLIGATIONS.items()}
    archetype = PROFILE["scope"]["archetype_ref"]
    (routed,) = [
        c["member"]
        for c in PROFILE["obligation_source"]["cited_rules"]
        if c["member"].startswith("the_routed_surfaces_are_exactly_")
    ]
    maps = ("runtime_identity", "health", "readiness", "process_entrypoint")
    documents: Doc = {
        "product_kinds": {
            "kinds": {
                "service": {
                    "deployment_model": "independent_runtime",
                    "requires": [
                        *unassigned["kinds.service.requires"],
                        *(member["R2"], member["R3"], member["R4"]),
                    ],
                    "forbidden": unassigned["kinds.service.forbidden"],
                }
            }
        },
        "service_archetypes": {
            "archetypes": [
                {
                    "id": archetype,
                    "properties": [
                        *unassigned[f"{archetype}.properties"],
                        *(member["R2"], member["R3"]),
                    ],
                    "forbidden": unassigned[f"{archetype}.forbidden"],
                }
            ]
        },
        "architecture_rules": {
            "rules": [
                {
                    "id": "l9.arch-rule/product-kind-service@1",
                    "derive": {"architecture_obligations": [*unassigned[ARCH], member["R1"]]},
                }
            ]
        },
        "vocabulary": {"terms": {"independent_runtime": "a meaning"}},
        "binding_catalog": {
            "bindings": [
                {
                    "id": "l9.binding/python-http-service@1",
                    "maps": dict.fromkeys((*maps, "authentication_boundary"), "a meaning"),
                    "rules": [routed, member["R5"]],
                }
            ]
        },
        "conformance_model": {
            "ownership_boundary": {"l9_conformance_owns": ["executable_conformance"]}
        },
    }
    (root / "semantics").mkdir()
    for name, document in documents.items():
        (root / f"semantics/{name}.yaml").write_text(yaml.safe_dump(document))
    return root


def test_what_the_profile_names_traces_to_the_law(tmp_path: Path) -> None:
    assert law.trace(PROFILE, CRITERIA, _law_root(tmp_path)) == []


def _cite(at: int) -> Callable[[Doc, Doc], None]:
    def change(profile: Doc, _: Doc) -> None:
        profile["obligation_source"]["cited_rules"][at]["member"] = "invented"

    return change


def _drop(names: list[str]) -> None:
    names.pop()


def _more(name: str) -> Callable[[list[str]], None]:
    return lambda names: names.append(name)


def _not_carried(key: str, change: Callable[[list[str]], None]) -> Callable[[Doc, Doc], None]:
    return lambda profile, _: change(
        profile["kind_requirements_scope"]["unassigned_requirements"][key]
    )


def _lists(other: dict[str, list[str] | None]) -> Callable[[Doc, Doc], None]:
    """Other lists beside those of the profile; None leaves a whole list out."""

    def change(profile: Doc, _: Doc) -> None:
        scope = profile["kind_requirements_scope"]
        lists = {**scope["unassigned_requirements"], **other}
        scope["unassigned_requirements"] = {k: v for k, v in lists.items() if v is not None}

    return change


def _criteria(at: int, field: str) -> Callable[[Doc, Doc], None]:
    return lambda _, criteria: criteria["laws"][at].update({field: "invented"})


@pytest.mark.parametrize(
    ("change", "failure"),
    [
        (_cite(0), "invented is not one entry of semantics/product_kinds.yaml"),
        (_cite(1), "invented is not one entry of semantics/vocabulary.yaml"),
        (_cite(2), "invented is not one entry of semantics/binding_catalog.yaml"),
        (_not_carried("kinds.service.requires", _drop), "kinds.service.requires: the law"),
        (_not_carried(ARCH, _drop), f"{ARCH}: the law lists"),
        (
            _not_carried("kinds.service.forbidden", _more("invented")),
            "kinds.service.forbidden: the law lists",
        ),
        (
            # carried by R2 and listed as not carried
            _not_carried("kinds.service.requires", _more("independent_runtime_identity")),
            "kinds.service.requires: the law lists",
        ),
        (_lists({"kinds.service.forbidden": None}), "kinds.service.forbidden: the law lists"),
        (_lists({"kinds.service.invented": []}), "kinds.service.invented: the law lists []"),
        (_criteria(4, "statement"), "the criteria's statement is not the profile's"),
        (_criteria(2, "law_ref"), "the criteria's law_ref is not the profile's"),
    ],
)
def test_a_name_the_law_does_not_have_is_found(
    tmp_path: Path, change: Callable[[Doc, Doc], None], failure: str
) -> None:
    profile, criteria = copy.deepcopy(PROFILE), copy.deepcopy(CRITERIA)
    change(profile, criteria)
    (found,) = law.trace(profile, criteria, _law_root(tmp_path))
    assert found.startswith(failure)


def test_a_status_is_derived_from_the_evidence_alone(
    tmp_path: Path, conforming: Conforming
) -> None:
    evidence, said, _ = conforming
    for document in (evidence, _changed(evidence, _stopped), _changed(evidence, _asked_twice)):
        for record in _qualify(tmp_path, document, said).values():
            assert record["status"] == derive_status(record["evidence"])
