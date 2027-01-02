"""Makes the credentials, good and bad. Needs the optional extra ``sign-in``.

Every token is put together here from its bytes. No token library is used, because the service under
test uses one, and a mistake they share would pass unseen.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Final

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from l9_conformance.sign_in.declaration import ASYMMETRIC, SignIn

LIFE_SECONDS: Final = 1800  # longer than the run asks
_HASHES: Final[Mapping[str, type[hashes.HashAlgorithm]]] = {
    "256": hashes.SHA256,
    "384": hashes.SHA384,
    "512": hashes.SHA512,
}
_CURVES: Final[Mapping[str, tuple[type[ec.EllipticCurve], str, int]]] = {
    "ES256": (ec.SECP256R1, "P-256", 32),
    "ES384": (ec.SECP384R1, "P-384", 48),
    "ES512": (ec.SECP521R1, "P-521", 66),
}
PrivateKey = rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey
Doc = dict[str, Any]


def encoded(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _json(value: Any) -> str:
    return encoded(json.dumps(value).encode())


def _number(value: int, size: int | None = None) -> str:
    return encoded(value.to_bytes(size or (value.bit_length() + 7) // 8, "big"))


@dataclass(frozen=True)
class Key:
    name: str
    algorithm: str
    private: PrivateKey

    @staticmethod
    def new(name: str, algorithm: str) -> Key:
        if algorithm in _CURVES:
            return Key(name, algorithm, ec.generate_private_key(_CURVES[algorithm][0]()))
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return Key(name, algorithm, private)

    def jwk(self, use: str = "sig") -> Doc:
        common: Doc = {"kid": self.name, "use": use}
        if use == "sig":
            common["alg"] = self.algorithm
        if isinstance(self.private, rsa.RSAPrivateKey):
            numbers = self.private.public_key().public_numbers()
            return {"kty": "RSA", "n": _number(numbers.n), "e": _number(numbers.e), **common}
        point = self.private.public_key().public_numbers()
        _, curve, size = _CURVES[self.algorithm]
        places = {"x": _number(point.x, size), "y": _number(point.y, size)}
        return {"kty": "EC", "crv": curve, **places, **common}

    def sign(self, message: bytes, algorithm: str | None = None) -> bytes:
        algorithm = algorithm or self.algorithm
        digest = _HASHES[algorithm[2:]]()
        if isinstance(self.private, ec.EllipticCurvePrivateKey):
            r, s = decode_dss_signature(self.private.sign(message, ec.ECDSA(digest)))
            size = _CURVES[self.algorithm][2]
            return r.to_bytes(size, "big") + s.to_bytes(size, "big")
        if algorithm.startswith("PS"):
            pss = padding.PSS(padding.MGF1(digest), digest.digest_size)
            return self.private.sign(message, pss, digest)
        return self.private.sign(message, padding.PKCS1v15(), digest)


def _keys() -> dict[str, Key]:
    return {name: Key.new(f"key-{name.lower()}", name) for name in ASYMMETRIC}


@dataclass(frozen=True)
class Forge:
    issuer: str
    audience: str
    algorithm: str  # what an ordinary token is signed with
    token_type: str
    subject_claim: str = "sub"
    caller: str = "recorded-caller"
    unknown: str = "unrecorded-caller"
    ended: str = "ended-caller"
    other_audience: str = "https://another.invalid"
    keys: Mapping[str, Key] = field(default_factory=_keys)  # one for each algorithm, all published
    encrypting: Key = field(default_factory=lambda: Key.new("encrypts", "RS256"))
    began: int = field(default_factory=lambda: int(time.time()))

    @staticmethod
    def for_port(
        port: SignIn, issuer: str, audience: str, keys: Mapping[str, Key] | None = None
    ) -> Forge:
        """Its ordinary token is the first form the declaration names."""
        named = [a for a in port.algorithms if a in ASYMMETRIC]
        return Forge(
            issuer,
            audience,
            (named or ["RS256"])[0],
            port.token_types[0],
            port.subject_claim,
            keys=keys or _keys(),
        )

    @cached_property
    def _strangers(self) -> dict[str, Key]:
        return {}

    def stranger(self, algorithm: str | None = None) -> Key:
        """A key nobody published, of the same kind and under the name of one that is."""
        algorithm = algorithm or self.algorithm
        if algorithm not in self._strangers:
            self._strangers[algorithm] = Key.new(self.keys[algorithm].name, algorithm)
        return self._strangers[algorithm]

    def published(self) -> Doc:
        """The issuer's key set."""
        return {"keys": [*(k.jwk() for k in self.keys.values()), self.encrypting.jwk("enc")]}

    def at(self, seconds: int) -> int:
        return self.began + seconds

    def _claims(self) -> Doc:
        now = self.began
        return {
            "iss": self.issuer,
            "aud": self.audience,
            self.subject_claim: self.caller,
            "iat": now,
            "exp": now + LIFE_SECONDS,
            "client_id": "probe",
            "jti": "probe-1",
        }

    def token(
        self,
        header: Mapping[str, Any] | None = None,
        key: Key | None = None,
        *,
        algorithm: str | None = None,
        **claims: Any,
    ) -> str:
        """An ordinary token with the given members changed; None takes one out."""
        algorithm = algorithm or self.algorithm
        named = self.keys[algorithm]
        head = {"alg": algorithm, "kid": named.name, "typ": self.token_type, **(header or {})}
        signer = key or named
        if isinstance(signer.private, rsa.RSAPrivateKey) != (algorithm[0] in "RP"):
            head["alg"] = algorithm = signer.algorithm
        body = {k: v for k, v in {**self._claims(), **claims}.items() if v is not None}
        message = f"{_json({k: v for k, v in head.items() if v is not None})}.{_json(body)}"
        return f"{message}.{encoded(signer.sign(message.encode(), algorithm))}"

    def without(self, claim: str) -> str:
        return self.token(**{claim: None})

    def about(self, caller: Any) -> str:
        """A genuine token about this caller."""
        return self.token(**{self.subject_claim: caller})

    def _parts(self) -> list[str]:
        return self.token().split(".")

    # ── without a signature that counts ──────────────────────────────────────

    def unsigned(self) -> str:
        head = {"alg": "none", "kid": self.keys[self.algorithm].name, "typ": self.token_type}
        return f"{_json(head)}.{self._parts()[1]}."

    def cut_signature(self) -> str:
        head, body, _ = self._parts()
        return f"{head}.{body}."

    def changed_signature(self, algorithm: str) -> str:
        """Changed in its middle: the end of an encoded value can carry bits that count for
        nothing."""
        head, body, signature = self.token(algorithm=algorithm).split(".")
        at = len(signature) // 2
        other = "B" if signature[at] == "A" else "A"
        return f"{head}.{body}.{signature[:at]}{other}{signature[at + 1 :]}"

    def changed_claims(self) -> str:
        head, _, signature = self._parts()
        return f"{head}.{_json({**self._claims(), 'jti': 'another'})}.{signature}"

    def changed_header(self) -> str:
        _, body, signature = self._parts()
        head = {"alg": self.algorithm, "kid": self.keys[self.algorithm].name}
        return f"{_json({**head, 'typ': self.token_type, 'x': 1})}.{body}.{signature}"

    def headed(self, **header: Any) -> str:
        _, body, signature = self._parts()
        head = {"kid": self.keys[self.algorithm].name, "typ": self.token_type, **header}
        return f"{_json(head)}.{body}.{signature}"

    def json_form(self) -> str:
        head, body, signature = self._parts()
        return json.dumps({"payload": body, "protected": head, "signature": signature})

    # ── with a key that does not count ───────────────────────────────────────

    def own_key_in_header(self) -> str:
        return self.token({"jwk": self.stranger().jwk()}, self.stranger())

    def own_key_by_address(self) -> str:
        place = f"{self.issuer}{STRANGER_PATH}"
        return self.token({"jku": place}, self.stranger())

    def by_encryption_key(self) -> str:
        return self.token({"kid": self.encrypting.name}, self.encrypting)

    def crossed(self) -> str:
        """The key of one algorithm, and a genuine signature of it by another."""
        other = {"R": "PS256", "P": "RS256"}.get(self.algorithm[0])
        if other is None:  # a curve has one algorithm, so the name of another key is given
            return self.token({"kid": self.keys["RS256"].name})
        named = self.keys[self.algorithm]
        return self.token({"kid": named.name}, named, algorithm=other)

    def symmetric(self, secret: bytes) -> str:
        head = {"alg": "HS256", "kid": self._rsa().name, "typ": self.token_type}
        message = f"{_json(head)}.{self._parts()[1]}"
        mac = hmac.new(secret, message.encode(), hashlib.sha256).digest()
        return f"{message}.{encoded(mac)}"

    def _rsa(self) -> Key:
        named = self.keys[self.algorithm]
        return named if isinstance(named.private, rsa.RSAPrivateKey) else self.keys["RS256"]

    def public_pem(self) -> bytes:
        return (
            self._rsa()
            .private.public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )

    def public_jwk(self) -> bytes:
        return json.dumps(self._rsa().jwk()).encode()

    def public_number(self) -> bytes:
        return str(self._rsa().jwk()["n"]).encode()


STRANGER_PATH: Final = "stranger"
