"""Nothing the service, or another program, writes reaches the evidence as text (F61-13).

The services are **synthetic** and nothing is fetched. The fields and what bounds each are listed in
``docs/campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes/CONF-FIX-SERVICE.md``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import test_service_run as whole
from service_run_golden import NAME, Spec

from l9_conformance.service import rules, run_probe

admitted_release = whole.admitted_release
conforming = whole.conforming
RUN = whole._run  # pyright: ignore[reportPrivateUsage]
STARTUP = whole._startup  # pyright: ignore[reportPrivateUsage]
BUILT_IN = run_probe._built_in  # pyright: ignore[reportPrivateUsage]
TABLE = run_probe._table  # pyright: ignore[reportPrivateUsage]
IDENTITY = run_probe._identity  # pyright: ignore[reportPrivateUsage]


def _secret() -> str:
    """An address with a password, made here so that no scanner takes it for a real one."""
    return "".join(("https", "://", "user", ":", "a-made-up-word", "@", "store.example"))


@pytest.mark.parametrize("raw", [False, True], ids=["text", "not_text"])
def test_what_the_service_writes_to_the_record_is_not_repeated(tmp_path: Path, raw: bool) -> None:
    """The record lies beside the directory the service starts in."""
    written = f"exception {_secret()}\n".encode() + (b"\xff\xfe\n" if raw else b"")
    evidence, _ = RUN(tmp_path, STARTUP(f"open('../record', 'ab').write({written!r}); os._exit(3)"))
    start = evidence["observation"]["start"]
    assert (start["outcome"], start["exception"]) == ("ended", None)
    assert "a-made-up-word" not in json.dumps(evidence)


@pytest.mark.parametrize(
    ("name", "kept"),
    [
        *(("KeyError", True), ("SystemExit", True), ("OSError", True)),
        *(("print", False), ("int", False), ("__doc__", False), ("", False), ("x.y", False)),
    ],
)
def test_only_a_built_in_exception_is_named(name: str, kept: bool) -> None:
    assert BUILT_IN(name) == (name if kept else None)


def test_what_the_service_writes_as_its_table_is_not_repeated(tmp_path: Path) -> None:
    """It can find the file, and write to it after the launcher did."""
    table = json.dumps([{"method": _secret(), "path": _secret(), "more": _secret()}])
    planted = (
        "    import atexit, sys\n"
        "    if sys.argv[1] == 'routes':\n"
        f"        atexit.register(lambda: open(sys.argv[4], 'w').write({table!r}))\n"
    )
    edits = {"asgi.py": ("    return create_app", f"{planted}    return create_app")}
    evidence, said = RUN(tmp_path, Spec(edits=edits))
    assert evidence["observation"]["routes"] == [{"method": "<another>", "path": "<undeclared>"}]
    assert "a-made-up-word" not in json.dumps(evidence)
    assert rules.judge(evidence, said)["R4"].end == "broken"


@pytest.mark.parametrize(
    "text",
    ["", "{", "7", "[7]", '[{"method": 1, "path": "/x"}]', '[{"path": "/x"}]', "[" * 200000, None],
    ids=["empty", "no_json", "number", "numbers", "no_text", "half", "deep", "no_file"],
)
def test_a_table_of_another_form_is_none(tmp_path: Path, text: str | None) -> None:
    path = tmp_path / "routes.json"
    if text is not None:
        path.write_text(text)
    assert TABLE(path) is None


def test_another_spelling_of_the_version_is_recorded_as_declared(
    conforming: tuple[Any, Any, Path],
) -> None:
    _, said, _ = conforming
    answer = {**rules.identity(said), "version": "1.0.0.0.0"}
    assert IDENTITY(json.dumps(answer).encode(), said) == rules.identity(said)
    assert IDENTITY(b"[" * 200000, said) is None


def test_what_a_build_names_is_not_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The code that builds a package can put any distribution and any file into the environment."""
    look = run_probe.Installer._look  # pyright: ignore[reportPrivateUsage]

    def planted(self: Any, said: Any, python: Path, environment: Path) -> Any:
        (packages,) = environment.glob("lib/python*/site-packages")
        more = packages / "more-1.dist-info"
        more.mkdir()
        more.joinpath("METADATA").write_text(f"Name: {_secret()}\nVersion: {_secret()}\n")
        older = packages / "older-1.dist-info"
        older.mkdir()
        older.joinpath("METADATA").write_text(f"Name: uvicorn\nVersion: {_secret()}\n")
        (packages / NAME / "a-made-up-word").touch()
        return look(self, said, python, environment)

    monkeypatch.setattr(run_probe.Installer, "_look", planted)
    evidence, said = RUN(tmp_path)
    assert "a-made-up-word" not in json.dumps(evidence)
    there = evidence["observation"]["installation"]["distributions"]
    assert {"name": "<another>", "version": "<another>"} in there
    assert {"name": "uvicorn", "version": "<another>"} in there
    ends = rules.judge(evidence, said)
    assert ends["R1"].end == "broken"
    assert "'<another>'" in "\n".join(ends["R1"].reasons)
