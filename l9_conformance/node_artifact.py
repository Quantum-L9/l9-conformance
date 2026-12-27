"""Node artifact binding: verify the exact node subject before any case executes.

Two manifest formats are accepted:

``l9.semantic-compiler.node-artifact-manifest/v1`` (compiler-local schema, candidate)
    Bound from the compiler agent's text description (l9-semantic-compiler
    agent/r5/COMPILER @ 1d2b0a3, unpublished). The manifest lives at
    ``evidence/artifact-manifest.yaml`` inside the node tree; its digest is the
    *semantic* digest (canonical JSON of the parsed mapping) and must equal
    ``evidence/compilation-receipt.yaml`` ``output.digest``. The node tree must hold
    exactly: every ``generated[]`` file, every ``packaging.included_bound_sources[]``
    file, every ``birth.artifacts[]`` file (compiler 0.16.0), the declared
    ``pyproject.toml`` (if any), and the two evidence files.

``l9-conformance/source-subject-manifest@0``
    The subject is a product's own source at a pinned revision (no compiled node exists,
    e.g. a compiler rehearsal that executes the product source directly). The manifest is
    held outside the tree, its digest is its raw bytes, and it names the
    ``source_revision`` (``<repo>@<40-hex>``), the ``source_path`` the files were taken
    from, and the importable ``packages``. The tree must hold exactly the listed files,
    every one inside a listed package. It is also the subject of a dependency closure
    (``l9.conformance-closure/v2``, ADR-002): bound source on the import path, which is not
    evidence that a built artifact installs.

``l9.semantic-compiler.package-artifact-manifest/v1`` (:func:`load_package`)
    A compiled Python package a v3 closure binds (ADR-003): the subject's own, or one it
    consumes. Verified exactly as a node tree is (semantic manifest digest, self-verifying
    compilation receipt, exact file set at raw sha256). It is never executed as a subject by
    this module; the runner composes its modules.

``l9-conformance/synthetic-node-manifest@0`` (test-only)
    ``{files: [{path, sha256}]}`` held outside the tree; digest = raw file bytes.

Anything unverifiable raises :class:`ArtifactRefused`.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

import yaml

from l9_conformance.digests import file_set_digest, sha256_canonical, sha256_file

COMPILER_MANIFEST_SCHEMA: Final = "l9.semantic-compiler.node-artifact-manifest/v1"
SYNTHETIC_MANIFEST_SCHEMA: Final = "l9-conformance/synthetic-node-manifest@0"
SOURCE_SUBJECT_SCHEMA: Final = "l9-conformance/source-subject-manifest@0"
PACKAGE_MANIFEST_SCHEMA: Final = "l9.semantic-compiler.package-artifact-manifest/v1"
COMPILER_RECEIPT_SCHEMA: Final = "l9.compiler-receipt/v1"
COMPILER_RECEIPT_TYPE: Final = "l9.receipt/compilation@1"
COMPILER_IDENTITY_PREFIX: Final = "l9.receipt-instance/"
MANIFEST_REL: Final = "evidence/artifact-manifest.yaml"
COMPILATION_RECEIPT_REL: Final = "evidence/compilation-receipt.yaml"


class ArtifactRefused(RuntimeError):
    """The node artifact could not be verified."""


@dataclass(frozen=True)
class NodeArtifact:
    manifest_schema: str
    manifest_digest: str
    files: list[dict[str, str]]
    product_ref: str | None
    bound_source_digest: str | None
    compilation_receipt: dict[str, str] | None
    python_paths: tuple[str, ...]  # relative to the node root
    # Source subject only: the manifest's own ``source_revision`` and importable packages.
    source_revision: str | None = None
    packages: tuple[str, ...] = ()


def _contained(rel: str, where: str) -> str:
    p = Path(rel)
    if not rel or p.is_absolute() or ".." in p.parts:
        raise ArtifactRefused(f"{where}: path {rel!r} must be relative and contained")
    return p.as_posix()


def _entries(value: Any, where: str, digest_key: str) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise ArtifactRefused(f"{where}: expected list")
    out: list[dict[str, str]] = []
    for i, raw in enumerate(cast(list[Any], value)):
        if not isinstance(raw, Mapping):
            raise ArtifactRefused(f"{where}[{i}]: expected mapping")
        entry = cast(Mapping[str, Any], raw)
        rel, digest = entry.get("path"), entry.get(digest_key)
        if not isinstance(rel, str) or not isinstance(digest, str):
            raise ArtifactRefused(f"{where}[{i}]: needs string path and {digest_key}")
        out.append({"path": _contained(rel, f"{where}[{i}]"), "sha256": digest})
    return out


def _tree_files(root: Path) -> set[str]:
    if not root.is_dir():
        raise ArtifactRefused(f"node artifact: directory {root} is missing")
    files: set[str] = set()
    for p in root.rglob("*"):
        if p.is_symlink():
            raise ArtifactRefused(f"node artifact: symlink {p.relative_to(root).as_posix()}")
        if p.is_file():
            files.add(p.relative_to(root).as_posix())
    return files


def _check_exact(root: Path, expected: Mapping[str, str | None]) -> list[dict[str, str]]:
    """Exact file set; ``None`` digest means bound by another mechanism (digest recorded)."""
    present = _tree_files(root)
    missing = sorted(set(expected) - present)
    extra = sorted(present - set(expected))
    if missing:
        raise ArtifactRefused(f"node artifact: bound files missing: {missing}")
    if extra:
        raise ArtifactRefused(f"node artifact: unbound files present: {extra}")
    out: list[dict[str, str]] = []
    for rel in sorted(expected):
        actual = sha256_file(root / rel)
        bound = expected[rel]
        if bound is not None and actual != bound:
            raise ArtifactRefused(
                f"node artifact: digest mismatch for {rel}: bound {bound}, actual {actual}"
            )
        out.append({"path": rel, "sha256": actual})
    return out


def load_yaml_mapping(path: Path, label: str) -> Mapping[str, Any]:
    if not path.is_file():
        raise ArtifactRefused(f"{label}: {path} is missing")
    try:
        data = yaml.safe_load(path.read_bytes())
    except yaml.YAMLError as exc:
        raise ArtifactRefused(f"{label}: unparseable: {exc}") from exc
    if not isinstance(data, Mapping):
        raise ArtifactRefused(f"{label}: expected mapping")
    return cast(Mapping[str, Any], data)


def distribution_key(name: str) -> str:
    """The normalized distribution name: two spellings of one name are one distribution."""
    return re.sub(r"[-_.]+", "-", name).lower()


def verify_compiler_receipt(receipt: Mapping[str, Any], manifest_digest: str) -> dict[str, str]:
    """Self-verify a compiler receipt (l9.compiler-receipt/v1) and its binding to the manifest.

    receipt_identity = "l9.receipt-instance/" + hex(digest(receipt with
    receipt_identity="pending", without receipt_digest)); receipt_digest =
    digest(receipt without receipt_digest).
    """
    if receipt.get("schema") != COMPILER_RECEIPT_SCHEMA:
        raise ArtifactRefused("compilation receipt: schema is not l9.compiler-receipt/v1")
    if receipt.get("receipt_type") != COMPILER_RECEIPT_TYPE:
        raise ArtifactRefused("compilation receipt: receipt_type is not l9.receipt/compilation@1")
    if receipt.get("operation") != "target_artifacts":
        raise ArtifactRefused("compilation receipt: operation is not target_artifacts")
    recorded_digest = receipt.get("receipt_digest")
    recorded_identity = receipt.get("receipt_identity")
    if not isinstance(recorded_digest, str) or not isinstance(recorded_identity, str):
        raise ArtifactRefused("compilation receipt: receipt_identity/receipt_digest missing")
    without_digest = {k: v for k, v in receipt.items() if k != "receipt_digest"}
    if sha256_canonical(without_digest) != recorded_digest:
        raise ArtifactRefused("compilation receipt: receipt_digest does not verify")
    pending = {**without_digest, "receipt_identity": "pending"}
    expected_identity = COMPILER_IDENTITY_PREFIX + sha256_canonical(pending).removeprefix("sha256:")
    if recorded_identity != expected_identity:
        raise ArtifactRefused("compilation receipt: receipt_identity does not verify")
    output = receipt.get("output")
    if not isinstance(output, Mapping) or cast(Mapping[str, Any], output).get("digest") != (
        manifest_digest
    ):
        raise ArtifactRefused("compilation receipt: output.digest does not bind the manifest")
    return {"receipt_identity": recorded_identity, "receipt_digest": recorded_digest}


def _section_entries(manifest: Mapping[str, Any], section: str, key: str) -> list[dict[str, str]]:
    value = manifest.get(section)
    if value is None:
        return []
    if not isinstance(value, Mapping):
        raise ArtifactRefused(f"artifact manifest: {section} is not a mapping")
    return _entries(cast(Mapping[str, Any], value).get(key, []), f"{section}.{key}", "digest")


def _manifest_files(manifest: Mapping[str, Any]) -> dict[str, str | None]:
    """Every node file the compiler manifest binds, path -> raw sha256 (as the compiler's own
    node verifier binds them): generated[], packaging.included_bound_sources[],
    birth.artifacts[] (compiler 0.16.0 node-birth package) and a declared pyproject."""
    generated = _entries(manifest.get("generated"), "generated", "digest")
    if not generated:
        raise ArtifactRefused("artifact manifest: generated[] is empty")
    if not isinstance(manifest.get("packaging"), Mapping):
        raise ArtifactRefused("artifact manifest: packaging missing")
    included = _section_entries(manifest, "packaging", "included_bound_sources")
    birth = _section_entries(manifest, "birth", "artifacts")
    expected_files: dict[str, str | None] = {}
    for entry in [*generated, *included, *birth]:
        if entry["path"] in expected_files and expected_files[entry["path"]] != entry["sha256"]:
            raise ArtifactRefused(f"artifact manifest: conflicting digests for {entry['path']}")
        expected_files[entry["path"]] = entry["sha256"]
    distribution = manifest.get("distribution")
    if isinstance(distribution, Mapping):
        dist = cast(Mapping[str, Any], distribution)
        if dist.get("status") == "declared":
            pyproject = dist.get("pyproject")
            if not isinstance(pyproject, Mapping):
                raise ArtifactRefused("artifact manifest: declared distribution lacks pyproject")
            pp = _entries([pyproject], "distribution.pyproject", "digest")[0]
            expected_files[pp["path"]] = pp["sha256"]
    return expected_files


def _load_compiler(artifact_dir: Path, manifest_path: Path, expected: str) -> NodeArtifact:
    if manifest_path.resolve() != (artifact_dir / MANIFEST_REL).resolve():
        raise ArtifactRefused(f"compiler manifest must be the node tree's {MANIFEST_REL}")
    manifest = load_yaml_mapping(manifest_path, "artifact manifest")
    digest = sha256_canonical(manifest)
    if digest != expected:
        raise ArtifactRefused(
            f"artifact manifest digest mismatch: bound {expected}, actual {digest}"
        )
    receipt = load_yaml_mapping(artifact_dir / COMPILATION_RECEIPT_REL, "compilation receipt")
    receipt_binding = verify_compiler_receipt(receipt, digest)
    product_ref = manifest.get("product_ref")
    if not isinstance(product_ref, str) or not product_ref:
        raise ArtifactRefused("artifact manifest: product_ref missing")
    if receipt.get("exact_subject_ref") != product_ref:
        raise ArtifactRefused("compilation receipt: exact_subject_ref is not the manifest product")
    expected_files = _manifest_files(manifest)
    # Evidence files are bound by the semantic manifest digest and the receipt's
    # self-digest above; their byte digests are recorded, not pre-bound.
    expected_files[MANIFEST_REL] = None
    expected_files[COMPILATION_RECEIPT_REL] = None
    files = _check_exact(artifact_dir, expected_files)
    python_paths = ["src", "."] if (artifact_dir / "src").is_dir() else ["."]
    return NodeArtifact(
        manifest_schema=COMPILER_MANIFEST_SCHEMA,
        manifest_digest=digest,
        files=files,
        product_ref=product_ref,
        bound_source_digest=file_set_digest(
            _section_entries(manifest, "packaging", "included_bound_sources")
        ),
        compilation_receipt=receipt_binding,
        python_paths=tuple(python_paths),
    )


def _load_synthetic(artifact_dir: Path, manifest_path: Path, expected: str) -> NodeArtifact:
    digest = sha256_file(manifest_path)
    if digest != expected:
        raise ArtifactRefused(
            f"artifact manifest digest mismatch: bound {expected}, actual {digest}"
        )
    manifest = load_yaml_mapping(manifest_path, "artifact manifest")
    entries = _entries(manifest.get("files"), "artifact manifest files", "sha256")
    if not entries:
        raise ArtifactRefused("artifact manifest: files must be a non-empty list")
    files = _check_exact(artifact_dir, {e["path"]: e["sha256"] for e in entries})
    return NodeArtifact(
        manifest_schema=SYNTHETIC_MANIFEST_SCHEMA,
        manifest_digest=digest,
        files=files,
        product_ref=None,
        bound_source_digest=None,
        compilation_receipt=None,
        python_paths=(".",),
    )


def _check_source_coordinates(manifest: Mapping[str, Any]) -> None:
    revision = manifest.get("source_revision")
    repo, sep, rev = str(revision).rpartition("@")
    if (
        not isinstance(revision, str)
        or not sep
        or not repo
        or len(rev) != 40
        or any(c not in "0123456789abcdef" for c in rev)
    ):
        raise ArtifactRefused("source subject: source_revision is not <repo>@<40-hex>")
    source_path = manifest.get("source_path")
    if not isinstance(source_path, str):
        raise ArtifactRefused("source subject: source_path missing")
    _contained(source_path, "source subject source_path")


def _source_packages(manifest: Mapping[str, Any]) -> list[str]:
    raw_packages = manifest.get("packages")
    if not isinstance(raw_packages, list) or not raw_packages:
        raise ArtifactRefused("source subject: packages must be a non-empty list")
    packages: list[str] = []
    for pkg in cast(list[Any], raw_packages):
        if not isinstance(pkg, str) or not pkg.isidentifier():
            raise ArtifactRefused(f"source subject: package {pkg!r} is not an identifier")
        packages.append(pkg)
    return packages


def _load_source_subject(artifact_dir: Path, manifest_path: Path, expected: str) -> NodeArtifact:
    digest = sha256_file(manifest_path)
    if digest != expected:
        raise ArtifactRefused(
            f"artifact manifest digest mismatch: bound {expected}, actual {digest}"
        )
    manifest = load_yaml_mapping(manifest_path, "artifact manifest")
    _check_source_coordinates(manifest)
    packages = _source_packages(manifest)
    entries = _entries(manifest.get("files"), "artifact manifest files", "sha256")
    if not entries:
        raise ArtifactRefused("artifact manifest: files must be a non-empty list")
    for entry in entries:
        if entry["path"].split("/", 1)[0] not in packages or "/" not in entry["path"]:
            raise ArtifactRefused(f"source subject: {entry['path']} is outside the packages")
    for pkg in packages:
        if f"{pkg}/__init__.py" not in {e["path"] for e in entries}:
            raise ArtifactRefused(f"source subject: package {pkg} has no bound __init__.py")
    files = _check_exact(artifact_dir, {e["path"]: e["sha256"] for e in entries})
    return NodeArtifact(
        manifest_schema=SOURCE_SUBJECT_SCHEMA,
        manifest_digest=digest,
        files=files,
        product_ref=None,
        bound_source_digest=file_set_digest(entries),
        compilation_receipt=None,
        python_paths=(".",),
        source_revision=str(manifest["source_revision"]),
        packages=tuple(packages),
    )


def load(artifact_dir: Path, manifest_path: Path, expected_digest: str) -> NodeArtifact:
    manifest = load_yaml_mapping(manifest_path, "artifact manifest")
    schema = manifest.get("schema")
    if schema == COMPILER_MANIFEST_SCHEMA:
        return _load_compiler(artifact_dir, manifest_path, expected_digest)
    if schema == SOURCE_SUBJECT_SCHEMA:
        return _load_source_subject(artifact_dir, manifest_path, expected_digest)
    if schema == SYNTHETIC_MANIFEST_SCHEMA:
        return _load_synthetic(artifact_dir, manifest_path, expected_digest)
    raise ArtifactRefused(f"artifact manifest schema {schema!r} is not supported")


@dataclass(frozen=True)
class PackageArtifact:
    """A verified compiled package. ``modules`` are its importable files, relative to the
    import root ``import_root`` inside the tree; ``files`` are every file of the tree."""

    manifest_schema: str
    manifest_digest: str
    compilation_receipt: Mapping[str, str]
    files: list[dict[str, str]]
    product_ref: str
    authority_revision: str
    binding_admission: str
    target_binding: str
    distribution: str
    version: str
    import_package: str
    import_root: str
    modules: list[dict[str, str]]
    # surface id -> the compiler's consumed-surface fields plus its capability_ref
    surfaces: Mapping[str, Mapping[str, Any]]
    ports: tuple[str, ...]  # every port the generated behaviour needs from its consumer
    consumed_packages: tuple[Mapping[str, Any], ...]


def text_field(mapping: Mapping[str, Any], *keys: str) -> str:
    value: Any = mapping
    for key in keys:
        value = cast(Mapping[str, Any], value).get(key) if isinstance(value, Mapping) else None
    if not isinstance(value, str) or not value:
        raise ArtifactRefused(f"package manifest: {'.'.join(keys)} is not a non-empty string")
    return value


def record_list(mapping: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    value = mapping.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, Mapping) for v in value):  # pyright: ignore[reportUnknownVariableType]
        raise ArtifactRefused(f"package manifest: {key} is not a list of mappings")
    return cast(list[Mapping[str, Any]], value)


def _package_surfaces(emission: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    generated = {text_field(g, "surface"): g for g in record_list(emission, "generated_behavior")}
    surfaces: dict[str, Mapping[str, Any]] = {}
    for public in record_list(emission, "public_programmatic_surfaces"):
        surface = text_field(public, "id")
        if surface in surfaces:
            raise ArtifactRefused(f"package manifest: surface {surface} is offered twice")
        behavior = generated.get(surface) or {}
        surfaces[surface] = {
            "surface": surface,
            "contract_ref": text_field(public, "contract_ref"),
            "behavior_contract_ref": behavior.get("behavior_contract_ref"),
            "behavior_contract_digest": behavior.get("behavior_contract_digest"),
            "exported_as": behavior.get("exported_as"),
            "capability_ref": text_field(public, "capability_ref"),
        }
    return surfaces


@dataclass(frozen=True)
class OpenedPackage:
    """What every compiled package tree states and binds, whatever its target."""

    manifest: Mapping[str, Any]
    manifest_digest: str
    emission: Mapping[str, Any]
    receipt: Mapping[str, Any]
    receipt_binding: Mapping[str, str]
    product_ref: str
    files: list[dict[str, str]]


def open_package(directory: Path, expected_digest: str) -> OpenedPackage:
    """Verify a compiled package tree: manifest digest, compilation receipt, exact files."""
    manifest = load_yaml_mapping(directory / MANIFEST_REL, "package manifest")
    if manifest.get("schema") != PACKAGE_MANIFEST_SCHEMA:
        raise ArtifactRefused(
            f"package manifest schema {manifest.get('schema')!r} is not {PACKAGE_MANIFEST_SCHEMA}"
        )
    digest = sha256_canonical(manifest)
    if digest != expected_digest:
        raise ArtifactRefused(
            f"package manifest digest mismatch: bound {expected_digest}, actual {digest}"
        )
    receipt = load_yaml_mapping(directory / COMPILATION_RECEIPT_REL, "compilation receipt")
    receipt_binding = verify_compiler_receipt(receipt, digest)
    product_ref = text_field(manifest, "product_ref")
    if receipt.get("exact_subject_ref") != product_ref:
        raise ArtifactRefused("compilation receipt: exact_subject_ref is not the package product")
    raw_emission = manifest.get("emission")
    if not isinstance(raw_emission, Mapping):
        raise ArtifactRefused("package manifest: emission is not a mapping")
    emission = cast(Mapping[str, Any], raw_emission)
    entries = _entries(emission.get("artifacts"), "emission.artifacts", "digest")
    expected: dict[str, str | None] = {e["path"]: e["sha256"] for e in entries}
    if not entries or len(expected) != len(entries):
        raise ArtifactRefused("package manifest: emission.artifacts is empty or repeats a path")
    expected[MANIFEST_REL] = None
    expected[COMPILATION_RECEIPT_REL] = None
    return OpenedPackage(
        manifest=manifest,
        manifest_digest=digest,
        emission=emission,
        receipt=receipt,
        receipt_binding=receipt_binding,
        product_ref=product_ref,
        files=_check_exact(directory, expected),
    )


def load_package(directory: Path, expected_digest: str) -> PackageArtifact:
    """Verify a compiled Python package tree against the digest that binds its manifest."""
    opened = open_package(directory, expected_digest)
    manifest, emission, files = opened.manifest, opened.emission, opened.files
    import_package = text_field(emission, "import_package")
    layout = cast(Mapping[str, Any], emission.get("package_layout") or {})
    import_root = _contained(text_field(layout, "package_dir", ""), "package_layout.package_dir")
    prefix = f"{import_root}/"
    modules = [
        {"path": f["path"].removeprefix(prefix), "sha256": f["sha256"]}
        for f in files
        if f["path"].startswith(prefix)
    ]
    if f"{import_package}/__init__.py" not in {m["path"] for m in modules}:
        raise ArtifactRefused(f"package manifest: {import_package} has no __init__.py")
    fields = ("installable_artifact", "fields")
    ports = {
        text_field(port, "port_ref")
        for behavior in record_list(emission, "generated_behavior")
        for port in record_list(behavior, "ports")
    }
    return PackageArtifact(
        manifest_schema=PACKAGE_MANIFEST_SCHEMA,
        manifest_digest=opened.manifest_digest,
        compilation_receipt=opened.receipt_binding,
        files=files,
        product_ref=opened.product_ref,
        authority_revision=text_field(manifest, "authority_revision"),
        binding_admission=text_field(manifest, "binding_admission"),
        target_binding=text_field(manifest, "target_binding"),
        distribution=text_field(emission, *fields, "package_identity", "value"),
        version=text_field(emission, *fields, "version_declaration", "value"),
        import_package=import_package,
        import_root=import_root,
        modules=modules,
        surfaces=_package_surfaces(emission),
        ports=tuple(sorted(ports)),
        consumed_packages=tuple(record_list(manifest, "consumed_packages")),
    )


def python_path(artifact: NodeArtifact, root: Path) -> str:
    """PYTHONPATH for a copy of the node tree at ``root``."""
    return os.pathsep.join(str((root / p).resolve()) for p in artifact.python_paths)
