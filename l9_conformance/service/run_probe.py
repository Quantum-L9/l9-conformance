"""Install a closure's service, start it, ask it, stop it, and write what was seen.

    python -m l9_conformance.service.run_probe <closure.json> <plan.json> <evidence.json>

Run outside the fixture harness. The closure is verified first. The joined tree is the package's
tree with the bound subject over its import root. Distributions of the package's ``uv.lock`` are
installed by hash and as wheels only; the consumed packages and the joined tree are built from their
bound bytes. The process gets the environment variables its entrypoint requires and no other.

The evidence holds no verdict, no address and no value of the environment or of a credential. It
holds no text an installer or the service wrote either: the reasons come from a closed list. What
the installer said goes to stderr. The three ends of each rule follow from the evidence and the
closure (:mod:`l9_conformance.service.rules`); the command prints them after the evidence file's
sha256. Told to end by a signal, the command stops the service first.

It runs the service's code, so run it where that code may run. It needs ``uv``, and ``setuptools``
in the interpreter that runs it, and a ``/proc`` that shows which process listens on a port. It
refuses, writing no evidence, where one is missing.
"""

from __future__ import annotations

import argparse
import ctypes
import http.client
import importlib.util
import json
import os
import pwd
import re
import resource
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import IO, Any, Final, cast

from packaging.specifiers import SpecifierSet

from l9_conformance import closure, node_artifact
from l9_conformance.composed.composition import CompositionRefused
from l9_conformance.digests import file_set_digest, sha256_file
from l9_conformance.service import coherence, rules
from l9_conformance.service.coherence import SERVER
from l9_conformance.service.declared import (
    HEALTH,
    LOCK,
    READY,
    Declared,
    NotAService,
    canonical_name,
    distribution,
    is_complete,
    load,
)

PRODUCER_ID: Final = "l9-conformance/service-run-probe@1"
EVIDENCE_SCHEMA: Final = "l9-conformance/service-run-evidence@1"
PLAN_SCHEMA: Final = "l9-conformance/service-run-plan@1"
SERVICE_DIR: Final = Path(__file__).resolve().parent
LAUNCHER: Final = SERVICE_DIR / "launcher.py"
PROC: Final = Path("/proc")
TCP: Final = PROC / "self/net/tcp"
LISTENING: Final = "0A"
# 127.0.0.1 and the wildcard, as the kernel writes them
HERE: Final = (f"{int.from_bytes(bytes([127, 0, 0, 1]), sys.byteorder):08X}", "0" * 8)
INSTALL_SECONDS: Final = 600
START_SECONDS: Final = 60.0
STOP_SECONDS: Final = 30.0  # the grace the compiler's deployment gives a container
ANSWER_SECONDS: Final = 30.0
LOOK_SECONDS: Final = 2.0  # while it starts
POLL_SECONDS: Final = 0.05
GRACE_SECONDS: Final = 10.0  # for what has to clear up after itself when the command is told to end
ADOPTS: Final = 36  # PR_SET_CHILD_SUBREAPER of prctl(2)
GONE_SECONDS: Final = 5.0  # a killed process is gone at once, unless the machine is very busy
START_ATTEMPTS: Final = 3
FREE_BYTES: Final = 16 * 1024 * 1024
# Said instead of a text the service wrote
ANOTHER: Final = "<another>"
UNDECLARED: Final = "<undeclared>"
METHODS: Final = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT")
# What fetching the locked distributions may take from the caller. No credential is among them.
_FETCH_ENV: Final = (
    *("PATH", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy"),
    *("SSL_CERT_FILE", "SSL_CERT_DIR", "UV_SYSTEM_CERTS", "UV_NATIVE_TLS"),
)

# One line of what uv writes out of a lock: a distribution and its exact version.
_REQUIRED: Final = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)", re.MULTILINE)
_LOOK: Final = """
import hashlib, json, pathlib, sys, sysconfig
from importlib import metadata
site = pathlib.Path(sysconfig.get_path("purelib", "venv", {"base": sys.argv[2]}))
def sha(p): return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
print(json.dumps({
    "distributions": sorted(({"name": d.metadata["Name"], "version": d.version}
        for d in metadata.distributions(path=[str(site)])), key=lambda d: d["name"]),
    "files": [[{"path": p.relative_to(site).as_posix(), "sha256": sha(p)} for n in tops
        for p in sorted([site / n, *(site / n).rglob("*")]) if p.is_file()]
        for tops in json.loads(sys.argv[1])],
    "native_files": sum(1 for p in site.rglob("*")
        if {".so", ".pyd", ".dylib"}.intersection(p.suffixes)),
}))
"""

Doc = dict[str, Any]


class ProbeRefused(ValueError):
    """Nothing can be observed here, or the plan is not one. Nothing is written."""


class Stopped(Exception):
    """The run cannot go on, for a reason that says nothing about the service."""

    def __init__(self, step: str, reason: str, about: str | None = None) -> None:
        super().__init__(reason)
        # The schema lists every step and reason. ``about`` is a word of the closure.
        self.record = {"step": step, "reason": reason, "about": about}


class InstallFailed(Exception):
    """The bound bytes do not install."""

    def __init__(self, step: str, reason: str, about: str | None = None) -> None:
        super().__init__(reason)
        self.record = {"step": step, "reason": reason, "about": about}


def validate(document: Any, schema: str, what: str) -> None:
    if problem := coherence.form(document, schema):
        raise ProbeRefused(f"{what} is not valid at {problem[0]} ({problem[1]})")


@dataclass(frozen=True)
class Plan:
    synthetic: bool
    environment: Mapping[str, str]
    valid_requests: Mapping[str, tuple[str, str]]

    @staticmethod
    def read(path: Path, declared: Declared) -> Plan:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProbeRefused(f"the plan cannot be read: {type(exc).__name__}") from exc
        validate(document, "service-run-plan-1.schema.json", "the plan")
        environment = cast(dict[str, str], document["environment"])
        if extra := sorted(set(environment) - set(declared.required_environment)):
            raise ProbeRefused(f"the plan gives {extra}, which the entrypoint does not require")
        requests = {s: (r["case"], r["call"]) for s, r in document["valid_requests"].items()}
        for surface, case in requests.items():
            if surface not in {s.id for s in declared.surfaces}:
                raise ProbeRefused(f"the plan names the surface {surface}, which is not declared")
            found = declared.cases.get(case)
            if found is None or found[0] != surface:
                raise ProbeRefused(f"no bound case {case[0]} calls {surface} in {case[1]}")
        return Plan(document["synthetic"], environment, requests)


def require_tools() -> str:
    uv = shutil.which("uv")
    if uv is None:
        raise ProbeRefused("uv is not installed here; the lock is installed with it")
    if importlib.util.find_spec("setuptools") is None:
        raise ProbeRefused(f"setuptools is not installed in {sys.executable}; packages need it")
    if not TCP.is_file():
        raise ProbeRefused(f"{TCP} is not here; it shows which process answers on a port")
    return uv


# ── installing ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Installer:
    uv: str
    work: Path

    def run(self, step: str, *arguments: str, cwd: Path | None = None) -> bool:
        """Whether it did what it was asked. What it says can hold an address, so it goes to stderr
        and nowhere else."""
        environment = {k: os.environ[k] for k in _FETCH_ENV if k in os.environ}
        environment |= {"HOME": str(self.work), "UV_NO_CONFIG": "1", "UV_NO_CACHE": "1"}
        environment |= {"UV_PYTHON_DOWNLOADS": "never", "UV_NO_PROGRESS": "1"}
        command = [self.uv, *arguments]
        try:
            done = INTERRUPTION.run(command, cwd or self.work, environment, INSTALL_SECONDS)
        except subprocess.TimeoutExpired as exc:
            raise Stopped(step, "no result in the time the run waits") from exc
        if done.returncode < 0:
            raise Stopped(step, "a signal ended the installer")
        if done.returncode != 0 and shutil.disk_usage(self.work).free < FREE_BYTES:
            raise Stopped(step, "the disk is full")
        if done.returncode != 0:
            print(f"{step}: uv ended with {done.returncode}\n{done.stderr}", file=sys.stderr)
        return done.returncode == 0

    def install(self, declared: Declared) -> tuple[Path, Doc]:
        """The interpreter of the new environment, and what is in it."""
        joined = self.work / "joined"
        package = declared.composition.package
        shutil.copytree(declared.composition.package_dir, joined)
        for about in (node_artifact.MANIFEST_REL, node_artifact.COMPILATION_RECEIPT_REL):
            (joined / about).unlink()  # about the package, and not one of its files
        shutil.copytree(
            declared.subject_dir, joined / package.import_root, dirs_exist_ok=True, symlinks=True
        )
        environment = self.work / "environment"
        if not self.run("environment", "venv", "--python", sys.executable, str(environment)):
            raise Stopped("environment", "no environment was made")
        python = environment / "bin" / "python"
        self._locked(declared, joined, python)
        trees = [
            *((c.directory, p.product_ref) for c, p in declared.composition.consumed),
            (joined, declared.product_ref),
        ]
        for i, (tree, product_ref) in enumerate(trees):
            self._built(tree, self.work / f"built-{i}", product_ref, python)
        if not self.run("check", "pip", "check", "--python", str(python)):
            raise InstallFailed("check", "the lock does not hold what is needed")
        return python, self._look(declared, python, environment)

    def _locked(self, declared: Declared, joined: Path, python: Path) -> None:
        requirements = self.work / "locked.txt"
        own = [p.distribution for _, p in declared.composition.consumed]
        read = self.run(
            "lock",
            *("export", "--frozen", "--offline", "--no-dev", "--no-emit-project", "--no-header"),
            *(a for name in own for a in ("--no-emit-package", name)),
            *("--python", str(python), "--output-file", str(requirements)),
            cwd=joined,
        )
        if not read:
            raise Stopped("lock", "this uv does not read the lock")
        text = requirements.read_text(encoding="utf-8")
        if not any(line.strip() and not line.startswith("#") for line in text.splitlines()):
            return
        # Only where these packages come from. A registry that only a consumed package needs is not
        # asked: its bytes are in the closure, and the run may not reach where it was published.
        wanted = {distribution(name, version) for name, version in _REQUIRED.findall(text)}
        registries = declared.registries_of(wanted)
        remote = [r for r in registries if "://" in r]
        local = [str((joined / r).resolve()) for r in registries if "://" not in r]
        index = ["--default-index", remote[0]] if remote else ["--no-index"]
        held = self.run(
            "locked distributions",
            *("pip", "install", "--python", str(python), "--no-deps", "--require-hashes"),
            *("--only-binary", ":all:", "--index-strategy", "unsafe-best-match", *index),
            *(a for r in remote[1:] for a in ("--index", r)),
            *(a for r in local for a in ("--find-links", r)),
            *("--requirements", str(requirements)),
            cwd=joined,
        )
        if not held:
            raise Stopped(
                "locked distributions", "one was not fetched, has no wheel or has another hash"
            )

    def _built(self, tree: Path, out: Path, product_ref: str, python: Path) -> None:
        source = out / "source"
        shutil.copytree(tree, source)
        built = self.run(
            "build",
            *("build", "--wheel", "--offline", "--no-build-isolation", "--python", sys.executable),
            *("--out-dir", str(out), str(source)),
        )
        wheels = sorted(out.glob("*.whl"))
        if not built or len(wheels) != 1:
            raise InstallFailed("build", "the bound bytes give no wheel", product_ref)
        held = self.run(
            "install",
            *("pip", "install", "--python", str(python), "--no-deps", "--no-index", str(wheels[0])),
        )
        if not held:
            raise InstallFailed("install", "the wheel does not install", product_ref)

    def _look(self, declared: Declared, python: Path, environment: Path) -> Doc:
        products = declared.files()
        tops = [sorted({path.partition("/")[0] for path in files}) for files in products.values()]
        # -S: a .pth file of an installed package is code, and nothing watches it here
        command = [str(python), *("-I", "-S", "-B", "-c"), _LOOK, json.dumps(tops)]
        try:
            done = INTERRUPTION.run([*command, str(environment)], self.work, {}, INSTALL_SECONDS)
        except subprocess.TimeoutExpired as exc:
            raise Stopped("look", "no result in the time the run waits") from exc
        if done.returncode != 0:
            raise Stopped("look", "the new environment could not be read")
        seen = json.loads(done.stdout)
        return {
            "distributions": _known(seen["distributions"], declared),
            "packages": [
                {"product_ref": ref, "files": [_named(f, products[ref]) for f in files]}
                for ref, files in zip(products, seen["files"], strict=True)
            ],
            "native_files": seen["native_files"],
        }


def _known(distributions: list[Doc], declared: Declared) -> list[Doc]:
    """The code that builds a package can name one as it likes. What is neither bound nor locked is
    said to be there, and its text is not repeated."""
    known = declared.own_distributions() | declared.locked
    names = {name for name, _ in known}
    found: list[Doc] = []
    for each in distributions:
        name, version = distribution(str(each["name"]), str(each["version"]))
        found.append(
            {
                "name": each["name"] if name in names else ANOTHER,
                "version": each["version"] if (name, version) in known else ANOTHER,
            }
        )
    return found


def _named(file: Doc, bound: Mapping[str, str]) -> Doc:
    return file if file["path"] in bound else {**file, "path": ANOTHER}


# ── the process ──────────────────────────────────────────────────────────────


class Interruption:
    """A signal that ends the command stops what it started first. Between the start of a process
    and its entry here the signal waits, so that none is missed.

    A process is ended with everything it started. ``tell`` is what it is told before that, when it
    has to clear up after itself: a signal, or 0 to let it finish. Then it has some time.
    """

    def __init__(self) -> None:
        self.started: dict[subprocess.Popen[bytes], int | None] = {}
        self.holding = False
        self.waiting: int | None = None
        self.ending = False
        self.mark: int | None = None  # what the processes of this run carry; see _marked

    def start(
        self,
        command: list[str],
        directory: Path,
        environment: Mapping[str, str],
        user: str | None = None,
        tell: int | None = None,
    ) -> subprocess.Popen[bytes]:
        owner = pwd.getpwnam(user) if user else None

        def begin() -> subprocess.Popen[bytes]:
            return subprocess.Popen(
                command,
                cwd=directory,
                env=dict(environment),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                user=owner and owner.pw_uid,
                group=owner and owner.pw_gid,
                extra_groups=[] if owner else None,
            )

        return self._entered(begin, tell)

    def run(
        self, command: list[str], directory: Path, environment: Mapping[str, str], seconds: float
    ) -> subprocess.CompletedProcess[str]:
        """A tool the run waits for. Nothing it started is left when it is done or out of time."""
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:

            def begin() -> subprocess.Popen[bytes]:
                return subprocess.Popen(
                    command,
                    cwd=directory,
                    env=dict(environment),
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    process_group=0,  # of its own, so that what it started can be found
                )

            child = self._entered(begin, None)
            try:
                code = child.wait(seconds)
            finally:
                self.stop(child)
            return subprocess.CompletedProcess(command, code, _text(out), _text(err))

    def _entered(
        self, begin: Callable[[], subprocess.Popen[bytes]], tell: int | None
    ) -> subprocess.Popen[bytes]:
        self.holding = True
        try:
            with _marking(self.mark):
                child = begin()
            self.started[child] = tell
        finally:
            self.holding = False
            if self.waiting is not None:  # also when nothing was started
                self.told(self.waiting)
        return child

    def stop(self, child: subprocess.Popen[bytes]) -> None:
        if child in self.started:
            _end(child.pid, self.started[child])
            child.wait()
            del self.started[child]

    def told(self, number: int, _: object = None) -> None:
        if self.holding:
            self.waiting = number
            return
        if self.ending:
            return  # a second signal does not disturb the clearing up after the first
        self.ending = True
        for child, tell in reversed(self.started.items()):
            _end(child.pid, tell)
        raise SystemExit(128 + number)

    def end_detached(self) -> None:
        """A process that left its parent and its group is a child of the command by now. So is one
        that a child the caller already had left behind, which is none of this run's."""
        _kill(lambda: _marked(_family(os.getpid(), itself=False), self.mark))

    @contextmanager
    def heard(self) -> Generator[None]:
        self.ending, self.waiting = False, None
        self.mark = _new_mark()
        _adopt(True)
        before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        before = {s: h for s, h in before.items() if h is not signal.SIG_IGN}
        for number in before:
            signal.signal(number, self.told)
        try:
            yield
        finally:
            self.end_detached()
            self.mark = None
            _adopt(False)
            for number, handler in before.items():
                signal.signal(number, handler)


def _text(file: IO[bytes]) -> str:
    file.seek(0)
    return file.read().decode("utf-8", "replace")


def _adopt(on: bool) -> None:
    """Whether a process below this one that loses its parent becomes a child of this one, and not
    of the first process of the machine, where nobody would find it."""
    ctypes.CDLL(None).prctl(ADOPTS, int(on), 0, 0, 0)


# Whose a process is gets lost when it leaves its parent, its group and its session. Its limits do
# not: it has those of the process that started it, also with another environment or user. This one
# counts only for a process with a realtime schedule, and the mark is thousands of years high.
MARKED_BY: Final = resource.RLIMIT_RTTIME
MARK_LINE: Final = "Max realtime timeout"


def _new_mark() -> int:
    _, most = resource.getrlimit(MARKED_BY)
    highest = 2**62 if most == resource.RLIM_INFINITY else most
    return highest - secrets.randbelow(highest // 2 + 1)


@contextmanager
def _marking(mark: int | None) -> Generator[None]:
    """What is started in here has the mark, and so has whatever it starts."""
    if mark is None:
        yield
        return
    before, most = resource.getrlimit(MARKED_BY)
    resource.setrlimit(MARKED_BY, (mark, most))
    try:
        yield
    finally:
        resource.setrlimit(MARKED_BY, (before, most))


def _marked(pids: set[int], mark: int | None) -> set[int]:
    found: set[int] = set()
    for pid in pids:
        with suppress(OSError):
            lines = (PROC / str(pid) / "limits").read_text("ascii").splitlines()
            held = [line.removeprefix(MARK_LINE).split() for line in lines if MARK_LINE in line]
            if held and held[0][0] == str(mark):
                found.add(pid)
    return found


def _ended(pid: int) -> bool:
    """Whether a child is no longer running. It is not waited for: a signal can come in the middle
    of a wait, and then its handler cannot wait for the same child."""
    try:
        return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:
        return True


def _end(pid: int, tell: int | None) -> None:
    """End a child and all it started; one that has to clear up is told first, and given time."""
    if tell is not None and not _ended(pid):
        with suppress(ProcessLookupError):
            os.kill(pid, tell)
        until = time.monotonic() + GRACE_SECONDS
        while not _ended(pid) and time.monotonic() < until:
            time.sleep(POLL_SECONDS)
    _kill(lambda: _family(pid))


def _running() -> dict[int, tuple[int, int]]:
    """pid -> (the process that started it, its group), of everything that is not gone."""
    found: dict[int, tuple[int, int]] = {}
    for entry in PROC.iterdir():
        if entry.name.isdigit():
            with suppress(OSError):
                # The name of the program is in brackets and can hold anything.
                state, parent, group = (
                    (entry / "stat").read_text("utf-8", "replace").rpartition(")")[2].split()[:3]
                )
                if state not in "ZX":
                    found[int(entry.name)] = (int(parent), int(group))
    return found


def _family(pid: int, itself: bool = True) -> set[int]:
    """A process, its group, and whatever these started, in a group of its own as well; or only
    what the process started."""
    running = _running()
    first = {p for p, (_, group) in running.items() if pid in (p, group)}
    family = first if itself else {p for p, (parent, _) in running.items() if parent == pid}
    while more := {p for p, (parent, _) in running.items() if parent in family} - family:
        family |= more
    return family


def _kill(who: Callable[[], set[int]]) -> None:
    """Hold everyone first: one that runs could start another one between the look and the end."""
    held: set[int] = set()
    while more := who() - held:
        _signal(more, signal.SIGSTOP)
        held |= more
    _signal(held, signal.SIGKILL)
    until = time.monotonic() + GONE_SECONDS
    while held & _running().keys() and time.monotonic() < until:
        time.sleep(POLL_SECONDS / 10)


def _signal(pids: set[int], number: int) -> None:
    for pid in pids:
        with suppress(ProcessLookupError, PermissionError):
            os.kill(pid, number)


INTERRUPTION: Final = Interruption()


def _listeners(port: int) -> set[str]:
    """The sockets that take a connection to this port of 127.0.0.1."""
    rows = [line.split() for line in TCP.read_text("ascii").splitlines()[1:]]
    at = {f"{address}:{port:04X}" for address in HERE}
    return {row[9] for row in rows if row[1] in at and row[3] == LISTENING}


@dataclass
class Process:
    """One started process. ``record`` holds what its launcher refused it."""

    child: subprocess.Popen[bytes]
    record: Path
    port: int

    def alive(self) -> bool:
        return self.child.poll() is None

    def listens(self) -> bool:
        """Whether this process, and no other, is the one that answers on the port."""
        held: set[str] = set()
        with suppress(OSError):
            for entry in Path(f"/proc/{self.child.pid}/fd").iterdir():
                with suppress(OSError):
                    held.add(os.readlink(entry))
        listeners = _listeners(self.port)
        return bool(listeners) and {f"socket:[{inode}]" for inode in listeners} <= held

    def refused(self) -> dict[str, int]:
        words = self._words()
        return {
            name: sum(1 for w in words if w == name)
            for name in ("connection", "name_lookup", "child_process")
        }

    def _words(self) -> list[str]:
        """The service can write here too: nothing but words that are known goes on from here."""
        try:
            return self.record.read_text("utf-8", "replace").splitlines()
        except OSError:
            return []

    def port_was_taken(self) -> bool:
        """Somebody held the port when the service asked for it, and may be gone since."""
        return "port_taken" in self._words() or not _is_free(self.port)

    def ended(self) -> Doc:
        """How a process that is gone ended by itself."""
        code = self.child.wait()
        exceptions = [w.partition(" ")[2] for w in self._words() if w.startswith("exception ")]
        return {
            "outcome": "ended_by_signal" if code < 0 else "ended",
            "exit_code": code,
            "exception": _built_in(exceptions[-1]) if exceptions else None,
            "refused": self.refused(),
        }

    def stop(self) -> Doc:
        if not self.alive():
            return {"outcome": "gone_before", "exit_code": self.child.wait()}
        self.child.send_signal(signal.SIGTERM)
        try:
            code = self.child.wait(STOP_SECONDS)
        except subprocess.TimeoutExpired:
            _kill(lambda: _family(self.child.pid))
            return {"outcome": "killed", "exit_code": self.child.wait()}
        return {"outcome": "ended", "exit_code": code}

    def ask(
        self, method: str, path: str, body: bytes | None = None, seconds: float = ANSWER_SECONDS
    ) -> tuple[int | None, bytes, int]:
        """(status or None without an answer, body, milliseconds). An answer counts only when this
        process listened before and after it."""
        if not self.listens():
            return None, b"", 0
        began = time.monotonic()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=seconds)
        headers = {} if body is None else {"Content-Type": "application/json"}
        status, answer = None, b""
        try:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            status, answer = response.status, response.read()
        except (OSError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        after = round((time.monotonic() - began) * 1000)
        return (status, answer, after) if self.listens() else (None, b"", after)


_built_in = coherence.built_in  # a reader of the evidence asks the same


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _is_free(port: int) -> bool:
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


@dataclass(frozen=True)
class Runner:
    python: Path
    work: Path
    target: str
    further: tuple[int, ...] = ()  # ports of servers the run started for the service

    @contextmanager
    def process(self, mode: str, environment: Mapping[str, str], last: str) -> Generator[Process]:
        """A process that is gone when the block is left, however it is left."""
        place = Path(tempfile.mkdtemp(prefix=f"{mode}-", dir=self.work))
        launcher, record = place / LAUNCHER.name, place / "record"
        shutil.copyfile(LAUNCHER, launcher)
        empty = place / "directory"
        empty.mkdir()
        child = INTERRUPTION.start(
            [
                *(str(self.python), "-I", "-S", "-B"),
                *(str(launcher), mode, str(record), self.target, last),
                *(str(port) for port in self.further),
            ],
            empty,
            environment,
        )
        try:
            yield Process(child, record, int(last) if mode == "serve" else 0)
        finally:
            INTERRUPTION.stop(child)

    @contextmanager
    def serving(self, environment: Mapping[str, str]) -> Generator[tuple[Process, Doc]]:
        """The started service and how its start went. A port somebody took meanwhile is not its
        fault: the start is repeated on another one."""
        for attempt in range(START_ATTEMPTS):
            port = _free_port()
            with self.process("serve", environment, str(port)) as process:
                start = self._wait(process)
                taken = start["outcome"] == "ended" and process.port_was_taken()
                if not taken or attempt == START_ATTEMPTS - 1:
                    if taken:
                        start |= {"outcome": "no_answer", "exit_code": None, "exception": None}
                    yield process, start
                    return

    def _wait(self, process: Process) -> Doc:
        began, unready = time.monotonic(), False
        answered = False
        while time.monotonic() - began < START_SECONDS:
            if not process.alive():
                return {**process.ended(), "unready_seen": unready}
            status, _, _ = process.ask("GET", READY, seconds=LOOK_SECONDS)
            if status is not None and process.alive():
                answered = True
                unready = unready or status == 503
                if status != 503:
                    break
            time.sleep(POLL_SECONDS)
        return {
            "outcome": "serving" if answered else "no_answer",
            "exit_code": None,
            "exception": None,
            "refused": process.refused(),
            "unready_seen": unready,
        }

    def routes(self, environment: Mapping[str, str]) -> list[Doc] | None:
        out = self.work / "routes.json"
        with self.process("routes", environment, str(out)) as process:
            try:
                code = process.child.wait(START_SECONDS)
            except subprocess.TimeoutExpired:
                return None
        return _table(out) if code == 0 else None


def _table(path: Path) -> list[Doc] | None:
    """The table the launcher wrote, or None for any other text: the service can write there too."""
    try:
        found = json.loads(path.read_text("utf-8"))
        table = [{"method": r["method"], "path": r["path"]} for r in found]
    except (OSError, ValueError, LookupError, TypeError, RecursionError):
        return None
    return table if all(isinstance(v, str) for r in table for v in r.values()) else None


def _declared(routes: list[Doc] | None, declared: Declared) -> list[Doc] | None:
    """A route nobody declared is a text of the service's own and is not repeated."""
    known = declared.routes()
    return routes and [
        r
        if (r["method"], r["path"]) in known
        else {"method": r["method"] if r["method"] in METHODS else ANOTHER, "path": UNDECLARED}
        for r in routes
    ]


# ── the questions ────────────────────────────────────────────────────────────


def _changed(value: str) -> str:
    """Another text of the same length, different in its middle: the end of an encoded value can
    carry bits that count for nothing."""
    at = len(value) // 2
    return value[:at] + ("B" if value[at : at + 1] in ("A", "a") else "A") + value[at + 1 :]


def _with(request: Any, path: Sequence[str], value: str | None) -> Any:
    """The request with another credential; None takes the member out."""
    copied = json.loads(json.dumps(request))
    at = copied
    for key in path[:-1]:
        at = at[key]
    if value is None:
        del at[path[-1]]
    else:
        at[path[-1]] = value
    return copied


def _credential(request: Any, path: Sequence[str]) -> str | None:
    at = request
    for key in path:
        at = cast(Doc, at).get(key) if isinstance(at, dict) else None
    return at if isinstance(at, str) and at else None


def ask_all(process: Process, declared: Declared, plan: Plan) -> list[Doc]:
    """Every question of R4 and R5, each with what was sent, described and not quoted."""
    asked: list[Doc] = []

    def put(surface: str | None, method: str, path: str, what: str, body: bytes | None) -> None:
        status, _, _ = process.ask(method, path, body)
        asked.append({"surface": surface, "method": method, "asked": what, "status": status})

    put(None, "POST", f"/undeclared-{secrets.token_hex(8)}", "undeclared_path", b"{}")
    for surface in declared.surfaces:
        path = f"/{surface.id}"
        put(surface.id, "GET", path, "other_method", None)
        put(surface.id, "POST", path, "body_is_not_json", b"{")
        case = plan.valid_requests.get(surface.id)
        request = declared.cases[case][1] if case else None
        if request is None or not is_complete(request):
            continue
        put(surface.id, "POST", path, "valid_credential", json.dumps(request).encode())
        value = None
        if surface.credential_unknown is None:
            value = _credential(request, surface.credential[0])
        if value is None:
            continue
        for what, other in (
            ("absent_credential", None),
            ("empty_credential", ""),
            ("changed_credential", _changed(value)),
            ("replaced_credential", secrets.token_urlsafe(32)),
        ):
            body = json.dumps(_with(request, surface.credential[0], other)).encode()
            put(surface.id, "POST", path, what, body)
    return asked


def _identity(answer: bytes, declared: Declared) -> Doc | None:
    """The three members R2 reads, as declared when they say the same. Another text is not repeated:
    it can hold a value the caller gave in confidence, or an address."""
    try:
        document = json.loads(answer)
    except (ValueError, RecursionError):
        return None
    if not isinstance(document, dict):
        return None
    found: Doc = {}
    for name, expected in rules.identity(declared).items():
        value = cast(Doc, document).get(name)
        said = expected is not None and rules.same(name, value, expected)
        found[name] = expected if said else None if value is None else ANOTHER
    return found


def install(
    declared: Declared, environment: Mapping[str, str], uv: str, work: Path
) -> tuple[Path, Doc]:
    """The interpreter the service is installed for, and what is in its environment."""
    if declared.lock_digest is None:
        raise Stopped("lock", f"the package holds no {LOCK}")
    if declared.entrypoint is None:
        raise Stopped("entrypoint", "the package holds no generated entrypoint")
    if missing := sorted(set(declared.required_environment) - set(environment)):
        raise Stopped("plan", "no value is given for a variable", ", ".join(missing))
    if not SpecifierSet(declared.requires_python or "").contains(_python()):
        raise Stopped("python", "it needs another Python", declared.requires_python)
    return Installer(uv, work).install(declared)


def observe(declared: Declared, plan: Plan, uv: str) -> Doc:
    """The observation. What could not be looked at is null, and ``stopped`` says why."""
    seen: Doc = {
        **dict.fromkeys(("stopped", "installation", "start", "identity", "health", "ready")),
        **{"without_variable": [], "questions": [], "routes": None, "stop": None},
    }
    with tempfile.TemporaryDirectory(prefix="l9-service-run-") as raw:
        work = Path(raw).resolve()
        try:
            python, installed = install(declared, plan.environment, uv, work)
            seen["installation"] = {"outcome": "installed", "failure": None, **installed}
            if SERVER not in {canonical_name(d["name"]) for d in installed["distributions"]}:
                raise Stopped("server", "the locked distributions hold no server the run can start")
            _run(seen, Runner(python, work, str(declared.entrypoint)), declared, plan)
        except Stopped as exc:
            seen["stopped"] = exc.record
        except InstallFailed as exc:
            nothing: Doc = {"distributions": [], "packages": [], "native_files": 0}
            seen["installation"] = {"outcome": "failed", "failure": exc.record, **nothing}
    return seen


def _run(seen: Doc, runner: Runner, declared: Declared, plan: Plan) -> None:
    with runner.serving(plan.environment) as (process, start):
        seen["start"] = start
        if start["outcome"] != "serving":
            return
        status, answer, after = process.ask("GET", HEALTH)
        seen["health"] = {"status": status, "milliseconds": after}
        seen["identity"] = _identity(answer, declared)
        status, _, after = process.ask("GET", READY)
        seen["ready"] = {"status": status, "milliseconds": after}
        seen["questions"] = ask_all(process, declared, plan)
        seen["start"]["refused"] = process.refused()
        seen["stop"] = process.stop()
    seen["routes"] = _declared(runner.routes(plan.environment), declared)
    for name in declared.required_environment:
        rest = {k: v for k, v in plan.environment.items() if k != name}
        with runner.serving(rest) as (_, start):
            seen["without_variable"].append({"name": name, **start})


# ── the document ─────────────────────────────────────────────────────────────


def _version(distribution: str) -> str:
    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return "absent"


def _python() -> str:
    return ".".join(str(v) for v in sys.version_info[:3])


def code_digest() -> str:
    return file_set_digest(
        [{"path": p.name, "sha256": sha256_file(p)} for p in sorted(SERVICE_DIR.glob("*.py"))]
    )


def toolchain(uv: str) -> dict[str, str]:
    said = subprocess.run([uv, "--version"], capture_output=True, text=True, check=False)
    version = re.match(r"uv (\d+(?:\.\d+)+)", said.stdout)
    return {
        "python": _python(),
        "platform": sys.platform,
        "uv": version[1] if version else "unknown",
        "setuptools": _version("setuptools"),
    }


def probe(closure_path: Path, plan_path: Path) -> tuple[Doc, Declared]:
    declared = load(closure_path)
    plan = Plan.read(plan_path, declared)
    uv = require_tools()
    document: Doc = {
        "schema": EVIDENCE_SCHEMA,
        "synthetic": plan.synthetic,
        "subject": rules.subject(declared),
        "producer": {"id": PRODUCER_ID, "code_digest": code_digest()},
        "toolchain": toolchain(uv),
        "valid_requests": [
            {"surface": s, "case": case, "call": call}
            for s, (case, call) in sorted(plan.valid_requests.items())
        ],
        # What stands behind a port is not this run's evidence: it starts no server for one.
        "ports": [
            {"port_ref": ref, "supplied_by": by, "server": "none_started_by_the_run"}
            for ref, by in declared.ports
        ],
        "observation": observe(declared, plan, uv),
    }
    validate(document, "service-run-evidence-1.schema.json", "the evidence")
    return document, declared


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Observe one run of a v3 closure's service.")
    parser.add_argument("closure", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args(argv)
    try:
        with INTERRUPTION.heard():
            document, declared = probe(args.closure, args.plan)
    except (
        closure.ClosureRefused,
        node_artifact.ArtifactRefused,
        CompositionRefused,
        NotAService,
        ProbeRefused,
    ) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    args.evidence.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(sha256_file(args.evidence))
    if document["synthetic"]:
        print("synthetic service: this is no evidence about a product")
    for rule, end in rules.judge(document, declared).items():
        print(f"{rule}: {end.end}" + "".join(f"\n  {reason}" for reason in end.reasons))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
