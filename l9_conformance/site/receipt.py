"""Receipt @5: what a run over a website closure establishes, and how it is re-derived (ADR-004).

Everything here is derived from a receipt body alone, so the run that seals a receipt and anyone
who verifies one later apply the same rules. A website's obligations are never replayed: every
verdict stays ``unresolved`` and what was established is each obligation's qualification.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, cast

import yaml

from l9_conformance import qualifiers
from l9_conformance.composed import authority
from l9_conformance.digests import file_set_digest, sha256_bytes
from l9_conformance.receipt import NO_PROFILE_OBLIGATION, ReceiptInvalid
from l9_conformance.site.subject import check_admission

CLAIM: Final = (
    "The exact compiled website was judged against the exact obligations of the bound profiles "
    "and produced the recorded per-obligation evidence. This receipt does not admit, authorize, "
    "or publish the subject."
)
BIRTH_GATE_RULE: Final = (
    "birth_passable iff every obligation of the bound profiles is qualified, at least one is "
    "declared, evidence_grade is canonical, and every conformance class the subject's archetype "
    "requires has a bound profile of that class that declares an obligation; every obligation "
    "remains unresolved, because no obligation of a website is proven by fixture replay"
)
REASONS: Final[Mapping[str, str]] = {
    "static_inspection": "proven by inspection of the compiled source, never by fixture replay",
    "external_runtime_evidence": "proven by observed builds, never by fixture replay",
}
CANONICAL: Final = "canonical"
REHEARSAL: Final = "candidate_authority_rehearsal"


def catalog_profile(ref: str) -> tuple[str, Mapping[str, Any]]:
    """The packaged profile's digest and document; ValueError when the catalog has none."""
    index = authority.catalog_index()
    listed = cast(Mapping[str, Any], yaml.safe_load(index.read_bytes()))["profiles"]
    entries = [e for e in cast(list[Mapping[str, Any]], listed) if e["id"] == ref]
    if len(entries) != 1:
        raise ValueError(f"profile {ref} does not resolve in the l9-conformance catalog")
    data = (index.parent.parent / str(entries[0]["path"])).read_bytes()
    if sha256_bytes(data) != entries[0]["digest"]:
        raise ValueError(f"profile {ref} bytes are not the ones the catalog index pins")
    return str(entries[0]["digest"]), cast(Mapping[str, Any], yaml.safe_load(data))


def required(ref: str, profile: Mapping[str, Any], archetype_ref: str) -> list[Mapping[str, Any]]:
    """The obligations a profile puts on a website of this archetype."""
    problem = authority.scope_mismatch(profile.get("scope"), "website", archetype_ref)
    if problem:
        raise ValueError(f"profile {ref} does not apply: {problem}")
    return cast(list[Mapping[str, Any]], profile.get("obligations") or [])


def distinct(required_laws: list[list[Mapping[str, Any]]]) -> list[Mapping[str, Any]]:
    """The obligations of every bound profile; at least one, and none twice."""
    laws = [law for entries in required_laws for law in entries]
    ids = [law["id"] for law in laws]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("the bound profiles declare no obligation, or declare one twice")
    return laws


def obligation_entry(law: Mapping[str, Any]) -> dict[str, Any]:
    vclass = str(law["verification_class"])
    if vclass not in REASONS:
        raise ValueError(f"obligation {law['id']}: a website has nothing to verify by {vclass}")
    return {
        "obligation_id": str(law["id"]),
        "verification_class": vclass,
        "required": True,
        "verdict": "unresolved",
        "reason": REASONS[vclass],
        "cases": [],
        "governing_laws": [{"law_ref": str(law["law_ref"]), "verification_class": vclass}],
    }


def coverage_entry(
    ref: str, profile: Mapping[str, Any], laws: list[Mapping[str, Any]]
) -> dict[str, Any]:
    return {
        "ref": ref,
        "declared_obligations": len(laws),
        "law_refs": [str(law["law_ref"]) for law in laws],
        "conformance_class": str(profile["conformance_class"]),
    }


def required_classes(authority_revision: str, archetype_ref: str) -> list[str] | None:
    """The classes the archetype requires at this revision; None when it is not a recorded one."""
    release = authority.release_at(authority_revision)
    archetype = release.archetypes.get(archetype_ref) if release else None
    classes = archetype.conformance_classes if archetype else None
    return None if classes is None else list(classes)


def grade(release: authority.Release | None, coordinates: Mapping[str, Any]) -> str:
    """``canonical`` needs an admitted authority and every bound profile in its ledger."""
    admitted = release is not None and authority.profiles_admitted(
        release,
        [(p["ref"], p["digest"]) for p in coordinates["profiles"]],
        [c["declared_obligations"] for c in coordinates["profile_coverage"]],
    )
    return CANONICAL if admitted else REHEARSAL


def birth_gate(body: Mapping[str, Any]) -> dict[str, Any]:
    outcome, coordinates = body["observation_or_outcome"], body["governing_coordinates"]
    statuses = qualifiers.by_obligation(outcome["qualifications"])
    open_obligations = [
        {
            "obligation_id": o["obligation_id"],
            "law_refs": [law["law_ref"] for law in o["governing_laws"]],
            "verification_classes": [o["verification_class"]],
            "qualification": statuses.get(o["obligation_id"], "unqualified"),
        }
        for o in outcome["obligations"]
    ]
    reasons = [
        f"{o['obligation_id']}: {o['qualification']}"
        for o in open_obligations
        if o["qualification"] != "qualified"
    ]
    if not open_obligations:
        reasons.append(NO_PROFILE_OBLIGATION)
    if body["evidence_grade"] != CANONICAL:
        reasons.append(f"evidence grade is {body['evidence_grade']}, not canonical")
    classes = cast(list[str] | None, coordinates["required_conformance_classes"])
    if classes is None:
        reasons.append("the conformance classes the archetype requires are not known")
    covered = {
        c["conformance_class"] for c in coordinates["profile_coverage"] if c["declared_obligations"]
    }
    for missing in [c for c in classes or [] if c not in covered]:
        reasons.append(f"required conformance class {missing} has no profile with an obligation")
    return {
        "birth_passable": not reasons,
        "reasons": reasons,
        "open_evidence_obligations": open_obligations,
        "rule": BIRTH_GATE_RULE,
    }


def verify_body(receipt: Mapping[str, Any]) -> None:
    """Re-derive everything receipt @5 states that its own body determines."""

    def require(holds: bool, problem: str) -> None:
        if not holds:
            raise ReceiptInvalid(problem)

    exact, coordinates = receipt["exact_subject_ref"], receipt["governing_coordinates"]
    outcome = receipt["observation_or_outcome"]
    subject, package = exact["subject"], exact["package"]
    closure, canonical = coordinates["conformance_closure"], coordinates["canonical_authority"]
    revision = f"{canonical['repository']}@{canonical['revision']}"
    try:
        release = authority.recognize(closure["authority_status"], revision, ())
        profiles = [catalog_profile(p["ref"]) for p in coordinates["profiles"]]
        refs = [str(p["ref"]) for p in coordinates["profiles"]]
        laws = [
            required(ref, profile, subject["archetype_ref"])
            for ref, (_, profile) in zip(refs, profiles, strict=True)
        ]
        obligations = [obligation_entry(law) for law in distinct(laws)]
        check_admission(
            release,
            package["target_binding"],
            package["binding_admission"],
            subject["archetype_ref"],
        )
    except ValueError as exc:
        raise ReceiptInvalid(str(exc)) from exc
    basis = release.basis() if release else None
    require(
        (canonical["admitted"], canonical["release"]) == (release is not None, basis),
        "canonical_authority is not derived from authority_status",
    )
    require(package["product_ref"] == exact["product_ref"], "the package is another product's")
    require(
        exact["implementation"]["bound_source_digest"] == file_set_digest(subject["files"]),
        "bound_source_digest is not the digest of the site's files",
    )
    emitted = {f["path"] for f in subject["files"]}
    require(
        {r["output"] for r in subject["routes"]} <= emitted, "a route names a file that is not held"
    )
    require(
        [p["digest"] for p in coordinates["profiles"]] == [digest for digest, _ in profiles],
        "a bound profile is not the catalog's",
    )
    require(
        coordinates["profile_coverage"]
        == [
            coverage_entry(ref, profile, entries)
            for ref, (_, profile), entries in zip(refs, profiles, laws, strict=True)
        ],
        "profile_coverage is not what the bound profiles declare",
    )
    require(outcome["obligations"] == obligations, "obligations are not the bound profiles'")
    require(
        coordinates["required_conformance_classes"]
        == required_classes(revision, subject["archetype_ref"]),
        "required_conformance_classes is not what the archetype requires",
    )
    try:
        qualifiers.check_records(receipt)
    except qualifiers.QualificationInvalid as exc:
        raise ReceiptInvalid(f"qualification: {exc}") from exc
    require(
        receipt["evidence_grade"] == grade(release, coordinates), "evidence_grade is not derived"
    )
    require(outcome["birth_gate"] == birth_gate(receipt), "birth_gate is not derived")
