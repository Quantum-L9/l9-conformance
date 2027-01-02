"""Every way to take one part out of a document, to leave it open, or to say it twice."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

Path = tuple[str | int, ...]


def parts(at: Any, path: Path = ()) -> Iterator[Path]:
    """The place of every member and every entry, the deepest included."""
    entries: list[tuple[str | int, Any]] = []
    if isinstance(at, dict):
        entries = list(at.items())  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    elif isinstance(at, list):
        entries = list(enumerate(at))  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    for key, value in entries:
        yield (*path, key)
        yield from parts(value, (*path, key))


def at(document: Any, path: Path) -> Any:
    for key in path:
        document = document[key]
    return document


def without(document: Any, path: Path) -> Any:
    changed = copy.deepcopy(document)
    del at(changed, path[:-1])[path[-1]]
    return changed


def put(document: Any, path: Path, value: Any) -> Any:
    changed = copy.deepcopy(document)
    at(changed, path[:-1])[path[-1]] = value
    return changed


def twice(document: Any, path: Path) -> Any:
    """The entry of a list a second time, at the end."""
    changed = copy.deepcopy(document)
    entries = at(changed, path[:-1])
    entries.append(copy.deepcopy(entries[path[-1]]))
    return changed
