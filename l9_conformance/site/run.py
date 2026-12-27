"""Run a website closure: verify the compiled site, qualify each obligation, seal receipt @5.

Nothing of the site is executed here. Its source is read, and its builds are read as evidence
that was produced elsewhere (:mod:`l9_conformance.site.build_probe`) and bound by digest.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, cast

from l9_conformance import RUNNER_ID, RUNNER_VERSION, node_artifact
from l9_conformance.digests import file_set_digest, sha256_file
from l9_conformance.qualifiers import site as qualifier
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput, LoadedEvidence
from l9_conformance.receipt import (
    AUTHORITY,
    RECEIPT_TYPE,
    SCHEMA_ID_V5,
    SCHEMA_V5_PATH,
    ReceiptInvalid,
    finalize,
    verify_receipt,
)
from l9_conformance.runner import ClosureRunRequest, RunnerRefusal
from l9_conformance.site import code_digest, receipt
from l9_conformance.site.subject import (
    CLOSURE_SCHEMA,
    KIND,
    Site,
    SiteRefused,
    load_closure,
    verify,
)

LIMITATIONS: Final = (
    "the builds were observed outside this run and are bound by digest, not signed",
    "the site that is built was judged; no deployed site, domain or hosting account was looked at",
    "no visual, accessibility, performance or content quality was judged",
)


def exact_subject(site: Site) -> dict[str, Any]:
    closure = site.closure
    return {
        "product_ref": closure.product_ref,
        "subject": {
            "kind": KIND,
            "archetype_ref": closure.archetype_ref,
            "files": site.files,
            "routes": site.routes,
            "semantic_inputs": site.semantic_inputs,
            "site_realization_contract": dict(site.site_contract),
        },
        "implementation": {
            "source_revision": closure.source_revision,
            "source_revision_basis": "caller_supplied",
            "bound_source_digest": file_set_digest(site.files),
        },
        "package": {
            "product_ref": closure.product_ref,
            "manifest_schema": node_artifact.PACKAGE_MANIFEST_SCHEMA,
            "manifest_digest": closure.manifest_digest,
            "compilation_receipt": dict(site.compilation_receipt),
            "target_binding": site.target_binding,
            "binding_admission": site.binding_admission,
            "residual_obligations": dict(site.residuals),
        },
    }


def _qualify(
    laws: list[Mapping[str, Any]],
    package_dir: Path,
    subject: Mapping[str, Any],
    loaded: LoadedEvidence,
) -> list[dict[str, Any]]:
    return [
        qualifier.qualify_obligation(
            receipt.obligation_entry(law),
            statement=str(law["statement"]),
            package_dir=package_dir,
            subject=subject,
            loaded=loaded,
        )
        for law in laws
    ]


def _body(
    site: Site, evidence: EvidenceInput | None, reproduction: str, runner_code_digest: str
) -> dict[str, Any]:
    closure = site.closure
    refs = closure.profile_refs
    profiles = [receipt.catalog_profile(ref) for ref in refs]
    required = [
        receipt.required(ref, profile, closure.archetype_ref)
        for ref, (_, profile) in zip(refs, profiles, strict=True)
    ]
    laws = [law for entries in required for law in entries]
    ids = [law["id"] for law in laws]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("the bound profiles declare no obligation, or declare one twice")
    subject = exact_subject(site)
    loaded = qualifier.load_input(evidence)
    observed = loaded.document
    repository, _, revision = closure.authority_revision.partition("@")
    coordinates: dict[str, Any] = {
        "canonical_authority": {
            "repository": repository,
            "revision": revision,
            "admitted": closure.release is not None,
            "release": closure.release.basis() if closure.release else None,
        },
        "profiles": [
            {"ref": ref, "digest": digest} for ref, (digest, _) in zip(refs, profiles, strict=True)
        ],
        "conformance_closure": {
            "schema": CLOSURE_SCHEMA,
            "digest": closure.digest,
            "authority_status": closure.authority_status,
            "compiler": dict(closure.compiler),
        },
        "profile_coverage": [
            receipt.coverage_entry(ref, profile, entries)
            for ref, (_, profile), entries in zip(refs, profiles, required, strict=True)
        ],
        "required_conformance_classes": receipt.required_classes(
            closure.authority_revision, closure.archetype_ref
        ),
        "site_build_evidence": loaded.coordinates,
    }
    outcome: dict[str, Any] = {
        "obligations": [receipt.obligation_entry(law) for law in laws],
        "overall_verdict": "unresolved",
        "site_build": (
            {k: observed[k] for k in ("producer", "toolchain", "observation")} if observed else None
        ),
        "qualifications": _qualify(laws, closure.package_dir, subject, loaded),
    }
    body: dict[str, Any] = {
        "schema": SCHEMA_ID_V5,
        "receipt_type": RECEIPT_TYPE,
        "exact_subject_ref": subject,
        "claim": receipt.CLAIM,
        "governing_coordinates": coordinates,
        "observation_or_outcome": outcome,
        "verification_basis": {
            "method": "source_inspection_and_bound_build_observation",
            "limitations": list(LIMITATIONS),
            "reproduction": reproduction,
        },
        "producer_identity": {
            "runner": RUNNER_ID,
            "version": RUNNER_VERSION,
            "code_digest": runner_code_digest,
            "receipt_schema_digest": sha256_file(SCHEMA_V5_PATH),
            "site_code_digest": code_digest(),
        },
        "evidence_grade": receipt.grade(closure.release, coordinates),
        "authority": dict(AUTHORITY),
    }
    outcome["birth_gate"] = receipt.birth_gate(body)
    return body


def run_site(
    request: ClosureRunRequest, *, runner_code_digest: str, now: datetime | None = None
) -> dict[str, Any]:
    """Verify and judge a website closure. Any input that does not verify refuses."""
    try:
        if not request.qualify:
            raise SiteRefused(f"a {CLOSURE_SCHEMA} run only qualifies; request it (--qualify)")
        if request.consumed_receipts:
            raise SiteRefused("a website consumes no package; no consumed receipt is read")
        site = verify(load_closure(request.closure_path))
        if request.source_revision not in (None, site.closure.source_revision):
            raise SiteRefused(
                f"source_revision {request.source_revision} is not the closure's "
                f"{site.closure.source_revision}"
            )
        body = _body(site, request.runtime_evidence, request.reproduction, runner_code_digest)
    except ValueError as exc:
        raise RunnerRefusal(f"website closure: {exc}") from exc
    body["emitted_at"] = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return finalize(body)


def rederive(sealed: Mapping[str, Any], closure_path: Path, evidence_path: Path | None) -> None:
    """Verify a receipt, then judge the supplied closure and evidence again and compare."""
    verify_receipt(sealed)
    bound = cast(Mapping[str, Any] | None, sealed["governing_coordinates"]["site_build_evidence"])
    if (bound is None) != (evidence_path is None):
        raise ReceiptInvalid("build evidence must be supplied exactly when the receipt binds it")
    evidence = (
        EvidenceInput(evidence_path, bound["bound_digest"]) if evidence_path and bound else None
    )
    try:
        fresh = _body(verify(load_closure(closure_path)), evidence, "", "")
    except ValueError as exc:
        raise ReceiptInvalid(f"the supplied inputs do not verify: {exc}") from exc
    for block in ("exact_subject_ref", "governing_coordinates", "observation_or_outcome"):
        old, new = sealed[block], fresh[block]
        if block == "observation_or_outcome":
            # Who judged is the producer's; what was judged and found must be the same.
            old, new = _judgements(old), _judgements(new)
        if old != new:
            raise ReceiptInvalid(f"{block} does not re-derive from the supplied inputs")


def _judgements(outcome: Mapping[str, Any]) -> dict[str, Any]:
    records = cast(list[Mapping[str, Any]], outcome["qualifications"])
    bare = [{k: v for k, v in r.items() if k != "qualifier"} for r in records]
    return {**outcome, "qualifications": bare}
