"""Closure ``l9.conformance-closure/v4`` and the compiled website it binds (ADR-004).

A website has no callable surface, so its closure carries no conformance IR, fixture IR or
suite. It binds the compiled package tree, the profiles it is judged by, and the authority both
were made under. Everything else the run needs is in the package's own artifact manifest.

Before anything is judged this module verifies the tree byte for byte, its compilation receipt,
its product and authority, and what the manifest says each file was read from. Any difference
refuses. Whether the site keeps the law is decided later, by :mod:`l9_conformance.qualifiers.site`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Final, cast

from l9_conformance import node_artifact
from l9_conformance.composed import authority
from l9_conformance.digests import sha256_file
from l9_conformance.node_artifact import record_list, text_field

CLOSURE_SCHEMA: Final = "l9.conformance-closure/v4"
KIND: Final = "website"
EMISSION_SCHEMA: Final = "l9.semantic-compiler.static-site-source/v1"
PENDING: Final = "pending_admission"
EVIDENCE_DIR: Final = "evidence/"
EVIDENCE_FILES: Final = (node_artifact.MANIFEST_REL, node_artifact.COMPILATION_RECEIPT_REL)
_KEYS: Final = frozenset(
    {
        *("schema", "product_ref", "source_revision", "subject", "package", "profile_refs"),
        *("authority_revision", "authority_status", "compiler"),
    }
)


class SiteRefused(ValueError):
    """The website subject could not be verified. Nothing is judged and no receipt is made."""


@dataclass(frozen=True)
class SiteClosure:
    digest: str  # raw bytes of closure.json
    product_ref: str
    source_revision: str
    archetype_ref: str
    package_dir: Path
    manifest_digest: str
    profile_refs: tuple[str, ...]
    authority_revision: str
    authority_status: str
    compiler: Mapping[str, str]
    release: authority.Release | None


@dataclass(frozen=True)
class Site:
    """A verified compiled website. ``files`` are the files of the site itself; the package's
    two evidence files are bound by the manifest digest and the receipt identity."""

    closure: SiteClosure
    compilation_receipt: Mapping[str, str]
    target_binding: str
    binding_admission: str
    files: list[dict[str, str]]
    routes: list[dict[str, str]]
    semantic_inputs: list[dict[str, str]]
    site_contract: Mapping[str, str]
    residuals: Mapping[str, Any]


def _closed(value: Any, keys: frozenset[str], where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SiteRefused(f"{where}: expected mapping")
    mapping = cast(Mapping[str, Any], value)
    if sorted(mapping) != sorted(keys):
        raise SiteRefused(f"{where}: fields are {sorted(mapping)}, not {sorted(keys)}")
    return mapping


def _string(mapping: Mapping[str, Any], key: str, where: str) -> str:
    value = mapping[key]
    if not isinstance(value, str) or not value:
        raise SiteRefused(f"{where}.{key}: expected non-empty string")
    return value


def is_site_closure(path: Path) -> bool:
    """Whether the file states the website closure schema. Anything unreadable does not."""
    try:
        document = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return False
    return isinstance(document, Mapping) and (
        cast(Mapping[str, Any], document).get("schema") == CLOSURE_SCHEMA
    )


def load_closure(path: Path) -> SiteClosure:
    if not path.is_file() or path.is_symlink():
        raise SiteRefused(f"closure: {path} is missing or not a regular file")
    try:
        document = json.loads(path.read_bytes())
    except ValueError as exc:
        raise SiteRefused(f"closure: unparseable JSON: {exc}") from exc
    closure = _closed(document, _KEYS, "closure")
    if closure["schema"] != CLOSURE_SCHEMA:
        raise SiteRefused(f"closure.schema {closure['schema']!r} is not {CLOSURE_SCHEMA}")
    subject = _closed(closure["subject"], frozenset({"kind", "archetype_ref"}), "closure.subject")
    if subject["kind"] != KIND:
        raise SiteRefused(f"closure.subject.kind {subject['kind']!r} is not {KIND}")
    package = _closed(closure["package"], frozenset({"dir", "manifest_digest"}), "closure.package")
    compiler = _closed(closure["compiler"], frozenset({"name", "version"}), "closure.compiler")
    relative = PurePosixPath(_string(package, "dir", "closure.package"))
    directory = path.parent / relative
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or not directory.resolve().is_relative_to(path.parent.resolve())
    ):
        raise SiteRefused(f"closure.package.dir {str(relative)!r} is not inside the closure")
    refs = closure["profile_refs"]
    if (
        not isinstance(refs, list)
        or not all(isinstance(r, str) and r for r in cast(list[Any], refs))
        or len(set(cast(list[str], refs))) != len(cast(list[str], refs))
    ):
        raise SiteRefused("closure.profile_refs: expected a list of distinct profile refs")
    status = _string(closure, "authority_status", "closure")
    revision = _string(closure, "authority_revision", "closure")
    try:
        release = authority.recognize(status, revision, ())
    except authority.AuthorityUnverified as exc:
        raise SiteRefused(f"closure.authority_status: {exc}") from exc
    return SiteClosure(
        digest=sha256_file(path),
        product_ref=_string(closure, "product_ref", "closure"),
        source_revision=_string(closure, "source_revision", "closure"),
        archetype_ref=_string(subject, "archetype_ref", "closure.subject"),
        package_dir=directory,
        manifest_digest=_string(package, "manifest_digest", "closure.package"),
        profile_refs=tuple(cast(list[str], refs)),
        authority_revision=revision,
        authority_status=status,
        compiler={k: _string(compiler, k, "closure.compiler") for k in ("name", "version")},
        release=release,
    )


def check_admission(
    release: authority.Release | None, binding: str, admission: str, archetype_ref: str
) -> None:
    """The binding and archetype are a website's, and the package claims the admission the
    closure does. A binding that is only a candidate never supports an admitted closure."""
    if admission != (authority.ADMITTED if release is not None else PENDING):
        raise SiteRefused(
            f"the package's binding_admission is {admission!r}; the closure's authority_status is "
            f"{authority.CANDIDATE if release is None else authority.ADMITTED}"
        )
    if release is None:
        return
    if release.target_bindings.get(binding) != KIND:
        raise SiteRefused(f"{binding} is not a website binding {release.version} admits")
    archetype = release.archetypes.get(archetype_ref)
    if archetype is None or archetype.product_kind != KIND:
        raise SiteRefused(f"{archetype_ref} is not a website archetype of {release.version}")


def _check_sources(emission: Mapping[str, Any], inputs: list[dict[str, str]]) -> None:
    """Every emitted file names what it was read from, and a copied file is that asset."""
    known = {i["ref"] for i in inputs}
    for artifact in record_list(emission, "artifacts"):
        path = text_field(artifact, "path")
        origin = cast(Mapping[str, Any], artifact.get("read_from") or {})
        role, digest = text_field(origin, "role"), text_field(origin, "digest")
        if role not in ("template", "asset"):
            raise SiteRefused(f"{path} was read from an unknown role {role!r}")
        if role == "asset" and digest != artifact["digest"]:
            raise SiteRefused(f"{path} is not a copy of the asset it names")
        unknown = set(cast(list[str], origin.get("semantic_inputs") or [])) - known
        if unknown:
            raise SiteRefused(f"{path} was read from inputs the site does not bind: {unknown}")


def verify(closure: SiteClosure) -> Site:
    try:
        opened = node_artifact.open_package(closure.package_dir, closure.manifest_digest)
        manifest, emission = opened.manifest, opened.emission
        if opened.product_ref != closure.product_ref:
            raise SiteRefused(f"the package is {opened.product_ref}, not {closure.product_ref}")
        if text_field(manifest, "authority_revision") != closure.authority_revision:
            raise SiteRefused(
                f"the package was compiled at {manifest['authority_revision']}, the closure's "
                f"authority is {closure.authority_revision}"
            )
        if emission.get("schema") != EMISSION_SCHEMA:
            raise SiteRefused(f"the package is not a website: emission is not {EMISSION_SCHEMA}")
        binding = text_field(manifest, "target_binding")
        admission = text_field(manifest, "binding_admission")
        check_admission(closure.release, binding, admission, closure.archetype_ref)
        fields = ("ref", "path", "digest", "revision", "semantic_owner")
        inputs = [
            {f: text_field(i, f) for f in fields} for i in record_list(emission, "semantic_inputs")
        ]
        _check_sources(emission, inputs)
        files = [f for f in opened.files if not f["path"].startswith(EVIDENCE_DIR)]
        if len(opened.files) - len(files) != len(EVIDENCE_FILES):
            raise SiteRefused(f"the package holds files under {EVIDENCE_DIR} that are not evidence")
        routes = [
            {"path": text_field(r, "path"), "output": text_field(r, "output")}
            for r in record_list(emission, "routes")
        ]
        contract = cast(Mapping[str, Any], emission.get("site_realization_contract") or {})
        site_contract = {k: text_field(contract, k) for k in ("ref", "digest")}
        raw = cast(Mapping[str, Any], manifest.get("residual_obligations") or {})
        residuals = {
            "document_digest": text_field(raw, "document_digest"),
            "total": int(raw["total"]),
        }
    except (node_artifact.ArtifactRefused, KeyError, TypeError, ValueError) as exc:
        raise SiteRefused(str(exc)) from exc
    paths = [r["path"] for r in routes]
    emitted = {f["path"] for f in files}
    if not routes or len(set(paths)) != len(paths):
        raise SiteRefused("the site declares no route, or one path twice")
    unmade = sorted(r["output"] for r in routes if r["output"] not in emitted)
    if unmade:
        raise SiteRefused(f"routes name outputs the package does not hold: {unmade}")
    return Site(
        closure=closure,
        compilation_receipt=opened.receipt_binding,
        target_binding=binding,
        binding_admission=admission,
        files=files,
        routes=routes,
        semantic_inputs=inputs,
        site_contract=site_contract,
        residuals=residuals,
    )
