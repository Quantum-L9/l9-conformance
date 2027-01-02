"""Service-run qualifier: what one observed run says about a service (ADR-005).

The evidence is an ``l9-conformance/service-run-evidence@1`` document, written outside the fixture
harness by :mod:`l9_conformance.service.run_probe`. The expectation is what the bound closure
declares (:mod:`l9_conformance.service.declared`). The ends of R1 to R5 come from
:func:`l9_conformance.service.rules.judge`; the criteria say which rule judges which law. Nothing
of a rule is repeated here.

================  ==============================================================
met               ``qualified``
broken            ``failed``, with every finding
not decidable     ``unqualified``, with every reason
no evidence       ``unqualified``; so is a document that lacks a part of the run
not usable        ``error``: unreadable, about another closure, or contradictory
================  ==============================================================

Receipt @6 alone calls this, and that is a draft (ADR-008). Under receipt @4 these obligations stay
``unqualified``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Final, cast

from l9_conformance.closure import SUBJECT_SERVICE
from l9_conformance.digests import canonical_json, file_set_digest, sha256_canonical, sha256_file
from l9_conformance.qualifiers import (
    PACKAGE_DIR,
    QualificationInvalid,
    code_digest,
    derive_status,
    evidence_digest,
)
from l9_conformance.qualifiers.runtime_evidence import (
    Criteria,
    CriteriaInvalid,
    EvidenceInput,
    LoadedEvidence,
    load_bound,
    read_criteria,
)
from l9_conformance.service import declared as declarations
from l9_conformance.service import rules
from l9_conformance.service.declared import Declared

QUALIFIER_ID: Final = "l9-conformance/qualifier/service-run@1"
CRITERIA_SCHEMA: Final = "l9-conformance/service-run-criteria@1"
VERIFICATION_CLASS: Final = "external_runtime_evidence"
INPUT_SCHEMA_REF: Final = "l9-conformance/service-run-evidence@1"
INPUT_SCHEMA_PATH: Final = PACKAGE_DIR.parent / "schemas" / "service-run-evidence-1.schema.json"
# (criteria ref, package-relative path, pinned sha256 of the file bytes)
CRITERIA: Final = (
    "l9-conformance/service-run-criteria/service@1",
    "criteria/service-run-service-1.yaml",
    "sha256:d9cc3d28cc1cd642a58878c13129c4ae429dc9ceea5ed851072b156d868e5aff",
)

Doc = Mapping[str, Any]


class _Contradictory(ValueError):
    """The document says two things about one fact, or names a request the closure does not hold."""


def load_input(evidence: EvidenceInput | None) -> LoadedEvidence:
    return load_document(evidence, INPUT_SCHEMA_REF, INPUT_SCHEMA_PATH)


def load_document(evidence: EvidenceInput | None, ref: str, schema: Path) -> LoadedEvidence:
    loaded = load_bound(evidence, ref, schema)
    try:
        canonical_json([loaded.document, loaded.errors])
    except ValueError:
        # A lone surrogate is JSON and no text: no record could quote it or be digested.
        problem = "runtime evidence holds text that is not Unicode"
        return replace(loaded, document=None, errors=(problem,))
    return loaded


def load_criteria() -> Criteria:
    return read_criteria(
        CRITERIA, CRITERIA_SCHEMA, ("product_kind", SUBJECT_SERVICE), frozenset(rules.RULES)
    )


def rules_digest() -> str:
    """Digest of the code the ends follow from; :func:`code_digest` covers the qualifiers only."""
    files = [Path(str(module.__file__)) for module in (rules, declarations)]
    return file_set_digest([{"path": p.name, "sha256": sha256_file(p)} for p in files])


# ── is the document the record of a whole run ────────────────────────────────


def _absent(seen: Doc) -> list[str]:
    """The parts a run writes as far as it came, and this document lacks. Without one of them
    nothing was seen that a rule could judge, and the rules take a whole document for granted."""
    installation, start = seen["installation"], seen["start"]
    if installation and installation["outcome"] == "failed":
        return [] if installation["failure"] else ["the failure of the installation"]
    if seen["stopped"]:
        return []
    if not installation:
        return ["the installation"]
    if not start:
        return ["the start"]
    if start["outcome"] != "serving":
        return []
    answers = {"health": "/health", "ready": "/ready", "stop": "the stop"}
    return [name for part, name in answers.items() if not seen[part]]


def _contradictions(document: Doc, declared: Declared) -> list[str]:
    """Judging either of two statements about one fact would settle silently which one holds."""
    seen = cast(Doc, document["observation"])
    requests = cast(list[Doc], document["valid_requests"])
    packages = cast(list[Doc], (seen["installation"] or {"packages": []})["packages"])
    facts: dict[str, list[Any]] = {
        "a question": [(q["surface"], q["asked"]) for q in seen["questions"]],
        "a valid request": [r["surface"] for r in requests],
        "a start without a variable": [w["name"] for w in seen["without_variable"]],
        "a package": [p["product_ref"] for p in packages],
        "an installed file": [(p["product_ref"], f["path"]) for p in packages for f in p["files"]],
    }
    problems = [f"{w} is recorded twice" for w, said in facts.items() if len(said) > len(set(said))]
    bound = {
        r["surface"]
        for r in requests
        if declared.cases.get((r["case"], r["call"]), (None,))[0] == r["surface"]
    }
    return problems + [
        f"{surface}: the valid request is no call of the bound suite"
        for surface, asked in facts["a question"]
        if asked == "valid_credential" and surface not in bound
    ]


# ── judgement ────────────────────────────────────────────────────────────────


def _evidence(
    statement: str | None, loaded: LoadedEvidence, errors: list[str] | None = None
) -> dict[str, Any]:
    document = loaded.document
    return {
        "statement_digest": sha256_canonical(statement) if statement is not None else None,
        "input": dict(loaded.coordinates) if loaded.coordinates else None,
        "producer": dict(document["producer"]) if document else None,
        "toolchain": dict(document["toolchain"]) if document else None,
        # Whether the service is a made-up one; null when no document could be read.
        "synthetic": document["synthetic"] if document else None,
        "rules_digest": rules_digest(),
        "rules": [],
        "findings": [],
        "undecided": [],
        "errors": list(errors or []),
    }


def _ends(document: Doc, declared: Declared) -> dict[str, rules.Ended]:
    if document["subject"] != rules.subject(declared):
        raise rules.EvidenceOfAnother("the evidence names another subject than the closure")
    if problems := _contradictions(document, declared):
        raise _Contradictory("; ".join(problems))
    if absent := _absent(document["observation"]):
        reasons = tuple(f"the evidence lacks {part}" for part in absent)
        return dict.fromkeys(rules.RULES, rules.Ended("not_decidable", reasons))
    ends = rules.judge(document, declared)
    if declared.surfaces:
        return ends
    # A rule about every surface is met by none. Nobody was asked anything, so nothing is met.
    unasked = rules.Ended("not_decidable", ("the closure declares no surface to ask",))
    return {rule: unasked if ended.end == "met" else ended for rule, ended in ends.items()}


def _judge(
    ref: str, statement: str | None, law: Doc, declared: Declared, loaded: LoadedEvidence
) -> tuple[dict[str, Any], str]:
    problem: str | None = None
    ends: dict[str, rules.Ended] = {}
    if statement != law["statement"]:
        problem = f"{ref}: law statement is not the statement the criteria bind"
    elif loaded.errors:
        problem = "; ".join(loaded.errors)
    elif loaded.document is None:
        return _evidence(statement, loaded), loaded.unqualified_reason or "no evidence"
    else:
        try:
            ends = _ends(loaded.document, declared)
        except (rules.EvidenceOfAnother, _Contradictory) as exc:
            problem = str(exc)
    if problem is not None:
        return _evidence(statement, loaded, [problem]), problem
    evidence = _evidence(statement, loaded)
    for rule in cast(list[Doc], law["rules"]):
        ended = ends[rule["kind"]]
        kept = {"broken": "findings", "not_decidable": "undecided"}.get(ended.end)
        if kept:
            evidence[kept] += [{"rule_id": rule["id"], "detail": r} for r in ended.reasons]
    if evidence["findings"] or not evidence["undecided"]:
        # Only now was the law judged. Listed beside an undecided rule, these would read as met.
        evidence["rules"] = [{"id": r["id"], "kind": r["kind"]} for r in law["rules"]]
        findings = len(evidence["findings"])
        return evidence, f"{len(law['rules'])} rule(s) judged; {findings or 'no'} finding(s)"
    return evidence, "; ".join(u["detail"] for u in evidence["undecided"])


def qualify_obligation(
    obligation: Doc,
    *,
    declared: Declared,
    loaded: LoadedEvidence,
    law_statements: Mapping[str, str],
) -> list[dict[str, Any]]:
    """One record per governing law. ``declared`` is read from the closure the run binds."""
    laws = cast(list[Doc], obligation.get("governing_laws") or [])
    criteria: Criteria | None = None
    broken: str | None = None
    try:
        criteria = load_criteria()
    except CriteriaInvalid as exc:
        broken = str(exc)
    out: list[dict[str, Any]] = []
    for ref in [str(law["law_ref"]) for law in laws] or [None]:
        statement = law_statements.get(ref) if ref else None
        entry = criteria.laws.get(ref) if criteria and ref else None
        if ref is None:
            evidence, detail = _evidence(None, loaded), "obligation is not mapped to a law"
        elif broken is not None:
            evidence, detail = _evidence(statement, loaded, [broken]), broken
        elif entry is None:
            evidence = _evidence(statement, loaded)
            detail = f"l9-conformance publishes no service-run criteria for {ref}"
        else:
            evidence, detail = _judge(ref, statement, entry, declared, loaded)
        cited = criteria if ref is not None else None
        out.append(
            {
                "obligation_id": str(obligation["obligation_id"]),
                "law_ref": ref,
                "verification_class": VERIFICATION_CLASS,
                "qualifier": {
                    "id": QUALIFIER_ID,
                    "code_digest": code_digest(),
                    "criteria_ref": cited.ref if cited else None,
                    "criteria_digest": cited.digest if cited else None,
                },
                "status": derive_status(evidence),
                "detail": detail,
                "evidence": evidence,
                "evidence_digest": evidence_digest(evidence),
            }
        )
    return out


def check_record(record: Doc, obligation: Doc, receipt: Doc) -> None:
    """The record's own form. Receipt @6 holds the evidence, and there the whole record is derived
    again (:mod:`l9_conformance.service_receipt.receipt`)."""
    oid = str(record["obligation_id"])
    if record["qualifier"]["id"] != QUALIFIER_ID:
        raise QualificationInvalid(f"{oid}: unknown qualifier {record['qualifier']['id']}")
    if record["status"] != derive_status(record["evidence"]):
        raise QualificationInvalid(f"{oid}: recorded status is not derived from its evidence")
