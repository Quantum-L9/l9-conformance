"""l9-conformance composition guard: which files were really imported during one case.

Laid beside the suite of every ``l9.conformance-closure/v3`` case as ``conftest.py`` (ADR-003).
At the end of the session it writes, for every imported module that is part of a bound package
or that the case brought in from outside the standard library, the file it came from and that
file's sha256. It judges nothing: the runner compares the record with the bytes it bound.

When the subject carries generated adapters to packages it consumes, it also records which of their
operations ran (ADR-006): started, raised, and for each call that came back the outcome it named and
whether that same call reached the consumed package. The product writes none of it.
"""

from __future__ import annotations

import _thread
import ast
import hashlib
import json
import os
import sys
import sysconfig
from pathlib import Path
from types import CodeType, FunctionType
from typing import Any

IMPORTS_ENV = "L9_CONFORMANCE_IMPORTS"
PACKAGES_ENV = "L9_CONFORMANCE_PACKAGES"
ADAPTERS_ENV = "L9_CONFORMANCE_ADAPTERS"
PORT_CALLS_ENV = "L9_CONFORMANCE_PORT_CALLS"

_BEFORE = {name.partition(".")[0] for name in sys.modules}
_SUITE = Path(__file__).resolve().parent
_STDLIB = [Path(sysconfig.get_path(k)).resolve() for k in ("stdlib", "platstdlib")]
_SITE = {"site-packages", "dist-packages"}


def _is_stdlib(path: Path) -> bool:
    return any(
        path.is_relative_to(root) and not _SITE & set(path.relative_to(root).parts)
        for root in _STDLIB
    )


def _named_imports(bound: set[str]) -> set[str]:
    """Top-level names the bound modules' own source imports. The test tool's modules are
    loaded before any case; one that a bound module imports is still a dependency of it."""
    names: set[str] = set()
    for name, module in list(sys.modules.items()):
        origin = getattr(module, "__file__", None)
        if name.partition(".")[0] not in bound or not origin or not origin.endswith(".py"):
            continue
        for node in ast.walk(ast.parse(Path(origin).read_bytes())):
            if isinstance(node, ast.Import):
                names |= {alias.name.partition(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                names.add(node.module.partition(".")[0])
    return names


def imported() -> list[dict[str, object]]:
    bound = set(os.environ[PACKAGES_ENV].split(","))
    named = _named_imports(bound)
    found: list[dict[str, object]] = []
    for name, module in sorted(sys.modules.items()):
        top = name.partition(".")[0]
        origin = getattr(module, "__file__", None)
        if top not in bound:
            # multiprocessing registers the interpreter's own main module a second time.
            if origin is None or module is sys.modules.get("__main__"):
                continue
            if top in _BEFORE and top not in named:
                continue
            path = Path(origin).resolve()
            if path.is_relative_to(_SUITE) or _is_stdlib(path):
                continue
        path = Path(origin).resolve() if origin else None
        readable = path is not None and path.is_file()
        found.append(
            {
                "module": name,
                "file": str(path) if path else None,
                "sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                if path and readable
                else None,
                # Where a namespace package, which has no file, looks for its modules.
                "paths": []
                if path
                else [str(Path(p).resolve()) for p in getattr(module, "__path__", [])],
            }
        )
    return found


# ── calls of generated adapters (ADR-006) ────────────────────────────────────
# While a case runs, nothing here may be heard by it: reading a frame, an ``id``, a function's
# ``__code__`` or a file raises an audit event, and a case may listen for those. So the callbacks
# use only what ``sys.monitoring`` hands them; everything else waits for the end of the session.

TOOL_NAME = "l9-conformance"
_TOOL = 4  # 0, 1, 2 and 5 are reserved for debuggers, coverage, profilers and optimizers


class _Call:
    """One call of an adapter operation that has started."""

    __slots__ = ("callee", "code", "reached_by")

    def __init__(self, code: Any) -> None:
        self.code = code
        self.callee: Any = None  # what the operation called last
        self.reached_by: Any = None  # what it had called when the package's code started


def _bound_adapter(file: str) -> tuple[dict[str, CodeType], dict[str, tuple[str, str]]]:
    """From the adapter's own file: the body of each method, and what each name it imports is."""
    source = Path(file).read_bytes()
    module = compile(source, file, "exec", dont_inherit=True)
    bodies = {
        body.co_name: body
        for owner in module.co_consts
        if isinstance(owner, CodeType)
        for body in owner.co_consts
        if isinstance(body, CodeType)
    }
    names = {
        alias.asname or alias.name: (str(node.module), alias.name)
        for node in ast.parse(source).body
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }
    return bodies, names


class _Watcher:
    def __init__(self, monitoring: Any, adapters: dict[str, dict[str, Any]]) -> None:
        self.monitoring = monitoring
        self.ports: dict[str, str] = {}
        self.operations: dict[str, set[str]] = {}
        self.providers: dict[str, tuple[str, ...]] = {}
        for file, adapter in adapters.items():
            # Python names a file as its import path does, resolved or not.
            package = adapter["package_root"]
            for name in (file, os.path.realpath(file)):
                self.ports[name] = adapter["port_ref"]
                self.operations[name] = set(adapter["operations"])
                self.providers[name] = (package + os.sep, os.path.realpath(package) + os.sep)
        self.roots = tuple(root for roots in self.providers.values() for root in roots)
        self.codes: list[Any] = []  # every body that ran as an operation
        self.running: dict[int, list[_Call]] = {}  # by thread, innermost last
        self.suspended: list[_Call] = []
        self.started: list[_Call] = []
        self.raised: list[_Call] = []
        self.returned: list[tuple[_Call, Any]] = []
        self.trouble: str | None = None
        self.adapters: dict[str, tuple[dict[str, CodeType], dict[str, tuple[str, str]]]] = {}
        events = monitoring.events
        self.callbacks = {
            events.PY_START: self.on_start,
            events.PY_RETURN: self.on_return,
            events.PY_UNWIND: self.on_unwind,
            events.PY_YIELD: self.on_yield,
            events.PY_RESUME: self.on_resume,
            events.PY_THROW: self.on_throw,
        }
        self.events = sum(self.callbacks)
        try:
            monitoring.use_tool_id(_TOOL, TOOL_NAME)
        except ValueError:
            self.trouble = "another tool held the watcher's id before the case began"
            return
        for event, callback in {**self.callbacks, events.CALL: self.on_call}.items():
            monitoring.register_callback(_TOOL, event, callback)
        monitoring.set_events(_TOOL, self.events)

    def is_operation(self, code: Any) -> bool:
        return (
            code.co_name in self.operations.get(code.co_filename, ())
            and code.co_qualname.count(".") == 1
        )

    def on_start(self, code: Any, offset: int) -> Any:
        running = self.running.setdefault(_thread.get_ident(), [])
        if self.is_operation(code):
            if not any(seen is code for seen in self.codes):
                self.codes.append(code)
            call = _Call(code)
            running.append(call)
            self.started.append(call)
            # What the operation itself calls, in this code object only.
            self.monitoring.set_local_events(_TOOL, code, self.monitoring.events.CALL)
            return None
        if not code.co_filename.startswith(self.roots):
            return self.monitoring.DISABLE
        if running and running[-1].reached_by is None:
            call = running[-1]
            if code.co_filename.startswith(self.providers[call.code.co_filename]):
                call.reached_by = call.callee
        return None

    def on_call(self, code: Any, offset: int, callee: Any, first: Any) -> Any:
        running = self.running.get(_thread.get_ident())
        if running and running[-1].code is code:
            running[-1].callee = callee

    def leave(self, code: Any) -> _Call | None:
        running = self.running.get(_thread.get_ident())
        if not running or running[-1].code is not code:
            self.trouble = "an adapter operation ended that was not seen to start"
            return None
        running[-1].callee = None  # keep nothing of the case alive
        return running.pop()

    def on_return(self, code: Any, offset: int, value: Any) -> Any:
        if not self.is_operation(code):
            return self.monitoring.DISABLE
        call = self.leave(code)
        if call is not None:
            outcome: Any = value[0] if type(value) is tuple and value else None  # pyright: ignore[reportUnknownVariableType]
            self.returned.append((call, outcome if type(outcome) is str else None))  # pyright: ignore[reportUnknownArgumentType]
        return None

    def on_unwind(self, code: Any, offset: int, error: BaseException) -> Any:
        if self.is_operation(code):
            call = self.leave(code)
            if call is not None:
                self.raised.append(call)

    def on_yield(self, code: Any, offset: int, value: Any) -> Any:
        if not self.is_operation(code):
            return self.monitoring.DISABLE
        call = self.leave(code)
        if call is not None:
            self.suspended.append(call)
        return None

    def resume(self, code: Any) -> None:
        """Python does not say which of several waiting calls of one operation goes on. Then none
        of them is known to have reached the package."""
        waiting = [call for call in self.suspended if call.code is code]
        if not waiting:
            self.trouble = "an adapter operation went on that was not seen to wait"
            return
        if len(waiting) > 1:
            for call in waiting:
                call.reached_by = _UNCLEAR
        self.suspended.remove(waiting[0])
        self.running.setdefault(_thread.get_ident(), []).append(waiting[0])

    def on_resume(self, code: Any, offset: int) -> Any:
        if not self.is_operation(code):
            return self.monitoring.DISABLE
        self.resume(code)
        return None

    def on_throw(self, code: Any, offset: int, error: BaseException) -> Any:
        if self.is_operation(code):
            self.resume(code)

    # ── after the case ───────────────────────────────────────────────────────

    def disturbed(self) -> str | None:
        """What a case did to the watcher, or None: an undisturbed watcher saw every call."""
        monitoring = self.monitoring
        if self.trouble is not None:
            return self.trouble
        if monitoring.get_tool(_TOOL) != TOOL_NAME:
            return "the watcher's id was released or taken"
        if monitoring.get_events(_TOOL) != self.events:
            return "the watcher's events were changed"
        call_event = monitoring.events.CALL
        if any(not monitoring.get_local_events(_TOOL, c) & call_event for c in self.codes):
            return "the watcher's events were changed in an adapter operation"
        self.adapters = {c.co_filename: _bound_adapter(c.co_filename) for c in self.codes}
        if any(self.adapters[c.co_filename][0].get(c.co_name) != c for c in self.codes):
            return "another body ran under the name of an adapter operation"
        for event, callback in {**self.callbacks, call_event: self.on_call}.items():
            if monitoring.register_callback(_TOOL, event, None) != callback:
                return "a callback of the watcher was replaced"
        return None

    def reached(self, call: _Call) -> bool:
        """The package's code started because the operation itself called the function its file
        imports, not something put in that place."""
        function, file = call.reached_by, call.code.co_filename
        names = self.adapters[file][1]
        imported = [names[name] for name in call.code.co_names if name in names]
        return (
            type(function) is FunctionType
            and any(getattr(sys.modules.get(m), n, None) is function for m, n in imported)
            and function.__code__.co_filename.startswith(self.providers[file])
        )

    def record(self) -> dict[str, Any]:
        disturbed = self.disturbed()
        if disturbed is not None:
            return {"watched": True, "disturbed": disturbed, "operations": []}
        found: dict[tuple[str, str], dict[str, Any]] = {}

        def entry(call: _Call) -> dict[str, Any]:
            port, operation = self.ports[call.code.co_filename], call.code.co_name
            return found.setdefault(
                (port, operation),
                {
                    "port_ref": port,
                    "operation": operation,
                    "started": 0,
                    "raised": 0,
                    "returned": [],
                },
            )

        for call in self.started:
            entry(call)["started"] += 1
        for call in self.raised:
            entry(call)["raised"] += 1
        for call, outcome in self.returned:
            returned = entry(call)["returned"]
            reached = self.reached(call)
            for group in returned:
                if group["outcome"] == outcome and group["reached"] == reached:
                    group["calls"] += 1
                    break
            else:
                returned.append({"outcome": outcome, "reached": reached, "calls": 1})
        return {
            "watched": True,
            "disturbed": None,
            "operations": [found[key] for key in sorted(found)],
        }


_UNCLEAR = object()
_MONITORING: Any = getattr(sys, "monitoring", None)
_ADAPTERS: Any = json.loads(os.environ.get(ADAPTERS_ENV, "null"))
_WATCHER = _Watcher(_MONITORING, _ADAPTERS) if _ADAPTERS and _MONITORING is not None else None


def port_calls() -> dict[str, Any]:
    if _WATCHER is not None:
        return _WATCHER.record()
    return {"watched": False, "python": ".".join(map(str, sys.version_info[:3]))}


def pytest_sessionfinish() -> None:
    # First, because the verdict of the case depends on it and on nothing below.
    with open(os.environ[IMPORTS_ENV], "w", encoding="utf-8") as handle:
        json.dump(imported(), handle, sort_keys=True, indent=1)
    if _ADAPTERS:
        calls = port_calls()
        with open(os.environ[PORT_CALLS_ENV], "w", encoding="utf-8") as handle:
            json.dump(calls, handle, sort_keys=True, indent=1)
