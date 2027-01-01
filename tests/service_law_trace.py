"""Trace every rule the service core profile names to the pinned Quantum-L9/.github law.

``scripts/check_catalog.py --law-root`` traces the obligation and the fixture. This adds the rest:
the cited rules, the list of requirements the profile does not carry (complete, and nothing more),
and the statement the criteria bind. It reads a checkout of the revision the profile pins:

    uv run python tests/service_law_trace.py --law-root <Quantum-L9/.github checkout>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, cast

import yaml

ROOT = Path(__file__).resolve().parents[1]
PROFILE_ID = "l9.fixture-profile/standalone-service-core@1"
PROFILE = "l9_conformance/catalog/fixture-profile-standalone-service-core-1.yaml"
CRITERIA = "l9_conformance/qualifiers/criteria/static-inspection-service-1.yaml"

Doc = dict[str, Any]


def load(path: Path) -> Doc:
    return cast(Doc, yaml.safe_load(path.read_text(encoding="utf-8")))


def _unassigned_selector(key: str) -> tuple[str, Any]:
    """The law file and selector a key of ``unassigned_requirements`` stands for."""
    if key.startswith("kinds."):
        return "semantics/product_kinds.yaml", key
    archetype, _, name = key.rpartition(".")
    return "semantics/service_archetypes.yaml", ["archetypes", {"id": archetype}, name]


def _listed(law_root: Path, rel: str, selector: Any) -> list[str]:
    from check_catalog import _selected  # pyright: ignore[reportPrivateUsage]

    found = _selected(load(law_root / rel), selector)
    return [str(m) for m in cast(list[Any], found)] if isinstance(found, list) else []


def trace(profile: Doc, criteria: Doc, law_root: Path) -> list[str]:
    """Every difference between what the two documents say the law is and the law."""
    failures: list[str] = []
    for cited in profile["obligation_source"]["cited_rules"]:
        members = _listed(law_root, cited["path"], cited["selector"])
        if members.count(cited["member"]) != 1:
            failures.append(f"{cited['member']} is not one entry of {cited['path']}")
    (obligation,) = profile["obligations"]
    source = obligation["law_source"]
    carried = {source["selector"]: {source["member"]}}
    archetype = profile["scope"]["archetype_ref"]
    carried[f"{archetype}.forbidden"] = {source["member"]}
    unassigned = profile["kind_requirements_scope"]["unassigned_requirements"]
    for key in (
        *("kinds.service.requires", "kinds.service.forbidden"),
        *(f"{archetype}.properties", f"{archetype}.forbidden"),
    ):
        law = set(_listed(law_root, *_unassigned_selector(key)))
        named = set(unassigned.get(key, []))
        if not law or law != named | carried.get(key, set()):
            failures.append(f"{key}: the law lists {sorted(law)}, the profile {sorted(named)}")
    (law_entry,) = criteria["laws"]
    for field in ("law_ref", "statement"):
        if law_entry[field] != obligation[field]:
            failures.append(f"the criteria's {field} is not the profile's")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--law-root", type=Path, required=True)
    law_root = cast(Path, parser.parse_args().law_root)
    sys.path.insert(0, str(ROOT / "scripts"))
    from check_catalog import check

    failures = [f for f in check(ROOT, law_root) if "standalone-service" in f]
    failures += trace(load(ROOT / PROFILE), load(ROOT / CRITERIA), law_root)
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    if not failures:
        print(f"PASS: {PROFILE_ID} traces to the pinned law")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
