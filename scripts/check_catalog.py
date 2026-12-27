#!/usr/bin/env python3
"""Check catalog integrity for every profile and fixture in l9_conformance/catalog/INDEX.yaml.

Always checked (offline):
  * every INDEX digest equals sha256 of the file bytes and the SHA256SUMS line;
  * every SHA256SUMS line is listed in INDEX (no orphan digests);
  * profile id/class/membership in the file match the INDEX entry;
  * profile membership_digests (when present) match the fixture bytes;
  * each fixture's conformance_class equals its profile's class, is listed in
    observable.required_conformance_classes, and is the expected result;
  * every product fixture set the index pins names a profile that defers to the index and
    has exact coordinates, one set per product;
  * for a profile whose ``obligation_source`` pins ``law_files`` (obligations that cite
    Quantum-L9/.github law directly): every obligation has a unique id, a ``law_ref``, a
    known ``verification_class`` and a ``law_source`` naming one of the pinned files.

With ``--law-root <Quantum-L9/.github checkout>`` additionally checked, for fixtures
that pin ``source_law.sha256``: the law file's sha256 matches, and the archetype the
fixture witnesses really requires that conformance class there. For a profile that pins
``law_files``: each file's sha256 matches, and each obligation's ``law_source.member`` is
an entry of the list at ``law_source.selector`` in that file. This is how a fixture or an
obligation is shown to trace to existing law rather than invent it.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import yaml

ROOT = Path(__file__).resolve().parents[1]
# The catalog ships inside the package: <root>/l9_conformance/catalog/INDEX.yaml.
PACKAGE = "l9_conformance"


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _yaml(path: Path) -> Mapping[str, Any]:
    return cast(Mapping[str, Any], yaml.safe_load(path.read_text(encoding="utf-8")))


def _sums(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, rel = line.split(maxsplit=1)
            out[rel.strip()] = "sha256:" + digest
    return out


def _archetype_classes(law_root: Path, rel: str, archetype: str) -> list[str] | None:
    doc = _yaml(law_root / rel)
    for entry in cast(list[Mapping[str, Any]], doc.get("archetypes") or []):
        if entry.get("id") == archetype:
            requires = cast(Mapping[str, Any], entry.get("requires") or {})
            return [str(c) for c in cast(list[Any], requires.get("conformance_classes") or [])]
    return None


def _check_law(fixture: Mapping[str, Any], law_root: Path, failures: list[str]) -> None:
    fid = fixture.get("id")
    source = cast(Mapping[str, Any], fixture.get("source_law") or {})
    pinned = source.get("sha256")
    if not isinstance(pinned, str):
        return
    rel = str(source.get("path"))
    law_file = law_root / rel
    if not law_file.is_file():
        failures.append(f"{fid}: law file {rel} missing under --law-root")
        return
    if _sha(law_file) != pinned:
        failures.append(f"{fid}: law file {rel} sha256 differs from pinned {pinned}")
        return
    observable = cast(Mapping[str, Any], fixture.get("observable") or {})
    archetype = str(observable.get("archetype_id"))
    classes = _archetype_classes(law_root, rel, archetype)
    if classes is None:
        failures.append(f"{fid}: archetype {archetype} not found in {rel}")
        return
    cls = fixture.get("conformance_class")
    if cls not in classes:
        failures.append(f"{fid}: {archetype} does not require class {cls} in {rel}")
    recorded = [str(c) for c in cast(list[Any], observable.get("required_conformance_classes"))]
    if sorted(recorded) != sorted(classes):
        failures.append(f"{fid}: observable classes {recorded} differ from law {classes}")


VERIFICATION_CLASSES = ("fixture_replay", "static_inspection", "external_runtime_evidence")


def _selected(document: Any, selector: Any) -> Any:
    """The value at a selector of a law file, or None when a segment is absent. A selector is a
    dotted path, or a list of keys and ``{id: <id>}`` entries for a file that holds a list."""
    parts = cast(list[Any], selector) if isinstance(selector, list) else str(selector).split(".")
    current = document
    for part in parts:
        if isinstance(part, dict):
            wanted = cast(dict[str, Any], part).get("id")
            entries = cast(list[Any], current) if isinstance(current, list) else []
            found = [e for e in entries if _entry_id(e) == wanted]
            if len(found) != 1:
                return None
            current = found[0]
        elif isinstance(current, Mapping) and part in current:
            current = cast(Mapping[str, Any], current)[str(part)]
        else:
            return None
    return current


def _entry_id(entry: Any) -> Any:
    return cast(Mapping[str, Any], entry).get("id") if isinstance(entry, Mapping) else None


def _check_profile_law(
    pid: str, profile: Mapping[str, Any], law_root: Path | None, failures: list[str]
) -> None:
    """Obligations that cite Quantum-L9/.github law through pinned ``law_files``."""
    source = cast(Mapping[str, Any], profile.get("obligation_source") or {})
    law_files = source.get("law_files")
    if not isinstance(law_files, list):
        return
    pinned = {
        str(f.get("path")): str(f.get("sha256")) for f in cast(list[Mapping[str, Any]], law_files)
    }
    if law_root is not None:
        for rel, digest in sorted(pinned.items()):
            law_file = law_root / rel
            if not law_file.is_file():
                failures.append(f"{pid}: law file {rel} missing under --law-root")
            elif _sha(law_file) != digest:
                failures.append(f"{pid}: law file {rel} sha256 differs from pinned {digest}")
    seen: set[str] = set()
    for ob in cast(list[Mapping[str, Any]], profile.get("obligations") or []):
        oid = str(ob.get("id"))
        if oid in seen:
            failures.append(f"{pid}: obligation id {oid} is duplicated")
        seen.add(oid)
        if not isinstance(ob.get("law_ref"), str) or not ob.get("law_ref"):
            failures.append(f"{pid}: obligation {oid} has no law_ref")
        if ob.get("verification_class") not in VERIFICATION_CLASSES:
            failures.append(f"{pid}: obligation {oid} verification_class is not known")
        law = cast(Mapping[str, Any], ob.get("law_source") or {})
        rel = str(law.get("path"))
        if rel not in pinned:
            failures.append(f"{pid}: obligation {oid} law_source {rel} is not a pinned law file")
            continue
        if (
            law_root is None
            or not (law_root / rel).is_file()
            or _sha(law_root / rel) != pinned[rel]
        ):
            continue
        members = _selected(_yaml(law_root / rel), law.get("selector"))
        member, selector = law.get("member"), law.get("selector")
        if not isinstance(members, list) or member not in cast(list[Any], members):
            failures.append(f"{pid}: obligation {oid}: {member} is not in {rel} {selector}")


FIXTURE_SET_KEYS = (
    *("product_ref", "repository", "revision", "declared_at"),
    *("ref", "path", "digest", "product_status"),
)


def _check_fixture_sets(
    index: Mapping[str, Any], profiles: Mapping[str, Mapping[str, Any]], failures: list[str]
) -> None:
    """Product fixture sets the index pins: a known profile that defers to the index, a whole
    entry with exact coordinates, and one set per product."""
    pinned = cast(Mapping[str, Any], index.get("product_fixture_sets") or {})
    for pid, sets in pinned.items():
        block = cast(Mapping[str, Any], (profiles.get(pid) or {}).get("product_fixture_sets") or {})
        if block.get("pinned_in") != "catalog_index" or "sets" in block:
            failures.append(f"product_fixture_sets: {pid} does not defer to the catalog index")
        seen: set[str] = set()
        for entry in cast(list[Mapping[str, Any]], sets or []):
            product = str(entry.get("product_ref"))
            if set(entry) != set(FIXTURE_SET_KEYS) or not all(entry.values()):
                failures.append(f"{pid}: fixture set of {product} is not {list(FIXTURE_SET_KEYS)}")
            if product in seen:
                failures.append(f"{pid}: {product} has more than one fixture set")
            seen.add(product)
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", str(entry.get("digest"))):
                failures.append(f"{pid}: fixture set of {product} has no sha256 digest")
            if not re.fullmatch(r"[0-9a-f]{40}", str(entry.get("revision"))):
                failures.append(f"{pid}: fixture set of {product} has no exact revision")


def check(root: Path, law_root: Path | None = None) -> list[str]:
    failures: list[str] = []
    # INDEX entry paths are relative to the package directory; SHA256SUMS paths to the root.
    package = root / PACKAGE
    index = _yaml(package / "catalog" / "INDEX.yaml")
    sums = _sums(root)
    listed: set[str] = set()
    profiles: dict[str, Mapping[str, Any]] = {}

    def bound(index_rel: str, digest: str, what: str) -> bool:
        rel = f"{PACKAGE}/{index_rel}"
        listed.add(rel)
        path = package / index_rel
        if not path.is_file():
            failures.append(f"{what}: {rel} missing")
            return False
        actual = _sha(path)
        if actual != digest:
            failures.append(f"{what}: {rel} digest {actual} != INDEX {digest}")
        if sums.get(rel) != digest:
            failures.append(f"{what}: {rel} SHA256SUMS entry {sums.get(rel)} != INDEX {digest}")
        return True

    for entry in cast(list[Mapping[str, Any]], index.get("profiles") or []):
        pid = str(entry["id"])
        if not bound(str(entry["path"]), str(entry["digest"]), pid):
            continue
        profile = _yaml(package / str(entry["path"]))
        profiles[pid] = profile
        if profile.get("id") != pid:
            failures.append(f"{pid}: file id {profile.get('id')} differs")
        if profile.get("conformance_class") != entry.get("conformance_class"):
            failures.append(f"{pid}: class differs between file and INDEX")
        if profile.get("status") != entry.get("status"):
            failures.append(f"{pid}: status differs between file and INDEX")
        _check_profile_law(pid, profile, law_root, failures)
        members = cast(list[Mapping[str, Any]], entry.get("membership") or [])
        file_members = [str(m) for m in cast(list[Any], profile.get("membership") or [])]
        if [str(m["id"]) for m in members] != file_members:
            failures.append(f"{pid}: membership differs between file and INDEX")
        if not members:
            failures.append(f"{pid}: empty membership")
        member_digests = cast(Mapping[str, Any], profile.get("membership_digests") or {})
        for member in members:
            fid, frel, fdig = str(member["id"]), str(member["path"]), str(member["digest"])
            if not bound(frel, fdig, f"{pid} member {fid}"):
                continue
            if member_digests and member_digests.get(fid) != fdig:
                failures.append(f"{pid}: membership_digests[{fid}] != INDEX {fdig}")
            fixture = _yaml(package / frel)
            if fixture.get("id") != fid:
                failures.append(f"{fid}: file id {fixture.get('id')} differs")
            cls = fixture.get("conformance_class")
            if cls != profile.get("conformance_class"):
                failures.append(f"{fid}: class {cls} differs from profile {pid}")
            observable = cast(Mapping[str, Any], fixture.get("observable") or {})
            if cls not in cast(list[Any], observable.get("required_conformance_classes") or []):
                failures.append(f"{fid}: class {cls} not in observable required classes")
            expected = cast(Mapping[str, Any], fixture.get("expected") or {})
            if expected.get("conformance_class_present") != cls:
                failures.append(f"{fid}: expected result is not class {cls}")
            if law_root is not None:
                _check_law(fixture, law_root, failures)
    _check_fixture_sets(index, profiles, failures)
    for rel in sorted(set(sums) - listed):
        failures.append(f"SHA256SUMS lists {rel}, which no INDEX entry binds")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--law-root", type=Path, default=None)
    args = parser.parse_args(argv)
    failures = check(args.root, args.law_root)
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    if failures:
        return 1
    scope = " with law trace" if args.law_root else ""
    print(f"PASS: catalog integrity{scope}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
