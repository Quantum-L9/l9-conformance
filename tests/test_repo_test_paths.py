"""The literal test-phase selection in Repo.mk covers the whole suite (lane L2).

``make test`` runs ``pytest $(REPO_TEST_FAST_PATHS)``: a literal list, so the Core PR
expense guard judges it BOUNDED_FAST rather than REPO_TEST_FULL. The list must still be
the entire suite. These tests fail when a test module under ``tests/`` is not covered
by the list, when the list names a path that does not exist, or when the pytest recipe
stops running the list.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_MK = ROOT / "Repo.mk"
VARIABLE = "REPO_TEST_FAST_PATHS"


def _logical_lines(text: str) -> list[str]:
    """Makefile lines with backslash continuations joined (as make reads them)."""
    lines: list[str] = []
    pending = ""
    for raw in text.splitlines():
        if raw.endswith("\\"):
            pending += raw[:-1] + " "
            continue
        lines.append(pending + raw)
        pending = ""
    if pending:
        lines.append(pending)
    return lines


def _listed(text: str) -> list[str]:
    pattern = re.compile(rf"^{VARIABLE}\s*:?=\s*(.*)$")
    found = [m.group(1).split() for line in _logical_lines(text) if (m := pattern.match(line))]
    assert len(found) == 1, f"{VARIABLE} must be assigned exactly once in Repo.mk"
    return found[0]


def _test_modules(root: Path) -> set[str]:
    tests = root / "tests"
    found = {*tests.rglob("test_*.py"), *tests.rglob("*_test.py")}
    return {p.relative_to(root).as_posix() for p in found if p.is_file()}


def _uncovered(root: Path, listed: list[str]) -> list[str]:
    def covered(module: str) -> bool:
        return any(
            module == entry or module.startswith(entry.rstrip("/") + "/") for entry in listed
        )

    return sorted(m for m in _test_modules(root) if not covered(m))


def _missing(root: Path, listed: list[str]) -> list[str]:
    return sorted(entry for entry in listed if not (root / entry).exists())


def test_every_test_module_is_listed() -> None:
    listed = _listed(REPO_MK.read_text(encoding="utf-8"))
    assert _uncovered(ROOT, listed) == []


def test_every_listed_path_exists() -> None:
    listed = _listed(REPO_MK.read_text(encoding="utf-8"))
    assert _missing(ROOT, listed) == []


def test_listed_paths_are_literal_and_not_the_suite_root() -> None:
    listed = _listed(REPO_MK.read_text(encoding="utf-8"))
    assert listed, "the selection is empty"
    assert len(listed) == len(set(listed)), "the selection lists a path twice"
    for entry in listed:
        assert "$" not in entry, entry
        assert "*" not in entry, entry
        assert entry.rstrip("/") not in {"", ".", "tests", "test"}, entry


def test_pytest_recipe_runs_the_listed_paths() -> None:
    lines = _logical_lines(REPO_MK.read_text(encoding="utf-8"))
    start = lines.index(next(line for line in lines if line.startswith("pytest:")))
    recipe = [line.strip() for line in lines[start + 1 :] if line.startswith("\t")][:1]
    assert recipe == [f"uv run python -m pytest $({VARIABLE})"]


def test_an_unlisted_module_is_detected(tmp_path: Path) -> None:
    (tmp_path / "tests" / "sub").mkdir(parents=True)
    for rel in ("tests/test_a.py", "tests/sub/b_test.py", "tests/sub/test_c.py"):
        (tmp_path / rel).write_text("def test_x():\n    pass\n", encoding="utf-8")
    assert _uncovered(tmp_path, ["tests/test_a.py"]) == [
        "tests/sub/b_test.py",
        "tests/sub/test_c.py",
    ]
    assert _uncovered(tmp_path, ["tests/test_a.py", "tests/sub"]) == []


def test_a_missing_listed_path_is_detected(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    assert _missing(tmp_path, ["tests/test_a.py", "tests/test_gone.py"]) == ["tests/test_gone.py"]


def test_continued_assignment_is_parsed() -> None:
    text = f"X := 1\n{VARIABLE} := \\\n\ttests/a.py \\\n\ttests/b.py\n\npytest:\n\tx\n"
    assert _listed(text) == ["tests/a.py", "tests/b.py"]
