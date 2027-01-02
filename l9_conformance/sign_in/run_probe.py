"""Ask the generated sign-in of a closure's service, and write what it answered (ADR-007).

    python -m l9_conformance.sign_in.run_probe <closure.json> <plan.json> <evidence.json>

The closure is verified and the service installed as the service run does it. The probe starts an
empty PostgreSQL and an issuer of its own, on this machine only. It then starts the composition of
the generated entrypoint three times and calls the operation of the sign-in port in it with every
question of :mod:`credentials`: with the issuer running, with the issuer stopped and no key read
before, and with an issuer whose metadata names another one.

The evidence holds no verdict, and no token, address, password or caller. The status of each port
follows from the evidence and the closure (:func:`judge`), and the command prints it after the
evidence file's sha256. What is missing on this machine is a reason in the evidence, and leaves the
proof open.

It runs the service's code, so run it where that code may run. It needs what the service run needs,
the optional extra ``sign-in`` and the programs of a PostgreSQL server.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, cast

import yaml

from l9_conformance import closure, node_artifact
from l9_conformance.composed.composition import CompositionRefused
from l9_conformance.digests import file_set_digest, sha256_file
from l9_conformance.service import coherence as service_coherence
from l9_conformance.service import rules
from l9_conformance.service.declared import Declared, NotAService, load
from l9_conformance.service.run_probe import (
    INTERRUPTION,
    SERVICE_DIR,
    InstallFailed,
    ProbeRefused,
    Runner,
    Stopped,
    install,
    require_tools,
    toolchain,
    validate,
)
from l9_conformance.sign_in import asker, coherence, database, declaration, records
from l9_conformance.sign_in.credentials import questions
from l9_conformance.sign_in.declaration import NotDecidable, SignIn
from l9_conformance.sign_in.result import ANSWERS, Asked, Result, Seen, derive, worst

if TYPE_CHECKING:
    from l9_conformance.sign_in.forge import Forge

PRODUCER_ID: Final = "l9-conformance/sign-in-probe@1"
EVIDENCE_SCHEMA: Final = "l9-conformance/sign-in-evidence@1"
SCHEMA: Final = "sign-in-evidence-1.schema.json"
SIGN_IN_DIR: Final = Path(__file__).resolve().parent
ASKER: Final = SIGN_IN_DIR / "asker.py"
ASK_SECONDS: Final = 300.0
RUNS, STOPPED, NAMED_WRONGLY = "issuer_runs", "issuer_stopped", "issuer_named_wrongly"
STARTS: Final = (RUNS, STOPPED, NAMED_WRONGLY)
NO_PORT: Final = "<no port>"  # when the manifest names none that can be read
# Why a start of the service gave no answers, as the reasons of a port say it.
WHY: Final[Mapping[str, str]] = {
    "ended": "the service ended before it had answered",
    "ended_by_signal": "a signal ended the service",
    "too_slow": "the service did not answer in the time the run waits",
    "not_started": "the service did not complete its start",
    "no_port": "the composed service shows no such port",
}

Doc = dict[str, Any]


@dataclass(frozen=True)
class Plan:
    synthetic: bool
    environment: Mapping[str, str]
    documents: Mapping[str, Mapping[str, Any]]  # port_ref -> its store document

    @staticmethod
    def read(path: Path, declared: Declared, given_by_the_run: set[str]) -> Plan:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProbeRefused(f"the plan cannot be read: {type(exc).__name__}") from exc
        validate(document, "sign-in-plan-1.schema.json", "the plan")
        environment = cast(dict[str, str], document["environment"])
        if extra := sorted(set(environment) - set(declared.required_environment)):
            raise ProbeRefused(f"the plan gives {extra}, which the entrypoint does not require")
        if own := sorted(set(environment) & given_by_the_run):
            raise ProbeRefused(f"the plan gives {own}, which the run sets itself")
        bound = {r.port_ref: r.document_digest for r in records.realized(declared)}
        documents: dict[str, Mapping[str, Any]] = {}
        for ref, name in cast(dict[str, str], document["store_documents"]).items():
            place = path.parent / name
            if not place.is_file():
                raise ProbeRefused(f"the plan names a store document for {ref} that is not there")
            if sha256_file(place) != bound.get(ref):
                raise ProbeRefused(f"the store document for {ref} is not the one the closure binds")
            documents[ref] = cast(Mapping[str, Any], yaml.safe_load(place.read_bytes()))
        return Plan(document["synthetic"], environment, documents)


def sign_ins(declared: Declared) -> dict[str, SignIn | NotDecidable]:
    return declaration.read(records.emission(declared))


def readable(declared: Declared) -> list[SignIn]:
    try:
        return [p for p in sign_ins(declared).values() if isinstance(p, SignIn)]
    except NotDecidable:
        return []


# ── one start of the service ─────────────────────────────────────────────────


@dataclass(frozen=True)
class Prepared:
    """Everything a start needs that is the same in all three."""

    runner: Runner
    environment: Mapping[str, str]
    database_port: int
    ports: tuple[SignIn, ...]


@dataclass(frozen=True)
class Question:
    """One sign-in port that can be asked, and the records its callers need."""

    port: SignIn
    operation: records.Operation
    lookups: tuple[records.Lookup, ...]

    def statements(self, forge: Forge) -> list[str]:
        """One record for the caller and one that is not in force. None for the third."""
        return [
            lookup.statement(caller, in_force)
            for caller, in_force in ((forge.caller, True), (forge.ended, False))
            for lookup in self.lookups
        ]


def start(which: str, question: Question, forge: Forge, prepared: Prepared) -> Doc:
    """One start of the service with an issuer of its own, and every question."""
    from l9_conformance.sign_in.issuer import Issuer

    port, operation = question.port, question.operation
    place = Path(tempfile.mkdtemp(prefix=f"{which}-", dir=prepared.runner.work))
    with Issuer(place) as issuer:
        forge = dataclasses.replace(forge, issuer=issuer.address, began=int(time.time()))
        issuer.publish(forge, names_another=which == NAMED_WRONGLY)
        if which == STOPPED:
            issuer.stop()
        environment = {**prepared.environment, "SSL_CERT_FILE": str(issuer.trusted)}
        for each in prepared.ports:
            environment[each.environment["issuer"]] = issuer.address
            environment[each.environment["audience"]] = forge.audience
        asked: Doc = {
            "port_ref": port.port_ref,
            "operation": port.operation,
            "parameter": port.credential_parameter,
            "arguments": operation.arguments,
            "returned": operation.returned,
            "outcome": port.outcome,
            "field": port.field,
            "credentials": {q.name: q.make(forge) for q in questions(port)},
        }
        script = place / ASKER.name
        shutil.copyfile(ASKER, script)
        (place / asker.QUESTIONS).write_text(json.dumps(asked), encoding="utf-8")
        further = (issuer.port, prepared.database_port)
        runner = dataclasses.replace(prepared.runner, further=further)
        with runner.process("script", environment, str(script)) as process:
            try:
                process.child.wait(ASK_SECONDS)
                ended = process.ended()
            except subprocess.TimeoutExpired:
                ended = {"outcome": "too_slow", "exception": None, "refused": process.refused()}
        found = _written(place / asker.ANSWERS, asked["credentials"])
        return {
            "start": which,
            "outcome": found["outcome"] if found else ended["outcome"],
            "exception": ended["exception"],
            "refused": ended["refused"],
            "issuer_answered": {name: issuer.answered[name] for name in ("metadata", "keys")},
            "answers": found["answers"] if found else None,
        }


def _written(path: Path, asked: Mapping[str, Any]) -> Doc | None:
    """What the asker wrote, or None for any other text: the service could write there as well."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        outcome, answers = found["outcome"], found["answers"]
        if outcome == "answered":
            whole = set(answers) == set(asked) and set(answers.values()) <= ANSWERS
            return {"outcome": outcome, "answers": answers} if whole else None
        return {"outcome": outcome, "answers": None} if outcome in WHY else None
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        return None


# ── the run ──────────────────────────────────────────────────────────────────


def _forge(port: SignIn) -> Forge:
    """The callers and the audience are made for the run: no service can know them."""
    from l9_conformance.sign_in.forge import Forge

    audience = f"https://{secrets.token_hex(8)}.invalid"
    return dataclasses.replace(
        Forge.for_port(port, "https://localhost:1/", audience),
        caller=f"caller-{secrets.token_hex(8)}",
        unknown=f"caller-{secrets.token_hex(8)}",
        ended=f"caller-{secrets.token_hex(8)}",
    )


def _tools() -> str:
    """What the run needs beside a database. Said as a reason, and never against the service."""
    try:
        uv = require_tools()
    except ProbeRefused as exc:
        print(f"tools: {exc}", file=sys.stderr)
        raise Stopped("tools", "uv, setuptools or /proc is not here") from exc
    try:
        import l9_conformance.sign_in.issuer  # noqa: F401  # pyright: ignore[reportUnusedImport]
    except ModuleNotFoundError as exc:
        raise Stopped("tools", "the optional extra sign-in is not installed") from exc
    return uv


def _server(name: str, version: str) -> Doc:
    return {"name": name, "version": version, "started_by": "the_probe"}


def _about(port: SignIn, declared: Declared) -> Doc:
    """What the proof of this port is about, by digest."""
    found: Doc = {
        "port_ref": port.port_ref,
        "operation": port.operation,
        "behavior_contract_digests": [],
        "store_document_digest": None,
        "adapter_files": [],
        "valid_credential_stated_by": declaration.SOURCE,
        "stopped": None,
        "starts": [],
    }
    for store in records.realized(declared):
        if store.port_ref == port.port_ref:
            found["store_document_digest"] = store.document_digest
            found["adapter_files"] = store.held(declared)
    return found


def observe(declared: Declared, plan: Plan) -> Doc:
    """What was seen. ``stopped`` says why a run, or the proof of one port, could not go on."""
    ports = readable(declared)
    about = {p.port_ref: _about(p, declared) for p in ports}
    seen: Doc = {
        "stopped": None,
        "toolchain": {"python": ".".join(str(v) for v in sys.version_info[:3])},
        "installation": None,
        "servers": [],
        "ports": list(about.values()),
    }
    asked: list[Question] = []
    for port in ports:
        try:
            store = records.store_of(port, declared)
            operation = records.operation_of(port, declared)
            about[port.port_ref]["behavior_contract_digests"] = list(operation.contracts)
            if port.port_ref not in plan.documents:
                raise Stopped("plan", "its store document is not given", port.port_ref)
            document = plan.documents[store.port_ref]
            asked.append(Question(port, operation, records.lookups(port, document, operation)))
        except Stopped as exc:
            about[port.port_ref]["stopped"] = exc.record
        except (LookupError, TypeError, ValueError, AttributeError):
            unread = Stopped("records", "its store document cannot be read", port.port_ref)
            about[port.port_ref]["stopped"] = unread.record
    if not asked:
        return seen
    try:
        _run(seen, asked, ports, declared, plan)
    except (Stopped, InstallFailed) as exc:
        seen["stopped"] = exc.record
    return seen


def _run(
    seen: Doc, asked: list[Question], ports: list[SignIn], declared: Declared, plan: Plan
) -> None:
    uv = _tools()
    seen["toolchain"] = {**toolchain(uv), "cryptography": metadata.version("cryptography")}
    with (
        tempfile.TemporaryDirectory(prefix="l9-sign-in-") as raw,
        database.started() as server,
    ):
        seen["servers"] = [
            _server(name, version)
            for name, version in zip(
                coherence.SERVERS,
                (server.version, metadata.version("l9-conformance")),
                strict=True,
            )
        ]
        environment = {**plan.environment}
        for port in ports:
            environment |= dict.fromkeys(port.environment.values(), "another one in each start")
        environment |= {p.environment["database"]: server.address() for p in ports}
        work = Path(raw).resolve()
        python, installed = install(declared, environment, uv, work)
        seen["installation"] = _installation(installed, declared)
        for store in records.realized(declared):
            if store.provider == records.POSTGRESQL and not server.holds(store.schema(declared)):
                raise Stopped("database", "it did not take the tables of a store", store.port_ref)
        runner = Runner(python, work, str(declared.entrypoint))
        prepared = Prepared(runner, environment, server.port, tuple(ports))
        for question in asked:
            about = next(p for p in seen["ports"] if p["port_ref"] == question.port.port_ref)
            forge = _forge(question.port)
            if not server.records(question.statements(forge)):
                about["stopped"] = Stopped(
                    "database", "it did not take the record of a caller", question.port.port_ref
                ).record
                continue
            about["starts"] = [start(which, question, forge, prepared) for which in STARTS]


def _installation(installed: Doc, declared: Declared) -> Doc:
    found = rules.Findings()
    rules.as_bound(installed, declared, found)
    return {
        "as_bound": not (found.wrong or service_coherence.installed(installed, declared)),
        "distributions": installed["distributions"],
        "native_files": installed["native_files"],
    }


# ── the document, and what follows from it ───────────────────────────────────


def code_digest() -> str:
    """This package, and the service run it is built on."""
    files = [(d, p) for d in (SIGN_IN_DIR, SERVICE_DIR) for p in sorted(d.glob("*.py"))]
    return file_set_digest(
        [{"path": f"{d.name}/{p.name}", "sha256": sha256_file(p)} for d, p in files]
    )


def probe(closure_path: Path, plan_path: Path) -> tuple[Doc, Declared]:
    declared = load(closure_path)
    ours = {name for p in readable(declared) for name in p.environment.values()}
    plan = Plan.read(plan_path, declared, ours)
    document: Doc = {
        "schema": EVIDENCE_SCHEMA,
        "synthetic": plan.synthetic,
        "subject": rules.subject(declared),
        "producer": {"id": PRODUCER_ID, "code_digest": code_digest()},
        **observe(declared, plan),
    }
    validate(document, SCHEMA, "the evidence")
    return document, declared


def judge(evidence: Mapping[str, Any], declared: Declared) -> dict[str, Result]:
    """The status of the proof of each sign-in port, derived again from the evidence. Only evidence
    about another closure is refused."""
    if evidence.get("subject") != rules.subject(declared):
        raise rules.EvidenceOfAnother("the evidence names another subject than the closure")
    try:
        ports = sign_ins(declared)
    except NotDecidable as exc:
        return {NO_PORT: Result("unqualified", (str(exc),))}
    return {
        ref: Result("unqualified", (str(port),))
        if isinstance(port, NotDecidable)
        else _status(port, evidence, declared)
        for ref, port in ports.items()
    }


def _status(port: SignIn, evidence: Mapping[str, Any], declared: Declared) -> Result:
    """A port and a start that are recorded twice are read twice."""
    if problem := service_coherence.form(evidence, SCHEMA):
        return _unseen(port, f"the evidence is not of its form at {problem[0]}")
    strangers = {p["port_ref"] for p in evidence["ports"]} - {
        p.port_ref for p in readable(declared)
    }
    found: list[Result] = []
    for entry in (p for p in evidence["ports"] if p["port_ref"] == port.port_ref):
        denied = coherence.denied(evidence, entry, port, declared)
        denied += [f"{ref} is no sign-in the closure lets be asked" for ref in sorted(strangers)]
        found += [
            _one(port, evidence, {**entry, "starts": starts}, declared, denied)
            for starts in _readings(entry["starts"])
        ]
    return worst(found) if found else _unseen(port, "the evidence says nothing about this port")


def _unseen(port: SignIn, why: str) -> Result:
    return derive(port, Seen(None, None, None, stopped=why))


def _readings(starts: list[Doc]) -> list[list[Doc]]:
    """The starts with each at most once, in as many ways that every record is read."""
    by_name = {which: [s for s in starts if s["start"] == which] for which in STARTS}
    most = max(1, *(len(same) for same in by_name.values()))
    return [[same[min(i, len(same) - 1)] for same in by_name.values() if same] for i in range(most)]


def _one(
    port: SignIn, evidence: Mapping[str, Any], seen: Doc, declared: Declared, denied: list[str]
) -> Result:
    starts = {s["start"]: s for s in seen["starts"]}
    asked = {
        which: Asked(
            s["answers"] or {}, s["issuer_answered"]["metadata"], s["issuer_answered"]["keys"]
        )
        for which, s in starts.items()
        if s["outcome"] == "answered" or s["answers"] is not None
    }
    stopped = evidence["stopped"] or seen["stopped"]
    silent = [f"{w} ({WHY[s['outcome']]})" for w, s in starts.items() if w not in asked]
    why = rules.why(stopped) if stopped else "; ".join(silent) or None
    open_ = [
        f"in the start {which}, the service asked for what the run does not give it"
        f" ({', '.join(n for n, count in s['refused'].items() if count)})"
        for which, s in starts.items()
        if any(s["refused"].values())
    ]
    open_ += [
        f"the start {which} has answers, and {WHY[s['outcome']]}"
        for which, s in starts.items()
        if which in asked and s["outcome"] != "answered"
    ]
    if evidence["installation"] and not evidence["installation"]["as_bound"]:
        open_.append("what was installed is not exactly what is bound and locked")
    for store in records.realized(declared):
        if store.port_ref == port.port_ref and (edited := store.edited(declared)):
            open_.append(f"these are not the files the compiler wrote: {', '.join(edited)}")
    open_ += coherence.missing(evidence, seen, port, declared)
    starts_seen = (asked.get(which) for which in STARTS)
    return derive(port, Seen(*starts_seen, stopped=why, denied=tuple(denied), missing=tuple(open_)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask the sign-in of a v3 closure's service.")
    parser.add_argument("closure", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args(argv)
    try:
        with INTERRUPTION.heard():
            document, declared = probe(args.closure, args.plan)
    except (
        closure.ClosureRefused,
        node_artifact.ArtifactRefused,
        CompositionRefused,
        NotAService,
        ProbeRefused,
    ) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    args.evidence.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(sha256_file(args.evidence))
    if document["synthetic"]:
        print("synthetic service: this is no evidence about a product")
    for port, result in judge(document, declared).items():
        print(f"{port}: {result.status}" + "".join(f"\n  {r}" for r in result.reasons))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
