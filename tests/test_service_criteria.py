"""The rules the service's static-inspection criteria have beside those of a dependency (ADR-005).

Each name, module and pattern has one line of source that it finds, each rule a whole service that
breaks it alone, and every difference to the rules of a dependency is stated in the file.
"""

from __future__ import annotations

import ast
import copy
from pathlib import Path
from typing import Any

import pytest
import test_service_core_profile as core
from test_service_core_profile import (
    CRITERIA,
    DEPENDENCY_CRITERIA,
    EXTRA,
    HITS,
    admitted_release,
)

from l9_conformance.qualifiers import static_inspection

__all__ = ["admitted_release"]

ADDED: dict[str, dict[str, str]] = {
    "opaque-import": {
        "builtins": "import builtins",
        "imp": "import imp",
        "pkg_resources": "from pkg_resources import get_distribution",
        "pydoc": "import pydoc",
        "zipimport": "import zipimport",
    },
    "hidden-import": {
        "__import__": "load = __import__",
        "__builtins__": "__builtins__['open']",
        "__loader__": "__loader__.name",
        "__spec__": "__spec__.name",
        "meta_path": "sys.meta_path[0]",
        "path_hooks": "sys.path_hooks[0]",
        "EntryPoint": "from importlib.metadata import EntryPoint",
        "EntryPoints": "kind = metadata.EntryPoints",
        "entry_points": "distribution.entry_points",
        "importlib": "importlib.reload(module)",
    },
    "gate-sdk-in-text": {
        "(?i)constellation[._-](?:node[._-]sdk|gate)": "{'()': 'constellation_gate.Handler'}",
        "(?i)gate[._-]sdk": "locate('l9_gate_sdk.runtime')",
        "(?i)node[._-]sdk": "exec('import vendored.node_sdk')",
    },
    "gate-registration-request": {
        r"(?<![\w.~%-])admin/register/?(?![\w/~%-]|\.\w)": "post('https://x.example/v1/admin/register?a=b')",
    },
}
BROKEN = {
    "opaque-import": "import runpy\n\nhidden = runpy.run_module\n",
    "hidden-import": "def sdk(name):\n    return __import__(name)\n",
    "gate-sdk-in-text": "def sdk(load):\n    return load('constellation_node_sdk')\n",
    "gate-registration-request": "def join(post, url):\n    post(f'{url}/v1/admin/register')\n",
}


def _rules(text: str) -> set[str]:
    facts = static_inspection._facts(ast.parse(text + "\n"))  # pyright: ignore[reportPrivateUsage]
    return {
        found[0]
        for rule in CRITERIA["laws"][0]["rules"]
        for found in static_inspection._apply(rule, "a.py", facts)  # pyright: ignore[reportPrivateUsage]
    }


@pytest.mark.parametrize(
    ("rule", "source"), [(rule, line) for rule, lines in ADDED.items() for line in lines.values()]
)
def test_every_added_name_finds_its_line(rule: str, source: str) -> None:
    assert _rules(source) == {rule}


def test_no_rule_names_something_without_a_line() -> None:
    for rule in CRITERIA["laws"][0]["rules"]:
        named = [v for field in ("modules", "names", "patterns") for v in rule.get(field, [])]
        named += [" ".join(t) for t in rule.get("terms", [])]
        assert sorted(named) == sorted([*HITS.get(rule["id"], {}), *ADDED.get(rule["id"], {})])


@pytest.mark.parametrize("rule", list(BROKEN))
def test_a_service_that_breaks_one_rule_has_that_finding(tmp_path: Path, rule: str) -> None:
    _, record = core._judge(tmp_path, {EXTRA: BROKEN[rule]})  # pyright: ignore[reportPrivateUsage]
    assert record["status"] == "failed"
    findings = record["evidence"]["findings"]
    assert {(f["rule_id"], f["path"]) for f in findings} == {(rule, EXTRA)}


@pytest.mark.parametrize(
    "source",
    [
        "getattr(importlib, name)",
        "sys.modules['importlib']",
        "metadata.importlib.reload(x)",
        "importlib.util.find_spec(name)",
        "getattr(x, '__import__')",
        "next(iter(distribution('x').entry_points)).load()",
        "__spec__.loader.load_module(name)",
    ],
)
def test_the_import_machinery_is_found_however_it_is_reached(source: str) -> None:
    assert _rules(source) == {"hidden-import"}


@pytest.mark.parametrize(
    "text",
    [
        "admin/register",
        "/v1/admin/register/",
        "https://x.example/v1/admin/register#top",
        "POST admin/register HTTP/1.1",
        "PUT /v1/admin/register/ HTTP/1.1",
        "{'path': 'admin/register'}",
        "url: https://x.example/v1/admin/register, method: POST",
        "It calls /v1/admin/register.",
    ],
)
def test_the_registration_path_is_found_anywhere_in_a_text(text: str) -> None:
    assert _rules(f"spec = {text!r}") == {"gate-registration-request"}


@pytest.mark.parametrize(
    "source",
    [
        "import importlib.metadata as m\nm.version('x')",
        "importlib.resources.files('x').joinpath('y')",
        "json.load(stream)",
        "import logging.config\nlogging.config.dictConfig(config)",
        "import_orders(rows).load()",
        "post(f'{url}/v1/administrators/registered')",
        "text = 'POST /v1/admin/register/forms HTTP/1.1'",
        "text = 'see /v1/admin/register.html for it'",
        "text = 'see /v1/sub-admin/register for it'",
        "'the admin registers an account'",
        "def admin_register(user): ...",
    ],
)
def test_what_only_looks_like_it_is_not_found(source: str) -> None:
    assert _rules(source) == set()


def test_every_difference_to_a_dependency_s_rules_is_named() -> None:
    """A difference is stated in the file with its reason, never left to a reader."""
    ours: dict[str, Any] = {r["id"]: r for r in copy.deepcopy(CRITERIA["laws"][0]["rules"])}
    theirs: dict[str, Any] = {
        r["id"]: r for r in copy.deepcopy(DEPENDENCY_CRITERIA["laws"][0]["rules"])
    }
    for difference in CRITERIA["differences_to_dependency"]:
        assert difference["reason"]
        name, field = difference["rule"], difference["field"]
        if field == "rule":
            del ours[name]
        elif field == "description":
            assert ours[name][field] != theirs[name][field]
            ours[name][field] = theirs[name][field]
        else:
            for added in difference.get("added", []):
                ours[name][field].remove(added)
            ours[name][field] += difference.get("removed", [])
    for rule in [*ours.values(), *theirs.values()]:
        rule["terms"] = sorted(rule["terms"])
    assert ours == theirs
