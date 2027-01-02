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
from l9_conformance.composed import authority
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
# Successor @4 (ADR-003): the receipt of a run over an l9.conformance-closure/v3 closure (a
# compiled subject and the packages it consumes). @1, @2 and @3 bytes are unchanged.
SCHEMA_ID_V4: Final = "l9-conformance/conformance-receipt@4"
RECEIPT_SCHEMA_V4_RESOURCE: Final = "schemas/conformance-receipt-4.schema.json"
SCHEMA_V4_PATH: Final = resource_path(RECEIPT_SCHEMA_V4_RESOURCE)
# Successor @5 (ADR-004): the receipt of a run over an l9.conformance-closure/v4 closure (a
# compiled website). @1 to @4 bytes are unchanged. l9_conformance.site builds and verifies it.
SCHEMA_ID_V5: Final = "l9-conformance/conformance-receipt@5"
RECEIPT_SCHEMA_V5_RESOURCE: Final = "schemas/conformance-receipt-5.schema.json"
SCHEMA_V5_PATH: Final = resource_path(RECEIPT_SCHEMA_V5_RESOURCE)
# Draft successor @6 (ADR-008), NOT IN EFFECT: the receipt of a service whose caller asks for it.
# @1 to @5 bytes are unchanged. l9_conformance.service_receipt builds and verifies it.
SCHEMA_ID_V6: Final = qualifiers.SERVICE_RECEIPT
RECEIPT_SCHEMA_V6_RESOURCE: Final = "schemas/conformance-receipt-6.schema.json"
SCHEMA_V6_PATH: Final = resource_path(RECEIPT_SCHEMA_V6_RESOURCE)
# The receipts of a compiled subject and what it consumes.
COMPOSED: Final = frozenset({SCHEMA_ID_V4, SCHEMA_ID_V6})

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


@cache
def load_schema_v4() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(SCHEMA_V4_PATH.read_text(encoding="utf-8")))


@cache
def load_schema_v5() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(SCHEMA_V5_PATH.read_text(encoding="utf-8")))


@cache
def load_schema_v6() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(SCHEMA_V6_PATH.read_text(encoding="utf-8")))


def _validator(schema_id: object = SCHEMA_ID) -> Draft202012Validator:
    if schema_id == SCHEMA_ID_V5:
        schema = load_schema_v5()
    elif schema_id == SCHEMA_ID_V6:
        schema = load_schema_v6()
    elif schema_id in (SCHEMA_ID_V3, SCHEMA_ID_V4):
        schema = load_schema_v3() if schema_id == SCHEMA_ID_V3 else load_schema_v4()
    else:
        schema = load_schema_v2() if schema_id == SCHEMA_ID_V2 else load_schema()
    return Draft202012Validator(schema, format_checker=FormatChecker())


def schema_errors(receipt: Mapping[str, Any]) -> list[str]:
    """Validate against the schema the receipt names (@2 to @6), else @1."""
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


# ── @4: a compiled subject and what it consumes (ADR-003) ────────────────────

# Stricter than @3 because more is bound: the subject's own package, the packages it consumes,
# and an authority status that is verified. Each clause names one thing nothing else proves.
BIRTH_GATE_RULE_COMPOSED: Final = (
    BIRTH_GATE_RULE_COVERAGE + "; and evidence_grade is canonical; and every conformance class "
    "the subject's archetype requires has a bound profile of that class that declares an "
    "obligation; and every open evidence obligation a bound profile declares is qualified; and "
    "every consumed package was imported from its bound bytes and has its own birth-passable "
    "receipt; and every port of a service subject has runtime evidence"
)
REFERENCE_PORTS: Final = "reference_ports"
CONFORMANCE_IR_REF: Final = "l9.conformance-ir/v1"
FIXTURE_IR_REFS: Final = frozenset({"l9.fixture-ir/v1", "l9.fixture-ir/v2"})


def _block(mapping: Mapping[str, Any], *keys: str) -> Any:
    value: Any = mapping
    for key in keys:
        value = value[key]
    return value


def composition_outcome(
    body: Mapping[str, Any], receipts: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    """The composition and runtime blocks, derived from the case records of ``body``.

    ``receipts`` maps a consumed product to the summary of its own receipt. Composition is
    ``not_applicable`` without a consumed package, ``unresolved`` while one was never imported.
    A port is ``unresolved`` always: this runner starts no provider.
    """
    records = cast(list[Mapping[str, Any]], _block(body, "verification_basis", "case_records"))
    subject = cast(Mapping[str, Any], body["exact_subject_ref"])
    consumed: list[dict[str, Any]] = []
    for package in cast(list[Mapping[str, Any]], subject["consumed_packages"]):
        ref = str(package["product_ref"])
        # A case composes them only when it imported the subject's compiled code as well.
        wanted = {ref, str(subject["product_ref"])}
        cases = len(
            {r["case_id"] for r in records if wanted <= set(cast(list[str], r["loaded_packages"]))}
        )
        consumed.append(
            {
                "product_ref": ref,
                "manifest_digest": package["manifest_digest"],
                "imported_in_cases": cases,
                "verdict": "pass" if cases else "unresolved",
                "receipt": dict(receipts[ref]) if ref in receipts else None,
            }
        )
    verdicts: list[Verdict] = [cast(Verdict, c["verdict"]) for c in consumed]
    witnessed = (
        _block(body, "governing_coordinates", "conformance_closure", "suite_binding")
        == "local-witness/v1"
    )
    return {
        "composition": {
            "verdict": aggregate(verdicts) if consumed else "not_applicable",
            "consumed_packages": consumed,
        },
        "runtime": {
            "ports": [
                {
                    "port_ref": port,
                    "exercised_by": REFERENCE_PORTS if witnessed else "none",
                    "runtime_verdict": "unresolved",
                }
                for port in cast(list[str], _block(subject, "package", "ports"))
            ]
        },
    }


def composed_birth_gate(body: Mapping[str, Any]) -> dict[str, Any]:
    """The @4 birth gate, derived from the receipt body alone."""
    gate = composed_gate(body)
    reasons = cast(list[str], gate["reasons"])
    if _block(body, "exact_subject_ref", "subject", "kind") == "service":
        for port in cast(list[Mapping[str, Any]], _block(body, *_PORTS)):
            reasons.append(f"port {port['port_ref']}: no runtime evidence")
    return {**gate, "birth_passable": not reasons, "rule": BIRTH_GATE_RULE_COMPOSED}


_PORTS: Final = ("observation_or_outcome", "runtime", "ports")


def composed_gate(body: Mapping[str, Any]) -> dict[str, Any]:
    """What @4 and @6 ask alike: everything but the ports, with the reasons so far."""
    outcome = cast(Mapping[str, Any], body["observation_or_outcome"])
    coordinates = cast(Mapping[str, Any], body["governing_coordinates"])
    coverage = cast(list[Mapping[str, Any]], coordinates["profile_coverage"])
    gate = birth_gate(outcome["obligations"], outcome.get("qualifications") or [], coverage)
    reasons = cast(list[str], gate["reasons"])
    if body["evidence_grade"] != "canonical":
        reasons.append(f"evidence grade is {body['evidence_grade']}, not canonical")
    if not any(
        o["verdict"] == "pass" for o in cast(list[Mapping[str, Any]], outcome["obligations"])
    ):
        reasons.append("no behaviour of the subject was executed and passed")
    classes = cast(list[str] | None, coordinates["required_conformance_classes"])
    if classes is None:
        reasons.append("the conformance classes the archetype requires are not known")
    covered = {c["conformance_class"] for c in coverage if c["declared_obligations"]}
    for missing in [c for c in classes or [] if c not in covered]:
        reasons.append(f"required conformance class {missing} has no profile with an obligation")
    declared = {ref for entry in coverage for ref in cast(list[str], entry["law_refs"])}
    for entry in cast(list[Mapping[str, Any]], gate["open_evidence_obligations"]):
        if entry["qualification"] == "unqualified" and declared & set(entry["law_refs"]):
            reasons.append(f"{entry['obligation_id']}: declared by a bound profile, unqualified")
    for package in cast(
        list[Mapping[str, Any]], _block(outcome, "composition", "consumed_packages")
    ):
        ref, receipt = package["product_ref"], package["receipt"]
        if package["verdict"] != "pass":
            reasons.append(f"consumed package {ref}: never imported by a case")
        if receipt is None:
            reasons.append(f"consumed package {ref}: no receipt of its own is bound")
        elif not receipt["birth_passable"]:
            reasons.append(f"consumed package {ref}: its own receipt is not birth-passable")
    return gate


def consumed_receipt_summary(receipt: Mapping[str, Any]) -> dict[str, Any]:
    """What a composed receipt records about a consumed package's own receipt."""
    if receipt.get("schema") != SCHEMA_ID_V4:
        raise ReceiptInvalid(f"only {SCHEMA_ID_V4} names the compiled package it is about")
    outcome = cast(Mapping[str, Any], receipt["observation_or_outcome"])
    canonical = cast(
        Mapping[str, Any], _block(receipt, "governing_coordinates", "canonical_authority")
    )
    package = cast(Mapping[str, Any], _block(receipt, "exact_subject_ref", "package"))
    return {
        "receipt_identity": receipt["receipt_identity"],
        "product_ref": package["product_ref"],
        "manifest_digest": package["manifest_digest"],
        "authority_revision": f"{canonical['repository']}@{canonical['revision']}",
        "overall_verdict": outcome["overall_verdict"],
        "evidence_grade": receipt["evidence_grade"],
        "birth_passable": _block(outcome, "birth_gate", "birth_passable"),
    }


def _verify_authority(receipt: Mapping[str, Any]) -> None:
    """@3 and @4: an admitted authority and a canonical grade hold against the release record."""
    coordinates = cast(Mapping[str, Any], receipt["governing_coordinates"])
    canonical = cast(Mapping[str, Any], coordinates["canonical_authority"])
    status = str(_block(coordinates, "conformance_closure", "authority_status"))
    sources = cast(list[Mapping[str, str]], coordinates["semantic_source_digests"])
    try:
        release = authority.recognize(
            status,
            f"{canonical['repository']}@{canonical['revision']}",
            [(s["ref"], s["digest"]) for s in sources],
        )
    except authority.AuthorityUnverified as exc:
        raise ReceiptInvalid(f"canonical_authority: {exc}") from exc
    if canonical["admitted"] != (release is not None):
        raise ReceiptInvalid("canonical_authority.admitted is not derived from authority_status")
    if receipt["schema"] in COMPOSED and canonical["release"] != (
        release.basis() if release else None
    ):
        raise ReceiptInvalid("canonical_authority.release is not the recorded release")
    bound = {s["ref"] for s in sources}
    if release and not (CONFORMANCE_IR_REF in bound and bound & FIXTURE_IR_REFS):
        raise ReceiptInvalid(
            f"an admitted authority binds the schemas {CONFORMANCE_IR_REF} and one of "
            f"{sorted(FIXTURE_IR_REFS)}"
        )
    profiles = cast(list[Mapping[str, str]], coordinates["profiles"])
    coverage = cast(list[Mapping[str, Any]], coordinates["profile_coverage"])
    for profile, entry in zip(profiles, coverage, strict=True):
        _verify_profile(receipt, profile, entry)
    if receipt["evidence_grade"] == "canonical" and not (
        release
        and authority.profiles_admitted(
            release,
            [(p["ref"], p["digest"]) for p in profiles],
            [int(c["declared_obligations"]) for c in coverage],
        )
    ):
        raise ReceiptInvalid("canonical evidence_grade requires admitted profiles with obligations")


def _laws_of(obligation: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])


def _verify_profile(
    receipt: Mapping[str, Any], profile: Mapping[str, str], entry: Mapping[str, Any]
) -> None:
    """What the receipt says a profile requires is what the profile's own bytes require. A
    profile the packaged catalog does not hold at that digest can support no canonical grade."""
    ref = profile["ref"]
    held = authority.catalog_profile(ref, profile["digest"])
    if held is None:
        if receipt["evidence_grade"] == "canonical":
            raise ReceiptInvalid(f"canonical evidence_grade: {ref} is not in the catalog as bound")
        return
    if list(entry["law_refs"]) != [law for law, _ in held.laws]:
        raise ReceiptInvalid(f"profile_coverage {ref}: law_refs are not the profile's obligations")
    obligations = cast(
        list[Mapping[str, Any]], _block(receipt, "observation_or_outcome", "obligations")
    )
    for law_ref, vclass in held.laws:
        if not any(
            o["verification_class"] == vclass and law_ref in {law["law_ref"] for law in _laws_of(o)}
            for o in obligations
        ):
            raise ReceiptInvalid(
                f"profile {ref} verifies {law_ref} by {vclass}; no obligation does"
            )
    if receipt["schema"] not in COMPOSED:
        return
    if entry["conformance_class"] != held.conformance_class:
        raise ReceiptInvalid(f"profile_coverage {ref}: conformance_class is not the profile's")
    subject = cast(Mapping[str, Any], _block(receipt, "exact_subject_ref", "subject"))
    problem = authority.scope_mismatch(held.scope, subject["kind"], subject["archetype_ref"])
    if problem:
        raise ReceiptInvalid(f"profile {ref} does not apply: {problem}")


def _verify_composed(receipt: Mapping[str, Any]) -> None:
    subject = cast(Mapping[str, Any], receipt["exact_subject_ref"])
    package = cast(Mapping[str, Any], subject["package"])
    source = cast(Mapping[str, Any], subject["subject"])
    if package["product_ref"] != subject["product_ref"]:
        raise ReceiptInvalid("package.product_ref is not the subject product")
    held = {f["path"]: f["sha256"] for f in cast(list[Mapping[str, str]], source["files"])}
    built = {m["path"]: m["sha256"] for m in cast(list[Mapping[str, str]], package["modules"])}
    if any(held.get(path) != digest for path, digest in built.items()):
        raise ReceiptInvalid("the subject files are not the bytes of the compiled package")
    if source["uncompiled_files"] != sorted(set(held) - set(built)):
        raise ReceiptInvalid("subject.uncompiled_files is not derived from the package modules")
    release = authority.release_at(
        "{repository}@{revision}".format(
            **_block(receipt, "governing_coordinates", "canonical_authority")
        )
    )
    archetype = release.archetypes.get(str(source["archetype_ref"])) if release else None
    classes = archetype.conformance_classes if archetype else None
    recorded = _block(receipt, "governing_coordinates", "required_conformance_classes")
    if recorded != (None if classes is None else list(classes)):
        raise ReceiptInvalid("required_conformance_classes is not what the archetype requires")
    outcome = cast(Mapping[str, Any], receipt["observation_or_outcome"])
    consumed = cast(list[Mapping[str, Any]], _block(outcome, "composition", "consumed_packages"))
    receipts = {str(c["product_ref"]): c["receipt"] for c in consumed if c["receipt"] is not None}
    derived = composition_outcome(receipt, receipts)
    if receipt["schema"] == SCHEMA_ID_V6:
        del derived["runtime"]  # @6 settles its ports itself
    if any(outcome[key] != derived[key] for key in derived):
        raise ReceiptInvalid("composition or runtime is not derived from the case records")
    for entry in consumed:
        own = cast(Mapping[str, Any] | None, entry["receipt"])
        if own is not None and (own["product_ref"], own["manifest_digest"]) != (
            entry["product_ref"],
            entry["manifest_digest"],
        ):
            raise ReceiptInvalid(f"the receipt bound for {entry['product_ref']} is about another")
        if own is not None and own["authority_revision"] != (
            "{repository}@{revision}".format(
                **_block(receipt, "governing_coordinates", "canonical_authority")
            )
        ):
            raise ReceiptInvalid(f"the receipt bound for {entry['product_ref']}: other authority")
        if (
            own is not None
            and own["birth_passable"]
            and (
                own["evidence_grade"] != "canonical"
                or own["overall_verdict"] not in ("pass", "unresolved")
            )
        ):
            raise ReceiptInvalid(f"the receipt bound for {entry['product_ref']} contradicts itself")
    for obligation in cast(list[Mapping[str, Any]], outcome["obligations"]):
        classes = {law["verification_class"] for law in _laws_of(obligation)}
        if classes - {None, obligation["verification_class"]}:
            raise ReceiptInvalid(
                f"obligation {obligation['obligation_id']}: verification class is not its laws'"
            )


def verify_consumed_receipts(
    receipt: Mapping[str, Any], consumed: Iterable[Mapping[str, Any]]
) -> None:
    """Verify a @4 receipt together with the consumed packages' receipts it names: exactly
    those receipts, each verifying, each saying what the composed receipt records."""
    verify_receipt(receipt)
    supplied: dict[str, dict[str, Any]] = {}
    for own in consumed:
        verify_receipt(own)
        summary = consumed_receipt_summary(own)
        supplied[str(summary["product_ref"])] = summary
    recorded = {
        str(c["product_ref"]): c["receipt"]
        for c in _block(receipt, "observation_or_outcome", "composition", "consumed_packages")
        if c["receipt"] is not None
    }
    if supplied != recorded:
        raise ReceiptInvalid("the supplied receipts are not the ones the composed receipt records")


def _verify_verdicts(
    outcome: Mapping[str, Any],
    coverage: list[Mapping[str, Any]] | None = None,
    derived_gate: Mapping[str, Any] | None = None,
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
    if derived_gate is None:
        derived_gate = birth_gate(obligations, records, coverage)
    if "birth_gate" in outcome and outcome["birth_gate"] != derived_gate:
        raise ReceiptInvalid("birth_gate is not derived from the recorded obligations")


def _profile_coverage(receipt: Mapping[str, Any]) -> list[Mapping[str, Any]] | None:
    """The profile coverage of @3, @4 or @6, checked against the receipt's profiles; else None."""
    if receipt["schema"] not in {SCHEMA_ID_V3, *COMPOSED}:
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


def _gate_of(receipt: Mapping[str, Any]) -> dict[str, Any]:
    if receipt["schema"] != SCHEMA_ID_V6:
        return composed_birth_gate(receipt)
    from l9_conformance.service_receipt.receipt import birth_gate as service_gate

    return service_gate(receipt)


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
    if receipt["schema"] == SCHEMA_ID_V5:
        from l9_conformance.site.receipt import verify_body

        verify_body(receipt)
        return
    coverage = _profile_coverage(receipt)
    composed = receipt["schema"] in COMPOSED
    service = receipt["schema"] == SCHEMA_ID_V6
    if coverage is not None:
        _verify_authority(receipt)
    if composed:
        _verify_composed(receipt)
    _verify_verdicts(
        cast(Mapping[str, Any], receipt["observation_or_outcome"]),
        coverage,
        _gate_of(receipt) if composed else None,
    )
    if "qualifications" in receipt["observation_or_outcome"]:
        try:
            qualifiers.check_records(receipt)
        except qualifiers.QualificationInvalid as exc:
            raise ReceiptInvalid(f"qualification: {exc}") from exc
    if service:
        from l9_conformance.service_receipt.receipt import verify_body

        verify_body(receipt)
    coordinates = cast(Mapping[str, Any], receipt["governing_coordinates"])
    for block in ("rendered_suite", "harness", "suite_executor"):
        if block in coordinates:
            bound = cast(Mapping[str, Any], coordinates[block])
            files = cast(list[dict[str, str]], bound["files"])
            if file_set_digest(files) != bound["digest"]:
                raise ReceiptInvalid(f"{block}.digest is not the digest of its file list")
    canonical = cast(Mapping[str, Any], coordinates["canonical_authority"])
    if receipt["evidence_grade"] == "canonical" and not canonical["admitted"]:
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
    for law_ref, statement in coordinates.get("law_statements", {}).items():
        if statements.get(law_ref) != statement:
            raise ReceiptInvalid(f"{law_ref}: the statement is not the fixture IR's")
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
