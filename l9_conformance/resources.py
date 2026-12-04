"""Packaged resources: the profile catalog and the receipt schema ship inside the package.

Both are resolved from the ``l9_conformance`` package's own directory, so a checkout and
an installed wheel read the same files and nothing is read through a repository root.
A resource that is absent raises :class:`PackagedResourceMissing` naming it; nothing falls
back to a default, an empty catalog, or a path outside the package. A package imported
from a non-filesystem location (a zip) has no such files and is refused the same way.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

PACKAGE: Final = "l9_conformance"
PACKAGE_DIR: Final = Path(__file__).resolve().parent
CATALOG_INDEX: Final = "catalog/INDEX.yaml"
RECEIPT_SCHEMA: Final = "schemas/conformance-receipt-1.schema.json"


class PackagedResourceMissing(FileNotFoundError):
    """A resource the package must ship is absent. Never substituted by a default."""


def resource_path(name: str) -> Path:
    """The filesystem path of packaged resource ``name`` (``/``-separated, package-relative)."""
    path = PACKAGE_DIR.joinpath(*name.split("/"))
    if not path.is_file():
        raise PackagedResourceMissing(f"packaged resource {PACKAGE}/{name} is missing ({path})")
    return path
