"""Receipt @6 and the gate of a service (ADR-008): a draft, not in effect.

One service is really run once for the whole module: its cases, the service run, and the receipt of
the core it consumes. Each test then changes one thing in the sealed receipt. :func:`_again` derives
every status again, as an honest run over other evidence would. :func:`_forged` derives the gate and
the digests only, as somebody would who wants another status than the evidence gives.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import composed_ports_golden as with_ports
import pytest
import service_law_trace as law
import service_receipt_golden as six
import service_run_golden as base
import sign_in_run_golden as signed
import site_golden
import test_composed_closure as composed
import test_service_runtime_profile as profile
import yaml
from test_sign_in_run import postgresql

from l9_conformance import receipt as receipts
from l9_conformance.composed import authority, ports
from l9_conformance.digests import file_set_digest, sha256_bytes, sha256_canonical, sha256_file
from l9_conformance.qualifiers import static_inspection
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput
from l9_conformance.receipt import ReceiptInvalid, verify_receipt
from l9_conformance.runner import (
    ClosureRunRequest,
    RunnerRefusal,
    ServiceEvidence,
    run_closure,
)
from l9_conformance.service import run_probe
from l9_conformance.service.declared import Declared
from l9_conformance.service_receipt import code_digest, evidence, facts, pins
from l9_conformance.service_receipt import receipt as service
from l9_conformance.service_receipt import run as running
from l9_conformance.service_receipt import settle as settling
from l9_conformance.sign_in import run_probe as sign_in_probe

__all__ = ["postgresql"]

Doc = dict[str, Any]
Change = Callable[[Doc], None]

V6 = "l9-conformance/conformance-receipt@6"
RUN, SIGNED, CALLS = evidence.SERVICE_RUN, evidence.SIGN_IN, evidence.PORT_CALLS
READ_ONLY = f"port {six.SIGN_IN}: the proof of a provider that is only read is not defined yet"
GRADE = "evidence grade is candidate_authority_rehearsal, not canonical"
NO_LEDGER = [
    f"profile {ref} is in the ledger of no recorded Foundation release"
    for ref in (law.PROFILE_ID, law.RUNTIME_PROFILE_ID)
]


@dataclass(frozen=True)
class World:
    """What the module runs once."""

    path: Path
    index: Path
    core: Path
    digests: dict[str, str]  # profile -> digest
    documents: dict[str, Doc]
    bound: ServiceEvidence
    declared: Declared
    receipt: Doc


def _patched(patch: pytest.MonkeyPatch, index: Path, admitted: dict[str, str]) -> None:
    """The newest recorded release, holding exactly these profiles in its ledger."""
    release = next(r for r in RELEASES.values() if r.version == "v3.67.1")
    release = dataclasses.replace(release, conformance_profiles=admitted)
    patch.setattr(golden, "RELEASE", release)
    patch.setattr(golden, "REVISION", release.coordinate)
    patch.setattr(authority, "releases", lambda: {release.coordinate: release})
    _holds(patch, index)


def _holds(patch: pytest.MonkeyPatch, index: Path) -> None:
    """As if this repository had published this catalog last, and the package held it."""
    patch.setattr(authority, "catalog_index", lambda: index)
    patch.setattr(pins, "PUBLISHED", (*pins.PUBLISHED, sha256_file(index)))


RELEASES = dict(authority.releases())
REALLY_PUBLISHED = pins.PUBLISHED


def _put(path: Path, document: Any) -> EvidenceInput:
    path.write_bytes(document if isinstance(document, bytes) else json.dumps(document).encode())
    return EvidenceInput(path, sha256_file(path))


def _run(world: World, **changes: Any) -> Doc:
    request: Doc = {
        "closure_path": world.path,
        "product_root": world.path.parent,
        "catalog_index": world.index,
        "consumed_receipts": (world.core,),
        "service_evidence": world.bound,
        **changes,
    }
    return run_closure(ClosureRunRequest(**request))


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> World:
    root = tmp_path_factory.mktemp("service-receipt")
    with pytest.MonkeyPatch.context() as patch:
        index, digests = six.catalog(root)
        _patched(patch, index, {golden.PROFILE: digests[golden.PROFILE]})
        made = golden.core(root / "core-closure", golden.Spec(profile=True))
        core = run_closure(
            ClosureRunRequest(
                made,
                made.parent,
                catalog_index=index,
                qualify=True,
                runtime_evidence=composed._evidence(made),  # pyright: ignore[reportPrivateUsage]
            )
        )
        path = six.service(root / "service")
        ran, declared = run_probe.probe(path, base.plan(root))
        documents = {RUN: ran, SIGNED: six.sign_in_evidence(declared)}
        bound = ServiceEvidence(*(_put(root / f"{r}.json", d) for r, d in documents.items()))
        _put(root / "core.json", core)
        world = World(path, index, root / "core.json", digests, documents, bound, declared, {})
        return dataclasses.replace(world, receipt=_run(world))


@pytest.fixture(autouse=True)
def patched(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    _patched(monkeypatch, world.index, {golden.PROFILE: world.digests[golden.PROFILE]})


def _body(receipt: Doc, change: Change) -> Doc:
    body = copy.deepcopy(receipt)
    del body["receipt_identity"], body["receipt_digest"]
    change(body)
    return body


def _again(receipt: Doc, change: Change) -> Doc:
    body = _body(receipt, change)
    outcome = body["observation_or_outcome"]
    static = [q for q in outcome["qualifications"] if q["verification_class"] != service.EXTERNAL]
    found = service.derived(body)
    outcome |= {**found, "qualifications": [*static, *found["qualifications"]]}
    outcome["birth_gate"] = service.birth_gate(body)
    return receipts.finalize(body)


def _forged(receipt: Doc, change: Change) -> None:
    body = _body(receipt, change)
    body["observation_or_outcome"]["birth_gate"] = service.birth_gate(body)
    receipts.finalize(body)


def _gate(receipt: Doc) -> Doc:
    return receipt["observation_or_outcome"]["birth_gate"]


def _document(role: str, change: Change) -> Change:
    """Another evidence document of this role, bound as it is then."""

    def put(body: Doc) -> None:
        held = body["governing_coordinates"]["evidence"][role]
        document = json.loads(held["text"])
        change(document)
        held["text"] = json.dumps(document)
        held["digest"] = sha256_bytes(held["text"].encode())

    return put


def _five(receipt: Doc) -> dict[str, str]:
    """R1 to R5 and what became of each."""
    rules = {
        o["law_ref"]: o["rule"] for o in law.load(law.ROOT / law.RUNTIME_PROFILE)["obligations"]
    }
    records = receipt["observation_or_outcome"]["qualifications"]
    return {rules[q["law_ref"]]: q["status"] for q in records if q["law_ref"] in rules}


def _port(receipt: Doc, ref: str = six.SIGN_IN) -> Doc:
    (found,) = [p for p in receipt["observation_or_outcome"]["ports"] if p["port_ref"] == ref]
    return found


def _proof(receipt: Doc, kind: str = "sign_in", ref: str = six.SIGN_IN) -> Doc:
    (found,) = [p for p in _port(receipt, ref)["proofs"] if p["kind"] == kind]
    return found


def _all(status: str) -> dict[str, str]:
    return dict.fromkeys(("R1", "R2", "R3", "R4", "R5"), status)


# ── who gets this receipt ────────────────────────────────────────────────────


def test_a_service_keeps_receipt_4_unless_its_caller_asks(world: World) -> None:
    assert _run(world, service_evidence=None)["schema"] == receipts.SCHEMA_ID_V4
    assert world.receipt["schema"] == V6


def test_only_a_service_can_have_it(world: World, tmp_path: Path) -> None:
    core = golden.core(tmp_path / "core")
    with pytest.raises(RunnerRefusal, match="is a dependency, not a service"):
        _run(world, closure_path=core, consumed_receipts=())
    page = site_golden.build_site(tmp_path / "site")
    with pytest.raises(RunnerRefusal, match="receipt @6"):
        _run(world, closure_path=page, consumed_receipts=())
    with pytest.raises(ReceiptInvalid, match="'service' was expected"):
        _forged(world.receipt, _kind_dependency)


def _kind_dependency(body: Doc) -> None:
    body["exact_subject_ref"]["subject"]["kind"] = "dependency"


# ── what it holds ────────────────────────────────────────────────────────────


def test_it_holds_each_port_with_what_answers_it_and_the_proofs_it_needs(world: World) -> None:
    limits, sign_in = world.receipt["observation_or_outcome"]["ports"]
    package = world.receipt["exact_subject_ref"]["consumed_packages"][0]
    held = world.declared.composition.subject_files
    coordinates = world.receipt["governing_coordinates"]
    nothing: Doc = {"provider_binding_ref": None, "store_document_digest": None}
    assert limits == {
        "port_ref": six.LIMITS,
        "behind": {
            "kind": "consumed_package",
            "product_ref": golden.CORE,
            "package_manifest_digest": package["manifest_digest"],
            **nothing,
        },
        "adapter": {
            "origin": "generated",
            "files": [
                {
                    "path": "l9_syn_service/adapter_1.py",
                    "sha256": sha256_bytes(six.ADAPTER.encode()),
                }
            ],
        },
        "operations": [{"operation": "decide", "class": "read"}],
        "required_proofs": ["consumed_package"],
        "status": "qualified",
        "reasons": [],
        "proofs": [
            {
                "kind": "consumed_package",
                "status": "qualified",
                "reasons": [],
                "evidence": {"role": CALLS, "digest": coordinates["evidence"][CALLS]["digest"]},
                "servers": [],
                "started_by_the_probe": False,
            }
        ],
    }
    path = "l9_syn_service/adapters.py"
    assert sign_in["adapter"] == {
        "origin": "generated",
        "files": [{"path": path, "sha256": held[path]}],
    }
    assert sign_in["behind"]["kind"] == "read_provider"
    assert sign_in["behind"]["provider_binding_ref"] == "l9.binding/provider/postgresql@1"
    assert sign_in["required_proofs"] == ["read_provider", "sign_in"]
    assert [p["status"] for p in sign_in["proofs"]] == ["unqualified", "qualified"]
    proof = sign_in["proofs"][1]
    assert proof["evidence"] == {
        "role": SIGNED,
        "digest": coordinates["evidence"][SIGNED]["digest"],
    }
    assert proof["started_by_the_probe"] is True
    assert [s["name"] for s in proof["servers"]] == list(settling.SERVERS)


def test_it_holds_the_evidence_the_lock_and_the_rule(world: World) -> None:
    coordinates = world.receipt["governing_coordinates"]
    for role, bound in ((RUN, world.bound.service_run), (SIGNED, world.bound.sign_in)):
        assert bound is not None
        assert coordinates["evidence"][role]["text"].encode() == bound.path.read_bytes()
        assert coordinates["evidence"][role]["digest"] == bound.digest
    tree = coordinates["service"]["joined_tree"]
    files = {f["path"]: f["sha256"] for f in tree["files"]}
    assert tree["lock_digest"] == files["uv.lock"] == world.declared.lock_digest
    assert files["src/l9_syn_service/calls.py"] == sha256_bytes(six.CALLS.encode())
    assert not {"evidence/artifact-manifest.yaml", "evidence/compilation-receipt.yaml"} & set(files)
    rule = _gate(world.receipt)["rule"]
    assert rule == {
        "name": service.RULE,
        "digest": sha256_bytes(service.RULES[service.RULE].encode()),
    }
    assert base.SESSION not in json.dumps(world.receipt)


def test_r1_to_r5_are_qualified_from_the_embedded_run_and_no_installation_is_asked(
    world: World,
) -> None:
    assert _five(world.receipt) == _all("qualified")
    assert "runtime_evidence" not in world.receipt["governing_coordinates"]
    assert not [r for r in _gate(world.receipt)["reasons"] if "install" in r]
    with pytest.raises(RunnerRefusal, match="R1 of the service run is that proof"):
        _run(world, runtime_evidence=world.bound.service_run)


def test_the_gate_names_every_reason(world: World) -> None:
    assert _gate(world.receipt)["birth_passable"] is False
    assert _gate(world.receipt)["reasons"] == [GRADE, READ_ONLY, *NO_LEDGER, service.SYNTHETIC]


# ── derived again from the receipt alone ─────────────────────────────────────


def _outcome(*path: str | int, to: Any) -> Change:
    def change(body: Doc) -> None:
        at: Any = body["observation_or_outcome"]
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = to

    return change


def _settled(body: Doc) -> None:
    """The port that lacks a proof, said to have it."""
    (_, port) = body["observation_or_outcome"]["ports"]
    port |= {"status": "qualified", "reasons": []}
    port["proofs"][0] |= {"status": "qualified", "reasons": []}


def _qualified_anyway(body: Doc) -> None:
    """Evidence of a service that was killed, and the records of one that was not."""
    _document(RUN, _killed)(body)
    held = body["governing_coordinates"]["evidence"][RUN]["digest"]
    for record in body["observation_or_outcome"]["qualifications"]:
        if record["verification_class"] == service.EXTERNAL:
            record["evidence"]["input"] |= {"digest": held, "bound_digest": held}
            record["evidence_digest"] = sha256_canonical(record["evidence"])


def _killed(document: Doc) -> None:
    document["observation"]["stop"]["outcome"] = "killed"


def _other_text(role: str) -> Change:
    def change(body: Doc) -> None:
        body["governing_coordinates"]["evidence"][role]["text"] += " "

    return change


def _other_calls(body: Doc) -> None:
    body["governing_coordinates"]["evidence"][CALLS]["cases"][0]["record"] = None


def _unasked_case(body: Doc) -> None:
    held = body["governing_coordinates"]["evidence"][CALLS]
    held["cases"][0]["case_id"] = "another"
    held["digest"] = sha256_canonical(held["cases"])


def _of_another(role: str) -> Change:
    def change(document: Doc) -> None:
        document["subject"]["subject_manifest_digest"] = "sha256:" + "0" * 64

    return _document(role, change)


def _external(change: Change) -> Change:
    def put(body: Doc) -> None:
        records = body["observation_or_outcome"]["qualifications"]
        change(next(r for r in records if r["verification_class"] == service.EXTERNAL))

    return put


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (_settled, "ports: not what follows"),
        (_outcome("ports", 1, "proofs", 1, "servers", to=[]), "ports: not what follows"),
        (_outcome("synthetic", to={RUN: False, SIGNED: False}), "synthetic: not what follows"),
        (_outcome("strange_sign_ins", to=["another"]), "strange_sign_ins: not what follows"),
        (_outcome("left_open", to=["another"]), "left_open: not what follows"),
        (_qualified_anyway, "a qualification does not follow"),
        (_external(lambda r: r.update(detail="better")), "a qualification does not follow"),
        (_external(lambda r: r.update(status="failed")), "status is not derived"),
        (_external(lambda r: r["qualifier"].update(id="mine")), "unknown qualifier mine"),
        (
            _external(lambda r: r["evidence"].update(rules_digest="sha256:" + "0" * 64)),
            "evidence_digest mismatch",
        ),
        (_other_text(RUN), f"evidence {RUN}: the text is not the one"),
        (_other_text(SIGNED), f"evidence {SIGNED}: the text is not the one"),
        (_other_calls, f"evidence {CALLS}: the digest is not"),
        (_unasked_case, "not recorded for exactly the cases run"),
        (_of_another(RUN), f"evidence {RUN}: it is about another closure"),
        (_of_another(SIGNED), f"evidence {SIGNED}: it is about another closure"),
    ],
)
def test_a_receipt_that_says_more_than_its_evidence_is_refused(
    world: World, change: Change, problem: str
) -> None:
    with pytest.raises(ReceiptInvalid, match=problem):
        _forged(world.receipt, change)


def test_a_gate_that_does_not_follow_is_refused(world: World) -> None:
    gate = _gate(world.receipt)
    passing: Doc = {**gate, "birth_passable": True, "reasons": []}
    ruled: Doc = {**gate, "rule": {"name": service.RULE, "digest": "sha256:" + "0" * 64}}
    for other in (passing, ruled):
        with pytest.raises(ReceiptInvalid, match="birth_gate is not derived"):
            receipts.finalize(_body(world.receipt, _outcome("birth_gate", to=other)))


def _fact(*path: str | int, to: Any) -> Change:
    def change(body: Doc) -> None:
        at: Any = facts.block(body)
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = to

    return change


def _without_a_file(body: Doc) -> None:
    tree = facts.block(body)["joined_tree"]
    tree["files"] = [f for f in tree["files"] if not f["path"].endswith("calls.py")]


def _file_twice(body: Doc) -> None:
    files = facts.block(body)["joined_tree"]["files"]
    files.insert(0, {**files[0], "sha256": "sha256:" + "0" * 64})


def _twice_(name: str) -> Change:
    def change(body: Doc) -> None:
        facts.block(body)[name].append(facts.block(body)[name][0])

    return change


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (_file_twice, "holds a path twice"),
        (_without_a_file, "does not hold exactly the subject"),
        (_fact("joined_tree", "digest", to="sha256:" + "0" * 64), "is not the joined tree's"),
        (_fact("joined_tree", "lock_digest", to=None), "the lock is not"),
        (_fact("ports", to=[]), "the ports are not those of the package"),
        (_fact("ports", 0, "package_adapter", to=None), "stated for another kind of port"),
        (_fact("ports", 1, "behind", to="consumed_package"), "stated for another kind of port"),
        (
            _fact("ports", 0, "package_adapter", "sha256", to="sha256:" + "0" * 64),
            "is no module for a consumed package",
        ),
        (
            _fact("ports", 0, "package_adapter", "product_ref", to="l9.another"),
            "is no module for a consumed package",
        ),
        (_twice_("surfaces"), "a surface is stated twice"),
        (_twice_("requests"), "a request is stated twice"),
        (_twice_("supplied_by"), "a supplier is stated for no port of the package, or twice"),
        (_fact("supplied_by", 0, "port_ref", to="urn:another"), "a supplier is stated for no port"),
        (_fact("surfaces", to=[]), "it holds a credential nothing names"),
        (_fact("surfaces", 0, "credential", to=[]), "it holds a credential nothing names"),
        (_fact("surfaces", 0, "credential_unknown", to="x"), "it holds a credential nothing names"),
    ],
)
def test_facts_that_do_not_fit_together_are_refused(
    world: World, change: Change, problem: str
) -> None:
    body = _body(world.receipt, change)
    with pytest.raises(ReceiptInvalid, match=problem):
        facts.check(body)
    with pytest.raises(ReceiptInvalid):
        receipts.finalize(body)


def test_the_facts_are_read_again_from_the_closure(world: World, tmp_path: Path) -> None:
    """A receipt alone cannot show this: what it states fits together without the variable."""
    service.verify_with_closure(world.receipt, world.path)
    less = _again(world.receipt, _fact("required_environment", to=[]))
    with pytest.raises(ReceiptInvalid, match="not those of the closure"):
        service.verify_with_closure(less, world.path)
    other = six.service(tmp_path, calls=six.CALLS + "\n")
    with pytest.raises(ReceiptInvalid, match="about another closure"):
        service.verify_with_closure(world.receipt, other)


def test_the_statements_and_the_inspection_are_read_again_from_their_bytes(world: World) -> None:
    at = world.path.parent
    both = {
        "ir_bytes": (at / "conformance-ir.json").read_bytes(),
        "fixture_ir_bytes": (at / "fixture-ir.json").read_bytes(),
    }
    receipts.verify_receipt_inputs(world.receipt, **both)
    receipts.verify_qualifications(
        world.receipt, artifact_dir=at / "subject", fixture_ir_bytes=both["fixture_ir_bytes"]
    )

    def reworded(body: Doc) -> None:
        statements = body["governing_coordinates"]["law_statements"]
        statements[next(iter(statements))] += " Mostly."

    other = _again(world.receipt, reworded)
    assert sorted(_five(other).values()) == ["error", *["qualified"] * 4]
    with pytest.raises(ReceiptInvalid, match="the statement is not the fixture IR's"):
        receipts.verify_receipt_inputs(other, **both)


def test_a_later_version_of_the_code_still_verifies_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in (service.service_run, static_inspection):
        monkeypatch.setattr(module, "code_digest", lambda: "sha256:" + "1" * 64)
    monkeypatch.setattr(service.service_run, "rules_digest", lambda: "sha256:" + "2" * 64)
    monkeypatch.setattr(service, "code_digest", lambda: "sha256:" + "3" * 64)
    verify_receipt(world.receipt)


# ── no judge is trusted with a document its run did not write ────────────────

RUN_LACKS = {name: change for name, (change, _) in profile.LACKING.items()}
RUN_CONTRADICTS = {
    "a stranger got in, then not": profile._asked_twice,  # pyright: ignore[reportPrivateUsage]
    "a start twice": profile._started_twice,  # pyright: ignore[reportPrivateUsage]
    "a package twice": profile._package_twice,  # pyright: ignore[reportPrivateUsage]
    "no request named": profile._no_request,  # pyright: ignore[reportPrivateUsage]
    "a request nobody sent": profile._stray_request(  # pyright: ignore[reportPrivateUsage]
        "stray", "no such case"
    ),
    **{
        name: profile._with(change, profile._complete)  # pyright: ignore[reportPrivateUsage]
        for name, (change, _) in profile.DENIED.items()
    },
}


@pytest.mark.parametrize("name", list(RUN_LACKS))
def test_an_incomplete_service_run_qualifies_nothing(world: World, name: str) -> None:
    receipt = _again(world.receipt, _document(RUN, RUN_LACKS[name]))
    assert _five(receipt) == _all("unqualified")
    assert len([r for r in _gate(receipt)["reasons"] if "unqualified" in r]) == 5


@pytest.mark.parametrize("name", list(RUN_CONTRADICTS))
def test_a_contradictory_service_run_qualifies_nothing(world: World, name: str) -> None:
    receipt = _again(world.receipt, _document(RUN, RUN_CONTRADICTS[name]))
    assert _five(receipt) == _all("error")
    assert len([r for r in _gate(receipt)["reasons"] if "qualification error" in r]) == 5


def test_a_closure_without_a_surface_qualifies_nothing(world: World) -> None:
    def change(body: Doc) -> None:
        stated = body["governing_coordinates"]["service"]
        stated["surfaces"] = []
        for request in stated["requests"]:
            request["holds_credential"] = False
        _document(RUN, profile._without_its_surface)(body)  # pyright: ignore[reportPrivateUsage]

    assert _five(_again(world.receipt, change)) == _all("unqualified")


@pytest.mark.parametrize("role", [RUN, SIGNED])
@pytest.mark.parametrize("said", ['"synthetic": false, ', '"subject": null, '])
def test_a_name_that_stands_twice_in_a_document_is_an_error(
    world: World, role: str, said: str
) -> None:
    def change(body: Doc) -> None:
        held = body["governing_coordinates"]["evidence"][role]
        held["text"] = "{" + said + held["text"].removeprefix("{")
        held["digest"] = sha256_bytes(held["text"].encode())

    receipt = _again(world.receipt, change)
    assert receipt["observation_or_outcome"]["synthetic"][role] is None
    if role == RUN:
        assert _five(receipt) == _all("error")
    else:
        assert _proof(receipt)["status"] == "error"
        assert "a member twice" in _proof(receipt)["reasons"][0]


def _stated(**changes: Any) -> Change:
    return lambda body: body["governing_coordinates"]["service"].update(changes)


def _requests(**changes: Any) -> Change:
    def change(body: Doc) -> None:
        for request in facts.block(body)["requests"]:
            request.update(changes)

    return change


NOT_ALLOWED: dict[str, Change] = {
    "entrypoint": _stated(entrypoint=None),
    "suppliers": _stated(supplied_by=[]),
    "complete": _requests(complete=False),
    "credential": _requests(holds_credential=False),
}


@pytest.mark.parametrize("name", list(NOT_ALLOWED))
def test_a_run_the_stated_facts_do_not_allow_is_an_error(world: World, name: str) -> None:
    receipt = _again(world.receipt, NOT_ALLOWED[name])
    assert _five(receipt) == _all("error")


def _asked(change: Change) -> Change:
    return lambda document: change(document["ports"][0])


def _started(at: int, **changes: Any) -> Change:
    return _asked(lambda port: port["starts"][at].update(changes))


def _whole_run_stopped(document: Doc) -> None:
    reason = "PostgreSQL is not installed here"
    document["stopped"] = {"step": "tools", "reason": reason, "about": None}


def _distributions(change: Callable[[list[Doc]], None]) -> Change:
    return lambda document: change(document["installation"]["distributions"])


STRAY = {"name": "stray", "version": "1"}


def _let_in(start: Doc) -> Doc:
    return {**start, "answers": dict.fromkeys(start["answers"], "true")}


def _port_twice(document: Doc) -> None:
    (port,) = document["ports"]
    document["ports"] = [{**port, "starts": [_let_in(s) for s in port["starts"]]}, port]


def _start_twice(port: Any) -> None:
    port["starts"].insert(0, _let_in(port["starts"][0]))


def _stopped_and_asked(port: Doc) -> None:
    port["stopped"] = {"step": "plan", "reason": "its store document is not given", "about": None}


SIGN_IN_ODD: dict[str, tuple[Change, str, str]] = {
    "no installation": (
        lambda d: d.update(installation=None),
        "unqualified",
        "the evidence lacks the installation",
    ),
    "no issuer": (
        lambda d: d["servers"].pop(),
        "unqualified",
        "the evidence lacks the server l9-conformance/sign-in-issuer",
    ),
    **{
        f"no {tool}": (
            lambda d, tool=tool: d["toolchain"].pop(tool),
            "unqualified",
            f"the evidence lacks the tool {tool}",
        )
        for tool in ("platform", "uv", "setuptools", "cryptography")
    },
    "no port": (
        lambda d: d.update(ports=[]),
        "unqualified",
        f"the evidence lacks the port {six.SIGN_IN}",
    ),
    "no contract": (
        _asked(lambda p: p.update(behavior_contract_digests=[])),
        "unqualified",
        f"the evidence lacks the behavior contract of {six.SIGN_IN}",
    ),
    "a start less": (
        _asked(lambda p: p["starts"].pop(1)),
        "unqualified",
        "not asked with the issuer stopped and no key read: nothing says why",
    ),
    "port twice": (_port_twice, "error", "a port is recorded twice"),
    "start twice": (_asked(_start_twice), "error", "a start is recorded twice"),
    "server twice": (
        lambda d: d["servers"].append(d["servers"][0]),
        "error",
        "a server is recorded twice",
    ),
    "answered nothing": (
        _asked(lambda p: p["starts"][0].update(answers=None)),
        "error",
        "answers without having answered",
    ),
    "answers of a dead one": (
        _asked(lambda p: p["starts"][0].update(outcome="ended")),
        "error",
        "answers without having answered",
    ),
    "stopped and everything asked": (
        _whole_run_stopped,
        "error",
        "the run stopped, and a port was asked",
    ),
    "answered and raised": (
        _started(0, exception="ValueError"),
        "error",
        "answered everything, and an exception ended it",
    ),
    "nobody read the keys": (
        _started(0, issuer_answered={"metadata": 1, "keys": 0}),
        "error",
        "although the issuer gave no key to anybody",
    ),
    "nobody read where the keys are": (
        _started(0, issuer_answered={"metadata": 0, "keys": 1}),
        "error",
        "although the issuer gave no key to anybody",
    ),
    "a stray distribution as bound": (
        _distributions(lambda d: d.append(STRAY)),
        "error",
        "installed as bound, and lists other distributions",
    ),
    "a bound distribution less": (
        _distributions(lambda d: d.clear()),
        "error",
        "installed as bound, and lists other distributions",
    ),
    "a distribution twice": (
        _distributions(lambda d: d.append({**d[0], "name": d[0]["name"].upper()})),
        "error",
        "a distribution is recorded twice",
    ),
    "stopped and asked": (_asked(_stopped_and_asked), "error", "could not be asked, and was asked"),
    "another port": (
        _asked(lambda p: p.update(port_ref="urn:another")),
        "error",
        "urn:another: the closure names no such sign-in",
    ),
    "another operation": (
        _asked(lambda p: p.update(operation="other")),
        "error",
        "about another operation, store or file",
    ),
    "another store": (
        _asked(lambda p: p.update(store_document_digest="sha256:" + "0" * 64)),
        "error",
        "about another operation, store or file",
    ),
    "other files": (
        _asked(lambda p: p.update(adapter_files=[])),
        "error",
        "about another operation, store or file",
    ),
    "another contract": (
        _asked(lambda p: p.update(behavior_contract_digests=["sha256:" + "0" * 64])),
        "error",
        "about another operation, store or file",
    ),
}


@pytest.mark.parametrize("name", list(SIGN_IN_ODD))
def test_a_sign_in_document_no_run_wrote_qualifies_nothing(world: World, name: str) -> None:
    change, status, reason = SIGN_IN_ODD[name]
    receipt = _again(world.receipt, _document(SIGNED, change))
    proof = _proof(receipt)
    assert proof["status"] == status
    assert reason in "\n".join(proof["reasons"])
    assert reason in "\n".join(r for r in _gate(receipt)["reasons"] if r.startswith("port "))


def _another_installation(document: Doc) -> None:
    document["installation"]["as_bound"] = False
    document["installation"]["distributions"].append(STRAY)


def test_an_installation_that_says_it_is_not_as_bound_contradicts_nothing(world: World) -> None:
    proof = _proof(_again(world.receipt, _document(SIGNED, _another_installation)))
    assert proof["status"] == "unqualified"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_stated(entrypoint=None), "holds no lock or no entrypoint"),
        (
            _fact("stores", 0, "provider_binding_ref", to="another"),
            "the probe has no server for its store",
        ),
    ],
)
def test_a_sign_in_the_stated_facts_do_not_allow_is_an_error(
    world: World, change: Change, reason: str
) -> None:
    receipt = _again(world.receipt, change)
    assert _proof(receipt)["status"] == "error"
    assert reason in "\n".join(_proof(receipt)["reasons"])


def test_a_port_the_probe_had_no_server_for_and_did_not_ask_stays_open(world: World) -> None:
    def change(body: Doc) -> None:
        _fact("stores", 0, "provider_binding_ref", to="another")(body)
        why = {"step": "records", "reason": "the probe starts no server of its provider"}
        stopped = {**why, "about": "another"}
        _document(SIGNED, _asked(lambda port: port.update(stopped=stopped, starts=[])))(body)

    assert _proof(_again(world.receipt, change))["status"] == "unqualified"


def test_nothing_was_installed_from_a_closure_without_a_lock(world: World) -> None:
    def change(body: Doc) -> None:
        tree = body["governing_coordinates"]["service"]["joined_tree"]
        tree["files"] = [f for f in tree["files"] if f["path"] != "uv.lock"]
        tree.update(lock_digest=None, digest=file_set_digest(tree["files"]))
        for role in (RUN, SIGNED):
            _document(role, lambda d: d["subject"].update(lock_digest=None))(body)

    receipt = _again(world.receipt, change)
    assert _five(receipt) == _all("error")
    assert "holds no lock or no entrypoint" in _proof(receipt)["reasons"][0]


def _stranger(document: Doc) -> None:
    answers = document["ports"][0]["starts"][0]["answers"]
    answers["another audience"] = "true"


def test_what_the_sign_in_did_decides_its_proof(world: World) -> None:
    receipt = _again(world.receipt, _document(SIGNED, _stranger))
    assert _proof(receipt)["status"] == _port(receipt)["status"] == "failed"
    assert "it let in: another audience" in _proof(receipt)["reasons"][0]


def _calls(change: Change) -> Change:
    """Another record of the one case that ran."""

    def put(body: Doc) -> None:
        held = body["governing_coordinates"]["evidence"][CALLS]
        change(held["cases"][0])
        held["digest"] = sha256_canonical(held["cases"])

    return put


def _operation(**changes: Any) -> Change:
    return _calls(lambda case: case["record"]["operations"][0].update(changes))


def _returned_twice(body: Doc) -> None:
    def change(case: Doc) -> None:
        (operation,) = case["record"]["operations"]
        operation["returned"] *= 2
        operation["started"] *= 2

    _calls(change)(body)


def _imported_nothing(body: Doc) -> None:
    body["verification_basis"]["case_records"][0]["loaded_packages"] = [base.SERVICE]


@pytest.mark.parametrize(
    ("change", "status", "reason"),
    [
        (_calls(lambda c: c.update(record=None)), "error", "no record of port calls"),
        (_calls(lambda c: c["record"].update(disturbed="moved")), "error", "moved"),
        (
            _calls(lambda c: c["record"].update(watched=False, python="3.11", operations=[])),
            "unqualified",
            "Python 3.11",
        ),
        (
            _calls(lambda c: c["record"].update(watched=False, python="3.11")),
            "error",
            "was not watched, and what was seen",
        ),
        (
            _calls(
                lambda c: c["record"].update(
                    watched=False, python="3.11", operations=[], disturbed="moved"
                )
            ),
            "error",
            "was not watched, and what was seen",
        ),
        (_calls(lambda c: c["record"].update(python="3.11")), "error", "its Python cannot be"),
        (
            _calls(lambda c: c["record"].update(watched=False, operations=[])),
            "error",
            "its Python cannot be",
        ),
        (_returned_twice, "error", "counts the same calls twice"),
        (
            _calls(lambda c: c["record"]["operations"].append(c["record"]["operations"][0])),
            "error",
            "no readable record",
        ),
        (_operation(started=0), "error", "no readable record"),
        (_operation(operation="other"), "error", "no readable record"),
        (_operation(returned=[]), "unqualified", "operation decide: in no case"),
        (_imported_nothing, "error", "which the case never imported"),
    ],
)
def test_a_record_of_calls_that_is_not_whole_proves_nothing(
    world: World, change: Change, status: str, reason: str
) -> None:
    def put(body: Doc) -> None:
        change(body)
        found = receipts.composition_outcome(body, _receipts(body))
        body["observation_or_outcome"]["composition"] = found["composition"]

    receipt = _again(world.receipt, put)
    port = _port(receipt, six.LIMITS)
    assert port["status"] == status
    assert reason in "\n".join(port["reasons"])


def _receipts(body: Doc) -> dict[str, Doc]:
    consumed = body["observation_or_outcome"]["composition"]["consumed_packages"]
    return {c["product_ref"]: c["receipt"] for c in consumed if c["receipt"]}


def test_a_sign_in_that_was_really_asked(world: World, tmp_path: Path, postgresql: None) -> None:
    """The generated sign-in of ``sign_in_run_golden.py`` with a real database and issuer. Its
    service run cannot go on, because that run starts no database: R1 to R5 stay open."""
    path = signed.service(tmp_path)
    asked, _ = sign_in_probe.probe(path, signed.plan(tmp_path))
    given = dict.fromkeys(signed.VARIABLES, "https://synthetic.invalid/")
    given["DATABASE_URL"] = "postgresql://127.0.0.1:1/synthetic"
    ran, _ = run_probe.probe(path, base.plan(tmp_path, environment=given))
    bound = ServiceEvidence(_put(tmp_path / "a", ran), _put(tmp_path / "b", asked))
    six.bind_profiles(path)
    receipt = _run(world, closure_path=path, service_evidence=bound)
    assert _proof(receipt)["status"] == "qualified"
    assert _port(receipt)["status"] == "unqualified"
    assert _five(receipt) == _all("unqualified")


# ── a port needs every proof ─────────────────────────────────────────────────


def _without(role: str) -> Change:
    return lambda body: body["governing_coordinates"]["evidence"].update({role: None})


def test_without_evidence_nothing_is_settled(world: World) -> None:
    receipt = _run(world, service_evidence=ServiceEvidence(), consumed_receipts=())
    assert _five(receipt) == _all("unqualified")
    assert receipt["observation_or_outcome"]["synthetic"] == {RUN: None, SIGNED: None}
    reasons = _gate(receipt)["reasons"]
    assert service.UNMARKED in reasons
    none = "no runtime evidence input is bound to the run"
    assert f"port {six.SIGN_IN}: {none}" in reasons
    assert f"port {six.SIGN_IN}: {settling.NOT_EXERCISED}" in reasons
    assert f"port {six.LIMITS}: no receipt of {golden.CORE} was supplied" in reasons
    assert f"consumed package {golden.CORE}: no receipt of its own is bound" in reasons


def test_one_proof_does_not_stand_for_another(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The store behind the sign-in, proven. Without the sign-in the port stays open."""
    _provider_proven(monkeypatch)
    assert _port(_again(world.receipt, lambda _: None))["status"] == "qualified"
    port = _port(_again(world.receipt, _without(SIGNED)))
    assert port["status"] == "unqualified"
    assert [p["status"] for p in port["proofs"]] == ["qualified", "unqualified"]


def _provider_proven(monkeypatch: pytest.MonkeyPatch) -> None:
    """As if the proof of a provider that is only read existed and were met. None exists today."""
    derive = ports.derive

    def proven(*args: Any) -> tuple[ports.PortResult, ...]:
        return tuple(
            dataclasses.replace(
                result,
                proofs=tuple(
                    ports.Proof(p.kind, "qualified", ()) if p.kind == ports.READ_PROVIDER else p
                    for p in result.proofs
                ),
            )
            for result in derive(*args)
        )

    monkeypatch.setattr(ports, "derive", proven)


OPEN: dict[str, str] = {
    with_ports.LEDGER: "of a store that is written, or of an effect outside, is not defined yet",
    with_ports.LOOKUP: "the proof of a provider that is only read is not defined yet",
    with_ports.PLATFORM: "nobody provides this port yet",
    with_ports.CLOCK: "the manifest does not say what stands behind it",
}


def test_every_kind_of_port_without_a_proof_keeps_the_gate_closed(
    world: World, tmp_path: Path
) -> None:
    """A real run of an application with five ports, its cases on witnesses of the product."""

    def as_service(closure: Doc) -> None:
        closure["subject"]["archetype_ref"] = golden.SERVICE_ARCHETYPE

    def bound(manifest: Doc, _: Doc) -> None:
        manifest["target_binding"] = "l9.binding/python-http-service@1"

    path = with_ports.app(tmp_path, kind="service", closure=as_service, change=bound)
    receipt = _run(
        world, closure_path=path, consumed_receipts=(), service_evidence=ServiceEvidence()
    )
    found = {p["port_ref"]: p for p in receipt["observation_or_outcome"]["ports"]}
    assert {p["status"] for p in found.values()} == {"unqualified"}
    for ref, reason in OPEN.items():
        assert reason in "\n".join(found[ref]["reasons"])
        assert any(r.startswith(f"port {ref}: ") and reason in r for r in _gate(receipt)["reasons"])
    stand_ins = {ref for ref, p in found.items() if settling.STAND_IN in p["reasons"]}
    assert stand_ins == {with_ports.LEDGER, with_ports.LOOKUP, with_ports.CLOCK}
    for port in found.values():
        assert any(ports.SIGN_IN_NOT_NAMED in r for r in port["reasons"])
    assert found[with_ports.CLOCK]["adapter"] == {"origin": "not_stated", "files": []}


def test_a_stand_in_counts_for_nothing_beside_a_provider_that_was_asked(world: World) -> None:
    def witnessed(body: Doc) -> None:
        bound = body["governing_coordinates"]["conformance_closure"]
        bound["suite_binding"] = settling.WITNESS

    def unasked(body: Doc) -> None:
        witnessed(body)
        _without(SIGNED)(body)

    asked = _port(_again(world.receipt, witnessed))["reasons"]
    assert asked == ["the proof of a provider that is only read is not defined yet"]
    assert settling.STAND_IN in _port(_again(world.receipt, unasked))["reasons"]


def test_a_port_is_never_a_pass(world: World) -> None:
    for path in (("status",), ("proofs", 0, "status")):
        with pytest.raises(ReceiptInvalid, match="'pass' is not one of"):
            receipts.finalize(_body(world.receipt, _outcome("ports", 0, *path, to="pass")))


def _sign_ins(value: Any) -> Change:
    return _fact("sign_in_ports", "value", to=value)


def test_what_the_manifest_leaves_open_about_the_sign_in_stays_open(world: World) -> None:
    (stated,) = facts.block(world.receipt)["sign_in_ports"]["value"]
    nobody: list[Doc] = []
    for value, reason in (
        (None, "leaves open which port is the sign-in"),
        (nobody, "says that no port is a sign-in"),
    ):
        receipt = _again(world.receipt, _sign_ins(value))
        for ref in (six.LIMITS, six.SIGN_IN):
            assert _port(receipt, ref)["status"] == "unqualified"
            assert reason in "\n".join(_port(receipt, ref)["reasons"])
    receipt = _again(world.receipt, _sign_ins([{**stated, "realized_by": "product"}]))
    assert _proof(receipt)["status"] == "unqualified"
    assert "the sign-in is realized by product" in _proof(receipt)["reasons"][0]
    receipt = _again(world.receipt, _sign_ins([stated, {**stated, "port_ref": "urn:stranger"}]))
    strange = "the package manifest names the sign-in urn:stranger, which is no port of the package"
    assert strange in _gate(receipt)["reasons"]


def test_a_store_somebody_changed_says_so(world: World, tmp_path: Path) -> None:
    path = six.service(tmp_path, adapters=base.ADAPTERS + "\n")
    receipt = _run(world, closure_path=path, service_evidence=ServiceEvidence())
    assert _port(receipt)["adapter"]["origin"] == "generated_then_changed"


# ── synthetic, and not admitted ──────────────────────────────────────────────


@pytest.fixture
def everything_else(world: World, monkeypatch: pytest.MonkeyPatch) -> Generator[Change]:
    """Every other reason removed: both profiles in the ledger, and the provider proven."""
    _patched(monkeypatch, world.index, world.digests)
    _provider_proven(monkeypatch)
    yield _outcome("unused", to=None)


def _canonical(body: Doc) -> None:
    body["evidence_grade"] = "canonical"


def _marked(**marks: bool) -> Change:
    def change(body: Doc) -> None:
        _canonical(body)
        for role, mark in marks.items():
            _document(role, lambda d, mark=mark: d.update(synthetic=mark))(body)

    return change


def test_a_synthetic_service_is_refused_by_exactly_that_reason(
    world: World, everything_else: Change
) -> None:
    receipt = _run(world)
    assert receipt["evidence_grade"] == "canonical"
    assert _gate(receipt)["reasons"] == [service.SYNTHETIC]
    assert _gate(receipt)["birth_passable"] is False


@pytest.mark.parametrize("role", [RUN, SIGNED])
def test_taking_the_mark_out_of_one_document_does_not_help(
    world: World, everything_else: Change, role: str
) -> None:
    receipt = _again(world.receipt, _marked(**{role: False}))
    assert _gate(receipt)["reasons"] == [service.SYNTHETIC, service.DISAGREE]
    with pytest.raises(ReceiptInvalid, match="synthetic: not what follows"):
        _forged(receipt, _outcome("synthetic", to={RUN: False, SIGNED: False}))


def test_no_real_service_passes_until_a_release_admits_both_profiles(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The documents say "not synthetic" here, which is untrue, and every proof is qualified.

    What would have to change for a service to pass: a Foundation release that holds both service
    profiles in its ledger is recorded in ``foundation/foundation-releases.yaml``, and the service
    is compiled at it. Beside that, a proof of a provider that is only read would have to exist,
    which ``_provider_proven`` stands in for."""
    _provider_proven(monkeypatch)
    real = _marked(**{RUN: False, SIGNED: False})

    def rehearsal(body: Doc) -> None:
        real(body)
        body["evidence_grade"] = "candidate_authority_rehearsal"

    receipt = _again(world.receipt, rehearsal)
    assert {p["status"] for p in receipt["observation_or_outcome"]["ports"]} == {"qualified"}
    assert _five(receipt) == _all("qualified")
    assert _gate(receipt)["reasons"] == [GRADE, *NO_LEDGER]
    # The release record as it really is holds neither.
    for release in RELEASES.values():
        assert not {law.PROFILE_ID, law.RUNTIME_PROFILE_ID} & set(release.conformance_profiles)
    _patched(monkeypatch, world.index, world.digests)
    assert _gate(_again(world.receipt, real))["birth_passable"] is True


# ── the cases the published catalog pins ─────────────────────────────────────

Sets = dict[str, Any]  # profile -> what the catalog pins under it
PAIR = (law.PROFILE_ID, law.RUNTIME_PROFILE_ID)
BOTH = f"({PAIR[0]}, {PAIR[1]})"


def _published(
    world: World,
    root: Path,
    patch: pytest.MonkeyPatch,
    change: Callable[[Sets], Any] = lambda sets: None,
    more: str = "",
) -> Path:
    """As if this package held another catalog. The repository's own is not changed."""
    shutil.copytree(world.index.parent, root / "catalog")
    index = root / "catalog/INDEX.yaml"
    document = yaml.safe_load(index.read_text())
    change(document["product_fixture_sets"])
    index.write_text(yaml.safe_dump(document) + more)
    _holds(patch, index)
    return index


def _pin(**other: Any) -> Doc:
    return {"product_ref": base.SERVICE, **six.CASES, **other}


def _pins(*entries: Doc) -> Callable[[Sets], Any]:
    """These, and no others, under both profiles."""
    return lambda sets: sets.update({ref: list(entries) for ref in PAIR})


NONE = f"the published catalog pins no cases of {base.SERVICE}"
UNREAD = "the published catalog cannot be read, or gives a name twice, so it pins nothing"
LOUD, SPACED = base.SERVICE.upper(), f"{base.SERVICE} "
# On a screen these three are the name of the service, or nearly: a full-width e, one that takes
# no room, and a Cyrillic e.
WIDE = base.SERVICE.replace("e", "\uff45", 1)
HIDDEN = f"{base.SERVICE}\u200b"
ALIKE = base.SERVICE.replace("e", "\u0435", 1)
# name -> (what the package's catalog pins, and the reason)
OTHER_PINS: dict[str, tuple[Callable[[Sets], Any], str]] = {
    "none": (_pins(), NONE),
    "no_list": (lambda sets: [sets.pop(ref) for ref in PAIR], NONE),
    "another_digest": (
        _pins(_pin(digest="sha256:" + "8" * 64)),
        f"the published catalog pins other cases for {base.SERVICE}",
    ),
    "another_name_of_the_cases": (
        _pins(_pin(ref="urn:l9:synthetic:service-fixtures:2.0")),
        f"the published catalog pins other cases for {base.SERVICE}",
    ),
    "no_digest": (
        _pins({"product_ref": base.SERVICE, "ref": six.CASES["ref"]}),
        f"the published catalog pins other cases for {base.SERVICE}",
    ),
    "another_product": (
        _pins(_pin(product_ref="l9.product-a")),
        f"the published catalog pins these cases for 'l9.product-a', and not for {base.SERVICE!r}",
    ),
    "two_entries": (
        _pins(_pin(), _pin(digest="sha256:" + "8" * 64)),
        f"the published catalog pins 2 sets of cases for {base.SERVICE}, and not one",
    ),
    "the_same_entry_twice": (
        _pins(_pin(), _pin()),
        f"the published catalog pins 2 sets of cases for {base.SERVICE}, and not one",
    ),
    "another_case": (
        _pins(_pin(product_ref=LOUD)),
        f"the published catalog pins cases for {LOUD!r}, and the product is {base.SERVICE!r}",
    ),
    "a_space_more": (
        _pins(_pin(product_ref=SPACED)),
        f"the published catalog pins cases for {SPACED!r}, and the product is {base.SERVICE!r}",
    ),
    "another_form_of_a_letter": (
        _pins(_pin(product_ref=WIDE)),
        f"the published catalog pins cases for {WIDE!a}, and the product is {base.SERVICE!r}",
    ),
    "a_letter_nobody_sees": (
        _pins(_pin(product_ref=HIDDEN)),
        f"the published catalog pins cases for {HIDDEN!a}, and the product is {base.SERVICE!r}",
    ),
    "a_letter_of_another_script": (
        _pins(_pin(product_ref=ALIKE)),
        f"the published catalog pins these cases for {ALIKE!a}, and not for {base.SERVICE!r}",
    ),
    "not_a_list": (lambda sets: sets.update(dict.fromkeys(PAIR, "all")), UNREAD),
    "nothing_after_the_name": (lambda sets: sets.update(dict.fromkeys(PAIR)), UNREAD),
    "an_odd_entry": (lambda sets: sets.update({ref: [_pin(), "all"] for ref in PAIR}), UNREAD),
}
REAL = {RUN: False, SIGNED: False}


@pytest.mark.parametrize("name", list(OTHER_PINS))
def test_cases_the_published_catalog_does_not_pin_keep_the_gate_closed(
    world: World,
    everything_else: Change,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    """Every other reason is removed, and the run says "not synthetic". The catalog it ran with pins
    its cases, and is the published one at first."""
    change, reason = OTHER_PINS[name]
    born = _again(world.receipt, _marked(**REAL))
    assert _gate(born)["birth_passable"] is True
    _published(world, tmp_path, monkeypatch, change)
    # A pin that was taken out or changed later: the old receipt is no longer one.
    with pytest.raises(ReceiptInvalid, match="birth_gate is not derived"):
        verify_receipt(born)
    receipt = _again(world.receipt, _marked(**REAL))
    assert _gate(receipt)["reasons"] == [f"{reason} {BOTH}"]
    assert _gate(receipt)["birth_passable"] is False
    verify_receipt(receipt)
    service.verify_with_closure(receipt, world.path)

    def without(body: Doc) -> None:
        body["observation_or_outcome"]["birth_gate"].update(reasons=[], birth_passable=True)

    with pytest.raises(ReceiptInvalid, match="birth_gate is not derived"):
        receipts.finalize(_body(receipt, without))


@pytest.mark.parametrize("twice", ["profile", "anywhere"])
def test_a_catalog_that_gives_a_name_twice_pins_nothing(
    world: World,
    everything_else: Change,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    twice: str,
) -> None:
    """Read as usual, the last of the two would hold."""
    index = _published(world, tmp_path, monkeypatch)
    text = index.read_text()
    if twice == "profile":
        head = "product_fixture_sets:\n"
        text = text.replace(head, f"{head}  {law.PROFILE_ID}: []\n")
    else:
        text += "owner: somebody\n"
    index.write_text(text)
    _holds(monkeypatch, index)
    assert yaml.safe_load(text)["product_fixture_sets"][law.PROFILE_ID] == [_pin()]
    receipt = _again(world.receipt, _marked(**REAL))
    assert _gate(receipt)["reasons"] == [f"{UNREAD} {BOTH}"]


def test_each_profile_needs_the_pin(
    world: World, everything_else: Change, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _published(world, tmp_path, monkeypatch, lambda sets: sets.pop(law.RUNTIME_PROFILE_ID))
    receipt = _again(world.receipt, _marked(**REAL))
    assert _gate(receipt)["reasons"] == [f"{NONE} ({law.RUNTIME_PROFILE_ID})"]


def test_another_catalog_than_a_published_one_is_named(
    world: World, everything_else: Change, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It pins the same cases, and nobody published it. One that was published earlier is fine."""
    index = _published(world, tmp_path, monkeypatch, more="# another text\n")
    monkeypatch.setattr(pins, "PUBLISHED", (sha256_file(index),))
    receipt = _again(world.receipt, _marked(**REAL))
    (reason,) = _gate(receipt)["reasons"]
    assert reason.endswith("the run took them from a catalog that was never published")
    monkeypatch.setattr(pins, "PUBLISHED", (sha256_file(world.index), *pins.PUBLISHED))
    assert _gate(_again(world.receipt, _marked(**REAL)))["birth_passable"] is True


def test_nothing_the_caller_gives_names_the_published_catalog(
    world: World, everything_else: Change, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run with a catalog of the caller's, and then the digest of the true one written over it."""
    index = _published(world, tmp_path, monkeypatch, _pins())
    receipt = _run(world, catalog_index=world.index)
    coordinates = receipt["governing_coordinates"]
    assert coordinates["catalog_index_digest"] == sha256_file(world.index)
    assert f"{NONE} {BOTH}" in _gate(receipt)["reasons"]

    def claims(body: Doc) -> None:
        _marked(**REAL)(body)
        body["governing_coordinates"]["catalog_index_digest"] = sha256_file(index)

    assert f"{NONE} {BOTH}" in _gate(_again(receipt, claims))["reasons"]


def _cases_of(to: Doc | None) -> Change:
    """What the receipt says of the cases that were pinned in the run."""

    def change(body: Doc) -> None:
        _marked(**REAL)(body)
        for entry in body["governing_coordinates"]["profile_coverage"]:
            if to is None:
                del entry["product_fixture_set"]
            else:
                entry["product_fixture_set"] = to

    return change


def test_the_pinned_cases_of_a_receipt_are_those_of_its_closure(
    world: World, everything_else: Change, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody writes the cases into a receipt that the catalog pins, and the run had others."""
    true = {**six.CASES, "digest": "sha256:" + "8" * 64}
    _published(world, tmp_path, monkeypatch, _pins(_pin(**true)), "")
    receipt = _again(world.receipt, _cases_of(true))
    assert _gate(receipt)["birth_passable"] is True  # alone it cannot show it
    with pytest.raises(ReceiptInvalid, match="the pinned cases are not those of the closure"):
        service.verify_with_closure(receipt, world.path)
    receipt = _again(world.receipt, _cases_of(None))
    assert _gate(receipt)["reasons"] == [f"the run had no pinned cases of {base.SERVICE} {BOTH}"]


def test_without_a_profile_no_cases_are_pinned(world: World) -> None:
    body = copy.deepcopy(world.receipt)
    body["governing_coordinates"]["profile_coverage"] = []
    assert pins.problems(body) == [
        f"no profile is bound, so no cases of {base.SERVICE} were pinned"
    ]


def test_a_catalog_that_changes_during_the_run_gives_no_receipt(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = _published(world, tmp_path, monkeypatch)

    def changes(*_: Any, seal: Callable[..., Doc], **__: Any) -> Doc:
        index.write_text(index.read_text() + "# more\n")
        return seal({}, [])

    monkeypatch.setattr(running, "run", changes)
    with pytest.raises(RunnerRefusal, match="the catalog was changed during the run"):
        _run(world, catalog_index=index)


def test_the_newest_published_catalog_is_the_one_of_this_package() -> None:
    """When the index changes, its new digest goes to the end of the list. The earlier ones stay, so
    that receipts made with them can still be read. They stand here once more, so that replacing
    one instead of adding to them is seen: add to both lists, and take nothing out of either."""
    assert REALLY_PUBLISHED == (
        "sha256:e2529bb68323355ec979dc1abc569038aa5deee23b0b742b03357d480d06fad5",
        "sha256:1e75a6247f6aa54a788a20a0dbd5bd8f3bcf94a6980a6aa1e9748675c52960c2",
    )
    assert REALLY_PUBLISHED[-1] == sha256_file(golden.REAL_CATALOG)


def test_a_catalog_changed_inside_the_package_is_not_the_published_one(
    world: World, everything_else: Change, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It pins the product, and its digest is none this repository published: an editable install of
    a branch nobody reviewed, or a changed file. Every other reason is removed."""
    monkeypatch.setattr(pins, "PUBLISHED", REALLY_PUBLISHED)
    receipt = _again(world.receipt, _marked(**REAL))
    gate = _gate(receipt)
    assert gate["birth_passable"] is False
    never, changed = gate["reasons"]
    assert never.endswith("the run took them from a catalog that was never published")
    assert changed == pins.CHANGED
    # The digest of a published one written over it takes away the first, and not the second.

    def claims(body: Doc) -> None:
        _marked(**REAL)(body)
        body["governing_coordinates"]["catalog_index_digest"] = REALLY_PUBLISHED[-1]

    assert _gate(_again(receipt, claims))["reasons"] == [pins.CHANGED]
    # An earlier one of this repository is not enough either: what it pinned may be taken out since.
    old = (sha256_file(world.index), *REALLY_PUBLISHED)
    monkeypatch.setattr(pins, "PUBLISHED", old)
    assert _gate(_again(world.receipt, _marked(**REAL)))["reasons"] == [pins.CHANGED]


def test_it_stands_beside_the_other_reasons(
    world: World, everything_else: Change, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _published(world, tmp_path, monkeypatch, _pins())
    monkeypatch.setattr(pins, "PUBLISHED", REALLY_PUBLISHED)
    receipt = _again(world.receipt, _marked(**REAL))
    assert _gate(receipt)["reasons"] == [f"{NONE} {BOTH}", pins.CHANGED]


READS = """
import json, pathlib, sys
import l9_conformance
from l9_conformance.service_receipt import code_digest, pins
body = json.loads(pathlib.Path(sys.argv[1]).read_text())
print(json.dumps([l9_conformance.__file__, code_digest(), pins.problems(body)]))
"""


@pytest.mark.parametrize("way", ["PYTHONPATH", "working directory"])
def test_a_changed_copy_of_the_package_found_first_is_seen(
    world: World, tmp_path: Path, way: str
) -> None:
    """A whole copy whose catalog pins the product, read by a process of its own. The digest of the
    code is the same, so only the gate shows it."""
    package = Path(pins.__file__).parents[1]
    copied = tmp_path / "copy/l9_conformance"
    shutil.copytree(package, copied, ignore=shutil.ignore_patterns("__pycache__"))
    receipt, script = tmp_path / "receipt.json", tmp_path / "reads.py"
    receipt.write_text(json.dumps(world.receipt))
    script.write_text(READS)

    def asked() -> Any:
        environment = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        command = [sys.executable, "-c", READS, str(receipt)]
        if way == "PYTHONPATH":
            environment["PYTHONPATH"] = str(copied.parent)
            command[1:3] = [str(script)]
        where = copied.parent if way == "working directory" else tmp_path
        done = subprocess.run(
            command, cwd=where, env=environment, capture_output=True, text=True, check=True
        )
        file, code, reasons = json.loads(done.stdout)
        assert Path(file).parent == copied
        assert code == code_digest()
        return reasons

    assert pins.CHANGED not in asked()
    shutil.copytree(world.index.parent, copied / "catalog", dirs_exist_ok=True)
    never, changed = asked()
    assert never.endswith("the run took them from a catalog that was never published")
    assert changed == pins.CHANGED


def test_the_published_catalog_pins_no_service() -> None:
    held = yaml.safe_load(golden.REAL_CATALOG.read_bytes())["product_fixture_sets"]
    assert not {*PAIR} & {*held}


def _no_port(manifest: Doc) -> None:
    """Everything the manifest says of a port is gone; the contract and the code still use two."""
    emission = manifest["emission"]
    emission["generated_behavior"][0]["ports"] = []
    emission["generated_outbound_adapters"] = []
    emission["sign_in_ports"] = None
    manifest["port_realizations"] = []


NO_SIGN_IN = "leaves open which port is the sign-in"
NOT_LISTED = [
    f"a behavior contract uses the port {ref}, which the manifest does not list"
    for ref in sorted((six.LIMITS, six.SIGN_IN))
]


def test_a_manifest_that_lists_no_port_says_why_it_does_not_pass(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Really run. Every other reason is removed, and the run is marked as not synthetic."""
    path = six.service(tmp_path, manifest=_no_port)
    ran, _ = run_probe.probe(path, base.plan(tmp_path))
    ran["synthetic"] = False
    _patched(monkeypatch, world.index, world.digests)
    run = _put(tmp_path / "run.json", ran)
    receipt = _run(world, closure_path=path, service_evidence=ServiceEvidence(run))
    assert receipt["observation_or_outcome"]["ports"] == []
    assert receipt["evidence_grade"] == "canonical"
    open_, *rest = _gate(receipt)["reasons"]
    assert NO_SIGN_IN in open_
    assert rest == NOT_LISTED
    assert _gate(receipt)["birth_passable"] is False
    service.verify_with_closure(receipt, path)
    twice = json.dumps(world.documents[SIGNED]).replace("{", '{"synthetic": true, ', 1).encode()
    both = ServiceEvidence(run, _put(tmp_path / "signed.json", twice))
    receipt = _run(world, closure_path=path, service_evidence=both)
    assert _gate(receipt)["reasons"][1:] == [*NOT_LISTED, UNREADABLE.format(SIGNED)]


UNREADABLE = "evidence {}: nobody can read whether it says that the service is synthetic"


@pytest.mark.parametrize("role", [RUN, SIGNED])
def test_a_mark_nobody_can_read_is_a_reason(
    world: World, everything_else: Change, role: str
) -> None:
    def unread(body: Doc) -> None:
        _marked(**{RUN: False, SIGNED: False})(body)
        held = body["governing_coordinates"]["evidence"][role]
        held.update(text="{", digest=sha256_bytes(b"{"))

    assert UNREADABLE.format(role) in _gate(_again(world.receipt, unread))["reasons"]
    absent = _again(world.receipt, _without(role))
    assert UNREADABLE.format(role) not in _gate(absent)["reasons"]


USED: dict[str, tuple[Change, str]] = {
    "the sign-in is left open": (_fact("sign_in_ports", "value", to=None), NO_SIGN_IN),
    "no contract can be read": (
        _fact("used_by_contracts", to=None),
        "a behavior contract cannot be read",
    ),
    "a port more": (
        _fact("used_by_contracts", 0, "port_ref", to="urn:more"),
        "uses the port urn:more, which the manifest does not list",
    ),
    "an operation more": (
        _fact("used_by_contracts", 0, "operation", to="more"),
        "a behavior contract uses more of the port",
    ),
}


@pytest.mark.parametrize("name", list(USED))
def test_what_is_open_about_the_package_closes_the_gate(
    world: World, everything_else: Change, name: str
) -> None:
    real = _marked(**{RUN: False, SIGNED: False})
    change, reason = USED[name]

    def both(body: Doc) -> None:
        real(body)
        change(body)

    receipt = _again(world.receipt, both)
    assert reason in "\n".join(receipt["observation_or_outcome"]["left_open"])
    assert reason in "\n".join(_gate(receipt)["reasons"])
    assert _again(world.receipt, real)["observation_or_outcome"]["left_open"] == []


def test_a_manifest_that_says_no_port_is_a_sign_in_is_not_told_that_it_says_nothing(
    world: World, everything_else: Change
) -> None:
    nobody: list[Doc] = []

    def both(body: Doc) -> None:
        _marked(**{RUN: False, SIGNED: False})(body)
        _sign_ins(nobody)(body)

    receipt = _again(world.receipt, both)
    (open_,) = receipt["observation_or_outcome"]["left_open"]
    assert open_.startswith("the package manifest says that no port is a sign-in, which nothing")
    assert _gate(receipt)["birth_passable"] is False
    assert open_ in _gate(receipt)["reasons"]
    for port in receipt["observation_or_outcome"]["ports"]:
        assert open_ in port["reasons"]
    assert ports.SIGN_IN_NOT_NAMED not in json.dumps(receipt["observation_or_outcome"])


@pytest.mark.parametrize(
    "change",
    [
        {"behavior_contract_digest": "sha256:0"},
        {"behavior_contract_path": "evidence/none.yaml"},
        {"behavior_contract_path": None},
    ],
)
def test_a_contract_that_is_not_the_bound_one_is_not_read(
    world: World, tmp_path: Path, change: Doc
) -> None:
    def other(manifest: Doc) -> None:
        manifest["emission"]["generated_behavior"][0].update(change)

    declared = run_probe.load(six.service(tmp_path, manifest=other))
    assert facts.stated(declared)["used_by_contracts"] is None
    uses = facts.block(world.receipt)["used_by_contracts"]
    assert [u["port_ref"] for u in uses] == sorted((six.LIMITS, six.SIGN_IN))


def test_another_release_than_the_service_s_own_does_not_count(
    world: World, everything_else: Change, monkeypatch: pytest.MonkeyPatch
) -> None:
    (own,) = authority.releases().values()
    later = dataclasses.replace(own, version="v9.0.0", revision="9" * 40)
    own = dataclasses.replace(
        own, conformance_profiles={golden.PROFILE: world.digests[golden.PROFILE]}
    )
    monkeypatch.setattr(authority, "releases", lambda: {r.coordinate: r for r in (own, later)})
    reasons = _gate(_run(world))["reasons"]
    for ref in (law.PROFILE_ID, law.RUNTIME_PROFILE_ID):
        assert any(r.startswith(f"profile {ref} is admitted by v9.0.0, and not") for r in reasons)


# ── what is refused before anything is sealed ────────────────────────────────


def test_evidence_that_cannot_be_embedded_as_bound_gives_no_receipt(
    world: World, tmp_path: Path
) -> None:
    bound = world.bound.service_run
    assert bound is not None
    for odd, problem in (
        (EvidenceInput(bound.path, None), "not bound by a digest"),
        (EvidenceInput(bound.path, "sha256:" + "0" * 64), "the file is not the bound one"),
        (EvidenceInput(tmp_path / "nowhere", bound.digest), "FileNotFoundError"),
        (_put(tmp_path / "bytes", b"\xff"), "UnicodeDecodeError"),
    ):
        with pytest.raises(RunnerRefusal, match=problem):
            _run(world, service_evidence=ServiceEvidence(odd))


def test_evidence_of_another_closure_gives_no_receipt(world: World, tmp_path: Path) -> None:
    other = copy.deepcopy(world.documents[RUN])
    other["subject"]["product_ref"] = "l9.another"
    with pytest.raises(RunnerRefusal, match="it is about another closure"):
        _run(world, service_evidence=ServiceEvidence(_put(tmp_path / "other.json", other)))


def test_evidence_nobody_can_read_is_embedded_and_an_error(world: World, tmp_path: Path) -> None:
    odd = ServiceEvidence(_put(tmp_path / "a", b"{"), _put(tmp_path / "b", b"[]"))
    receipt = _run(world, service_evidence=odd)
    assert _five(receipt) == _all("error")
    assert _proof(receipt)["status"] == "error"
    assert receipt["observation_or_outcome"]["synthetic"] == {RUN: None, SIGNED: None}
