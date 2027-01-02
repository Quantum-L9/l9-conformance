"""Audit of SVC-RUN: a broken service is not met, the machine is not blamed on it, nothing gets out.

The services are synthetic, as in ``test_service_run.py``, and nothing is fetched.
"""

from __future__ import annotations

import http.server
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from pathlib import Path

import pytest
import service_run_golden as synthetic
import test_service_run as whole
from service_run_golden import VARIABLE, Spec

from l9_conformance.service import rules, run_probe

ROOT = Path(__file__).resolve().parents[1]
admitted_release = whole.admitted_release
RUN = whole._run  # pyright: ignore[reportPrivateUsage]
STARTUP = whole._startup  # pyright: ignore[reportPrivateUsage]


@contextmanager
def _server(status: int) -> Generator[int]:
    """A server of somebody else on this machine; its port."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(status)
            self.end_headers()

        do_HEAD = do_POST = do_GET

        def log_message(self, format: str, *args: object) -> None:
            return None

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()


def test_a_start_without_a_variable_that_asked_for_a_server_shows_no_refusal(
    tmp_path: Path,
) -> None:
    """F61-1. Without the variable this service takes a default server. It serves where that
    answers, so its end here is the run's doing."""
    edits = {
        "asgi.py": (f'os.environ["{VARIABLE}"]', f'os.environ.get("{VARIABLE}")'),
        "adapters.py": (
            "self.word = word",
            "import socket\n        self.word = word\n        if word is None:\n"
            "            socket.create_connection(('192.0.2.7', 5432), 1)",
        ),
    }
    evidence, said = RUN(tmp_path, Spec(edits=edits))
    (without,) = evidence["observation"]["without_variable"]
    assert without["outcome"] == "ended" and any(without["refused"].values())
    assert rules.judge(evidence, said)["R3"].end == "not_decidable"


@pytest.mark.parametrize(
    "line",
    [
        "socket.getfqdn('192.0.2.7')",
        "socket.getnameinfo(('192.0.2.7', 5432), 0)",
        "socket.gethostbyaddr('store.example')",
    ],
    ids=["getfqdn", "getnameinfo", "gethostbyaddr"],
)
def test_every_name_lookup_is_refused_and_counted(tmp_path: Path, line: str) -> None:
    """F61-2. Each of these asks a name server."""
    evidence, said = RUN(tmp_path, STARTUP(line))
    assert evidence["observation"]["start"]["refused"]["name_lookup"] >= 1
    assert rules.judge(evidence, said)["R1"].end != "broken"


def test_a_child_of_multiprocessing_reaches_nothing(tmp_path: Path) -> None:
    """F61-3. It starts without the audit event of ``subprocess`` and without the launcher."""
    with socket.create_server(("127.0.0.1", 0)) as other:
        other.settimeout(1)
        work = (
            "import socket\n\n\ndef work():\n"
            f"    socket.create_connection({other.getsockname()!r}, 5).close()\n"
        )
        line = (
            "import multiprocessing; from .more import work; "
            "child = multiprocessing.get_context('spawn').Process(target=work); "
            "child.start(); child.join()"
        )
        evidence, _ = RUN(tmp_path, STARTUP(line, work))
        with pytest.raises(TimeoutError):
            other.accept()
    assert evidence["observation"]["start"]["refused"]["child_process"] >= 1


def test_the_answers_of_somebody_else_are_not_the_service_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F61-4. Somebody took the port and answers on it while the service is still starting."""
    free = run_probe._free_port  # pyright: ignore[reportPrivateUsage]
    with _server(404) as taken:
        ports = iter([taken])
        monkeypatch.setattr(run_probe, "_free_port", lambda: next(ports, None) or free())
        ends = rules.judge(*RUN(tmp_path))
    assert [rule for rule, ended in ends.items() if ended.end == "broken"] == []


def test_a_run_that_is_told_to_end_leaves_no_service_behind(tmp_path: Path) -> None:
    """F61-5. ``SIGTERM`` is how a job is cancelled. The service has a session of its own."""
    note = tmp_path / "pid"
    line = f"open({str(note)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    closure, plan = synthetic.service(tmp_path, STARTUP(line)), synthetic.plan(tmp_path)
    command = [sys.executable, "-m", "l9_conformance.service.run_probe"]
    command += [str(closure), str(plan), str(tmp_path / "evidence.json")]
    run = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 60
    while not (note.is_file() and note.read_text()) and time.monotonic() < deadline:
        time.sleep(0.05)
    pid = int(note.read_text())
    run.send_signal(signal.SIGTERM)
    run.wait(30)
    try:
        with pytest.raises(ProcessLookupError):
            for _ in range(20):
                os.kill(pid, 0)
                time.sleep(0.1)
    finally:
        with suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


def test_the_address_of_an_index_is_not_in_the_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F61-6. What the installer says can hold the address it asked."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    with _server(500) as port:
        index = f"http://127.0.0.1:{port}/simple"

        def lock(text: str) -> str:
            text = text.replace(f'registry = "{tmp_path / "wheels"}"', f'registry = "{index}"')
            return text.replace('path = "', f'url = "{index}/')

        evidence, said = RUN(tmp_path, Spec(lock=lock))
    assert evidence["observation"]["stopped"]["step"] == "locked distributions"
    assert "127.0.0.1" not in json.dumps(evidence)
    assert {ended.end for ended in rules.judge(evidence, said).values()} == {"not_decidable"}


# ── found by the full run ────────────────────────────────────────────────────

NOWHERE = "http://127.0.0.1:9/simple"  # nothing listens there


def _of(name: str, registry: str) -> Callable[[str], str]:
    """The lock, saying that *name* came from *registry*."""

    def change(text: str) -> str:
        before, entry = text.split(f'name = "{name}"\nversion', 1)
        _, _, after = entry.partition('registry = "')
        kept = entry[: len(entry) - len(after)]
        return f'{before}name = "{name}"\nversion{kept}{registry}"{after.partition(chr(34))[2]}'

    return change


def test_the_registry_of_a_consumed_package_is_not_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bytes of that package are in the closure. Nobody has to reach where it was published."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    evidence, said = RUN(tmp_path, Spec(lock=_of("l9-syn-core", NOWHERE)))
    assert evidence["observation"]["stopped"] is None
    assert {ended.end for ended in rules.judge(evidence, said).values()} == {"met"}


def test_the_registry_of_a_package_that_is_not_installed_is_not_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    tool = f"""
[[package]]
name = "only-a-tool"
version = "1.0.0"
source = {{ registry = "{NOWHERE}" }}
wheels = [{{ url = "{NOWHERE}/only_a_tool-1.0.0-py3-none-any.whl", hash = "sha256:{"1" * 64}" }}]
"""
    evidence, _ = RUN(tmp_path, Spec(lock=lambda text: text + tool))
    assert evidence["observation"]["stopped"] is None


def test_a_locked_package_is_not_taken_from_where_only_a_consumed_one_was_published(
    tmp_path: Path,
) -> None:
    """Its wheel lies there, with the right hash. The lock says that it comes from another place."""
    (tmp_path / "empty").mkdir()
    evidence, said = RUN(tmp_path, Spec(lock=_of("uvicorn", str(tmp_path / "empty"))))
    assert evidence["observation"]["stopped"]["step"] == "locked distributions"
    assert {ended.end for ended in rules.judge(evidence, said).values()} == {"not_decidable"}


# ── after the repair ─────────────────────────────────────────────────────────

GUARDED = whole._guarded  # pyright: ignore[reportPrivateUsage]
NAMED = {
    "connect": "socket.socket().connect(('store.example', 1))",
    "connect_ex": "socket.socket().connect_ex(('store.example', 1))",
    "sendto": "socket.socket(type=socket.SOCK_DGRAM).sendto(b'x', ('store.example', 1))",
    "sendmsg": "socket.socket(type=socket.SOCK_DGRAM).sendmsg([b'x'], [], 0, ('store.example', 1))",
    "bind": "socket.socket().bind(('store.example', 0))",
}


@pytest.mark.parametrize("line", list(NAMED.values()), ids=list(NAMED))
def test_a_name_in_an_address_is_not_looked_up_unseen(tmp_path: Path, line: str) -> None:
    """F61-7. Python looks the name up before it raises the audit event of the call. Without an
    answer there is no event at all."""
    assert GUARDED(tmp_path, line) & {"name_lookup", "connection"}


def test_a_start_that_fails_on_such_a_name_is_not_broken(tmp_path: Path) -> None:
    """F61-7. What is missing is the other server, and the run gives none."""
    assert rules.judge(*RUN(tmp_path, STARTUP(NAMED["connect"])))["R1"].end == "not_decidable"


def test_another_interpreter_in_the_process_reaches_nothing(tmp_path: Path) -> None:
    """F61-8. An audit hook is of one interpreter. The start of another one raises an event."""
    with socket.create_server(("127.0.0.1", 0)) as other:
        other.settimeout(1)
        inner = f"import socket; socket.create_connection({other.getsockname()!r}, 5).close()"
        name = "_xxsubinterpreters" if sys.version_info < (3, 13) else "_interpreters"
        line = f"import {name} as more; more.run_string(more.create(), {inner!r})"
        try:
            refused = GUARDED(tmp_path, line)
        except AssertionError:  # the refusal may reach the caller as another error than OSError
            refused = set((tmp_path / "record").read_text().split())
        with pytest.raises(TimeoutError):
            other.accept()
    assert refused
