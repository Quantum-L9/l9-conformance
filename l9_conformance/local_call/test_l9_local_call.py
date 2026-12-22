"""l9-conformance ``local-call/v2`` executor: one fixture case, in-process, in this process.

Owned by l9-conformance and laid beside the bound case table ``l9_local_call_cases.json`` by
the runner; the system under test supplies neither this file nor any expected result. The
case to run is the exact id in ``L9_CONFORMANCE_CASE``. Its verdict is written to
``L9_CONFORMANCE_OUTCOMES`` and the test raises on every verdict other than ``pass``, so the
JUnit report and the outcome record agree or the runner records an error.

Call convention ``single_mapping_argument``: a step calls the ``module:callable`` its surface
is bound to with one argument, a deep copy of the step's request mapping. The result must be
plain JSON data (exact ``dict``/``list``/``str``/``int``/``float``/``bool``/``None``); anything
else, and any raised exception, is ``error``. A negative outcome is therefore a typed result
value the assertions read, never an exception.

Verdicts: ``unresolved`` for a case the table marks unresolved (nothing is called); ``error``
for a call that raises, a result that is not plain data, a setup precondition that does not
hold, an unresolvable ``$from``, or an assertion that evaluates to error; ``fail`` when an
assertion does not hold; ``pass`` only when every step ran and every assertion holds.
"""

from __future__ import annotations

import copy
import importlib
import json
import os
from pathlib import Path
from typing import Any, cast

CASES_FILE = "l9_local_call_cases.json"
CASE_ENV = "L9_CONFORMANCE_CASE"
OUTCOMES_ENV = "L9_CONFORMANCE_OUTCOMES"
SUBJECT_ENV = "L9_NODE_ARTIFACT_DIR"

_MISSING: Any = object()
_PRESENCE = ("is_present", "is_absent", "is_null")
_RELATIONAL = ("equals", "not_equals", "greater_than", "less_than")


class CaseError(Exception):
    """The case could not be executed to a pass or a fail; its verdict is ``error``."""


def _check_plain(value: Any, where: str) -> None:
    """Exact JSON types only: a subclass could redefine equality and forge a pass."""
    if type(value) is dict:
        for key, child in cast(dict[Any, Any], value).items():
            if type(key) is not str:
                raise CaseError(f"{where}: mapping key {key!r} is not a string")
            _check_plain(child, f"{where}.{key}")
    elif type(value) is list:
        for i, child in enumerate(cast(list[Any], value)):
            _check_plain(child, f"{where}.{i}")
    elif type(value) not in (str, int, float, bool, type(None)):
        raise CaseError(f"{where}: {type(value).__name__} is not plain JSON data")


def _is_number(value: Any) -> bool:
    return type(value) in (int, float)


def same(left: Any, right: Any) -> bool:
    """Equality of plain JSON data: a boolean never equals a number; numbers compare by value."""
    if _is_number(left) and _is_number(right):
        return bool(left == right)
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        a, b = cast(dict[str, Any], left), cast(dict[str, Any], right)
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if type(left) is list:
        x, y = cast(list[Any], left), cast(list[Any], right)
        return len(x) == len(y) and all(same(p, q) for p, q in zip(x, y, strict=True))
    return bool(left == right)


def _child(current: Any, part: str) -> Any:
    if type(current) is dict:
        mapping = cast(dict[str, Any], current)
        return mapping.get(part, _MISSING)
    if type(current) is list and part.isdigit():
        items = cast(list[Any], current)
        return items[int(part)] if int(part) < len(items) else _MISSING
    return _MISSING


def resolve(value: Any, path: str) -> Any:
    """The value at a dotted path ("" is the whole value), or the missing sentinel."""
    current = value
    for part in path.split(".") if path else []:
        current = _child(current, part)
        if current is _MISSING:
            return _MISSING
    return current


def _reference(value: Any, name: str) -> dict[str, Any] | None:
    """``{name: {"step": ..., "path": ...}}`` exactly, else None."""
    if type(value) is not dict:
        return None
    mapping = cast(dict[str, Any], value)
    if set(mapping) == {name} and type(mapping[name]) is dict:
        return cast(dict[str, Any], mapping[name])
    return None


def _lookup(ref: dict[str, Any], results: dict[str, Any], what: str) -> Any:
    step, path = ref.get("step"), ref.get("path", "")
    if type(step) is not str or step not in results or type(path) is not str:
        raise CaseError(f"{what} names no earlier step result: {ref!r}")
    found = resolve(results[step], path)
    if found is _MISSING:
        raise CaseError(f"{what} path {path!r} is absent from the result of step {step!r}")
    return found


def substitute(request: Any, results: dict[str, Any]) -> Any:
    """The request with every ``$from`` reference replaced by an earlier step's value."""
    ref = _reference(request, "$from")
    if ref is not None:
        return copy.deepcopy(_lookup(ref, results, "$from"))
    if type(request) is dict:
        return {k: substitute(v, results) for k, v in cast(dict[str, Any], request).items()}
    if type(request) is list:
        return [substitute(v, results) for v in cast(list[Any], request)]
    return request


def _callable(target: str, subject_root: Path) -> Any:
    module_name, _, name = target.partition(":")
    try:
        module = importlib.import_module(module_name)
    except BaseException as exc:
        raise CaseError(f"import of {module_name} raised {type(exc).__name__}: {exc}") from exc
    origin = getattr(module, "__file__", None)
    if type(origin) is not str or not Path(origin).resolve().is_relative_to(subject_root):
        raise CaseError(f"{module_name} was not imported from the bound subject ({origin})")
    function = getattr(module, name, None)
    if not callable(function):
        raise CaseError(f"{target} is not a callable of the bound subject")
    return function


def _run_step(
    step: dict[str, Any],
    surfaces: dict[str, str],
    results: dict[str, Any],
    subject_root: Path,
) -> None:
    step_id = str(step["id"])
    function = _callable(surfaces[str(step["surface"])], subject_root)
    request = substitute(copy.deepcopy(step["request"]), results)
    try:
        result = function(request)
    except BaseException as exc:
        raise CaseError(f"step {step_id} raised {type(exc).__name__}: {exc}") from exc
    _check_plain(result, f"step {step_id} result")
    results[step_id] = result
    for path, literal in cast(dict[str, Any], step.get("precondition") or {}).items():
        found = resolve(result, path)
        if found is _MISSING or not same(found, literal):
            raise CaseError(f"step {step_id} precondition {path!r} does not hold")


def _holds(predicate: str, value: Any, operand: Any) -> bool:
    if predicate == "equals":
        return same(value, operand)
    if predicate == "not_equals":
        return not same(value, operand)
    if predicate in ("greater_than", "less_than"):
        ordered = (_is_number(value) and _is_number(operand)) or (
            type(value) is str and type(operand) is str
        )
        if not ordered:
            raise CaseError(f"{predicate}: {value!r} and {operand!r} are not ordered")
        return bool(value > operand) if predicate == "greater_than" else bool(value < operand)
    if predicate in ("includes", "excludes"):
        if type(value) is list:
            found = any(same(member, operand) for member in cast(list[Any], value))
        elif type(value) in (str, dict) and type(operand) is str:
            found = operand in value
        else:
            raise CaseError(f"{predicate}: {operand!r} cannot be a member of {value!r}")
        return found if predicate == "includes" else not found
    raise CaseError(f"unknown predicate {predicate!r}")


def evaluate(assertion: dict[str, Any], results: dict[str, Any]) -> str:
    """``pass`` | ``fail`` | ``error`` for one assertion over the recorded step results."""
    step, predicate = assertion.get("step"), assertion.get("predicate")
    if type(step) is not str or step not in results or type(predicate) is not str:
        return "error"
    value = resolve(results[step], str(assertion.get("path", "")))
    if predicate in _PRESENCE:
        if predicate == "is_absent":
            return "pass" if value is _MISSING else "fail"
        if predicate == "is_present":
            return "fail" if value is _MISSING else "pass"
        return "pass" if value is None else "fail"
    if value is _MISSING or "operand" not in assertion:
        return "error"
    operand = assertion["operand"]
    try:
        observed = _reference(operand, "$observed")
        if observed is not None:
            if predicate not in _RELATIONAL:
                return "error"
            operand = _lookup(observed, results, "$observed")
        return "pass" if _holds(predicate, value, operand) else "fail"
    except CaseError:
        return "error"


def execute(table: dict[str, Any], case_id: str, subject_root: Path) -> tuple[str, str]:
    """The case's verdict and a one-line detail. Never raises."""
    try:
        cases = {str(c["id"]): c for c in cast(list[dict[str, Any]], table["cases"])}
        if case_id not in cases:
            return "error", f"case {case_id!r} is not in the bound case table"
        case = cases[case_id]
        if case["disposition"] != "executable":
            return "unresolved", f"case is unresolved: {case.get('blocked_by')}"
        surfaces = cast(dict[str, str], table["surfaces"])
        results: dict[str, Any] = {}
        steps = [*cast(list[dict[str, Any]], case["setup"]), *case["calls"]]
        if not case["calls"] or not case["assertions"]:
            return "error", "an executable case needs at least one call and one assertion"
        for step in steps:
            _run_step(step, surfaces, results, subject_root)
        outcomes = {
            str(a["id"]): evaluate(a, results)
            for a in cast(list[dict[str, Any]], case["assertions"])
        }
    except CaseError as exc:
        return "error", str(exc)
    except BaseException as exc:
        return "error", f"executor could not run the case: {type(exc).__name__}: {exc}"
    for verdict in ("error", "fail"):
        named = sorted(k for k, v in outcomes.items() if v == verdict)
        if named:
            return verdict, f"assertions evaluated to {verdict}: {named}"
    return "pass", "every step ran and every assertion holds"


def test_case() -> None:
    case_id = os.environ[CASE_ENV]
    subject_root = Path(os.environ[SUBJECT_ENV]).resolve()
    table = json.loads((Path(__file__).parent / CASES_FILE).read_text(encoding="utf-8"))
    verdict, detail = execute(table, case_id, subject_root)
    with open(os.environ[OUTCOMES_ENV], "w", encoding="utf-8") as handle:
        json.dump({case_id: verdict}, handle, sort_keys=True, indent=1)
    # Explicit raises, never `assert`: python -O must not turn a non-pass into a pass.
    if verdict == "fail":
        raise AssertionError(f"{case_id}: {detail}")
    if verdict != "pass":
        raise RuntimeError(f"{case_id}: {verdict}: {detail}")
