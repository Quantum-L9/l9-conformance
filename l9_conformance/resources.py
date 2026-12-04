"""Packaged resources: the profile catalog and the receipt schema ship inside the package.

Both are resolved through :mod:`importlib.resources` from the ``l9_conformance`` package
itself, so a checkout and an installed wheel read the same files. A resource that is
absent raises :class:`PackagedResourceMissing` naming it; nothing falls back to a default,
an empty catalog, or a path outside the package.
"""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from typing import Final

PACKAGE: Final = "l9_conformance"
CATALOG_INDEX: Final = "catalog/INDEX.yaml"
RECEIPT_SCHEMA: Final = "schemas/conformance-receipt-1.schema.json"


class PackagedResourceMissing(FileNotFoundError):
    """A resource the package must ship is absent. Never substituted by a default."""


def resource_path(name: str, package: str = PACKAGE) -> Path:
    """The filesystem path of packaged resource ``name`` (``/``-separated, package-relative).

    The package must be installed as files on disk (the runner hashes and copies real
    files); a non-filesystem import such as a zip is refused rather than extracted.
    """
    root = files(package)
    if not isinstance(root, Path):
        raise PackagedResourceMissing(
            f"packaged resource {package}/{name}: {package} is not installed as files on disk"
        )
    path = root.joinpath(*name.split("/"))
    if not path.is_file():
        raise PackagedResourceMissing(f"packaged resource {package}/{name} is missing ({path})")
    return path
