"""l9-conformance ``local-witness/v1`` executor: one bound witness, in this process.

Owned by l9-conformance and laid beside the bound suite by the runner. The suite's index
``l9_witness_index.json`` names a module of the suite and the mapping in it that holds the
witnesses; the case to run is the exact id in ``L9_CONFORMANCE_CASE``. A witness is a callable
without arguments that composes the bound subject with its own reference ports and raises
``AssertionError`` when what it observes is wrong.

Verdicts: ``unresolved`` for a case the index marks unresolved (nothing is imported); ``fail``
when the witness raises ``AssertionError``; ``error`` for anything else that keeps it from
returning, and for a returned value (an un-awaited coroutine, say);
``pass`` only when it returned None. A witness never evidences a runtime provider.
"""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
from typing import Any, cast

INDEX_FILE = "l9_witness_index.json"
CASE_ENV = "L9_CONFORMANCE_CASE"
OUTCOMES_ENV = "L9_CONFORMANCE_OUTCOMES"


def execute(index: dict[str, Any], case_id: str) -> tuple[str, str]:
    """The case's verdict and a one-line detail. Never raises."""
    cases = {str(c["id"]): c for c in cast(list[dict[str, Any]], index["cases"])}
    case = cases.get(case_id)
    if case is None:
        return "error", f"case {case_id!r} is not in the bound witness index"
    if case["disposition"] != "executable":
        return "unresolved", f"case is unresolved: {case.get('blocked_by')}"
    try:
        registry = getattr(importlib.import_module(str(index["module"])), str(index["registry"]))
        witness = registry[case["witness"]]
    except BaseException as exc:
        return "error", f"witness is not available: {type(exc).__name__}: {exc}"
    try:
        returned = witness()
    except AssertionError as exc:
        return "fail", f"the witness does not hold: {exc}"
    except BaseException as exc:
        return "error", f"the witness raised {type(exc).__name__}: {exc}"
    if returned is not None:
        # A coroutine or generator has not run its body, and any other value is unread.
        return "error", f"the witness returned {type(returned).__name__}, not None"
    return "pass", "the witness returned"


def test_case() -> None:
    case_id = os.environ[CASE_ENV]
    index = json.loads((Path(__file__).parent / INDEX_FILE).read_text(encoding="utf-8"))
    verdict, detail = execute(index, case_id)
    with open(os.environ[OUTCOMES_ENV], "w", encoding="utf-8") as handle:
        json.dump({case_id: verdict}, handle, sort_keys=True, indent=1)
    # Explicit raises, never `assert`: python -O must not turn a non-pass into a pass.
    if verdict == "fail":
        raise AssertionError(f"{case_id}: {detail}")
    if verdict != "pass":
        raise RuntimeError(f"{case_id}: {verdict}: {detail}")
