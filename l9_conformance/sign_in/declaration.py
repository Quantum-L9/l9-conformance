"""What the package manifest says about the sign-in port, and the floor under it.

``emission.sign_in_ports`` comes from the compiler. It is no statement of the product's
authentication contract, which no program can read, nor of the Foundation. The generated check is
built from the same constants, so a wrong constant would be wrong in both. The floor is this
repository's own and does not move with the declaration.

The field is read as the compiler's ADR-0047 defines it. A ``null`` there is an open point, and the
compiler says so for a reason: here it ends in "not decidable", and is never filled in.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, cast

FIELD: Final = "sign_in_ports"
GENERATED: Final = "generated"
SIGNED_ACCESS_TOKEN: Final = "signed_access_token"
SOURCE: Final = "compiler"  # who states the rules of source ``declaration``

# The signature algorithms of RFC 7518 a public key checks. The probe can sign with each.
ASYMMETRIC: Final = (
    *("RS256", "RS384", "RS512", "PS256", "PS384", "PS512"),
    *("ES256", "ES384", "ES512"),
)
NOT_BY_A_PUBLIC_KEY: Final = ("none", "HS256", "HS384", "HS512")
# What every access token has to state, whatever the declaration asks for.
FLOOR_CLAIMS: Final = ("iss", "aud", "exp")


class NotDecidable(ValueError):
    """Nothing can be asked of this port, and that says nothing against it."""


class NoneIsOne(NotDecidable):
    """The manifest does say it: no port is a sign-in. Nothing here can check that."""


@dataclass(frozen=True)
class SignIn:
    port_ref: str
    contract_refs: tuple[str, ...]
    operation: str
    credential_parameter: str
    outcome: str  # "true" is this outcome ...
    field: str  # ... with this field true
    algorithms: tuple[str, ...]
    token_types: tuple[str, ...]  # lower case
    required_claims: tuple[str, ...]
    subject_claim: str
    clock_skew_seconds: int
    keys_kept_seconds: int
    environment: Mapping[str, str]  # issuer, audience, database -> name of the variable

    def below_floor(self) -> tuple[str, ...]:
        """What it declares that is less than a signed access token is. Any of it is a failure."""
        found = [
            f"it accepts the algorithm {name}, which no public key of the issuer checks"
            for name in self.algorithms
            if name.lower() in {n.lower() for n in NOT_BY_A_PUBLIC_KEY}
        ]
        found += [
            f"it does not require the claim {name}"
            for name in (*FLOOR_CLAIMS, self.subject_claim)
            if name not in self.required_claims
        ]
        return tuple(found)


def read(emission: Mapping[str, Any]) -> dict[str, SignIn | NotDecidable]:
    """Every sign-in port the manifest names. Raises when it names none or cannot be read."""
    if FIELD not in emission:
        raise NotDecidable("the package manifest does not say which port is the sign-in")
    entries: Any = emission[FIELD]
    if entries is None:
        raise NotDecidable("the package manifest leaves open which port is the sign-in")
    if entries == []:
        raise NoneIsOne("the package manifest says that no port is a sign-in")
    if not isinstance(entries, list):
        raise NotDecidable(f"the package manifest states no readable {FIELD}")
    found: dict[str, SignIn | NotDecidable] = {}
    for entry in cast(list[Any], entries):
        ref = _member(entry, "port_ref", str)
        if ref in found:
            raise NotDecidable(f"the package manifest names the sign-in port {ref} twice")
        try:
            found[ref] = _one(ref, cast(Mapping[str, Any], entry))
        except NotDecidable as exc:
            found[ref] = exc
    return found


def _one(ref: str, entry: Mapping[str, Any]) -> SignIn:
    realized = _member(entry, "realized_by", str)
    if realized != GENERATED:
        raise NotDecidable(
            f"the sign-in is realized by {realized}, and nothing readable says what is valid for it"
        )
    verdict = _member(entry, "verdict", dict)
    credential = _member(entry, "credential", dict)
    environment = _member(entry, "environment", dict)
    kind = _member(credential, "kind", str)
    if kind != SIGNED_ACCESS_TOKEN:
        raise NotDecidable(f"the probe makes no credential of the kind {kind}")
    algorithms = _texts(credential, "algorithms")
    known = {*ASYMMETRIC, *NOT_BY_A_PUBLIC_KEY}
    if unknown := sorted(set(algorithms) - known - {n.upper() for n in NOT_BY_A_PUBLIC_KEY}):
        raise NotDecidable(f"the probe cannot sign with {', '.join(unknown)}")
    return SignIn(
        port_ref=ref,
        contract_refs=_texts(entry, "contract_refs"),
        operation=_member(entry, "operation", str),
        credential_parameter=_member(entry, "credential_parameter", str),
        outcome=_member(verdict, "outcome", str),
        field=_member(verdict, "field", str),
        algorithms=algorithms,
        token_types=tuple(t.lower() for t in _texts(credential, "token_types")),
        required_claims=_texts(credential, "required_claims", may_be_empty=True),
        subject_claim=_member(credential, "subject_claim", str),
        clock_skew_seconds=_seconds(credential, "clock_skew_seconds"),
        keys_kept_seconds=_seconds(credential, "keys_kept_seconds"),
        environment={
            name: _member(environment, name, str) for name in ("issuer", "audience", "database")
        },
    )


def _member(of: Any, name: str, sort: type[Any]) -> Any:
    members: Mapping[str, Any] = cast(Mapping[str, Any], of) if isinstance(of, Mapping) else {}
    value = members.get(name)
    if name in members and value is None:
        raise NotDecidable(f"the package manifest leaves {name} of the sign-in open")
    if not isinstance(value, sort) or not value:
        raise NotDecidable(f"the package manifest states no readable {name} of the sign-in")
    return value


def _texts(of: Mapping[str, Any], name: str, *, may_be_empty: bool = False) -> tuple[str, ...]:
    value: Any = of.get(name)
    items = cast(list[Any], value) if isinstance(value, list) else None
    if items is None or not (items or may_be_empty) or not all(_is_text(i) for i in items):
        raise NotDecidable(f"the package manifest states no readable {name} of the sign-in")
    return tuple(items)


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _seconds(of: Mapping[str, Any], name: str) -> int:
    value = of.get(name)
    if type(value) is not int or value < 0:
        raise NotDecidable(f"the package manifest states no readable {name} of the sign-in")
    return value
