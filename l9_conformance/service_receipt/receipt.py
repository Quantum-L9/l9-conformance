"""Receipt @6: what a run establishes about a service, and how all of it is derived again (ADR-008).

NOT IN EFFECT. Whether a receipt of this form may let a service be born is the owner's decision.

:func:`derived` is the only source of every status. The run calls it to seal a receipt, and
:func:`verify_body` calls it on the sealed one and compares.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final, cast

from l9_conformance import closure
from l9_conformance.composed import authority
from l9_conformance.digests import sha256_bytes, sha256_file
from l9_conformance.qualifiers import service_run
from l9_conformance.qualifiers.runtime_evidence import LoadedEvidence
from l9_conformance.receipt import (
    BIRTH_GATE_RULE_COVERAGE,
    SCHEMA_ID_V6,
    SCHEMA_V6_PATH,
    ReceiptInvalid,
    composed_gate,
    finalize,
    verify_receipt,
)
from l9_conformance.runner import CaseOutcome
from l9_conformance.service import rules
from l9_conformance.service.declared import Declared, load
from l9_conformance.service_receipt import code_digest, evidence, facts, pins, settle

Doc = Mapping[str, Any]
EXTERNAL: Final = "external_runtime_evidence"
RULE: Final = "l9-conformance/birth-gate/service@2"
# A receipt names its rule and the digest of this text, so that another rule is another name and
# no receipt that was sealed under this one changes. service@1 did not ask for the pinned cases. It
# was never in effect, and no receipt under it is read.
RULES: Final[Mapping[str, str]] = {
    RULE: BIRTH_GATE_RULE_COVERAGE
    + "; and evidence_grade is canonical; and every conformance class the archetype requires has a "
    "bound profile of that class that declares an obligation; and every open evidence obligation a "
    "bound profile declares is qualified; and every consumed package was imported from its bound "
    "bytes and has its own birth-passable receipt; and every port has every proof it needs "
    "qualified, and every sign-in the package manifest names is a port of the package; and the "
    "manifest says which port is the sign-in, and lists every operation of a port that a bound "
    "behavior contract uses; and every "
    "bound profile is in the admitted ledger of the recorded Foundation release the service was "
    "compiled at; and for every bound profile the cases of the run are the one set that the "
    "catalog inside the package reading the receipt pins for exactly this product, that catalog "
    "being the newest this repository published, and the run took them from one it published; "
    "and every evidence document can be read and says that the service is not a synthetic one"
}
SYNTHETIC: Final = (
    "the evidence says that the service is synthetic, so it says nothing of a product"
)
DISAGREE: Final = "the evidence documents do not agree whether the service is synthetic"
UNMARKED: Final = "no evidence document says whether the service is synthetic"


# ── what follows from a body ─────────────────────────────────────────────────


def derived(body: Doc) -> dict[str, Any]:
    """Every status of the outcome that stands on embedded evidence."""
    with facts.rebuilt(body) as made:
        documents = {role: evidence.loaded(role, body, made.work) for role in evidence.SCHEMAS}
        for role, loaded in documents.items():
            if loaded.document and loaded.document["subject"] != rules.subject(made.declared):
                raise ReceiptInvalid(f"evidence {role}: it is about another closure")
        return {
            "qualifications": _qualifications(body, made, documents[evidence.SERVICE_RUN]),
            "ports": settle.results(body, made, documents),
            "strange_sign_ins": settle.strangers(body, made),
            "left_open": settle.left_open(body, made),
            "synthetic": _synthetic(documents),
        }


def _qualifications(body: Doc, made: facts.Rebuilt, loaded: LoadedEvidence) -> list[dict[str, Any]]:
    """R1 to R5. R1 takes the place a dependency's installation evidence has."""
    return [
        record
        for obligation in body["observation_or_outcome"]["obligations"]
        if obligation["verification_class"] == EXTERNAL
        for record in service_run.qualify_obligation(
            obligation,
            declared=made.declared,
            loaded=loaded,
            law_statements=body["governing_coordinates"]["law_statements"],
        )
    ]


def _synthetic(documents: Mapping[str, LoadedEvidence]) -> dict[str, bool | None]:
    """What each document says of it. Null: there is none, or it could not be read."""
    return {
        role: bool(loaded.document["synthetic"]) if loaded.document else None
        for role, loaded in documents.items()
    }


def birth_gate(body: Doc) -> dict[str, Any]:
    """The gate of a service. It reads statuses; :func:`verify_body` derives each of them again."""
    gate = composed_gate(body)
    outcome = cast(Doc, body["observation_or_outcome"])
    reasons = cast(list[str], gate["reasons"])
    for port in outcome["ports"]:
        if port["status"] != "qualified":
            reasons += [f"port {port['port_ref']}: {reason}" for reason in port["reasons"]]
    reasons += [
        f"the package manifest names the sign-in {ref}, which is no port of the package"
        for ref in outcome["strange_sign_ins"]
    ]
    reasons += outcome["left_open"]
    reasons += _not_admitted(body)
    reasons += pins.problems(body)
    held = body["governing_coordinates"]["evidence"]
    reasons += [
        f"evidence {role}: nobody can read whether it says that the service is synthetic"
        for role, mark in outcome["synthetic"].items()
        if mark is None and held[role] is not None
    ]
    marks = {mark for mark in outcome["synthetic"].values() if mark is not None}
    if True in marks:
        reasons.append(SYNTHETIC)
    if len(marks) > 1:
        reasons.append(DISAGREE)
    if not marks:
        reasons.append(UNMARKED)
    rule = {"name": RULE, "digest": sha256_bytes(RULES[RULE].encode())}
    return {**gate, "birth_passable": not reasons, "rule": rule}


def _not_admitted(body: Doc) -> list[str]:
    """Each bound profile the release record does not hold for the release of this service."""
    coordinates = body["governing_coordinates"]
    canonical = coordinates["canonical_authority"]
    here = authority.release_at(f"{canonical['repository']}@{canonical['revision']}")
    found: list[str] = []
    for profile in coordinates["profiles"]:
        ref, digest = profile["ref"], profile["digest"]
        holders = [
            r for r in authority.releases().values() if r.conformance_profiles.get(ref) == digest
        ]
        if not holders:
            found.append(f"profile {ref} is in the ledger of no recorded Foundation release")
        elif here not in holders:
            versions = ", ".join(sorted(r.version for r in holders))
            found.append(
                f"profile {ref} is admitted by {versions}, and not by the release the service was "
                "compiled at"
            )
    return found


# ── the run's side ───────────────────────────────────────────────────────────


def sealed(
    body: dict[str, Any],
    outcomes: Sequence[CaseOutcome],
    declared: Declared,
    documents: Mapping[str, dict[str, Any] | None],
    statements: Mapping[str, str],
    catalog_index_digest: str,
) -> dict[str, Any]:
    """Receipt @6 from the body the runner made for @4."""
    coordinates, outcome = body["governing_coordinates"], body["observation_or_outcome"]
    external: set[str] = {
        str(law["law_ref"])
        for o in outcome["obligations"]
        if o["verification_class"] == EXTERNAL
        for law in cast(list[Doc], o.get("governing_laws") or [])
    }
    body["schema"] = SCHEMA_ID_V6
    body["producer_identity"] |= {
        "receipt_schema_digest": sha256_file(SCHEMA_V6_PATH),
        "service_code_digest": code_digest(),
    }
    coordinates |= {
        "catalog_index_digest": catalog_index_digest,
        "service": facts.stated(declared),
        "law_statements": {ref: statements[ref] for ref in sorted(external & set(statements))},
        "evidence": {
            **documents,
            evidence.PORT_CALLS: evidence.port_calls([(o.case_id, o.port_calls) for o in outcomes]),
        },
    }
    del outcome["runtime"]
    static = [q for q in outcome["qualifications"] if q["verification_class"] != EXTERNAL]
    found = derived(body)
    outcome |= {**found, "qualifications": [*static, *found["qualifications"]]}
    outcome["birth_gate"] = birth_gate(body)
    return finalize(body)


# ── verification ─────────────────────────────────────────────────────────────


def verify_body(receipt: Doc) -> None:
    """Derive every status again from the embedded evidence and the stated facts, and compare. The
    gate was compared before this, from the recorded statuses; here those turn out to be derived."""
    facts.check(receipt)
    evidence.check(receipt)
    outcome = cast(Doc, receipt["observation_or_outcome"])
    found = derived(receipt)
    recorded = [q for q in outcome["qualifications"] if q["verification_class"] == EXTERNAL]
    if [_comparable(q) for q in recorded] != [_comparable(q) for q in found["qualifications"]]:
        raise ReceiptInvalid("a qualification does not follow from the embedded evidence")
    for key in ("ports", "strange_sign_ins", "left_open", "synthetic"):
        if outcome[key] != found[key]:
            raise ReceiptInvalid(f"{key}: not what follows from the embedded evidence")


def _comparable(record: Doc) -> dict[str, Any]:
    """A record without the digests of the code that made it: a later version has others. That
    ``evidence_digest`` is the one of the evidence was checked with every other record."""
    made_by = {**record["qualifier"], "code_digest": None}
    judged = {k: v for k, v in record["evidence"].items() if k != "rules_digest"}
    return {**record, "qualifier": made_by, "evidence": judged, "evidence_digest": None}


def verify_with_closure(receipt: Doc, closure_path: Path) -> None:
    """Verify a receipt, then read the facts it states again from the closure it is about. A
    receipt alone cannot show that they are the closure's."""
    verify_receipt(receipt)
    declared = load(closure_path)
    exact = receipt["exact_subject_ref"]
    about = (exact["package"]["manifest_digest"], exact["subject"]["manifest_digest"])
    if about != (declared.composition.package.manifest_digest, declared.subject_manifest_digest):
        raise ReceiptInvalid("the receipt is about another closure")
    if facts.stated(declared) != facts.block(receipt):
        raise ReceiptInvalid("the service facts are not those of the closure")
    declares = {
        s.profile_ref: {"ref": s.ref, "digest": s.digest}
        for s in closure.load(closure_path).fixture_case_sets
    }
    for entry in receipt["governing_coordinates"]["profile_coverage"]:
        if entry.get("product_fixture_set") != declares.get(entry["ref"]):
            raise ReceiptInvalid(f"{entry['ref']}: the pinned cases are not those of the closure")
