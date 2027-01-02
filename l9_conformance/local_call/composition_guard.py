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
import builtins
import dis
import hashlib
import json
import os
import sys
import sysconfig
import weakref
from pathlib import Path
from types import CodeType, FunctionType, ModuleType
from typing import Any

IMPORTS_ENV = "L9_CONFORMANCE_IMPORTS"
PACKAGES_ENV = "L9_CONFORMANCE_PACKAGES"
ADAPTERS_ENV = "L9_CONFORMANCE_ADAPTERS"
PORT_CALLS_ENV = "L9_CONFORMANCE_PORT_CALLS"

# Every function below takes its built-in functions from here. A case can put its own ones into
# ``builtins``, and this file would call them.
globals()["__builtins__"] = dict(vars(builtins))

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
# Watching must change nothing for the case, and the case must be able to change nothing here:
# * all files are read and all comparisons prepared before the case begins;
# * while it runs, nothing raises an audit event, which a case may listen for. Reading a frame, an
#   ``id``, a function's ``__code__`` or a file would;
# * no object of the case is kept, and no code of it is run: nothing of it is compared with its own
#   ``==``, looked up by attribute, hashed, iterated or printed. Types and identities are asked, and
#   members of built-in types read;
# * what is used of ``sys.monitoring`` and the standard library is taken before the case can
#   patch it, and so are the built-in functions;
# * what a case or its listeners raise at the end stays in here, ``BaseException`` included.

TOOL_NAME = "l9-conformance"
_TOOL = 4  # 0, 1, 2 and 5 are reserved for debuggers, coverage, profilers and optimizers
_MODULES = sys.modules
_items: Any = dict[str, Any].items
_Module: Any = ModuleType
_names_of: Any = _Module.__dict__["__dict__"].__get__
_ident = _thread.get_ident
_dumps = json.dumps
_open = open


# What ``==`` of two code objects compares, by the names Python gives it.
_PARTS = (
    *("co_name", "co_argcount", "co_posonlyargcount", "co_kwonlyargcount", "co_flags"),
    *("co_firstlineno", "co_code", "co_consts", "co_names", "co_varnames", "co_cellvars"),
    *("co_freevars", "co_linetable", "co_exceptiontable"),
)
_PLAIN = (str, bytes, int)  # True and False are one object each
_hex: Any = float.hex
_type_of: Any = type


def _same(one: Any, other: Any) -> bool:
    """Whether two bodies are equal, as ``==`` says, without the ``==`` of anything in them.

    Python lets a body hold text, bytes and constants of a class of the case's own. Here two values
    are equal only when both have the same built-in type. ``other`` is a bound body, so this ends.
    """
    left: list[tuple[Any, Any]] = [(one, other)]
    while left:
        a, b = left.pop()
        kind = _type_of(a)
        if a is b:
            continue
        if kind is not type(b):
            return False
        if kind in _PLAIN:
            if a != b:
                return False
        elif kind is CodeType:
            left += [(getattr(a, part), getattr(b, part)) for part in _PARTS]
        elif kind is tuple:
            if len(a) != len(b):
                return False
            left += zip(a, b, strict=True)
        elif kind is float:
            if _hex(a) != _hex(b):  # 0.0 and -0.0 are two constants
                return False
        elif kind is complex:
            left += [(a.real, b.real), (a.imag, b.imag)]
        elif kind is frozenset:
            if len(a) != len(b) or any(all(not _same(x, y) for y in b) for x in a):
                return False
        else:
            return False
    return True


_UNREADABLE = (OSError, ValueError, SyntaxError, RecursionError)


def _module_source(root: str, name: str) -> tuple[str, bool] | None:
    """(file, whether it is a package) of a module below ``root``."""
    base = os.path.join(root, *name.split("."))
    for file, package in ((os.path.join(base, "__init__.py"), True), (f"{base}.py", False)):
        if os.path.isfile(file):
            return file, package
    return None


def _named(node: ast.stmt) -> list[str]:
    """The names a statement at the top of a module gives."""
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [node.name]
    if isinstance(node, ast.Import | ast.ImportFrom):
        return [a.asname or a.name.partition(".")[0] for a in node.names]
    return [
        n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    ]


def _absolute(node: ast.ImportFrom, module: str, package: bool) -> str:
    if not node.level:
        return node.module or ""
    parts = module.split(".")
    parts = parts[: len(parts) - node.level + package]
    return ".".join([*parts, *([node.module] if node.module else [])])


def _bound_function(root: str, module: str, name: str) -> tuple[str, CodeType] | None:
    try:
        return _defined(root, module, name)
    except _UNREADABLE:
        return None


def _defined(root: str, module: str, name: str) -> tuple[str, CodeType] | None:
    """(the module that defines it, its body) of a function as the package's files have it. None
    when they do not settle it: then no call of it is ever known to reach the package."""
    for _ in range(16):
        found = _module_source(root, module)
        if found is None:
            return None
        file, package = found
        source = Path(file).read_bytes()
        giving = [node for node in ast.parse(source).body if name in _named(node)]
        if len(giving) != 1:
            return None
        node = giving[0]
        if isinstance(node, ast.ImportFrom):
            (alias,) = [a for a in node.names if (a.asname or a.name) == name]
            module, name = _absolute(node, module, package), alias.name
            continue
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) or node.decorator_list:
            return None
        bodies = [
            c
            for c in compile(source, file, "exec", dont_inherit=True).co_consts
            if isinstance(c, CodeType) and c.co_qualname == name
        ]
        return (module, bodies[0]) if len(bodies) == 1 else None
    return None


class _Operation:
    """One operation of a generated adapter, as the files that are bound have it."""

    __slots__ = ("begins", "body", "functions", "key")

    def __init__(self, key: tuple[str, str], body: CodeType | None, adapter: ast.Module, root: str):
        self.key = key  # (port_ref, operation)
        self.body = body
        # A call ends before this place exactly when it never began.
        self.begins = min(
            (i.offset for i in dis.get_instructions(body) if i.opname == "RESUME") if body else (),
            default=0,
        )
        imported = {
            alias.asname or alias.name: _bound_function(root, node.module, alias.name)
            for node in adapter.body
            if isinstance(node, ast.ImportFrom) and node.module and not node.level
            for alias in node.names
        }
        used = body.co_names if body else ()
        # The functions of the package its body names, each with the module that defines it.
        self.functions = [f for name in used if (f := imported.get(name)) is not None]


def _operations(file: str, adapter: dict[str, Any]) -> dict[str, _Operation]:
    source = Path(file).read_bytes()
    tree = ast.parse(source)
    bodies = {
        body.co_name: body
        for owner in compile(source, file, "exec", dont_inherit=True).co_consts
        if isinstance(owner, CodeType)
        for body in owner.co_consts
        if isinstance(body, CodeType) and body.co_qualname.count(".") == 1
    }
    return {
        name: _Operation(
            (adapter["port_ref"], name), bodies.get(name), tree, adapter["package_root"]
        )
        for name in adapter["operations"]
    }


class _Call:
    """One call of an adapter operation that has begun and not ended."""

    __slots__ = ("code", "expected", "operation", "reached", "unclear")

    def __init__(self, operation: _Operation, code: CodeType) -> None:
        self.operation = operation
        self.code = code
        self.expected: list[CodeType] | None = None  # which body may start next
        self.reached = False
        self.unclear = False


class _Watcher:
    def __init__(self, monitoring: Any, adapters: dict[str, dict[str, Any]]) -> None:
        self.operations: dict[str, dict[str, _Operation]] = {}
        self.running: dict[int, list[_Call]] = {}  # by thread, innermost last
        self.suspended: list[_Call] = []
        self.ran: list[weakref.ref[CodeType]] = []
        self.started: list[tuple[str, str]] = []
        self.raised: list[tuple[str, str]] = []
        self.returned: list[tuple[tuple[str, str], str | None, bool]] = []
        self.trouble: str | None = None
        self.disable = monitoring.DISABLE
        self.restart = monitoring.restart_events
        self.get_tool = monitoring.get_tool
        self.free_tool_id = monitoring.free_tool_id
        self.get_events = monitoring.get_events
        self.set_events = monitoring.set_events
        self.get_local_events = monitoring.get_local_events
        self.set_local_events = monitoring.set_local_events
        self.register_callback = monitoring.register_callback
        events = monitoring.events
        self.call_event = events.CALL
        callbacks = {
            events.PY_START: self.on_start,
            events.PY_RETURN: self.on_return,
            events.PY_UNWIND: self.on_unwind,
            events.PY_YIELD: self.on_yield,
            events.PY_RESUME: self.on_resume,
            events.PY_THROW: self.on_throw,
        }
        self.events = sum(callbacks)
        self.callbacks = {**callbacks, events.CALL: self.on_call}
        try:
            monitoring.use_tool_id(_TOOL, TOOL_NAME)
        except ValueError:
            self.disturb("another tool held the watcher's id before the case began")
            return
        for file, adapter in adapters.items():
            try:
                operations = _operations(file, adapter)
            except _UNREADABLE:
                self.disturb("the file of a generated adapter could not be read")
                return
            # Python names a file as its import path does, resolved or not.
            self.operations[file] = self.operations[os.path.realpath(file)] = operations
        for event, callback in self.callbacks.items():
            self.register_callback(_TOOL, event, callback)
        self.set_events(_TOOL, self.events)

    def disturb(self, what: str) -> None:
        self.trouble = self.trouble or what

    def operation(self, code: CodeType) -> _Operation | None:
        """The operation this code stands for by its names. A name of another type than text could
        bring code of its own."""
        file, name, qualname = code.co_filename, code.co_name, code.co_qualname
        if not type(file) is type(name) is type(qualname) is str or file not in self.operations:
            return None
        found = self.operations[file].get(name)
        return found if found is not None and qualname.count(".") == 1 else None

    def on_start(self, code: CodeType, offset: int) -> Any:
        running = self.running.setdefault(_ident(), [])
        if running and running[-1].expected is not None:
            # A function of Python was called, so this is its body and nothing ran before it.
            call = running[-1]
            for body in call.expected or ():
                call.reached = call.reached or _same(code, body)
            call.expected = None
        operation = self.operation(code)
        if operation is None:
            return self.disable
        if not _same(code, operation.body):
            self.disturb("another body ran under the name of an adapter operation")
            return None
        if not any(ref() is code for ref in self.ran):
            self.ran.append(weakref.ref(code))
        running.append(_Call(operation, code))
        self.started.append(operation.key)
        # What the operation itself calls, in this code object only.
        self.set_local_events(_TOOL, code, self.call_event)
        return None

    def on_call(self, code: CodeType, offset: int, callee: Any, first: Any) -> Any:
        """The operation calls something. Only a function that has the globals of the module the
        package defines it in can be the package's; its body is compared when it starts."""
        running = self.running.get(_ident())
        if not running or running[-1].code is not code:
            return
        call = running[-1]
        call.expected = None
        if type(callee) is FunctionType:
            bodies = [
                body
                for module, body in call.operation.functions
                if callee.__globals__ is _globals(module)
            ]
            if bodies:
                call.expected = bodies
                self.restart()  # or the body of a function seen before would start unseen

    def leave(self, code: CodeType) -> _Call | None:
        running = self.running.get(_ident())
        if not running or running[-1].code is not code:
            self.disturb("an adapter operation ended that was not seen to start")
            return None
        return running.pop()

    def on_return(self, code: CodeType, offset: int, value: Any) -> Any:
        if self.operation(code) is None:
            return self.disable
        call = self.leave(code)
        if call is not None:
            outcome: Any = value[0] if type(value) is tuple and value else None  # pyright: ignore[reportUnknownVariableType]
            outcome = outcome if type(outcome) is str else None  # pyright: ignore[reportUnknownArgumentType]
            self.returned.append((call.operation.key, outcome, call.reached and not call.unclear))
        return None

    def on_unwind(self, code: CodeType, offset: int, error: BaseException) -> Any:
        operation = self.operation(code)
        if operation is not None and offset >= operation.begins:
            call = self.leave(code)
            if call is not None:
                self.raised.append(call.operation.key)

    def on_yield(self, code: CodeType, offset: int, value: Any) -> Any:
        if self.operation(code) is None:
            return self.disable
        call = self.leave(code)
        if call is not None:
            self.suspended.append(call)
        return None

    def resume(self, code: CodeType) -> None:
        """Python does not say which of several waiting calls of one operation goes on. Then none
        of them is known to have reached the package."""
        waiting = [call for call in self.suspended if call.code is code]
        if not waiting:
            self.disturb("an adapter operation went on that was not seen to wait")
            return
        if len(waiting) > 1:
            for call in waiting:
                call.unclear = True
        self.suspended.remove(waiting[0])
        self.running.setdefault(_ident(), []).append(waiting[0])

    def on_resume(self, code: CodeType, offset: int) -> Any:
        if self.operation(code) is None:
            return self.disable
        self.resume(code)
        return None

    def on_throw(self, code: CodeType, offset: int, error: BaseException) -> Any:
        operation = self.operation(code)
        if operation is not None and offset >= operation.begins:
            self.resume(code)

    # ── after the case ───────────────────────────────────────────────────────

    def disturbed(self) -> str | None:
        """What a case did to the watcher, or None: an undisturbed watcher saw every call."""
        if self.trouble is not None:
            return self.trouble
        if self.get_tool(_TOOL) is not TOOL_NAME:
            return "the watcher's id was released or taken"
        if self.get_events(_TOOL) != self.events:
            return "the watcher's events were changed"
        codes = [code for ref in self.ran if (code := ref()) is not None]
        if any(not self.get_local_events(_TOOL, code) & self.call_event for code in codes):
            return "the watcher's events were changed in an adapter operation"
        for event, callback in self.callbacks.items():
            if self.register_callback(_TOOL, event, None) is not callback:
                return "a callback of the watcher was replaced"
        self.set_events(_TOOL, 0)
        self.free_tool_id(_TOOL)
        return None

    def record(self) -> dict[str, Any]:
        disturbed = self.disturbed()
        if disturbed is not None:
            return {"watched": True, "disturbed": disturbed, "operations": []}
        found: dict[tuple[str, str], dict[str, Any]] = {}
        for port, operation in self.started:
            entry = found.setdefault(
                (port, operation),
                {
                    "port_ref": port,
                    "operation": operation,
                    "started": 0,
                    "raised": 0,
                    "returned": [],
                },
            )
            entry["started"] += 1
        for key in self.raised:
            found[key]["raised"] += 1
        for key, outcome, reached in self.returned:
            groups = found[key]["returned"]
            for group in groups:
                if group["outcome"] == outcome and group["reached"] == reached:
                    group["calls"] += 1
                    break
            else:
                groups.append({"outcome": outcome, "reached": reached, "calls": 1})
        return {
            "watched": True,
            "disturbed": None,
            "operations": [found[key] for key in sorted(found)],
        }


def _globals(module: str) -> Any:
    """The names of a loaded module, read past whatever its class does with attributes. The modules
    are gone through: looking one up would ask a name of the case's own class whether it is it."""
    for name, loaded in list(_items(_MODULES)):
        if type(name) is str and name == module:
            return _names_of(loaded) if issubclass(type(loaded), ModuleType) else None
    return None


_MONITORING: Any = getattr(sys, "monitoring", None)
_ADAPTERS: Any = json.loads(os.environ.get(ADAPTERS_ENV, "null"))
_PORT_CALLS: str = os.environ.get(PORT_CALLS_ENV, "")
_WATCHER = _Watcher(_MONITORING, _ADAPTERS) if _ADAPTERS and _MONITORING is not None else None
_PYTHON = ".".join(map(str, sys.version_info[:3]))


def port_calls() -> dict[str, Any]:
    return {"watched": False, "python": _PYTHON} if _WATCHER is None else _WATCHER.record()


def pytest_sessionfinish() -> None:
    # First, because the verdict of the case depends on it and on nothing below.
    with open(os.environ[IMPORTS_ENV], "w", encoding="utf-8") as handle:
        json.dump(imported(), handle, sort_keys=True, indent=1)
    if _ADAPTERS:
        # An error here is the guard's, not the case's. It leaves no record, which the runner
        # reports as an error of the port. A listener the case left can raise what it likes, and
        # what ``pytest.fail`` raises is no ``Exception``.
        try:
            calls = _dumps(port_calls(), sort_keys=True, indent=1)
            with _open(_PORT_CALLS, "w", encoding="utf-8") as handle:
                handle.write(calls)
        except BaseException:
            return
