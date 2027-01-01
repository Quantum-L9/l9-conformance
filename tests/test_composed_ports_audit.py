"""Audit of CONF-PORT (ADR-006): a watched case keeps its verdict, and a replacement proves nothing.

Every closure is run by the real runner, as in ``test_composed_ports.py``.
"""

from __future__ import annotations

import textwrap
from typing import Any

import composed_ports_golden as with_ports
import pytest
import test_composed_ports as with_runs

from l9_conformance.composed import ports

Doc = dict[str, Any]
Run = with_runs.Run
CASE = with_runs.CASE
DECISIONS = with_runs.DECISIONS
run = with_runs.run
CALL = with_runs.DIRECT.format("adapter_1.Adapter()") + "\n"
REVIEW = with_runs.REVIEW


def _unlisted(manifest: Doc, contract: Doc) -> None:
    manifest["emission"]["generated_outbound_adapters"] = []


# ── F60-1: a call that never began disturbs nothing ──────────────────────────


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            """
            async def cancelled():
                task = asyncio.ensure_future(adapter_1.Adapter().decide(request={'amount': 3}))
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            asyncio.run(cancelled())
            """,
            id="a task cancelled before its first step",
        ),
        pytest.param(
            """
            call = adapter_1.Adapter().decide(request={'amount': 3})
            try:
                call.throw(ValueError('stop'))
            except ValueError:
                pass
            """,
            id="an exception thrown into a call that did not begin",
        ),
    ],
)
def test_a_call_that_ends_before_it_began_is_no_disturbance(run: Run, body: str) -> None:
    seen = run(body=CALL + REVIEW + textwrap.dedent(body))
    assert seen.outcomes[CASE].verdict == "pass"
    assert seen.calls.problem is None
    assert seen.decisions().status == "qualified"


# ── F60-2: watching changes no verdict ───────────────────────────────────────

LET_GO = """
import gc
import weakref
real = adapter_1._provided_0
class Double:
    def __call__(self, request):
        return real(request)
double = Double()
kept = weakref.ref(double)
adapter_1._provided_0 = double
asyncio.run(adapter_1.Adapter().decide(request={'amount': 3}))
adapter_1._provided_0 = real
del double
gc.collect()
assert kept() is None
"""
RAISES = """
import l9_syn_core
del l9_syn_core.judge
def lazy(name):
    raise RuntimeError(name)
l9_syn_core.__getattr__ = lazy
"""


@pytest.mark.parametrize("watched", [False, True], ids=["not watched", "watched"])
@pytest.mark.parametrize(
    "body", [LET_GO, RAISES], ids=["an object is let go", "a module that refuses a name"]
)
def test_a_case_has_the_same_verdict_watched_or_not(run: Run, body: str, watched: bool) -> None:
    how: Doc = {} if watched else {"change": _unlisted}
    seen = run(body=CALL + REVIEW + body, **how)
    outcome = seen.outcomes[CASE]
    assert (outcome.port_calls is not None) is watched
    assert outcome.verdict == "pass", outcome.detail


# ── F60-3: another function of the package is not the one that is imported ───


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            "l9_syn_core.judge = adapter_1._provided_0 = behavior.again\n" + CALL,
            id="replaced in the package and in the adapter",
        ),
        pytest.param(
            "l9_syn_core.judge.__code__ = behavior.again.__code__\n" + CALL,
            id="the body of another function",
        ),
        pytest.param(
            "body = l9_syn_core.judge.__code__\n"
            "l9_syn_core.judge.__code__ = (\n"
            "    lambda request: __import__('l9_syn_core.behavior').behavior.again(request)\n"
            ").__code__\n" + CALL + "l9_syn_core.judge.__code__ = body\n",
            id="a body that calls another function, and put back",
        ),
    ],
)
def test_another_function_of_the_package_proves_nothing(run: Run, body: str) -> None:
    seen = run(body="import l9_syn_core\nfrom l9_syn_core import behavior\n" + body + REVIEW)
    assert seen.outcomes[CASE].verdict == "pass"
    calls = seen.calls.of(DECISIONS).get("decide")
    assert calls is None or not any(r.reached for r in calls.returned)
    assert seen.decisions().status != "qualified"


# ── F60-4: an unreadable port leaves the run as it was ───────────────────────


def _classification(manifest: Doc, contract: Doc) -> None:
    for artifact in manifest["emission"]["artifacts"]:
        if artifact["path"] == with_ports.ADAPTER_PATH:
            artifact["classification"] = ["generated"]


def _path(manifest: Doc, contract: Doc) -> None:
    behavior = manifest["emission"]["generated_behavior"][0]
    behavior["behavior_contract_path"] = "evidence/\0.yaml"


@pytest.mark.parametrize("change", [_classification, _path])
def test_a_manifest_that_is_odd_for_a_port_stops_no_run(
    run: Run, change: with_ports.Change
) -> None:
    seen = run(change=change)
    assert {o.verdict for o in seen.outcomes.values()} == {"pass"}
    result = seen.decisions()
    assert (result.behind, result.status) == (ports.NOT_STATED, "unqualified")
