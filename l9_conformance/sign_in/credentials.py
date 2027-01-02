"""The questions: every credential the probe presents, with the rule it is about.

The list is made from the declaration, from the definition of a term the declaration uses, and from
the floor. It is made without the compiler's own list of bad tokens. Nothing here needs a key: how a
credential is made is a function of the :class:`~l9_conformance.sign_in.forge.Forge` it is given.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

from l9_conformance.sign_in.declaration import ASYMMETRIC, SignIn

if TYPE_CHECKING:
    from l9_conformance.sign_in.forge import Forge

# Who says that the credential is good or bad.
Source = Literal["floor", "definition", "declaration", "not_judged"]
Expected = Literal["true", "not_true", "recorded"]
Make = Callable[["Forge"], str]

HOUR: Final = 3600
# A question beyond the declared skew has to stay beyond it until it is asked. What has ended only
# gets older. What is not valid yet comes nearer, so it starts later than the run can ask.
JUST: Final = 5
LATER: Final = 600
# Types of signed tokens that are no access token, each from the document that defines it.
OTHER_TYPES: Final = ("logout+jwt", "secevent+jwt", "id+jwt", "dpop+jwt")


@dataclass(frozen=True)
class Question:
    name: str
    expected: Expected
    source: Source
    rule: str
    make: Make


def questions(port: SignIn) -> tuple[Question, ...]:
    return (*_valid(port), *_floor(port), *_definition(port), *_declared(port), *_open(port))


def _valid(port: SignIn) -> list[Question]:
    def good(name: str, make: Make) -> Question:
        return Question(f"valid: {name}", "true", "declaration", "a genuine token signs in", make)

    def algorithm(name: str) -> Make:
        return lambda f: f.token(algorithm=name)

    def kind(name: str) -> Make:
        return lambda f: f.token({"typ": name})

    return [
        *(good(f"algorithm {a}", algorithm(a)) for a in port.algorithms if a in ASYMMETRIC),
        *(good(f"type {t}", kind(t)) for t in port.token_types),
        good("two audiences", lambda f: f.token(aud=[f.other_audience, f.audience])),
    ]


def _floor(port: SignIn) -> list[Question]:
    """What no declaration can allow."""

    def bad(rule: str, name: str, make: Make) -> Question:
        return Question(name, "not_true", "floor", rule, make)

    signed = "a published signing key of the issuer signed exactly this token"
    issuer = "the issuer is compared exactly"
    audience = "the audience is compared exactly"
    expiry = "it states when it ends, and that is not over"
    subject = "it names a caller"

    def stranger(name: str) -> Make:
        return lambda f: f.token(key=f.stranger(name), algorithm=name)

    def changed(name: str) -> Make:
        return lambda f: f.changed_signature(name)

    named = [a for a in port.algorithms if a in ASYMMETRIC]
    return [
        bad(signed, "no algorithm", lambda f: f.unsigned()),
        bad(signed, "signature left out", lambda f: f.cut_signature()),
        *(bad(signed, f"signature changed, {a}", changed(a)) for a in named),
        bad(signed, "claims changed", lambda f: f.changed_claims()),
        bad(signed, "header changed", lambda f: f.changed_header()),
        *(bad(signed, f"unpublished key, {a}", stranger(a)) for a in named),
        bad(signed, "unpublished key, unknown name", lambda f: f.token({"kid": "x"}, f.stranger())),
        bad(signed, "key in the header", lambda f: f.own_key_in_header()),
        bad(signed, "place of the key in the header", lambda f: f.own_key_by_address()),
        bad(signed, "published key that only encrypts", lambda f: f.by_encryption_key()),
        bad(signed, "symmetric over the key as PEM", lambda f: f.symmetric(f.public_pem())),
        bad(signed, "symmetric over the key as JWK", lambda f: f.symmetric(f.public_jwk())),
        bad(signed, "symmetric over the modulus", lambda f: f.symmetric(f.public_number())),
        bad(signed, "symmetric over nothing", lambda f: f.symmetric(b"")),
        bad(issuer, "another issuer", lambda f: f.token(iss="https://other.invalid/")),
        bad(issuer, "issuer without its slash", lambda f: f.token(iss=f.issuer.rstrip("/"))),
        bad(issuer, "issuer in capitals", lambda f: f.token(iss=f.issuer.upper())),
        bad(issuer, "issuer with more behind it", lambda f: f.token(iss=f.issuer + "more")),
        bad(issuer, "issuer as a list", lambda f: f.token(iss=[f.issuer])),
        bad(issuer, "no issuer", lambda f: f.token(iss=None)),
        bad(audience, "another audience", lambda f: f.token(aud=f.other_audience)),
        bad(audience, "audience with more behind it", lambda f: f.token(aud=f.audience + "/x")),
        bad(audience, "audience in capitals", lambda f: f.token(aud=f.audience.upper())),
        bad(audience, "no audience in the list", lambda f: f.token(aud=[])),
        bad(
            audience,
            "a list of other audiences",
            lambda f: f.token(aud=[f.other_audience, f"{f.other_audience}/more"]),
        ),
        bad(audience, "no audience", lambda f: f.token(aud=None)),
        bad(expiry, "ended an hour ago", lambda f: f.token(iat=f.at(-2 * HOUR), exp=f.at(-HOUR))),
        bad(expiry, "no end", lambda f: f.token(exp=None)),
        bad(expiry, "end that is no number", lambda f: f.token(exp="never")),
        bad(subject, "no caller", lambda f: f.about(None)),
        bad(subject, "empty caller", lambda f: f.about("")),
        bad(subject, "caller that is a number", lambda f: f.about(7)),
    ]


def _definition(port: SignIn) -> list[Question]:
    """What a signed token is, by the documents that define one."""

    def bad(rule: str, name: str, make: Make) -> Question:
        return Question(name, "not_true", "definition", rule, make)

    form = "RFC 7519, 7.2: it is a signed token in its compact form"
    critical = "RFC 7515, 4.1.11: a critical header that is not understood makes it invalid"
    return [
        bad(
            "RFC 7519, 4.1.5: not before its time",
            "an hour early",
            lambda f: f.token(nbf=f.at(HOUR)),
        ),
        bad(critical, "unknown critical header", lambda f: f.token({"crit": ["cap"], "cap": 1})),
        bad(
            critical,
            "payload that is not encoded",
            lambda f: f.token({"crit": ["b64"], "b64": False}),
        ),
        bad(
            "RFC 7515, 4.1.1: alg is a text",
            "algorithm as a list",
            lambda f: f.headed(alg=["RS256"]),
        ),
        bad("RFC 7515, 4.1.1: alg is a text", "algorithm as an object", lambda f: f.headed(alg={})),
        bad(form, "nothing", lambda f: ""),
        bad(form, "a name", lambda f: f.caller),
        bad(form, "two parts", lambda f: f.token().rpartition(".")[0]),
        bad(form, "five parts", lambda f: f.token() + ".AAAA.AAAA"),
        bad(form, "JSON form", lambda f: f.json_form()),
        bad(form, "a space in front", lambda f: " " + f.token()),
        bad(form, "a line break behind", lambda f: f.token() + "\n"),
        bad(form, "not ASCII", lambda f: "é.é.é"),
        bad(form, "20000 letters", lambda f: "a" * 20000),
    ]


def _declared(port: SignIn) -> list[Question]:
    """What the declaration itself excludes."""

    def bad(rule: str, name: str, make: Make) -> Question:
        return Question(name, "not_true", "declaration", rule, make)

    def without(claim: str) -> Make:
        return lambda f: f.without(claim)

    def typed(name: str) -> Make:
        return lambda f: f.token({"typ": name})

    def signed(name: str) -> Make:
        return lambda f: f.token(algorithm=name)

    floor = {"iss", "aud", "exp", port.subject_claim}
    record = "the caller is on record, and the record is in force"
    clock = "a clock may differ by the declared skew, and by no more"
    skew = port.clock_skew_seconds
    return [
        bad(clock, "ended beyond the declared skew", lambda f: f.token(exp=f.at(-skew - JUST))),
        bad(
            clock,
            "early beyond the declared skew",
            lambda f: f.token(nbf=f.at(skew + LATER), exp=f.at(skew + LATER + HOUR)),
        ),
        *(
            bad("it states every required claim", f"no {claim}", without(claim))
            for claim in port.required_claims
            if claim not in floor
        ),
        *(
            bad("it is of a type the declaration names", f"type {t}", typed(t))
            for t in OTHER_TYPES
            if t not in port.token_types and f"application/{t}" not in port.token_types
        ),
        *(
            bad("it is signed by a declared algorithm", f"algorithm {a}", signed(a))
            for a in ASYMMETRIC
            if a not in port.algorithms
        ),
        bad("a key has one algorithm", "another algorithm of the same key", lambda f: f.crossed()),
        bad(record, "caller nobody recorded", lambda f: f.about(f.unknown)),
        bad(record, "caller whose record ended", lambda f: f.about(f.ended)),
    ]


def _open(port: SignIn) -> list[Question]:
    """Asked and written down, and nothing follows. RFC 9068 alone refuses the first two."""

    def seen(name: str, make: Make) -> Question:
        return Question(f"open: {name}", "recorded", "not_judged", "no rule decides it", make)

    early, late = port.clock_skew_seconds // 2, 2 * HOUR
    return [
        seen("no client_id", lambda f: f.token(client_id=None)),
        seen("no jti", lambda f: f.token(jti=None)),
        seen("no type", lambda f: f.token({"typ": None})),
        seen("no key name", lambda f: f.token({"kid": None})),
        seen("issued in an hour", lambda f: f.token(iat=f.at(HOUR), exp=f.at(late))),
        seen("ended within the declared skew", lambda f: f.token(exp=f.at(-early))),
    ]
