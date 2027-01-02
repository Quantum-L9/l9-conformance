"""Nothing the service writes reaches the sign-in evidence as text (F64-3).

The service is **synthetic** and nothing is fetched. The whole run is skipped where no PostgreSQL
server is installed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import test_sign_in_run as whole

from l9_conformance.sign_in import run_probe

admitted_release = whole.admitted_release
postgresql = whole.postgresql
RUN = whole._run  # pyright: ignore[reportPrivateUsage]


def test_a_token_written_to_the_record_is_not_repeated(postgresql: None, tmp_path: Path) -> None:
    """The record lies beside the directory the service starts in."""
    writes = "open('../record', 'a').write('exception ' + session[:40] + '\\n')"
    edit = ("        claims = self.tokens", f"        {writes}\n        claims = self.tokens")
    evidence, _ = RUN(tmp_path, edit, written_by_the_compiler=True)
    (port,) = evidence["ports"]
    assert [s["outcome"] for s in port["starts"]] == ["answered"] * 3
    assert [s["exception"] for s in port["starts"]] == [None] * 3
    assert "eyJ" not in json.dumps(evidence)


@pytest.mark.parametrize("text", ["[" * 200000, '{"outcome": []}', "\xff", "7"])
def test_answers_of_another_form_are_none(tmp_path: Path, text: str) -> None:
    path = tmp_path / "answers.json"
    path.write_bytes(text.encode("latin-1"))
    assert run_probe._written(path, {}) is None  # pyright: ignore[reportPrivateUsage]
