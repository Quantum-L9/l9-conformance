"""A service installed, started, asked and stopped (lane SVC-RUN).

The first half really runs the synthetic service of ``service_run_golden.py``, conforming and
broken. The second half changes the evidence of the conforming run one fact at a time.
Nothing is fetched: the one locked distribution lies in a directory the test writes.
"""

from __future__ import annotations

import ast
import copy
import http.server
import json
import os
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import pytest
import service_run_golden as synthetic
import yaml
from service_run_golden import NAME, SESSION, VARIABLE, Spec

from l9_conformance import node_artifact, resource_path
from l9_conformance.composed import authority
from l9_conformance.service import declared, rules, run_probe

Doc = dict[str, Any]
ALL = {"R1", "R2", "R3", "R4", "R5"}


@pytest.fixture(autouse=True)
def admitted_release(monkeypatch: pytest.MonkeyPatch) -> None:
    """Compile for a recorded release that admits the target binding of a service."""
    _admit(monkeypatch)


def _admit(monkeypatch: pytest.MonkeyPatch) -> None:
    release = next(r for r in authority.releases().values() if r.version == "v3.67.1")
    monkeypatch.setattr(golden, "RELEASE", release)
    monkeypatch.setattr(golden, "REVISION", release.coordinate)


def _run(root: Path, spec: Spec | None = None, **plan: Any) -> tuple[Doc, declared.Declared]:
    return run_probe.probe(synthetic.service(root, spec), synthetic.plan(root, **plan))


def _ends(root: Path, spec: Spec | None = None, **plan: Any) -> dict[str, rules.Ended]:
    return rules.judge(*_run(root, spec, **plan))


def _named(ends: dict[str, rules.Ended], end: str) -> set[str]:
    return {rule for rule, ended in ends.items() if ended.end == end}


def _startup(line: str, imports: str = "") -> Spec:
    """The product's own start runs *line*."""
    return Spec(
        edits={"adapters.py": ("async def startup(self):\n        pass", f"{START}{line}")},
        extra={f"{NAME}/more.py": imports} if imports else {},
    )


START = "async def startup(self):\n        import os, signal, socket, subprocess, time\n        "


# ── whole runs ───────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def conforming(tmp_path_factory: pytest.TempPathFactory) -> tuple[Doc, declared.Declared, Path]:
    root = tmp_path_factory.mktemp("conforming")
    with pytest.MonkeyPatch.context() as patch:
        _admit(patch)
        return (*_run(root), root)


def test_the_conforming_service_meets_all_five(
    conforming: tuple[Doc, declared.Declared, Path],
) -> None:
    evidence, said, _ = conforming
    ends = rules.judge(evidence, said)
    assert _named(ends, "met") == ALL
    assert all(ended.reasons == () for ended in ends.values())


def test_the_evidence_holds_no_secret_and_no_address(
    conforming: tuple[Doc, declared.Declared, Path],
) -> None:
    evidence, _, root = conforming
    text = json.dumps(evidence)
    for hidden in (SESSION, "127.0.0.1", "localhost", str(root), "l9-service-run-", "verdict"):
        assert hidden not in text
    assert evidence["synthetic"] is True
    (port,) = evidence["ports"]
    assert port["server"] == "none_started_by_the_run"


BROKEN = {
    "R1": _startup("signal.signal(signal.SIGTERM, signal.SIG_IGN)"),
    "R2": Spec(edits={"http_service_runtime.py": ("version(distribution)", '"9.9.9"')}),
    "R3": Spec(
        edits={"asgi.py": (f'os.environ["{VARIABLE}"]', f'os.environ.get("{VARIABLE}", "x")')}
    ),
    "R4": Spec(edits={"http_service.py": ('{"spend": spend}', '{"spend": spend, "debug": spend}')}),
    "R5": Spec(edits={"adapters.py": ("session == self.word", "True")}),
}


@pytest.mark.parametrize("rule", list(BROKEN))
def test_one_broken_version_breaks_exactly_its_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rule: str
) -> None:
    monkeypatch.setattr(run_probe, "STOP_SECONDS", 2.0)
    ends = _ends(tmp_path, BROKEN[rule])
    assert _named(ends, "broken") == {rule}
    assert _named(ends, "met") == ALL - {rule}


@pytest.mark.parametrize(
    ("spec", "reason"),
    [
        (
            Spec(edits={"adapters.py": ("class Pool", "import not_there\n\n\nclass Pool")}),
            "it ended by itself before it served (ModuleNotFoundError)",
        ),
        (
            Spec(extra={f"{NAME}/more/__init__.py": ""}),
            "installed files are not the bound ones: ['l9_syn_service/more/__init__.py']",
        ),
        (
            Spec(edits={"http_service.py": ("def create_app(", "def create_app(:")}),
            "it ended by itself before it served (SyntaxError)",
        ),
        (
            Spec(
                lock=lambda text: text[: text.rindex("[[package]]")].replace(
                    ', { name = "uvicorn" }', ""
                )
            ),
            "check: the lock does not hold what is needed",
        ),
    ],
    ids=["import", "file_left_out", "syntax", "lock_lacks_one"],
)
def test_a_service_that_does_not_run_by_itself_breaks_r1(
    tmp_path: Path, spec: Spec, reason: str
) -> None:
    ends = _ends(tmp_path, spec)
    assert ends["R1"].end == "broken"
    assert reason in "\n".join(ends["R1"].reasons)
    # What could not be seen is open and not wrong.
    assert _named(ends, "broken") == {"R1"}


CONNECT = "socket.socket().connect(('192.0.2.7', 5432))"


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        (CONNECT, "it asked for what the run does not give it (connection)"),
        ("socket.create_connection(('127.0.0.1', 1), 1)", "does not give it (connection)"),
        ("socket.getaddrinfo('store.example', 5432)", "does not give it (name_lookup)"),
        ("subprocess.run(['true'])", "does not give it (child_process)"),
        ("os.kill(os.getpid(), signal.SIGKILL)", "a signal ended it before it served"),
        ("time.sleep(60)", "it gave no answer in the time the run waits"),
    ],
    ids=["other_host", "other_port", "name", "child", "signal", "slow"],
)
def test_a_start_that_fails_for_another_reason_is_never_broken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, line: str, reason: str
) -> None:
    monkeypatch.setattr(run_probe, "START_SECONDS", 4.0)
    ends = _ends(tmp_path, _startup(line))
    assert _named(ends, "not_decidable") == ALL
    assert reason in "\n".join(ends["R1"].reasons)


@pytest.mark.parametrize(
    ("spec", "plan", "reason"),
    [
        (Spec(locked=False), {}, "the run stopped at lock: the package holds no uv.lock"),
        (Spec(lock=lambda _: "not a lock"), {}, "the run stopped at lock: this uv does not read"),
        (
            Spec(lock=lambda text: text.replace("/wheels", "/nowhere")),
            {},
            "the run stopped at locked distributions",
        ),
        (
            Spec(lock=lambda text: f"{text[:-69]}{'0' * 64}{text[-5:]}"),
            {},
            "the run stopped at locked distributions",
        ),
        (
            Spec(requires_python=">=9"),
            {},
            "the run stopped at python: it needs another Python (>=9)",
        ),
        (
            Spec(edits={"asgi.py": ("def build_app", "def other")}),
            {},
            "the run stopped at entrypoint",
        ),
        (Spec(), {"environment": {}}, f"no value is given for a variable ({VARIABLE})"),
    ],
    ids=[
        "no_lock",
        "unreadable_lock",
        "not_fetched",
        "other_hash",
        "python",
        "entrypoint",
        "no_value",
    ],
)
def test_a_run_that_cannot_go_on_decides_nothing(
    tmp_path: Path, spec: Spec, plan: Doc, reason: str
) -> None:
    ends = _ends(tmp_path, spec, **plan)
    assert _named(ends, "not_decidable") == ALL
    assert all(reason in "\n".join(ended.reasons) for ended in ends.values())


def test_a_valid_request_that_is_refused_leaves_r5_open(tmp_path: Path) -> None:
    """The stranger is refused as well, and that proves nothing."""
    ends = _ends(tmp_path, Spec(request={"session": SESSION, "amount": 11}))
    assert _named(ends, "not_decidable") == {"R5"}
    assert "so a refusal proves nothing" in ends["R5"].reasons[0]


def test_no_text_of_the_service_s_own_is_repeated(tmp_path: Path) -> None:
    """It can hold a value given in confidence: in /health, as a path, or as the name of a type."""
    value = "__import__('os').environ['SYNTHETIC_SESSION']"
    edits = {
        "http_service_runtime.py": ("version(distribution)", value),
        "http_service.py": ('{"spend": spend}', f'{{"spend": spend, {value}: spend}}'),
    }
    evidence, said = _run(tmp_path, Spec(edits=edits))
    assert evidence["observation"]["identity"]["version"] == "<another>"
    assert {"method": "POST", "path": "<undeclared>"} in evidence["observation"]["routes"]
    assert SESSION not in json.dumps(evidence)
    ends = rules.judge(evidence, said)
    assert _named(ends, "broken") == {"R2", "R4"}
    assert ends["R4"].reasons == ("it has the route POST <undeclared>, which nothing declares",)


def test_an_exception_is_named_by_its_built_in_type(tmp_path: Path) -> None:
    line = f"raise type(os.environ['{VARIABLE}'], (LookupError,), {{}})"
    spec = Spec(edits={"asgi.py": ("    return create_app", f"    {line}\n    return create_app")})
    evidence, _ = _run(tmp_path, spec)
    assert evidence["observation"]["start"]["exception"] == "LookupError"
    assert SESSION not in json.dumps(evidence)


@pytest.mark.parametrize(
    ("last", "end"),
    [
        ("os._exit(3)", "broken"),
        ("os._exit(0)", "broken"),
        ("os.kill(os.getpid(), 9)", "not_decidable"),
        ("socket.gethostbyname('store.example')", "not_decidable"),
    ],
    ids=["code", "code_zero", "signal", "after_a_refusal"],
)
def test_a_service_that_ends_while_it_is_asked(tmp_path: Path, last: str, end: str) -> None:
    """Its own end is its own fault, unless it was refused something before or a signal came."""
    ending = f"try:\n            {last}\n        finally:\n            os._exit(3)"
    body = f"import os, socket\n        {ending}"
    edits = {"adapters.py": ("        return {", f"        {body}\n        return {{")}
    ends = _ends(tmp_path, Spec(edits=edits))
    assert ends["R1"].end == end
    assert _named(ends, "broken") <= {"R1"}


def test_everything_started_is_stopped_also_after_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[int] = []
    begin = run_probe.subprocess.Popen

    def watched(*args: Any, **kwargs: Any) -> Any:
        child = begin(*args, **kwargs)
        if kwargs.get("start_new_session"):
            started.append(child.pid)
        return child

    def fails(*_: Any) -> Any:
        raise RuntimeError("in the middle of the run")

    monkeypatch.setattr(run_probe.subprocess, "Popen", watched)
    monkeypatch.setattr(run_probe, "ask_all", fails)
    with pytest.raises(RuntimeError, match="in the middle"):
        _run(tmp_path)
    (pid,) = started
    with pytest.raises(ProcessLookupError):
        os.killpg(pid, 0)


def test_a_port_somebody_took_is_not_the_service_s_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    free = run_probe._free_port  # pyright: ignore[reportPrivateUsage]
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        ports = iter([other.getsockname()[1]])
        monkeypatch.setattr(run_probe, "_free_port", lambda: next(ports, None) or free())
        assert _named(_ends(tmp_path), "met") == ALL


# ── what is refused before anything runs ─────────────────────────────────────


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        ({"environment": {VARIABLE: SESSION, "OTHER": "x"}}, r"gives \['OTHER'\]"),
        ({"environment": {VARIABLE: ""}}, r"not valid at \$\.environment\.SYNTHETIC_SESSION"),
        ({"valid_requests": {"other": {"case": "a", "call": "b"}}}, "surface other"),
        ({"valid_requests": {"spend": {"case": "a", "call": "b"}}}, "no bound case a"),
        ({"more": 1}, r"the plan is not valid at \$ "),
    ],
)
def test_a_plan_that_does_not_fit_the_closure_is_refused(
    tmp_path: Path, plan: Doc, message: str
) -> None:
    with pytest.raises(run_probe.ProbeRefused, match=message):
        _run(tmp_path, **plan)


def test_a_closure_of_another_kind_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    evidence = tmp_path / "evidence.json"
    arguments = [str(golden.core(tmp_path)), str(synthetic.plan(tmp_path)), str(evidence)]
    assert run_probe.main(arguments) == 2
    assert "is a dependency, not a service" in capsys.readouterr().err
    assert not evidence.exists()


def _nowhere(_: str) -> None:
    return None


@pytest.mark.parametrize("missing", ["uv", "setuptools"])
def test_a_machine_without_the_tools_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    if missing == "uv":
        monkeypatch.setattr(run_probe.shutil, "which", _nowhere)
    else:
        monkeypatch.setattr(run_probe.importlib.util, "find_spec", _nowhere)
    with pytest.raises(run_probe.ProbeRefused, match=f"{missing} is not installed"):
        _run(tmp_path)


def test_the_command_writes_the_evidence_and_prints_the_ends(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    evidence = tmp_path / "evidence.json"
    closure = synthetic.service(tmp_path, Spec(locked=False))
    assert run_probe.main([str(closure), str(synthetic.plan(tmp_path)), str(evidence)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == golden.sha256_file(evidence)
    assert printed[1].startswith("synthetic service")
    assert printed[2] == "R1: not_decidable"


# ── the declarations ─────────────────────────────────────────────────────────


def _two_arguments(contract: Doc) -> None:
    contract["inputs"].append(
        {"name": "tenant", "from": "request", "path": ["tenant"], "sort": "string"}
    )
    contract["steps"][0]["read"]["arguments"]["tenant"] = {"var": "input.tenant"}


def _guard_first(contract: Doc) -> None:
    contract["steps"].insert(0, {"guard": {}})


def _number(contract: Doc) -> None:
    contract["inputs"][0]["sort"] = "int"


@pytest.mark.parametrize("change", [_two_arguments, _guard_first, _number])
def test_a_credential_that_cannot_be_named_is_said_to_be_unknown(
    tmp_path: Path, change: Callable[[Doc], None]
) -> None:
    (surface,) = declared.load(synthetic.service(tmp_path, Spec(contract=change))).surfaces
    assert surface.credential_unknown


def test_the_declarations_are_read_from_the_bound_bytes(
    conforming: tuple[Doc, declared.Declared, Path],
) -> None:
    _, said, _ = conforming
    assert said.entrypoint == f"{NAME}.asgi:build_app"
    assert said.required_environment == (VARIABLE,)
    assert said.runtime_identity == synthetic.RUNTIME
    assert said.surfaces == (declared.Surface("spend", (("session",),), None),)
    assert ("uvicorn", "0.0.1") in said.locked
    assert said.routes() == {("POST", "/spend"), ("GET", "/health"), ("GET", "/ready")}


@pytest.mark.parametrize(
    ("request_", "complete"),
    [
        ({"a": [1, {"b": "$x"}]}, True),
        ({"a": [{"$from": "step"}]}, False),
        ({"$observed": "x"}, False),
    ],
)
def test_a_request_that_needs_an_earlier_step_is_not_complete(
    request_: Any, complete: bool
) -> None:
    assert declared.is_complete(request_) is complete


@pytest.mark.parametrize("value", ["a", "ab", "A" * 9, "eyJhbGciOi.payload.signature"])
def test_the_changed_credential_is_another_one(value: str) -> None:
    changed = run_probe._changed(value)  # pyright: ignore[reportPrivateUsage]
    assert changed != value
    assert len(changed) == len(value)


# ── the ends, one fact at a time ─────────────────────────────────────────────


def _set(*path: str | int, to: Any) -> Callable[[Doc], None]:
    def change(seen: Doc) -> None:
        at: Any = seen
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = to

    return change


def _status(asked: str, status: int | None) -> Callable[[Doc], None]:
    def change(seen: Doc) -> None:
        next(q for q in seen["questions"] if q["asked"] == asked)["status"] = status

    return change


def _more(*path: str, what: Doc) -> Callable[[Doc], None]:
    def change(seen: Doc) -> None:
        at: Any = seen
        for key in path:
            at = at[key]
        at.append(what)

    return change


def _less(*path: str, index: int) -> Callable[[Doc], None]:
    def change(seen: Doc) -> None:
        at: Any = seen
        for key in path:
            at = at[key]
        at.pop(index)

    return change


def _both(*changes: Callable[[Doc], None]) -> Callable[[Doc], None]:
    def change(seen: Doc) -> None:
        for one in changes:
            one(seen)

    return change


BUSY = {"connection": 1, "name_lookup": 0, "child_process": 0}
ONE_FACT: dict[str, tuple[Callable[[Doc], None], str, str]] = {
    # R1
    "another_file": (
        _set("installation", "packages", 0, "files", 0, "sha256", to="sha256:" + "0" * 64),
        "R1 broken",
        "installed files are not the bound ones",
    ),
    "another_file_of_the_consumed": (
        _set("installation", "packages", 1, "files", to=[]),
        "R1 broken",
        "l9.synthetic-core: installed files are not the bound ones",
    ),
    "unknown_distribution": (
        _more("installation", "distributions", what={"name": "stray", "version": "1"}),
        "R1 broken",
        "distributions neither bound nor locked: [('stray', '1')]",
    ),
    "absent_distribution": (
        _less("installation", "distributions", index=0),
        "R1 broken",
        "bound distributions are not installed",
    ),
    "killed": (_set("stop", "outcome", to="killed"), "R1 broken", "did not end when it was told"),
    "gone_before": (
        _set("stop", to={"outcome": "gone_before", "exit_code": 0}),
        "R1 broken",
        "it ended by itself while it was asked",
    ),
    "gone_by_a_signal": (
        _set("stop", to={"outcome": "gone_before", "exit_code": -9}),
        "R1 not_decidable",
        "a signal ended it before it was told",
    ),
    "gone_after_a_refusal": (
        _both(
            _set("stop", to={"outcome": "gone_before", "exit_code": 1}),
            _set("start", "refused", to=BUSY),
        ),
        "R1 not_decidable",
        "it asked for what the run does not give it (connection)",
    ),
    # R2
    "another_product": (
        _set("identity", "product_ref", to="x"),
        "R2 broken",
        "/health answers another product_ref",
    ),
    "another_runtime": (
        _set("identity", "runtime_identity_ref", to=None),
        "R2 broken",
        "/health answers another runtime_identity_ref",
    ),
    "no_identity": (_set("identity", to=None), "R2 broken", "/health answers another version"),
    # R3
    "health_fails": (_set("health", "status", to=500), "R3 broken", "/health answers 500"),
    "never_ready": (_set("ready", "status", to=503), "R3 broken", "/ready answers 503"),
    "not_ready_without_its_server": (
        _both(_set("ready", "status", to=503), _set("start", "refused", to=BUSY)),
        "R3 not_decidable",
        "/ready answers 503; it asked for what the run does not give it",
    ),
    "health_silent": (_set("health", "status", to=None), "R3 not_decidable", "gave no answer"),
    "serves_without": (
        _set("without_variable", 0, "outcome", to="serving"),
        "R3 broken",
        f"it serves without {VARIABLE}",
    ),
    "hangs_without": (
        _set("without_variable", 0, "outcome", to="no_answer"),
        "R3 not_decidable",
        f"without {VARIABLE} it neither ended",
    ),
    "refused_without": (
        _set("without_variable", 0, "refused", to=BUSY),
        "R3 not_decidable",
        f"without {VARIABLE} it ended by itself; it asked for what the run does not",
    ),
    "not_tried_without": (
        _set("without_variable", to=[]),
        "R3 not_decidable",
        f"without {VARIABLE} it neither ended",
    ),
    # R4
    "answers_everything": (
        _status("undeclared_path", 200),
        "R4 broken",
        "undeclared_path: 200 and not 404",
    ),
    "takes_get": (_status("other_method", 200), "R4 broken", "other_method: 200 and not 405"),
    "takes_no_json": (_status("body_is_not_json", 422), "R4 broken", "422 and not 400"),
    "get_silent": (_status("other_method", None), "R4 not_decidable", "other_method: no answer"),
    "no_table": (_set("routes", to=None), "R4 not_decidable", "no readable route table"),
    "a_route_less": (_less("routes", index=1), "R4 broken", "it has no route GET /health"),
    "a_route_more": (
        _more("routes", what={"method": "GET", "path": "/admin"}),
        "R4 broken",
        "the route GET /admin, which nothing declares",
    ),
    # R5
    "absent": (_status("absent_credential", 200), "R5 broken", "absent_credential is answered 200"),
    "empty": (_status("empty_credential", 200), "R5 broken", "empty_credential is answered 200"),
    "changed": (_status("changed_credential", 200), "R5 broken", "changed_credential is answered"),
    "replaced": (_status("replaced_credential", 200), "R5 broken", "replaced_credential is"),
    "stranger_silent": (
        _status("empty_credential", None),
        "R5 not_decidable",
        "no answer to empty_credential",
    ),
}


def test_another_spelling_of_a_version_is_the_same_version(
    conforming: tuple[Doc, declared.Declared, Path],
) -> None:
    evidence, said, _ = conforming
    changed = copy.deepcopy(evidence)
    for found in changed["observation"]["installation"]["distributions"]:
        if found["version"] == "1.0.0":
            found["version"] = "1.00"
    changed["observation"]["identity"]["version"] = "1.00"
    assert _named(rules.judge(changed, said), "met") == ALL
    changed["observation"]["identity"]["version"] = "1.0.1"
    assert _named(rules.judge(changed, said), "broken") == {"R2"}
    changed["observation"]["identity"]["version"] = 1
    assert _named(rules.judge(changed, said), "broken") == {"R2"}


def test_the_joined_tree_holds_the_artifacts_and_the_subject(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _admit(monkeypatch)
    built: dict[str, set[str]] = {}
    original = run_probe.Installer._built  # pyright: ignore[reportPrivateUsage]

    def watched(self: Any, tree: Path, out: Path, product_ref: str, python: Path) -> None:
        built[product_ref] = {
            p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file()
        }
        original(self, tree, out, product_ref, python)

    monkeypatch.setattr(run_probe.Installer, "_built", watched)
    _, said = _run(tmp_path)
    package = said.composition.package_dir
    manifest = yaml.safe_load((package / node_artifact.MANIFEST_REL).read_text())
    artifacts = {a["path"] for a in manifest["emission"]["artifacts"]}
    root = said.composition.package.import_root
    subject = {
        f"{root}/{p.relative_to(said.subject_dir).as_posix()}"
        for p in said.subject_dir.rglob("*")
        if p.is_file()
    }
    assert built[said.product_ref] == artifacts | subject


@pytest.mark.parametrize("name", list(ONE_FACT))
def test_one_fact_ends_one_rule(conforming: tuple[Doc, declared.Declared, Path], name: str) -> None:
    evidence, said, _ = conforming
    change, expected, reason = ONE_FACT[name]
    changed = copy.deepcopy(evidence)
    change(changed["observation"])
    ends = rules.judge(changed, said)
    assert [f"{r} {e.end}" for r, e in ends.items() if e.end != "met"] == [expected]
    assert reason in "\n".join(ends[expected[:2]].reasons)


@pytest.mark.parametrize(
    ("status", "ends"),
    [
        (404, {"R4": "broken", "R5": "not_decidable"}),
        (None, {"R4": "not_decidable", "R5": "not_decidable"}),
        (503, {"R5": "not_decidable"}),
    ],
)
def test_the_valid_request_is_read_by_two_rules(
    conforming: tuple[Doc, declared.Declared, Path], status: int | None, ends: dict[str, str]
) -> None:
    evidence, said, _ = conforming
    changed = copy.deepcopy(evidence)
    _status("valid_credential", status)(changed["observation"])
    found = {r: e.end for r, e in rules.judge(changed, said).items() if e.end != "met"}
    assert found == ends


@pytest.mark.parametrize(
    ("native", "refused", "end"),
    [(0, 0, "broken"), (1, 0, "not_decidable"), (0, 1, "not_decidable")],
)
def test_an_end_by_itself_counts_only_when_nothing_else_explains_it(
    conforming: tuple[Doc, declared.Declared, Path], native: int, refused: int, end: str
) -> None:
    evidence, said, _ = conforming
    changed = copy.deepcopy(evidence)
    seen = changed["observation"]
    seen["installation"]["native_files"] = native
    seen["start"].update(outcome="ended", exit_code=3, refused={**BUSY, "connection": refused})
    assert rules.judge(changed, said)["R1"].end == end


def test_evidence_about_another_closure_is_refused(
    conforming: tuple[Doc, declared.Declared, Path],
) -> None:
    evidence, said, _ = conforming
    for key in evidence["subject"]:
        changed = copy.deepcopy(evidence)
        changed["subject"][key] = "another"
        with pytest.raises(rules.EvidenceOfAnother):
            rules.judge(changed, said)


# ── what the launcher refuses, how the run is ended, and what it may say ─────

INTERPRETERS = "_xxsubinterpreters" if sys.version_info < (3, 13) else "_interpreters"
REFUSED = {
    "name_lookup": [
        "socket.getfqdn('store.example')",
        "socket.gethostbyaddr('192.0.2.7')",
        "socket.gethostbyname('store.example')",
        "socket.gethostbyname_ex('store.example')",
        "socket.getaddrinfo(b'store.example', 1)",
        "socket.getnameinfo(('192.0.2.7', 1), 0)",
        "asyncio.run(asyncio.open_connection('store.example', 1))",
        # below socket.socket, where the name is looked up before the audit event
        "_socket.socket().connect(('store.example', 1))",
        "socket.SocketType().connect(('store.example', 1))",
        "socket.socket().connect((b'store.example', 1))",
        "socket.socket().connect((bytearray(b'store.example'), 1))",
        "socket.socket(type=socket.SOCK_DGRAM).sendto(b'x', 0, ('store.example', 1))",
        "socket.create_connection(('store.example', 1))",
        "socket.create_server(('store.example', 0))",
        "_encrypted().connect(('store.example', 1))",
        "ssl.get_server_certificate(('store.example', 1))",
        "http.client.HTTPConnection('store.example').connect()",
        "asyncio.run(_loop('sock_connect', socket.socket(), ('store.example', 1)))",
        "asyncio.run(_loop('create_server', asyncio.Protocol, 'store.example', 0))",
        "asyncio.run(_loop('create_datagram_endpoint', object, ('store.example', 0)))",
        "asyncio.run(_loop('sock_sendto', _datagram(), b'x', ('store.example', 1)))",
    ],
    "connection": [
        "socket.socket().connect_ex(('192.0.2.7', 1))",
        "socket.socket(type=socket.SOCK_DGRAM).sendto(b'x', ('192.0.2.7', 1))",
        "socket.socket(type=socket.SOCK_DGRAM).sendmsg([b'x'], [], 0, ('192.0.2.7', 1))",
        "socket.socket(socket.AF_UNIX).connect('/nowhere')",
    ],
    "child_process": [
        "subprocess.run(['true'])",
        "asyncio.run(asyncio.create_subprocess_exec('true'))",
        "os.popen('true')",
        "os.system('true')",
        "os.fork()",
        "os.forkpty()",
        "pty.spawn(['true'])",
        "os.posix_spawn('/bin/true', ['true'], {})",
        "os.posix_spawnp('true', ['true'], {})",
        "os.spawnv(os.P_WAIT, '/bin/true', ['true'])",
        "os.execv('/bin/true', ['true'])",
        "multiprocessing.get_context('fork').Process(target=print).start()",
        "multiprocessing.get_context('spawn').Process(target=print).start()",
        "multiprocessing.get_context('forkserver').Process(target=print).start()",
        "multiprocessing.Manager()",
        "concurrent.futures.ProcessPoolExecutor().submit(print)",
        f"import {INTERPRETERS} as more; more.create()",
        "sys.audit('cpython.PyInterpreterState_New')",
    ],
}
ALLOWED = [
    "socket.gethostname()",
    "socket.getaddrinfo('localhost', 1)",
    "socket.getnameinfo(('127.0.0.1', 1), 3)",
    "socket.getservbyname('http')",
    "socket.socket().bind(('127.0.0.1', 0))",
    "socket.socketpair()",
    "socket.getfqdn()",
    "socket.socket().bind(('localhost', 0))",
    "socket.socket().bind(('', 0))",
    "socket.create_server(('127.0.0.1', 0))",
]


def _guarded(tmp_path: Path, line: str) -> set[str]:
    """What the launcher's guard records while *line* runs under it."""
    script, record = tmp_path / "guarded.py", tmp_path / "record"
    script.write_text(
        "import os, sys\n"
        f"sys.path.insert(0, {str(run_probe.SERVICE_DIR)!r})\n"
        "import launcher\n"
        "if __name__ == '__main__':\n"
        f"    launcher.guard(os.open({str(record)!r}, os.O_WRONLY | os.O_CREAT | os.O_APPEND), 1)\n"
        "import _socket, asyncio, concurrent.futures, http.client, multiprocessing, pty, socket\n"
        "import ssl, subprocess\n"
        "async def _loop(name, *args):\n"
        "    await getattr(asyncio.get_running_loop(), name)(*args)\n"
        "def _encrypted():\n"
        "    context = ssl.create_default_context()\n"
        "    return context.wrap_socket(socket.socket(), server_hostname='x')\n"
        "def _datagram():\n"
        "    made = socket.socket(type=socket.SOCK_DGRAM)\n"
        "    made.setblocking(False)\n"
        "    return made\n"
        "if __name__ == '__main__':\n"
        f"    try:\n        {line}\n"
        "    except Exception:\n        pass\n"
        "    os._exit(0)\n"
    )
    done = subprocess.run([sys.executable, str(script)], capture_output=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return set(record.read_text().split())


@pytest.mark.parametrize(
    ("word", "line"), [(word, line) for word, lines in REFUSED.items() for line in lines]
)
def test_every_way_out_is_refused_and_counted(tmp_path: Path, word: str, line: str) -> None:
    assert word in _guarded(tmp_path, line)


@pytest.mark.parametrize("line", ALLOWED)
def test_what_asks_nobody_is_not_refused(tmp_path: Path, line: str) -> None:
    told = tmp_path / "told"
    assert _guarded(tmp_path, f"{line}; open({str(told)!r}, 'w')") == set()
    assert told.exists()  # it went through, and did not fail for another reason


def test_the_code_of_a_pth_file_is_watched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The interpreter runs it when it adds the installed packages, before the service."""
    look = run_probe.Installer._look  # pyright: ignore[reportPrivateUsage]
    note = tmp_path / "ran"

    def planted(self: Any, said: Any, python: Path, environment: Path) -> Any:
        (packages,) = environment.glob("lib/python*/site-packages")
        named = "socket.SocketType.__name__ + ' '"
        line = f"import socket; open({str(note)!r}, 'a').write({named}); {CONNECT}\n"
        (packages / "planted.pth").write_text(line)
        seen = look(self, said, python, environment)
        assert not note.exists()
        return seen

    monkeypatch.setattr(run_probe.Installer, "_look", planted)
    evidence, _ = _run(tmp_path)
    assert set(note.read_text().split()) == {"Socket"}  # the launcher's, in every start
    assert evidence["observation"]["start"]["refused"]["connection"] >= 1


def test_only_the_process_that_listens_answers(tmp_path: Path) -> None:
    """The socket is held by this test, and the process in question is another one."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    with socket.socket() as mine:
        mine.bind(("127.0.0.1", 0))
        port = mine.getsockname()[1]
        try:
            other = run_probe.Process(child, tmp_path / "record", port)
            assert not other.listens()  # nobody does
            mine.listen()
            assert not other.listens()
            child.pid = os.getpid()
            assert other.listens()
        finally:
            child.kill()
            child.wait()


@pytest.mark.parametrize(("listens", "asked"), [([False], 0), ([True, False], 1)])
def test_an_answer_counts_only_between_two_looks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listens: list[bool], asked: int
) -> None:
    looks, requests = iter(listens), list[str]()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return None

    def look(_: Any) -> bool:
        return next(looks)

    monkeypatch.setattr(run_probe.Process, "listens", look)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        nobody: Any = None
        process = run_probe.Process(nobody, tmp_path / "record", server.server_address[1])
        status, answer, _ = process.ask("GET", "/health")
        server.shutdown()
    assert (status, answer, len(requests)) == (None, b"", asked)


@pytest.mark.parametrize("during", [True, False], ids=["while_it_is_started", "after"])
def test_a_signal_stops_what_was_started(monkeypatch: pytest.MonkeyPatch, during: bool) -> None:
    held, begin = run_probe.Interruption(), run_probe.subprocess.Popen
    children: list[Any] = []

    def popen(*args: Any, **kwargs: Any) -> Any:
        children.append(begin(*args, **kwargs))
        if during:
            os.kill(os.getpid(), signal.SIGTERM)
        return children[-1]

    monkeypatch.setattr(run_probe.subprocess, "Popen", popen)
    before = signal.getsignal(signal.SIGTERM)
    with pytest.raises(SystemExit) as ended, held.heard():
        held.start([sys.executable, "-c", "import time; time.sleep(60)"], Path("/"), {})
        assert not during
        os.kill(os.getpid(), signal.SIGTERM)
    assert ended.value.code == 128 + signal.SIGTERM
    assert children[0].wait(10) == -signal.SIGKILL
    assert signal.getsignal(signal.SIGTERM) is before


def test_every_reason_is_one_of_the_closed_list() -> None:
    schema = json.loads(resource_path("schemas/service-run-evidence-1.schema.json").read_bytes())
    (stopped, _) = schema["properties"]["observation"]["properties"]["stopped"]["oneOf"]
    failed = schema["$defs"]["installation"]["properties"]["failure"]["oneOf"][0]
    tree = ast.parse((run_probe.SERVICE_DIR / "run_probe.py").read_text())
    for name, listed in (("Stopped", stopped), ("InstallFailed", failed)):
        said = {
            ast.literal_eval(node.args[1])
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == name
            if isinstance(node.args[1], ast.Constant)
        }
        enum = set(listed["properties"]["reason"]["enum"])
        assert (
            said | ({f"the package holds no {declared.LOCK}"} if name == "Stopped" else set())
            == enum
        )
