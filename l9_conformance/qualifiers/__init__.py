"""Independent qualifiers for obligations fixture replay can never prove.

A non-``fixture_replay`` obligation stays ``unresolved`` in every receipt (Quantum-L9/.github
v3.48.0 ``semantics/conformance_ir.schema.yaml``: such an obligation is never a pass through
fixture replay). A *qualification* is a separate, schema-validated, digest-bound evidence
record about that obligation, produced by an executed qualifier:

``qualified``
    the qualifier executed and its evidence satisfied every declared criterion;
``failed``
    the qualifier executed and its evidence violated a declared criterion;
``error``
    the qualifier could not execute to an outcome (unreadable, unparseable, tampered, or
    inapplicable input);
``unqualified``
    no qualifier executed (no criteria or no evidence is bound). Never defaulted to qualified.

A qualification never rewrites an obligation verdict, never admits, and grants no authority
(L9-EVIDENCE-001, L9-VALIDATION-001). Qualifiers read only already-bound artifact bytes and
IR files; nothing here imports or runs product code or the semantic compiler.

Every record is re-checkable from the receipt alone (:func:`check_record`) and, given the
artifact bytes, re-derivable (:func:`rederive`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Final, Literal, cast

from l9_conformance.digests import file_set_digest, sha256_canonical, sha256_file

Status = Literal["qualified", "failed", "error", "unqualified"]
STATUSES: Final[tuple[Status, ...]] = ("qualified", "failed", "error", "unqualified")
# Aggregation precedence over a set of qualifications: a definite violation outranks an
# execution error, which outranks the absence of evidence. ``qualified`` only when all are.
_NON_QUALIFIED_ORDER: Final[tuple[Status, ...]] = ("failed", "error", "unqualified")

QUALIFIED_CLASSES: Final = frozenset({"static_inspection", "external_runtime_evidence"})
PACKAGE_DIR: Final = Path(__file__).resolve().parent
SERVICE_RECEIPT: Final = "l9-conformance/conformance-receipt@6"


class QualificationInvalid(ValueError):
    """A recorded qualification does not re-check against its own evidence or subject."""


def aggregate(statuses: Iterable[Status]) -> Status:
    """``qualified`` only when non-empty and every member is qualified."""
    seen = list(statuses)
    if not seen:
        return "unqualified"
    if all(s == "qualified" for s in seen):
        return "qualified"
    for candidate in _NON_QUALIFIED_ORDER:
        if candidate in seen:
            return candidate
    return "unqualified"


def code_digest() -> str:
    """Digest of the qualifier code and criteria bytes (labels are package-relative)."""
    files = [
        {"path": p.relative_to(PACKAGE_DIR).as_posix(), "sha256": sha256_file(p)}
        for p in sorted(PACKAGE_DIR.rglob("*"))
        if p.is_file() and (p.suffix in (".py", ".yaml", ".json")) and "__pycache__" not in p.parts
    ]
    return file_set_digest(files)


def evidence_digest(evidence: Mapping[str, Any]) -> str:
    return sha256_canonical(evidence)


def derive_status(evidence: Mapping[str, Any]) -> Status:
    """errors -> error; findings -> failed; no executed rule -> unqualified; else qualified."""
    if evidence["errors"]:
        return "error"
    if evidence["findings"]:
        return "failed"
    if not evidence["rules"]:
        return "unqualified"
    return "qualified"


def qualify(
    obligations: Iterable[Mapping[str, Any]],
    *,
    product_ref: str,
    artifact_dir: Path,
    artifact_files: list[dict[str, str]],
    law_statements: Mapping[str, str],
    subject: Mapping[str, str],
    runtime_evidence: Any = None,
    loaded: Any = None,
    composed: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """One qualification record per (non-replay obligation, governing law) of a qualified class.

    ``subject`` carries the run's ``source_revision`` and node-artifact ``manifest_digest``;
    ``runtime_evidence`` is a ``runtime_evidence.EvidenceInput`` or None (none bound).
    ``loaded`` is that input already read once (``runtime_evidence.load_input``); a caller
    that also records the input's coordinates passes it, so the bytes judged are the bytes
    bound.

    ``composed`` is the ``exact_subject_ref`` of a subject stated by kind (receipt @4); its
    external evidence is installation evidence and its criteria are those of its kind.
    """
    from l9_conformance.qualifiers import installation, static_inspection
    from l9_conformance.qualifiers import runtime_evidence as runtime

    if loaded is None:
        loaded = (runtime if composed is None else installation).load_input(runtime_evidence)
    kind = str(cast(Mapping[str, Any], composed["subject"])["kind"]) if composed else None
    records: list[dict[str, Any]] = []
    for obligation in obligations:
        vclass = obligation["verification_class"]
        if vclass == "static_inspection":
            records.extend(
                static_inspection.qualify_obligation(
                    obligation,
                    product_ref=product_ref,
                    product_kind=kind,
                    artifact_dir=artifact_dir,
                    artifact_files=artifact_files,
                    law_statements=law_statements,
                )
            )
        elif vclass == "external_runtime_evidence" and composed is not None:
            records.extend(
                installation.qualify_obligation(
                    obligation,
                    product_kind=str(kind),
                    subject=composed,
                    loaded=loaded,
                    law_statements=law_statements,
                )
            )
        elif vclass == "external_runtime_evidence":
            records.extend(
                runtime.qualify_obligation(
                    obligation,
                    product_ref=product_ref,
                    subject=subject,
                    loaded=loaded,
                    law_statements=law_statements,
                )
            )
    return records


def check_records(receipt: Mapping[str, Any]) -> None:
    """Re-check every recorded qualification against the receipt alone.

    Coverage is part of the check: when a receipt carries qualifications, every obligation of
    a qualified class must carry exactly one record per governing law (one law-less record
    when it has none), and no other obligation may carry any.
    """
    from l9_conformance.qualifiers import installation, runtime_evidence, site, static_inspection

    exact = cast(Mapping[str, Any], receipt["exact_subject_ref"])
    by_kind = "subject" in exact
    website = by_kind and cast(Mapping[str, Any], exact["subject"])["kind"] == "website"
    checkers = {
        "static_inspection": static_inspection.check_record,
        "external_runtime_evidence": (
            installation.check_record if by_kind else runtime_evidence.check_record
        ),
    }
    if website:
        checkers = dict.fromkeys(checkers, site.check_record)
    if receipt["schema"] == SERVICE_RECEIPT:
        # Receipt @6 derives these again from the evidence it embeds (service_receipt.receipt).
        from l9_conformance.qualifiers import service_run

        checkers["external_runtime_evidence"] = service_run.check_record
    outcome = cast(Mapping[str, Any], receipt["observation_or_outcome"])
    records = cast(list[Mapping[str, Any]], outcome.get("qualifications") or [])
    obligations = {
        str(o["obligation_id"]): o for o in cast(list[Mapping[str, Any]], outcome["obligations"])
    }
    seen: set[tuple[str, str | None]] = set()
    for record in records:
        oid = str(record["obligation_id"])
        key = (oid, cast(str | None, record["law_ref"]))
        if key in seen:
            raise QualificationInvalid(f"duplicate qualification for {oid} {key[1]}")
        seen.add(key)
        obligation = obligations.get(oid)
        if obligation is None:
            raise QualificationInvalid(f"qualification names unknown obligation {oid}")
        if obligation["verification_class"] != record["verification_class"]:
            raise QualificationInvalid(
                f"qualification of {oid} is {record['verification_class']}, obligation is "
                f"{obligation['verification_class']}"
            )
        if record["verification_class"] not in QUALIFIED_CLASSES:
            raise QualificationInvalid(
                f"no qualifier exists for verification class {record['verification_class']}"
            )
        if (
            evidence_digest(cast(Mapping[str, Any], record["evidence"]))
            != record["evidence_digest"]
        ):
            raise QualificationInvalid(f"qualification of {oid}: evidence_digest mismatch")
        checkers[str(record["verification_class"])](record, obligation, receipt)
    for oid, obligation in obligations.items():
        if obligation["verification_class"] not in QUALIFIED_CLASSES:
            continue
        laws = cast(list[Mapping[str, Any]], obligation.get("governing_laws") or [])
        expected: set[tuple[str, str | None]] = (
            {(oid, str(law["law_ref"])) for law in laws} if laws else {(oid, None)}
        )
        missing = expected - seen
        if missing:
            raise QualificationInvalid(
                f"qualification coverage incomplete: {sorted(str(m[1]) for m in missing)} of {oid}"
            )


def by_obligation(records: Iterable[Mapping[str, Any]]) -> dict[str, Status]:
    """Aggregate status per obligation id."""
    grouped: dict[str, list[Status]] = {}
    for record in records:
        grouped.setdefault(str(record["obligation_id"]), []).append(cast(Status, record["status"]))
    return {oid: aggregate(statuses) for oid, statuses in grouped.items()}


def rederive(
    receipt: Mapping[str, Any],
    artifact_dir: Path,
    fixture_ir_bytes: bytes,
    runtime_evidence_path: Path | None = None,
) -> None:
    """Re-execute every qualifier against the supplied bytes and compare.

    The supplied tree is checked against the receipt's bound node-artifact files by the
    qualifier as it reads them, and the supplied runtime evidence against the digest the
    receipt binds; any difference in any record is QualificationInvalid.
    """
    from l9_conformance.qualifiers import law_index
    from l9_conformance.qualifiers.runtime_evidence import EvidenceInput

    outcome = cast(Mapping[str, Any], receipt["observation_or_outcome"])
    recorded = cast(list[Mapping[str, Any]], outcome.get("qualifications") or [])
    obligations = cast(list[Mapping[str, Any]], outcome["obligations"])
    if receipt["schema"] == SERVICE_RECEIPT:
        # What stands on embedded evidence was derived again when the receipt was verified.
        recorded, obligations = (
            [r for r in rows if r["verification_class"] == "static_inspection"]
            for rows in (recorded, obligations)
        )
    subject = cast(Mapping[str, Any], receipt["exact_subject_ref"])
    composed = subject if "subject" in subject else None
    artifact = cast(Mapping[str, Any], subject["subject" if composed else "node_artifact"])
    implementation = cast(Mapping[str, Any], subject["implementation"])
    bound = cast(
        Mapping[str, Any] | None,
        cast(Mapping[str, Any], receipt["governing_coordinates"]).get("runtime_evidence"),
    )
    if (bound is None) != (runtime_evidence_path is None):
        raise QualificationInvalid(
            "runtime evidence must be supplied exactly when the receipt binds it"
        )
    evidence_input = (
        None
        if bound is None or runtime_evidence_path is None
        else EvidenceInput(runtime_evidence_path, cast(str | None, bound["bound_digest"]))
    )
    fresh = qualify(
        obligations,
        product_ref=str(subject["product_ref"]),
        artifact_dir=artifact_dir,
        artifact_files=cast(list[dict[str, str]], artifact["files"]),
        law_statements=law_index.statements(fixture_ir_bytes),
        subject={
            "source_revision": str(implementation["source_revision"]),
            "manifest_digest": str(artifact["manifest_digest"]),
        },
        runtime_evidence=evidence_input,
        composed=composed,
    )

    def keyed(items: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str | None], Any]:
        return {
            (str(r["obligation_id"]), cast(str | None, r["law_ref"])): {
                k: v for k, v in r.items() if k != "qualifier"
            }
            for r in items
        }

    old, new = keyed(recorded), keyed(fresh)
    if old.keys() != new.keys():
        raise QualificationInvalid("re-derived qualifications cover different obligations")
    for key in sorted(old, key=str):
        if old[key] != new[key]:
            raise QualificationInvalid(
                f"qualification of {key[0]} {key[1]} does not re-derive from the supplied bytes"
            )
