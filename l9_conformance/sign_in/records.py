"""Which records a store needs before a caller signs in, read from what the closure binds.

The store document says under which claim a caller is looked up and which column is the verdict.
The closure binds it by digest and does not hold it, so the caller of the probe gives it. Only the
plain form is read: the caller's row by the claim that names them, and a column of that row as the
verdict. Anything else leaves the proof open. No module of the product is imported.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, cast

import yaml

from l9_conformance import node_artifact
from l9_conformance.service.declared import Declared, constant
from l9_conformance.service.run_probe import Stopped
from l9_conformance.sign_in.declaration import SignIn

STORE: Final = "l9.record-store/v1"
BEHAVIOR: Final = "generated_behavior"
POSTGRESQL: Final = "l9.binding/provider/postgresql@1"
EXAMPLES: Final[Mapping[str, Any]] = {
    "string": "probe",
    "int": 1,
    "bool": True,
    "opaque": {},
    "digest": f"sha256:{'0' * 64}",
}

Doc = Mapping[str, Any]


def manifest(declared: Declared) -> Doc:
    path = declared.composition.package_dir / node_artifact.MANIFEST_REL
    return node_artifact.load_yaml_mapping(path, "manifest")


def emission(declared: Declared) -> Doc:
    return cast(Doc, manifest(declared)["emission"])


# ── the stores the manifest lists ────────────────────────────────────────────


@dataclass(frozen=True)
class Realized:
    """One generated store: which document it was written from, and the files that were written."""

    port_ref: str
    provider: str
    document_digest: str
    files: Mapping[str, str]  # path below the import root -> digest the compiler gave it

    def edited(self, declared: Declared) -> tuple[str, ...]:
        """Files of the subject that are not the ones the compiler wrote."""
        held = declared.composition.subject_files
        return tuple(sorted(p for p, digest in self.files.items() if held.get(p) != digest))

    def held(self, declared: Declared) -> list[dict[str, str]]:
        """Its files as the closure binds them."""
        held = declared.composition.subject_files
        return [{"path": p, "sha256": held[p]} for p in sorted(self.files) if p in held]

    def schema(self, declared: Declared) -> str | None:
        """The statements that make its tables, from the constant of the generated module."""
        for path in self.files:
            found = constant(declared.subject_dir / path, "DATABASE_SCHEMA")
            if isinstance(found, tuple):
                return "\n".join(str(line) for line in cast(tuple[Any, ...], found))
        return None


def realized(declared: Declared) -> list[Realized]:
    root = f"{declared.composition.package.import_root}/"
    found = cast(list[Doc], manifest(declared).get("port_realizations") or [])
    return [
        Realized(
            port_ref=str(entry["port_ref"]),
            provider=str(entry.get("provider_binding_ref")),
            document_digest=str(entry["document"]["digest"]),
            files={
                str(f["path"]).removeprefix(root): str(f["digest"])
                for f in cast(list[Doc], entry["files"])
            },
        )
        for entry in found
        if entry["document"]["schema"] == STORE
    ]


def store_of(port: SignIn, declared: Declared) -> Realized:
    found = [r for r in realized(declared) if r.port_ref == port.port_ref]
    if len(found) != 1:
        raise Stopped("records", "the package manifest lists no one store for it", port.port_ref)
    if found[0].provider != POSTGRESQL:
        raise Stopped("records", "the probe starts no server of its provider", found[0].provider)
    return found[0]


# ── the operation, as the behavior contracts state it ────────────────────────


@dataclass(frozen=True)
class Operation:
    contracts: tuple[str, ...]  # digests
    arguments: Mapping[str, Any]  # a value for every parameter, the credential's among them
    returned: tuple[str, ...]  # the outcomes that are an answer


def operation_of(port: SignIn, declared: Declared) -> Operation:
    digests: list[str] = []
    arguments: dict[str, Any] = {}
    returned: dict[str, None] = {}
    for behavior in node_artifact.record_list(emission(declared), BEHAVIOR):
        path = declared.composition.package_dir / str(behavior["behavior_contract_path"])
        document = cast(Doc, yaml.safe_load(path.read_bytes()))
        enums = {e["id"]: e["values"][0] for e in document.get("enums", [])}
        for entry in document.get("ports", []):
            for operation in entry["operations"]:
                if (entry["port_ref"], operation["operation"]) != (port.port_ref, port.operation):
                    continue
                digests.append(str(behavior.get("behavior_contract_digest")))
                for p in operation["parameters"]:
                    arguments[p["name"]] = {**EXAMPLES, **enums}.get(p["sort"])
                for outcome in operation["outcomes"]:
                    if outcome["class"] == "returned":
                        returned[outcome["outcome"]] = None
    if port.credential_parameter not in arguments or port.outcome not in returned:
        raise Stopped("records", "no bound contract states its operation", port.port_ref)
    return Operation(tuple(sorted(set(digests))), arguments, tuple(returned))


# ── the records ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Lookup:
    """What has to be stored for a caller. ``keys`` name the row, and None stands for the caller."""

    table: str
    keys: Mapping[str, Any]
    others: Mapping[str, Any]
    verdict: str | None  # the column that is true while the record is in force

    def statement(self, caller: str, in_force: bool) -> str:
        values = {k: caller if v is None else v for k, v in self.keys.items()} | dict(self.others)
        if self.verdict is not None:
            values[self.verdict] = in_force
        columns = ", ".join(_name(c) for c in values)
        stored = ", ".join(_literal(v) for v in values.values())
        return f"INSERT INTO {self.table} ({columns}) VALUES ({stored});"


def _name(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = value if isinstance(value, str) else json.dumps(value)
    return "'" + text.replace("'", "''") + "'"


def lookups(port: SignIn, document: Doc, operation: Operation) -> tuple[Lookup, ...]:
    """Every row the operation needs, the caller's with its verdict among them."""
    plan = _member(_member(document, "operations"), port.operation)
    if _member(plan, "credential").get("parameter") != port.credential_parameter:
        raise Stopped("records", "its store reads no token from the credential", port.port_ref)
    rows = cast(Mapping[str, Doc | None], _member(plan, "rows"))
    alias, column = _verdict(_member(plan, "fields").get(port.field))
    found = [
        _lookup(name, row or {}, document, operation, port, column if name == alias else None)
        for name, row in rows.items()
        if name == alias or not (row or {}).get("optional")
    ]
    if not any(f.verdict and None in f.keys.values() for f in found):
        raise Stopped("records", "its verdict is no column of the record of a caller", None)
    return tuple(found)


def _member(of: Doc, name: str) -> Doc:
    return cast(Doc, of.get(name) or {})


def _verdict(raw: Any) -> tuple[str | None, str | None]:
    """The row and its column. An expression around them is not read."""
    path = cast(Doc, raw).get("record") if isinstance(raw, Mapping) else None
    if isinstance(path, list) and set(cast(Doc, raw)) == {"record"}:
        names = cast(list[Any], path)
        if len(names) == 2:
            return str(names[0]), str(names[1])
    return None, None


def _lookup(
    alias: str, row: Doc, document: Doc, operation: Operation, port: SignIn, verdict: str | None
) -> Lookup:
    name = str(row.get("of", alias))
    record = cast(Doc, document["records"][name])
    by = cast(Doc, row.get("by") or {k: {"parameter": k} for k in record["key"]})
    if row.get("shared") or "receipt_of" in row:
        raise Stopped("records", "a row of its store is not one of the plain form", alias)
    keys = {
        "scope": _given(document["scope"], operation, port),
        **{str(c): _key(v, operation, port) for c, v in by.items()},
    }
    others: dict[str, Any] = {}
    for column, spec in _member(record, "columns").items():
        if column in keys or column == verdict or spec.get("optional"):
            continue
        if spec["sort"] not in EXAMPLES:
            raise Stopped("records", "a column needs a value the probe does not know", column)
        others[column] = EXAMPLES[spec["sort"]]
    if record.get("counter"):
        others[str(record["counter"])] = 1
    return Lookup(f"{_name(str(document['database_schema']))}.{_name(name)}", keys, others, verdict)


def _key(raw: Any, operation: Operation, port: SignIn) -> Any:
    """None for the caller: the value is the claim that names them."""
    ((kind, value),) = cast(Doc, raw).items() if len(cast(Doc, raw)) == 1 else (("", None),)
    if kind == "claim" and value != port.subject_claim:
        raise Stopped("records", "it looks a caller up under another claim", str(value))
    if kind == "claim":
        return None
    if kind == "const" and value is not None:
        return value
    return _given(value if kind == "parameter" else None, operation, port)


def _given(parameter: Any, operation: Operation, port: SignIn) -> Any:
    value = operation.arguments.get(str(parameter))
    if value is None or parameter == port.credential_parameter:
        raise Stopped("records", "a row of its store is not one of the plain form", None)
    return value
