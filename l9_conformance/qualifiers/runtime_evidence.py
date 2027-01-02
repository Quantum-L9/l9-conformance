"""External-runtime-evidence qualifier: judge externally produced, digest-bound observations.

Quantum-L9/.github v3.48.0 ``semantics/fixture_ir.schema.yaml`` ``verification_classes``:
``external_runtime_evidence`` — "The law is proven only by evidence produced outside the
fixture harness (for example production telemetry)." Such evidence reaches the runner only as
an ``l9-conformance/runtime-evidence@1`` document (``schemas/runtime-evidence-1.schema.json``)
whose sha256 the caller binds. The qualifier reads it only when that binding exists and holds.
It then checks the evidence's subject and law statement against the run's, and judges the
observations against l9-conformance's own pinned criteria (``criteria/runtime-evidence-*.yaml``).

Absent or unbound evidence leaves the obligation ``unqualified``, never defaulted. Tampered,
malformed, mismatched or insufficient evidence is an ``error``. An attempt that outlives its
budget is a ``failed`` finding.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, Final, cast

import yaml
from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from l9_conformance.digests import sha256_bytes, sha256_canonical
from l9_conformance.qualifiers import (
    PACKAGE_DIR,
    QualificationInvalid,
    code_digest,
    derive_status,
    evidence_digest,
)

QUALIFIER_ID: Final = "l9-conformance/qualifier/runtime-evidence@1"
CRITERIA_SCHEMA: Final = "l9-conformance/runtime-evidence-criteria@1"
VERIFICATION_CLASS: Final = "external_runtime_evidence"
INPUT_SCHEMA_REF: Final = "l9-conformance/runtime-evidence@1"
INPUT_SCHEMA_PATH: Final = PACKAGE_DIR.parent / "schemas" / "runtime-evidence-1.schema.json"
RULE_KINDS: Final = frozenset({"minimum_governed_attempts", "attempts_end_within_budget"})

# product_ref -> (criteria ref, package-relative path, pinned sha256 of the file bytes).
CRITERIA: Final[Mapping[str, tuple[str, str, str]]] = {
    "l9.state": (
        "l9-conformance/runtime-evidence-criteria/authoritative-state@1",
        "criteria/runtime-evidence-authoritative-state-1.yaml",
        "sha256:a77c489f0541a61e360e796614c662a79dbc333d8fb4b29dde5bc7986ce8fdcc",
    ),
}


class CriteriaInvalid(ValueError):
    """A packaged criteria file does not match its pin or is malformed."""


@dataclass(frozen=True)
class EvidenceInput:
    """A runtime-evidence file and the sha256 the caller binds it to (None: unbound)."""

    path: Path
    digest: str | None


@dataclass(frozen=True)
class LoadedEvidence:
    """The outcome of reading one bound evidence input, shared by every obligation."""

    coordinates: dict[str, Any] | None
    document: Mapping[str, Any] | None
    errors: tuple[str, ...]
    unqualified_reason: str | None


@dataclass(frozen=True)
class Criteria:
    ref: str
    digest: str
    laws: Mapping[str, Mapping[str, Any]]


def input_schema_digest() -> str:
    return sha256_bytes(INPUT_SCHEMA_PATH.read_bytes())


@cache
def _input_validator(path: Path = INPUT_SCHEMA_PATH) -> Draft202012Validator:
    schema = json.loads(path.read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def input_schema_errors(document: Any, path: Path = INPUT_SCHEMA_PATH) -> list[str]:
    raw: list[ValidationError] = list(
        _input_validator(path).iter_errors(document)  # pyright: ignore[reportUnknownMemberType]
    )
    ordered = sorted(raw, key=lambda e: [str(p) for p in e.absolute_path])
    return [
        f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in ordered
    ]


@cache
def load_criteria(product_ref: str) -> Criteria | None:
    entry = CRITERIA.get(product_ref)
    if entry is None:
        return None
    return read_criteria(entry, CRITERIA_SCHEMA, ("product_ref", product_ref), RULE_KINDS)


def read_criteria(
    entry: tuple[str, str, str], schema: str, applies_to: tuple[str, str], kinds: frozenset[str]
) -> Criteria:
    """A pinned criteria file: its bytes, id, the subject it applies to and its rules."""
    ref, rel, pinned = entry
    path = PACKAGE_DIR.joinpath(*rel.split("/"))
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise CriteriaInvalid(f"criteria {ref} unreadable: {exc}") from exc
    if sha256_bytes(data) != pinned:
        raise CriteriaInvalid(f"criteria {ref} bytes do not match the pinned digest {pinned}")
    document = yaml.safe_load(data)
    if not isinstance(document, Mapping):
        raise CriteriaInvalid(f"criteria {ref} is not a mapping")
    doc = cast(Mapping[str, Any], document)
    if doc.get("schema") != schema or doc.get("id") != ref:
        raise CriteriaInvalid(f"criteria {ref}: schema/id mismatch")
    if doc.get(applies_to[0]) != applies_to[1]:
        raise CriteriaInvalid(f"criteria {ref}: {applies_to[0]} is not {applies_to[1]}")
    laws: dict[str, Mapping[str, Any]] = {}
    for raw in cast(list[Any], doc.get("laws") or []):
        if not isinstance(raw, Mapping):
            raise CriteriaInvalid(f"criteria {ref}: law entry is not a mapping")
        law = cast(Mapping[str, Any], raw)
        rules = cast(list[Any], law.get("rules") or [])
        if not isinstance(law.get("law_ref"), str) or not isinstance(law.get("statement"), str):
            raise CriteriaInvalid(f"criteria {ref}: law entry needs law_ref and statement")
        if not rules or any(
            not isinstance(r, Mapping) or cast(Mapping[str, Any], r).get("kind") not in kinds
            for r in rules
        ):
            raise CriteriaInvalid(f"criteria {ref} {law['law_ref']}: invalid rules")
        laws[str(law["law_ref"])] = law
    return Criteria(ref=ref, digest=pinned, laws=laws)


# ── input ──────────────────────────────────────────────────────────────────


def load_input(evidence: EvidenceInput | None) -> LoadedEvidence:
    """The run's runtime evidence (:func:`load_bound`) with a readable collection window."""
    loaded = load_bound(evidence, INPUT_SCHEMA_REF, INPUT_SCHEMA_PATH)
    if loaded.document is None:
        return loaded
    collection = cast(Mapping[str, Any], loaded.document["collection"])
    window = _collection_window_error(str(collection["from"]), str(collection["to"]))
    if window is not None:
        return LoadedEvidence(loaded.coordinates, None, (window,), None)
    return loaded


class _Ambiguous(ValueError):
    """The text says two things in one place, or says what JSON cannot."""


def strict_json(text: str) -> Any:
    """JSON whose every statement is read. ``json.loads`` keeps the last of two members of one name
    and drops the first without a word, and takes ``NaN`` and ``Infinity``, which are no JSON."""

    def members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        if len(held := dict(pairs)) < len(pairs):
            raise _Ambiguous("names a member twice in one object")
        return held

    def constant(_: str) -> Any:
        raise _Ambiguous("holds a number that is not JSON")

    return json.loads(text, object_pairs_hook=members, parse_constant=constant)


def load_bound(
    evidence: EvidenceInput | None, schema_ref: str, schema_path: Path
) -> LoadedEvidence:
    """Read an evidence file only when it is bound and its bytes match the binding."""
    if evidence is None:
        return LoadedEvidence(None, None, (), "no runtime evidence input is bound to the run")
    coordinates: dict[str, Any] = {
        "schema_ref": schema_ref,
        "schema_digest": sha256_bytes(schema_path.read_bytes()),
        "bound_digest": evidence.digest,
        "digest": None,
    }
    if evidence.digest is None:
        return LoadedEvidence(
            coordinates,
            None,
            (),
            "runtime evidence is present but unbound (no caller digest); it was not read",
        )
    path = evidence.path
    if path.is_symlink() or not path.is_file():
        return LoadedEvidence(coordinates, None, ("runtime evidence file is missing",), None)
    data = path.read_bytes()
    coordinates["digest"] = sha256_bytes(data)
    if coordinates["digest"] != evidence.digest:
        return LoadedEvidence(
            coordinates,
            None,
            (f"runtime evidence bytes do not match the bound digest {evidence.digest}",),
            None,
        )
    try:
        document = strict_json(data.decode("utf-8"))
    except _Ambiguous as exc:
        return LoadedEvidence(coordinates, None, (f"runtime evidence {exc}",), None)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        return LoadedEvidence(
            coordinates, None, (f"runtime evidence is not JSON: {exc.__class__.__name__}",), None
        )
    errors = input_schema_errors(document, schema_path)
    if errors:
        return LoadedEvidence(
            coordinates,
            None,
            tuple(f"runtime evidence fails {schema_ref}: {e}" for e in errors),
            None,
        )
    return LoadedEvidence(coordinates, cast(Mapping[str, Any], document), (), None)


def _collection_window_error(start: str, end: str) -> str | None:
    """A collection window must not end before it starts (audit observation on #15)."""
    try:
        begins = datetime.fromisoformat(start.replace("Z", "+00:00"))
        ends = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except ValueError:
        return f"runtime evidence collection window is not readable ({start!r}, {end!r})"
    if begins.tzinfo is None or ends.tzinfo is None:
        return "runtime evidence collection window must carry a UTC offset"
    if begins > ends:
        return f"runtime evidence collection window ends before it starts ({start} > {end})"
    return None


# ── judgement ──────────────────────────────────────────────────────────────


def _empty(
    statement: str | None, loaded: LoadedEvidence | None, errors: list[str] | None = None
) -> dict[str, Any]:
    document = loaded.document if loaded else None
    return {
        "statement_digest": sha256_canonical(statement) if statement is not None else None,
        "input": dict(loaded.coordinates) if loaded and loaded.coordinates else None,
        "producer": dict(cast(Mapping[str, Any], document["producer"])) if document else None,
        "rules": [],
        "observed_operations": 0,
        "governed_attempts": 0,
        "findings": [],
        "errors": list(errors or []),
    }


def _kinds(rule: Mapping[str, Any]) -> set[str]:
    return {str(k) for k in cast(list[Any], rule.get("attempt_kinds") or [])}


def judge(
    law: Mapping[str, Any], observations: list[Mapping[str, Any]], base: dict[str, Any]
) -> dict[str, Any]:
    """Execute every rule over the observations. ``base`` carries input/producer/statement."""
    rules = [cast(Mapping[str, Any], r) for r in cast(list[Any], law["rules"])]
    errors: list[str] = []
    findings: list[dict[str, Any]] = []
    governed: set[str] = set()
    for rule in rules:
        governed |= _kinds(rule)
    governed_attempts = 0
    for observation in observations:
        for attempt in cast(list[Mapping[str, Any]], observation["attempts"]):
            if attempt["kind"] not in governed:
                continue
            governed_attempts += 1
            if attempt["ended_ms"] < attempt["started_ms"]:
                errors.append(
                    f"operation {observation['operation_id']}: a {attempt['kind']} ends before it "
                    "starts"
                )
    for rule in rules:
        kind = str(rule["kind"])
        if kind == "minimum_governed_attempts":
            minimum = int(rule.get("minimum", 1))
            if governed_attempts < minimum:
                errors.append(
                    f"insufficient evidence: {governed_attempts} governed attempt(s) observed, "
                    f"{minimum} required"
                )
        elif kind == "attempts_end_within_budget":
            kinds = _kinds(rule)
            for observation in observations:
                budget = int(observation["budget_ms"])
                for attempt in cast(list[Mapping[str, Any]], observation["attempts"]):
                    if attempt["kind"] in kinds and attempt["ended_ms"] > budget:
                        findings.append(
                            {
                                "rule_id": str(rule["id"]),
                                "operation_id": str(observation["operation_id"]),
                                "kind": str(attempt["kind"]),
                                "started_ms": int(attempt["started_ms"]),
                                "ended_ms": int(attempt["ended_ms"]),
                                "budget_ms": budget,
                            }
                        )
    return {
        **base,
        "rules": [{"id": str(r["id"]), "kind": str(r["kind"])} for r in rules],
        "observed_operations": len(observations),
        "governed_attempts": governed_attempts,
        "findings": findings,
        "errors": errors,
    }


def _record(
    obligation_id: str,
    law_ref: str | None,
    criteria: Criteria | None,
    evidence: dict[str, Any],
    detail: str,
) -> dict[str, Any]:
    return {
        "obligation_id": obligation_id,
        "law_ref": law_ref,
        "verification_class": VERIFICATION_CLASS,
        "qualifier": {
            "id": QUALIFIER_ID,
            "code_digest": code_digest(),
            "criteria_ref": criteria.ref if criteria else None,
            "criteria_digest": criteria.digest if criteria else None,
        },
        "status": derive_status(evidence),
        "detail": detail,
        "evidence": evidence,
        "evidence_digest": evidence_digest(evidence),
    }


def _detail(evidence: Mapping[str, Any]) -> str:
    status = derive_status(evidence)
    if status == "qualified":
        return (
            f"{len(evidence['rules'])} rule(s) executed over {evidence['observed_operations']} "
            f"observed operation(s), {evidence['governed_attempts']} governed attempt(s); "
            "no finding"
        )
    if status == "failed":
        return f"{len(evidence['findings'])} attempt(s) outlive their ExecutionBudget"
    return "; ".join(cast(list[str], evidence["errors"]))


def qualify_obligation(
    obligation: Mapping[str, Any],
    *,
    product_ref: str,
    subject: Mapping[str, str],
    loaded: LoadedEvidence,
    law_statements: Mapping[str, str],
) -> list[dict[str, Any]]:
    oid = str(obligation["obligation_id"])
    laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
    if not laws:
        return [
            _record(
                oid,
                None,
                None,
                _empty(None, None),
                "obligation is not mapped to a law of the law index; nothing to judge",
            )
        ]
    try:
        criteria = load_criteria(product_ref)
    except CriteriaInvalid as exc:
        return [
            _record(oid, str(law["law_ref"]), None, _empty(None, loaded, [str(exc)]), str(exc))
            for law in laws
        ]
    out: list[dict[str, Any]] = []
    for law in laws:
        ref = str(law["law_ref"])
        statement = law_statements.get(ref)
        if criteria is None:
            reason = f"l9-conformance publishes no runtime-evidence criteria for {product_ref}"
            out.append(_record(oid, ref, None, _empty(statement, loaded), reason))
            continue
        entry = criteria.laws.get(ref)
        if entry is None:
            reason = f"criteria {criteria.ref} has no entry for {ref}"
            out.append(_record(oid, ref, criteria, _empty(statement, loaded), reason))
            continue
        evidence, detail = _judge_law(ref, statement, entry, subject, product_ref, loaded)
        out.append(_record(oid, ref, criteria, evidence, detail))
    return out


def _judge_law(
    ref: str,
    statement: str | None,
    entry: Mapping[str, Any],
    subject: Mapping[str, str],
    product_ref: str,
    loaded: LoadedEvidence,
) -> tuple[dict[str, Any], str]:
    if statement is None:
        evidence = _empty(None, loaded, [f"{ref}: statement absent from the fixture IR law_index"])
        return evidence, _detail(evidence)
    if statement != entry["statement"]:
        problem = f"{ref}: law statement differs from the statement the criteria bind"
        evidence = _empty(statement, loaded, [problem])
        return evidence, _detail(evidence)
    if loaded.errors:
        evidence = _empty(statement, loaded, list(loaded.errors))
        return evidence, _detail(evidence)
    if loaded.document is None:
        reason = loaded.unqualified_reason or "no runtime evidence"
        return _empty(statement, loaded), reason
    document = loaded.document
    bound = cast(Mapping[str, Any], document["subject"])
    expected = {
        "product_ref": product_ref,
        "source_revision": subject["source_revision"],
        "node_artifact_manifest_digest": subject["manifest_digest"],
    }
    mismatched = sorted(k for k, v in expected.items() if bound.get(k) != v)
    if mismatched:
        problem = f"runtime evidence is about a different subject ({', '.join(mismatched)})"
        evidence = _empty(statement, loaded, [problem])
        return evidence, _detail(evidence)
    entries = [
        cast(Mapping[str, Any], law)
        for law in cast(list[Any], document["laws"])
        if cast(Mapping[str, Any], law)["law_ref"] == ref
    ]
    if len(entries) > 1:
        # Two entries for one law are conflicting evidence: judging either one, or their
        # union, would reconcile them silently (L9-UNKNOWN-001). Refuse the document.
        problem = f"runtime evidence holds {len(entries)} entries for {ref}; refused as ambiguous"
        evidence = _empty(statement, loaded, [problem])
        return evidence, _detail(evidence)
    law_evidence = entries[0] if entries else None
    if law_evidence is None:
        return _empty(statement, loaded), f"runtime evidence holds no observations for {ref}"
    if law_evidence["statement_digest"] != sha256_canonical(statement):
        problem = f"{ref}: runtime evidence was collected for a different law statement"
        evidence = _empty(statement, loaded, [problem])
        return evidence, _detail(evidence)
    observations = cast(list[Mapping[str, Any]], law_evidence["observations"])
    evidence = judge(entry, observations, _empty(statement, loaded))
    return evidence, _detail(evidence)


# ── verification ───────────────────────────────────────────────────────────


def check_record(
    record: Mapping[str, Any], obligation: Mapping[str, Any], receipt: Mapping[str, Any]
) -> None:
    """Re-check one record against the receipt alone (no evidence bytes)."""
    oid = str(record["obligation_id"])
    evidence = cast(Mapping[str, Any], record["evidence"])
    qualifier = cast(Mapping[str, Any], record["qualifier"])
    if qualifier["id"] != QUALIFIER_ID:
        raise QualificationInvalid(f"{oid}: unknown qualifier {qualifier['id']}")
    if record["status"] != derive_status(evidence):
        raise QualificationInvalid(
            f"{oid}: recorded status {record['status']}, derived {derive_status(evidence)}"
        )
    coordinates = cast(Mapping[str, Any], receipt["governing_coordinates"])
    bound_input = coordinates.get("runtime_evidence")
    if evidence["input"] != bound_input:
        raise QualificationInvalid(
            f"{oid}: evidence input is not the receipt's runtime_evidence coordinate"
        )
    if bound_input is not None and (
        cast(Mapping[str, Any], bound_input)["schema_digest"] != input_schema_digest()
    ):
        raise QualificationInvalid(f"{oid}: runtime evidence schema digest is not the packaged one")
    laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
    law_ref = cast(str | None, record["law_ref"])
    if law_ref is None:
        if laws or evidence["rules"] or qualifier["criteria_ref"] is not None:
            raise QualificationInvalid(f"{oid}: a law-less record must be an empty unqualified one")
        return
    if not any(law["law_ref"] == law_ref for law in laws):
        raise QualificationInvalid(f"{oid}: {law_ref} is not a governing law of the obligation")
    product_ref = str(cast(Mapping[str, Any], receipt["exact_subject_ref"])["product_ref"])
    try:
        criteria = load_criteria(product_ref)
    except CriteriaInvalid as exc:
        if qualifier["criteria_ref"] is None and record["status"] == "error":
            return
        raise QualificationInvalid(f"{oid}: {exc}") from exc
    if criteria is None:
        if qualifier["criteria_ref"] is not None or evidence["rules"]:
            raise QualificationInvalid(f"{oid}: cites criteria l9-conformance does not publish")
        return
    if qualifier["criteria_ref"] != criteria.ref or qualifier["criteria_digest"] != criteria.digest:
        raise QualificationInvalid(f"{oid}: criteria ref/digest is not the pinned {criteria.ref}")
    entry = criteria.laws.get(law_ref)
    if entry is None:
        if evidence["rules"]:
            raise QualificationInvalid(f"{oid}: rules recorded for a law the criteria lack")
        return
    if not evidence["rules"]:
        # Nothing judged: absent, unbound or law-less evidence (unqualified) or an input
        # problem (error). Neither claims more than the evidence supports.
        return
    if evidence["input"] is None or cast(Mapping[str, Any], evidence["input"])["digest"] is None:
        raise QualificationInvalid(f"{oid}: rules executed without bound evidence bytes")
    rules = [cast(Mapping[str, Any], r) for r in cast(list[Any], entry["rules"])]
    if evidence["rules"] != [{"id": str(r["id"]), "kind": str(r["kind"])} for r in rules]:
        raise QualificationInvalid(f"{oid}: executed rules are not the criteria's rules")
    if evidence["statement_digest"] != sha256_canonical(str(entry["statement"])):
        raise QualificationInvalid(f"{oid}: statement digest is not the criteria's statement")
    by_id = {str(r["id"]): r for r in rules}
    for finding in cast(list[Mapping[str, Any]], evidence["findings"]):
        rule = by_id.get(str(finding["rule_id"]))
        if (
            rule is None
            or rule["kind"] != "attempts_end_within_budget"
            or finding["kind"] not in _kinds(rule)
            or not finding["ended_ms"] > finding["budget_ms"]
        ):
            raise QualificationInvalid(
                f"{oid}: finding is not a budget overrun of an executed rule"
            )
    for rule in rules:
        if (
            rule["kind"] == "minimum_governed_attempts"
            and not evidence["errors"]
            and evidence["governed_attempts"] < int(rule.get("minimum", 1))
        ):
            raise QualificationInvalid(f"{oid}: too few governed attempts for a judged outcome")
