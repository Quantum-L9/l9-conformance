"""Read law statements from a product fixture IR's ``law_index`` (already digest-verified bytes)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import yaml


def statements(fixture_ir_bytes: bytes) -> dict[str, str]:
    """law_ref -> statement. A malformed or absent index yields no statement (never a default)."""
    try:
        document = yaml.safe_load(fixture_ir_bytes)
    except yaml.YAMLError:
        return {}
    if not isinstance(document, Mapping):
        return {}
    index = cast(Mapping[str, Any], document).get("law_index")
    if not isinstance(index, list):
        return {}
    out: dict[str, str] = {}
    for raw in cast(list[Any], index):
        if not isinstance(raw, Mapping):
            continue
        entry = cast(Mapping[str, Any], raw)
        ref, statement = entry.get("law_ref"), entry.get("statement")
        if isinstance(ref, str) and isinstance(statement, str):
            out[ref] = statement
    return out
