"""Recognition of admitted Quantum-L9/.github authority (ADR-003, compiler blocker SCE-FPR-B09).

A closure states ``authority_status``. ``admitted`` is a claim, and a claim proves nothing: the
runner accepts it only when the exact revision is one of the releases it holds a record of, and
every schema the closure binds has the bytes that release admitted. The record
(``foundation/foundation-releases.yaml``) is data this package ships, pinned by digest here and
written only by ``scripts/pin_foundation_release.py`` from the authority owner's own admission
verdict. Nothing a caller, the compiler or a product supplies can add a release to it.

``candidate_not_admitted`` keeps its meaning whatever the revision: a status is never upgraded.
This module recognizes admission; it admits nothing and grants no authority.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Final, cast

import yaml

from l9_conformance import resource_path
from l9_conformance.digests import sha256_bytes

CATALOG_RESOURCE: Final = "catalog/INDEX.yaml"
RELEASES_RESOURCE: Final = "foundation/foundation-releases.yaml"
RELEASES_SCHEMA: Final = "l9-conformance/foundation-releases@1"
RELEASES_DIGEST: Final = "sha256:e6a15b3565bd38b2e7715cfbf714aeb6c3e86cef40022dfc12f13fdbebe32d65"
CANDIDATE: Final = "candidate_not_admitted"
ADMITTED: Final = "admitted"
# Every status a v2 or v3 closure may state. v1 (node) keeps its own, unchanged.
STATUSES: Final = frozenset({CANDIDATE, ADMITTED})


class AuthorityUnverified(ValueError):
    """An admission claim that the recorded releases do not support."""


@dataclass(frozen=True)
class Archetype:
    product_kind: str
    # None: the admitted catalog states no classes for it (never "requires nothing").
    conformance_classes: tuple[str, ...] | None


@dataclass(frozen=True)
class Release:
    version: str
    repository: str
    revision: str
    decision_digest: str
    hashes_digest: str
    schemas: Mapping[str, str]
    archetypes: Mapping[str, Archetype]
    target_bindings: Mapping[str, str]
    conformance_profiles: Mapping[str, str]

    @property
    def coordinate(self) -> str:
        return f"{self.repository}@{self.revision}"

    def basis(self) -> dict[str, str]:
        """What a receipt records as the ground of ``admitted: true``."""
        return {
            "release": self.version,
            "decision_digest": self.decision_digest,
            "hashes_digest": self.hashes_digest,
        }


def _release(raw: Mapping[str, Any]) -> Release:
    archetypes = {
        str(ref): Archetype(
            product_kind=str(entry["product_kind"]),
            conformance_classes=(
                None
                if entry["conformance_classes"] is None
                else tuple(str(c) for c in entry["conformance_classes"])
            ),
        )
        for ref, entry in cast(Mapping[str, Any], raw["archetypes"]).items()
    }
    return Release(
        version=str(raw["version"]),
        repository=str(raw["repository"]),
        revision=str(raw["revision"]),
        decision_digest=str(raw["decision"]["sha256"]),
        hashes_digest=str(raw["hashes"]["sha256"]),
        schemas=dict(raw["schemas"]),
        archetypes=archetypes,
        target_bindings=dict(raw["target_bindings"]),
        conformance_profiles=dict(raw["conformance_profiles"]),
    )


@cache
def releases() -> Mapping[str, Release]:
    """``<repository>@<revision>`` -> release, from the pinned record; else unverified."""
    data = resource_path(RELEASES_RESOURCE).read_bytes()
    if sha256_bytes(data) != RELEASES_DIGEST:
        raise AuthorityUnverified("the packaged Foundation release record is not the pinned one")
    document = cast(Mapping[str, Any], yaml.safe_load(data))
    if document.get("schema") != RELEASES_SCHEMA:
        raise AuthorityUnverified(f"the Foundation release record is not {RELEASES_SCHEMA}")
    found = [_release(r) for r in cast(list[Mapping[str, Any]], document["releases"])]
    return {r.coordinate: r for r in found}


def release_at(authority_revision: str) -> Release | None:
    """The recorded admitted release at exactly this coordinate, or None."""
    return releases().get(authority_revision)


def recognize(
    status: str, authority_revision: str, schemas: Iterable[tuple[str, str]]
) -> Release | None:
    """The release that proves an ``admitted`` status; None for a candidate status.

    ``schemas`` are the (ref, digest) pairs the closure binds. Any part of an admission claim
    the record does not support raises: an unverifiable claim is refused, never downgraded.
    """
    if status not in STATUSES:
        raise AuthorityUnverified(f"authority_status {status!r} is not interpretable")
    if status == CANDIDATE:
        return None
    release = release_at(authority_revision)
    if release is None:
        raise AuthorityUnverified(
            f"authority_status is {ADMITTED} but {authority_revision} is not a recorded admitted "
            f"release (recorded: {sorted(r.version for r in releases().values())})"
        )
    for ref, digest in schemas:
        if ref not in release.schemas:
            raise AuthorityUnverified(f"schema {ref} is not recorded for {release.version}")
        if release.schemas[ref] != digest:
            raise AuthorityUnverified(
                f"schema {ref} is bound at {digest}; {release.version} admitted "
                f"{release.schemas[ref]}"
            )
    return release


@dataclass(frozen=True)
class CatalogProfile:
    """What the published bytes of a profile require, read from the packaged catalog."""

    conformance_class: str
    scope: Mapping[str, Any]
    laws: tuple[tuple[str, str], ...]  # (law_ref, verification_class), in file order


def scope_mismatch(scope: Any, product_kind: str, archetype_ref: str) -> str | None:
    """Why a profile of ``scope`` does not apply to a subject; None when it does."""
    wanted = {"product_kind": product_kind, "archetype_ref": archetype_ref}
    found = dict(cast(Mapping[str, Any], scope)) if isinstance(scope, Mapping) else scope
    return None if found == wanted else f"its scope is {found}, the subject is {wanted}"


def catalog_index() -> Path:
    return resource_path(CATALOG_RESOURCE)


def catalog_profile(ref: str, digest: str) -> CatalogProfile | None:
    """The packaged profile with exactly these bytes; None when the catalog holds no such."""
    index = catalog_index()
    entries = cast(Mapping[str, Any], yaml.safe_load(index.read_bytes()))["profiles"]
    for entry in cast(list[Mapping[str, Any]], entries):
        if entry["id"] != ref:
            continue
        data = (index.parent.parent / str(entry["path"])).read_bytes()
        if sha256_bytes(data) != digest:
            return None
        document = cast(Mapping[str, Any], yaml.safe_load(data))
        return CatalogProfile(
            conformance_class=str(document.get("conformance_class")),
            scope=cast(Mapping[str, Any], document.get("scope") or {}),
            laws=tuple(
                (str(o["law_ref"]), str(o["verification_class"]))
                for o in cast(list[Mapping[str, Any]], document.get("obligations") or [])
            ),
        )
    return None


def profiles_admitted(
    release: Release, profiles: Iterable[tuple[str, str]], declared_obligations: Iterable[int]
) -> bool:
    """Every bound profile is in the release's ledger at its digest, and together they declare
    at least one obligation. No profile at all is not admitted: it would prove nothing."""
    bound = list(profiles)
    return (
        bool(bound)
        and any(count > 0 for count in declared_obligations)
        and all(release.conformance_profiles.get(ref) == digest for ref, digest in bound)
    )
