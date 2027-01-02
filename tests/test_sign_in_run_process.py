"""What the sign-in proof asks, and what it does with the machine.

Findings F64-1, F64-4 and F61-12. The services are **synthetic** and nothing is fetched. It
is skipped where no PostgreSQL server is installed.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sign_in_run_golden as golden
import test_service_run_process as processes
import test_sign_in_run as whole

from l9_conformance.service import run_probe as service_run
from l9_conformance.sign_in import credentials, database, run_probe

admitted_release = whole.admitted_release
postgresql = whole.postgresql
honest = whole.honest
hangup_ignored = processes.hangup_ignored
RUN = whole._run  # pyright: ignore[reportPrivateUsage]
STATUS = whole._status  # pyright: ignore[reportPrivateUsage]


# ── the questions (F64-1) ────────────────────────────────────────────────────

ANY_LIST = 'self.audience in audience or isinstance(claims["aud"], list) and audience != []'
# What each of these sign-ins takes too much, and the question that notices.
LETS_IN: dict[str, tuple[golden.Edit, str]] = {
    "ended_29_minutes_ago": (
        ('claims["exp"] + 30 > time.time()', 'claims["exp"] + 1740 > time.time()'),
        "ended beyond the declared skew",
    ),
    "valid_in_29_minutes": (
        ('claims.get("nbf", 0) < time.time() + 30', 'claims.get("nbf", 0) < time.time() + 1740'),
        "early beyond the declared skew",
    ),
    "other_audiences": (
        ("self.audience in audience", f"({ANY_LIST})"),
        "a list of other audiences",
    ),
}


@pytest.mark.parametrize("name", list(LETS_IN))
def test_a_sign_in_that_takes_a_little_too_much_fails(
    postgresql: None, tmp_path: Path, name: str
) -> None:
    edit, question = LETS_IN[name]
    result = STATUS(*RUN(tmp_path, edit, written_by_the_compiler=True))
    assert result.status == "failed"
    assert [r for r in result.reasons if f"it let in: {question} (" in r] == list(result.reasons)


def test_a_token_within_the_skew_is_recorded_and_not_judged(honest: Any) -> None:
    evidence, declared, _ = honest
    name = "open: ended within the declared skew"
    answers = evidence["ports"][0]["starts"][0]["answers"]
    assert answers[name] == "true"
    answers = {**answers, name: "not_true"}
    changed = json.loads(json.dumps(evidence))
    changed["ports"][0]["starts"][0]["answers"] = answers
    assert STATUS(changed, declared).status == "qualified"


def test_a_token_that_is_early_stays_early_for_the_whole_run() -> None:
    """It is made before the service starts, and comes nearer while the service is asked."""
    assert credentials.LATER >= run_probe.ASK_SECONDS + 60


# ── a command that is told to end (F61-12, F64-4) ────────────────────────────


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_build_ends_with_the_command(postgresql: None, tmp_path: Path, number: int) -> None:
    path, note = processes.slow_build(tmp_path)
    arguments = [str(golden.service(tmp_path)), str(golden.plan(tmp_path))]
    arguments.append(str(tmp_path / "evidence.json"))
    processes.told_to_end("l9_conformance.sign_in.run_probe", arguments, note, number, path)


def _server(place: Path) -> int | None:
    """The database server whose files are below this directory."""
    for entry in Path("/proc").iterdir():
        try:
            command = (entry / "cmdline").read_bytes().split(b"\0") if entry.name.isdigit() else []
        except OSError:
            continue
        if command and command[0].endswith(b"/postgres") and str(place).encode() in command[2]:
            return int(entry.name)
    return None


def _shared(server: int) -> tuple[set[str], set[int]]:
    """Its files of shared memory, and its System V segments."""
    text = Path(f"/proc/{server}/maps").read_text()
    files = set(re.findall(r"/dev/shm/\S+", text))
    return files, {int(line.split()[4]) for line in text.splitlines() if "/SYSV" in line}


def _segments() -> set[int]:
    rows = Path("/proc/sysvipc/shm").read_text().splitlines()[1:]
    return {int(row.split()[1]) for row in rows}


HANGS = ("        claims = self.tokens", "        time.sleep(60)\n        claims = self.tokens")


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_no_shared_memory_of_the_database_is_left(
    postgresql: None, tmp_path: Path, number: int
) -> None:
    path = golden.service(tmp_path, HANGS, written_by_the_compiler=True)
    with tempfile.TemporaryDirectory() as raw:  # where the user of the server may look
        place = Path(raw)
        place.chmod(0o755)
        command = [sys.executable, "-m", "l9_conformance.sign_in.run_probe", str(path)]
        command += [str(golden.plan(tmp_path)), str(tmp_path / "evidence.json")]
        with processes.heard(number):
            run = subprocess.Popen(command, env={**os.environ, "TMPDIR": raw})
        until = time.monotonic() + 60
        while not list(place.glob("*/script-*/record")) and time.monotonic() < until:
            time.sleep(0.05)
        server = _server(place)
        assert server is not None
        files, segments = _shared(server)
        assert files and segments <= _segments()
        run.send_signal(number)
        assert run.wait(30) == 128 + number
    assert [f for f in files if Path(f).exists()] == []
    assert segments & _segments() == set()


@pytest.mark.parametrize(
    "same", [test_a_build_ends_with_the_command, test_no_shared_memory_of_the_database_is_left]
)
def test_both_end_also_under_nohup(
    hangup_ignored: None, postgresql: None, tmp_path: Path, same: Callable[..., None]
) -> None:
    same(None, tmp_path, signal.SIGHUP)


@pytest.mark.parametrize(
    ("begin", "tell"), [("initdb", database.LET_FINISH), ("postgres", database.TOLD)]
)
def test_the_programs_of_the_database_are_not_killed_at_once(
    postgresql: None, monkeypatch: pytest.MonkeyPatch, begin: str, tell: int
) -> None:
    told: dict[str, Any] = {}
    original: Callable[..., Any] = service_run.Interruption.start

    def watched(self: Any, command: list[str], *rest: Any) -> Any:
        told[Path(command[0]).name] = rest[-1]
        return original(self, command, *rest)

    monkeypatch.setattr(service_run.Interruption, "start", watched)
    with database.started():
        pass
    assert told[begin] == tell
