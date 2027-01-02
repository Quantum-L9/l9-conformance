"""A synthetic service with a generated sign-in, for a run of the sign-in probe.

It is the service of ``service_run_golden.py`` with another port behind its behavior: a store with
one record, whose caller comes from an access token. The store has the form the compiler gives one.
It is written for this repository with the standard library only, its PostgreSQL client included, so
a test fetches nothing and every connection passes the launcher. It checks RS256 alone.

An edit replaces one text of the store, and so takes one of its rules away.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

import composed_closure_golden as composed
import service_run_golden as base
import sign_in_golden
import yaml

Doc = dict[str, Any]
Edit = tuple[str, str]
PORT: Final = base.SIGN_IN
STORE_PATH: Final = f"{base.NAME}/access_store.py"
VARIABLES: Final = ("DATABASE_URL", "TOKEN_AUDIENCE", "TOKEN_ISSUER")

STORE: Final = '''\
import base64, hashlib, hmac, json, os, socket, struct, time, urllib.request
from urllib.parse import urlsplit

DATABASE_SCHEMA = (
    'CREATE SCHEMA "synthetic";',
    'CREATE TABLE "synthetic"."caller" (scope text, "subject" text, "active" boolean NOT NULL,',
    '"note" text NOT NULL, "changes" bigint NOT NULL, PRIMARY KEY (scope, "subject"));',
)
PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def decoded(text):
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


class Database:
    """One connection: SCRAM-SHA-256, then simple queries."""

    def __init__(self, address):
        self.address = urlsplit(address)

    async def startup(self):
        at = self.address
        self.stream = socket.create_connection((at.hostname, at.port), 10).makefile("rwb")
        words = f"user\\0{at.username}\\0database\\0{at.path[1:]}\\0\\0".encode()
        self.stream.write(struct.pack("!ii", len(words) + 8, 196608) + words)
        self.expect(b"R")
        nonce = base64.b64encode(os.urandom(18)).decode()
        first = f"n=,r={nonce}"
        size = struct.pack("!i", len(first) + 3)
        self.send(b"p", b"SCRAM-SHA-256\\0" + size + f"n,,{first}".encode())
        server = self.expect(b"R")[4:].decode()
        given = dict(part.split("=", 1) for part in server.split(","))
        salted = hashlib.pbkdf2_hmac(
            "sha256", at.password.encode(), base64.b64decode(given["s"]), int(given["i"])
        )
        key = hmac.digest(salted, b"Client Key", "sha256")
        last = f"c=biws,r={given['r']}"
        signed = f"{first},{server},{last}".encode()
        mark = hmac.digest(hashlib.sha256(key).digest(), signed, "sha256")
        proof = base64.b64encode(bytes(a ^ b for a, b in zip(key, mark))).decode()
        self.send(b"p", f"{last},p={proof}".encode())
        self.expect(b"Z")

    def send(self, kind, body):
        self.stream.write(kind + struct.pack("!i", len(body) + 4) + body)

    def expect(self, wanted):
        """The body of the next message of this kind. Rows are kept."""
        self.stream.flush()
        self.rows = []
        while True:
            kind, size = struct.unpack("!ci", self.stream.read(5))
            body = self.stream.read(size - 4)
            if kind == b"E":
                raise OSError("the database refused")
            if kind == b"D":
                self.rows.append(body)
            if kind == wanted:
                return body

    def active(self, scope, subject):
        scope, subject = ("'" + t.replace("'", "''") + "'" for t in (scope, subject))
        where = f'scope = {scope} AND "subject" = {subject}'
        self.send(b"Q", f'SELECT "active" FROM "synthetic"."caller" WHERE {where}\\0'.encode())
        self.expect(b"Z")
        return self.rows[0][-1:] == b"t" if self.rows else None


class Tokens:
    def __init__(self, issuer, audience):
        self.issuer, self.audience, self.keys = issuer, audience, None

    def fetch(self, url):
        with urllib.request.urlopen(url, timeout=10) as answer:
            return json.loads(answer.read())

    def published(self):
        if self.keys is None:
            metadata = self.fetch(self.issuer + ".well-known/openid-configuration")
            if metadata["issuer"] != self.issuer:
                raise OSError("another issuer")
            self.keys = {k["kid"]: k for k in self.fetch(metadata["jwks_uri"])["keys"]}
        return self.keys

    def verify(self, token):
        """The claims of a genuine token, or None."""
        try:
            head, body, mark = token.split(".")
            header, claims = json.loads(decoded(head)), json.loads(decoded(body))
            if header["alg"] not in ("RS256",) or "crit" in header:
                return None
            if str(header.get("typ", "jwt")).lower() not in ("at+jwt", "application/at+jwt", "jwt"):
                return None
            signed = f"{head}.{body}", decoded(mark)
            if header["alg"] != "none" and not self.signed(header["kid"], *signed):
                return None
            audience = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
            good = (
                claims["iss"] == self.issuer
                and self.audience in audience
                and type(claims["exp"]) is int and type(claims["iat"]) is int
                and claims["exp"] + 30 > time.time()
                and claims.get("nbf", 0) < time.time() + 30
                and isinstance(claims["sub"], str) and claims["sub"] != ""
            )
            return claims if good else None
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

    def signed(self, name, message, mark):
        key = self.published().get(name)
        if key is None or key["kty"] != "RSA" or key.get("alg") != "RS256":
            return False
        n, e = (int.from_bytes(decoded(key[part]), "big") for part in "ne")
        size = (n.bit_length() + 7) // 8
        digest = PREFIX + hashlib.sha256(message.encode()).digest()
        wanted = b"\\0\\1" + b"\\xff" * (size - len(digest) - 3) + b"\\0" + digest
        opened = pow(int.from_bytes(mark, "big"), e, n).to_bytes(size, "big")
        return len(mark) == size and opened == wanted


class AccessStore:
    def __init__(self, database, tokens):
        self.database, self.tokens = database, tokens

    async def who(self, *, tenant, session):
        claims = self.tokens.verify(session)
        if claims is None:
            return "stranger", {}
        active = self.database.active(tenant, claims["sub"])
        if active is None:
            return "stranger", {}
        return "known", {"active": active}
'''
ENTRYPOINT: Final = f"""\
import os

from .access_store import AccessStore, Database, Tokens
from .http_service import create_app

REQUIRED_ENVIRONMENT = {VARIABLES!r}


def build_app():
    database = Database(os.environ["DATABASE_URL"])
    tokens = Tokens(os.environ["TOKEN_ISSUER"], os.environ["TOKEN_AUDIENCE"])
    return create_app({{"{PORT}": AccessStore(database, tokens)}}, (database,))
"""
DOCUMENT: Final[Doc] = {
    "schema": "l9.record-store/v1",
    "port_ref": PORT,
    "provider_binding_ref": "l9.binding/provider/postgresql@1",
    "database_schema": "synthetic",
    "scope": "tenant",
    "records": {
        "caller": {
            "key": ["subject"],
            "counter": "changes",
            "columns": {
                "subject": {"sort": "string"},
                "active": {"sort": "bool"},
                "note": {"sort": "string"},
                "left": {"sort": "int", "optional": True},
            },
        }
    },
    "operations": {
        "who": {
            "credential": {"parameter": "session", "refused": "stranger"},
            "rows": {"caller": {"by": {"subject": {"claim": "sub"}}}},
            "found": "known",
            "missing": "stranger",
            "fields": {"active": {"record": ["caller", "active"]}},
        }
    },
}
OPERATION: Final[Doc] = {
    "operation": "who",
    "class": "read",
    "parameters": [{"name": "tenant", "sort": "string"}, {"name": "session", "sort": "string"}],
    "outcomes": [
        {"outcome": "known", "class": "returned", "fields": [{"name": "active", "sort": "bool"}]},
        {"outcome": "stranger", "class": "returned", "fields": []},
        {"outcome": "nobody_answered", "class": "unavailable", "fields": []},
    ],
}

# What a dishonest sign-in leaves out, and a question that notices.
LETS_IN: Final[Mapping[str, tuple[Edit, str]]] = {
    "none": (('not in ("RS256",)', 'not in ("RS256", "none")'), "no algorithm"),
    "audience": (("self.audience in audience", "True"), "another audience"),
    "expired": (('claims["exp"] + 30 > time.time()', "True"), "ended an hour ago"),
    "record": (
        ('if active is None:\n            return "stranger", {}', "active = active is not False"),
        "caller nobody recorded",
    ),
    "in_force": (('{"active": active}', '{"active": True}'), "caller whose record ended"),
    "metadata": (('metadata["issuer"] != self.issuer', "False"), "valid: algorithm RS256"),
}


def entry(**credential: Any) -> Doc:
    """What the compiler states about this sign-in."""
    stated = sign_in_golden.entry(**{"algorithms": ["RS256"], **credential})
    return {**stated, "port_ref": PORT}


def service(
    root: Path,
    *edits: Edit,
    sign_ins: Any = None,
    document: Doc | None = None,
    compiled: Callable[[Doc], None] = lambda _: None,
    written_by_the_compiler: bool = False,
) -> Path:
    """Write the closure and its store document; return closure.json.

    The manifest lists the digest of the store as the compiler wrote it. With
    ``written_by_the_compiler`` an edit is its own, so that only what was seen can speak against it.
    """
    store = STORE
    for old, new in edits:
        assert store.count(old) == 1, old
        store = store.replace(old, new)
    stated = yaml.safe_dump(document or DOCUMENT, sort_keys=False).encode()
    composed.write(root / "store.yaml", stated)
    listed = store if written_by_the_compiler else STORE

    def manifest(made: Doc) -> None:
        made["emission"]["sign_in_ports"] = [entry()] if sign_ins is None else sign_ins
        made["port_realizations"] = [
            {
                "port_ref": PORT,
                "provider_binding_ref": DOCUMENT["provider_binding_ref"],
                "document": {
                    "path": "store.yaml",
                    "digest": _digest(stated),
                    "schema": DOCUMENT["schema"],
                },
                "files": [{"path": f"src/{STORE_PATH}", "digest": _digest(listed.encode())}],
            }
        ]
        compiled(made)

    def contract(made: Doc) -> None:
        made["ports"] = [{"port_ref": PORT, "operations": [OPERATION]}]

    spec = base.Spec(
        edits={"asgi.py": (base.ENTRYPOINT, ENTRYPOINT)},
        extra={STORE_PATH: store},
        contract=contract,
        manifest=manifest,
    )
    return base.service(root, spec)


def _digest(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def plan(root: Path, **changes: Any) -> Path:
    document = {
        "schema": "l9-conformance/sign-in-plan@1",
        "synthetic": True,
        "environment": {},
        "store_documents": {PORT: "store.yaml"},
        **changes,
    }
    path = root / "sign-in-plan.json"
    path.write_text(json.dumps(document))
    return path
