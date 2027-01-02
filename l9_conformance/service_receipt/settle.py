"""What became of each port and each proof it needs (ADR-006, ADR-007), from a receipt body.

Which proofs a port needs is derived in :mod:`l9_conformance.composed.ports`, and so is the proof of
a consumed package. The proof of a sign-in is judged by :mod:`l9_conformance.sign_in.run_probe`. It
takes for granted that a document is one its run wrote; :func:`_contradictions` and :func:`_absent`
ask that first. A port is settled only when every proof is ``qualified``, and never a ``pass``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final, cast

from l9_conformance.composed import ports
from l9_conformance.qualifiers import Status, aggregate
from l9_conformance.qualifiers.runtime_evidence import LoadedEvidence
from l9_conformance.service.declared import canonical_name, distribution
from l9_conformance.service_receipt import evidence
from l9_conformance.service_receipt.facts import Rebuilt, block
from l9_conformance.sign_in import records, run_probe
from l9_conformance.sign_in.declaration import NotDecidable, SignIn
from l9_conformance.sign_in.result import Result

Doc = Mapping[str, Any]
SERVERS: Final = ("postgresql", "l9-conformance/sign-in-issuer")
STAND_IN: Final = (
    "the cases answered this port with a stand-in, which is no evidence about what stands behind it"
)
NOT_EXERCISED: Final = "nobody exercised the provider behind this port"
WITNESS: Final = "local-witness/v1"
PROVIDERS: Final = (ports.READ_PROVIDER, ports.WRITTEN_STORE_OR_EFFECT)


def results(body: Doc, made: Rebuilt, loaded: Mapping[str, LoadedEvidence]) -> list[dict[str, Any]]:
    """One entry for each port of the package, in its order."""
    consumed = cast(list[Doc], body["observation_or_outcome"]["composition"]["consumed_packages"])
    receipts = {c["product_ref"]: c["receipt"] for c in consumed if c["receipt"] is not None}
    cases = evidence.cases(body, made.ports, made.work)
    derived = ports.derive(made.ports, cases, receipts)
    signed = sign_ins(made, loaded[evidence.SIGN_IN])
    return [
        _entry(body, port, result, made, signed.get(port.port_ref), loaded[evidence.SIGN_IN])
        for port, result in zip(made.ports, derived, strict=True)
    ]


def _entry(
    body: Doc,
    port: ports.Port,
    result: ports.PortResult,
    made: Rebuilt,
    signed: Result | None,
    document: LoadedEvidence,
) -> dict[str, Any]:
    proofs: list[dict[str, Any]] = []
    for proof in result.proofs:
        status, reasons = proof.status, proof.reasons
        role = {ports.CONSUMED_PACKAGE: evidence.PORT_CALLS, ports.SIGN_IN: evidence.SIGN_IN}.get(
            proof.kind
        )
        if proof.kind == ports.SIGN_IN and signed is not None:
            status, reasons = signed.status, signed.reasons
        proofs.append(
            {
                "kind": proof.kind,
                "status": status,
                "reasons": list(reasons),
                **_basis(body, role, document if role == evidence.SIGN_IN else None),
            }
        )
    found: list[tuple[Status, str]] = [(p["status"], r) for p in proofs for r in p["reasons"]]
    if port.sign_in is None:
        found.append(("unqualified", f"{ports.SIGN_IN_NOT_NAMED}: {made.sign_ins}"))
    exercised = signed is not None and signed.status == "qualified"
    if _stand_in(body) and not exercised and port.behind in (*PROVIDERS, ports.NOT_STATED):
        found.append(("unqualified", STAND_IN))
    elif port.behind in PROVIDERS and not exercised:
        found.append(("unqualified", NOT_EXERCISED))
    statuses: list[Status] = [p["status"] for p in proofs]
    return {
        "port_ref": port.port_ref,
        "behind": _behind(port, made),
        "adapter": _adapter(port, made),
        "operations": [
            {"operation": name, "class": kind} for name, kind in sorted(port.classes.items())
        ],
        "required_proofs": list(port.required_proofs),
        "status": aggregate([*statuses, *(status for status, _ in found)]),
        "reasons": list(dict.fromkeys(reason for _, reason in found)),
        "proofs": proofs,
    }


def _basis(body: Doc, role: str | None, document: LoadedEvidence | None) -> dict[str, Any]:
    """Which evidence the proof stands on, and what the probe started for it."""
    held = body["governing_coordinates"]["evidence"][role] if role else None
    seen = document.document if document else None
    servers = cast(list[Doc], seen["servers"] if seen else [])
    return {
        "evidence": {"role": role, "digest": held["digest"]} if held else None,
        "servers": [{"name": s["name"], "version": s["version"]} for s in servers],
        "started_by_the_probe": bool(servers),
    }


def _stand_in(body: Doc) -> bool:
    bound = body["governing_coordinates"]["conformance_closure"]
    return bound["suite_binding"] == WITNESS


def _behind(port: ports.Port, made: Rebuilt) -> dict[str, Any]:
    adapter = port.adapter
    stores = [s for s in made.stores if s.port_ref == port.port_ref]
    store = stores[0] if len(stores) == 1 else None
    return {
        "kind": port.behind,
        "product_ref": adapter.product_ref if adapter else None,
        "package_manifest_digest": adapter.package_manifest_digest if adapter else None,
        "provider_binding_ref": store.provider if store else None,
        "store_document_digest": store.document_digest if store else None,
    }


def _adapter(port: ports.Port, made: Rebuilt) -> dict[str, Any]:
    """The files that answer the port, by the digest they are bound at, and who wrote them. The
    manifest names no file for a port the product answers itself."""
    if port.adapter:
        file = {"path": port.adapter.path, "sha256": port.adapter.sha256}
        return {"origin": "generated", "files": [file]}
    stores = [s for s in made.stores if s.port_ref == port.port_ref]
    held = made.declared.composition.subject_files
    files = [{"path": p, "sha256": held[p]} for s in stores for p in sorted(s.files) if p in held]
    if not files:
        return {"origin": "not_stated", "files": []}
    edited = any(s.edited(made.declared) for s in stores)
    return {"origin": "generated_then_changed" if edited else "generated", "files": files}


# ── the sign-in ──────────────────────────────────────────────────────────────


def left_open(body: Doc, made: Rebuilt) -> list[str]:
    """What is open about the package as a whole. No port carries it, so a manifest that lists no
    port would pass without a word."""
    found: list[str] = []
    if isinstance(made.sign_ins, NotDecidable):
        found.append(f"{ports.SIGN_IN_NOT_NAMED}: {made.sign_ins}")
    used = cast(list[Doc] | None, block(body)["used_by_contracts"])
    if used is None:
        found.append("a behavior contract cannot be read, so nobody knows which ports it uses")
    listed = {p.port_ref: p.operations for p in made.ports}
    for use in used or []:
        ref, operation = use["port_ref"], use["operation"]
        if ref not in listed:
            found.append(
                f"a behavior contract uses the port {ref}, which the manifest does not list"
            )
        elif listed[ref] and operation not in listed[ref]:
            # A port without operations is one the manifest does not state, and is open itself.
            found.append(
                f"a behavior contract uses {operation} of the port {ref}, not listed there"
            )
    return list(dict.fromkeys(found))


def strangers(body: Doc, made: Rebuilt) -> list[str]:
    """Sign-in ports the manifest names that the package does not have."""
    named = made.sign_ins
    return (
        []
        if isinstance(named, NotDecidable)
        else sorted({*named} - {p["port_ref"] for p in block(body)["ports"]})
    )


def sign_ins(made: Rebuilt, loaded: LoadedEvidence) -> dict[str, Result]:
    """The proof of each port the manifest names as a sign-in."""
    named = made.sign_ins
    if isinstance(named, NotDecidable):
        return {}
    if loaded.errors:
        found = Result("error", loaded.errors)
    elif loaded.document is None:
        found = Result("unqualified", (loaded.unqualified_reason or "no evidence",))
    else:
        found = _whole(loaded.document, made, named)
    if found is None and loaded.document is not None:
        judged = run_probe.judge(loaded.document, made.declared)
        return {ref: _with_its_keys(ref, r, loaded.document) for ref, r in judged.items()}
    return {
        # What the declaration leaves open stays open, whatever document is there.
        ref: Result("unqualified", (str(port),))
        if isinstance(port, NotDecidable)
        else cast(Result, found)
        for ref, port in named.items()
    }


def _with_its_keys(ref: str, result: Result, document: Doc) -> Result:
    """Who told a genuine token from a false one has read the keys, and the issuer counted that."""
    if result.status != "qualified":
        return result
    starts = [s for p in document["ports"] if p["port_ref"] == ref for s in p["starts"]]
    read = next(s["issuer_answered"] for s in starts if s["start"] == run_probe.RUNS)
    if read["metadata"] and read["keys"]:
        return result
    return Result("error", ("every token was told apart, and nobody had read the issuer's keys",))


def _whole(
    document: Doc, made: Rebuilt, named: Mapping[str, SignIn | NotDecidable]
) -> Result | None:
    """None when the document is the record of one run, as far as it came."""
    readable = [p for p in named.values() if isinstance(p, SignIn)]
    if problems := _contradictions(document, made, readable):
        return Result("error", tuple(problems))
    if absent := _absent(document, readable):
        return Result("unqualified", tuple(f"the evidence lacks {part}" for part in absent))
    return None


def _twice(names: Sequence[Any]) -> bool:
    return len(names) > len(set(names))


def _installed(installation: Doc, made: Rebuilt) -> list[str]:
    """What the run says it installed, against what the closure holds."""
    declared, listed = made.declared, installation["distributions"]
    found: list[str] = []
    if declared.lock_digest is None or declared.entrypoint is None:
        found.append("it was installed, and the closure holds no lock or no entrypoint")
    if _twice([canonical_name(d["name"]) for d in listed]):
        found.append("a distribution is recorded twice")
    present = {distribution(d["name"], d["version"]) for d in listed}
    own = declared.own_distributions()
    if installation["as_bound"] and (present - own - declared.locked or own - present):
        found.append("it says that it is installed as bound, and lists other distributions")
    return found


def _contradictions(document: Doc, made: Rebuilt, readable: Sequence[SignIn]) -> list[str]:
    """Two statements about one fact, or a statement about another port than the bound one."""
    found = _installed(document["installation"], made) if document["installation"] else []
    if document["stopped"] and any(p["starts"] for p in document["ports"]):
        found.append("the run stopped, and a port was asked")
    if _twice([p["port_ref"] for p in document["ports"]]):
        found.append("a port is recorded twice")
    if _twice([s["name"] for s in document["servers"]]):
        found.append("a server is recorded twice")
    declared = {p.port_ref: p for p in readable}
    held = made.declared.composition.subject_files
    for entry in document["ports"]:
        ref, starts = entry["port_ref"], entry["starts"]
        if ref not in declared:
            found.append(f"{ref}: the closure names no such sign-in that can be asked")
            continue
        if _twice([s["start"] for s in starts]):
            found.append(f"{ref}: a start is recorded twice")
        if any((s["outcome"] == "answered") != (s["answers"] is not None) for s in starts):
            found.append(f"{ref}: a start has answers without having answered, or the reverse")
        if any(s["outcome"] == "answered" and s["exception"] for s in starts):
            found.append(f"{ref}: a start answered everything, and an exception ended it")
        if entry["stopped"] and starts:
            found.append(f"{ref}: it could not be asked, and was asked")
        stores = [s for s in made.stores if s.port_ref == ref]
        if starts and [s.provider for s in stores] != [records.POSTGRESQL]:
            found.append(f"{ref}: it was asked, and the probe has no server for its store")
        files = [
            {"path": p, "sha256": held[p]} for s in stores for p in sorted(s.files) if p in held
        ]
        documents = [s.document_digest for s in stores] or [None]
        if (
            entry["operation"] != declared[ref].operation
            or entry["store_document_digest"] != documents[-1]
            or entry["adapter_files"] != files
            or not set(entry["behavior_contract_digests"]) <= set(made.contracts.get(ref, ()))
        ):
            found.append(f"{ref}: the evidence is about another operation, store or file")
    return found


def _absent(document: Doc, readable: Sequence[SignIn]) -> list[str]:
    entries = {p["port_ref"]: p for p in document["ports"]}
    found = [f"the port {p.port_ref}" for p in readable if p.port_ref not in entries]
    asked = [p for p in entries.values() if p["starts"]]
    if asked and document["installation"] is None:
        found.append("the installation")
    names = {s["name"] for s in document["servers"]}
    if asked:
        found += [f"the server {name}" for name in SERVERS if name not in names]
    found += [
        f"the behavior contract of {p['port_ref']}"
        for p in asked
        if not p["behavior_contract_digests"]
    ]
    return found
