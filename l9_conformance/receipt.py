"""Receipt schema ``l9-conformance/conformance-receipt@1``.

Specializes ``l9.receipt/conformance@1`` (Quantum-L9/.github
semantics/receipt_catalog.yaml). A receipt is immutable evidence:

* its identity is content-addressed (``receipt_digest`` over the canonical body),
* it carries no mutable currentness status (currentness is derived by evaluating
  ``governing_coordinates``; lifecycle.yaml ``conformance_receipt``),
* it is never admission and grants no authority (schema ``authority`` consts).

Verification never relies only on the recorded verdict: ``verify_receipt``
recomputes the digest and re-derives every obligation verdict and the overall
verdict from the recorded case outcomes.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any, Final, Literal, cast

import yaml
from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from l9_conformance import RECEIPT_SCHEMA_RESOURCE, qualifiers, resource_path
from l9_conformance.digests import file_set_digest, sha256_bytes, sha256_canonical
from l9_conformance.qualifiers import law_index, static_inspection

SCHEMA_ID: Final = "l9-conformance/conformance-receipt@1"
RECEIPT_TYPE: Final = "l9.receipt/conformance@1"
IDENTITY_PREFIX: Final = "l9-conformance/receipt:"
CLAIM: Final = (
    "The exact subject was executed against the exact bound conformance closure and produced "
    "the recorded per-obligation outcomes. This receipt does not admit, authorize, or publish "
    "the subject."
)
AUTHORITY: Final = {
    "grants_semantic_authority": False,
    "grants_execution_authority": False,
    "is_admission": False,
}
SCHEMA_PATH: Final = resource_path(RECEIPT_SCHEMA_RESOURCE)
# Successor @2 (SCE-UNBLOCK-01 G4): @1 plus qualification records. Emitted only by a run
# that qualifies; @1's published bytes are unchanged and every @1 receipt still verifies.
SCHEMA_ID_V2: Final = "l9-conformance/conformance-receipt@2"
RECEIPT_SCHEMA_V2_RESOURCE: Final = "schemas/conformance-receipt-2.schema.json"
SCHEMA_V2_PATH: Final = resource_path(RECEIPT_SCHEMA_V2_RESOURCE)
# Successor @3 (ADR-002, issue #13): the receipt of a run over an l9.conformance-closure/v2
# closure (a dependency subject, executed in-process). @1 and @2 bytes are unchanged.
SCHEMA_ID_V3: Final = "l9-conformance/conformance-receipt@3"
RECEIPT_SCHEMA_V3_RESOURCE: Final = "schemas/conformance-receipt-3.schema.json"
SCHEMA_V3_PATH: Final = resource_path(RECEIPT_SCHEMA_V3_RESOURCE)

Verdict = Literal["pass", "fail", "error", "unresolved"]
VERDICTS: Final[tuple[Verdict, ...]] = ("pass", "fail", "error", "unresolved")
# Non-pass precedence when aggregating: a definite failure outranks an
# execution error, which outranks an unresolved outcome.
_NON_PASS_ORDER: Final[tuple[Verdict, ...]] = ("fail", "error", "unresolved")


class ReceiptInvalid(ValueError):
    """Raised when a receipt fails schema validation or independent verification."""


@cache
def load_schema() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


@cache
def load_schema_v2() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(SCHEMA_V2_PATH.read_text(encoding="utf-8")))


@cache
def load_schema_v3() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(SCHEMA_V3_PATH.read_text(encoding="utf-8")))


def _validator(schema_id: object = SCHEMA_ID) -> Draft202012Validator:
    if schema_id == SCHEMA_ID_V3:
        schema = load_schema_v3()
    else:
        schema = load_schema_v2() if schema_id == SCHEMA_ID_V2 else load_schema()
    return Draft202012Validator(schema, format_checker=FormatChecker())


def schema_errors(receipt: Mapping[str, Any]) -> list[str]:
    """Validate against the schema the receipt names (@2 or @3), else @1."""
    validator = _validator(receipt.get("schema"))
    raw_errors: list[ValidationError] = list(
        validator.iter_errors(cast(Any, receipt))  # pyright: ignore[reportUnknownMemberType]
    )
    errors = sorted(raw_errors, key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in errors]


def aggregate(verdicts: Iterable[Verdict]) -> Verdict:
    """``pass`` only when non-empty and every member passed. Empty is unresolved."""
    seen = list(verdicts)
    if not seen:
        return "unresolved"
    if all(v == "pass" for v in seen):
        return "pass"
    for candidate in _NON_PASS_ORDER:
        if candidate in seen:
            return candidate
    return "unresolved"


def overall_from_obligations(obligations: Iterable[Mapping[str, Any]]) -> Verdict:
    """Overall verdict over *required* obligations; no required obligation -> unresolved."""
    required: list[Verdict] = [cast(Verdict, o["verdict"]) for o in obligations if o["required"]]
    return aggregate(required)


def body_digest(receipt: Mapping[str, Any]) -> str:
    body = {k: v for k, v in receipt.items() if k not in ("receipt_identity", "receipt_digest")}
    return sha256_canonical(body)


def finalize(body: Mapping[str, Any]) -> dict[str, Any]:
    """Seal a receipt body: compute digest and content-addressed identity, then validate."""
    if "receipt_identity" in body or "receipt_digest" in body:
        raise ReceiptInvalid("receipt body must not pre-set identity or digest")
    receipt = dict(body)
    digest = body_digest(receipt)
    receipt["receipt_digest"] = digest
    receipt["receipt_identity"] = IDENTITY_PREFIX + digest
    verify_receipt(receipt)
    return receipt


# Birth-gate verdict policy (CTO ruling, campaign L9-NODE-PIPELINE-01): a run is
# birth-passable iff no obligation is fail or error, and every unresolved obligation is
# governed only by laws whose declared verification class (the product's fixture IR
# law_index) is one fixture replay can never prove. Those stay unresolved in the receipt
# and are listed as open evidence obligations. This classifies evidence; it is not
# admission and grants no authority.
OPEN_EVIDENCE_CLASSES: Final = frozenset({"static_inspection", "external_runtime_evidence"})
BIRTH_GATE_RULE: Final = (
    "birth_passable iff no obligation is fail or error and every unresolved obligation is "
    "governed only by laws whose law_index verification_class is static_inspection or "
    "external_runtime_evidence; those remain unresolved and are open evidence obligations"
)
# With qualifications (l9_conformance.qualifiers, SCE-UNBLOCK-01 G4): the same rule, plus a
# failed or errored qualification of an open evidence obligation is a reason. A qualified
# obligation is still unresolved; qualification never rewrites a verdict.
BIRTH_GATE_RULE_QUALIFIED: Final = (
    "birth_passable iff no obligation is fail or error, every unresolved obligation is governed "
    "only by laws whose law_index verification_class is static_inspection or "
    "external_runtime_evidence, and no qualification of such an open evidence obligation is "
    "failed or error; those obligations remain unresolved, and each carries its qualification "
    "status (qualified only with executed evidence)"
)


# With profile coverage (receipt @3, ADR-002): the same rule, plus the bound profiles must
# declare at least one obligation. A profile that declares none binds mechanically and proves
# nothing about the subject, so a run bound only to such profiles is never birth-passable.
BIRTH_GATE_RULE_COVERAGE: Final = (
    BIRTH_GATE_RULE + "; and at least one bound profile declares an obligation "
    "(governing_coordinates.profile_coverage), each of which a conformance IR obligation of "
    "the same verification class governs"
)
NO_PROFILE_OBLIGATION: Final = (
    "no bound profile declares an obligation: profile coverage proves nothing about the subject"
)


def birth_gate(
    obligations: Iterable[Mapping[str, Any]],
    qualifications: Iterable[Mapping[str, Any]] | None = None,
    profile_coverage: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Derive the birth gate from the recorded obligations (and qualifications) alone.

    ``profile_coverage`` is None for a @1 or @2 receipt: the gate is then exactly the earlier
    gate. For @3 it is ``governing_coordinates.profile_coverage`` and a run whose bound
    profiles declare no obligation is not passable.

    ``qualifications`` is None for a run that did not qualify: the gate is then exactly the
    pre-qualification gate. Otherwise every open evidence obligation carries the aggregate
    status of its records (``unqualified`` when it has none) and a ``failed`` or ``error``
    status is a reason.
    """
    statuses = None if qualifications is None else qualifiers.by_obligation(qualifications)
    reasons: list[str] = []
    open_obligations: list[dict[str, Any]] = []
    seen = False
    for obligation in obligations:
        seen = True
        oid, verdict = obligation["obligation_id"], obligation["verdict"]
        if verdict in ("fail", "error"):
            reasons.append(f"{oid}: verdict {verdict}")
            continue
        if verdict != "unresolved":
            continue
        laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
        classes = [law["verification_class"] for law in laws]
        if not laws or any(c is None for c in classes):
            reasons.append(f"{oid}: unresolved and not mapped to a law of the law index")
        elif any(c not in OPEN_EVIDENCE_CLASSES for c in classes):
            reasons.append(f"{oid}: unresolved under a {'/'.join(sorted(set(classes)))} law")
        else:
            entry: dict[str, Any] = {
                "obligation_id": oid,
                "law_refs": [law["law_ref"] for law in laws],
                "verification_classes": sorted(set(classes)),
            }
            if statuses is not None:
                status = statuses.get(oid, "unqualified")
                entry["qualification"] = status
                if status in ("failed", "error"):
                    reasons.append(f"{oid}: qualification {status}")
            open_obligations.append(entry)
    if not seen:
        reasons.append("no obligation was evaluated")
    rule = BIRTH_GATE_RULE if statuses is None else BIRTH_GATE_RULE_QUALIFIED
    if profile_coverage is not None:
        rule = BIRTH_GATE_RULE_COVERAGE
        if not any(entry["declared_obligations"] for entry in profile_coverage):
            reasons.append(NO_PROFILE_OBLIGATION)
    return {
        "birth_passable": not reasons,
        "reasons": reasons,
        "open_evidence_obligations": open_obligations,
        "rule": rule,
    }


def _verify_verdicts(
    outcome: Mapping[str, Any], coverage: list[Mapping[str, Any]] | None = None
) -> None:
    """Re-derive every obligation verdict from its cases, and the overall verdict."""
    obligations = cast(list[Mapping[str, Any]], outcome["obligations"])
    for obligation in obligations:
        cases = cast(list[Mapping[str, Any]], obligation["cases"])
        if obligation["verification_class"] == "fixture_replay":
            derived = aggregate(cast(Verdict, c["verdict"]) for c in cases)
            if obligation["verdict"] != derived:
                raise ReceiptInvalid(
                    f"obligation {obligation['obligation_id']}: recorded {obligation['verdict']}, "
                    f"derived {derived} from cases"
                )
        elif obligation["verdict"] == "pass":
            # The runner executes no non-replay verification class; it cannot pass here.
            raise ReceiptInvalid(
                f"obligation {obligation['obligation_id']}: {obligation['verification_class']} "
                "cannot pass without executed evidence"
            )
    derived_overall = overall_from_obligations(obligations)
    if outcome["overall_verdict"] != derived_overall:
        raise ReceiptInvalid(
            f"overall_verdict recorded {outcome['overall_verdict']}, derived {derived_overall}"
        )
    records = cast(list[Mapping[str, Any]] | None, outcome.get("qualifications"))
    derived_gate = birth_gate(obligations, records, coverage)
    if "birth_gate" in outcome and outcome["birth_gate"] != derived_gate:
        raise ReceiptInvalid("birth_gate is not derived from the recorded obligations")


def _profile_coverage(receipt: Mapping[str, Any]) -> list[Mapping[str, Any]] | None:
    """A @3 receipt's profile coverage, checked against its own profile list; else None."""
    if receipt["schema"] != SCHEMA_ID_V3:
        return None
    coordinates = cast(Mapping[str, Any], receipt["governing_coordinates"])
    coverage = cast(list[Mapping[str, Any]], coordinates["profile_coverage"])
    profiles = cast(list[Mapping[str, Any]], coordinates["profiles"])
    if [c["ref"] for c in coverage] != [p["ref"] for p in profiles]:
        raise ReceiptInvalid("profile_coverage does not list exactly the bound profiles")
    for entry in coverage:
        if entry["declared_obligations"] != len(cast(list[str], entry["law_refs"])):
            raise ReceiptInvalid(f"profile_coverage {entry['ref']}: count differs from law_refs")
    governed = {
        law["law_ref"]
        for obligation in cast(
            list[Mapping[str, Any]], receipt["observation_or_outcome"]["obligations"]
        )
        for law in cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
    }
    for entry in coverage:
        missing = sorted(set(cast(list[str], entry["law_refs"])) - governed)
        if missing:
            raise ReceiptInvalid(
                f"profile_coverage {entry['ref']}: laws {missing} govern no recorded obligation"
            )
    return coverage


def verify_receipt(receipt: Mapping[str, Any]) -> None:
    """Schema-validate and independently re-derive the receipt's verdicts and digest."""
    errors = schema_errors(receipt)
    if errors:
        raise ReceiptInvalid("schema: " + "; ".join(errors))
    digest = body_digest(receipt)
    if receipt["receipt_digest"] != digest:
        raise ReceiptInvalid(
            f"receipt_digest mismatch: recorded {receipt['receipt_digest']}, computed {digest}"
        )
    if receipt["receipt_identity"] != IDENTITY_PREFIX + digest:
        raise ReceiptInvalid("receipt_identity is not derived from receipt_digest")
    _verify_verdicts(
        cast(Mapping[str, Any], receipt["observation_or_outcome"]), _profile_coverage(receipt)
    )
    if "qualifications" in receipt["observation_or_outcome"]:
        try:
            qualifiers.check_records(receipt)
        except qualifiers.QualificationInvalid as exc:
            raise ReceiptInvalid(f"qualification: {exc}") from exc
    coordinates = cast(Mapping[str, Any], receipt["governing_coordinates"])
    for block in ("rendered_suite", "harness", "suite_executor"):
        if block in coordinates:
            bound = cast(Mapping[str, Any], coordinates[block])
            files = cast(list[dict[str, str]], bound["files"])
            if file_set_digest(files) != bound["digest"]:
                raise ReceiptInvalid(f"{block}.digest is not the digest of its file list")
    authority = cast(Mapping[str, Any], coordinates["canonical_authority"])
    if receipt["evidence_grade"] == "canonical" and not authority["admitted"]:
        raise ReceiptInvalid("canonical evidence_grade requires admitted canonical authority")


def verify_receipt_inputs(
    receipt: Mapping[str, Any], *, ir_bytes: bytes, fixture_ir_bytes: bytes
) -> None:
    """Verify a receipt, then recompute its IR bindings from the actual input bytes.

    Raw digests are recomputed from the bytes; a recorded ``semantic_digest`` is
    recomputed from the parsed document (canonical JSON). Any mismatch is ReceiptInvalid.
    """
    verify_receipt(receipt)
    coordinates = cast(Mapping[str, Any], receipt["governing_coordinates"])
    for key, data in (("conformance_ir", ir_bytes), ("fixture_ir", fixture_ir_bytes)):
        bound = cast(Mapping[str, Any], coordinates[key])
        if sha256_bytes(data) != bound["digest"]:
            raise ReceiptInvalid(f"{key}.digest does not match the supplied bytes")
        if "semantic_digest" in bound:
            try:
                document = yaml.safe_load(data)
            except yaml.YAMLError as exc:
                raise ReceiptInvalid(f"{key} bytes are unparseable: {exc}") from exc
            if sha256_canonical(document) != bound["semantic_digest"]:
                raise ReceiptInvalid(f"{key}.semantic_digest does not match the supplied bytes")
    records = cast(
        list[Mapping[str, Any]],
        cast(Mapping[str, Any], receipt["observation_or_outcome"]).get("qualifications") or [],
    )
    statements = law_index.statements(fixture_ir_bytes)
    for (oid, law_ref), digest in static_inspection.statement_digests(records).items():
        if digest is not None and (
            law_ref not in statements or sha256_canonical(statements[law_ref]) != digest
        ):
            raise ReceiptInvalid(
                f"qualification of {oid}: {law_ref} statement digest is not the fixture IR's"
            )


def verify_qualifications(
    receipt: Mapping[str, Any],
    *,
    artifact_dir: Path,
    fixture_ir_bytes: bytes,
    runtime_evidence_path: Path | None = None,
) -> None:
    """Verify a receipt, then re-execute every qualifier over the supplied bytes.

    ``runtime_evidence_path`` must be given exactly when the receipt binds runtime evidence.
    """
    verify_receipt(receipt)
    try:
        qualifiers.rederive(receipt, artifact_dir, fixture_ir_bytes, runtime_evidence_path)
    except qualifiers.QualificationInvalid as exc:
        raise ReceiptInvalid(f"qualification: {exc}") from exc
