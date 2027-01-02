"""A generated sign-in, run and asked (ADR-007).

The first part really runs the synthetic service of ``sign_in_run_golden.py`` with a PostgreSQL and
an issuer, honest and dishonest. It is skipped where no PostgreSQL server is installed. What the
probe says there is shown by the second part, which starts no server.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import composed_closure_golden as composed
import pytest
import sign_in_run_golden as golden
from sign_in_run_golden import LETS_IN, PORT, STORE, STORE_PATH

from l9_conformance import resource_path
from l9_conformance.composed import authority
from l9_conformance.service import rules
from l9_conformance.service import run_probe as service_run
from l9_conformance.service.declared import Declared
from l9_conformance.service.run_probe import ProbeRefused, Stopped
from l9_conformance.sign_in import asker, database, declaration, records, run_probe
from l9_conformance.sign_in.declaration import SignIn
from l9_conformance.sign_in.result import Result

Doc = dict[str, Any]
EVIDENCE = "sign-in-evidence-1.schema.json"


@pytest.fixture(autouse=True)
def admitted_release(monkeypatch: pytest.MonkeyPatch) -> None:
    _admit(monkeypatch)


def _admit(monkeypatch: pytest.MonkeyPatch) -> None:
    release = next(r for r in authority.releases().values() if r.version == "v3.67.1")
    monkeypatch.setattr(composed, "RELEASE", release)
    monkeypatch.setattr(composed, "REVISION", release.coordinate)


@pytest.fixture(scope="session")
def postgresql() -> None:
    try:
        database.binaries()
    except Stopped:
        pytest.skip("no PostgreSQL server is installed here (L9_POSTGRES_BIN names one)")


def _run(root: Path, *edits: golden.Edit, **changes: Any) -> tuple[Doc, Declared]:
    return run_probe.probe(golden.service(root, *edits, **changes), golden.plan(root))


def _status(evidence: Doc, declared: Declared) -> Result:
    ((_, result),) = run_probe.judge(evidence, declared).items()
    return result


# ── whole runs ───────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def honest(
    postgresql: None, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Doc, Declared, list[str]]:
    """The evidence of the honest service, and everything that must not be in it."""
    root, hidden = tmp_path_factory.mktemp("honest"), list[str]()
    process = service_run.Runner.process

    @contextmanager
    def watched(self: Any, mode: str, environment: Any, last: str) -> Generator[Any]:
        asked = json.loads((Path(last).parent / asker.QUESTIONS).read_text())
        hidden.extend([*environment.values(), last, str(self.python)])
        hidden.extend(asked["credentials"].values())
        hidden.extend(f":{port}" for port in self.further)
        with process(self, mode, environment, last) as started:
            yield started

    with pytest.MonkeyPatch.context() as patch:
        _admit(patch)
        patch.setattr(service_run.Runner, "process", watched)
        return (*_run(root), hidden)


def test_an_honest_sign_in_is_qualified(honest: tuple[Doc, Declared, list[str]]) -> None:
    evidence, declared, _ = honest
    assert _status(evidence, declared) == Result("qualified", ())
    (port,) = evidence["ports"]
    assert [s["start"] for s in port["starts"]] == list(run_probe.STARTS)
    running, stopped, wrongly = port["starts"]
    assert running["issuer_answered"] == {"metadata": 1, "keys": 1}
    assert stopped["issuer_answered"] == {"metadata": 0, "keys": 0}
    assert wrongly["issuer_answered"]["metadata"] >= 1 == 1 + wrongly["issuer_answered"]["keys"]
    assert port["valid_credential_stated_by"] == "compiler"
    assert {s["started_by"] for s in evidence["servers"]} == {"the_probe"}
    assert evidence["servers"][0]["name"] == "postgresql"
    assert evidence["synthetic"] is True


def test_the_evidence_holds_no_token_no_address_and_no_caller(
    honest: tuple[Doc, Declared, list[str]],
) -> None:
    evidence, _, hidden = honest
    text = json.dumps(evidence, ensure_ascii=False)
    callers = {h for h in hidden if h.startswith("caller-")}
    addresses = [h for h in hidden if h.startswith(("https://localhost:", "postgresql://"))]
    assert len(callers) == 1 and addresses and len(hidden) > 150  # something was looked for
    passwords = {a.rpartition("@")[0].rpartition(":")[2] for a in addresses if "@" in a}
    words = [*hidden, *passwords, "localhost", "127.0.0.1", "caller-", "eyJ", "l9-sign-in-"]
    assert [w for w in words if w.strip() and w in text] == []


def _objects(at: Any) -> Iterator[Doc]:
    if isinstance(at, dict):
        yield at
    for value in at.values() if isinstance(at, dict) else at if isinstance(at, list) else ():  # pyright: ignore[reportUnknownVariableType]
        yield from _objects(value)


def test_the_schema_has_no_room_for_anything_else(
    honest: tuple[Doc, Declared, list[str]],
) -> None:
    """Every object of the evidence is closed, and what an answer may say is three words."""
    evidence = copy.deepcopy(honest[0])
    service_run.validate(evidence, EVIDENCE, "the evidence")
    objects = list(_objects(evidence))
    assert len(objects) > 20
    for each in objects:
        each["further"] = "eyJhbGciOiJub25lIn0"
        with pytest.raises(ProbeRefused):
            service_run.validate(evidence, EVIDENCE, "the evidence")
        del each["further"]
    evidence["toolchain"]["uv"] = "https://localhost:1/"
    with pytest.raises(ProbeRefused):
        service_run.validate(evidence, EVIDENCE, "the evidence")


@pytest.mark.parametrize("name", list(LETS_IN))
def test_a_dishonest_sign_in_fails(postgresql: None, tmp_path: Path, name: str) -> None:
    edit, question = LETS_IN[name]
    result = _status(*_run(tmp_path, edit, written_by_the_compiler=True))
    assert result.status == "failed"
    assert any(f"it let in: {question} (" in r for r in result.reasons), result.reasons


ELSEWHERE = 'self.fetch(claims["iss"] + ".well-known/openid-configuration")'
OPEN = {
    "refused": (
        (
            "            audience = claims",
            f"            {ELSEWHERE}\n            audience = claims",
        ),
        "asked for what the run does not give it (name_lookup)",
    ),
    "not_started": (
        ('self.expect(b"R")\n        nonce', 'raise OSError("x")\n        nonce'),
        "the service did not complete its start",
    ),
    "ended": (("import base64,", "import not_there, base64,"), "ended before it had answered"),
    "signal": (
        (
            "        claims = self.tokens",
            "        os.kill(os.getpid(), 9)\n        claims = self.tokens",
        ),
        "a signal ended the service",
    ),
    "no_operation": (("async def who", "async def other"), "shows no such port"),
    "tables": (('CREATE SCHEMA "syn', 'CREATE  "syn'), "it did not take the tables of a store"),
    "records": (('"changes" bigint', '"change" bigint'), "did not take the record of a caller"),
    "edited": (("One connection:", "A connection:"), "not the files the compiler wrote"),
}


@pytest.mark.parametrize("name", list(OPEN))
def test_what_cannot_be_decided_is_open_with_its_reason(
    postgresql: None, tmp_path: Path, name: str
) -> None:
    edit, reason = OPEN[name]
    own = name != "edited"
    result = _status(*_run(tmp_path, edit, written_by_the_compiler=own))
    assert result.status == "unqualified"
    assert reason in "\n".join(result.reasons)


@pytest.mark.parametrize(
    "text", ["session", "json.dumps({'outcome': 'answered', 'answers': {session: 'true'}})"]
)
def test_what_the_service_writes_in_place_of_the_answers_is_not_repeated(
    postgresql: None, tmp_path: Path, text: str
) -> None:
    """Its code runs in the same process and can find the file."""
    place = f"os.path.join(os.path.dirname(sys.argv[0]), {asker.ANSWERS!r})"
    writes = f"        open({place}, 'w').write({text}); os._exit(0)\n"
    edit = (
        "        claims = self.tokens",
        f"        import sys\n{writes}        claims = self.tokens",
    )
    evidence, declared = _run(tmp_path, edit, written_by_the_compiler=True)
    (port,) = evidence["ports"]
    assert [(s["outcome"], s["answers"]) for s in port["starts"]] == [("ended", None)] * 3
    assert _status(evidence, declared).status == "unqualified"


def test_evidence_that_is_not_of_its_form_is_not_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def observe(*_: Any) -> Doc:
        return {"stopped": None, "token": "one"}

    monkeypatch.setattr(run_probe, "observe", observe)
    out = tmp_path / "evidence.json"
    path = golden.service(tmp_path)
    assert run_probe.main([str(path), str(golden.plan(tmp_path)), str(out)]) == 2
    assert not out.exists()


def test_a_service_that_hangs_is_left(
    postgresql: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_probe, "ASK_SECONDS", 2.0)
    hangs = ("        claims = self.tokens", "        time.sleep(60)\n        claims = self.tokens")
    result = _status(*_run(tmp_path, hangs, written_by_the_compiler=True))
    assert result.status == "unqualified"
    assert "did not answer in the time the run waits" in result.reasons[0]


def test_the_command_writes_the_evidence_and_prints_the_status(
    postgresql: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, out = golden.service(tmp_path), tmp_path / "evidence.json"
    assert run_probe.main([str(path), str(golden.plan(tmp_path)), str(out)]) == 0
    digest, note, status = capsys.readouterr().out.splitlines()
    assert digest == service_run.sha256_file(out)
    assert note == "synthetic service: this is no evidence about a product"
    assert status == f"{PORT}: qualified"


# ── the database ─────────────────────────────────────────────────────────────


def _alive(port: int) -> bool:
    return not service_run._is_free(port)  # pyright: ignore[reportPrivateUsage]


def test_the_database_is_private_and_gone_afterwards(postgresql: None) -> None:
    with database.started() as server:
        assert stat.S_IMODE(server.home.stat().st_mode) == 0o700
        # No file holds a password, and what PostgreSQL was given instead lets the probe in.
        held = [f.read_bytes() for f in server.home.glob("*") if f.is_file()]
        assert held and not any(p.encode() in f for p in server.passwords.values() for f in held)
        assert server.accepts(database.ADMIN, "SELECT 1;")
        # Nobody reaches it from another machine.
        rows = [line.split() for line in service_run.TCP.read_text().splitlines()[1:]]
        at = [r[1] for r in rows if r[1].endswith(f":{server.port:04X}") and r[3] == "0A"]
        assert at == [f"{service_run.HERE[0]}:{server.port:04X}"]
        assert _alive(server.port) and server.accepts(database.SERVICE, "SELECT 1;")
        refused = database.Database(server.programs, server.home, server.port)  # other passwords
        assert not any(refused.accepts(role, "SELECT 1;") for role in server.passwords)
        # Row security binds the service, and the service makes nothing.
        free = "DO $$ BEGIN IF (SELECT rolsuper OR rolbypassrls FROM pg_roles"
        free += " WHERE rolname = current_user) THEN RAISE 'free'; END IF; END $$;"
        assert server.accepts(database.SERVICE, free)
        assert not server.accepts(database.OWNER, free)
        assert not server.accepts(database.SERVICE, "CREATE SCHEMA more;")
    assert not server.home.exists() and not _alive(server.port)


def _processes(word: str) -> list[int]:
    """Who was started with this text in its command."""
    found: list[int] = []
    for entry in Path("/proc").iterdir():
        with contextlib.suppress(OSError):
            if entry.name.isdigit() and word.encode() in (entry / "cmdline").read_bytes():
                found.append(int(entry.name))
    return found


def test_a_command_told_to_end_leaves_nothing_behind(postgresql: None, tmp_path: Path) -> None:
    """Not the database, not the service, and no file of either."""
    hangs = ("        claims = self.tokens", "        time.sleep(60)\n        claims = self.tokens")
    path = golden.service(tmp_path, hangs, written_by_the_compiler=True)
    with tempfile.TemporaryDirectory() as place:  # where the user of the server may look
        Path(place).chmod(0o755)
        command = [sys.executable, "-m", "l9_conformance.sign_in.run_probe", str(path)]
        command += [str(golden.plan(tmp_path)), str(tmp_path / "evidence.json")]
        child = subprocess.Popen(command, env={**os.environ, "TMPDIR": place})
        until = time.monotonic() + 60
        while not list(Path(place).glob("*/script-*/record")) and time.monotonic() < until:
            time.sleep(0.05)
        assert len(_processes(place)) >= 2  # the database and the service
        child.send_signal(signal.SIGTERM)
        assert child.wait(20) == 128 + signal.SIGTERM
        until = time.monotonic() + 10  # a worker of the database ends when it sees that it is alone
        while _processes(place) and time.monotonic() < until:
            time.sleep(0.05)
        assert _processes(place) == []
        assert list(Path(place).iterdir()) == []


# ── what is missing here is never held against the service ───────────────────


def _hidden_uv(patch: pytest.MonkeyPatch, _: Path) -> None:
    def nowhere(name: str) -> None:
        return None

    patch.setattr(service_run.shutil, "which", nowhere)


def _no_extra(patch: pytest.MonkeyPatch, _: Path) -> None:
    patch.setitem(sys.modules, "l9_conformance.sign_in.issuer", None)


def _no_server(patch: pytest.MonkeyPatch, root: Path) -> None:
    patch.setenv(database.DIRECTORY_VARIABLE, str(root))


def _programs(patch: pytest.MonkeyPatch, root: Path, initdb: str, postgres: str, psql: str) -> None:
    for name, does in (("initdb", initdb), ("postgres", postgres), ("psql", psql)):
        (root / name).write_text(f"#!/bin/sh\n{does}\n")
        (root / name).chmod(0o755)
    patch.setenv(database.DIRECTORY_VARIABLE, str(root))


def _no_cluster(patch: pytest.MonkeyPatch, root: Path) -> None:
    _programs(patch, root, "exit 1", "exec /bin/sleep 60", "exit 0")


def _broken_server(patch: pytest.MonkeyPatch, root: Path) -> None:
    _programs(patch, root, "exit 0", "exit 1", "exit 1")


def _unreachable_server(patch: pytest.MonkeyPatch, root: Path) -> None:
    _broken_server(patch, root)
    (root / "initdb").chmod(0o644)


def _root_alone(patch: pytest.MonkeyPatch, root: Path) -> None:
    _programs(patch, root, "exit 0", "exec /bin/sleep 60", "exit 0")
    patch.setattr(database.os, "geteuid", lambda: 0)
    patch.setattr(database, "USERS", ())


@pytest.mark.parametrize(
    ("missing", "reason"),
    [
        (_hidden_uv, "uv, setuptools or /proc is not here"),
        (_no_extra, "the optional extra sign-in is not installed"),
        (_no_server, "PostgreSQL is not installed here"),
        (_no_cluster, "PostgreSQL did not start"),
        (_broken_server, "PostgreSQL did not start"),
        (_unreachable_server, "PostgreSQL did not start"),
        (_root_alone, "PostgreSQL did not start"),
    ],
)
def test_a_missing_tool_is_a_reason_and_no_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: Callable[..., None], reason: str
) -> None:
    with tempfile.TemporaryDirectory() as place:  # where the user of the server may look
        Path(place).chmod(0o755)
        missing(monkeypatch, Path(place))
        evidence, declared = _run(tmp_path)
    assert evidence["stopped"]["reason"] == reason
    result = _status(evidence, declared)
    assert result.status == "unqualified"
    assert len(result.reasons) == 1 and reason in result.reasons[0]


def test_a_declaration_below_the_floor_fails_without_a_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(database.DIRECTORY_VARIABLE, str(tmp_path))
    evidence, declared = _run(tmp_path, sign_ins=[golden.entry(algorithms=["RS256", "none"])])
    assert _status(evidence, declared).status == "failed"


@pytest.mark.parametrize(
    ("sign_ins", "port", "reason"),
    [
        ([], run_probe.NO_PORT, "no port is a sign-in"),
        ([{"port_ref": PORT, "realized_by": "product_source"}], PORT, "realized by product_source"),
    ],
)
def test_a_sign_in_nothing_readable_is_said_about_is_open(
    tmp_path: Path, sign_ins: list[Doc], port: str, reason: str
) -> None:
    ((named, result),) = run_probe.judge(*_run(tmp_path, sign_ins=sign_ins)).items()
    assert (named, result.status) == (port, "unqualified")
    assert reason in result.reasons[0]


# ── the plan ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"environment": {"OTHER": "x"}}, r"gives \['OTHER'\], which the entrypoint does not"),
        ({"environment": {"TOKEN_ISSUER": "x"}}, r"gives \['TOKEN_ISSUER'\], which the run sets"),
        ({"store_documents": {PORT: "nowhere.yaml"}}, "that is not there"),
        ({"store_documents": {PORT: "sign-in-plan.json"}}, "is not the one the closure binds"),
        ({"store_documents": {"another": "store.yaml"}}, "is not the one the closure binds"),
        ({"more": 1}, r"the plan is not valid at \$ "),
    ],
)
def test_a_plan_that_does_not_fit_the_closure_is_refused(
    tmp_path: Path, changes: Doc, message: str
) -> None:
    path = golden.service(tmp_path)
    with pytest.raises(ProbeRefused, match=message):
        run_probe.probe(path, golden.plan(tmp_path, **changes))


def test_without_its_store_document_a_port_is_open(tmp_path: Path) -> None:
    path = golden.service(tmp_path)
    evidence, declared = run_probe.probe(path, golden.plan(tmp_path, store_documents={}))
    assert evidence["ports"][0]["stopped"]["reason"] == "its store document is not given"
    assert _status(evidence, declared).status == "unqualified"


# ── the records ──────────────────────────────────────────────────────────────

ALSO = {"tenant": {"key": ["name"], "columns": {"name": {"sort": "string"}}}}


def _port() -> SignIn:
    found = declaration.read({"sign_in_ports": [golden.entry()]})[PORT]
    assert isinstance(found, SignIn)
    return found


def _document(change: Callable[[Doc], None] = lambda _: None) -> Doc:
    document = copy.deepcopy(golden.DOCUMENT)
    change(document)
    return document


ARGUMENTS = {"tenant": "probe", "session": "probe", "role": "reader"}
OPERATION = records.Operation((), ARGUMENTS, ("known", "stranger"))


def _statements(change: Callable[[Doc], None] = lambda _: None) -> list[str]:
    found = records.lookups(_port(), _document(change), OPERATION)
    return [lookup.statement("o'neil", False) for lookup in found]


def test_a_record_names_its_caller_and_says_whether_it_is_in_force() -> None:
    assert _statements() == [
        'INSERT INTO "synthetic"."caller" ("scope", "subject", "note", "changes", "active")'
        " VALUES ('probe', 'o''neil', 'probe', 1, false);"
    ]


def _who(document: Doc) -> Doc:
    return document["operations"]["who"]


def _further_row(**row: Any) -> Callable[[Doc], None]:
    def change(document: Doc) -> None:
        document["records"] |= copy.deepcopy(ALSO)
        _who(document)["rows"]["tenant"] = row

    return change


def test_a_further_row_the_operation_needs_is_written_too() -> None:
    (_, other) = _statements(_further_row(by={"name": {"parameter": "role"}}))
    assert other == (
        """INSERT INTO "synthetic"."tenant" ("scope", "name") VALUES ('probe', 'reader');"""
    )
    (_, other) = _statements(_further_row(by={"name": {"const": "fixed"}}))
    assert "'fixed'" in other
    assert len(_statements(_further_row(by={"name": {"clock": "now"}}, optional=True))) == 1


def _subject_by(raw: Any) -> Callable[[Doc], None]:
    def change(document: Doc) -> None:
        _who(document)["rows"]["caller"].update(by={"subject": raw})

    return change


def _verdict_from(raw: Any) -> Callable[[Doc], None]:
    def change(document: Doc) -> None:
        _who(document)["fields"].update(active=raw)

    return change


def _enum_column(document: Doc) -> None:
    document["records"]["caller"]["columns"]["kind"] = {"sort": "area"}


def _no_credential(document: Doc) -> None:
    del _who(document)["credential"]


PLAIN = "a row of its store is not one of the plain form"
NO_COLUMN = "its verdict is no column of the record of a caller"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_subject_by({"claim": "client_id"}), "it looks a caller up under another claim"),
        (_subject_by({"parameter": "session"}), PLAIN),
        (_subject_by({"make": {}}), PLAIN),
        (_subject_by({"parameter": "role"}), NO_COLUMN),
        (_verdict_from({"const": True}), NO_COLUMN),
        (_verdict_from({"record": ["caller", "active"], "otherwise": {"const": True}}), NO_COLUMN),
        (_further_row(by={"name": {"parameter": "role"}}, shared=True), PLAIN),
        (_further_row(by={"name": {"parameter": "nobody"}}), PLAIN),
        (_enum_column, "a column needs a value the probe does not know"),
        (_no_credential, "its store reads no token from the credential"),
    ],
)
def test_a_store_that_is_not_of_the_plain_form_is_open(
    change: Callable[[Doc], None], reason: str
) -> None:
    with pytest.raises(Stopped) as stopped:
        _statements(change)
    assert stopped.value.record["reason"] == reason


def _as_it_is(_: Doc) -> None:
    return None


def _no_store(made: Doc) -> None:
    del made["port_realizations"]


def _provider(made: Doc) -> None:
    made["port_realizations"][0]["provider_binding_ref"] = "l9.binding/provider/mongodb@1"


@pytest.mark.parametrize(
    ("compiled", "document", "reason"),
    [
        (_provider, None, "the probe starts no server of its provider"),
        (_no_store, None, "the package manifest lists no one store for it"),
        (_as_it_is, {"records": 7}, "its store reads no token from the credential"),
        (
            _as_it_is,
            {**golden.DOCUMENT, "records": {}},
            "its store document cannot be read",
        ),
    ],
)
def test_a_store_the_probe_cannot_fill_is_open(
    tmp_path: Path, compiled: Callable[[Doc], None], document: Doc | None, reason: str
) -> None:
    path = golden.service(tmp_path, compiled=compiled, document=document)
    given = {} if "port_realizations" not in _manifest(path) else {PORT: "store.yaml"}
    evidence, declared = run_probe.probe(path, golden.plan(tmp_path, store_documents=given))
    assert evidence["ports"][0]["stopped"]["reason"] == reason
    assert _status(evidence, declared).status == "unqualified"


def _manifest(path: Path) -> str:
    return (path.parent / "package/evidence/artifact-manifest.yaml").read_text()


def test_an_operation_no_contract_states_is_open(tmp_path: Path) -> None:
    sign_in = {**golden.entry(), "operation": "another"}
    evidence, _ = _run(tmp_path, sign_ins=[sign_in])
    assert evidence["ports"][0]["stopped"]["reason"] == "no bound contract states its operation"


# ── what follows from the evidence ───────────────────────────────────────────


def _changed(evidence: Doc, *path: Any, to: Any) -> Doc:
    changed = copy.deepcopy(evidence)
    at = changed
    for key in path[:-1]:
        at = at[key]
    at[path[-1]] = to
    return changed


FIRST = ("ports", 0, "starts", 0)


@pytest.mark.parametrize(
    ("path", "to", "status", "reason"),
    [
        (("installation", "as_bound"), False, "unqualified", "not exactly what is bound"),
        ((*FIRST, "refused", "connection"), 2, "unqualified", "does not give it (connection)"),
        ((*FIRST, "outcome"), "ended", "unqualified", "before it had answered"),
        ((*FIRST, "answers", "no end"), "true", "failed", "it let in: no end"),
        ((*FIRST, "answers"), {}, "error", "no answer is recorded"),
        (("ports", 0, "starts"), [], "unqualified", "nothing says why"),
        (("ports", 0, "starts", 1, "issuer_answered", "keys"), 1, "error", "it was stopped"),
    ],
)
def test_one_fact_changes_the_status(
    honest: tuple[Doc, Declared, list[str]], path: Any, to: Any, status: str, reason: str
) -> None:
    evidence, declared, _ = honest
    result = _status(_changed(evidence, *path, to=to), declared)
    assert result.status == status
    assert reason in "\n".join(result.reasons)


def test_an_open_point_does_not_hide_a_failure(honest: tuple[Doc, Declared, list[str]]) -> None:
    evidence, declared, _ = honest
    changed = _changed(evidence, *FIRST, "answers", "no end", to="true")
    changed["installation"]["as_bound"] = False
    assert _status(changed, declared).status == "failed"


def test_evidence_about_another_closure_is_refused(
    honest: tuple[Doc, Declared, list[str]],
) -> None:
    evidence, declared, _ = honest
    another = _changed(evidence, "subject", "lock_digest", to=f"sha256:{'0' * 64}")
    with pytest.raises(rules.EvidenceOfAnother):
        run_probe.judge(another, declared)


def test_every_reason_is_one_of_the_closed_list() -> None:
    """Of this package and of the installation it takes from the service run."""
    schema = json.loads(resource_path(f"schemas/{EVIDENCE}").read_bytes())
    listed = set(schema["$defs"]["stopped"]["properties"]["reason"]["enum"])
    said = {"the package holds no uv.lock"}
    for path in (*run_probe.SIGN_IN_DIR.glob("*.py"), run_probe.SERVICE_DIR / "run_probe.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            named = isinstance(node, ast.Call) and getattr(node.func, "id", None)
            if named in ("Stopped", "InstallFailed"):
                assert isinstance(node, ast.Call)
                if isinstance(node.args[1], ast.Constant):
                    said.add(str(node.args[1].value))
    assert said - listed == {"the locked distributions hold no server the run can start"}
    assert listed <= said


# ── inside the service ───────────────────────────────────────────────────────


class Ports:
    """What an operation may hand back, each as its own."""

    async def who(self, *, tenant: str, session: str) -> Any:
        answers: dict[str, Any] = {
            "good": ("known", {"active": True}),
            "closed": ("known", {"active": False}),
            "one": ("known", {"active": 1}),
            "other": ("stranger", {"active": True}),
            "unavailable": ("nobody_answered", {}),
            "invented": ("made_up", {"active": True}),
            "list": ["known", {"active": True}],
            "bare": True,
        }
        return answers[session]


@pytest.mark.parametrize(
    ("session", "word"),
    [
        ("good", "true"),
        ("closed", "not_true"),
        ("one", "not_true"),
        ("other", "not_true"),
        ("unavailable", "no_answer"),
        ("invented", "no_answer"),
        ("list", "no_answer"),
        ("bare", "no_answer"),
        ("raises", "no_answer"),
    ],
)
def test_an_answer_is_read_as_the_behavior_reads_it(session: str, word: str) -> None:
    import asyncio

    asked = {"returned": ["known", "stranger"], "outcome": "known", "field": "active"}
    given = {"tenant": "probe", "session": session}
    assert asyncio.run(asker.answer(Ports().who, given, asked)) == word


def test_only_a_port_the_run_names_is_reached_further(tmp_path: Path) -> None:
    """Without one the launcher reaches what it always did: the port of the service itself."""
    script = (
        "import os, sys\n"
        f"sys.path.insert(0, {str(service_run.SERVICE_DIR)!r})\n"
        "import launcher\n"
        "further = tuple(int(p) for p in sys.argv[2:])\n"
        "record = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_APPEND)\n"
        "launcher.guard(record, 1, further) if further else launcher.guard(record, 1)\n"
        "import socket\n"
        "here = [('127.0.0.1', 1), ('127.0.0.1', 2), ('localhost', 3)]\n"
        "for host, port in (*here, ('192.0.2.7', 2)):\n"
        "    try:\n"
        "        socket.socket().connect((host, port))\n"
        "    except OSError as exc:\n"
        "        os.write(record, f'{port} {exc.errno}\\n'.encode())\n"
    )

    def told(*further: int) -> list[str]:
        record = tmp_path / f"record-{len(further)}"
        command = [sys.executable, "-c", script, str(record), *map(str, further)]
        subprocess.run(command, check=True, timeout=30)
        return record.read_text().splitlines()

    nobody = f"{os.strerror(111) and 111}"
    refused = ["connection", "{} None"]
    alone = [f"1 {nobody}", *(r.format(p) for p in (2, 3, 2) for r in refused)]
    assert told() == alone
    named = [f"{p} {nobody}" for p in (1, 2, 3)]
    assert told(2, 3) == [*named, *(r.format(2) for r in refused)]


def test_the_probe_reads_the_store_and_never_imports_it(tmp_path: Path) -> None:
    """The tables come from a constant, and the document from the bytes the closure binds."""
    from l9_conformance.service.declared import load

    declared = load(golden.service(tmp_path))
    (store,) = records.realized(declared)
    assert (store.schema(declared) or "").startswith('CREATE SCHEMA "synthetic";')
    assert store.edited(declared) == ()
    assert STORE_PATH in store.files and STORE not in sys.modules
