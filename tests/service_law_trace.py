"""Trace every rule the two service profiles name to the pinned Quantum-L9/.github law.

``scripts/check_catalog.py --law-root`` traces the obligations and the fixtures. This adds the rest:
the cited rules, the list of requirements a profile does not carry (complete, and nothing more),
and the statements the criteria bind. It reads a checkout of the revision the profiles pin:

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
RUNTIME_PROFILE_ID = "l9.fixture-profile/standalone-service-runtime@1"
RUNTIME_PROFILE = "l9_conformance/catalog/fixture-profile-standalone-service-runtime-1.yaml"
RUNTIME_CRITERIA = "l9_conformance/qualifiers/criteria/service-run-service-1.yaml"
# profile id -> (profile, criteria)
PROFILES = {
    PROFILE_ID: (PROFILE, CRITERIA),
    RUNTIME_PROFILE_ID: (RUNTIME_PROFILE, RUNTIME_CRITERIA),
}

Doc = dict[str, Any]


def load(path: Path) -> Doc:
    return cast(Doc, yaml.safe_load(path.read_text(encoding="utf-8")))


def _unassigned_selector(key: str) -> tuple[str, Any]:
    """The law file and selector a key of ``unassigned_requirements`` stands for."""
    if key.startswith("kinds."):
        return "semantics/product_kinds.yaml", key
    if key.startswith("l9.arch-rule/"):
        rule, *names = key.rsplit(".", 2)
        return "semantics/architecture_rules.yaml", ["rules", {"id": rule}, *names]
    archetype, _, name = key.rpartition(".")
    return "semantics/service_archetypes.yaml", ["archetypes", {"id": archetype}, name]


def _listed(law_root: Path, rel: str, selector: Any) -> list[str]:
    """The entries of a list, the keys of a mapping, or the one text at the selector."""
    from check_catalog import _selected  # pyright: ignore[reportPrivateUsage]

    found = _selected(load(law_root / rel), selector)
    if isinstance(found, str):
        return [found]
    return [str(m) for m in cast(list[Any], found)] if isinstance(found, list | dict) else []


def trace(profile: Doc, criteria: Doc, law_root: Path) -> list[str]:
    """Every difference between what the two documents say the law is and the law."""
    failures: list[str] = []
    for cited in profile["obligation_source"]["cited_rules"]:
        members = _listed(law_root, cited["path"], cited["selector"])
        if members.count(cited["member"]) != 1:
            failures.append(f"{cited['member']} is not one entry of {cited['path']}")
    obligations = profile["obligations"]
    carried = {o["law_source"]["member"] for o in obligations}
    archetype = profile["scope"]["archetype_ref"]
    unassigned = profile["kind_requirements_scope"]["unassigned_requirements"]
    required = (
        *("kinds.service.requires", "kinds.service.forbidden"),
        *(f"{archetype}.properties", f"{archetype}.forbidden"),
    )
    for key in dict.fromkeys((*required, *unassigned)):
        law = set(_listed(law_root, *_unassigned_selector(key)))
        named = set(unassigned.get(key, []))
        # What an obligation carries is not listed as not carried, and everything else is.
        if not law or named != law - carried:
            failures.append(f"{key}: the law lists {sorted(law)}, the profile {sorted(named)}")
    for field in ("law_ref", "statement"):
        if [law[field] for law in criteria["laws"]] != [o[field] for o in obligations]:
            failures.append(f"the criteria's {field} is not the profile's")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--law-root", type=Path, required=True)
    law_root = cast(Path, parser.parse_args().law_root)
    sys.path.insert(0, str(ROOT / "scripts"))
    from check_catalog import check

    failures = [f for f in check(ROOT, law_root) if "standalone-service" in f]
    for profile_id, (profile, criteria) in PROFILES.items():
        found = trace(load(ROOT / profile), load(ROOT / criteria), law_root)
        failures += [f"{profile_id}: {f}" for f in found]
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    if not failures:
        for profile_id in PROFILES:
            print(f"PASS: {profile_id} traces to the pinned law")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
