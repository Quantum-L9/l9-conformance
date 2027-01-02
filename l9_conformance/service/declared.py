"""What a bound closure says about its service, read from verified bytes and never from a run."""

from __future__ import annotations

import ast
import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

import yaml
from packaging.utils import canonicalize_version

from l9_conformance import closure, ir_v1, node_artifact
from l9_conformance.composed.composition import Composition, verify
from l9_conformance.digests import sha256_file

LOCK: Final = "uv.lock"
ENTRYPOINT_MODULE: Final = "asgi"
ENTRYPOINT_FACTORY: Final = "build_app"
SERVICE_MODULE: Final = "http_service"
HEALTH: Final = "/health"
READY: Final = "/ready"


class NotAService(ValueError):
    """The closure is not about a service; there is nothing to start."""


@dataclass(frozen=True)
class Surface:
    id: str
    # the request members the behavior's first port call takes, or why they cannot be named
    credential: tuple[tuple[str, ...], ...]
    credential_unknown: str | None


@dataclass(frozen=True)
class Declared:
    composition: Composition
    subject_dir: Path
    subject_manifest_digest: str
    lock_digest: str | None
    locked: frozenset[tuple[str, str]]  # (distribution, version), the lock's own packages
    registries: tuple[tuple[tuple[str, str], str], ...]  # (distribution, version), its registry
    entrypoint: str | None  # module:factory
    required_environment: tuple[str, ...]
    requires_python: str | None
    runtime_identity: str | None
    surfaces: tuple[Surface, ...]
    ports: tuple[tuple[str, str], ...]  # (port_ref, supplied_by)
    cases: Mapping[tuple[str, str], tuple[str, Any]]  # (case, call) -> (surface, request)

    @property
    def product_ref(self) -> str:
        return self.composition.package.product_ref

    @property
    def version(self) -> str:
        return self.composition.package.version

    def files(self) -> dict[str, dict[str, str]]:
        """product_ref -> installed path -> digest: the joined tree and each consumed package."""
        consumed = {
            p.product_ref: {m["path"]: m["sha256"] for m in p.modules}
            for _, p in self.composition.consumed
        }
        return {self.product_ref: dict(self.composition.subject_files), **consumed}

    def registries_of(self, wanted: set[tuple[str, str]]) -> list[str]:
        """Where the lock says that these packages come from, each place once, in its order."""
        return list(dict.fromkeys(r for package, r in self.registries if package in wanted))

    def own_distributions(self) -> set[tuple[str, str]]:
        packages = [self.composition.package, *(p for _, p in self.composition.consumed)]
        return {distribution(p.distribution, p.version) for p in packages}

    def routes(self) -> set[tuple[str, str]]:
        """What the target binding maps: one route for each surface, health and readiness."""
        return {("POST", f"/{s.id}") for s in self.surfaces} | {("GET", HEALTH), ("GET", READY)}


def canonical_name(distribution: str) -> str:
    return re.sub(r"[-_.]+", "-", distribution).lower()


def distribution(name: str, version: str) -> tuple[str, str]:
    """One spelling for what PEP 503 and PEP 440 call equal: 2027.01.01 installs as 2027.1.1."""
    return canonical_name(name), canonicalize_version(version)


def load(closure_path: Path) -> Declared:
    """Verify the closure and everything it binds, and read the declarations."""
    bound = closure.load(closure_path)
    if bound.subject_kind != closure.SUBJECT_SERVICE:
        raise NotAService(f"the closure's subject is a {bound.subject_kind}, not a service")
    artifact = node_artifact.load(
        bound.artifact_dir, bound.artifact_manifest_path, bound.artifact_manifest_digest
    )
    composition = verify(bound, artifact)
    package_dir = composition.package_dir
    emission = cast(
        Mapping[str, Any],
        node_artifact.load_yaml_mapping(package_dir / node_artifact.MANIFEST_REL, "manifest")[
            "emission"
        ],
    )
    behaviors = {
        str(b["surface"]): b for b in node_artifact.record_list(emission, "generated_behavior")
    }
    lock = package_dir / LOCK
    held = lock.is_file()
    document: Mapping[str, Any] = _toml(lock) if held else {}
    source = package_dir / composition.package.import_root / composition.package.import_package
    entry = _module(source / f"{ENTRYPOINT_MODULE}.py")
    ports = {
        str(p["port_ref"]): str(p.get("supplied_by"))
        for b in behaviors.values()
        for p in node_artifact.record_list(b, "ports")
    }
    return Declared(
        composition=composition,
        subject_dir=bound.artifact_dir,
        subject_manifest_digest=bound.artifact_manifest_digest,
        lock_digest=sha256_file(lock) if held else None,
        locked=_locked(document),
        registries=_registries(document),
        entrypoint=(
            f"{composition.package.import_package}.{ENTRYPOINT_MODULE}:{ENTRYPOINT_FACTORY}"
            if entry is not None and _defines(entry, ENTRYPOINT_FACTORY)
            else None
        ),
        required_environment=_names(entry, "REQUIRED_ENVIRONMENT"),
        requires_python=_requires_python(emission),
        runtime_identity=_text(_module(source / f"{SERVICE_MODULE}.py"), "RUNTIME_IDENTITY_REF"),
        surfaces=tuple(
            _surface(surface, behaviors.get(surface), package_dir)
            for surface in sorted(composition.package.surfaces)
        ),
        ports=tuple(sorted(ports.items())),
        cases=_cases(bound),
    )


def _requires_python(emission: Mapping[str, Any]) -> str | None:
    value: Any = emission
    for key in ("installable_artifact", "fields", "python_runtime_constraint", "value"):
        value = cast(Mapping[str, Any], value).get(key) if isinstance(value, Mapping) else None
    return value if isinstance(value, str) and value else None


# ── the lock ─────────────────────────────────────────────────────────────────


def _toml(path: Path) -> Mapping[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}  # the installation step says that it cannot be read


def _packages(document: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    found = document.get("package")
    entries = cast(list[Any], found) if isinstance(found, list) else []
    return [cast(Mapping[str, Any], e) for e in entries if isinstance(e, Mapping)]


def _locked(document: Mapping[str, Any]) -> frozenset[tuple[str, str]]:
    return frozenset(
        distribution(str(p.get("name")), str(p["version"]))
        for p in _packages(document)
        if "version" in p
    )


def _registries(document: Mapping[str, Any]) -> tuple[tuple[tuple[str, str], str], ...]:
    found: list[tuple[tuple[str, str], str]] = []
    for package in _packages(document):
        source = package.get("source")
        if isinstance(source, Mapping) and "registry" in source and "version" in package:
            registry = str(cast(Mapping[str, Any], source)["registry"])
            found.append(
                (distribution(str(package.get("name")), str(package["version"])), registry)
            )
    return tuple(found)


# ── generated modules, read and never imported ───────────────────────────────


def _module(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_bytes())
    except (OSError, SyntaxError, ValueError):
        return None


def _constant(module: ast.Module | None, name: str) -> Any:
    for node in module.body if module else []:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None


def constant(path: Path, name: str) -> Any:
    """The literal a module of the service gives a name, or None."""
    return _constant(_module(path), name)


def _text(module: ast.Module | None, name: str) -> str | None:
    value = _constant(module, name)
    return value if isinstance(value, str) and value else None


def _names(module: ast.Module | None, name: str) -> tuple[str, ...]:
    value = _constant(module, name)
    return tuple(str(v) for v in value) if isinstance(value, tuple) else ()  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]


def _defines(module: ast.Module, name: str) -> bool:
    return any(isinstance(n, ast.FunctionDef) and n.name == name for n in module.body)


# ── the surfaces and their sign-in ───────────────────────────────────────────


def _surface(surface: str, behavior: Mapping[str, Any] | None, package_dir: Path) -> Surface:
    try:
        rel = str((behavior or {})["behavior_contract_path"])
        contract = yaml.safe_load((package_dir / rel).read_bytes())
        inputs = {i["name"]: i for i in contract["inputs"]}
        arguments = contract["steps"][0]["read"]["arguments"]
        taken = [
            inputs[str(cast(Doc, a)["var"]).removeprefix("input.")]
            for a in arguments.values()
            if isinstance(a, dict) and str(cast(Doc, a).get("var")).startswith("input.")
        ]
        paths = tuple(
            tuple(str(p) for p in i["path"])
            for i in taken
            if i["from"] == "request" and i["sort"] == "string"
        )
    except (OSError, yaml.YAMLError, KeyError, IndexError, TypeError, AttributeError):
        return Surface(surface, (), "its behavior contract has no readable first port call")
    if len(paths) != 1 or len(taken) != 1:
        return Surface(
            surface, paths, f"its first port call takes {len(taken)} inputs, not one text"
        )
    return Surface(surface, paths, None)


Doc = dict[str, Any]


def _cases(bound: closure.Closure) -> dict[tuple[str, str], tuple[str, Any]]:
    """The calls of a ``local-call/v2`` suite. A suite of another binding declares no request."""
    path = bound.suite_dir / ir_v1.LOCAL_CALL_CASES_FILE
    if not path.is_file():
        return {}
    document = json.loads(path.read_text(encoding="utf-8"))
    return {
        (str(case["id"]), str(call["id"])): (str(call["surface"]), call["request"])
        for case in document.get("cases", [])
        for call in case.get("calls", [])
    }


def is_complete(request: Any) -> bool:
    """A request that takes nothing from an earlier step of its case."""
    if isinstance(request, Mapping):
        entries = cast(Mapping[str, Any], request)
        return all(not k.startswith("$") and is_complete(v) for k, v in entries.items())
    if isinstance(request, list):
        return all(is_complete(v) for v in cast(list[Any], request))
    return True
