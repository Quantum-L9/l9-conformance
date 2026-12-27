"""Compiler conformance closure ``l9.conformance-closure/v1``: verify every binding, fail closed.

Producer: ``l9-semantic-compiler birth-closure`` (0.16.0, its ADR-0007), which writes
``<out>/conformance/closure.json`` beside ``conformance-ir.json`` (``l9.conformance-ir/v1``),
``fixture-ir.json`` (``l9.fixture-ir/v1``), the ``pytest/v2`` suite and the node artifact. The
schemas are the Quantum-L9/.github v3.40.0 candidates, so a closure is ``candidate_not_admitted``
and a run over it is at most a candidate-authority rehearsal.

This module verifies what the closure itself declares and adapts it to the runner's existing
v1 inputs; the runner then applies its own checks (IR parse, fixture IR semantic digest,
suite file set, node artifact, ruling-D5 harness binding):

* ``closure.json``: exact schema, every field typed, every path relative and contained;
* the conformance IR: raw-byte digest, then its coordinates against the closure (product,
  fixture IR and closure digests, authority revision, profile refs);
* the fixture IR: schema (one of ``FIXTURE_IR_SCHEMAS``, and exactly the one
  ``schema_binding.schemas.fixture_ir`` names; the suite binding carries that schema),
  subject, witness cases, and its ``law_index`` (law ref -> declared
  verification class), which the birth gate reads;
* the suite: ``suite_binding`` is ``pytest/v2`` and its case table names the same product
  and closure (its bytes are verified by the runner against ``suite_files``);
* the driver: ``driver_factory`` names ``module:factory`` whose module file is the one the
  spec imports; the ruling-D5 harness binding must hold that file at the closure's digest;
* the driver's data files: optional ``driver_factory.data_files`` (product-relative files
  outside the harness root, sorted and unique, each with a raw-byte sha256) are handed to
  the harness binding, which must hold each at exactly the closure's digest.

Successor ``l9.conformance-closure/v2`` (ADR-002) carries a subject that is not a node: a
``subject`` block of kind ``dependency`` (a digest-bound source subject manifest), the suite
binding ``local-call/v2`` (one bound case table, executed by this runner's own in-process
executor) and the product fixture-case sets it was lowered from. It carries no node artifact
and no driver factory; either one, a Gate action in its fixture IR, or a field outside the
closed v2 set refuses. ``l9.conformance-closure/v1`` is read exactly as before.

Successor ``l9.conformance-closure/v3`` (ADR-003) is v2 plus what v2 cannot say: a subject of
kind ``dependency`` or ``service`` with its archetype, the compiled ``package`` the subject is
built from, and the ``consumed_packages`` it was compiled against, each bound to the bytes
composed with it at run time. Its suite is ``local-call/v2`` or ``local-witness/v1``. An
``admitted`` authority status (v2 and v3) is verified by :mod:`l9_conformance.composed.authority`.

Nothing here admits, authorizes or reconciles: an unknown schema, status or field refuses.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Final, cast

from l9_conformance import harness, ir, ir_v1, node_artifact
from l9_conformance.composed import authority
from l9_conformance.digests import sha256_bytes, sha256_file

CLOSURE_SCHEMA: Final = "l9.conformance-closure/v1"
FIXTURE_IR_SCHEMA: Final = "l9.fixture-ir/v1"
# Fixture IR payload schemas this runner interprets. A closure's fixture IR must carry one of
# them, and its schema must be the one the closure's own schema binding names. Every entry is
# a Quantum-L9/.github fixture-IR const; adding one is a reviewed change, never inferred.
# l9.fixture-ir/v2: v1 plus the optional invocation-context idempotency_key (Quantum-L9/.github
# #304; admitted in semantic-foundation v3.57.0, ADR-048, main f2e8d0a (#391), semantics tree
# 436f9c6a; semantics/fixture_ir_v2.schema.yaml sha256 e513d699..., the candidate's bytes).
FIXTURE_IR_V2_SCHEMA: Final = "l9.fixture-ir/v2"
FIXTURE_IR_SCHEMAS: Final[frozenset[str]] = frozenset({FIXTURE_IR_SCHEMA, FIXTURE_IR_V2_SCHEMA})
# The v2 context member and its declared type (`type: string`; the candidate's interpreters
# both read string as a non-empty string). It is optional and adds no semantic rule (Q5).
IDEMPOTENCY_KEY: Final = "idempotency_key"
_FIXTURE_IR_BINDING_KEY: Final = "fixture_ir"
SUITE_BINDING: Final = "pytest/v2"
# Successor closure (ADR-002): a subject that is not a node. v1 stays node-only, unchanged.
CLOSURE_SCHEMA_V2: Final = "l9.conformance-closure/v2"
LOCAL_CALL_BINDING: Final = ir_v1.LOCAL_CALL_LAYOUT
LOCAL_CALL_CONVENTION: Final = "single_mapping_argument"
SUBJECT_NODE: Final = "node"
SUBJECT_DEPENDENCY: Final = "dependency"
# Successor closure (ADR-003): the compiled package and the packages it consumes are bound too.
CLOSURE_SCHEMA_V3: Final = "l9.conformance-closure/v3"
LOCAL_WITNESS_BINDING: Final = ir_v1.LOCAL_WITNESS_LAYOUT
SUBJECT_SERVICE: Final = "service"
SUBJECT_KINDS_V3: Final = (SUBJECT_DEPENDENCY, SUBJECT_SERVICE)
# The only port evidence a local-witness/v1 suite can carry: no provider runs here.
REFERENCE_PORTS: Final = "reference_ports"
_V2_KEYS: Final = frozenset(
    {
        "schema",
        "product_ref",
        "ir",
        "ir_digest",
        "fixture_ir",
        "fixture_ir_digest",
        "suite_dir",
        "suite_files",
        "suite_binding",
        "source_revision",
        "profile_refs",
        "authority_revision",
        "authority_status",
        "schema_binding",
        "product_manifest_closure_digest",
        "compiler",
        "subject",
        "fixture_case_sets",
    }
)
# Node and Gate evidence a v1 closure carries; never evidence about a dependency subject.
_NODE_ONLY_KEYS: Final = (
    "artifact_dir",
    "artifact_manifest",
    "artifact_manifest_digest",
    "driver_factory",
)
_SUBJECT_KEYS: Final = frozenset({"kind", "dir", "manifest", "manifest_digest"})
_V3_KEYS: Final = _V2_KEYS | {"package", "consumed_packages"}
_V3_SUBJECT_KEYS: Final = _SUBJECT_KEYS | {"archetype_ref"}
_PACKAGE_KEYS: Final = frozenset({"dir", "manifest_digest"})
_CONSUMED_KEYS: Final = frozenset(
    {
        "product_ref",
        "manifest_schema",
        "manifest_digest",
        "distribution",
        "import_package",
        "capabilities",
    }
)
_WITNESS_INDEX_KEYS: Final = frozenset(
    {"binding", "product_ref", "closure_digest", "module", "registry", "port_evidence", "cases"}
)
_WITNESS_CASE_KEYS: Final = frozenset({"id", "disposition", "witness", "blocked_by"})
_SET_REQUIRED: Final = ("profile_ref", "fixture_case_ref", "fixture_case_digest")
# The compiler's per-set record (its ADR-0008) may carry these too; they are not read here.
_SET_KEYS: Final = frozenset(
    {
        *_SET_REQUIRED,
        "conformance_class",
        "case_ids",
        "law_refs",
        "profile_digest",
        "profile_owner_repository",
        "profile_owner_revision",
        "authority_status",
    }
)
_TABLE_KEYS: Final = frozenset(
    {"binding", "call_convention", "product_ref", "closure_digest", "surfaces", "cases"}
)
_CASE_KEYS: Final = frozenset(
    {"id", "disposition", "blocked_by", "source_law_refs", "setup", "calls", "assertions"}
)
_STEP_KEYS: Final = frozenset({"id", "surface", "request"})
_SETUP_STEP_KEYS: Final = _STEP_KEYS | {"precondition"}
_ASSERTION_KEYS: Final = frozenset({"id", "law_ref", "step", "path", "predicate", "operand"})
_PRESENCE_PREDICATES: Final = frozenset({"is_present", "is_absent", "is_null"})
_RELATIONAL_PREDICATES: Final = frozenset({"equals", "not_equals", "greater_than", "less_than"})
_PREDICATES: Final = _PRESENCE_PREDICATES | _RELATIONAL_PREDICATES | {"includes", "excludes"}
_IN_PROCESS_ONLY: Final = (
    "local-call/v2 carries in-process calls only: no Gate action, invocation context, "
    "harness control or observation"
)
# authority_status -> admitted. Only values this runner can interpret; any other refuses.
AUTHORITY_STATUS: Final[Mapping[str, bool]] = {"candidate_not_admitted": False}

_DRIVER_SPEC: Final = re.compile(r"^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*):([A-Za-z_]\w*)$", re.ASCII)
_HEX64: Final = re.compile(r"[0-9a-f]{64}")
_CLOSURE: Final = "closure"
_COMPILER: Final = "closure.compiler"


class ClosureRefused(RuntimeError):
    """A closure binding could not be verified. Nothing executes and no receipt is emitted."""


@dataclass(frozen=True)
class DataFile:
    """A product file the harness reads, bound by the digest of its raw bytes."""

    path: str
    sha256: str


@dataclass(frozen=True)
class DriverFactory:
    driver: str
    module_path: str
    digest: str
    harness_root: str
    import_root: str
    data_files: tuple[DataFile, ...] = ()


@dataclass(frozen=True)
class FixtureCaseSet:
    """A product fixture-case document a v2 closure was lowered from, bound by raw digest."""

    profile_ref: str
    ref: str
    digest: str


@dataclass(frozen=True)
class BoundPackage:
    """A compiled package tree and the semantic digest of the manifest inside it."""

    directory: Path
    manifest_digest: str


@dataclass(frozen=True)
class ConsumedPackage:
    """A consumed package: the compiler's own record of it, and the tree it is composed from."""

    record: Mapping[str, Any]
    directory: Path


@dataclass(frozen=True)
class Closure:
    path: Path
    digest: str  # raw bytes of closure.json
    product_ref: str
    ir_path: Path
    ir_digest: str
    fixture_ir_path: Path
    fixture_ir_digest: str
    suite_dir: Path
    suite_files: tuple[ir.SuiteFile, ...]
    artifact_dir: Path
    artifact_manifest_path: Path
    artifact_manifest_digest: str
    source_revision: str
    driver: DriverFactory | None  # None exactly for a dependency subject (v2)
    profile_refs: tuple[str, ...]
    authority_revision: str
    authority_status: str
    product_manifest_closure_digest: str
    schema_sources: tuple[ir.RefDigest, ...]
    fixture_ir_schema_ref: str  # schema_binding.schemas.fixture_ir.ref
    compiler: Mapping[str, str]
    schema: str = CLOSURE_SCHEMA
    # v2: the subject is stated, never inferred from which fields are present. For a
    # dependency, artifact_dir / artifact_manifest_* hold its source subject and manifest.
    subject_kind: str = SUBJECT_NODE
    suite_binding: str = SUITE_BINDING
    fixture_case_sets: tuple[FixtureCaseSet, ...] = ()
    # The recorded release that proves an ``admitted`` status; None for a candidate one.
    release: authority.Release | None = None
    # v3 only.
    archetype_ref: str | None = None
    package: BoundPackage | None = None
    consumed_packages: tuple[ConsumedPackage, ...] = ()

    @property
    def in_process(self) -> bool:
        """A subject this runner calls in-process (v2, v3): no Gate, no driver, no harness."""
        return self.subject_kind != SUBJECT_NODE


def _mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ClosureRefused(f"{where}: expected mapping")
    return cast(Mapping[str, Any], value)


def _list(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise ClosureRefused(f"{where}: expected list")
    return cast(list[Any], value)


def _str(mapping: Mapping[str, Any], key: str, where: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise ClosureRefused(f"{where}.{key}: expected non-empty string")
    return value


def _digest(mapping: Mapping[str, Any], key: str, where: str) -> str:
    value = _str(mapping, key, where)
    if not value.startswith("sha256:") or not _HEX64.fullmatch(value.removeprefix("sha256:")):
        raise ClosureRefused(f"{where}.{key}: expected sha256:<64 hex>")
    return value


def _rel(value: str, where: str) -> str:
    p = PurePosixPath(value)
    if p.is_absolute() or ".." in p.parts or "\\" in value or not p.parts:
        raise ClosureRefused(f"{where}: path {value!r} must be relative and contained")
    return p.as_posix()


def _inside(base: Path, rel: str, where: str) -> Path:
    """``base/rel``, refusing a path that resolves (through symlinks) outside ``base``."""
    target = base / _rel(rel, where)
    if not target.resolve().is_relative_to(base.resolve()):
        raise ClosureRefused(f"{where}: {rel!r} resolves outside {base}")
    return target


def _json(path: Path, label: str) -> Any:
    def _no_constant(token: str) -> Any:
        raise ClosureRefused(f"{label}: non-finite number {token} is not canonical JSON")

    if not path.is_file() or path.is_symlink():
        raise ClosureRefused(f"{label}: {path} is missing or not a regular file")
    try:
        return json.loads(path.read_bytes(), parse_constant=_no_constant)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ClosureRefused(f"{label}: unparseable JSON: {exc}") from exc


def _driver(value: Any) -> DriverFactory:
    where = "closure.driver_factory"
    m = _mapping(value, where)
    driver = _str(m, "driver", where)
    if not _DRIVER_SPEC.fullmatch(driver):
        raise ClosureRefused(f"{where}.driver {driver!r} is not module:factory")
    harness_root_rel = _rel(_str(m, "harness_root", where), f"{where}.harness_root")
    factory = DriverFactory(
        driver=driver,
        module_path=_rel(_str(m, "module_path", where), f"{where}.module_path"),
        digest=_digest(m, "digest", where),
        harness_root=harness_root_rel,
        import_root=_rel(_str(m, "import_root", where), f"{where}.import_root"),
        data_files=_data_files(m, harness_root_rel),
    )
    harness_root = PurePosixPath(factory.harness_root)
    if harness_root.parent != PurePosixPath(factory.import_root):
        # Ruling D5 lays a harness out as <import root>/<package>: the harness root must be
        # one package directly under the import root.
        raise ClosureRefused(f"{where}: harness_root must be a package directly in import_root")
    dotted = driver.partition(":")[0].replace(".", "/")
    expected = {f"{factory.import_root}/{dotted}.py", f"{factory.import_root}/{dotted}/__init__.py"}
    if factory.module_path not in expected:
        raise ClosureRefused(
            f"{where}: module_path {factory.module_path} is not the file {driver} imports "
            f"from import_root {factory.import_root}"
        )
    return factory


def _data_files(driver_factory: Mapping[str, Any], harness_root: str) -> tuple[DataFile, ...]:
    """``driver_factory.data_files``: absent means none; present, every entry is checked."""
    if "data_files" not in driver_factory:
        return ()
    where = "closure.driver_factory.data_files"
    root = PurePosixPath(harness_root)
    files: list[DataFile] = []
    for i, raw in enumerate(_list(driver_factory["data_files"], where)):
        entry_where = f"{where}[{i}]"
        entry = _mapping(raw, entry_where)
        path = _rel(_str(entry, "path", entry_where), f"{entry_where}.path")
        posix = PurePosixPath(path)
        if posix == root or root in posix.parents:
            raise ClosureRefused(f"{entry_where}.path {path!r} is inside the harness root")
        if files and path == files[-1].path:
            raise ClosureRefused(f"{entry_where}.path {path!r} is bound more than once")
        if files and path < files[-1].path:
            raise ClosureRefused(f"{where}: entries are not sorted by path ({path!r})")
        files.append(DataFile(path=path, sha256=_digest(entry, "sha256", entry_where)))
    return tuple(files)


def _suite_files(document: Mapping[str, Any]) -> tuple[ir.SuiteFile, ...]:
    files: list[ir.SuiteFile] = []
    for i, raw in enumerate(_list(document.get("suite_files"), "closure.suite_files")):
        where = f"closure.suite_files[{i}]"
        entry = _mapping(raw, where)
        path = _rel(_str(entry, "path", where), where)
        if path in {f.path for f in files}:
            raise ClosureRefused(f"{where}.path {path!r} is bound more than once")
        files.append(ir.SuiteFile(path=path, sha256=_digest(entry, "sha256", where)))
    if not files:
        raise ClosureRefused("closure.suite_files: must not be empty")
    return tuple(sorted(files, key=lambda f: f.path))


def _profile_refs(document: Mapping[str, Any]) -> tuple[str, ...]:
    refs: list[str] = []
    for i, ref in enumerate(_list(document.get("profile_refs"), "closure.profile_refs")):
        if not isinstance(ref, str) or not ref:
            raise ClosureRefused(f"closure.profile_refs[{i}]: expected non-empty string")
        refs.append(ref)
    return tuple(refs)


def _schema_sources(document: Mapping[str, Any], status: str) -> tuple[ir.RefDigest, ...]:
    binding = _mapping(document.get("schema_binding"), "closure.schema_binding")
    if _str(binding, "authority_status", "closure.schema_binding") != status:
        raise ClosureRefused("closure.schema_binding.authority_status differs from the closure's")
    schemas = _mapping(binding.get("schemas"), "closure.schema_binding.schemas")
    sources: list[ir.RefDigest] = []
    for key in sorted(schemas):
        entry = _mapping(schemas[key], f"schemas.{key}")
        sources.append(
            ir.RefDigest(
                ref=_str(entry, "ref", f"schemas.{key}"),
                digest=_digest(entry, "digest", f"schemas.{key}"),
            )
        )
    if not sources:
        raise ClosureRefused("closure.schema_binding.schemas: must not be empty")
    return tuple(sources)


def _fixture_ir_binding(document: Mapping[str, Any]) -> str:
    """The fixture IR schema the closure's schema binding names; it must be interpretable."""
    schemas = _mapping(
        _mapping(document.get("schema_binding"), "closure.schema_binding").get("schemas"),
        "closure.schema_binding.schemas",
    )
    where = f"closure.schema_binding.schemas.{_FIXTURE_IR_BINDING_KEY}"
    ref = _str(_mapping(schemas.get(_FIXTURE_IR_BINDING_KEY), where), "ref", where)
    if ref not in FIXTURE_IR_SCHEMAS:
        raise ClosureRefused(f"{where}.ref {ref!r} is not one of {sorted(FIXTURE_IR_SCHEMAS)}")
    return ref


def load(closure_path: Path) -> Closure:
    """Parse and structurally verify ``closure.json``; file bytes are checked later."""
    document = _mapping(_json(closure_path, _CLOSURE), _CLOSURE)
    if document.get("schema") in (CLOSURE_SCHEMA_V2, CLOSURE_SCHEMA_V3):
        return _load_in_process(closure_path, document)
    if document.get("schema") != CLOSURE_SCHEMA:
        raise ClosureRefused(
            f"closure.schema {document.get('schema')!r} is not {CLOSURE_SCHEMA}, "
            f"{CLOSURE_SCHEMA_V2} or {CLOSURE_SCHEMA_V3}"
        )
    if _str(document, "suite_binding", _CLOSURE) != SUITE_BINDING:
        raise ClosureRefused(f"closure.suite_binding is not {SUITE_BINDING}")
    status = _str(document, "authority_status", _CLOSURE)
    if status not in AUTHORITY_STATUS:
        raise ClosureRefused(f"closure.authority_status {status!r} is not interpretable")
    compiler = _mapping(document.get("compiler"), _COMPILER)
    base = closure_path.parent

    def path(key: str) -> Path:
        return _inside(base, _str(document, key, _CLOSURE), f"closure.{key}")

    return Closure(
        path=closure_path,
        digest=sha256_file(closure_path),
        product_ref=_str(document, "product_ref", _CLOSURE),
        ir_path=path("ir"),
        ir_digest=_digest(document, "ir_digest", _CLOSURE),
        fixture_ir_path=path("fixture_ir"),
        fixture_ir_digest=_digest(document, "fixture_ir_digest", _CLOSURE),
        suite_dir=path("suite_dir"),
        suite_files=_suite_files(document),
        artifact_dir=path("artifact_dir"),
        artifact_manifest_path=path("artifact_manifest"),
        artifact_manifest_digest=_digest(document, "artifact_manifest_digest", _CLOSURE),
        source_revision=_str(document, "source_revision", _CLOSURE),
        driver=_driver(document.get("driver_factory")),
        profile_refs=_profile_refs(document),
        authority_revision=_str(document, "authority_revision", _CLOSURE),
        authority_status=status,
        product_manifest_closure_digest=_digest(
            document, "product_manifest_closure_digest", _CLOSURE
        ),
        schema_sources=_schema_sources(document, status),
        fixture_ir_schema_ref=_fixture_ir_binding(document),
        compiler={
            "name": _str(compiler, "name", _COMPILER),
            "version": _str(compiler, "version", _COMPILER),
        },
    )


def _fixture_case_sets(
    document: Mapping[str, Any], profile_refs: tuple[str, ...]
) -> tuple[FixtureCaseSet, ...]:
    where = "closure.fixture_case_sets"
    sets: list[FixtureCaseSet] = []
    for i, raw in enumerate(_list(document.get("fixture_case_sets"), where)):
        entry_where = f"{where}[{i}]"
        entry = _mapping(raw, entry_where)
        unknown = sorted(set(entry) - _SET_KEYS)
        if unknown:
            raise ClosureRefused(f"{entry_where}: unknown fields {unknown}")
        profile_ref = _str(entry, "profile_ref", entry_where)
        if profile_ref not in profile_refs:
            raise ClosureRefused(f"{entry_where}.profile_ref is not one of closure.profile_refs")
        if profile_ref in {s.profile_ref for s in sets}:
            raise ClosureRefused(f"{entry_where}.profile_ref {profile_ref!r} is bound twice")
        sets.append(
            FixtureCaseSet(
                profile_ref=profile_ref,
                ref=_str(entry, "fixture_case_ref", entry_where),
                digest=_digest(entry, "fixture_case_digest", entry_where),
            )
        )
    return tuple(sets)


def _package(document: Mapping[str, Any], base: Path) -> BoundPackage:
    where = "closure.package"
    entry = _mapping(document.get("package"), where)
    unknown = sorted(set(entry) - _PACKAGE_KEYS)
    if unknown:
        raise ClosureRefused(f"{where}: unknown fields {unknown}")
    return BoundPackage(
        directory=_inside(base, _str(entry, "dir", where), f"{where}.dir"),
        manifest_digest=_digest(entry, "manifest_digest", where),
    )


def _consumed_packages(document: Mapping[str, Any], base: Path) -> tuple[ConsumedPackage, ...]:
    """Each entry is the compiler's consumed-package record, verbatim, plus ``dir``. Two entries
    that name one product, distribution or import package are ambiguous and refuse."""
    where = "closure.consumed_packages"
    out: list[ConsumedPackage] = []
    seen: set[tuple[str, str]] = set()
    for i, raw in enumerate(_list(document.get("consumed_packages"), where)):
        at = f"{where}[{i}]"
        entry = _mapping(raw, at)
        if set(entry) != set(_CONSUMED_KEYS | {"dir"}):
            raise ClosureRefused(
                f"{at}: fields must be exactly {sorted(_CONSUMED_KEYS | {'dir'})}, "
                f"got {sorted(entry)}"
            )
        distribution = _mapping(entry["distribution"], f"{at}.distribution")
        _str(distribution, "version", f"{at}.distribution")
        _digest(entry, "manifest_digest", at)
        identities = (
            ("product_ref", _str(entry, "product_ref", at)),
            (
                "distribution",
                node_artifact.distribution_key(_str(distribution, "name", f"{at}.distribution")),
            ),
            ("import_package", _str(entry, "import_package", at)),
        )
        for identity in identities:
            if identity in seen:
                raise ClosureRefused(
                    f"{at}: ambiguous composition: {identity[0]} {identity[1]!r} is bound twice"
                )
            seen.add(identity)
        out.append(
            ConsumedPackage(
                record={k: v for k, v in entry.items() if k != "dir"},
                directory=_inside(base, _str(entry, "dir", at), f"{at}.dir"),
            )
        )
    return tuple(out)


def _load_in_process(closure_path: Path, document: Mapping[str, Any]) -> Closure:
    """``l9.conformance-closure/v2`` and ``/v3``: a closed field set and an explicit, non-node
    subject. v2 is exactly as before; v3 adds the compiled package and what it consumes."""
    v3 = document.get("schema") == CLOSURE_SCHEMA_V3
    schema = CLOSURE_SCHEMA_V3 if v3 else CLOSURE_SCHEMA_V2
    kinds = SUBJECT_KINDS_V3 if v3 else (SUBJECT_DEPENDENCY,)
    for key in _NODE_ONLY_KEYS:
        if key in document:
            raise ClosureRefused(
                f"closure.{key}: Node artifact and Gate driver evidence is not evidence about "
                f"a {' or '.join(kinds)} subject ({schema} carries neither)"
            )
    unknown = sorted(set(document) - (_V3_KEYS if v3 else _V2_KEYS))
    if unknown:
        raise ClosureRefused(f"closure: unknown fields {unknown} in {schema}")
    bindings = (LOCAL_CALL_BINDING, LOCAL_WITNESS_BINDING) if v3 else (LOCAL_CALL_BINDING,)
    binding = _str(document, "suite_binding", _CLOSURE)
    if binding not in bindings:
        raise ClosureRefused(f"closure.suite_binding is not {' or '.join(bindings)} ({schema})")
    status = _str(document, "authority_status", _CLOSURE)
    if status not in authority.STATUSES:
        raise ClosureRefused(f"closure.authority_status {status!r} is not interpretable")
    where = "closure.subject"
    subject = _mapping(document.get("subject"), where)
    unknown = sorted(set(subject) - (_V3_SUBJECT_KEYS if v3 else _SUBJECT_KEYS))
    if unknown:
        raise ClosureRefused(f"{where}: unknown fields {unknown}")
    kind = _str(subject, "kind", where)
    if kind not in kinds:
        raise ClosureRefused(
            f"{where}.kind {kind!r} is not {' or '.join(kinds)}; "
            f"a node is bound by {CLOSURE_SCHEMA}"
        )
    compiler = _mapping(document.get("compiler"), _COMPILER)
    base = closure_path.parent
    profile_refs = _profile_refs(document)
    authority_revision = _str(document, "authority_revision", _CLOSURE)
    schema_sources = _schema_sources(document, status)
    try:
        release = authority.recognize(
            status, authority_revision, [(s.ref, s.digest) for s in schema_sources]
        )
    except authority.AuthorityUnverified as exc:
        raise ClosureRefused(f"closure.authority_status: {exc}") from exc

    def path(key: str) -> Path:
        return _inside(base, _str(document, key, _CLOSURE), f"closure.{key}")

    return Closure(
        path=closure_path,
        digest=sha256_file(closure_path),
        product_ref=_str(document, "product_ref", _CLOSURE),
        ir_path=path("ir"),
        ir_digest=_digest(document, "ir_digest", _CLOSURE),
        fixture_ir_path=path("fixture_ir"),
        fixture_ir_digest=_digest(document, "fixture_ir_digest", _CLOSURE),
        suite_dir=path("suite_dir"),
        suite_files=_suite_files(document),
        artifact_dir=_inside(base, _str(subject, "dir", where), f"{where}.dir"),
        artifact_manifest_path=_inside(base, _str(subject, "manifest", where), f"{where}.manifest"),
        artifact_manifest_digest=_digest(subject, "manifest_digest", where),
        source_revision=_str(document, "source_revision", _CLOSURE),
        driver=None,
        profile_refs=profile_refs,
        authority_revision=authority_revision,
        authority_status=status,
        product_manifest_closure_digest=_digest(
            document, "product_manifest_closure_digest", _CLOSURE
        ),
        schema_sources=schema_sources,
        fixture_ir_schema_ref=_fixture_ir_binding(document),
        compiler={
            "name": _str(compiler, "name", _COMPILER),
            "version": _str(compiler, "version", _COMPILER),
        },
        schema=schema,
        subject_kind=kind,
        suite_binding=binding,
        fixture_case_sets=_fixture_case_sets(document, profile_refs),
        release=release,
        archetype_ref=_str(subject, "archetype_ref", where) if v3 else None,
        package=_package(document, base) if v3 else None,
        consumed_packages=_consumed_packages(document, base) if v3 else (),
    )


def check_ir(closure: Closure) -> None:
    """The IR's raw bytes and coordinates are exactly the closure's."""
    if not closure.ir_path.is_file() or closure.ir_path.is_symlink():
        raise ClosureRefused(f"conformance IR {closure.ir_path} is missing")
    actual = sha256_bytes(closure.ir_path.read_bytes())
    if actual != closure.ir_digest:
        raise ClosureRefused(
            f"conformance IR digest mismatch: bound {closure.ir_digest}, actual {actual}"
        )
    document = _mapping(_json(closure.ir_path, "conformance IR"), "conformance IR")
    subject = _mapping(document.get("subject"), "ir.subject")
    provenance = _mapping(document.get("provenance"), "ir.provenance")
    authority = _mapping(document.get("authority"), "ir.authority")
    if subject.get("product_ref") != closure.product_ref:
        raise ClosureRefused("ir.subject.product_ref is not the closure product")
    for where, mapping in (("ir.subject", subject), ("ir.provenance", provenance)):
        if mapping.get("fixture_ir_digest") != closure.fixture_ir_digest:
            raise ClosureRefused(f"{where}.fixture_ir_digest is not the closure's fixture IR")
        if mapping.get("closure_digest") != closure.product_manifest_closure_digest:
            raise ClosureRefused(f"{where}.closure_digest is not the closure's")
    if authority.get("authority_revision") != closure.authority_revision:
        raise ClosureRefused("ir.authority.authority_revision differs from the closure's")
    profile = _mapping(document.get("fixture_profile"), "ir.fixture_profile")
    if tuple(_list(profile.get("profile_refs"), "ir.fixture_profile")) != closure.profile_refs:
        raise ClosureRefused("ir.fixture_profile.profile_refs differ from the closure's")


def _fixture_ir_schema(closure: Closure, document: Mapping[str, Any]) -> str:
    """The fixture IR's own schema: one this runner interprets, and the one the closure's
    schema binding names for its fixture IR (when the binding names one)."""
    schema = document.get("schema")
    if not isinstance(schema, str) or schema not in FIXTURE_IR_SCHEMAS:
        raise ClosureRefused(
            f"fixture IR schema {schema!r} is not one of {sorted(FIXTURE_IR_SCHEMAS)}"
        )
    bound = closure.fixture_ir_schema_ref
    if bound != schema:
        raise ClosureRefused(
            f"fixture IR schema {schema} is not the closure schema binding's {bound}"
        )
    return schema


def _contexts(case: Mapping[str, Any], where: str) -> list[tuple[str, Any]]:
    """Every invocation context the v2 schema declares, at its four positions: a given step,
    ``when``, a ``when.steps[]`` member, and an ``expect.observations[]`` member."""
    found: list[tuple[str, Any]] = []

    def collect(holder: Any, at: str) -> None:
        if isinstance(holder, Mapping) and "context" in holder:
            found.append((f"{at}.context", cast(Mapping[str, Any], holder)["context"]))

    def members(parent: Any, key: str, at: str) -> list[Any]:
        if not isinstance(parent, Mapping):
            return []
        value = cast(Mapping[str, Any], parent).get(key)
        return _list(value, f"{at}.{key}") if value is not None else []

    given, when, expect = case.get("given"), case.get("when"), case.get("expect")
    for j, step in enumerate(members(given, "steps", f"{where}.given")):
        collect(step, f"{where}.given.steps[{j}]")
    collect(when, f"{where}.when")
    for j, step in enumerate(members(when, "steps", f"{where}.when")):
        collect(step, f"{where}.when.steps[{j}]")
    for j, obs in enumerate(members(expect, "observations", f"{where}.expect")):
        collect(obs, f"{where}.expect.observations[{j}]")
    return found


def _check_v2_contexts(document: Mapping[str, Any]) -> None:
    """``l9.fixture-ir/v2`` context: an ``idempotency_key``, where present, is a non-empty
    string literal (never a mapping such as ``$from``, a number, or empty). v1 is untouched."""
    for i, raw in enumerate(_list(document.get("fixture_cases"), "fixture IR fixture_cases")):
        where = f"fixture_cases[{i}]"
        for at, context in _contexts(_mapping(raw, where), where):
            if not isinstance(context, Mapping) or IDEMPOTENCY_KEY not in context:
                continue
            value = cast(Mapping[str, Any], context)[IDEMPOTENCY_KEY]
            if not isinstance(value, str) or not value:
                raise ClosureRefused(f"{at}.{IDEMPOTENCY_KEY}: expected non-empty string")


def fixture_ir_schema(closure: Closure) -> str:
    """The closure's fixture IR payload schema, verified as in :func:`law_index`."""
    document = _mapping(_json(closure.fixture_ir_path, "fixture IR"), "fixture IR")
    return _fixture_ir_schema(closure, document)


def law_index(closure: Closure) -> dict[str, str]:
    """The fixture IR's law ref -> declared verification class (its semantic digest is
    verified by the runner); its subject must be the closure's."""
    document = _mapping(_json(closure.fixture_ir_path, "fixture IR"), "fixture IR")
    if _fixture_ir_schema(closure, document) == FIXTURE_IR_V2_SCHEMA:
        _check_v2_contexts(document)
    subject = _mapping(document.get("subject"), "fixture IR subject")
    if subject.get("product_ref") != closure.product_ref:
        raise ClosureRefused("fixture IR subject.product_ref is not the closure product")
    if subject.get("closure_digest") != closure.product_manifest_closure_digest:
        raise ClosureRefused("fixture IR subject.closure_digest is not the closure's")
    laws: dict[str, str] = {}
    for i, raw in enumerate(_list(document.get("law_index"), "fixture IR law_index")):
        entry = _mapping(raw, f"law_index[{i}]")
        ref = _str(entry, "law_ref", f"law_index[{i}]")
        vclass = _str(entry, "verification_class", f"law_index[{i}]")
        if vclass not in ir.VERIFICATION_CLASSES:
            raise ClosureRefused(f"law_index[{i}].verification_class {vclass!r} is not known")
        if ref in laws:
            raise ClosureRefused(f"fixture IR law_index lists {ref!r} twice")
        laws[ref] = vclass
    return laws


def check_suite_table(closure: Closure) -> None:
    """The rendered case table (bytes verified by the runner) names this product, and every
    case the IR plans to execute is a case of that table.

    A planned case id selects a test only after it is found in the closure's own case table,
    so no case-derived value reaches a subprocess unless the bound suite declares it.
    """
    table = _mapping(
        _json(closure.suite_dir / ir_v1.PYTEST_V2_CASES_FILE, "suite case table"), "case table"
    )
    if table.get("binding") != SUITE_BINDING:
        raise ClosureRefused(f"suite case table binding is not {SUITE_BINDING}")
    if table.get("product_ref") != closure.product_ref:
        raise ClosureRefused("suite case table product_ref is not the closure product")
    declared = {
        _str(_mapping(c, f"case table cases[{i}]"), "id", f"case table cases[{i}]")
        for i, c in enumerate(_list(table.get("cases"), "case table cases"))
    }
    _check_planned_cases(closure, declared)


def _check_planned_cases(closure: Closure, declared: set[str]) -> None:
    """Every case the IR plans to execute is a case the bound table declares."""
    document = _mapping(_json(closure.ir_path, "conformance IR"), "conformance IR")
    for i, raw in enumerate(_list(document.get("obligations"), "ir.obligations")):
        plan = _mapping(raw, f"ir.obligations[{i}]").get("execution_plan")
        if plan is None:
            continue
        cases = _list(_mapping(plan, f"ir.obligations[{i}].execution_plan").get("cases"), "cases")
        missing = sorted({str(c) for c in cases} - declared)
        if missing:
            raise ClosureRefused(
                f"ir.obligations[{i}]: planned cases {missing} are not in the suite case table"
            )


def check_source_revision(closure: Closure, supplied: str | None) -> None:
    if supplied is not None and supplied != closure.source_revision:
        raise ClosureRefused(
            f"source revision mismatch: supplied {supplied}, closure {closure.source_revision}"
        )


def suite_binding(closure: Closure) -> ir_v1.SuiteBinding:
    """The closure's suite as the runner's v1 suite binding (same checks apply): the pytest/v2
    rendering, the one-file local-call/v2 case table, or a local-witness/v1 index and the
    witness modules beside it (:func:`check_witness_index`)."""
    names = {f.path for f in closure.suite_files}
    local = closure.suite_binding == LOCAL_CALL_BINDING
    expected = ir_v1.LOCAL_CALL_FILES if local else ir_v1.PYTEST_V2_FILES
    if closure.suite_binding != LOCAL_WITNESS_BINDING and names != set(expected):
        raise ClosureRefused(
            f"closure suite_files must be exactly {sorted(expected)}, got {sorted(names)}"
        )
    return ir_v1.SuiteBinding(
        files=closure.suite_files,
        ir_ref=ir_v1.SCHEMA,
        fixture_ir_ref=fixture_ir_schema(closure),
        canonical_admitted=(
            closure.release is not None
            if closure.in_process
            else AUTHORITY_STATUS[closure.authority_status]
        ),
        layout=closure.suite_binding,
    )


def harness_request(closure: Closure, product_root: Path) -> harness.HarnessRequest:
    """The ruling-D5 harness request for the closure's driver under ``product_root``."""
    if not product_root.is_dir():
        raise ClosureRefused(f"product root {product_root} is not a directory")
    driver = closure.driver
    if driver is None:
        raise ClosureRefused(f"a {closure.subject_kind} closure binds no driver harness")
    root_dir = _inside(product_root, driver.harness_root, "driver_factory.harness_root")
    for part in PurePosixPath(driver.harness_root).parents:
        if (product_root / part).is_symlink():
            raise ClosureRefused(f"harness root path component {part} is a symlink")
    for data_file in driver.data_files:
        # A symlink anywhere on the path, parent directories included, could bind and lay
        # out bytes that are not in the product.
        where = f"driver_factory.data_files {data_file.path}"
        _inside(product_root, data_file.path, where)
        posix = PurePosixPath(data_file.path)
        for part in (posix, *posix.parents):
            if (product_root / part).is_symlink():
                raise ClosureRefused(f"{where}: path component {part} is a symlink")
    return harness.HarnessRequest(
        root_dir=root_dir,
        root=driver.harness_root,
        source_revision=closure.source_revision,
        driver_ref=driver.driver,
        product_dir=product_root,
        data_files=tuple(f.path for f in driver.data_files),
    )


def check_driver(closure: Closure, binding: harness.HarnessBinding) -> None:
    """The D5 binding must hold the driver module, and every data file the closure names,
    at exactly the closure's digest."""
    driver = closure.driver
    if driver is None:
        raise ClosureRefused(f"a {closure.subject_kind} closure binds no driver harness")
    bound = {f["path"]: f["sha256"] for f in binding.files}
    actual = bound.get(driver.module_path)
    if actual is None:
        raise ClosureRefused(f"driver module {driver.module_path} is not in the harness")
    if actual != driver.digest:
        raise ClosureRefused(
            f"driver module digest mismatch: bound {driver.digest}, actual {actual}"
        )
    for data_file in driver.data_files:
        actual = bound.get(data_file.path)
        if actual is None:
            raise ClosureRefused(f"driver data file {data_file.path} is not in the harness")
        if actual != data_file.sha256:
            raise ClosureRefused(
                f"driver data file digest mismatch for {data_file.path}: "
                f"bound {data_file.sha256}, actual {actual}"
            )


def coordinates(closure: Closure) -> dict[str, Any]:
    """The receipt's ``governing_coordinates.conformance_closure`` block."""
    return {
        "schema": closure.schema,
        "digest": closure.digest,
        "suite_binding": closure.suite_binding,
        "authority_status": closure.authority_status,
        "product_manifest_closure_digest": closure.product_manifest_closure_digest,
        "compiler": dict(closure.compiler),
    }


# ── local-call/v2 and the dependency subject (ADR-002) ───────────────────────
# The case table is data. Every rule below is checked before the runner's executor reads it,
# so nothing the table names reaches a subprocess unless it has this exact shape.


def _closed(mapping: Mapping[str, Any], allowed: frozenset[str], where: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise ClosureRefused(f"{where}: unknown fields {unknown}; {_IN_PROCESS_ONLY}")


def _references(value: Any) -> list[tuple[str, Any]]:
    """Every ``{"$name": ...}`` single-key mapping anywhere inside ``value``."""
    found: list[tuple[str, Any]] = []
    if isinstance(value, Mapping):
        mapping = cast(Mapping[str, Any], value)
        keys = list(mapping)
        if len(keys) == 1 and keys[0].startswith("$"):
            found.append((keys[0], mapping[keys[0]]))
        else:
            for child in mapping.values():
                found.extend(_references(child))
    elif isinstance(value, list):
        for child in cast(list[Any], value):
            found.extend(_references(child))
    return found


def _step_ref(ref: Any, known: list[str], where: str) -> tuple[str, str]:
    """``{"step": <known step id>, "path": <dotted path>}`` exactly."""
    mapping = _mapping(ref, where)
    step, path = mapping.get("step"), mapping.get("path")
    if set(mapping) != {"step", "path"} or not isinstance(step, str) or not isinstance(path, str):
        raise ClosureRefused(f"{where}: expected exactly {{step, path}} strings")
    if step not in known:
        raise ClosureRefused(f"{where}: step {step!r} is not an earlier step of the case")
    return step, path


def _table_step(
    raw: Any, where: str, surfaces: Mapping[str, str], earlier: list[str], *, setup: bool
) -> str:
    step = _mapping(raw, where)
    _closed(step, _SETUP_STEP_KEYS if setup else _STEP_KEYS, where)
    step_id = _str(step, "id", where)
    if step_id in earlier:
        raise ClosureRefused(f"{where}.id {step_id!r} is used twice in the case")
    if _str(step, "surface", where) not in surfaces:
        raise ClosureRefused(f"{where}.surface {step['surface']!r} is not a bound surface")
    for name, ref in _references(_mapping(step.get("request"), f"{where}.request")):
        if name != "$from":
            raise ClosureRefused(f"{where}.request: {name} is not a request reference")
        _step_ref(ref, earlier, f"{where}.request $from")
    if "precondition" in step:
        precondition = _mapping(step["precondition"], f"{where}.precondition")
        for path, literal in precondition.items():
            if isinstance(literal, Mapping) or _references(literal):
                raise ClosureRefused(f"{where}.precondition[{path!r}]: expected a literal")
    return step_id


def _table_assertion(
    raw: Any, where: str, steps: list[str], case_laws: list[str], seen: set[str]
) -> None:
    assertion = _mapping(raw, where)
    _closed(assertion, _ASSERTION_KEYS, where)
    assertion_id = _str(assertion, "id", where)
    if assertion_id in seen:
        raise ClosureRefused(f"{where}.id {assertion_id!r} is used twice in the case")
    seen.add(assertion_id)
    if _str(assertion, "law_ref", where) not in case_laws:
        raise ClosureRefused(f"{where}.law_ref is not one of the case's source_law_refs")
    step, path = _str(assertion, "step", where), assertion.get("path")
    if step not in steps:
        raise ClosureRefused(f"{where}.step {step!r} is not a step of the case")
    if not isinstance(path, str):
        raise ClosureRefused(f"{where}.path: expected a dotted path string")
    predicate = assertion.get("predicate")
    if predicate not in _PREDICATES:
        raise ClosureRefused(
            f"{where}.predicate {predicate!r} is not one of {sorted(_PREDICATES)}; a case "
            "that needs another predicate is unresolved, never executable"
        )
    if (predicate in _PRESENCE_PREDICATES) == ("operand" in assertion):
        takes = "no" if predicate in _PRESENCE_PREDICATES else "an"
        raise ClosureRefused(f"{where}: {predicate} takes {takes} operand")
    operand = assertion.get("operand")
    if not _references(operand):
        return
    if not isinstance(operand, Mapping) or list(cast(Mapping[str, Any], operand)) != ["$observed"]:
        raise ClosureRefused(f"{where}.operand: a reference is exactly {{$observed: ...}}")
    if predicate not in _RELATIONAL_PREDICATES:
        raise ClosureRefused(f"{where}: $observed is allowed only in a relational predicate")
    observed = _step_ref(
        cast(Mapping[str, Any], operand)["$observed"], steps, f"{where}.operand $observed"
    )
    if observed == (step, path):
        raise ClosureRefused(f"{where}: $observed names the assertion's own target value")


def _table_case(raw: Any, where: str, surfaces: Mapping[str, str], laws: set[str]) -> str:
    case = _mapping(raw, where)
    _closed(case, _CASE_KEYS, where)
    case_id = _str(case, "id", where)
    case_laws = [str(r) for r in _list(case.get("source_law_refs"), f"{where}.source_law_refs")]
    unknown_laws = sorted(set(case_laws) - laws)
    if not case_laws or unknown_laws:
        raise ClosureRefused(
            f"{where}.source_law_refs must be non-empty laws of the fixture IR law_index "
            f"(not in the index: {unknown_laws})"
        )
    disposition = case.get("disposition")
    if disposition == "unresolved":
        blocked = _list(case.get("blocked_by"), f"{where}.blocked_by")
        if not blocked or not all(isinstance(b, str) and b for b in blocked):
            raise ClosureRefused(f"{where}.blocked_by: an unresolved case names why")
        return case_id
    if disposition != "executable" or "blocked_by" in case:
        raise ClosureRefused(f"{where}.disposition is not executable or unresolved")
    steps: list[str] = []
    for i, raw_step in enumerate(_list(case.get("setup"), f"{where}.setup")):
        steps.append(_table_step(raw_step, f"{where}.setup[{i}]", surfaces, steps, setup=True))
    calls = _list(case.get("calls"), f"{where}.calls")
    for i, raw_step in enumerate(calls):
        steps.append(_table_step(raw_step, f"{where}.calls[{i}]", surfaces, steps, setup=False))
    assertions = _list(case.get("assertions"), f"{where}.assertions")
    if not calls or not assertions:
        raise ClosureRefused(f"{where}: an executable case has at least one call and assertion")
    seen: set[str] = set()
    for i, raw_assertion in enumerate(assertions):
        _table_assertion(raw_assertion, f"{where}.assertions[{i}]", steps, case_laws, seen)
    return case_id


def _local_call_table(closure: Closure) -> Mapping[str, Any]:
    path = closure.suite_dir / ir_v1.LOCAL_CALL_CASES_FILE
    return _mapping(_json(path, "local-call case table"), "case table")


def _table_surfaces(table: Mapping[str, Any]) -> dict[str, str]:
    surfaces: dict[str, str] = {}
    for surface, target in _mapping(table.get("surfaces"), "case table surfaces").items():
        if not isinstance(target, str) or not _DRIVER_SPEC.fullmatch(target):
            raise ClosureRefused(f"case table surfaces[{surface!r}] is not module:callable")
        surfaces[surface] = target
    if not surfaces:
        raise ClosureRefused("case table surfaces: must bind at least one surface")
    return surfaces


def check_local_call_table(closure: Closure) -> None:
    """The bound ``local-call/v2`` case table (bytes verified by the runner): closed shape,
    this product and closure, every law a law of the fixture IR, and every case the IR plans
    a case of the table."""
    table = _local_call_table(closure)
    _closed(table, _TABLE_KEYS, "case table")
    if table.get("binding") != LOCAL_CALL_BINDING:
        raise ClosureRefused(f"suite case table binding is not {LOCAL_CALL_BINDING}")
    if table.get("call_convention") != LOCAL_CALL_CONVENTION:
        raise ClosureRefused(f"case table call_convention is not {LOCAL_CALL_CONVENTION}")
    if table.get("product_ref") != closure.product_ref:
        raise ClosureRefused("suite case table product_ref is not the closure product")
    if table.get("closure_digest") != closure.product_manifest_closure_digest:
        raise ClosureRefused("suite case table closure_digest is not the closure's")
    surfaces = _table_surfaces(table)
    laws = set(law_index(closure))
    declared: set[str] = set()
    for i, raw in enumerate(_list(table.get("cases"), "case table cases")):
        case_id = _table_case(raw, f"case table cases[{i}]", surfaces, laws)
        if case_id in declared:
            raise ClosureRefused(f"case table cases[{i}].id {case_id!r} is declared twice")
        declared.add(case_id)
    if not declared:
        raise ClosureRefused("case table cases: must not be empty")
    _check_planned_cases(closure, declared)


def check_no_gate_surface(closure: Closure) -> None:
    """A dependency declares no Gate action (Quantum-L9/.github product_kinds.yaml
    kinds.dependency.forbidden: implicit_gate_registration): a fixture IR that declares one is
    Gate evidence and refuses."""
    document = _mapping(_json(closure.fixture_ir_path, "fixture IR"), "fixture IR")
    surface = document.get("interface_surface")
    if surface is None:
        return
    actions = _mapping(surface, "fixture IR interface_surface").get("actions")
    if actions is not None and _list(actions, "fixture IR interface_surface.actions"):
        raise ClosureRefused(
            f"fixture IR interface_surface.actions declares Gate actions for a "
            f"{closure.subject_kind} subject"
        )


def check_dependency_subject(closure: Closure, artifact: node_artifact.NodeArtifact) -> None:
    """The verified subject of a v2 or v3 closure is a source subject at the closure's
    revision, and every surface a case table binds is a callable of one of its packages."""
    if artifact.manifest_schema != node_artifact.SOURCE_SUBJECT_SCHEMA:
        raise ClosureRefused(
            f"subject manifest {artifact.manifest_schema} is not "
            f"{node_artifact.SOURCE_SUBJECT_SCHEMA}: a {closure.subject_kind} subject is bound "
            "source, never a node artifact"
        )
    if artifact.source_revision != closure.source_revision:
        raise ClosureRefused(
            f"subject manifest source_revision {artifact.source_revision} is not the "
            f"closure's {closure.source_revision}"
        )
    if closure.suite_binding != LOCAL_CALL_BINDING:
        return
    for surface, target in _table_surfaces(_local_call_table(closure)).items():
        package = target.partition(":")[0].split(".")[0]
        if package not in artifact.packages:
            raise ClosureRefused(
                f"case table surfaces[{surface!r}] {target} is outside the bound subject "
                f"packages {sorted(artifact.packages)}"
            )


# ── local-witness/v1 and the composed subject (ADR-003) ──────────────────────


def check_witness_index(closure: Closure) -> None:
    """The bound ``local-witness/v1`` index: closed shape, this product and closure, a witness
    module of the bound suite, and every case the IR plans. The runner's own files are laid
    beside the suite, so a suite file that would take the place of one refuses."""
    names = {f.path for f in closure.suite_files}
    taken = sorted(names & ir_v1.RUNNER_SUITE_FILES)
    if taken:
        raise ClosureRefused(f"suite files {taken} would replace the runner's own")
    reserved = sys.stdlib_module_names | {"pytest", "_pytest", "pluggy", "iniconfig"}
    shadowing = sorted(n for n in names if n.partition("/")[0].partition(".")[0] in reserved)
    if shadowing:
        raise ClosureRefused(f"suite files {shadowing} would shadow a module the runner needs")
    if ir_v1.LOCAL_WITNESS_INDEX_FILE not in names:
        raise ClosureRefused(f"closure.suite_files lacks {ir_v1.LOCAL_WITNESS_INDEX_FILE}")
    where = "witness index"
    index = _mapping(_json(closure.suite_dir / ir_v1.LOCAL_WITNESS_INDEX_FILE, where), where)
    if set(index) != set(_WITNESS_INDEX_KEYS):
        raise ClosureRefused(f"{where}: fields must be exactly {sorted(_WITNESS_INDEX_KEYS)}")
    if index["binding"] != LOCAL_WITNESS_BINDING:
        raise ClosureRefused(f"{where}.binding is not {LOCAL_WITNESS_BINDING}")
    if index["product_ref"] != closure.product_ref:
        raise ClosureRefused(f"{where}.product_ref is not the closure product")
    if index["closure_digest"] != closure.product_manifest_closure_digest:
        raise ClosureRefused(f"{where}.closure_digest is not the closure's")
    if index["port_evidence"] != REFERENCE_PORTS:
        raise ClosureRefused(
            f"{where}.port_evidence {index['port_evidence']!r} is not {REFERENCE_PORTS}: this "
            "runner starts no provider, so a witness is never evidence about one"
        )
    module, registry = _str(index, "module", where), _str(index, "registry", where)
    if not module.isidentifier() or not registry.isidentifier() or f"{module}.py" not in names:
        raise ClosureRefused(f"{where}: {module}:{registry} is not a module of the bound suite")
    declared: set[str] = set()
    for i, raw in enumerate(_list(index["cases"], f"{where}.cases")):
        at = f"{where}.cases[{i}]"
        case = _mapping(raw, at)
        case_id = _str(case, "id", at)
        if case_id in declared:
            raise ClosureRefused(f"{at}.id {case_id!r} is declared twice")
        declared.add(case_id)
        if set(case) - _WITNESS_CASE_KEYS:
            raise ClosureRefused(f"{at}: unknown fields {sorted(set(case) - _WITNESS_CASE_KEYS)}")
        if case.get("disposition") == "unresolved" and "witness" not in case:
            blocked = _list(case.get("blocked_by"), f"{at}.blocked_by")
            if not blocked or not all(isinstance(b, str) and b for b in blocked):
                raise ClosureRefused(f"{at}.blocked_by: an unresolved case names why")
        elif case.get("disposition") != "executable" or "blocked_by" in case:
            raise ClosureRefused(f"{at}.disposition is not executable or unresolved")
        else:
            _str(case, "witness", at)
    if not declared:
        raise ClosureRefused(f"{where}.cases: must not be empty")
    _check_planned_cases(closure, declared)


def _check_compiled_from(package: node_artifact.PackageArtifact, revision: str, where: str) -> None:
    if package.authority_revision != revision:
        raise ClosureRefused(
            f"{where} was compiled at {package.authority_revision}, the closure's authority is "
            f"{revision}"
        )
    if package.binding_admission != authority.ADMITTED:
        raise ClosureRefused(f"{where} binding_admission is {package.binding_admission!r}")


def _module_name(path: str) -> str:
    """The dotted module a file is imported as; a file no import reaches keeps its own path."""
    parent, _, name = path.rpartition("/")
    stem, _, suffix = name.partition(".")
    if suffix.rpartition(".")[2] not in ("py", "pyc", "so", "pyd"):
        return path
    return parent if stem == "__init__" else f"{parent}/{stem}".lstrip("/")


def check_package(
    closure: Closure, subject: node_artifact.NodeArtifact, package: node_artifact.PackageArtifact
) -> tuple[str, ...]:
    """The compiled package is this product's, of the stated kind, and the subject executes its
    bytes: every module it ships is in the subject byte for byte. Returns the subject files the
    compiler did not emit (product-authored), which the receipt names."""
    where = "closure.package"
    if package.product_ref != closure.product_ref:
        raise ClosureRefused(f"{where}: manifest product {package.product_ref} is not the subject")
    _check_compiled_from(package, closure.authority_revision, where)
    release = authority.release_at(closure.authority_revision)
    bound_kind = release.target_bindings.get(package.target_binding) if release else None
    if bound_kind is not None and bound_kind != closure.subject_kind:
        raise ClosureRefused(
            f"{where}: {package.target_binding} realizes product kind {bound_kind}, the subject "
            f"is stated to be a {closure.subject_kind}"
        )
    if release is not None and closure.release is not None and bound_kind is None:
        raise ClosureRefused(
            f"{where}: {package.target_binding} is not a target binding {release.version} admits"
        )
    archetype = release.archetypes.get(str(closure.archetype_ref)) if release else None
    if release is not None and archetype is None:
        raise ClosureRefused(
            f"closure.subject.archetype_ref {closure.archetype_ref} is not in {release.version}"
        )
    if archetype is not None and archetype.product_kind != closure.subject_kind:
        raise ClosureRefused(
            f"closure.subject.archetype_ref {closure.archetype_ref} is a "
            f"{archetype.product_kind} archetype, the subject is a {closure.subject_kind}"
        )
    held = {f["path"]: f["sha256"] for f in subject.files}
    built = {_module_name(m["path"]): m["path"] for m in package.modules}
    for path in sorted(set(held) - set(built.values())):
        if _module_name(path) in built:
            raise ClosureRefused(
                f"{where}: subject file {path} would take the place of the compiled "
                f"{built[_module_name(path)]}"
            )
    for module in package.modules:
        if held.get(module["path"]) != module["sha256"]:
            raise ClosureRefused(
                f"{where}: subject file {module['path']} is not the compiled package's bytes"
            )
    return tuple(sorted(set(held) - {m["path"] for m in package.modules}))


def check_consumed(
    closure: Closure,
    package: node_artifact.PackageArtifact,
    consumed: list[node_artifact.PackageArtifact],
) -> None:
    """The packages composed at run time are exactly the ones the subject was compiled against.

    The subject's own manifest holds the compiler's record of each consumed package. The
    closure must repeat those records exactly, and each bound tree must be the package its
    record names: same product, manifest, distribution, import package and authority, and
    every surface under the recorded capability and contracts at the recorded digest.
    """
    where = "closure.consumed_packages"
    records = [dict(c.record) for c in closure.consumed_packages]
    if records != [dict(r) for r in package.consumed_packages]:
        raise ClosureRefused(
            f"{where} are not the packages the subject was compiled against "
            f"({[r.get('product_ref') for r in package.consumed_packages]})"
        )
    for record, provider in zip(records, consumed, strict=True):
        at = f"{where} {record['product_ref']}"
        if provider.product_ref != record["product_ref"]:
            raise ClosureRefused(f"{at}: the bound tree is {provider.product_ref}")
        _check_compiled_from(provider, closure.authority_revision, at)
        for name, actual in (
            ("manifest_schema", provider.manifest_schema),
            ("import_package", provider.import_package),
            ("distribution", {"name": provider.distribution, "version": provider.version}),
        ):
            if record[name] != actual:
                raise ClosureRefused(f"{at}: {name} is {actual}, recorded {record[name]}")
        if provider.import_package == package.import_package:
            raise ClosureRefused(f"{at}: ambiguous composition: it shares the subject's package")
        if node_artifact.distribution_key(provider.distribution) == (
            node_artifact.distribution_key(package.distribution)
        ):
            raise ClosureRefused(f"{at}: ambiguous composition: it shares the subject's name")
        for needed in provider.consumed_packages:
            if dict(needed) not in records:
                raise ClosureRefused(
                    f"{at} was compiled against {needed.get('product_ref')} at "
                    f"{needed.get('manifest_digest')}, which this closure does not bind"
                )
        _check_surfaces(record, provider, at)


def _check_surfaces(
    record: Mapping[str, Any], provider: node_artifact.PackageArtifact, at: str
) -> None:
    capabilities = _list(record["capabilities"], f"{at}.capabilities")
    if not capabilities:
        raise ClosureRefused(f"{at}: consumes no capability")
    for raw in capabilities:
        capability = _mapping(raw, f"{at}.capabilities")
        ref = _str(capability, "capability_ref", at)
        surfaces = _list(capability.get("surfaces"), f"{at}.{ref}.surfaces")
        if not surfaces:
            raise ClosureRefused(f"{at}: capability {ref} names no surface")
        for item in surfaces:
            surface = _mapping(item, f"{at}.{ref}.surfaces")
            offered = provider.surfaces.get(_str(surface, "surface", at))
            if offered is None or dict(surface) != {
                k: v for k, v in offered.items() if k != "capability_ref"
            }:
                raise ClosureRefused(
                    f"{at}: surface {surface['surface']} is not offered under the recorded contract"
                )
            if offered["capability_ref"] != ref:
                raise ClosureRefused(f"{at}: surface {surface['surface']} is not of {ref}")
