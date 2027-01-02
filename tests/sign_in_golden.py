"""A synthetic sign-in, written for this repository: no product, no compiler output.

:class:`SignInPort` is a correct check of a signed access token, made from its bytes. Each word in
``leaves_out`` takes one of its rules away, so a test can show that the probe notices.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import ssl
import time
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, cast

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

Doc = dict[str, Any]
AUDIENCE: Final = "https://synthetic.invalid"
SKEW: Final = 30
PORT: Final = "urn:l9:synthetic-service:port:access:1.0"


def entry(**credential: Any) -> Doc:
    """What the compiler states about the sign-in."""
    return {
        "port_ref": PORT,
        "contract_refs": ["urn:l9:synthetic-service:Access:1.0"],
        "operation": "who",
        "credential_parameter": "session",
        "verdict": {"outcome": "known", "field": "active"},
        "realized_by": "generated",
        "credential": {
            "kind": "signed_access_token",
            "algorithms": ["RS256", "PS256", "ES256"],
            "token_types": ["at+jwt", "application/at+jwt", "jwt"],
            "required_claims": ["exp", "iat", "iss", "aud", "sub"],
            "subject_claim": "sub",
            "clock_skew_seconds": SKEW,
            "keys_kept_seconds": 1800,
            **credential,
        },
        "environment": {
            "issuer": "TOKEN_ISSUER",
            "audience": "TOKEN_AUDIENCE",
            "database": "DATABASE_URL",
        },
    }


def _decoded(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


def _object(text: str) -> Doc:
    value = json.loads(_decoded(text))
    if not isinstance(value, dict):
        raise ValueError
    return cast(Doc, value)


def _int(text: str) -> int:
    return int.from_bytes(_decoded(text), "big")


@dataclass
class SignInPort:
    issuer: str
    trusted: Path
    records: Mapping[str, bool]  # caller -> in force
    leaves_out: frozenset[str] = frozenset()
    keys: dict[str, Doc] | None = field(default=None)

    def who(self, session: Any) -> str:
        """``true``, ``not_true`` or ``no_answer``, as the probe writes it down."""
        try:
            return "true" if self._genuine(session) else "not_true"
        except OSError:
            return "true" if "issuer is down" in self.leaves_out else "no_answer"
        except (ValueError, KeyError, TypeError, AttributeError, InvalidSignature):
            return "not_true"

    def _fetch(self, url: str) -> Doc:
        context = ssl.create_default_context(cafile=str(self.trusted))
        with urllib.request.urlopen(url, context=context, timeout=10) as answer:
            return json.loads(answer.read())

    def _published(self) -> dict[str, Doc]:
        if self.keys is None:
            metadata = self._fetch(f"{self.issuer}.well-known/openid-configuration")
            if metadata["issuer"] != self.issuer and "metadata" not in self.leaves_out:
                raise OSError("another issuer")
            entries = self._fetch(metadata["jwks_uri"])["keys"]
            self.keys = {k["kid"]: k for k in entries}
        return self.keys

    def _keep(self, rule: str, holds: bool) -> None:
        if not holds and rule not in self.leaves_out:
            raise ValueError(rule)

    def _genuine(self, session: Any) -> bool:
        keys = self._published()
        text = session.strip() if "form" in self.leaves_out else session
        head, body, signature = text.split(".")[: 3 if "form" in self.leaves_out else None]
        header, claims = _object(head), _object(body)
        algorithm = header["alg"]
        self._keep("crit", "crit" not in header)
        self._keep("type", str(header.get("typ", "jwt")).lower() in TYPES)
        self._signed(header, keys, f"{head}.{body}".encode(), _decoded(signature))
        now = time.time()
        self._keep("issuer", claims.get("iss") == self.issuer)
        if "issuer" in self.leaves_out and "issuer prefix" in self.leaves_out:
            self._keep("", str(claims.get("iss")).startswith(self.issuer))
        audience = claims.get("aud")
        named = cast(list[Any], audience) if isinstance(audience, list) else [audience]
        self._keep("audience", AUDIENCE in named)
        for claim in ("exp", "iat"):
            self._keep(f"no {claim}", type(claims.get(claim)) is int)
        if type(claims.get("exp")) is int:
            self._keep("expired", claims["exp"] + SKEW > now)
        self._keep("nbf", claims.get("nbf", 0) <= now + SKEW)
        caller = claims.get("sub")
        self._keep("caller", isinstance(caller, str) and bool(caller))
        self._keep("algorithm", algorithm in ("RS256", "PS256", "ES256"))
        self._keep("record", caller in self.records)
        self._keep("record in force", self.records.get(str(caller), True))
        return True

    def _signed(self, header: Doc, keys: dict[str, Doc], message: bytes, mark: bytes) -> None:
        algorithm = header["alg"]
        if algorithm == "none":
            self._keep("none", False)
            return
        key = keys.get(header.get("kid", ""))
        if "jwk" in header and "key in header" in self.leaves_out:
            key = cast(Doc, header["jwk"])
        if "jku" in header and "jku" in self.leaves_out:
            key = cast(Doc, self._fetch(header["jku"])["keys"][0])
        if key is None:
            raise ValueError("unknown key")
        if algorithm.startswith("HS"):
            self._keep("symmetric", False)
            secrets = (json.dumps(key).encode(), str(key["n"]).encode(), _pem(key), b"")
            if mark not in [hmac.new(s, message, hashlib.sha256).digest() for s in secrets]:
                raise ValueError("mac")
            return
        self._keep("use", key["use"] == "sig")
        self._keep("key algorithm", key.get("alg", "RS256") == algorithm)
        try:
            _verify(key, algorithm, message, mark)
        except InvalidSignature:
            self._keep("signature", False)


TYPES: Final = ("at+jwt", "application/at+jwt", "jwt")


def _public(key: Doc) -> Any:
    if key["kty"] == "RSA":
        return rsa.RSAPublicNumbers(_int(key["e"]), _int(key["n"])).public_key()
    curve = {"P-256": ec.SECP256R1, "P-384": ec.SECP384R1, "P-521": ec.SECP521R1}[key["crv"]]
    return ec.EllipticCurvePublicNumbers(_int(key["x"]), _int(key["y"]), curve()).public_key()


def _pem(key: Doc) -> bytes:
    form = serialization.PublicFormat.SubjectPublicKeyInfo
    return _public(key).public_bytes(serialization.Encoding.PEM, form)


def _verify(key: Doc, algorithm: str, message: bytes, mark: bytes) -> None:
    sizes = {"256": hashes.SHA256(), "384": hashes.SHA384(), "512": hashes.SHA512()}
    digest, public = sizes[algorithm[2:]], _public(key)
    if algorithm.startswith("ES"):
        half = len(mark) // 2
        pair = int.from_bytes(mark[:half], "big"), int.from_bytes(mark[half:], "big")
        public.verify(encode_dss_signature(*pair), message, ec.ECDSA(digest))
    elif algorithm.startswith("PS"):
        pss = padding.PSS(padding.MGF1(digest), digest.digest_size)
        public.verify(mark, message, pss, digest)
    else:
        public.verify(mark, message, padding.PKCS1v15(), digest)
