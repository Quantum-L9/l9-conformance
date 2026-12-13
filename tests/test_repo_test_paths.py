"""The two literal test selections in Repo.mk partition the suite (make-v2).

``make test-fast`` runs ``pytest $(REPO_TEST_FAST_PATHS)``: the bounded selection Core's
required check runs on pull requests, which the Core PR expense guard judges
BOUNDED_FAST. ``make test`` runs the whole suite, ``pytest tests``, nightly. Every test
module must be classified: these tests fail when a module under ``tests/`` is in neither
REPO_TEST_FAST_PATHS nor REPO_TEST_FULL_ONLY_PATHS, when it is in both, when a list
names a path that does not exist, when the fast list stops being a strict subset of the
suite, or when the recipes stop running what they declare.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_MK = ROOT / "Repo.mk"
FAST = "REPO_TEST_FAST_PATHS"
FULL_ONLY = "REPO_TEST_FULL_ONLY_PATHS"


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


def _listed(text: str, variable: str) -> list[str]:
    pattern = re.compile(rf"^{variable}\s*:?=\s*(.*)$")
    found = [m.group(1).split() for line in _logical_lines(text) if (m := pattern.match(line))]
    assert len(found) == 1, f"{variable} must be assigned exactly once in Repo.mk"
    return found[0]


def _test_modules(root: Path) -> set[str]:
    tests = root / "tests"
    found = {*tests.rglob("test_*.py"), *tests.rglob("*_test.py")}
    return {p.relative_to(root).as_posix() for p in found if p.is_file()}


def _covered(module: str, listed: list[str]) -> bool:
    return any(module == entry or module.startswith(entry.rstrip("/") + "/") for entry in listed)


def _uncovered(root: Path, listed: list[str]) -> list[str]:
    return sorted(m for m in _test_modules(root) if not _covered(m, listed))


def _missing(root: Path, listed: list[str]) -> list[str]:
    return sorted(entry for entry in listed if not (root / entry).exists())


def _recipe(target: str) -> list[str]:
    lines = _logical_lines(REPO_MK.read_text(encoding="utf-8"))
    start = lines.index(next(line for line in lines if line.startswith(f"{target}:")))
    return [line.strip() for line in lines[start + 1 :] if line.startswith("\t")][:1]


def _lists() -> tuple[list[str], list[str]]:
    text = REPO_MK.read_text(encoding="utf-8")
    return _listed(text, FAST), _listed(text, FULL_ONLY)


def test_every_test_module_is_classified() -> None:
    fast, full_only = _lists()
    assert _uncovered(ROOT, fast + full_only) == []


def test_no_module_is_in_both_selections() -> None:
    fast, full_only = _lists()
    both = sorted(m for m in _test_modules(ROOT) if _covered(m, fast) and _covered(m, full_only))
    assert both == []


def test_every_listed_path_exists() -> None:
    fast, full_only = _lists()
    assert _missing(ROOT, fast + full_only) == []


def test_fast_selection_is_a_literal_strict_subset() -> None:
    fast, full_only = _lists()
    assert fast, "the fast selection is empty"
    assert full_only, "the fast selection must leave some of the suite to the nightly run"
    for listed in (fast, full_only):
        assert len(listed) == len(set(listed)), "a selection lists a path twice"
        for entry in listed:
            assert "$" not in entry, entry
            assert "*" not in entry, entry
            assert entry.rstrip("/") not in {"", ".", "tests", "test"}, entry


def test_recipes_run_what_they_declare() -> None:
    assert _recipe("pytest-fast") == [f"uv run python -m pytest $({FAST})"]
    assert _recipe("pytest") == ["uv run python -m pytest tests"]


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
    text = f"X := 1\n{FAST} := \\\n\ttests/a.py \\\n\ttests/b.py\n\npytest:\n\tx\n"
    assert _listed(text, FAST) == ["tests/a.py", "tests/b.py"]
