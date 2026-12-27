#!/usr/bin/env python3
"""Derive a ``l9.conformance-closure/v4`` from a compiled website package (ADR-004).

    build_site_closure.py <package tree> <output directory> --archetype-ref <ref> \\
        --source-revision <repo>@<40 hex> [--profile-ref <ref> ...]

The compiler emits the package and leaves binding it for conformance to the consumer (compiler
ADR-0024). This copies the package beside a ``closure.json`` and reads everything else from the
package's own manifest: its product, its authority, and whether its binding is admitted. The
closure names this script as its ``compiler``, and the runner verifies all it states again.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from l9_conformance.composed.authority import ADMITTED, CANDIDATE
from l9_conformance.digests import sha256_canonical
from l9_conformance.node_artifact import (
    MANIFEST_REL,
    ArtifactRefused,
    load_yaml_mapping,
    open_package,
    text_field,
)
from l9_conformance.site.subject import CLOSURE_SCHEMA, KIND

NAME = "l9-conformance/scripts/build_site_closure.py"
VERSION = "1"
DEFAULT_PROFILES = ("l9.fixture-profile/core@3",)


def build(
    package: Path, out: Path, archetype_ref: str, source_revision: str, profiles: tuple[str, ...]
) -> Path:
    """Write ``<out>/closure.json`` and ``<out>/package``; ``out`` must not exist yet."""
    manifest = load_yaml_mapping(package / MANIFEST_REL, "package manifest")
    digest = sha256_canonical(manifest)
    open_package(package, digest)
    out.mkdir(parents=True)
    shutil.copytree(package, out / "package")
    admitted = text_field(manifest, "binding_admission") == ADMITTED
    closure = {
        "schema": CLOSURE_SCHEMA,
        "product_ref": text_field(manifest, "product_ref"),
        "source_revision": source_revision,
        "subject": {"kind": KIND, "archetype_ref": archetype_ref},
        "package": {"dir": "package", "manifest_digest": digest},
        "profile_refs": list(profiles),
        "authority_revision": text_field(manifest, "authority_revision"),
        "authority_status": ADMITTED if admitted else CANDIDATE,
        "compiler": {"name": NAME, "version": VERSION},
    }
    path = out / "closure.json"
    path.write_text(json.dumps(closure, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Derive a website conformance closure.")
    parser.add_argument("package", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--archetype-ref", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--profile-ref", action="append", default=None)
    args = parser.parse_args(argv)
    profiles = tuple(args.profile_ref or DEFAULT_PROFILES)
    try:
        path = build(args.package, args.out, args.archetype_ref, args.source_revision, profiles)
    except (ArtifactRefused, OSError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
