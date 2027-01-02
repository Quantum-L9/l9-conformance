"""The PostgreSQL the probe starts: on this machine only, empty, and gone with the run.

It listens on 127.0.0.1 and asks every role for a password made for the run. Three roles: the
server's own, one that owns the tables and writes the records, and one for the service, which row
security binds.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from l9_conformance.service.run_probe import (
    INTERRUPTION,
    START_ATTEMPTS,
    Stopped,
    _free_port,  # pyright: ignore[reportPrivateUsage]
)

PROGRAMS: Final = ("initdb", "postgres", "psql")
WHERE: Final = Path("/usr/lib/postgresql")
DIRECTORY_VARIABLE: Final = "L9_POSTGRES_BIN"
USERS: Final = ("postgres", "nobody")  # who runs the server when the probe runs as root
SECONDS: Final = 60.0
POLL_SECONDS: Final = 0.05
ADMIN, OWNER, SERVICE = "postgres", "l9_owner", "l9_service"


def binaries() -> Path:
    """Where the programs of one installation are: the named place, the path, or the newest."""
    named, on_path = os.environ.get(DIRECTORY_VARIABLE), shutil.which("initdb")
    versions = [p for p in WHERE.glob("*/bin") if p.parent.name.isdigit()]
    places = [Path(named)] if named else []
    if not named:
        places += [Path(on_path).resolve().parent] if on_path else []
        places += sorted(versions, key=lambda p: int(p.parent.name), reverse=True)
    for place in places:
        if all((place / program).is_file() for program in PROGRAMS):
            return place
    raise Stopped("database", "PostgreSQL is not installed here")


def _user() -> str | None:
    """PostgreSQL does not run as root."""
    if os.geteuid() != 0:
        return None
    import pwd

    known = {entry.pw_name for entry in pwd.getpwall()}
    return next((name for name in USERS if name in known), None)


@dataclass(frozen=True)
class Database:
    programs: Path
    home: Path
    port: int
    passwords: dict[str, str] = field(
        default_factory=lambda: {r: secrets.token_hex(16) for r in (ADMIN, OWNER, SERVICE)}
    )

    @property
    def version(self) -> str:
        said = subprocess.run(
            [str(self.programs / "postgres"), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        found = re.search(r"\d+(?:\.\d+)*", said.stdout)
        return found[0] if found else "unknown"

    def address(self) -> str:
        """What the service gets. It holds a password."""
        who = f"{SERVICE}:{self.passwords[SERVICE]}"
        return f"postgresql://{who}@127.0.0.1:{self.port}/postgres"

    def accepts(self, role: str, statements: str) -> bool:
        """Whether the server did all of it, in one transaction. Why not goes to stderr only."""
        # After -c a text that begins with no backslash goes to the server as it is.
        command = [str(self.programs / "psql"), "-X", "-q", "-h", "127.0.0.1", "-p"]
        command += [str(self.port), "-U", role, "-d", "postgres", "-c"]
        try:
            done = subprocess.run(
                [*command, f"SET client_encoding = 'UTF8'; {statements}"],
                env={"PGPASSWORD": self.passwords[role], "PGCONNECT_TIMEOUT": "5", "HOME": "/"},
                capture_output=True,
                text=True,
                errors="replace",
                timeout=SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False
        if done.returncode != 0 and role == OWNER:
            print(f"database: {done.stderr}", file=sys.stderr)
        return done.returncode == 0

    def make_roles(self) -> bool:
        return self.accepts(
            ADMIN,
            f"CREATE ROLE {OWNER} LOGIN BYPASSRLS PASSWORD '{self.passwords[OWNER]}';"
            f"CREATE ROLE {SERVICE} LOGIN PASSWORD '{self.passwords[SERVICE]}';"
            f"GRANT CREATE ON DATABASE postgres TO {OWNER};",
        )

    def holds(self, schema: str | None) -> bool:
        """Make the tables of a store and let the service use them."""
        return (
            bool(schema)
            and self.accepts(OWNER, str(schema))
            and self.accepts(
                OWNER,
                f"""DO $$ DECLARE made text; BEGIN
            FOR made IN SELECT nspname FROM pg_namespace WHERE nspowner = '{OWNER}'::regrole LOOP
              EXECUTE format('GRANT USAGE ON SCHEMA %I TO {SERVICE}', made);
              EXECUTE format('GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA %I TO {SERVICE}',
                             made);
            END LOOP; END $$;""",
            )
        )

    def records(self, statements: list[str]) -> bool:
        """Two rows of a store can need the same record, which is written once."""
        return self.accepts(OWNER, "".join(dict.fromkeys(statements)))


def _verifier(password: str) -> str:
    """What PostgreSQL keeps of a password (RFC 5803), so that no file holds the password itself."""
    salt, rounds = secrets.token_bytes(16), 4096
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    client, server = (hmac.digest(salted, key, "sha256") for key in (b"Client Key", b"Server Key"))
    stored = hashlib.sha256(client).digest()
    said = (base64.b64encode(part).decode() for part in (salt, stored, server))
    return "SCRAM-SHA-256${}:{}${}:{}".format(rounds, *said)


@contextmanager
def started() -> Generator[Database]:
    """An empty server with its roles, stopped and removed when the block is left."""
    programs, user = binaries(), _user()
    if os.geteuid() == 0 and user is None:
        raise Stopped("database", "PostgreSQL did not start")  # nobody here may run it
    home = Path(tempfile.mkdtemp(prefix="l9-sign-in-database-"))
    try:
        made = Database(programs, home, 0)
        word = home / "password"
        word.touch(0o600)
        word.write_text(_verifier(made.passwords[ADMIN]))
        if user:
            for path in (home, word):
                shutil.chown(path, user)
        _initialised(made, word, user)
        for _ in range(START_ATTEMPTS):
            server = Database(programs, home, _free_port(), made.passwords)
            command = [str(programs / "postgres"), "-D", str(home / "data")]
            command += ["-p", str(server.port), "-c", "listen_addresses=127.0.0.1"]
            command += ["-c", "unix_socket_directories=", "-c", "fsync=off"]
            command += ["-c", "logging_collector=off"]
            child = _begin(command, home, "", user)
            try:
                if _answers(server, child):
                    yield server
                    return
            finally:
                _stop(child)
        raise Stopped("database", "PostgreSQL did not start")
    finally:
        shutil.rmtree(home, ignore_errors=True)


def _begin(command: list[str], home: Path, path: str, user: str | None) -> subprocess.Popen[bytes]:
    try:
        return INTERRUPTION.start(command, home, {"PATH": path}, user)
    except OSError as exc:  # the user it runs as may not reach the program
        raise Stopped("database", "PostgreSQL did not start") from exc


def _initialised(made: Database, word: Path, user: str | None) -> None:
    command = [str(made.programs / "initdb"), "-D", str(made.home / "data"), "-U", ADMIN]
    command += ["-A", "scram-sha-256", "--pwfile", str(word), "-E", "UTF8", "--locale=C"]
    child = _begin([*command, "--no-sync"], made.home, "/usr/bin:/bin", user)
    try:
        code = child.wait(SECONDS)
    except subprocess.TimeoutExpired:
        code = None
    finally:
        INTERRUPTION.stop(child)
    if code != 0:
        raise Stopped("database", "PostgreSQL did not start")


def _answers(server: Database, child: subprocess.Popen[bytes]) -> bool:
    began = time.monotonic()
    while child.poll() is None and time.monotonic() - began < SECONDS:
        # Only the server of this run knows the password.
        if server.accepts(ADMIN, "SELECT 1;"):
            return server.make_roles()
        time.sleep(POLL_SECONDS)
    return False


def _stop(child: subprocess.Popen[bytes]) -> None:
    """At once, and told so that it clears up after itself."""
    if child.poll() is None:
        child.send_signal(signal.SIGQUIT)
        with suppress(subprocess.TimeoutExpired):
            child.wait(10)
    INTERRUPTION.stop(child)
