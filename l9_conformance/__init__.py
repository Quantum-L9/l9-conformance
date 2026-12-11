"""l9-conformance: executable conformance runner and conformance receipts.

Owned semantics (Quantum-L9/.github semantics/conformance_model.yaml
``l9_conformance_owns``): fixture identity, fixture admission, profile
resolution, executable conformance, conformance receipts. Nothing in this
package creates global law, admits a subject, or grants authority.

The profile catalog (``catalog/``) and the receipt schema (``schemas/``) ship inside
this package as package data and are resolved from its own directory by
:func:`resource_path`, so a checkout and an installed wheel read the same files and
nothing is read through a repository root. An absent resource raises
:class:`PackagedResourceMissing` naming it; nothing falls back to a default, an empty
catalog, or a path outside the package.
"""

from pathlib import Path
from typing import Final

RUNNER_ID = "l9-conformance/runner"
# The runner is versioned with the package: this is the ``[project] version`` of
# pyproject.toml (the release version authority, .l9/release.json), stamped into every
# receipt's ``producer_identity.version``. A literal, so a receipt never depends on which
# distribution metadata happens to be installed; tests/test_packaging.py fails when it
# and pyproject.toml (or the built wheel's metadata) diverge.
RUNNER_VERSION = "0.3.1"

PACKAGE: Final = "l9_conformance"
PACKAGE_DIR: Final = Path(__file__).resolve().parent
CATALOG_INDEX_RESOURCE: Final = "catalog/INDEX.yaml"
RECEIPT_SCHEMA_RESOURCE: Final = "schemas/conformance-receipt-1.schema.json"


class PackagedResourceMissing(FileNotFoundError):
    """A resource the package must ship is absent. Never substituted by a default."""


def resource_path(name: str) -> Path:
    """The filesystem path of packaged resource ``name`` (``/``-separated, package-relative)."""
    path = PACKAGE_DIR.joinpath(*name.split("/"))
    if not path.is_file():
        raise PackagedResourceMissing(f"packaged resource {PACKAGE}/{name} is missing ({path})")
    return path
