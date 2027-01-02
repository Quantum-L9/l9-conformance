"""What the service run does with the machine: its ports and its processes.

Findings F61-11 and F61-12. The services are **synthetic** and nothing is fetched.
"""

from __future__ import annotations

import os
import resource
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

import pytest
import service_run_golden as synthetic
import test_service_run as whole

from l9_conformance.service import rules, run_probe

ROOT = Path(__file__).resolve().parents[1]
admitted_release = whole.admitted_release
RUN = whole._run  # pyright: ignore[reportPrivateUsage]


# ── a port somebody held for a moment (F61-11) ───────────────────────────────


@pytest.fixture
def held_for_a_moment(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Every port the run picks while the list holds a number is taken, and is free again as soon
    as the service has ended."""
    left, holding = [0], list[socket.socket]()
    free, ended = run_probe._free_port, run_probe.Process.ended  # pyright: ignore[reportPrivateUsage]

    def port() -> int:
        if not left[0]:
            return free()
        left[0] -= 1
        other = socket.create_server(("127.0.0.1", 0))
        holding.append(other)
        return int(other.getsockname()[1])

    def let_go(self: Any) -> Any:
        how = ended(self)
        while holding:
            holding.pop().close()
        return how

    monkeypatch.setattr(run_probe, "_free_port", port)
    monkeypatch.setattr(run_probe.Process, "ended", let_go)
    yield left
    for other in holding:
        other.close()


def test_a_start_on_a_port_held_for_a_moment_is_repeated(
    tmp_path: Path, held_for_a_moment: list[int]
) -> None:
    held_for_a_moment[0] = 1
    ends = rules.judge(*RUN(tmp_path))
    assert held_for_a_moment == [0]
    assert {e.end for e in ends.values()} == {"met"}


def test_a_port_that_is_always_taken_breaks_nothing(
    tmp_path: Path, held_for_a_moment: list[int]
) -> None:
    held_for_a_moment[0] = 1000
    evidence, said = RUN(tmp_path)
    start = evidence["observation"]["start"]
    assert (start["outcome"], start["exit_code"], start["exception"]) == ("no_answer", None, None)
    assert {e.end for e in rules.judge(evidence, said).values()} == {"not_decidable"}


def _bound(tmp_path: Path, port: int, lines: str) -> list[str]:
    """What the launcher notes when *lines* ask for a port as the service with this port."""
    record = tmp_path / "record"
    script = (
        f"import os, sys\nsys.path.insert(0, {str(run_probe.SERVICE_DIR)!r})\nimport launcher\n"
        f"launcher.guard(os.open({str(record)!r}, os.O_WRONLY | os.O_CREAT), {port})\n"
        f"import socket\ntry:\n    {lines}\nexcept OSError as exc:\n    print(exc.errno)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=30
    )
    assert (done.stdout.strip(), done.stderr) == ("98", "")
    return record.read_text().split()


LISTEN = (
    "first, second = socket.socket(), socket.socket()\n"
    "    for one in (first, second):\n"
    "        one.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
    "        one.bind(('127.0.0.1', {port}))\n"
    "    first.listen(); second.listen()"
)


def test_the_launcher_notes_a_port_that_is_refused(tmp_path: Path) -> None:
    """When it is bound and when it is listened on, and only for the port of the service."""
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        bind = f"socket.create_server(('127.0.0.1', {port}))"
        assert _bound(tmp_path, port, bind) == ["port_taken"]
        (tmp_path / "record").unlink()
        assert _bound(tmp_path, port + 1, bind) == []
    (tmp_path / "record").unlink()
    assert _bound(tmp_path, port, LISTEN.format(port=port)) == ["port_taken"]


# ── a command that is told to end (F61-12) ───────────────────────────────────

# An installer whose build starts two processes: one with a session of its own, and one that also
# left its parent, as a daemon does.
SLOW_BUILD = """\
#!{python}
import os, subprocess, sys, time
if sys.argv[1] != "build":
    os.execv({uv!r}, [{uv!r}, *sys.argv[1:]])
code = "import time; time.sleep(120)"
child = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
begin = "import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', sys.argv[1]], "
begin += "start_new_session=True, stdout=-3, stderr=-3).pid)"  # -3 is subprocess.DEVNULL
daemon = subprocess.run([sys.executable, "-c", begin, code], capture_output=True, text=True).stdout
with open({note!r}, "w") as note:
    note.write(f"{{os.getpid()}} {{child.pid}} {{daemon.strip()}}\\n")
time.sleep(120)
"""


def slow_build(root: Path) -> tuple[Path, Path]:
    """A directory for the path whose ``uv`` hangs in the build, and where it notes who runs."""
    place, note = root / "bin", root / "who"
    place.mkdir()
    uv = shutil.which("uv")
    assert uv is not None
    text = SLOW_BUILD.format(python=sys.executable, uv=uv, note=str(note))
    (place / "uv").write_text(text)
    (place / "uv").chmod(0o755)
    return place, note


def alive(pid: int) -> bool:
    return pid in run_probe._running()  # pyright: ignore[reportPrivateUsage]


@contextmanager
def heard(number: int) -> Generator[None]:
    """A command started in here does not ignore the signal. One that is ignored where the tests
    are started, as SIGHUP is under ``nohup``, would be ignored by the command as well."""
    before = signal.getsignal(number)
    if before is signal.SIG_IGN:
        signal.signal(number, signal.SIG_DFL)
    try:
        yield
    finally:
        signal.signal(number, before)


@pytest.fixture
def hangup_ignored() -> Generator[None]:
    """As under ``nohup``."""
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    yield
    signal.signal(signal.SIGHUP, before)


def told_to_end(module: str, arguments: list[str], note: Path, number: int, path: Path) -> None:
    """Start the command, tell it to end while it builds, and look who is left at once."""
    command = [sys.executable, "-m", module, *arguments]
    environment = {**os.environ, "PATH": f"{path}:{os.environ['PATH']}"}
    quiet = subprocess.DEVNULL
    with heard(number):
        run = subprocess.Popen(command, cwd=ROOT, env=environment, stdout=quiet, stderr=quiet)
    until = time.monotonic() + 60
    while not (note.is_file() and note.read_text().endswith("\n")) and time.monotonic() < until:
        assert run.poll() is None
        time.sleep(0.02)
    pids = [int(pid) for pid in note.read_text().split()]
    try:
        assert len(pids) == 3 and all(alive(pid) for pid in pids)
        run.send_signal(number)
        assert run.wait(30) == 128 + number
        assert [pid for pid in pids if alive(pid)] == []
    finally:
        for pid in pids:
            with suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_build_ends_with_the_command(tmp_path: Path, number: int) -> None:
    path, note = slow_build(tmp_path)
    closure, plan = synthetic.service(tmp_path), synthetic.plan(tmp_path)
    arguments = [str(closure), str(plan), str(tmp_path / "evidence.json")]
    told_to_end("l9_conformance.service.run_probe", arguments, note, number, path)


def test_a_build_ends_with_the_command_also_under_nohup(
    hangup_ignored: None, tmp_path: Path
) -> None:
    test_a_build_ends_with_the_command(tmp_path, signal.SIGHUP)


def test_the_command_respects_a_signal_its_caller_ignores(hangup_ignored: None) -> None:
    with run_probe.Interruption().heard():
        assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN
        os.kill(os.getpid(), signal.SIGHUP)
    assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN


LEAVES = (
    "import os, subprocess, sys\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "print(child.pid, flush=True)\n"
)


def test_what_a_tool_leaves_behind_is_ended_too(tmp_path: Path) -> None:
    done = run_probe.Interruption().run([sys.executable, "-c", LEAVES], tmp_path, {}, 30)
    assert done.returncode == 0
    assert not alive(int(done.stdout))


def test_a_tool_that_takes_too_long_is_ended_with_what_it_started(tmp_path: Path) -> None:
    note = tmp_path / "pid"
    hangs = f"{LEAVES}open({str(note)!r}, 'w').write(str(child.pid))\nchild.wait()\n"
    held = run_probe.Interruption()
    with pytest.raises(subprocess.TimeoutExpired):
        held.run([sys.executable, "-c", hangs], tmp_path, {}, 2)
    assert not alive(int(note.read_text()))
    assert not held.started


def test_an_installer_out_of_time_is_ended_with_its_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At once, and not only when the command is done: the run goes on after it."""
    path, note = slow_build(tmp_path)
    monkeypatch.setattr(run_probe, "INSTALL_SECONDS", 3)
    installer = run_probe.Installer(str(path / "uv"), tmp_path)
    with pytest.raises(run_probe.Stopped) as stopped:
        installer.run("build", "build")
    builds, child, daemon = (int(pid) for pid in note.read_text().split())
    os.kill(daemon, signal.SIGKILL)  # nothing adopts it here
    assert stopped.value.record["reason"] == "no result in the time the run waits"
    assert not alive(builds) and not alive(child)


def test_what_detached_itself_is_ended_when_the_command_is_done(tmp_path: Path) -> None:
    """And what ran below the process before the command began is left alone."""
    before = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    note = tmp_path / "pid"
    leaves = LEAVES.replace("])", "], start_new_session=True, stdout=subprocess.DEVNULL)")
    command = [sys.executable, "-c", f"{leaves}open({str(note)!r}, 'w').write(str(child.pid))"]
    try:
        made = run_probe.Interruption()
        with made.heard():
            made.run(command, tmp_path, {}, 30)
            daemon = int(note.read_text())
            assert alive(daemon)
        assert not alive(daemon)
        assert alive(before.pid)
    finally:
        before.kill()
        before.wait()


# It waits for a line, and then starts a child and a daemon, which leaves it. It says who they are.
CALLERS_CHILD = """\
import subprocess, sys
input()
code = "import time; time.sleep(60)"
begin = "import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', sys.argv[1]], "
begin += "start_new_session=True, stdout=-3, stderr=-3).pid)"  # -3 is subprocess.DEVNULL
child = subprocess.Popen([sys.executable, "-c", code], stdout=-3)
daemon = subprocess.run([sys.executable, "-c", begin, code], capture_output=True, text=True).stdout
print(child.pid, daemon.strip(), flush=True)
input()
"""


def test_what_a_child_of_the_caller_starts_meanwhile_is_not_ended(tmp_path: Path) -> None:
    """Note 1 of the audit of #67. Only what the run started is the run's, and that is ended."""
    pipe, note = subprocess.PIPE, tmp_path / "pid"
    before = subprocess.Popen(
        [sys.executable, "-c", CALLERS_CHILD], stdin=pipe, stdout=pipe, text=True
    )
    assert before.stdin and before.stdout
    leaves = LEAVES.replace("])", "], start_new_session=True, stdout=subprocess.DEVNULL)")
    command = [sys.executable, "-c", f"{leaves}open({str(note)!r}, 'w').write(str(child.pid))"]
    theirs: list[int] = []
    limits = resource.getrlimit(run_probe.MARKED_BY)
    try:
        made = run_probe.Interruption()
        with made.heard():
            before.stdin.write("\n")
            before.stdin.flush()
            theirs = [int(pid) for pid in before.stdout.readline().split()]
            made.run(command, tmp_path, {}, 30)
            ours = int(note.read_text())
            assert len(theirs) == 2 and all(alive(pid) for pid in (*theirs, ours))
        assert not alive(ours)
        assert [alive(pid) for pid in (before.pid, *theirs)] == [True] * 3
        assert resource.getrlimit(run_probe.MARKED_BY) == limits
    finally:
        for pid in theirs:
            with suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        before.kill()
        before.communicate()


@pytest.fixture
def held() -> Generator[run_probe.Interruption]:
    made = run_probe.Interruption()
    yield made
    for child in list(made.started):
        made.started[child] = None
        made.stop(child)


def _ready(place: Path) -> None:
    until = time.monotonic() + 20
    while not (place / "ready").exists() and time.monotonic() < until:
        time.sleep(0.02)


CLEARS = """\
import pathlib, signal, sys, time
def clear(*_):
    time.sleep(0.3)
    pathlib.Path("cleared").touch()
    sys.exit(0)
signal.signal(signal.SIGQUIT, {handler})
pathlib.Path("ready").touch()
time.sleep({seconds})
pathlib.Path("done").touch()
"""


@pytest.mark.parametrize(
    ("handler", "seconds", "tell", "left"),
    [
        ("clear", 60, signal.SIGQUIT, "cleared"),
        ("signal.SIG_IGN", 60, signal.SIGQUIT, None),
        ("signal.SIG_DFL", 0.5, 0, "done"),
        ("signal.SIG_DFL", 60, None, None),
    ],
    ids=["told", "deaf", "let_finish", "at_once"],
)
def test_who_has_to_clear_up_is_told_first(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    held: run_probe.Interruption,
    handler: str,
    seconds: float,
    tell: int | None,
    left: str | None,
) -> None:
    """And killed only when it does not end."""
    monkeypatch.setattr(run_probe, "GRACE_SECONDS", 1.0 if left is None else 20.0)
    code = CLEARS.format(handler=handler, seconds=seconds)
    child = held.start([sys.executable, "-c", code], tmp_path, {}, tell=tell)
    _ready(tmp_path)
    with pytest.raises(SystemExit):
        held.told(signal.SIGTERM)
    assert child.wait(5) == (0 if left else -signal.SIGKILL)
    assert {p.name for p in tmp_path.iterdir()} == {"ready", *([left] if left else [])}


def test_a_second_signal_does_not_disturb_the_clearing_up(held: run_probe.Interruption) -> None:
    cleared = list[str]()
    with pytest.raises(SystemExit) as ended, held.heard():
        try:
            os.kill(os.getpid(), signal.SIGINT)
        finally:
            os.kill(os.getpid(), signal.SIGTERM)
            cleared.append("all")
    assert ended.value.code == 128 + signal.SIGINT
    assert cleared == ["all"]


def test_a_signal_is_not_lost_when_nothing_could_be_started(held: run_probe.Interruption) -> None:
    def fails() -> Any:
        held.told(signal.SIGTERM)
        raise OSError("no such program")

    with pytest.raises(SystemExit):
        held._entered(fails, None)  # pyright: ignore[reportPrivateUsage]
