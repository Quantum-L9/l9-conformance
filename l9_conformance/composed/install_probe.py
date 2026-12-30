"""Observe one real installation of a closure's compiled package (ADR-003).

    python -m l9_conformance.composed.install_probe <closure.json> <evidence.json>

Run outside the fixture harness, before a qualifying run. The package and every package it
consumes are verified against the closure, copied, built into wheels and installed into an empty
virtual environment. No index is consulted and nothing is resolved from elsewhere: a dependency
the closure does not bind makes the installation fail, and that failure is what is recorded.

This module observes and judges nothing; :mod:`l9_conformance.qualifiers.installation` does the
judging. It prints the evidence file's sha256, which the caller binds the run to. It imports the
installed packages, so run it where that code may run. It needs ``pip`` and the package's build
backend (``setuptools``) in the interpreter that runs it, and refuses, writing no evidence, where
one is missing: that is the environment's fault and never an observation about the package.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from typing import Any, Final

from l9_conformance import closure, node_artifact
from l9_conformance.composed.composition import (
    Composition,
    CompositionRefused,
    subject_blocks,
    verify,
)
from l9_conformance.digests import sha256_file

PRODUCER_ID: Final = "l9-conformance/install-probe@1"
TIMEOUT_SECONDS: Final = 300
DETAIL_LIMIT: Final = 400
BUILD_TOOLS: Final = ("pip", "setuptools")

# Runs in the new environment, isolated from the caller's paths and variables.
_OBSERVE: Final = """
import hashlib, importlib, json, pathlib, sys, sysconfig
from importlib import metadata
names, surfaces = json.loads(sys.argv[1])
site = pathlib.Path(sysconfig.get_path("purelib"))
def sha(p): return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
def outcome(target):
    module, _, name = target.partition(":")
    try:
        found = getattr(importlib.import_module(module), name)
    except Exception:
        return "import_failed"
    return "callable" if callable(found) else "not_callable"
print(json.dumps({
    "distributions": sorted(({"name": d.metadata["Name"], "version": d.version}
        for d in metadata.distributions()), key=lambda d: d["name"]),
    "files": [[{"path": p.relative_to(site).as_posix(), "sha256": sha(p)} for n in tops
        for p in sorted([site / n, *(site / n).rglob("*")]) if p.is_file()] for tops in names],
    "surfaces": [{"exported_as": s, "outcome": outcome(s)} for s in surfaces],
}))
"""


class ProbeRefused(ValueError):
    """The environment cannot observe an installation. Nothing is written about the package."""


def require_tools(python: str) -> None:
    """Without them the first build fails, and the evidence would blame the package for it."""
    look = (
        "import importlib.util, sys; "
        "print(*(n for n in sys.argv[1:] if importlib.util.find_spec(n) is None))"
    )
    code, out, err = _run([python, "-I", "-c", look, *BUILD_TOOLS], Path.cwd())
    if code != 0:
        raise ProbeRefused(f"{python} does not run: {err.strip()[-DETAIL_LIMIT:] or code}")
    if missing := out.split():
        raise ProbeRefused(
            f"{python} cannot build or install a package: {' and '.join(missing)} not installed "
            "there (python -m venv installs pip, a uv environment needs --seed; setuptools is "
            "installed separately)"
        )


def _run(command: Sequence[str], cwd: Path) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    return proc.returncode, proc.stdout, proc.stderr


def observe(composition: Composition, python: str = sys.executable) -> dict[str, Any]:
    """Build, install and look. A failed step ends the observation with its exit code."""
    blocks = subject_blocks(composition)
    subject = blocks["package"]
    trees = [
        *(
            (c.directory, b)
            for (c, _), b in zip(composition.consumed, blocks["consumed_packages"], strict=True)
        ),
        (composition.package_dir, subject),
    ]
    failed: dict[str, Any] = {"distributions": [], "packages": [], "surfaces": []}
    with tempfile.TemporaryDirectory(prefix="l9-install-probe-") as raw:
        work = Path(raw)

        def failure(step: str, code: int, output: str) -> dict[str, Any]:
            lines = [line for line in output.replace(raw, "<work>").splitlines() if line.strip()]
            detail = f"{step}: {lines[-1] if lines else 'no output'}"[:DETAIL_LIMIT]
            return {"install_exit_code": code, "install_detail": detail, **failed}

        pip = [python, "-I", "-m", "pip", "--disable-pip-version-check", "--no-input"]
        wheels: list[Path] = []
        for i, (tree, block) in enumerate(trees):
            source, out = work / f"source-{i}", work / f"wheel-{i}"
            shutil.copytree(tree, source)
            code, _, err = _run(
                [
                    *(*pip, "wheel", "--no-index", "--no-deps", "--no-build-isolation"),
                    *("--no-cache-dir", "--wheel-dir", str(out), str(source)),
                ],
                work,
            )
            built = sorted(out.glob("*.whl")) if out.is_dir() else []
            if code != 0 or len(built) != 1:
                return failure(f"build {block['product_ref']}", code or 1, err)
            wheels.append(built[0])
        target = work / "environment"
        code, _, err = _run([python, "-I", "-m", "venv", "--without-pip", str(target)], work)
        if code != 0:
            return failure("create environment", code, err)
        wheelhouse = [arg for w in wheels for arg in ("--find-links", str(w.parent))]
        code, _, err = _run(
            [
                *(*pip, "--python", str(target), "install", "--no-index", *wheelhouse),
                *("--no-cache-dir", "--no-compile", str(wheels[-1])),
            ],
            work,
        )
        if code != 0:
            return failure(f"install {subject['product_ref']}", code, err)
        interpreter = target / "bin" / "python"
        tops = [sorted({m["path"].partition("/")[0] for m in b["modules"]}) for _, b in trees]
        wanted = [tops, subject["public_surfaces"]]
        code, out_text, err = _run(
            [str(interpreter), "-I", "-B", "-c", _OBSERVE, json.dumps(wanted)], work
        )
        if code != 0:
            return failure("observe", code, err)
        seen = json.loads(out_text.splitlines()[-1])
        return {
            "install_exit_code": 0,
            "install_detail": "installed",
            "distributions": seen["distributions"],
            "packages": [
                {
                    "product_ref": block["product_ref"],
                    "package_manifest_digest": block["manifest_digest"],
                    "wheel_sha256": sha256_file(wheel),
                    "installed_files": files,
                }
                for (_, block), wheel, files in zip(trees, wheels, seen["files"], strict=True)
            ],
            "surfaces": seen["surfaces"],
        }


def _version(distribution: str) -> str:
    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return "absent"


def probe(closure_path: Path) -> dict[str, Any]:
    """The ``l9-conformance/installation-evidence@1`` document for a v3 closure."""
    bound = closure.load(closure_path)
    artifact = node_artifact.load(
        bound.artifact_dir, bound.artifact_manifest_path, bound.artifact_manifest_digest
    )
    composition = verify(bound, artifact)
    require_tools(sys.executable)
    return {
        "schema": "l9-conformance/installation-evidence@1",
        "subject": {
            "product_ref": composition.package.product_ref,
            "package_manifest_digest": composition.package.manifest_digest,
        },
        "producer": {"id": PRODUCER_ID, "code_digest": sha256_file(Path(__file__))},
        "toolchain": {
            "python": ".".join(str(v) for v in sys.version_info[:3]),
            "platform": sys.platform,
            "pip": _version("pip"),
            "setuptools": _version("setuptools"),
        },
        "observation": observe(composition),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Observe one installation of a v3 closure's package."
    )
    parser.add_argument("closure", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args(argv)
    try:
        document = probe(args.closure)
    except (
        closure.ClosureRefused,
        node_artifact.ArtifactRefused,
        CompositionRefused,
        ProbeRefused,
    ) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    args.evidence.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(sha256_file(args.evidence))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
