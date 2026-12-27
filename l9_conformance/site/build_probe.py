"""Observe two builds of a closure's compiled website (ADR-004).

    python -m l9_conformance.site.build_probe <closure.json> <package-lock.json> <evidence.json>

The package is verified against the closure first. Each build then starts from a new directory
that holds the package's recorded site files and the given lockfile and nothing else, with a
home of its own. Each installs the dependencies again, without install scripts, because a site
builder keeps its cache beside them. The build itself gets neither the caller's proxy nor its
credentials.

This module observes and judges nothing; :mod:`l9_conformance.qualifiers.site` does the judging. It
prints the evidence file's sha256, which the caller binds the run to. It runs the site's build
and its dependencies, so run it where that code may run. It needs ``node`` and ``npm``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Final

from l9_conformance.digests import sha256_file
from l9_conformance.site.subject import Site, SiteRefused, load_closure, verify

EVIDENCE_SCHEMA: Final = "l9-conformance/site-build-evidence@1"
PRODUCER_ID: Final = "l9-conformance/site-build-probe@1"
OUTPUT_DIR: Final = "dist"
BUILDS: Final = 2
LOCKFILES: Final = ("package-lock.json", "npm-shrinkwrap.json")
TIMEOUT_SECONDS: Final = 600
DETAIL_LIMIT: Final = 400
_BUILD_ENV: Final = ("PATH", "LANG", "LC_ALL")
# What an install needs to reach the package index the caller already uses. No token is passed.
_INSTALL_ENV: Final = (
    *("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy"),
    *("NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "npm_config_registry", "npm_config_cafile"),
)


class _Canonicals(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "link" and "canonical" in (values.get("rel") or "").lower().split():
            self.found.append(values.get("href") or "")


def canonical_urls(html: str) -> list[str]:
    """Every canonical address a page states for itself, in document order."""
    parser = _Canonicals()
    parser.feed(html)
    parser.close()
    return parser.found


def _environment(home: Path, names: Sequence[str]) -> dict[str, str]:
    passed = {k: os.environ[k] for k in names if k in os.environ}
    return {**passed, "HOME": str(home), "CI": "true", "ASTRO_TELEMETRY_DISABLED": "1"}


def _run(command: Sequence[str], cwd: Path, env: Mapping[str, str]) -> tuple[int, str]:
    with subprocess.Popen(
        list(command),
        cwd=cwd,
        env=dict(env),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        start_new_session=True,
    ) as process:
        try:
            out, err = process.communicate(timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            return 124, f"no result after {TIMEOUT_SECONDS} seconds"
    return process.returncode, err or out


def _output_files(output: Path) -> list[dict[str, str]]:
    """Every entry under the build's output. A link is recorded as one and never followed."""
    if not output.is_dir():
        return []
    return [
        {
            "path": p.relative_to(output).as_posix(),
            "sha256": "link" if p.is_symlink() else sha256_file(p),
        }
        for p in sorted(output.rglob("*"))
        if p.is_symlink() or p.is_file()
    ]


def _lay_out(site: Site, lockfile: Path, target: Path) -> None:
    for entry in site.files:
        path = target / entry["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(site.closure.package_dir / entry["path"], path)
    shutil.copyfile(lockfile, target / LOCKFILES[0])


def observe(site: Site, lockfile: Path, npm: str) -> dict[str, Any]:
    builds: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="l9-site-build-") as raw:
        work = Path(raw).resolve()
        for number in range(BUILDS):
            tree, home = work / f"build-{number}", work / f"home-{number}"
            tree.mkdir()
            home.mkdir()
            _lay_out(site, lockfile, tree)
            step = "npm ci"
            code, text = _run(
                [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                tree,
                _environment(home, (*_BUILD_ENV, *_INSTALL_ENV)),
            )
            if code == 0:
                step = "npm run build"
                code, text = _run([npm, "run", "build"], tree, _environment(home, _BUILD_ENV))
            lines = [line for line in text.replace(str(work), "<work>").splitlines() if line]
            detail = "built" if code == 0 else f"{step}: {lines[-1] if lines else 'no output'}"
            output = tree / OUTPUT_DIR
            files = _output_files(output) if code == 0 else []
            builds.append({"exit_code": code, "detail": detail[:DETAIL_LIMIT], "files": files})
            if code != 0:
                break
            if number == 0:
                pages = [
                    {
                        "path": f["path"],
                        "canonical_urls": canonical_urls(
                            (output / f["path"]).read_text(encoding="utf-8", errors="replace")
                        ),
                    }
                    for f in files
                    if f["path"].endswith(".html") and f["sha256"] != "link"
                ]
    return {"builds": builds, "pages": pages}


def _tool(name: str) -> tuple[str, str]:
    path = shutil.which(name)
    if path is None:
        raise SiteRefused(f"{name} is not installed; the site cannot be built here")
    version = subprocess.run([path, "--version"], capture_output=True, text=True, check=False)
    return path, version.stdout.strip() or "unknown"


def probe(closure_path: Path, lockfile: Path) -> dict[str, Any]:
    """The ``l9-conformance/site-build-evidence@1`` document for a website closure."""
    site = verify(load_closure(closure_path))
    if not lockfile.is_file():
        raise SiteRefused(f"lockfile {lockfile} is missing")
    shipped = sorted({f["path"] for f in site.files} & set(LOCKFILES))
    if shipped:
        raise SiteRefused(
            f"the package ships {shipped}; the build would not use the lockfile given"
        )
    _, node = _tool("node")
    npm, npm_version = _tool("npm")
    return {
        "schema": EVIDENCE_SCHEMA,
        "subject": {
            "product_ref": site.closure.product_ref,
            "package_manifest_digest": site.closure.manifest_digest,
        },
        "producer": {"id": PRODUCER_ID, "code_digest": sha256_file(Path(__file__))},
        "toolchain": {
            "node": node,
            "npm": npm_version,
            "platform": sys.platform,
            "lockfile_sha256": sha256_file(lockfile),
        },
        "observation": observe(site, lockfile, npm),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Observe two builds of a website closure.")
    parser.add_argument("closure", type=Path)
    parser.add_argument("lockfile", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args(argv)
    try:
        document = probe(args.closure, args.lockfile)
    except SiteRefused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    args.evidence.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(sha256_file(args.evidence))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
