"""The composed subject of an ``l9.conformance-closure/v3`` run (ADR-003, SCE-FPR-B19).

Three facts are kept apart, because none of them proves another:

* what the subject is: its compiled package and the packages it was compiled against, verified
  by :mod:`l9_conformance.node_artifact` and compared by :mod:`l9_conformance.closure`;
* what was executed: for every case, the file each bound package was really imported from. A
  case that ran on anything else is an error, whatever it returned;
* whether each consumed package is itself qualified: only its own receipt says so, supplied by
  the caller and verified here. This run never vouches for a package it merely consumed.

The runner resolves nothing: every package is a tree the closure binds.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from l9_conformance import closure, ir_v1, node_artifact, resource_path
from l9_conformance.composed import ports
from l9_conformance.digests import sha256_file
from l9_conformance.qualifiers.runtime_evidence import strict_json
from l9_conformance.receipt import ReceiptInvalid, consumed_receipt_summary, verify_receipt

GUARD_RESOURCE: Final = "local_call/composition_guard.py"
IMPORTS_ENV: Final = "L9_CONFORMANCE_IMPORTS"
PACKAGES_ENV: Final = "L9_CONFORMANCE_PACKAGES"
IMPORTS_FILE: Final = "imports.json"
ADAPTERS_ENV: Final = "L9_CONFORMANCE_ADAPTERS"
PORT_CALLS_ENV: Final = "L9_CONFORMANCE_PORT_CALLS"
PORT_CALLS_FILE: Final = "port-calls.json"


class CompositionRefused(ValueError):
    """The composed subject could not be verified. Nothing executes."""


@dataclass(frozen=True)
class Composition:
    package: node_artifact.PackageArtifact
    package_dir: Path
    uncompiled_files: tuple[str, ...]
    consumed: tuple[tuple[closure.ConsumedPackage, node_artifact.PackageArtifact], ...]
    subject_packages: tuple[str, ...]
    subject_files: Mapping[str, str]
    # product_ref -> what the consumed package's own receipt says about it
    receipts: Mapping[str, Mapping[str, Any]]
    # every port of the package, with what stands behind it (ADR-006)
    ports: tuple[ports.Port, ...] = ()


def verify(
    bound: closure.Closure,
    subject: node_artifact.NodeArtifact,
    receipt_paths: Sequence[Path] = (),
) -> Composition:
    if bound.package is None:
        raise CompositionRefused("the closure binds no compiled package")
    try:
        package = node_artifact.load_package(bound.package.directory, bound.package.manifest_digest)
        providers: list[node_artifact.PackageArtifact] = []
        for consumed in bound.consumed_packages:
            ref = consumed.record["product_ref"]
            try:
                providers.append(
                    node_artifact.load_package(
                        consumed.directory, str(consumed.record["manifest_digest"])
                    )
                )
            except node_artifact.ArtifactRefused as exc:
                raise CompositionRefused(f"consumed package {ref}: {exc}") from exc
        uncompiled = closure.check_package(bound, subject, package)
        closure.check_consumed(bound, package, providers)
    except (node_artifact.ArtifactRefused, closure.ClosureRefused) as exc:
        raise CompositionRefused(str(exc)) from exc
    shadowed = sorted({p.import_package for p in providers} & set(subject.packages))
    if shadowed:
        raise CompositionRefused(
            f"ambiguous composition: the subject source carries its own {shadowed}, which it "
            "consumes as a package"
        )
    return Composition(
        package=package,
        package_dir=bound.package.directory,
        uncompiled_files=uncompiled,
        consumed=tuple(zip(bound.consumed_packages, providers, strict=True)),
        subject_packages=subject.packages,
        subject_files={f["path"]: f["sha256"] for f in subject.files},
        receipts=_receipts(receipt_paths, providers, bound.authority_revision),
        ports=ports.read_ports(package, bound.package.directory, providers),
    )


def _receipts(
    paths: Sequence[Path],
    providers: Iterable[node_artifact.PackageArtifact],
    authority_revision: str,
) -> dict[str, Mapping[str, Any]]:
    """Each supplied receipt must verify and be about exactly one consumed package, at the same
    authority. One that is about anything else refuses rather than being ignored."""
    wanted = {(p.product_ref, p.manifest_digest) for p in providers}
    out: dict[str, Mapping[str, Any]] = {}
    for path in paths:
        try:
            receipt = strict_json(path.read_text(encoding="utf-8"))
            if not isinstance(receipt, dict):
                raise ReceiptInvalid("not a receipt document")
            receipt = cast(Mapping[str, Any], receipt)
            verify_receipt(receipt)
            summary = consumed_receipt_summary(receipt)
        except (OSError, ValueError, ReceiptInvalid) as exc:
            raise CompositionRefused(f"consumed-package receipt {path.name}: {exc}") from exc
        except RecursionError as exc:
            raise CompositionRefused(
                f"consumed-package receipt {path.name}: nested too deeply to be read"
            ) from exc
        key = (str(summary["product_ref"]), str(summary["manifest_digest"]))
        if key not in wanted:
            raise CompositionRefused(
                f"consumed-package receipt {path.name} is about {key[0]} at {key[1]}, which the "
                "subject does not consume"
            )
        if summary["authority_revision"] != authority_revision:
            raise CompositionRefused(
                f"consumed-package receipt {path.name} was issued under "
                f"{summary['authority_revision']}, not {authority_revision}"
            )
        if key[0] in out:
            raise CompositionRefused(f"two receipts are supplied for {key[0]}")
        out[key[0]] = summary
    return out


# ── one case ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LaidOut:
    python_path: tuple[str, ...]
    env: Mapping[str, str]
    imports: Path
    # import package -> (product_ref, import root, path -> sha256)
    packages: Mapping[str, tuple[str, Path, Mapping[str, str]]]
    subject_ref: str
    compiled: frozenset[str]  # the subject files the compiler emitted
    # the ports a generated adapter answers, and where the guard records their calls
    ports: tuple[ports.Port, ...] = ()
    port_calls: Path | None = None


def lay_out(composition: Composition, case_dir: Path, artifact: Path, suite: Path) -> LaidOut:
    """Copy each consumed package and the import guard into the case's own directory."""
    subject_ref = composition.package.product_ref
    packages: dict[str, tuple[str, Path, Mapping[str, str]]] = {
        name: (subject_ref, artifact, composition.subject_files)
        for name in composition.subject_packages
    }
    roots: list[str] = []
    for i, (consumed, provider) in enumerate(composition.consumed):
        tree = case_dir / "consumed" / str(i)
        shutil.copytree(consumed.directory, tree)
        root = tree / provider.import_root
        roots.append(str(root))
        packages[provider.import_package] = (
            provider.product_ref,
            root,
            {m["path"]: m["sha256"] for m in provider.modules},
        )
    shutil.copyfile(resource_path(GUARD_RESOURCE), suite / ir_v1.COMPOSITION_GUARD_FILE)
    imports = case_dir / IMPORTS_FILE
    env = {IMPORTS_ENV: str(imports), PACKAGES_ENV: ",".join(sorted(packages))}
    compiled = frozenset(m["path"] for m in composition.package.modules)
    package_roots = {ref: str(root) for ref, root, _ in packages.values()}
    adapters = {
        str(artifact / port.adapter.path): {
            "port_ref": port.port_ref,
            "operations": sorted(port.operations),
            "package_root": package_roots[port.adapter.product_ref],
        }
        for port in composition.ports
        if port.adapter is not None
    }
    port_calls = case_dir / PORT_CALLS_FILE if adapters else None
    if port_calls is not None:
        env |= {ADAPTERS_ENV: json.dumps(adapters), PORT_CALLS_ENV: str(port_calls)}
    return LaidOut(
        tuple(roots), env, imports, packages, subject_ref, compiled, composition.ports, port_calls
    )


def port_calls(laid: LaidOut) -> ports.PortCalls | None:
    """What the guard saw of the generated adapters in this case, checked. None: none is bound."""
    return None if laid.port_calls is None else ports.read_calls(laid.port_calls, laid.ports)


def judge(laid: LaidOut) -> tuple[str | None, tuple[str, ...]]:
    """(what is wrong or None, the products whose bound compiled bytes were imported)."""
    try:
        record = json.loads(laid.imports.read_text(encoding="utf-8"))
        entries = [
            (str(e["module"]), e["file"], e["sha256"], [Path(str(p)) for p in e["paths"]])
            for e in cast(list[dict[str, Any]], record)
        ]
    except (OSError, ValueError, TypeError, KeyError):
        return "no readable import record", ()
    loaded: set[str] = set()
    for module, file, digest, paths in entries:
        owner = laid.packages.get(module.partition(".")[0])
        if owner is None:
            return f"module {module} was imported from outside every bound package", ()
        product_ref, root, files = owner
        path = Path(str(file)) if file else None
        base = root.resolve()
        if path is None and paths and all(p.is_relative_to(base) for p in paths):
            continue  # a namespace package holds no code; its modules are judged themselves
        if path is None or not path.is_relative_to(base):
            return f"module {module} was not imported from the package that is bound", ()
        relative = path.relative_to(base).as_posix()
        if files.get(relative) != digest:
            return f"module {module} is not the bound bytes", ()
        if product_ref != laid.subject_ref or relative in laid.compiled:
            loaded.add(product_ref)
    if laid.subject_ref not in loaded:
        return "no compiled module of the subject was imported", tuple(sorted(loaded))
    return None, tuple(sorted(loaded))


def join_path(python_path: str, laid: LaidOut) -> str:
    return os.pathsep.join([python_path, *laid.python_path])


# ── receipt blocks ───────────────────────────────────────────────────────────


def _identity(package: node_artifact.PackageArtifact) -> dict[str, Any]:
    return {
        "product_ref": package.product_ref,
        "manifest_schema": package.manifest_schema,
        "manifest_digest": package.manifest_digest,
        "compilation_receipt": dict(package.compilation_receipt),
        "target_binding": package.target_binding,
        "distribution": {"name": package.distribution, "version": package.version},
        "import_package": package.import_package,
        "modules": package.modules,
    }


def subject_blocks(composition: Composition) -> dict[str, Any]:
    package = composition.package
    return {
        "package": {
            **_identity(package),
            "public_surfaces": sorted(
                str(s["exported_as"] or f"{package.import_package}:{s['surface']}")
                for s in package.surfaces.values()
            ),
            "ports": list(package.ports),
        },
        "consumed_packages": [
            {**_identity(provider), "capabilities": consumed.record["capabilities"]}
            for consumed, provider in composition.consumed
        ],
    }


def guard_file() -> dict[str, str]:
    return {
        "path": ir_v1.COMPOSITION_GUARD_FILE,
        "sha256": sha256_file(resource_path(GUARD_RESOURCE)),
    }
