"""The proof of a port, derived from what stands behind it (ADR-006).

Three steps, kept apart:

* :func:`read_ports` says what stands behind each port and which proofs that requires. It reads the
  verified package manifest; the product cannot choose a proof;
* :func:`read_calls` checks the record the composition guard wrote for one case;
* :func:`derive` gives every port and every required proof a status with its reasons.

Only the proof of a port that a consumed package answers exists here. Every other port stays
``unqualified`` and says why. The words are the qualification words and never ``pass``: a port is
not an obligation, and no receipt or gate reads these results yet.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal, cast

import yaml

from l9_conformance.digests import sha256_canonical
from l9_conformance.node_artifact import (
    MANIFEST_REL,
    ArtifactRefused,
    PackageArtifact,
    load_yaml_mapping,
)
from l9_conformance.qualifiers.runtime_evidence import strict_json

Status = Literal["qualified", "failed", "error", "unqualified"]
# What decides first when several proofs or cases disagree, as receipt.aggregate orders verdicts.
_ORDER: Final[tuple[Status, ...]] = ("failed", "error", "unqualified")

# What stands behind a port.
CONSUMED_PACKAGE: Final = "consumed_package"
READ_PROVIDER: Final = "read_provider"
WRITTEN_STORE_OR_EFFECT: Final = "written_store_or_effect"
NOBODY: Final = "nobody"
NOT_STATED: Final = "not_stated"
SIGN_IN: Final = "sign_in"

RECORD_STORE: Final = "l9.record-store/v1"
UNBOUND_PORT: Final = "l9.unbound-port/v1"
GENERATED: Final = "generated"
CLASSES: Final = ("read", "commit", "external")
GENERATED_ADAPTER: Final = "generated_adapter"

SIGN_IN_NOT_NAMED: Final = (
    "the package manifest does not say which port is the sign-in, so this may be one and may need "
    "that proof too"
)


@dataclass(frozen=True)
class Adapter:
    """A generated adapter to a consumed package, as the manifest binds it."""

    adapter_ref: str
    path: str  # relative to the package's import root
    sha256: str
    product_ref: str
    package_manifest_digest: str


@dataclass(frozen=True)
class Port:
    port_ref: str
    behind: str
    # operation -> the outcomes every behavior contract that uses it declares
    operations: Mapping[str, frozenset[str]]
    adapter: Adapter | None = None
    problem: str | None = None  # why ``behind`` or the operations are not stated
    # None: the manifest does not say. It names no sign-in port yet.
    sign_in: bool | None = None
    # operation -> read, commit or external, as the behavior contract states it
    classes: Mapping[str, str] = field(default_factory=lambda: {})

    @property
    def required_proofs(self) -> tuple[str, ...]:
        """Derived, never chosen. One port may need several."""
        return (self.behind, *((SIGN_IN,) if self.sign_in else ()))


@dataclass(frozen=True)
class Returned:
    outcome: str | None
    reached: bool  # this same call reached the consumed package
    calls: int


@dataclass(frozen=True)
class OperationCalls:
    port_ref: str
    operation: str
    started: int
    raised: int
    returned: tuple[Returned, ...]


@dataclass(frozen=True)
class PortCalls:
    """The record of one case. Exactly one of ``operations``, ``unwatched`` and ``problem``."""

    operations: tuple[OperationCalls, ...] = ()
    unwatched: str | None = None  # the interpreter offers nothing to watch with
    problem: str | None = None  # unreadable, or the watcher was disturbed

    def of(self, port_ref: str) -> dict[str, OperationCalls]:
        return {o.operation: o for o in self.operations if o.port_ref == port_ref}


@dataclass(frozen=True)
class Case:
    case_id: str
    verdict: str
    calls: PortCalls | None  # None: the case ended before a record could be read


@dataclass(frozen=True)
class Proof:
    kind: str
    status: Status
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class PortResult:
    port_ref: str
    behind: str
    status: Status
    reasons: tuple[str, ...]
    proofs: tuple[Proof, ...]


# ── what the manifest says ───────────────────────────────────────────────────
# A package compiles and runs whatever its manifest says about a port. So an entry of another form
# than the compiler's leaves the port unstated, and stops nothing.
_ODD: Final = (
    *(ArtifactRefused, OSError, ValueError, TypeError),
    *(KeyError, AttributeError, RecursionError),
)


def _mappings(value: Any) -> list[Mapping[str, Any]]:
    """The mappings in a list. A port the rest cannot be read for stays unstated, never refused:
    this module changes no result a product has today."""
    items = cast(list[Any], value) if isinstance(value, list) else []
    return [cast(Mapping[str, Any], item) for item in items if isinstance(item, Mapping)]


def _mapping(value: Any) -> Mapping[str, Any]:
    return cast(Mapping[str, Any], value) if isinstance(value, Mapping) else {}


# operation -> (class, declared outcomes); None where a contract states it in two ways.
Stated = dict[str, tuple[str, frozenset[str]]] | None


def _names_twice(document: bytes) -> bool:
    """Whether a mapping in this text gives one name twice. Reading it keeps the last of the two."""
    left: list[yaml.Node | None] = [yaml.compose(document, yaml.SafeLoader)]
    seen: set[int] = set()
    while left:
        node = left.pop()
        if id(node) in seen:  # a part can be repeated by reference, and hold itself
            continue
        seen.add(id(node))
        if isinstance(node, yaml.MappingNode):
            pairs = cast(list[tuple[yaml.Node, yaml.Node]], node.value)
            names = [(k.tag, k.value) for k, _ in pairs if isinstance(k, yaml.ScalarNode)]
            if len(set(names)) < len(names):
                return True
            left += [n for pair in pairs for n in pair]
        elif isinstance(node, yaml.SequenceNode):
            left += cast(list[yaml.Node], node.value)
    return False


names_twice = _names_twice  # the catalog is read with the same question


def _stated(operations: Sequence[Mapping[str, Any]]) -> Stated:
    """What one port of a contract states. An operation, or an outcome of one, that is listed twice
    has two statements, and taking either would settle silently which one holds."""
    found: dict[str, tuple[str, frozenset[str]]] = {}
    for operation in operations:
        name = str(operation.get("operation"))
        outcomes = [str(o.get("outcome")) for o in _mappings(operation.get("outcomes"))]
        if name in found or len(set(outcomes)) < len(outcomes):
            return None
        found[name] = (str(operation.get("class")), frozenset(outcomes))
    return found


def _contract_operations(directory: Path, behavior: Mapping[str, Any]) -> dict[str, Stated] | None:
    """What the behavior's bound contract states of each port."""
    path, bound = behavior.get("behavior_contract_path"), behavior.get("behavior_contract_digest")
    try:
        if not isinstance(path, str) or not (directory / path).resolve().is_relative_to(
            directory.resolve()
        ):
            return None
        contract = load_yaml_mapping(directory / path, "behavior contract")
        if sha256_canonical(contract) != bound:
            return None
        twice = _names_twice((directory / path).read_bytes())
    except (*_ODD, yaml.YAMLError):
        return None
    found: dict[str, Stated] = {}
    for port in _mappings(contract.get("ports")):
        ref = str(port.get("port_ref"))
        stated = _stated(_mappings(port.get("operations")))
        found[ref] = None if twice or ref in found else stated
    return found


def _adapter(
    package: PackageArtifact,
    emission: Mapping[str, Any],
    ref: str,
    listed: Sequence[Mapping[str, Any]],
    consumed: Sequence[PackageArtifact],
) -> Adapter | str:
    """The one generated adapter of a port whose bytes and package are bound, or what is wrong."""
    entries = [a for a in listed if a.get("port_ref") == ref]
    if len(entries) != 1:
        return f"the manifest lists {len(entries)} generated adapters for it"
    entry = entries[0]
    path = str(entry.get("path"))
    if sum(a.get("path") == path for a in listed) != 1:
        return f"its adapter {path} also answers another port"
    relative = path.removeprefix(f"{package.import_root}/")
    digests = {m["path"]: m["sha256"] for m in package.modules}
    if relative == path or relative not in digests:
        return f"its adapter {path} is not a module of the package"
    recorded = [
        a.get("classification")
        for a in _mappings(emission.get("artifacts"))
        if a.get("path") == path
    ]
    if recorded != [GENERATED]:
        return f"its adapter {path} is not recorded as generated"
    key = (str(entry.get("product_ref")), str(entry.get("package_manifest_digest")))
    if key not in {(p.product_ref, p.manifest_digest) for p in consumed}:
        return f"its adapter is for {key[0]} at {key[1]}, which is not a bound consumed package"
    return Adapter(str(entry.get("adapter_ref")), relative, digests[relative], *key)


def read_ports(
    package: PackageArtifact, directory: Path, consumed: Sequence[PackageArtifact]
) -> tuple[Port, ...]:
    """Every port the generated behavior needs, with what stands behind it."""
    try:
        manifest = load_yaml_mapping(directory / MANIFEST_REL, "package manifest")
        readable = sha256_canonical(manifest) == package.manifest_digest
    except _ODD:
        manifest, readable = cast(Mapping[str, Any], {}), False
    if not readable:
        problem = "the package manifest changed after it was verified"
        return tuple(Port(ref, NOT_STATED, {}, problem=problem) for ref in package.ports)
    out: list[Port] = []
    for ref in package.ports:
        try:
            out.append(_port(ref, package, directory, manifest, consumed))
        except _ODD:
            out.append(
                Port(ref, NOT_STATED, {}, problem="what the manifest says of it is not readable")
            )
    return tuple(out)


def _port(
    ref: str,
    package: PackageArtifact,
    directory: Path,
    manifest: Mapping[str, Any],
    consumed: Sequence[PackageArtifact],
) -> Port:
    emission = _mapping(manifest.get("emission"))
    behaviors = _mappings(emission.get("generated_behavior"))
    contracts = [_contract_operations(directory, behavior) for behavior in behaviors]
    adapters = _mappings(emission.get("generated_outbound_adapters"))
    realizations = _mappings(manifest.get("port_realizations"))
    uses = [
        (port, contract)
        for behavior, contract in zip(behaviors, contracts, strict=True)
        for port in _mappings(behavior.get("ports"))
        if port.get("port_ref") == ref
    ]
    operations, classes, unread = _operations(ref, uses)
    listed = any(a.get("port_ref") == ref for a in adapters)
    schemas = [
        _mapping(r.get("document")).get("schema") for r in realizations if r.get("port_ref") == ref
    ]
    generated = {port.get("supplied_by") == GENERATED_ADAPTER for port, _ in uses}
    adapter: Adapter | None = None
    behind, problem = NOT_STATED, unread
    if listed and not schemas and generated == {True}:
        # Without its contract nothing says what a call of it may answer: then it stays unstated.
        found = unread or _adapter(package, emission, ref, adapters, consumed)
        if isinstance(found, str):
            problem = found
        else:
            behind, adapter = CONSUMED_PACKAGE, found
    elif listed or True in generated:
        problem = "the manifest contradicts itself about what stands behind it"
    elif schemas == [UNBOUND_PORT]:
        behind = NOBODY
    elif schemas == [RECORD_STORE] and not unread:
        behind = READ_PROVIDER if set(classes.values()) == {"read"} else WRITTEN_STORE_OR_EFFECT
    elif not schemas:
        problem = "the manifest does not say what stands behind it"
    return Port(ref, behind, operations, adapter, problem, classes=classes)


def _operations(
    ref: str,
    uses: Sequence[
        tuple[
            Mapping[str, Any],
            Mapping[str, Mapping[str, tuple[str, frozenset[str]]] | None] | None,
        ]
    ],
) -> tuple[dict[str, frozenset[str]], dict[str, str], str | None]:
    """(operation -> declared outcomes, operation -> class, what is missing), over all behaviors."""
    operations: dict[str, frozenset[str]] = {}
    classes: dict[str, str] = {}
    for port, contract in uses:
        names = port.get("operations")
        declared = contract.get(ref) if contract is not None else None
        if contract is not None and ref in contract and declared is None:
            return {}, {}, "its contract states it, or an operation of it, in two ways"
        if not isinstance(names, list) or not names or declared is None:
            return {}, {}, "its operations are not stated by a bound behavior contract"
        for name in map(str, cast(list[Any], names)):
            if name not in declared or not declared[name][1]:
                return {}, {}, f"its contract declares no outcome for the operation {name}"
            kind, outcomes = declared[name]
            if kind not in CLASSES or classes.setdefault(name, kind) != kind:
                return {}, {}, f"its contracts state no one class of the operation {name}"
            operations[name] = operations.get(name, outcomes) & outcomes
    return operations, classes, None


# ── the record of one case ───────────────────────────────────────────────────


def _count(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("a count is not a whole number")
    return value


def _operation_calls(entry: Mapping[str, Any], known: Mapping[str, Port]) -> OperationCalls:
    port_ref, operation = entry["port_ref"], entry["operation"]
    if port_ref not in known or operation not in known[port_ref].operations:
        raise ValueError("an operation no port has")
    returned: list[Returned] = []
    for group in cast(list[Mapping[str, Any]], entry["returned"]):
        outcome, reached = group["outcome"], group["reached"]
        if not (outcome is None or type(outcome) is str) or type(reached) is not bool:
            raise ValueError("a returned call is not readable")
        returned.append(Returned(outcome, reached, _count(group["calls"])))
    started, raised = _count(entry["started"]), _count(entry["raised"])
    if started < raised + sum(group.calls for group in returned):
        raise ValueError("more calls ended than started")
    return OperationCalls(port_ref, operation, started, raised, tuple(returned))


def read_calls(path: Path, ports: Iterable[Port]) -> PortCalls:
    """Check the guard's record. Whatever is not exactly readable is a problem, never an absence."""
    known = {p.port_ref: p for p in ports if p.adapter is not None}
    try:
        record = strict_json(path.read_text(encoding="utf-8"))
        if record["watched"] is False:
            return PortCalls(unwatched=str(record["python"]))
        if record["watched"] is not True:
            raise ValueError("watched is neither true nor false")
        if record["disturbed"] is not None:
            return PortCalls(problem=str(record["disturbed"]))
        operations = tuple(_operation_calls(entry, known) for entry in record["operations"])
        if len({(o.port_ref, o.operation) for o in operations}) != len(operations):
            raise ValueError("an operation is recorded twice")
        return PortCalls(operations)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return PortCalls(problem="no readable record of port calls")


# ── the verdict ──────────────────────────────────────────────────────────────


def _worst(found: Sequence[tuple[Status, str]]) -> tuple[Status, tuple[str, ...]]:
    for status in _ORDER:
        reasons = tuple(dict.fromkeys(reason for s, reason in found if s == status))
        if reasons:
            return status, reasons
    return "qualified", ()


def _consumed_package(
    port: Port, cases: Sequence[Case], receipts: Mapping[str, Mapping[str, Any]]
) -> Proof:
    """ADR-006, decision 3: the port is proven by what the run already executed."""
    adapter = port.adapter
    if adapter is None:
        raise ValueError(f"port {port.port_ref} has no generated adapter")
    found: list[tuple[Status, str]] = []
    if port.problem is not None:
        found.append(("unqualified", port.problem))
    proven: set[str] = set()
    for case in cases:
        if case.calls is None or case.calls.problem is not None:
            why = "no record of port calls" if case.calls is None else str(case.calls.problem)
            found.append(("error", f"case {case.case_id}: {why}"))
            continue
        if case.calls.unwatched is not None:
            found.append(
                (
                    "unqualified",
                    f"the cases ran on Python {case.calls.unwatched}; only 3.12 or newer can "
                    "record which operations were called",
                )
            )
            continue
        calls = case.calls.of(port.port_ref)
        if any(c.started for c in calls.values()):
            if case.verdict == "fail":
                found.append(("failed", f"case {case.case_id} called the port and failed"))
            elif case.verdict == "error":
                found.append(
                    ("error", f"case {case.case_id} called the port and ended in an error")
                )
        if case.verdict == "pass":
            proven |= {
                name
                for name, call in calls.items()
                if any(
                    r.calls and r.reached and r.outcome in port.operations[name]
                    for r in call.returned
                )
            }
    for name in sorted(set(port.operations) - proven):
        why = (
            f"operation {name}: in no case that passed did a call reach the package and come back "
            "with a declared outcome"
        )
        found.append(("unqualified", why))
    receipt = receipts.get(adapter.product_ref)
    if receipt is None:
        found.append(("unqualified", f"no receipt of {adapter.product_ref} was supplied"))
    elif receipt["manifest_digest"] != adapter.package_manifest_digest:
        found.append(("unqualified", f"the receipt of {adapter.product_ref} is about other bytes"))
    elif receipt["birth_passable"] is not True:
        found.append(("unqualified", f"the receipt of {adapter.product_ref} is not birth-passable"))
    return Proof(CONSUMED_PACKAGE, *_worst(found))


_NO_PROOF: Final[Mapping[str, str]] = {
    SIGN_IN: "the proof of a sign-in is not defined yet",
    READ_PROVIDER: "the proof of a provider that is only read is not defined yet",
    WRITTEN_STORE_OR_EFFECT: "the proof of a store that is written, or of an effect outside, is "
    "not defined yet",
    NOBODY: "nobody provides this port yet",
}


def derive(
    ports: Iterable[Port], cases: Sequence[Case], receipts: Mapping[str, Mapping[str, Any]]
) -> tuple[PortResult, ...]:
    """One result per port. ``receipts`` is ``Composition.receipts``: each was verified and matched
    to a bound consumed package before anything ran. It is not read from a statement of the product.
    """
    out: list[PortResult] = []
    for port in ports:
        proofs: list[Proof] = []
        for kind in port.required_proofs:
            if kind == CONSUMED_PACKAGE:
                proofs.append(_consumed_package(port, cases, receipts))
            else:
                reason = _NO_PROOF.get(kind) or port.problem or "what stands behind it is unknown"
                proofs.append(Proof(kind, "unqualified", (reason,)))
        found: list[tuple[Status, str]] = [
            (p.status, reason) for p in proofs for reason in p.reasons
        ]
        if port.sign_in is None:
            found.append(("unqualified", SIGN_IN_NOT_NAMED))
        status, reasons = _worst(found)
        out.append(PortResult(port.port_ref, port.behind, status, reasons, tuple(proofs)))
    return tuple(out)
