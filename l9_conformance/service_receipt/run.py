"""Run a service closure and seal receipt @6 (ADR-008, not in effect): the cases run as for @4."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

from l9_conformance import closure, node_artifact
from l9_conformance.composed.composition import CompositionRefused
from l9_conformance.digests import sha256_file
from l9_conformance.qualifiers import law_index
from l9_conformance.receipt import ReceiptInvalid
from l9_conformance.runner import (
    CaseOutcome,
    ClosureRunRequest,
    RunnerRefusal,
    ServiceEvidence,
    run,
    verify_closure,
)
from l9_conformance.service.declared import NotAService, load
from l9_conformance.service_receipt import evidence
from l9_conformance.service_receipt.receipt import sealed


def run_service(
    request: ClosureRunRequest, bound: ServiceEvidence, *, now: datetime | None = None
) -> dict[str, Any]:
    """Refuses, without a receipt, whatever is not a service or cannot be embedded as bound."""
    if request.runtime_evidence is not None:
        raise RunnerRefusal(
            "receipt @6 takes no installation evidence: R1 of the service run is that proof"
        )
    try:
        declared = load(request.closure_path)
        documents = {
            evidence.SERVICE_RUN: evidence.embedded(evidence.SERVICE_RUN, bound.service_run),
            evidence.SIGN_IN: evidence.embedded(evidence.SIGN_IN, bound.sign_in),
        }
    except (
        closure.ClosureRefused,
        node_artifact.ArtifactRefused,
        CompositionRefused,
        NotAService,
        evidence.EvidenceRefused,
    ) as exc:
        raise RunnerRefusal(f"receipt @6: {exc}") from exc
    inner = verify_closure(replace(request, qualify=True, service_evidence=None))
    statements = law_index.statements(inner.fixture_ir_path.read_bytes())
    # The run reads it after this. Whoever changes it meanwhile has another catalog than recorded.
    catalog = sha256_file(inner.catalog_index)

    def seal(body: dict[str, Any], outcomes: list[CaseOutcome]) -> dict[str, Any]:
        if sha256_file(inner.catalog_index) != catalog:
            raise RunnerRefusal("receipt @6: the catalog was changed during the run")
        try:
            return sealed(body, outcomes, declared, documents, statements, catalog)
        except ReceiptInvalid as exc:
            raise RunnerRefusal(f"receipt @6: {exc}") from exc

    return run(inner, now=now, seal=seal)
