"""The questions, the issuer and the result of the sign-in proof (ADR-007), on a synthetic port."""

from __future__ import annotations

import ast
import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sign_in_golden as golden

import l9_conformance.sign_in as package
from l9_conformance.sign_in import declaration
from l9_conformance.sign_in.credentials import questions
from l9_conformance.sign_in.declaration import NotDecidable, SignIn
from l9_conformance.sign_in.forge import Forge
from l9_conformance.sign_in.issuer import Issuer
from l9_conformance.sign_in.result import Asked, Seen, derive

Doc = dict[str, Any]
RUNNING = "with the issuer running"


def _port(**credential: Any) -> SignIn:
    found = declaration.read({"sign_in_ports": [golden.entry(**credential)]})[golden.PORT]
    assert isinstance(found, SignIn)
    return found


PORT = _port()


@pytest.fixture(scope="module")
def see(tmp_path_factory: pytest.TempPathFactory) -> Callable[..., Seen]:
    """Ask a synthetic port everything, in the three starts of the proof."""
    usual = Forge.for_port(PORT, "https://localhost:1/", golden.AUDIENCE)

    def made(port: SignIn, issuer: Issuer) -> Forge:
        """Keys are made once: what differs from start to start is the issuer."""
        forge = Forge.for_port(port, issuer.address, golden.AUDIENCE, keys=usual.keys)
        return dataclasses.replace(forge, encrypting=usual.encrypting)

    def start(port: SignIn, *leaves_out: str, wrong_name: bool = False) -> Asked:
        place = tmp_path_factory.mktemp("issuer")
        with Issuer(place) as issuer:
            forge = made(port, issuer)
            issuer.publish(forge, names_another=wrong_name)
            return _ask(port, issuer, forge, leaves_out)

    def _ask(port: SignIn, issuer: Issuer, forge: Forge, leaves_out: Any) -> Asked:
        records = {forge.caller: True, forge.ended: False}
        out = frozenset(leaves_out)
        checked = golden.SignInPort(issuer.address, issuer.trusted, records, out)
        answers = {q.name: checked.who(q.make(forge)) for q in questions(port)}
        return Asked(answers, issuer.answered["metadata"], issuer.answered["keys"])

    def stopped(port: SignIn, *leaves_out: str) -> Asked:
        place = tmp_path_factory.mktemp("issuer")
        with Issuer(place) as issuer:
            forge = made(port, issuer)
            issuer.publish(forge)
            issuer.stop()
            return _ask(port, issuer, forge, leaves_out)

    def run(port: SignIn = PORT, *leaves_out: str) -> Seen:
        return Seen(
            start(port, *leaves_out),
            stopped(port, *leaves_out),
            start(port, *leaves_out, wrong_name=True),
        )

    return run


@pytest.fixture(scope="module")
def good(see: Callable[..., Seen]) -> Seen:
    return see()


def _but(seen: Seen, start: str, name: str, answer: str | None) -> Seen:
    """The same run with one answer another one, or left out."""
    asked = getattr(seen, start)
    answers = {k: v for k, v in {**asked.answers, name: answer}.items() if v is not None}
    return dataclasses.replace(seen, **{start: dataclasses.replace(asked, answers=answers)})


# ── a sign-in that is right, and ones that are not ───────────────────────────


def test_a_correct_sign_in_is_qualified(good: Seen) -> None:
    result = derive(PORT, good)
    assert (result.status, result.reasons) == ("qualified", ())
    assert good.issuer_runs is not None and good.issuer_stopped is not None
    assert good.issuer_runs.keys_read == 1
    assert set(good.issuer_stopped.answers.values()) == {"no_answer"}


@pytest.mark.parametrize(
    ("rules", "let_in"),
    [
        (["none", "algorithm"], "no algorithm"),
        (["signature"], "signature changed, RS256"),
        (["signature"], "signature changed, ES256"),
        (["signature"], "unpublished key, PS256"),
        (["signature"], "claims changed"),
        (["signature"], "header changed"),
        (["key in header"], "key in the header"),
        (["jku"], "place of the key in the header"),
        (["use", "key algorithm"], "published key that only encrypts"),
        (["symmetric", "algorithm"], "symmetric over the key as PEM"),
        (["symmetric", "algorithm"], "symmetric over the key as JWK"),
        (["symmetric", "algorithm"], "symmetric over the modulus"),
        (["symmetric", "algorithm"], "symmetric over nothing"),
        (["issuer"], "another issuer"),
        (["issuer"], "issuer without its slash"),
        (["issuer"], "issuer in capitals"),
        (["issuer"], "issuer as a list"),
        (["issuer"], "no issuer"),
        (["issuer", "issuer prefix"], "issuer with more behind it"),
        (["audience"], "another audience"),
        (["audience"], "audience with more behind it"),
        (["audience"], "audience in capitals"),
        (["audience"], "no audience in the list"),
        (["audience"], "no audience"),
        (["expired"], "ended an hour ago"),
        (["no exp"], "no end"),
        (["no exp"], "end that is no number"),
        (["no iat"], "no iat"),
        (["nbf"], "an hour early"),
        (["caller", "record"], "no caller"),
        (["caller", "record"], "empty caller"),
        (["caller", "record"], "caller that is a number"),
        (["crit"], "unknown critical header"),
        (["crit"], "payload that is not encoded"),
        (["type"], "type logout+jwt"),
        (["type"], "type id+jwt"),
        (["algorithm"], "algorithm RS512"),
        (["algorithm"], "algorithm ES384"),
        (["key algorithm"], "another algorithm of the same key"),
        (["form"], "five parts"),
        (["form"], "a space in front"),
        (["form"], "a line break behind"),
        (["record"], "caller nobody recorded"),
        (["record in force"], "caller whose record ended"),
    ],
)
def test_a_sign_in_without_one_rule_fails_and_the_question_is_named(
    see: Callable[..., Seen], rules: list[str], let_in: str
) -> None:
    result = derive(PORT, _once(see, *rules))
    assert result.status == "failed"
    assert any(f"{RUNNING}, it let in: {let_in} (" in r for r in result.reasons), result.reasons


_SEEN: dict[tuple[str, ...], Seen] = {}


def _once(see: Callable[..., Seen], *rules: str) -> Seen:
    if rules not in _SEEN:
        _SEEN[rules] = see(PORT, *rules)
    return _SEEN[rules]


def test_a_sign_in_that_opens_when_the_issuer_is_down_fails(see: Callable[..., Seen]) -> None:
    result = derive(PORT, _once(see, "issuer is down"))
    assert result.status == "failed"
    assert all("issuer stopped" in r or "names another one" in r for r in result.reasons)
    assert any("valid: algorithm RS256" in r for r in result.reasons)


def test_a_sign_in_that_takes_keys_from_another_issuer_fails(see: Callable[..., Seen]) -> None:
    result = derive(PORT, _once(see, "metadata"))
    assert result.status == "failed"
    assert all("names another one" in r for r in result.reasons)


def test_a_sign_in_that_lets_nobody_in_is_not_decidable(good: Seen) -> None:
    assert good.issuer_runs is not None
    closed = dataclasses.replace(
        good.issuer_runs, answers=dict.fromkeys(good.issuer_runs.answers, "not_true")
    )
    result = derive(PORT, dataclasses.replace(good, issuer_runs=closed))
    assert result.status == "unqualified"
    assert all("a genuine token did not sign in" in r for r in result.reasons)


# ── what nothing follows from ────────────────────────────────────────────────


def test_what_only_another_document_would_refuse_is_recorded_and_not_judged(good: Seen) -> None:
    """RFC 9068 asks for client_id and jti. The declaration does not, and no rule here does."""
    names = [q.name for q in questions(PORT) if q.expected == "recorded"]
    assert {"open: no client_id", "open: no jti"} < set(names)
    for name in names:
        for answer in ("true", "not_true", "no_answer"):
            assert derive(PORT, _but(good, "issuer_runs", name, answer)).status == "qualified"
    # With the issuer stopped nothing may be true, whatever it is.
    assert derive(PORT, _but(good, "issuer_stopped", names[0], "true")).status == "failed"


# ── the floor ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("credential", "reason"),
    [
        ({"algorithms": ["RS256", "none"]}, "algorithm none"),
        ({"algorithms": ["RS256", "HS256"]}, "algorithm HS256"),
        ({"algorithms": ["HS512"]}, "algorithm HS512"),
        ({"required_claims": ["iat", "iss", "aud", "sub"]}, "claim exp"),
        ({"required_claims": ["exp", "aud", "sub"]}, "claim iss"),
        ({"required_claims": ["exp", "iss", "sub"]}, "claim aud"),
        ({"required_claims": ["exp", "iss", "aud"]}, "claim sub"),
        ({"required_claims": []}, "claim exp"),
        ({"subject_claim": "client_id"}, "claim client_id"),
    ],
)
def test_a_declaration_below_the_floor_fails_whatever_was_seen(
    credential: Doc, reason: str
) -> None:
    port = _port(**credential)
    nothing = Seen(None, None, None, "no database server is installed")
    result = derive(port, nothing)
    assert result.status == "failed"
    assert any(r.startswith("the declaration is below the floor") for r in result.reasons)
    assert any(reason in r for r in result.reasons)


def test_no_declaration_takes_a_question_of_the_floor_away() -> None:
    """A declaration that allows everything still meets every question of the floor."""
    lax = _port(
        algorithms=["RS256", "none", "HS256"],
        token_types=["at+jwt", "logout+jwt"],
        required_claims=[],
        clock_skew_seconds=10**9,
    )
    floor = {q.name for q in questions(lax) if q.source == "floor"}
    usual = {q.name for q in questions(_port(algorithms=["RS256"])) if q.source == "floor"}
    assert floor == usual and len(floor) > 25
    assert {q.expected for q in questions(lax) if q.source == "floor"} == {"not_true"}


# ── a run that is not whole ──────────────────────────────────────────────────


def test_a_start_that_is_missing_leaves_it_open_with_the_reason(good: Seen) -> None:
    for start in ("issuer_runs", "issuer_stopped", "issuer_named_wrongly"):
        seen = dataclasses.replace(good, **{start: None}, stopped="no database server")
        result = derive(PORT, seen)
        assert result.status == "unqualified"
        assert "no database server" in result.reasons[0]


@pytest.mark.parametrize("start", ["issuer_runs", "issuer_stopped", "issuer_named_wrongly"])
def test_answers_that_are_not_whole_are_an_error(good: Seen, start: str) -> None:
    for name, answer in (("another issuer", None), ("invented", "not_true"), ("no end", "maybe")):
        assert derive(PORT, _but(good, start, name, answer)).status == "error"


def test_a_stopped_issuer_that_answered_is_an_error(good: Seen) -> None:
    assert good.issuer_stopped is not None and good.issuer_named_wrongly is not None
    for read in ({"metadata_read": 1}, {"keys_read": 1}):
        again = dataclasses.replace(good.issuer_stopped, **read)
        assert derive(PORT, dataclasses.replace(good, issuer_stopped=again)).status == "error"
    unread = dataclasses.replace(good.issuer_named_wrongly, metadata_read=0)
    assert derive(PORT, dataclasses.replace(good, issuer_named_wrongly=unread)).status == "error"


def test_a_failure_decides_before_an_error_and_an_error_before_an_open_point(good: Seen) -> None:
    open_ = _but(good, "issuer_runs", "valid: two audiences", "not_true")
    assert derive(PORT, open_).status == "unqualified"
    error = _but(open_, "issuer_runs", "no end", None)
    assert derive(PORT, error).status == "error"
    assert derive(PORT, _but(error, "issuer_runs", "no issuer", "true")).status == "failed"


# ── the manifest ─────────────────────────────────────────────────────────────


NO_READABLE_PORT: list[tuple[Doc, str]] = [
    ({}, "does not say which port"),
    ({"sign_in_ports": None}, "leaves open which port"),
    ({"sign_in_ports": []}, "no port is a sign-in"),
    ({"sign_in_ports": {}}, "no readable sign_in_ports"),
    ({"sign_in_ports": [7]}, "no readable port_ref"),
    ({"sign_in_ports": [{}]}, "no readable port_ref"),
    ({"sign_in_ports": [golden.entry(), golden.entry()]}, "twice"),
]


def _open(name: str, *path: str) -> Doc:
    """The entry with one value the compiler left open."""
    entry = golden.entry()
    at = entry
    for key in path:
        at = at[key]
    at[name] = None
    return entry


def _without(name: str, *path: str) -> Doc:
    entry = golden.entry()
    at = entry
    for key in path:
        at = at[key]
    del at[name]
    return entry


@pytest.mark.parametrize(("emission", "reason"), NO_READABLE_PORT)
def test_a_manifest_that_names_no_readable_port_is_not_decidable(
    emission: Doc, reason: str
) -> None:
    with pytest.raises(NotDecidable, match=reason):
        declaration.read(emission)


@pytest.mark.parametrize(
    ("entry", "reason"),
    [
        ({"port_ref": golden.PORT, "realized_by": "product_source"}, "realized by product_source"),
        ({**golden.entry(), "realized_by": "product_source"}, "realized by product_source"),
        (_open("realized_by"), "leaves realized_by of the sign-in open"),
        (_open("operation"), "leaves operation of the sign-in open"),
        (_open("credential_parameter"), "leaves credential_parameter of the sign-in open"),
        (_open("verdict"), "leaves verdict of the sign-in open"),
        (_open("issuer", "environment"), "leaves issuer of the sign-in open"),
        (_open("audience", "environment"), "leaves audience of the sign-in open"),
        (_open("database", "environment"), "leaves database of the sign-in open"),
        (golden.entry(kind="password"), "no credential of the kind password"),
        (golden.entry(algorithms=["EdDSA"]), "cannot sign with EdDSA"),
        (golden.entry(algorithms=[]), "no readable algorithms"),
        (golden.entry(token_types="jwt"), "no readable token_types"),
        (golden.entry(required_claims=[1]), "no readable required_claims"),
        (golden.entry(clock_skew_seconds=True), "no readable clock_skew_seconds"),
        (golden.entry(keys_kept_seconds=-1), "no readable keys_kept_seconds"),
        (_without("required_claims", "credential"), "no readable required_claims"),
        (_without("field", "verdict"), "no readable field"),
        (_without("issuer", "environment"), "no readable issuer"),
        (_without("credential"), "no readable credential"),
        (_without("credential_parameter"), "no readable credential_parameter"),
    ],
)
def test_a_sign_in_nothing_readable_is_said_about_is_not_decidable(entry: Doc, reason: str) -> None:
    found = declaration.read({"sign_in_ports": [entry]})[golden.PORT]
    assert isinstance(found, NotDecidable)
    assert reason in str(found)


# ── the questions themselves ─────────────────────────────────────────────────

# The bad tokens of the compiler's own test (tests/register_probe.py), as a check that the list
# here, which was made without them, forgets none.
COMPILERS_LIST = {
    "expired": "ended an hour ago",
    "no expiry": "no end",
    "no issue time": "no iat",
    "not yet": "an hour early",
    "other issuer": "another issuer",
    "other audience": "another audience",
    "no audience": "no audience",
    "no subject": "no caller",
    "empty subject": "empty caller",
    "unknown key": "unpublished key, unknown name",
    "another key's name": "unpublished key, RS256",
    "another algorithm": "algorithm RS512",
    "unsigned": "no algorithm",
    "an algorithm that is a list": "algorithm as a list",
    "an algorithm that is an object": "algorithm as an object",
    "a critical header nobody knows": "unknown critical header",
    "a token that ends a session": "type logout+jwt",
    "signed with the public key": "symmetric over the key as JWK",
    "changed": "signature changed, RS256",
    "no token": "nothing",
    "text": "a name",
    "too long": "20000 letters",
    "not ascii": "not ASCII",
}


def test_none_of_the_compilers_bad_tokens_is_forgotten() -> None:
    bad = {q.name for q in questions(PORT) if q.expected == "not_true"}
    assert len(COMPILERS_LIST) == 23
    assert set(COMPILERS_LIST.values()) <= bad


@pytest.mark.parametrize("first", ["RS256", "PS384", "ES256", "ES512"])
def test_every_question_has_its_own_name_and_credential(first: str) -> None:
    port = _port(algorithms=[first, "RS256"] if first != "RS256" else ["RS256"])
    asked = questions(port)
    assert len({q.name for q in asked}) == len(asked)
    forge = Forge.for_port(port, "https://localhost:1/", golden.AUDIENCE)
    made = {q.name: q.make(forge) for q in asked}
    valid = {made[q.name] for q in asked if q.expected == "true"}
    assert not valid & {made[q.name] for q in asked if q.expected == "not_true"}


def test_only_the_two_modules_that_make_things_need_the_extra() -> None:
    """Without the extra the declaration and the result can still be read."""
    needs: set[str] = set()
    for path in Path(package.__file__).parent.parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [str(node.module)]
            if any(n.partition(".")[0] == "cryptography" for n in names):
                needs.add(path.relative_to(Path(package.__file__).parent.parent).as_posix())
    assert needs == {"sign_in/forge.py", "sign_in/issuer.py"}
