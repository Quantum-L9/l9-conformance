"""Whether sign-in evidence is the record of one run: what it lacks, and where it denies itself.

What is missing leaves the proof ``unqualified``. Two statements that cannot both hold are an
``error``, as answers that are not whole are. A credential that was let in is ``failed`` before
either, and so a fact that is recorded twice is read twice (:func:`run_probe.judge`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from l9_conformance.service import rules
from l9_conformance.service.coherence import distributions, twice, unfounded
from l9_conformance.service.declared import Declared
from l9_conformance.service.run_probe import Stopped
from l9_conformance.sign_in import records
from l9_conformance.sign_in.declaration import SignIn

SERVERS: Final = ("postgresql", "l9-conformance/sign-in-issuer")

Doc = Mapping[str, Any]


def denied(evidence: Doc, entry: Doc, port: SignIn, declared: Declared) -> list[str]:
    """What the document says twice, or against itself or the closure, about this port."""
    found = [f"{ref} is recorded twice" for ref in twice(p["port_ref"] for p in evidence["ports"])]
    found += [f"the server {name} is recorded twice" for name in twice(_servers(evidence))]
    starts = entry["starts"]
    found += [f"the start {which} is recorded twice" for which in twice(s["start"] for s in starts)]
    for start in starts:
        if start["outcome"] == "answered" and start["exception"] is not None:
            found.append(f"the start {start['start']} is recorded as answered and as failed")
    if not starts:
        return found
    found += unfounded(declared)
    if twice(entry["behavior_contract_digests"]):
        found.append("a behavior contract is recorded twice")
    if evidence["installation"]:
        found += _installation(evidence["installation"], declared)
    if entry["operation"] != port.operation:
        found.append("it was asked through another operation than the declared one")
    for name, (recorded, bound) in _about(entry, port, declared).items():
        if recorded and recorded != bound:
            found.append(f"{name} is not the bound one")
    return found


def missing(evidence: Doc, entry: Doc, port: SignIn, declared: Declared) -> list[str]:
    """What a run that asked this port would have written, and the document lacks."""
    if not entry["starts"]:
        return []
    found: list[str] = []
    if evidence["installation"] is None:
        found.append("nothing says what was installed")
    names = _servers(evidence)
    found += [f"nothing says which {name} was started" for name in SERVERS if name not in names]
    for name, (recorded, _) in _about(entry, port, declared).items():
        if not recorded:
            found.append(f"nothing says what {name} is")
    for stopped in (evidence["stopped"], entry["stopped"]):
        if stopped:
            found.append(f"it is recorded as stopped at {rules.why(stopped)}")
    return found


def _servers(evidence: Doc) -> list[str]:
    return [s["name"] for s in evidence["servers"]]


def _about(entry: Doc, port: SignIn, declared: Declared) -> dict[str, tuple[Any, Any]]:
    """What the proof is about: as recorded, and as the closure binds it."""
    stores = [s for s in records.realized(declared) if s.port_ref == port.port_ref]
    store = stores[0] if len(stores) == 1 else None
    recorded = {*entry["behavior_contract_digests"]}
    return {
        "the behavior contract": (recorded, _contracts(port, declared, recorded)),
        "the store document": (
            entry["store_document_digest"],
            store and store.document_digest,
        ),
        "a file of the store": (entry["adapter_files"], store.held(declared) if store else []),
    }


def _contracts(port: SignIn, declared: Declared, recorded: set[str]) -> set[str]:
    """Those that state the operation. A reader who has no more than what a receipt says of the
    closure knows no behavior, and has nothing to compare with."""
    if records.BEHAVIOR not in records.emission(declared):
        return recorded
    try:
        return {*records.operation_of(port, declared).contracts}
    except Stopped:
        return set()


def _installation(installation: Doc, declared: Declared) -> list[str]:
    found = distributions(installation)
    strange = rules.Findings()
    rules.present(installation, declared, strange)
    if installation["as_bound"] and strange.wrong:
        found.append("it is recorded as what is bound, and its distributions are others")
    return found
