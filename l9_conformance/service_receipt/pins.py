"""Whether the cases of a run are those this repository pins for the product (ADR-008).

The catalog that counts is the one inside this package, and it is read here, when a receipt is made
and whenever it is verified. A caller may run the cases with another catalog. That one is recorded
by its digest, and nothing it says is taken from it. The package's own catalog counts only with the
digest this code names, as the release record does. Otherwise a catalog that was changed in place,
or the one of a copy found first, would let in a product nobody reviewed.

A pin says that somebody let the cases of a product in, in a reviewed change. It does not say who
ran them.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from typing import Any, Final, cast

import yaml

from l9_conformance.composed import authority
from l9_conformance.composed.ports import names_twice
from l9_conformance.digests import sha256_bytes

# Every index this repository published since receipt @6 asks for it, the newest last: add, never
# replace. A receipt made with an earlier one stays readable. Its pins are still compared with the
# newest alone, and the catalog inside this package has to be that one.
PUBLISHED: Final = (
    "sha256:e2529bb68323355ec979dc1abc569038aa5deee23b0b742b03357d480d06fad5",
    "sha256:1e75a6247f6aa54a788a20a0dbd5bd8f3bcf94a6980a6aa1e9748675c52960c2",
)
CHANGED: Final = (
    "the catalog inside the package that reads this is not the newest one this repository "
    "published, so nobody can say who let in what it pins"
)
)

Doc = Mapping[str, Any]


def problems(body: Doc) -> list[str]:
    """Why the cases are not pinned by the published catalog."""
    index = authority.catalog_index().read_bytes()
    reasons = _differences(body, index)
    if sha256_bytes(index) != PUBLISHED[-1]:
        reasons.append(CHANGED)
    return reasons


def _differences(body: Doc, index: bytes) -> list[str]:
    """Why the cases are not the pinned ones, once for all profiles it holds for."""
    coordinates = body["governing_coordinates"]
    product = str(body["exact_subject_ref"]["package"]["product_ref"])
    found: dict[str, list[str]] = {}
    for entry in coordinates["profile_coverage"]:
        if why := _why(index, entry["ref"], product, entry.get("product_fixture_set")):
            found.setdefault(why, []).append(entry["ref"])
    if not coordinates["profile_coverage"]:
        return [f"no profile is bound, so no cases of {product} were pinned"]
    reasons = [f"{why} ({', '.join(refs)})" for why, refs in found.items()]
    if not reasons and coordinates["catalog_index_digest"] not in PUBLISHED:
        reasons.append(
            f"the cases are those the published catalog pins for {product}, and the run took them "
            "from a catalog that was never published"
        )
    return reasons


def _why(index: bytes, profile: str, product: str, used: Doc | None) -> str | None:
    if used is None:
        return f"the run had no pinned cases of {product}"
    pins = _pins(index, profile)
    if pins is None:
        return "the published catalog cannot be read, or gives a name twice, so it pins nothing"
    mine = [p for p in pins if p.get("product_ref") == product]
    if len(mine) > 1:
        return f"the published catalog pins {len(mine)} sets of cases for {product}, and not one"
    if mine:
        same = all(mine[0].get(key) == used[key] for key in ("ref", "digest"))
        return None if same else f"the published catalog pins other cases for {product}"
    for pin in pins:
        other = str(pin.get("product_ref"))
        if _folded(other) == _folded(product):
            return f"the published catalog pins cases for {other!a}, and the product is {product!a}"
    for pin in pins:
        if pin.get("digest") == used["digest"]:
            owner = str(pin.get("product_ref"))
            return f"the published catalog pins these cases for {owner!a}, and not for {product!a}"
    return f"the published catalog pins no cases of {product}"


def _pins(index: bytes, profile: str) -> list[Doc] | None:
    """What the catalog pins under a profile; None when it cannot be read or gives a name twice."""
    try:
        if names_twice(index):
            return None
        sets: Any = yaml.safe_load(index)["product_fixture_sets"].get(profile, [])
    except (yaml.YAMLError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None
    if not isinstance(sets, list):
        return None
    entries = cast(list[Any], sets)
    if not all(isinstance(entry, Mapping) for entry in entries):
        return None
    return cast(list[Doc], entries)


def _folded(name: str) -> str:
    """Names that look alike. Only the words of a reason depend on it, and never the answer."""
    seen = unicodedata.normalize("NFKC", name).casefold()
    return "".join(c for c in seen if not c.isspace() and unicodedata.category(c) != "Cf")
