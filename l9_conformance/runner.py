"""Conformance runner: verify every bound digest, execute each case in isolation, emit a receipt.

Order of operations is fixed and fail-closed:

1. Verify the conformance IR bytes against the caller-supplied digest, then parse.
2. Verify the fixture IR bytes against the digest the conformance IR binds.
3. Resolve every profile ref against this repository's catalog and verify its digest.
4. Verify the rendered suite directory holds exactly the files the IR binds, byte-exact.
5. Verify the node artifact manifest digest, then that the artifact directory holds
   exactly the manifest's files, byte-exact.

Any mismatch, missing file, or unexpected file raises :class:`RunnerRefusal` and no
receipt is produced. Only then is peer-supplied suite code executed, one case per
fresh temporary directory and fresh interpreter process.

Verdict mapping never yields a false pass: a case passes only when pytest reports
exactly one collected test with no failure, error, or skip and a zero exit status.

A dependency subject (``l9.conformance-closure/v2``, ADR-002) follows the same order. Its
suite is a bound case table that the runner's own ``local-call/v2`` executor runs in-process,
its subject is bound source, and it has no harness. A v3 closure (ADR-003) also binds the
compiled package and the packages it consumes (:mod:`l9_conformance.composed.composition`). A
website closure (v4, ADR-004) has no case to execute: :mod:`l9_conformance.site.run` runs it. For
every run, an obligation a bound profile carries must be governed by the conformance IR (step 3), or
the run refuses.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, cast

import yaml
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError
from defusedxml.ElementTree import parse as parse_xml

from l9_conformance import (
    CATALOG_INDEX_RESOURCE,
    RECEIPT_SCHEMA_RESOURCE,
    RUNNER_ID,
    RUNNER_VERSION,
    closure,
    harness,
    ir,
    ir_v1,
    node_artifact,
    qualifiers,
    resource_path,
)
from l9_conformance.composed import authority, code_digest, composition, ports
from l9_conformance.digests import file_set_digest, sha256_bytes, sha256_canonical, sha256_file
from l9_conformance.qualifiers import installation, law_index
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput, LoadedEvidence
from l9_conformance.qualifiers.runtime_evidence import load_input as load_runtime_evidence
from l9_conformance.receipt import (
    AUTHORITY,
    CLAIM,
    RECEIPT_TYPE,
    SCHEMA_ID,
    SCHEMA_ID_V2,
    SCHEMA_ID_V3,
    SCHEMA_ID_V4,
    SCHEMA_V2_PATH,
    SCHEMA_V3_PATH,
    SCHEMA_V4_PATH,
    Verdict,
    aggregate,
    birth_gate,
    composed_birth_gate,
    composition_outcome,
    finalize,
    overall_from_obligations,
)
from l9_conformance.site.subject import is_site_closure

CATALOG_INDEX: Final = resource_path(CATALOG_INDEX_RESOURCE)
PACKAGE_DIR: Final = Path(__file__).resolve().parent
SCHEMA_FILE: Final = resource_path(RECEIPT_SCHEMA_RESOURCE)
# Logical producer-code labels, fixed whatever the install layout (receipt behaviour of
# b9d8153: code files labelled ``l9_conformance/<name>.py``, the schema ``schemas/...``).
PRODUCER_CODE_LABEL: Final = "l9_conformance"
PRODUCER_SCHEMA_LABEL: Final = "schemas/conformance-receipt-1.schema.json"

# Operator decision D3 (relayed 2026-11-12): process-level isolation is accepted for
# rehearsal and canonical grade; the receipt records exactly what was achieved.
ISOLATION_ACHIEVED: Final = "fresh_tempdir_fresh_process_scrubbed_env"
ISOLATION_LEVEL: Final = "process"
ISOLATION_NETWORK: Final = "best_effort_unrestricted"
ISOLATION_LIMITATIONS: Final = (
    "no container, network namespace, or filesystem sandbox",
    "network is not blocked; proxy and credential environment variables are not passed to cases",
)
PYTEST_NO_TESTS_COLLECTED: Final = 5
# local-call/v2 (ADR-002): this runner's own executor, packaged data, laid beside the bound
# case table for each case and recorded in the receipt (suite_executor).
# local-witness/v1 (ADR-003) is executed the same way, by its own executor.
EXECUTOR_RESOURCES: Final[Mapping[str, str]] = {
    layout: f"local_call/{name}" for layout, name in ir_v1.EXECUTOR_FILES.items()
}
IN_PROCESS_LIMITATION: Final = (
    "the subject is called in the executor's own process: the case verdict is the executor's "
    "outcome record cross-checked with JUnit, and the subject is not isolated from either"
)


class RunnerRefusal(RuntimeError):
    """A bound input could not be verified. No receipt is emitted."""


@dataclass(frozen=True)
class RunRequest:
    ir_path: Path
    ir_digest: str
    fixture_ir_path: Path
    suite_dir: Path
    artifact_dir: Path
    artifact_manifest_path: Path
    artifact_manifest_digest: str
    source_revision: str
    bound_source_digest: str | None = None
    timeout_seconds: float = 120.0
    python_executable: str = sys.executable
    catalog_index: Path = CATALOG_INDEX
    reproduction: str = "python3 scripts/run_conformance.py <bound inputs>"
    harness: harness.HarnessRequest | None = None
    # l9.conformance-ir/v1 only: the digest-bound suite binding and the IR's expected
    # semantic digest (canonical JSON), both required for a v1 IR.
    suite_binding_path: Path | None = None
    suite_binding_digest: str | None = None
    ir_semantic_digest: str | None = None
    # Governing semantic source files used by the run (e.g. the F1 schemas), as
    # (ref, local path). Each is hashed by raw bytes and recorded; refs must be unique.
    semantic_sources: tuple[tuple[str, Path], ...] = ()
    # Set only by run_closure: the closure's suite as an in-memory v1 suite binding (its
    # IR is bound by raw digest in the closure), and the verified closure itself.
    suite_binding: ir_v1.SuiteBinding | None = None
    bound_closure: closure.Closure | None = None
    # Run the independent qualifiers (l9_conformance.qualifiers) over the verified inputs
    # before any peer code executes, and record their evidence as ``qualifications``.
    qualify: bool = False
    # External runtime evidence (l9-conformance/runtime-evidence@1, or for a v3 closure
    # l9-conformance/installation-evidence@1) and the sha256 the caller binds it to; read only
    # by a qualifying run, and only when bound.
    runtime_evidence: EvidenceInput | None = None
    # v3 closure only: the receipts of the packages the subject consumes.
    consumed_receipts: tuple[Path, ...] = ()


@dataclass(frozen=True)
class ServiceEvidence:
    """Asks for the draft receipt @6 of a service (ADR-008), which is not in effect, and binds the
    evidence documents it embeds. Without it a service gets receipt @4."""

    service_run: EvidenceInput | None = None
    sign_in: EvidenceInput | None = None


@dataclass(frozen=True)
class ClosureRunRequest:
    """Run a compiler closure (``birth-closure`` output, v1 to v3) or a website closure (v4)."""

    closure_path: Path
    product_root: Path
    source_revision: str | None = None  # when given, must equal the closure's
    timeout_seconds: float = 120.0
    python_executable: str = sys.executable
    catalog_index: Path = CATALOG_INDEX
    reproduction: str = "python3 scripts/run_conformance.py --closure <closure.json> <inputs>"
    qualify: bool = False
    runtime_evidence: EvidenceInput | None = None
    consumed_receipts: tuple[Path, ...] = ()
    service_evidence: ServiceEvidence | None = None


@dataclass(frozen=True)
class CaseOutcome:
    case_id: str
    verdict: Verdict
    detail: str
    exit_code: int | None
    junit_digest: str | None
    # v3: the consumed products whose bound bytes this case imported.
    loaded_packages: tuple[str, ...] = ()
    # v3: the calls of generated adapters, for ports.derive. Only receipt @6 records them.
    port_calls: ports.PortCalls | None = None


@dataclass
class _Verified:
    conformance_ir: ir.ConformanceIR
    artifact: node_artifact.NodeArtifact
    bound_source_digest: str
    unpublished_profiles: tuple[str, ...]
    harness: harness.HarnessBinding | None = None
    semantic_sources: tuple[ir.RefDigest, ...] = ()
    profiles: tuple[ir.RefDigest, ...] = ()
    fixture_raw_digest: str = ""
    fixture_semantic_digest: str | None = None
    # Fixture IR law ref -> declared verification class (v1 law_index), for the birth gate.
    laws: Mapping[str, str] | None = None
    # What each bound profile requires, verified against the IR (receipt @3 records it).
    profile_coverage: tuple[dict[str, Any], ...] = ()
    composition: composition.Composition | None = None


def _rel_files(root: Path) -> set[str]:
    return {
        p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() or p.is_symlink()
    }


def _check_exact_tree(root: Path, expected: Mapping[str, str], label: str) -> None:
    if not root.is_dir():
        raise RunnerRefusal(f"{label}: directory {root} is missing")
    for p in root.rglob("*"):
        if p.is_symlink():
            raise RunnerRefusal(f"{label}: symlink {p.relative_to(root).as_posix()} is not allowed")
    present = _rel_files(root)
    missing = sorted(set(expected) - present)
    extra = sorted(present - set(expected))
    if missing:
        raise RunnerRefusal(f"{label}: bound files missing: {missing}")
    if extra:
        raise RunnerRefusal(f"{label}: unbound files present: {extra}")
    for rel, digest in sorted(expected.items()):
        actual = sha256_file(root / rel)
        if actual != digest:
            raise RunnerRefusal(
                f"{label}: digest mismatch for {rel}: bound {digest}, actual {actual}"
            )


def _load_catalog(index: Path) -> dict[str, tuple[str, str, Path]]:
    """Profile id -> (catalog digest, catalog status, profile file path)."""
    data = cast(Mapping[str, Any], yaml.safe_load(index.read_text(encoding="utf-8")))
    profiles = cast(list[Mapping[str, Any]], data.get("profiles") or [])
    return {
        str(p["id"]): (str(p["digest"]), str(p.get("status", "")), _profile_path(index, p))
        for p in profiles
    }


def _profile_path(index: Path, entry: Mapping[str, Any]) -> Path:
    """Resolve a catalog entry path, refusing anything outside the catalog directory.

    The path is relative to the repository root (the INDEX's parent's parent). An
    absolute path, a ``..`` component, or a path that resolves (following symlinked
    parents) outside the catalog directory is refused, so the hashed "profile bytes"
    can only come from the catalog itself.
    """
    raw = entry.get("path")
    if not isinstance(raw, str) or not raw:
        raise RunnerRefusal(f"catalog entry {entry.get('id')!r} has no path")
    rel = Path(raw)
    if rel.is_absolute() or ".." in rel.parts:
        raise RunnerRefusal(f"catalog entry {entry.get('id')!r} path {raw!r} is not contained")
    catalog_dir = index.resolve().parent
    resolved = (index.resolve().parents[1] / rel).resolve()
    if not resolved.is_relative_to(catalog_dir):
        raise RunnerRefusal(
            f"catalog entry {entry.get('id')!r} path {raw!r} resolves outside {catalog_dir}"
        )
    return resolved


def verify_inputs(request: RunRequest) -> _Verified:
    """Steps 1-5. Raises RunnerRefusal on any unverifiable binding."""
    _interpreter(request.python_executable)
    if not request.ir_path.is_file():
        raise RunnerRefusal(f"conformance IR {request.ir_path} is missing")
    ir_bytes = request.ir_path.read_bytes()
    if sha256_bytes(ir_bytes) != request.ir_digest:
        raise RunnerRefusal(
            f"conformance IR digest mismatch: bound {request.ir_digest}, "
            f"actual {sha256_bytes(ir_bytes)}"
        )
    conformance_ir = _load_ir(request, ir_bytes)

    if not request.fixture_ir_path.is_file():
        raise RunnerRefusal(f"fixture IR {request.fixture_ir_path} is missing")
    fixture_raw = sha256_file(request.fixture_ir_path)
    fixture_digest = fixture_raw
    fixture_semantic: str | None = None
    if conformance_ir.fixture_digest_kind == "semantic":
        try:
            fixture_digest = sha256_canonical(yaml.safe_load(request.fixture_ir_path.read_bytes()))
            fixture_semantic = fixture_digest
        except yaml.YAMLError as exc:
            raise RunnerRefusal(f"fixture IR unparseable: {exc}") from exc
    if fixture_digest != conformance_ir.fixture_ir.digest:
        raise RunnerRefusal(
            f"fixture IR digest mismatch: bound {conformance_ir.fixture_ir.digest}, "
            f"actual {fixture_digest}"
        )

    catalog = _load_catalog(request.catalog_index)
    unpublished: list[str] = []
    resolved_profiles: list[ir.RefDigest] = []
    profile_paths: list[Path] = []
    for profile in conformance_ir.profiles:
        if profile.ref not in catalog:
            raise RunnerRefusal(
                f"profile {profile.ref} does not resolve in the l9-conformance catalog"
            )
        catalog_digest, catalog_status, profile_path = catalog[profile.ref]
        if profile.digest == ir_v1.PROFILE_DIGEST_FROM_CATALOG:
            # A v1 profile ref carries no digest: bind the catalog's, then the file bytes.
            profile = ir.RefDigest(ref=profile.ref, digest=catalog_digest)
        if catalog_digest != profile.digest:
            raise RunnerRefusal(
                f"profile {profile.ref} digest mismatch: bound {profile.digest}, "
                f"catalog {catalog_digest}"
            )
        # The index only asserts a digest; the profile bytes themselves must match it.
        if not profile_path.is_file() or profile_path.is_symlink():
            raise RunnerRefusal(f"profile {profile.ref} file {profile_path} is missing")
        file_digest = sha256_file(profile_path)
        if file_digest != profile.digest:
            raise RunnerRefusal(
                f"profile {profile.ref} file digest mismatch: bound {profile.digest}, "
                f"file {file_digest}"
            )
        if catalog_status != "published":
            unpublished.append(profile.ref)
        resolved_profiles.append(profile)
        profile_paths.append(profile_path)
    coverage = _profile_coverage(
        list(zip(resolved_profiles, profile_paths, strict=True)),
        conformance_ir,
        request.bound_closure,
        request.catalog_index,
    )

    suite_paths = {f.path for f in conformance_ir.suite_files}
    case_files = set(suite_paths)
    executor = ir_v1.EXECUTOR_FILES.get(str(conformance_ir.suite_layout))
    if executor is not None:
        # The one test of such a case is the runner's own executor file.
        case_files.add(executor)
    _check_exact_tree(
        request.suite_dir, {f.path: f.sha256 for f in conformance_ir.suite_files}, "rendered suite"
    )
    if conformance_ir.closure_digest is not None:
        _check_suite_closure(
            request.suite_dir, conformance_ir.closure_digest, conformance_ir.suite_layout
        )
    for obligation in conformance_ir.obligations:
        for case in obligation.cases:
            if case.nodeid.split("::", 1)[0] not in case_files:
                raise RunnerRefusal(
                    f"case {case.case_id}: nodeid {case.nodeid} is not in the bound suite"
                )

    try:
        artifact = node_artifact.load(
            request.artifact_dir, request.artifact_manifest_path, request.artifact_manifest_digest
        )
    except node_artifact.ArtifactRefused as exc:
        raise RunnerRefusal(str(exc)) from exc
    if artifact.product_ref is not None and artifact.product_ref != conformance_ir.product_ref:
        raise RunnerRefusal(
            f"node artifact product_ref {artifact.product_ref} is not the IR subject "
            f"{conformance_ir.product_ref}"
        )
    bound = request.bound_closure
    in_process = bound is not None and bound.in_process
    composed: composition.Composition | None = None
    if bound is not None and in_process:
        if request.harness is not None:
            raise RunnerRefusal(
                f"a {bound.subject_kind} subject binds no conformance driver harness"
            )
        try:
            closure.check_dependency_subject(bound, artifact)
            if bound.package is not None:
                composed = composition.verify(bound, artifact, request.consumed_receipts)
        except (closure.ClosureRefused, composition.CompositionRefused) as exc:
            raise RunnerRefusal(f"conformance closure: {exc}") from exc
    if request.consumed_receipts and composed is None:
        raise RunnerRefusal("consumed-package receipts are read only for a v3 closure")
    bound_source = artifact.bound_source_digest or request.bound_source_digest
    if bound_source is None:
        raise RunnerRefusal("bound source digest is neither derivable nor supplied")
    if request.bound_source_digest is not None and request.bound_source_digest != bound_source:
        raise RunnerRefusal(
            f"bound source digest mismatch: supplied {request.bound_source_digest}, "
            f"derived {bound_source}"
        )
    sources: list[ir.RefDigest] = list(conformance_ir.semantic_sources)
    if request.bound_closure is not None:
        sources.extend(request.bound_closure.schema_sources)
    for ref, path in request.semantic_sources:
        if not ref:
            raise RunnerRefusal("semantic source ref must not be empty")
        if not path.is_file() or path.is_symlink():
            raise RunnerRefusal(f"semantic source {ref} file {path} is missing or a symlink")
        sources.append(ir.RefDigest(ref=ref, digest=sha256_file(path)))
    refs = [s.ref for s in sources]
    if len(refs) != len(set(refs)):
        raise RunnerRefusal("semantic source refs must be unique")
    harness_binding: harness.HarnessBinding | None = None
    if request.harness is not None:
        try:
            harness_binding = harness.bind(request.harness)
        except harness.HarnessRefused as exc:
            raise RunnerRefusal(str(exc)) from exc
    if request.bound_closure is not None and not in_process:
        if harness_binding is None:
            raise RunnerRefusal("a closure run requires its conformance driver harness")
        try:
            closure.check_driver(request.bound_closure, harness_binding)
        except closure.ClosureRefused as exc:
            raise RunnerRefusal(f"conformance closure: {exc}") from exc
    return _Verified(
        conformance_ir=conformance_ir,
        artifact=artifact,
        bound_source_digest=bound_source,
        unpublished_profiles=tuple(unpublished),
        harness=harness_binding,
        semantic_sources=tuple(sources),
        profiles=tuple(resolved_profiles),
        fixture_raw_digest=fixture_raw,
        fixture_semantic_digest=fixture_semantic,
        laws=_laws(request, conformance_ir),
        profile_coverage=tuple(coverage),
        composition=composed,
    )


def _profile_document(ref: str, path: Path) -> Mapping[str, Any]:
    try:
        document = yaml.safe_load(path.read_bytes())
    except yaml.YAMLError as exc:
        raise RunnerRefusal(f"profile {ref} is unparseable: {exc}") from exc
    if not isinstance(document, Mapping):
        raise RunnerRefusal(f"profile {ref} is not a mapping")
    return cast(Mapping[str, Any], document)


def _profile_obligations(ref: str, document: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The (law_ref, verification_class) of every obligation the profile carries."""
    raw = document.get("obligations")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise RunnerRefusal(f"profile {ref} obligations: expected list")
    out: list[tuple[str, str]] = []
    for i, item in enumerate(cast(list[Any], raw)):
        entry: Mapping[str, Any] = (
            cast(Mapping[str, Any], item) if isinstance(item, Mapping) else {}
        )
        law_ref, vclass = entry.get("law_ref"), entry.get("verification_class")
        if not isinstance(law_ref, str) or not law_ref or vclass not in ir.VERIFICATION_CLASSES:
            raise RunnerRefusal(
                f"profile {ref} obligations[{i}] has no interpretable law_ref and "
                "verification_class; an obligation that cannot be read cannot be covered"
            )
        out.append((law_ref, str(vclass)))
    return out


def _catalog_fixture_sets(index: Path, ref: str) -> list[Any]:
    """The product fixture sets the catalog index pins for this profile."""
    data = cast(Mapping[str, Any], yaml.safe_load(index.read_text(encoding="utf-8")))
    block = cast(Mapping[str, Any], data.get("product_fixture_sets") or {})
    sets = block.get(ref)
    return cast(list[Any], sets) if isinstance(sets, list) else []


def _pinned_fixture_set(
    ref: str, document: Mapping[str, Any], product_ref: str, index: Path
) -> tuple[str, str] | None:
    """The (ref, digest) of the fixture set pinned for this product under this profile; None
    when the profile has no ``product_fixture_sets`` block. The profile either lists its sets
    itself or states that the catalog index pins them (``pinned_in: catalog_index``), so that
    a product is added without changing the profile. No set, or more than one, for the product
    refuses: its behavioural cases would be bound by nothing."""
    raw = document.get("product_fixture_sets")
    if raw is None:
        return None
    block: Mapping[str, Any] = cast(Mapping[str, Any], raw) if isinstance(raw, Mapping) else {}
    sets: Any = block.get("sets")
    if "sets" not in block and block.get("pinned_in") == "catalog_index":
        sets = _catalog_fixture_sets(index, ref)
    if not isinstance(sets, list):
        raise RunnerRefusal(f"profile {ref} product_fixture_sets.sets: expected list")
    pinned = [
        cast(Mapping[str, Any], entry)
        for entry in cast(list[Any], sets)
        if isinstance(entry, Mapping)
        and cast(Mapping[str, Any], entry).get("product_ref") == product_ref
    ]
    if len(pinned) != 1:
        raise RunnerRefusal(
            f"profile {ref} pins {len(pinned)} product fixture sets for {product_ref}; "
            "exactly one is required"
        )
    set_ref, digest = pinned[0].get("ref"), pinned[0].get("digest")
    if not isinstance(set_ref, str) or not isinstance(digest, str) or not set_ref or not digest:
        raise RunnerRefusal(f"profile {ref} product fixture set for {product_ref} is unreadable")
    return set_ref, digest


def _profile_coverage(
    profiles: list[tuple[ir.RefDigest, Path]],
    conformance_ir: ir.ConformanceIR,
    bound: closure.Closure | None,
    index: Path,
) -> list[dict[str, Any]]:
    """Fail closed when the IR omits what a bound profile requires (issue #13, ADR-002).

    Resolving a profile proves only that its bytes are the catalog's. Every obligation the
    profile carries must also be governed by a conformance IR obligation of the same
    verification class; otherwise an IR that drops obligations would still bind the profile.
    For a dependency closure, a profile that pins product fixture sets must pin exactly the
    set the closure was lowered from.
    """
    governed: dict[str, set[str]] = {}
    for obligation in conformance_ir.obligations:
        for law_ref in obligation.governing_refs:
            governed.setdefault(law_ref, set()).add(obligation.verification_class)
    composed = bound is not None and bound.package is not None
    out: list[dict[str, Any]] = []
    for profile, path in profiles:
        document = _profile_document(profile.ref, path)
        law_refs: list[str] = []
        for law_ref, vclass in _profile_obligations(profile.ref, document):
            if law_ref not in governed:
                raise RunnerRefusal(
                    f"profile {profile.ref} carries an obligation under {law_ref} that no "
                    "conformance IR obligation governs"
                )
            if vclass not in governed[law_ref]:
                raise RunnerRefusal(
                    f"profile {profile.ref} verifies {law_ref} by {vclass}; the conformance "
                    f"IR governs it only by {sorted(governed[law_ref])}"
                )
            law_refs.append(law_ref)
        entry: dict[str, Any] = {
            "ref": profile.ref,
            "declared_obligations": len(law_refs),
            "law_refs": law_refs,
        }
        if composed and bound is not None:
            entry["conformance_class"] = str(document.get("conformance_class"))
            problem = authority.scope_mismatch(
                document.get("scope"), bound.subject_kind, str(bound.archetype_ref)
            )
            if problem:
                raise RunnerRefusal(f"profile {profile.ref} does not apply: {problem}")
        if bound is not None and bound.in_process:
            pinned = _pinned_fixture_set(profile.ref, document, bound.product_ref, index)
            declared = {s.profile_ref: (s.ref, s.digest) for s in bound.fixture_case_sets}
            if pinned is not None:
                if declared.get(profile.ref) != pinned:
                    raise RunnerRefusal(
                        f"profile {profile.ref} pins product fixture set {pinned[0]} at "
                        f"{pinned[1]}; the closure declares {declared.get(profile.ref)}"
                    )
                entry["product_fixture_set"] = {"ref": pinned[0], "digest": pinned[1]}
        out.append(entry)
    return out


def _laws(request: RunRequest, conformance_ir: ir.ConformanceIR) -> Mapping[str, str] | None:
    """A v1 fixture IR's law_index (ref -> verification class), cross-checked with the IR.

    An obligation's verification class is its law's (conformance IR schema); a
    disagreement is an incoherent IR and refuses. A governing ref absent from the index
    stays unmapped (recorded as null) and never makes a run birth-passable.
    """
    if conformance_ir.schema != ir_v1.SCHEMA:
        return None
    document = yaml.safe_load(request.fixture_ir_path.read_bytes())
    index = (
        cast(Mapping[str, Any], document).get("law_index")
        if isinstance(document, Mapping)
        else None
    )
    if not isinstance(index, list):
        return None
    laws: dict[str, str] = {}
    for raw in cast(list[Any], index):
        if isinstance(raw, Mapping):
            entry = cast(Mapping[str, Any], raw)
            ref, vclass = entry.get("law_ref"), entry.get("verification_class")
            if isinstance(ref, str) and vclass in ir.VERIFICATION_CLASSES:
                laws[ref] = str(vclass)
    for obligation in conformance_ir.obligations:
        for ref in obligation.governing_refs:
            if ref in laws and laws[ref] != obligation.verification_class:
                raise RunnerRefusal(
                    f"obligation {obligation.obligation_id}: verification class "
                    f"{obligation.verification_class} is not its law {ref}'s {laws[ref]}"
                )
    if request.bound_closure is not None and request.bound_closure.package is not None:
        governed = {ref for o in conformance_ir.obligations for ref in o.governing_refs}
        if dropped := sorted(set(laws) - governed):
            raise RunnerRefusal(f"the fixture IR's laws {dropped} govern no obligation")
    return laws


def _verify_closure_bindings(
    bound: closure.Closure, request: ClosureRunRequest
) -> tuple[ir_v1.SuiteBinding, harness.HarnessRequest | None]:
    closure.check_source_revision(bound, request.source_revision)
    closure.check_ir(bound)
    closure.law_index(bound)
    try:
        _check_exact_tree(
            bound.suite_dir, {f.path: f.sha256 for f in bound.suite_files}, "rendered suite"
        )
    except RunnerRefusal as exc:
        raise closure.ClosureRefused(str(exc)) from exc
    if bound.in_process:
        # No driver, no harness, no product root: the subject is the closure's bound source.
        if bound.package is None and (request.qualify or request.runtime_evidence is not None):
            raise closure.ClosureRefused(
                f"no qualifier is defined for a dependency subject of {closure.CLOSURE_SCHEMA_V2}, "
                f"which binds no package; run without qualify or bind {closure.CLOSURE_SCHEMA_V3}"
            )
        binding = closure.suite_binding(bound)
        closure.check_no_gate_surface(bound)
        if bound.suite_binding == closure.LOCAL_WITNESS_BINDING:
            closure.check_witness_index(bound)
        else:
            closure.check_local_call_table(bound)
        return binding, None
    closure.check_suite_table(bound)
    return closure.suite_binding(bound), closure.harness_request(bound, request.product_root)


def verify_closure(request: ClosureRunRequest) -> RunRequest:
    """Verify what a compiler closure (v1, v2 or v3) declares; return the runner's request.

    The returned request carries the closure, so :func:`verify_inputs` then applies every
    runner check (IR parse, fixture IR semantic digest, suite bytes, node artifact,
    ruling-D5 harness binding, driver digest) before anything executes.
    """
    try:
        bound = closure.load(request.closure_path)
        binding, harness_request = _verify_closure_bindings(bound, request)
    except closure.ClosureRefused as exc:
        raise RunnerRefusal(f"conformance closure: {exc}") from exc
    return RunRequest(
        ir_path=bound.ir_path,
        ir_digest=bound.ir_digest,
        fixture_ir_path=bound.fixture_ir_path,
        suite_dir=bound.suite_dir,
        artifact_dir=bound.artifact_dir,
        artifact_manifest_path=bound.artifact_manifest_path,
        artifact_manifest_digest=bound.artifact_manifest_digest,
        source_revision=bound.source_revision,
        timeout_seconds=request.timeout_seconds,
        python_executable=request.python_executable,
        catalog_index=request.catalog_index,
        reproduction=request.reproduction,
        harness=harness_request,
        suite_binding=binding,
        bound_closure=bound,
        qualify=request.qualify,
        runtime_evidence=request.runtime_evidence,
        consumed_receipts=request.consumed_receipts,
    )


def run_closure(request: ClosureRunRequest, *, now: datetime | None = None) -> dict[str, Any]:
    """Verify and run a compiler closure; the receipt schema follows the closure's."""
    if request.service_evidence is not None:
        from l9_conformance.service_receipt.run import run_service

        return run_service(request, request.service_evidence, now=now)
    if is_site_closure(request.closure_path):
        from l9_conformance.site.run import run_site

        return run_site(request, runner_code_digest=_producer_digest(), now=now)
    return run(verify_closure(request), now=now)


def _check_suite_closure(suite_dir: Path, closure_digest: str, layout: str | None = None) -> None:
    """The suite's cases file (or witness index) must name the IR's closure."""
    names = {
        ir_v1.LOCAL_CALL_LAYOUT: ir_v1.LOCAL_CALL_CASES_FILE,
        ir_v1.LOCAL_WITNESS_LAYOUT: ir_v1.LOCAL_WITNESS_INDEX_FILE,
    }
    cases_file = suite_dir / names.get(str(layout), ir_v1.PYTEST_V2_CASES_FILE)
    try:
        document = json.loads(cases_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RunnerRefusal(f"rendered suite cases file unreadable: {exc}") from exc
    if not isinstance(document, dict):
        raise RunnerRefusal("rendered suite cases file is not a JSON object")
    recorded = cast(dict[str, Any], document).get("closure_digest")
    if recorded != closure_digest:
        raise RunnerRefusal(
            f"rendered suite closure_digest {recorded!r} is not the IR's {closure_digest}"
        )


def _load_ir(request: RunRequest, ir_bytes: bytes) -> ir.ConformanceIR:
    try:
        document = yaml.safe_load(ir_bytes)
    except yaml.YAMLError as exc:
        raise RunnerRefusal(f"conformance IR invalid: unparseable: {exc}") from exc
    schema = (
        cast(Mapping[str, Any], document).get("schema") if isinstance(document, Mapping) else None
    )
    try:
        if schema != ir_v1.SCHEMA:
            if request.bound_closure is not None:
                raise RunnerRefusal(f"a closure's conformance IR must be {ir_v1.SCHEMA}")
            return ir.load(ir_bytes)
        if request.suite_binding is not None:
            # The closure binds the IR by raw digest, already verified above.
            return ir_v1.load(ir_bytes, request.suite_binding)
        if request.suite_binding_path is None or request.suite_binding_digest is None:
            raise RunnerRefusal("a v1 conformance IR requires a digest-bound suite binding")
        if request.ir_semantic_digest is None:
            raise RunnerRefusal("a v1 conformance IR requires its expected semantic digest")
        if not request.suite_binding_path.is_file():
            raise RunnerRefusal(f"suite binding {request.suite_binding_path} is missing")
        binding_bytes = request.suite_binding_path.read_bytes()
        if sha256_bytes(binding_bytes) != request.suite_binding_digest:
            raise RunnerRefusal(
                f"suite binding digest mismatch: bound {request.suite_binding_digest}, "
                f"actual {sha256_bytes(binding_bytes)}"
            )
        loaded = ir_v1.load(ir_bytes, ir_v1.load_suite_binding(binding_bytes))
    except ir.IRInvalid as exc:
        raise RunnerRefusal(f"conformance IR invalid: {exc}") from exc
    if loaded.semantic_digest != request.ir_semantic_digest:
        raise RunnerRefusal(
            f"conformance IR semantic digest mismatch: bound {request.ir_semantic_digest}, "
            f"actual {loaded.semantic_digest}"
        )
    return loaded


def _classify_junit(junit: Path, exit_code: int) -> tuple[Verdict, str]:
    try:
        # The report is written by peer-supplied suite code: parse it as untrusted XML.
        root = parse_xml(junit, forbid_dtd=True).getroot()
    except DefusedXmlException as exc:
        return "error", f"junit report rejected as unsafe XML: {type(exc).__name__}"
    except (ParseError, OSError) as exc:
        return "error", f"junit report unreadable: {exc}"
    if root is None:
        return "error", "junit report has no root element"
    testcases = list(root.iter("testcase"))
    if exit_code == PYTEST_NO_TESTS_COLLECTED or not testcases:
        return "unresolved", "no test collected for case nodeid"
    if len(testcases) != 1:
        return (
            "unresolved",
            f"case nodeid matched {len(testcases)} tests; a case must be exactly one test",
        )
    tc = testcases[0]
    if tc.find("failure") is not None:
        return "fail", "assertion failed"
    if tc.find("error") is not None:
        return "error", "test errored"
    if tc.find("skipped") is not None:
        return "unresolved", "test skipped or xfailed; not executed to a verdict"
    if exit_code != 0:
        return "error", f"pytest exited {exit_code} with no recorded failure"
    return "pass", "passed"


def _interpreter(executable: str) -> str:
    """The case interpreter must be an existing absolute executable file."""
    path = Path(executable)
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        raise RunnerRefusal(f"case interpreter {executable!r} is not an absolute executable file")
    return str(path)


_RECORD_VERDICTS: Final = frozenset({"pass", "fail", "error", "unresolved"})


def _classify_outcome_record(
    path: Path, case_id: str, junit_verdict: Verdict
) -> tuple[Verdict, str]:
    """pytest/v2: the suite's outcome record is the verdict source; JUnit cross-checks.

    The record is keyed by the exact case id. A missing record, a missing key, a value
    outside the closed set, or disagreement with JUnit on whether the case passed is an
    error, never a pass.
    """
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "error", "no readable outcome record"
    if not isinstance(record, dict):
        return "error", "outcome record is not a JSON object"
    value = cast(dict[str, Any], record).get(case_id)
    if value is None:
        return "error", "case absent from outcome record"
    if value not in _RECORD_VERDICTS:
        return "error", f"outcome record value {value!r} outside the closed set"
    recorded = cast(Verdict, value)
    if (recorded == "pass") != (junit_verdict == "pass"):
        return "error", f"outcome record {recorded} disagrees with junit {junit_verdict}"
    return recorded, f"outcome record: {recorded}"


def run_case(
    case: ir.Case,
    run_req: RunRequest,
    artifact_bind: node_artifact.NodeArtifact,
    work_root: Path,
    harness_bind: harness.HarnessBinding | None = None,
    outcome_source: str = "junit",
    suite_layout: str | None = None,
    composed: composition.Composition | None = None,
) -> CaseOutcome:
    """Execute one case in a fresh temp dir and a fresh interpreter process."""
    case_dir = Path(tempfile.mkdtemp(prefix="case-", dir=work_root))
    try:
        artifact = case_dir / "artifact"
        suite = case_dir / "suite"
        shutil.copytree(run_req.artifact_dir, artifact)
        shutil.copytree(run_req.suite_dir, suite)
        executed_here = suite_layout in ir_v1.EXECUTOR_FILES
        if executed_here and not _lay_out_executor(suite, str(suite_layout)):
            return CaseOutcome(
                case.case_id, "error", "executor bytes changed after binding", None, None
            )
        python_path = node_artifact.python_path(artifact_bind, artifact)
        laid: composition.LaidOut | None = None
        if composed is not None:
            laid = composition.lay_out(composed, case_dir, artifact, suite)
            python_path = composition.join_path(python_path, laid)
        if harness_bind is not None and run_req.harness is not None:
            harness_product = case_dir / "harness"
            harness_import_root = harness.lay_out(harness_bind, run_req.harness, harness_product)
            if harness.copy_digest(harness_product) != harness_bind.digest:
                return CaseOutcome(
                    case.case_id, "error", "harness bytes changed after binding", None, None
                )
            python_path = os.pathsep.join([python_path, str(harness_import_root)])
        ini = case_dir / "pytest.ini"
        ini.write_text("[pytest]\n", encoding="utf-8")
        junit = case_dir / "junit.xml"
        outcomes = case_dir / "outcomes.json"
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(case_dir),
            "PYTHONPATH": python_path,
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
            # Only built-in pytest plugins: no entry-point plugin from the host
            # interpreter may alter collection, execution, or the JUnit report.
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "L9_NODE_ARTIFACT_DIR": str(artifact),
            # pytest/v2 suites write their per-case outcome record here.
            "L9_CONFORMANCE_OUTCOMES": str(outcomes),
        }
        if executed_here:
            # The executor runs exactly this case of the bound table or index.
            env[ir_v1.LOCAL_CALL_CASE_ENV] = case.case_id
        if laid is not None:
            env.update(laid.env)
        if harness_bind is not None:
            # The rendered conftest reads L9_CONFORMANCE_DRIVER (module:factory).
            env["L9_CONFORMANCE_DRIVER"] = harness_bind.driver_ref
            env["L9_HARNESS_DRIVER"] = harness_bind.driver_ref
        interpreter = _interpreter(run_req.python_executable)
        cmd: Sequence[str] = (
            interpreter,
            "-B",
            "-m",
            "pytest",
            "-c",
            str(ini),
            "--rootdir",
            str(suite),
            "-p",
            "no:cacheprovider",
            "-q",
            f"--junitxml={junit}",
            str(suite / ir.checked_nodeid(case.nodeid)),
        )
        try:
            proc = subprocess.run(
                cmd,
                cwd=suite,
                env=env,
                capture_output=True,
                timeout=run_req.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CaseOutcome(case.case_id, "error", "timeout", None, None)
        if not junit.is_file():
            return CaseOutcome(
                case.case_id, "error", "no junit report produced", proc.returncode, None
            )
        verdict, detail = _classify_junit(junit, proc.returncode)
        if outcome_source == "outcome_record":
            verdict, detail = _classify_outcome_record(outcomes, case.case_id, verdict)
        loaded: tuple[str, ...] = ()
        if laid is not None and verdict != "unresolved":
            # Whatever the case returned, it is evidence only about the bytes it ran on.
            problem, loaded = composition.judge(laid)
            if problem is not None:
                verdict, detail = "error", f"composition: {problem}"
        return CaseOutcome(
            case.case_id,
            verdict,
            detail,
            proc.returncode,
            sha256_file(junit),
            loaded,
            composition.port_calls(laid) if laid is not None else None,
        )
    finally:
        shutil.rmtree(case_dir, ignore_errors=True)


def _executor_files(layout: str) -> list[dict[str, str]]:
    """The layout's executor as this package ships it, by raw sha256."""
    return [
        {
            "path": ir_v1.EXECUTOR_FILES[layout],
            "sha256": sha256_file(resource_path(EXECUTOR_RESOURCES[layout])),
        }
    ]


def _lay_out_executor(suite: Path, layout: str) -> bool:
    """Copy the executor beside the case table; False unless the copy is the bound bytes."""
    for entry in _executor_files(layout):
        target = suite / entry["path"]
        if target.exists() or target.is_symlink():
            return False
        shutil.copyfile(resource_path(EXECUTOR_RESOURCES[layout]), target)
        if sha256_file(target) != entry["sha256"]:
            return False
    return True


def _producer_digest() -> str:
    files = [
        {"path": f"{PRODUCER_CODE_LABEL}/{p.name}", "sha256": sha256_file(p)}
        for p in sorted(PACKAGE_DIR.glob("*.py"))
    ]
    files.append({"path": PRODUCER_SCHEMA_LABEL, "sha256": sha256_file(SCHEMA_FILE)})
    return file_set_digest(files)


def grade(conformance_ir: ir.ConformanceIR, unpublished_profiles: tuple[str, ...]) -> str:
    """Evidence grade from what was bound; isolation level never gates it (D3)."""
    if conformance_ir.synthetic:
        return "synthetic_test"
    if conformance_ir.canonical_admitted and not unpublished_profiles:
        return "canonical"
    return "candidate_authority_rehearsal"


def _in_process_grade(
    bound: closure.Closure, verified: _Verified, conformance_ir: ir.ConformanceIR
) -> str:
    """:func:`grade` for a v2 or v3 closure. ``canonical`` also needs the profiles themselves:
    each in the admitted ledger of the verified release at its bound digest, and at least one
    declaring an obligation. An admitted schema revision alone says nothing about a profile, and
    neither does the catalog's own status word: the ledger pins bytes, so a profile admitted
    while it said ``candidate`` says so forever."""
    admitted = bound.release is not None and authority.profiles_admitted(
        bound.release,
        [(p.ref, p.digest) for p in verified.profiles],
        [int(c["declared_obligations"]) for c in verified.profile_coverage],
    )
    return grade(conformance_ir, () if admitted else ("not in the admitted ledger",))


def _governing_laws(
    obligation: ir.Obligation, laws: Mapping[str, str] | None
) -> list[dict[str, Any]]:
    return [
        {"law_ref": ref, "verification_class": (laws or {}).get(ref)}
        for ref in obligation.governing_refs
    ]


def qualify(
    request: RunRequest, verified: _Verified, loaded: LoadedEvidence | None = None
) -> list[dict[str, Any]]:
    """Run every independent qualifier over the verified, not-yet-executed inputs.

    ``loaded`` is the run's runtime evidence read once; the receipt binds the same read.
    """
    cir = verified.conformance_ir
    exact = _exact_subject(request, verified)
    return qualifiers.qualify(
        [
            {
                "obligation_id": o.obligation_id,
                "verification_class": o.verification_class,
                "governing_laws": _governing_laws(o, verified.laws),
            }
            for o in cir.obligations
        ],
        product_ref=cir.product_ref,
        artifact_dir=request.artifact_dir,
        artifact_files=verified.artifact.files,
        law_statements=law_index.statements(request.fixture_ir_path.read_bytes()),
        subject={
            "source_revision": request.source_revision,
            "manifest_digest": verified.artifact.manifest_digest,
        },
        runtime_evidence=request.runtime_evidence,
        loaded=loaded,
        composed=exact if verified.composition is not None else None,
    )


def _exact_subject(request: RunRequest, verified: _Verified) -> dict[str, Any]:
    """The receipt's ``exact_subject_ref``: a node artifact, or a subject stated by kind."""
    bound, artifact = request.bound_closure, verified.artifact
    block: dict[str, Any]
    if bound is None or not bound.in_process:
        block = {
            "node_artifact": {
                "manifest_schema": artifact.manifest_schema,
                "manifest_digest": artifact.manifest_digest,
                "files": artifact.files,
                **(
                    {"compilation_receipt": artifact.compilation_receipt}
                    if artifact.compilation_receipt is not None
                    else {}
                ),
            }
        }
    else:
        subject: dict[str, Any] = {
            "kind": bound.subject_kind,
            "manifest_schema": artifact.manifest_schema,
            "manifest_digest": artifact.manifest_digest,
            "files": artifact.files,
            "packages": list(artifact.packages),
        }
        block = {"subject": subject}
        if verified.composition is not None:
            subject["archetype_ref"] = bound.archetype_ref
            subject["uncompiled_files"] = list(verified.composition.uncompiled_files)
            block.update(composition.subject_blocks(verified.composition))
    return {
        "product_ref": verified.conformance_ir.product_ref,
        **block,
        "implementation": {
            "source_revision": request.source_revision,
            "source_revision_basis": "caller_supplied",
            "bound_source_digest": verified.bound_source_digest,
        },
    }


def _composed_coordinates(bound: closure.Closure) -> dict[str, Any]:
    """The conformance classes the subject's archetype requires, as the recorded admitted
    release at the closure's authority revision states them; null when none is recorded."""
    release = authority.release_at(bound.authority_revision)
    archetype = release.archetypes.get(str(bound.archetype_ref)) if release else None
    classes = archetype.conformance_classes if archetype else None
    return {"required_conformance_classes": None if classes is None else list(classes)}


def _require_pytest(interpreter: str) -> None:
    """Each case is started as ``<interpreter> -m pytest``. Without it every case would end as
    ``error`` with no report, and the receipt would blame the subject for the environment."""
    probe = "import importlib.util, sys; sys.exit(importlib.util.find_spec('pytest') is None)"
    if subprocess.run([interpreter, "-I", "-c", probe], check=False).returncode != 0:
        raise RunnerRefusal(f"{interpreter} cannot run cases: pytest is not installed there")


# Completes and seals a receipt body, given what each case did.
Seal = Callable[[dict[str, Any], list[CaseOutcome]], dict[str, Any]]


def run(
    request: RunRequest, *, now: datetime | None = None, seal: Seal | None = None
) -> dict[str, Any]:
    verified = verify_inputs(request)
    cir = verified.conformance_ir
    if request.runtime_evidence is not None and not request.qualify:
        raise RunnerRefusal("runtime evidence is read only by a qualifying run (qualify=True)")
    # Qualifiers read the verified bytes before any peer-supplied code runs. The runtime
    # evidence is read exactly once: the record judges, and the receipt binds, that read.
    qualifications: list[dict[str, Any]] | None = None
    runtime_coordinates: dict[str, Any] | None = None
    if request.qualify:
        load = load_runtime_evidence if verified.composition is None else installation.load_input
        loaded = load(request.runtime_evidence)
        qualifications = qualify(request, verified, loaded)
        if request.runtime_evidence is not None:
            runtime_coordinates = loaded.coordinates
    if any(
        o.disposition != "unresolved" and o.verification_class == "fixture_replay"
        for o in cir.obligations
    ):
        _require_pytest(_interpreter(request.python_executable))
    obligations_out: list[dict[str, Any]] = []
    case_records: list[dict[str, Any]] = []
    outcomes: list[CaseOutcome] = []
    with tempfile.TemporaryDirectory(prefix="l9-conformance-run-") as work:
        work_root = Path(work)
        for obligation in cir.obligations:
            cases_out: list[dict[str, Any]] = []
            reason: str | None = None
            if obligation.disposition == "unresolved":
                verdict: Verdict = "unresolved"
                reason = f"IR disposition unresolved ({obligation.unresolved_reason})"
            elif obligation.verification_class != "fixture_replay":
                verdict = "unresolved"
                reason = (
                    f"verification class {obligation.verification_class} is not executed by this "
                    "runner and no external evidence is bound"
                )
            else:
                for case in obligation.cases:
                    outcome = run_case(
                        case,
                        request,
                        verified.artifact,
                        work_root,
                        verified.harness,
                        cir.outcome_source,
                        cir.suite_layout,
                        verified.composition,
                    )
                    case_entry: dict[str, Any] = {
                        "case_id": outcome.case_id,
                        "verdict": outcome.verdict,
                        "detail": outcome.detail,
                    }
                    if outcome.junit_digest is not None:
                        case_entry["record_digest"] = outcome.junit_digest
                    cases_out.append(case_entry)
                    outcomes.append(outcome)
                    case_records.append(
                        {
                            "case_id": outcome.case_id,
                            "exit_code": outcome.exit_code,
                            "junit_digest": outcome.junit_digest,
                            **(
                                {"loaded_packages": list(outcome.loaded_packages)}
                                if verified.composition is not None
                                else {}
                            ),
                        }
                    )
                verdict = aggregate(cast(Verdict, c["verdict"]) for c in cases_out)
                if not obligation.cases:
                    reason = "obligation has no witness cases"
            entry: dict[str, Any] = {
                "obligation_id": obligation.obligation_id,
                "verification_class": obligation.verification_class,
                "required": obligation.required,
                "verdict": verdict,
                "cases": cases_out,
            }
            if reason is not None:
                entry["reason"] = reason
            if obligation.governing_refs:
                entry["governing_laws"] = _governing_laws(obligation, verified.laws)
            obligations_out.append(entry)

    suite_files = [{"path": f.path, "sha256": f.sha256} for f in cir.suite_files]
    emitted = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # A subject stated by kind is recorded by receipt @3 (closure v2) or @4 (closure v3): the
    # runner's executor and what each bound profile requires are coordinates of it.
    bound = request.bound_closure
    composed = verified.composition
    in_process = bound if bound is not None and bound.in_process else None
    coverage = list(verified.profile_coverage) if in_process is not None else None
    executor_files: list[dict[str, str]] = []
    if in_process is not None:
        executor_files = _executor_files(in_process.suite_binding)
        if composed is not None:
            executor_files.append(composition.guard_file())
    schema_id = SCHEMA_ID if qualifications is None else SCHEMA_ID_V2
    if in_process is not None:
        schema_id = SCHEMA_ID_V3 if composed is None else SCHEMA_ID_V4
    schema_path = {
        SCHEMA_ID_V2: SCHEMA_V2_PATH,
        SCHEMA_ID_V3: SCHEMA_V3_PATH,
        SCHEMA_ID_V4: SCHEMA_V4_PATH,
    }.get(schema_id)
    release = in_process.release if in_process is not None else None
    exact_subject = _exact_subject(request, verified)
    evidence_grade = (
        grade(cir, verified.unpublished_profiles)
        if in_process is None
        else _in_process_grade(in_process, verified, cir)
    )
    body: dict[str, Any] = {
        "schema": schema_id,
        "receipt_type": RECEIPT_TYPE,
        "exact_subject_ref": exact_subject,
        "claim": CLAIM,
        "governing_coordinates": {
            "canonical_authority": {
                "repository": cir.canonical_repository,
                "revision": cir.canonical_revision,
                "admitted": cir.canonical_admitted,
                **(
                    {"release": release.basis() if release is not None else None}
                    if composed is not None
                    else {}
                ),
            },
            "semantic_source_digests": [
                {"ref": s.ref, "digest": s.digest} for s in verified.semantic_sources
            ],
            "conformance_ir": {
                "ref": cir.ir_ref,
                "digest": request.ir_digest,
                **({"semantic_digest": cir.semantic_digest} if cir.semantic_digest else {}),
            },
            "fixture_ir": {
                "ref": cir.fixture_ir.ref,
                "digest": verified.fixture_raw_digest,
                **(
                    {"semantic_digest": verified.fixture_semantic_digest}
                    if verified.fixture_semantic_digest
                    else {}
                ),
            },
            "rendered_suite": {"digest": file_set_digest(suite_files), "files": suite_files},
            "profiles": [{"ref": p.ref, "digest": p.digest} for p in verified.profiles],
            **(
                {"harness": harness.coordinates(verified.harness)}
                if verified.harness is not None
                else {}
            ),
            **(
                {"conformance_closure": closure.coordinates(request.bound_closure)}
                if request.bound_closure is not None
                else {}
            ),
            **(
                {"runtime_evidence": runtime_coordinates} if runtime_coordinates is not None else {}
            ),
            **(
                {
                    "suite_executor": {
                        "binding": in_process.suite_binding,
                        "digest": file_set_digest(executor_files),
                        "files": executor_files,
                    },
                    "profile_coverage": coverage,
                }
                if in_process is not None
                else {}
            ),
            **(
                _composed_coordinates(in_process)
                if in_process is not None and composed is not None
                else {}
            ),
        },
        "observation_or_outcome": {
            "obligations": obligations_out,
            "overall_verdict": overall_from_obligations(obligations_out),
            "birth_gate": birth_gate(obligations_out, qualifications, coverage),
            **({"qualifications": qualifications} if qualifications is not None else {}),
        },
        "verification_basis": {
            "isolation": {
                "requested": cir.isolation,
                "achieved": ISOLATION_ACHIEVED,
                "level": ISOLATION_LEVEL,
                "network": ISOLATION_NETWORK,
                "limitations": [
                    *ISOLATION_LIMITATIONS,
                    *([IN_PROCESS_LIMITATION] if in_process is not None else []),
                ],
            },
            "case_records": case_records,
            "reproduction": request.reproduction,
        },
        "producer_identity": {
            "runner": RUNNER_ID,
            "version": RUNNER_VERSION,
            "code_digest": _producer_digest(),
            **({"composed_code_digest": code_digest()} if composed is not None else {}),
            **(
                {"receipt_schema_digest": sha256_file(schema_path)}
                if schema_path is not None
                else {}
            ),
        },
        "evidence_grade": evidence_grade,
        "authority": dict(AUTHORITY),
        "emitted_at": emitted,
    }
    if composed is not None:
        outcome_block = cast(dict[str, Any], body["observation_or_outcome"])
        outcome_block.update(composition_outcome(body, composed.receipts))
        outcome_block["birth_gate"] = composed_birth_gate(body)
    return finalize(body) if seal is None else seal(body, outcomes)


# ── Work-directory entry points ──────────────────────────────────────────────
# Installed console entry ``l9-conformance-run`` (:func:`main`) uses the current working
# directory; ``scripts/run_conformance.py`` uses ``<checkout>/work``. Neither takes a
# path from argv. Fixed names inside the work directory:
#   closure/closure.json  the compiler's <out>/conformance/ (l9.conformance-closure/v1)
#   product/              the product checkout holding the driver harness (ruling D5)
#   consumed-receipts/    optional, v3 closure: one receipt (*.json) per consumed package
#   receipt.json          written: the conformance receipt
# A receipt left from an earlier run is removed first, so a refusal leaves none. Exit
# codes: 0 receipt with overall verdict pass; 1 receipt with a non-pass verdict; 2 refused.

WORK_CLOSURE_FILE: Final = "closure/closure.json"
WORK_PRODUCT_DIR: Final = "product"
WORK_CONSUMED_RECEIPTS_DIR: Final = "consumed-receipts"
WORK_RECEIPT_FILE: Final = "receipt.json"
# Read only with --qualify, and only bound by --runtime-evidence-digest (G5).
WORK_RUNTIME_EVIDENCE_FILE: Final = "runtime-evidence.json"
CLI_REPRODUCTION: Final = "l9-conformance-run  # in the work dir: closure/closure.json, product"
MAX_TIMEOUT_SECONDS: Final = 86400.0
DEFAULT_TIMEOUT_SECONDS: Final = 120.0


def timeout_seconds(value: str) -> float:
    """argparse type for ``--timeout``: a number in (0, MAX_TIMEOUT_SECONDS]."""
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from exc
    if not 0 < seconds <= MAX_TIMEOUT_SECONDS:
        raise argparse.ArgumentTypeError(f"timeout must be in (0, {MAX_TIMEOUT_SECONDS:g}]")
    return seconds


def work_dir_parser(
    description: str | None, *, qualify_option: bool = False
) -> argparse.ArgumentParser:
    """The work-directory entry points take ``--timeout`` and, where offered, ``--qualify``.

    ``--qualify`` is offered only by an entry point that passes it on to the run, so no
    entry point accepts it and silently ignores it.
    """
    out = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    out.add_argument(
        "--timeout", type=timeout_seconds, default=DEFAULT_TIMEOUT_SECONDS, help="seconds per case"
    )
    out.add_argument(
        "--case-python",
        default=None,
        metavar="PATH",
        help=(
            "absolute path of the interpreter that runs the cases, with pytest and the subject's "
            "own packages installed; default: the interpreter of this runner"
        ),
    )
    if not qualify_option:
        return out
    out.add_argument(
        "--qualify",
        action="store_true",
        help="also run the independent qualifiers and record their evidence in the receipt",
    )
    out.add_argument(
        "--runtime-evidence-digest",
        type=evidence_digest,
        default=None,
        help=(
            f"sha256 binding <cwd>/{WORK_RUNTIME_EVIDENCE_FILE} (requires --qualify); "
            "without it the evidence file is recorded as unbound and not read"
        ),
    )
    return out


def evidence_digest(value: str) -> str:
    """argparse type for ``--runtime-evidence-digest``: ``sha256:<64 hex>``."""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError(f"{value!r} is not sha256:<64 lowercase hex>")
    return value


def run_work_dir(
    work: Path,
    timeout: float,
    reproduction: str,
    run_fn: Callable[[ClosureRunRequest], dict[str, Any]] = run_closure,
    *,
    qualify: bool = False,
    runtime_evidence_digest: str | None = None,
    case_python: str | None = None,
) -> int:
    """Run ``<work>/closure/closure.json`` against ``<work>/product``; write the receipt.

    ``case_python`` runs the cases, so a subject's packages never enter this runner's
    environment; the receipt's reproduction names it. A website closure runs no case, so
    there it is refused, never ignored.

    ``run_fn`` is :func:`run_closure`; ``scripts/run_conformance.py`` passes its own
    binding so the run stays replaceable where that script looks it up.
    """
    receipt_path = work / WORK_RECEIPT_FILE
    receipt_path.unlink(missing_ok=True)
    closure_path = work / WORK_CLOSURE_FILE
    if not closure_path.is_file():
        print(f"REFUSED: no closure at {closure_path}", file=sys.stderr)
        return 2
    if case_python is not None:
        reproduction = f"{reproduction} --case-python {shlex.quote(case_python)}"
    evidence_file = work / WORK_RUNTIME_EVIDENCE_FILE
    runtime_evidence = (
        EvidenceInput(evidence_file, runtime_evidence_digest)
        if qualify and (runtime_evidence_digest is not None or evidence_file.exists())
        else None
    )
    try:
        if case_python is not None and is_site_closure(closure_path):
            raise RunnerRefusal("--case-python: a website closure runs no case")
        receipt = run_fn(
            ClosureRunRequest(
                closure_path=closure_path,
                product_root=work / WORK_PRODUCT_DIR,
                timeout_seconds=timeout,
                python_executable=sys.executable if case_python is None else case_python,
                reproduction=reproduction,
                qualify=qualify,
                runtime_evidence=runtime_evidence,
                consumed_receipts=tuple(sorted((work / WORK_CONSUMED_RECEIPTS_DIR).glob("*.json"))),
            )
        )
    except RunnerRefusal as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    outcome = receipt["observation_or_outcome"]
    verdict = outcome["overall_verdict"]
    print(
        f"{receipt['receipt_identity']} overall_verdict={verdict} grade={receipt['evidence_grade']}"
        f" birth_passable={outcome['birth_gate']['birth_passable']}"
    )
    return 0 if verdict == "pass" else 1


def main(argv: list[str] | None = None) -> int:
    """``l9-conformance-run``: run the closure in the current working directory."""
    parser = work_dir_parser(
        "Run <cwd>/closure/closure.json against <cwd>/product; write <cwd>/receipt.json.\n"
        "Exit 0 pass, 1 non-pass receipt, 2 refused (no receipt).",
        qualify_option=True,
    )
    args = parser.parse_args(argv)
    if args.runtime_evidence_digest is not None and not args.qualify:
        parser.error("--runtime-evidence-digest requires --qualify")
    reproduction = CLI_REPRODUCTION + (" --qualify" if args.qualify else "")
    if args.runtime_evidence_digest is not None:
        reproduction += f" --runtime-evidence-digest {args.runtime_evidence_digest}"
    return run_work_dir(
        Path.cwd(),
        args.timeout,
        reproduction,
        qualify=args.qualify,
        runtime_evidence_digest=args.runtime_evidence_digest,
        case_python=args.case_python,
    )
