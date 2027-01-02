"""The evidence documents of a service by role: the exact text the caller bound, in the receipt.

The text and not the parsed document, because a digest over bytes can be checked again only on those
bytes. A file that is not the bound one, or is no text, gives no receipt: there is nothing to embed.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final, cast

from l9_conformance.composed import ports
from l9_conformance.digests import sha256_bytes, sha256_canonical
from l9_conformance.qualifiers import service_run
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput, LoadedEvidence
from l9_conformance.receipt import ReceiptInvalid
from l9_conformance.sign_in.run_probe import EVIDENCE_SCHEMA as SIGN_IN_SCHEMA

SERVICE_RUN: Final = "service_run"
SIGN_IN: Final = "sign_in"
PORT_CALLS: Final = "port_calls"
SCHEMAS: Final[Mapping[str, tuple[str, Path]]] = {
    SERVICE_RUN: (service_run.INPUT_SCHEMA_REF, service_run.INPUT_SCHEMA_PATH),
    SIGN_IN: (
        SIGN_IN_SCHEMA,
        service_run.INPUT_SCHEMA_PATH.with_name("sign-in-evidence-1.schema.json"),
    ),
}

Doc = Mapping[str, Any]


class EvidenceRefused(ValueError):
    """What the caller bound cannot be embedded."""


def embedded(role: str, bound: EvidenceInput | None) -> dict[str, Any] | None:
    if bound is None:
        return None
    if bound.digest is None:
        raise EvidenceRefused(f"{role}: the evidence is not bound by a digest")
    try:
        data = bound.path.read_bytes()
        text = data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EvidenceRefused(f"{role}: {type(exc).__name__}") from exc
    if sha256_bytes(data) != bound.digest:
        raise EvidenceRefused(f"{role}: the file is not the bound one")
    return {"schema_ref": SCHEMAS[role][0], "digest": bound.digest, "text": text}


def loaded(role: str, body: Doc, work: Path) -> LoadedEvidence:
    """The embedded document, read as any evidence is read."""
    held = cast(Doc | None, body["governing_coordinates"]["evidence"][role])
    ref, schema = SCHEMAS[role]
    if held is None:
        return service_run.load_document(None, ref, schema)
    path = work / f"{role}.json"
    path.write_bytes(held["text"].encode("utf-8"))
    return service_run.load_document(EvidenceInput(path, held["digest"]), ref, schema)


def check(body: Doc) -> None:
    held = cast(Doc, body["governing_coordinates"]["evidence"])
    for role in SCHEMAS:
        if held[role] and sha256_bytes(held[role]["text"].encode("utf-8")) != held[role]["digest"]:
            raise ReceiptInvalid(f"evidence {role}: the text is not the one its digest names")
    if held[PORT_CALLS]["digest"] != sha256_canonical(held[PORT_CALLS]["cases"]):
        raise ReceiptInvalid(f"evidence {PORT_CALLS}: the digest is not the one of its cases")


# ── the calls of the ports, as the guard of each case recorded them ──────────


def port_calls(outcomes: Sequence[tuple[str, ports.PortCalls | None]]) -> dict[str, Any]:
    cases = [{"case_id": case, "record": _record(calls)} for case, calls in outcomes]
    return {"digest": sha256_canonical(cases), "cases": cases}


def _record(calls: ports.PortCalls | None) -> dict[str, Any] | None:
    """In the form the guard writes, which :func:`ports.read_calls` checks."""
    if calls is None:
        return None
    return {
        "watched": calls.unwatched is None,
        "python": calls.unwatched,
        "disturbed": calls.problem,
        "operations": [
            {
                "port_ref": o.port_ref,
                "operation": o.operation,
                "started": o.started,
                "raised": o.raised,
                "returned": [
                    {"outcome": r.outcome, "reached": r.reached, "calls": r.calls}
                    for r in o.returned
                ],
            }
            for o in calls.operations
        ],
    }


def cases(body: Doc, known: Sequence[ports.Port], work: Path) -> list[ports.Case]:
    """Every case with its verdict and its record of calls, read again."""
    judged = [c for o in body["observation_or_outcome"]["obligations"] for c in o["cases"]]
    ran = body["verification_basis"]["case_records"]
    held = body["governing_coordinates"]["evidence"][PORT_CALLS]["cases"]
    names = [[str(c["case_id"]) for c in cases_] for cases_ in (judged, ran, held)]
    if not names[0] == names[1] == names[2]:
        raise ReceiptInvalid("the calls of the ports are not recorded for exactly the cases run")
    return [
        ports.Case(
            case["case_id"],
            case["verdict"],
            _calls(case, record, entry["record"], known, work),
        )
        for case, record, entry in zip(judged, ran, held, strict=True)
    ]


def _denied(record: Doc) -> str | None:
    """Two statements of one record of which :func:`ports.read_calls` reads only the first."""
    if record["watched"] != (record["python"] is None):
        return "the record says that the case was watched, and that its Python cannot be"
    if not record["watched"] and (record["operations"] or record["disturbed"] is not None):
        return "the record says that the case was not watched, and what was seen"
    for operation in record["operations"]:
        groups = [(r["outcome"], r["reached"]) for r in operation["returned"]]
        if len(set(groups)) < len(groups):
            return "the record counts the same calls twice"
    return None


def _calls(
    case: Doc, ran: Doc, record: Doc | None, known: Sequence[ports.Port], work: Path
) -> ports.PortCalls | None:
    if record is None:
        return None
    if problem := _denied(record):
        return ports.PortCalls(problem=problem)
    path = work / f"{PORT_CALLS}.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    calls = ports.read_calls(path, known)
    owner = {p.port_ref: p.adapter.product_ref for p in known if p.adapter}
    reached = {
        owner[o.port_ref]
        for o in calls.operations
        if any(r.reached and r.calls for r in o.returned)
    }
    # Only a case that came to a verdict has its imports read.
    if case["verdict"] in ("pass", "fail") and (strange := reached - set(ran["loaded_packages"])):
        return ports.PortCalls(
            problem=f"a call reached {sorted(strange)}, which the case never imported"
        )
    return calls
