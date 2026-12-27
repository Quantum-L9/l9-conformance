"""l9-conformance composition guard: which files were really imported during one case.

Laid beside the suite of every ``l9.conformance-closure/v3`` case as ``conftest.py`` (ADR-003).
At the end of the session it writes, for every imported module that is part of a bound package
or that the case brought in from outside the standard library, the file it came from and that
file's sha256. It judges nothing: the runner compares the record with the bytes it bound.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import sys
import sysconfig
from pathlib import Path

IMPORTS_ENV = "L9_CONFORMANCE_IMPORTS"
PACKAGES_ENV = "L9_CONFORMANCE_PACKAGES"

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


def pytest_sessionfinish() -> None:
    with open(os.environ[IMPORTS_ENV], "w", encoding="utf-8") as handle:
        json.dump(imported(), handle, sort_keys=True, indent=1)
