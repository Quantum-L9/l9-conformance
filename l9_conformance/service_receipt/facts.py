"""What the bound closure declares, as a receipt states it, and read back from a receipt.

:func:`stated` runs once, over verified bytes. :func:`rebuilt` makes from a receipt body the same
objects the rules of the service run, of the ports and of the sign-in take, so that none of these
rules is written a second time here. No request and no value of the environment is stated: a request
can hold a credential.
"""

from __future__ import annotations

import tempfile
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

import yaml

from l9_conformance import closure, node_artifact
from l9_conformance.composed import ports
from l9_conformance.composed.composition import Composition
from l9_conformance.digests import canonical_json, file_set_digest, sha256_canonical
from l9_conformance.qualifiers.service_run import holds_credential
from l9_conformance.receipt import ReceiptInvalid
from l9_conformance.service.declared import LOCK, Declared, Surface, distribution, is_complete
from l9_conformance.sign_in import declaration, records
from l9_conformance.sign_in.declaration import NotDecidable, SignIn

Doc = Mapping[str, Any]
# About the package, and not files of the service (as the service run joins the tree).
ABOUT: Final = frozenset({node_artifact.MANIFEST_REL, node_artifact.COMPILATION_RECEIPT_REL})
ODD: Final = (LookupError, TypeError, AttributeError, ValueError)


# ── from the closure ─────────────────────────────────────────────────────────


def stated(declared: Declared) -> dict[str, Any]:
    composition = declared.composition
    surfaces = {s.id: s for s in declared.surfaces}
    return {
        "joined_tree": _joined_tree(composition),
        "locked": [{"name": n, "version": v} for n, v in sorted(declared.locked)],
        "entrypoint": declared.entrypoint,
        "required_environment": list(declared.required_environment),
        "runtime_identity": declared.runtime_identity,
        "surfaces": [
            {
                "id": s.id,
                "credential": [list(path) for path in s.credential],
                "credential_unknown": s.credential_unknown,
            }
            for s in declared.surfaces
        ],
        "requests": [
            {
                **{"case": case, "call": call, "surface": surface},
                "complete": is_complete(request),
                "holds_credential": surface in surfaces
                and holds_credential(request, surfaces[surface]),
            }
            for (case, call), (surface, request) in sorted(
                declared.cases.items(), key=lambda entry: entry[0]
            )
        ],
        "supplied_by": [{"port_ref": ref, "supplied_by": by} for ref, by in declared.ports],
        "ports": [_port(p, _contracts(declared, p.port_ref)) for p in composition.ports],
        "used_by_contracts": _used(declared),
        "stores": _stores(declared),
        "sign_in_ports": _sign_in_ports(declared),
    }


def _joined_tree(composition: Composition) -> dict[str, Any]:
    package = composition.package
    held = {f["path"]: f["sha256"] for f in package.files if f["path"] not in ABOUT}
    held |= {f"{package.import_root}/{p}": d for p, d in composition.subject_files.items()}
    files = [{"path": p, "sha256": d} for p, d in sorted(held.items())]
    return {
        "import_root": package.import_root,
        "lock_digest": held.get(LOCK),
        "digest": file_set_digest(files),
        "files": files,
    }


def _port(port: ports.Port, contracts: list[str]) -> dict[str, Any]:
    adapter = port.adapter
    return {
        "port_ref": port.port_ref,
        "behind": port.behind,
        "problem": port.problem,
        "operations": [
            {"operation": name, "class": port.classes[name], "outcomes": sorted(outcomes)}
            for name, outcomes in sorted(port.operations.items())
        ],
        "behavior_contract_digests": contracts,
        "package_adapter": {
            "adapter_ref": adapter.adapter_ref,
            "path": adapter.path,
            "sha256": adapter.sha256,
            "product_ref": adapter.product_ref,
            "package_manifest_digest": adapter.package_manifest_digest,
        }
        if adapter
        else None,
    }


def _contracts(declared: Declared, ref: str) -> list[str]:
    """The behavior contracts of every behavior that uses the port, by digest."""
    behaviors = node_artifact.record_list(records.emission(declared), "generated_behavior")
    return sorted(
        {
            str(b.get("behavior_contract_digest"))
            for b in behaviors
            if ref in {p.get("port_ref") for p in node_artifact.record_list(b, "ports")}
        }
    )


def _used(declared: Declared) -> list[dict[str, str]] | None:
    """Every operation of a port the bound behavior contracts use, whatever the manifest lists. None
    when one of them cannot be read: then nobody knows what the service needs."""
    found: set[tuple[str, str]] = set()
    try:
        behaviors = node_artifact.record_list(records.emission(declared), "generated_behavior")
        for behavior in behaviors:
            path = declared.composition.package_dir / str(behavior["behavior_contract_path"])
            contract = node_artifact.load_yaml_mapping(path, "behavior contract")
            if sha256_canonical(contract) != behavior["behavior_contract_digest"]:
                return None
            for port in cast(list[Doc], contract.get("ports") or []):
                for operation in cast(list[Doc], port["operations"]):
                    found.add((str(port["port_ref"]), str(operation["operation"])))
    except (*ODD, OSError, node_artifact.ArtifactRefused):
        return None
    return [{"port_ref": ref, "operation": name} for ref, name in sorted(found)]


def _stores(declared: Declared) -> list[dict[str, Any]]:
    try:
        found = records.realized(declared)
    except ODD:
        return []  # an entry of another form: nothing says which files are behind its port
    return [
        {
            "port_ref": s.port_ref,
            "provider_binding_ref": s.provider,
            "document_digest": s.document_digest,
            "files": [{"path": p, "sha256": d} for p, d in sorted(s.files.items())],
        }
        for s in found
    ]


def _sign_in_ports(declared: Declared) -> dict[str, Any]:
    """What the manifest says, as it says it: :mod:`declaration` alone reads it."""
    emission = records.emission(declared)
    value: Any = emission.get(declaration.FIELD)
    try:
        canonical_json(value)
    except (TypeError, ValueError):
        value = "<not readable>"
    return {"stated": declaration.FIELD in emission, "value": value}


# ── from a receipt ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Rebuilt:
    declared: Declared
    ports: tuple[ports.Port, ...]
    stores: tuple[records.Realized, ...]
    # by port; or why the manifest names none that can be read
    sign_ins: Mapping[str, SignIn | NotDecidable] | NotDecidable
    contracts: Mapping[str, tuple[str, ...]]  # port -> the contracts that use it, by digest
    work: Path


def block(body: Doc) -> Doc:
    return cast(Doc, body["governing_coordinates"]["service"])


def check(body: Doc) -> None:
    """What the facts of a body determine among each other, and the exact subject with them."""

    def require(holds: bool, problem: str) -> None:
        if not holds:
            raise ReceiptInvalid(f"service facts: {problem}")

    exact, facts = cast(Doc, body["exact_subject_ref"]), block(body)
    tree, package = facts["joined_tree"], exact["package"]
    files = {f["path"]: f["sha256"] for f in tree["files"]}
    root = f"{tree['import_root']}/"
    subject = {f["path"]: f["sha256"] for f in exact["subject"]["files"]}
    require(len(files) == len(tree["files"]), "the joined tree holds a path twice")
    require(
        {p.removeprefix(root): d for p, d in files.items() if p.startswith(root)} == subject,
        "the joined tree does not hold exactly the subject below its import root",
    )
    require(tree["digest"] == file_set_digest(tree["files"]), "the digest is not the joined tree's")
    require(tree["lock_digest"] == files.get(LOCK), "the lock is not the one of the joined tree")
    refs = [p["port_ref"] for p in facts["ports"]]
    require(refs == list(package["ports"]), "the ports are not those of the package")
    supplied = [p["port_ref"] for p in facts["supplied_by"]]
    require(
        len(set(supplied)) == len(supplied) and set(supplied) <= set(refs),
        "a supplier is stated for no port of the package, or twice",
    )
    surfaces = {s["id"]: s for s in facts["surfaces"]}
    require(len(surfaces) == len(facts["surfaces"]), "a surface is stated twice")
    calls = [(r["case"], r["call"]) for r in facts["requests"]]
    require(len(set(calls)) == len(calls), "a request is stated twice")
    for request in facts["requests"]:
        asked = surfaces.get(request["surface"])
        require(
            not request["holds_credential"]
            or (
                asked is not None and not asked["credential_unknown"] and bool(asked["credential"])
            ),
            f"{request['case']}: it holds a credential nothing names",
        )
    modules = {m["path"]: m["sha256"] for m in package["modules"]}
    consumed = {(p["product_ref"], p["manifest_digest"]) for p in exact["consumed_packages"]}
    for port in facts["ports"]:
        adapter = port["package_adapter"]
        require(
            (adapter is not None) == (port["behind"] == ports.CONSUMED_PACKAGE),
            f"{port['port_ref']}: an adapter to a package is stated for another kind of port",
        )
        if adapter:
            require(
                modules.get(adapter["path"]) == adapter["sha256"]
                and (adapter["product_ref"], adapter["package_manifest_digest"]) in consumed,
                f"{port['port_ref']}: its adapter is no module for a consumed package",
            )


@contextmanager
def rebuilt(body: Doc) -> Generator[Rebuilt]:
    """The declarations of a receipt as the rules take them. The directory holds the part of the
    package manifest that :mod:`l9_conformance.sign_in` reads, and nothing of the product."""
    with tempfile.TemporaryDirectory(prefix="l9-service-receipt-") as raw:
        work = Path(raw)
        facts = block(body)
        sign_in_ports = facts["sign_in_ports"]
        emission = {declaration.FIELD: sign_in_ports["value"]} if sign_in_ports["stated"] else {}
        root = facts["joined_tree"]["import_root"]
        manifest = {
            "emission": emission,
            "port_realizations": [
                {
                    "port_ref": s["port_ref"],
                    "provider_binding_ref": s["provider_binding_ref"],
                    "document": {"schema": records.STORE, "digest": s["document_digest"]},
                    "files": [
                        {"path": f"{root}/{f['path']}", "digest": f["sha256"]} for f in s["files"]
                    ],
                }
                for s in facts["stores"]
            ],
        }
        path = work / node_artifact.MANIFEST_REL
        path.parent.mkdir(parents=True)
        path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
        declared = _declared(body, facts, work)
        try:
            named: Mapping[str, SignIn | NotDecidable] | NotDecidable = declaration.read(emission)
        except NotDecidable as exc:
            named = exc
        yield Rebuilt(
            declared,
            tuple(_rebuilt_port(p, named) for p in facts["ports"]),
            tuple(records.realized(declared)),
            named,
            {p["port_ref"]: tuple(p["behavior_contract_digests"]) for p in facts["ports"]},
            work,
        )


def _request(stated_: Doc, surfaces: Mapping[str, Surface]) -> Any:
    """A request of the same shape as the bound one, for what a rule asks of it: whether it is
    complete, and whether it holds a credential. What it says is not stated and not made up."""
    if not stated_["complete"]:
        return {"$not": "stated"}
    made: Any = "<held>"
    if not stated_["holds_credential"] or not surfaces[stated_["surface"]].credential:
        return {}
    for key in reversed(surfaces[stated_["surface"]].credential[0]):
        made = {key: made}
    return made


def _declared(body: Doc, facts: Doc, work: Path) -> Declared:
    exact = cast(Doc, body["exact_subject_ref"])
    subject, tree = exact["subject"], facts["joined_tree"]
    surfaces = {
        s["id"]: Surface(s["id"], tuple(tuple(p) for p in s["credential"]), s["credential_unknown"])
        for s in facts["surfaces"]
    }
    return Declared(
        composition=Composition(
            package=_package(exact["package"], tree["import_root"]),
            package_dir=work,
            uncompiled_files=tuple(subject["uncompiled_files"]),
            consumed=tuple(
                (closure.ConsumedPackage({}, work), _package(p, ""))
                for p in exact["consumed_packages"]
            ),
            subject_packages=tuple(subject["packages"]),
            subject_files={f["path"]: f["sha256"] for f in subject["files"]},
            receipts={},
        ),
        subject_dir=work,
        subject_manifest_digest=subject["manifest_digest"],
        lock_digest=tree["lock_digest"],
        locked=frozenset(distribution(d["name"], d["version"]) for d in facts["locked"]),
        registries=(),
        entrypoint=facts["entrypoint"],
        required_environment=tuple(facts["required_environment"]),
        requires_python=None,
        runtime_identity=facts["runtime_identity"],
        surfaces=tuple(surfaces.values()),
        ports=tuple((p["port_ref"], p["supplied_by"]) for p in facts["supplied_by"]),
        cases={
            (r["case"], r["call"]): (r["surface"], _request(r, surfaces)) for r in facts["requests"]
        },
    )


def _package(block_: Doc, import_root: str) -> node_artifact.PackageArtifact:
    return node_artifact.PackageArtifact(
        manifest_schema=block_["manifest_schema"],
        manifest_digest=block_["manifest_digest"],
        compilation_receipt=block_["compilation_receipt"],
        files=[],
        product_ref=block_["product_ref"],
        authority_revision="",
        binding_admission="",
        target_binding=block_["target_binding"],
        distribution=block_["distribution"]["name"],
        version=block_["distribution"]["version"],
        import_package=block_["import_package"],
        import_root=import_root,
        modules=list(block_["modules"]),
        surfaces={},
        ports=(),
        consumed_packages=(),
    )


def _rebuilt_port(
    stated_: Doc, named: Mapping[str, SignIn | NotDecidable] | NotDecidable
) -> ports.Port:
    adapter = stated_["package_adapter"]
    return ports.Port(
        port_ref=stated_["port_ref"],
        behind=stated_["behind"],
        operations={o["operation"]: frozenset(o["outcomes"]) for o in stated_["operations"]},
        adapter=ports.Adapter(**adapter) if adapter else None,
        problem=stated_["problem"],
        sign_in=None if isinstance(named, NotDecidable) else stated_["port_ref"] in named,
        classes={o["operation"]: o["class"] for o in stated_["operations"]},
    )
