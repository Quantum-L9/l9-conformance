"""The proof of a port a consumed package answers (ADR-006).

Every closure is run by the real runner: the record comes from the guard in the case's own process
and the verdict from :mod:`l9_conformance.composed.ports`. Each way around the adapter has a test.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import runpy
import subprocess
import sys
import textwrap
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType
from typing import Any, cast

import composed_closure_golden as golden
import composed_ports_golden as with_ports
import pytest
import test_composed_closure as composed
import yaml

from l9_conformance import resource_path, runner
from l9_conformance.composed import ports
from l9_conformance.composed.composition import GUARD_RESOURCE, Composition
from l9_conformance.digests import sha256_canonical
from l9_conformance.node_artifact import MANIFEST_REL
from l9_conformance.runner import CATALOG_INDEX, CaseOutcome, ClosureRunRequest, run_closure

Doc = dict[str, Any]
DECISIONS = with_ports.DECISIONS
CASE = with_ports.CASE
CORE = golden.CORE
ledger = composed.ledger
PASSABLE: dict[str, Doc] = {}


@dataclass
class Seen:
    """What one real run executed."""

    receipt: Doc = field(default_factory=lambda: {})
    outcomes: dict[str, CaseOutcome] = field(default_factory=lambda: {})
    composition: Composition | None = None

    @property
    def calls(self) -> ports.PortCalls:
        found = self.outcomes[CASE].port_calls
        assert found is not None
        return found

    def operation(self, name: str) -> ports.OperationCalls:
        return self.calls.of(DECISIONS)[name]

    def results(
        self, *, sign_in: bool | None = False, receipts: Any = None
    ) -> dict[str, ports.PortResult]:
        """``sign_in=False``: as if the manifest said that none of them is the sign-in."""
        assert self.composition is not None
        known = [dataclasses.replace(p, sign_in=sign_in) for p in self.composition.ports]
        cases = [ports.Case(o.case_id, o.verdict, o.port_calls) for o in self.outcomes.values()]
        if receipts is None:
            receipts = self.composition.receipts or self.passable()
        return {r.port_ref: r for r in ports.derive(known, cases, receipts)}

    def passable(self, **changes: Any) -> dict[str, Doc]:
        assert self.composition is not None
        digest = self.composition.consumed[0][1].manifest_digest
        return {CORE: {"manifest_digest": digest, "birth_passable": True, **changes}}

    def decisions(self, **how: Any) -> ports.PortResult:
        return self.results(**how)[DECISIONS]


Run = Callable[..., Seen]


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Run:
    real = runner.run_case

    def go(path: Path | None = None, *, receipts: tuple[Path, ...] = (), **how: Any) -> Seen:
        seen = Seen()

        def watched(*args: Any) -> CaseOutcome:
            outcome = real(*args)
            seen.outcomes[outcome.case_id] = outcome
            seen.composition = args[7]
            return outcome

        monkeypatch.setattr(runner, "run_case", watched)
        path = path or with_ports.app(tmp_path, **how)
        seen.receipt = run_closure(
            ClosureRunRequest(
                path, path.parent, catalog_index=CATALOG_INDEX, consumed_receipts=receipts
            )
        )
        return seen

    return go


def _returned(*groups: tuple[str | None, bool, int]) -> tuple[ports.Returned, ...]:
    return tuple(ports.Returned(*group) for group in groups)


# ── the proof ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("table", [False, True], ids=["local-witness/v1", "local-call/v2"])
def test_every_operation_called_through_the_bound_adapter_qualifies(
    run: Run, tmp_path: Path, table: bool
) -> None:
    seen = run(closure=with_ports.call_table(tmp_path)) if table else run()
    assert {o.verdict for o in seen.outcomes.values()} == {"pass"}
    for name in ("decide", "review"):
        assert seen.operation(name) == ports.OperationCalls(
            DECISIONS, name, 1, 0, _returned(("judged", True, 1))
        )
    result = seen.decisions()
    assert (result.status, result.reasons, result.behind) == ("qualified", (), "consumed_package")
    assert result.proofs == (ports.Proof("consumed_package", "qualified", ()),)


def test_the_consumed_package_is_judged_by_its_own_verified_receipt(
    run: Run, tmp_path: Path, ledger: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing is supplied by the test here: the core is run first and its receipt is given in."""
    monkeypatch.setattr(golden, "CORE_SOURCE", with_ports.CORE_SOURCE)
    receipt = composed._qualified_core(tmp_path / "core", ledger)  # pyright: ignore[reportPrivateUsage]
    path = tmp_path / "core.json"
    path.write_text(json.dumps(receipt))
    seen = run(receipts=(path,))
    assert seen.composition is not None
    assert seen.composition.receipts[CORE]["birth_passable"] is True
    assert seen.decisions().status == "qualified"
    receipt = run_closure(
        ClosureRunRequest(golden.core(tmp_path / "plain"), tmp_path, catalog_index=CATALOG_INDEX)
    )
    path.write_text(json.dumps(receipt))
    other = with_ports.app(tmp_path / "other")
    result = run(other, receipts=(path,)).decisions()
    assert result.status == "unqualified"
    assert result.reasons == (f"the receipt of {CORE} is not birth-passable",)


def test_a_consumed_package_without_a_matching_receipt_does_not_qualify(run: Run) -> None:
    seen = run()
    for receipts, reason in (
        ({}, "no receipt"),
        (seen.passable(manifest_digest="sha256:" + "0" * 64), "is about other bytes"),
        (seen.passable(birth_passable=False), "not birth-passable"),
        (seen.passable(birth_passable="true"), "not birth-passable"),
    ):
        result = seen.decisions(receipts=receipts)
        assert result.status == "unqualified"
        assert reason in "\n".join(result.reasons)


def test_until_the_manifest_names_the_sign_in_no_port_is_qualified(run: Run) -> None:
    seen = run()
    assert seen.composition is not None
    assert {p.sign_in for p in seen.composition.ports} == {None}
    result = seen.decisions(sign_in=None)
    assert result.status == "unqualified"
    assert result.reasons == (ports.SIGN_IN_NOT_NAMED,)
    assert [(p.kind, p.status) for p in result.proofs] == [("consumed_package", "qualified")]
    # One port may need several proofs; the one that does not exist yet decides.
    result = seen.decisions(sign_in=True)
    assert [(p.kind, p.status) for p in result.proofs] == [
        ("consumed_package", "qualified"),
        ("sign_in", "unqualified"),
    ]
    assert result.status == "unqualified"


def test_no_other_kind_of_port_has_a_proof_yet(run: Run) -> None:
    results = run().results()
    assert {ref: (r.behind, r.status) for ref, r in results.items() if ref != DECISIONS} == {
        with_ports.LEDGER: ("written_store_or_effect", "unqualified"),
        with_ports.LOOKUP: ("read_provider", "unqualified"),
        with_ports.PLATFORM: ("nobody", "unqualified"),
        with_ports.CLOCK: ("not_stated", "unqualified"),
    }
    assert all(r.reasons for ref, r in results.items() if ref != DECISIONS)


def test_no_receipt_and_no_gate_reads_any_of_this(run: Run) -> None:
    receipt = run().receipt
    assert receipt["schema"] == "l9-conformance/conformance-receipt@4"
    assert {
        p["runtime_verdict"] for p in receipt["observation_or_outcome"]["runtime"]["ports"]
    } == {"unresolved"}
    assert "port_calls" not in json.dumps(receipt)


def test_a_subject_without_a_generated_adapter_is_not_watched(run: Run, tmp_path: Path) -> None:
    witnesses = golden.WITNESSES + textwrap.dedent(
        """
        import os, sys
        assert sys.monitoring.get_tool(4) is None
        assert not [k for k in os.environ if k.endswith(("_ADAPTERS", "_PORT_CALLS"))]
        """
    )
    seen = run(golden.app(tmp_path, golden.Spec(witnesses=witnesses)))
    assert {(o.verdict, o.port_calls) for o in seen.outcomes.values()} == {("pass", None)}
    (result,) = seen.results().values()
    assert (result.behind, result.status) == ("not_stated", "unqualified")


# ── calls that count, and calls that do not ──────────────────────────────────

DIRECT = "asyncio.run({}.decide(request={{'amount': 3}}))"
REVIEW = "\nasyncio.run(adapter_1.Adapter().review(request={'amount': 3}))\n"


def test_an_operation_no_case_called_leaves_the_port_open(run: Run) -> None:
    seen = run(body=DIRECT.format("adapter_1.Adapter()"))
    assert set(seen.calls.of(DECISIONS)) == {"decide"}
    result = seen.decisions()
    assert result.status == "unqualified"
    assert len(result.reasons) == 1 and result.reasons[0].startswith("operation review:")


@pytest.mark.parametrize(
    ("body", "recorded"),
    [
        pytest.param(
            "adapter_1._provided_0 = lambda request: {'accepted': True}\n"
            + DIRECT.format("adapter_1.Adapter()"),
            _returned(("judged", False, 1)),
            id="the package was replaced",
        ),
        pytest.param(
            """
            real = adapter_1._provided_0
            def stand_in(request):
                real(request)
                return {'accepted': True}
            adapter_1._provided_0 = stand_in
            """
            + DIRECT.format("adapter_1.Adapter()"),
            _returned(("judged", False, 1)),
            id="the package was wrapped",
        ),
        pytest.param(
            """
            import l9_syn_core
            l9_syn_core.judge.__code__ = (lambda request: {'accepted': True}).__code__
            """
            + DIRECT.format("adapter_1.Adapter()"),
            _returned(("judged", False, 1)),
            id="the body of the package's function was replaced",
        ),
        pytest.param(
            "adapter_1._provided_0 = adapter_1._provided_1\n"
            + DIRECT.format("adapter_1.Adapter()"),
            _returned(("judged", False, 1)),
            id="another function of the package was put in its place",
        ),
        pytest.param(
            "import unittest.mock\n"
            "adapter_1._provided_0 = unittest.mock.Mock(wraps=adapter_1._provided_0)\n"
            + DIRECT.format("adapter_1.Adapter()"),
            _returned(("judged", False, 1)),
            id="the package was wrapped in a mock",
        ),
        pytest.param(
            """
            import l9_syn_core
            body = l9_syn_core.judge.__code__
            l9_syn_core.judge.__code__ = (lambda request: {'accepted': True}).__code__
            """
            + DIRECT.format("adapter_1.Adapter()")
            + "\n            l9_syn_core.judge.__code__ = body",
            _returned(("judged", False, 1)),
            id="the body was replaced and put back",
        ),
        pytest.param(
            """
            import l9_syn_core, types
            elsewhere = {**vars(l9_syn_core.behavior)}
            adapter_1._provided_0 = types.FunctionType(l9_syn_core.judge.__code__, elsewhere)
            """
            + DIRECT.format("adapter_1.Adapter()"),
            _returned(("judged", False, 1)),
            id="the body of the package on other globals",
        ),
        pytest.param(
            """
            import l9_syn_core, types
            body = l9_syn_core.judge.__code__
            real = types.FunctionType(body, l9_syn_core.judge.__globals__)
            l9_syn_core.behavior.real = real
            l9_syn_core.judge.__code__ = (
                lambda request: __import__('l9_syn_core.behavior').behavior.real(request)
            ).__code__
            """
            + DIRECT.format("adapter_1.Adapter()")
            + "\n            l9_syn_core.judge.__code__ = body",
            _returned(("judged", False, 1)),
            id="another body around the real one, and put back",
        ),
        pytest.param(
            """
            import importlib, l9_syn_core
            real = l9_syn_core.judge
            l9_syn_core.judge = lambda request: real(request)
            importlib.reload(adapter_1)
            """
            + DIRECT.format("adapter_1.Adapter()"),
            _returned(("judged", False, 1)),
            id="the package was wrapped before the adapter was imported",
        ),
        pytest.param(
            """
            class Own(adapter_1.Adapter):
                async def decide(self, *, request):
                    return ('judged', {})
            """
            + DIRECT.format("Own()"),
            None,
            id="the operation was overridden",
        ),
        pytest.param(
            """
            from pathlib import Path
            copy = {}
            exec(compile(Path(adapter_1.__file__).read_text(), 'copy.py', 'exec'), copy)
            """
            + DIRECT.format("copy['Adapter']()"),
            None,
            id="a copy of the adapter was called",
        ),
        pytest.param(
            "adapter_1.Adapter().decide(request={'amount': 3}).close()",
            None,
            id="the call was never awaited",
        ),
    ],
)
def test_a_way_around_the_adapter_or_the_package_proves_nothing(
    run: Run, body: str, recorded: tuple[ports.Returned, ...] | None
) -> None:
    body = textwrap.dedent(body) + REVIEW
    seen = run(body=body)
    assert seen.outcomes[CASE].verdict == "pass"
    decide = seen.calls.of(DECISIONS).get("decide")
    assert (decide.returned if decide else None) == recorded
    result = seen.decisions()
    assert result.status == "unqualified"
    assert any(r.startswith("operation decide:") for r in result.reasons)


def test_a_call_that_raised_counts_for_nothing(run: Run) -> None:
    seen = run(
        body="try:\n    asyncio.run(adapter_1.Adapter().decide(request=None))\n"
        "except AttributeError:\n    pass\n" + REVIEW
    )
    assert seen.operation("decide") == ports.OperationCalls(DECISIONS, "decide", 1, 1, ())
    assert seen.outcomes[CASE].verdict == "pass"
    assert seen.decisions().status == "unqualified"


def test_two_calls_are_never_added_up_to_one(run: Run) -> None:
    """One reached the package and raised, the other returned without it."""
    seen = run(
        body="try:\n    asyncio.run(adapter_1.Adapter().decide(request=None))\n"
        "except AttributeError:\n    pass\n"
        "adapter_1._provided_0 = lambda request: {'accepted': True}\n"
        + DIRECT.format("adapter_1.Adapter()")
        + REVIEW
    )
    decide = seen.operation("decide")
    assert (decide.started, decide.raised) == (2, 1)
    assert decide.returned == _returned(("judged", False, 1))
    assert seen.decisions().status == "unqualified"


def test_an_outcome_the_contract_does_not_declare_counts_for_nothing(run: Run) -> None:
    def change(manifest: Doc, contract: Doc) -> None:
        contract["ports"][0]["operations"][0]["outcomes"] = [{"outcome": "unavailable"}]

    seen = run(change=change)
    assert seen.operation("decide").returned == _returned(("judged", True, 1))
    assert seen.decisions().status == "unqualified"


def test_every_declared_outcome_is_enough_and_is_recorded(run: Run) -> None:
    seen = run(body="asyncio.run(adapter_1.Adapter().decide(request={}))" + REVIEW)
    assert seen.operation("decide").returned == _returned(("unavailable", True, 1))
    assert seen.decisions().status == "qualified"


def test_calls_in_threads_and_side_by_side_are_told_apart(run: Run) -> None:
    body = """
        import threading
        async def two():
            one = adapter_1.Adapter()
            await asyncio.gather(one.decide(request={'amount': 3}), one.decide(request={}))
        thread = threading.Thread(target=lambda: asyncio.run(two()))
        thread.start()
        thread.join()
        """
    seen = run(body=textwrap.dedent(body) + REVIEW)
    assert set(seen.operation("decide").returned) == set(
        _returned(("judged", True, 1), ("unavailable", True, 1))
    )
    assert seen.decisions().status == "qualified"


def test_calls_in_two_threads_that_overlap_are_told_apart(run: Run) -> None:
    body = """
        import threading
        class Slow(dict):
            def __init__(self, entered, go_on):
                super().__init__(amount=3)
                self.entered, self.go_on = entered, go_on
            def get(self, name):
                self.entered.set()
                assert self.go_on.wait(30)
                return super().get(name)
            __getitem__ = get
        entered = [threading.Event() for _ in range(2)]
        go_on = [threading.Event() for _ in range(2)]
        calls = [adapter_1.Adapter().decide, adapter_1.Adapter().review]
        def one(i):
            asyncio.run(calls[i](request=Slow(entered[i], go_on[i])))
        threads = [threading.Thread(target=one, args=(i,)) for i in range(2)]
        for i in (0, 1):  # the second starts inside the first ...
            threads[i].start()
            assert entered[i].wait(30)
        for i in (0, 1):  # ... and outlasts it
            go_on[i].set()
            threads[i].join()
        """
    seen = run(body=textwrap.dedent(body))
    assert seen.calls.problem is None
    assert seen.decisions().status == "qualified"


def test_a_helper_that_shares_the_operations_name_is_not_the_operation(run: Run) -> None:
    adapter = with_ports.ADAPTER.replace(
        '        return ("judged", {"accepted": given["accepted"]})\n',
        "        def decide():\n            return given\n\n"
        '        return ("judged", {"accepted": decide()["accepted"]})\n',
        1,
    )
    seen = run(adapter=adapter)
    assert seen.operation("decide").returned == _returned(("judged", True, 1))
    assert seen.decisions().status == "qualified"


WAITING = with_ports.ADAPTER.replace(
    "        given = _provided_0(request)\n",
    "        if request.get('after'):\n"
    "            await request['after']\n"
    "        given = _provided_0(request)\n"
    "        if request.get('before'):\n"
    "            await request['before']\n",
)


def test_a_call_that_waits_is_followed(run: Run) -> None:
    body = """
        import asyncio
        async def wait(when):
            one = adapter_1.Adapter()
            await one.decide(request={'amount': 3, when: asyncio.sleep(0)})
        asyncio.run(wait('after'))
        asyncio.run(wait('before'))
        """
    seen = run(adapter=WAITING, body=textwrap.dedent(body) + REVIEW)
    assert seen.operation("decide").returned == _returned(("judged", True, 2))
    assert seen.decisions().status == "qualified"


def test_calls_that_wait_at_the_same_time_prove_nothing(run: Run) -> None:
    """Python does not say which of them goes on, so none is known to have reached the package."""
    body = """
        async def two():
            one = adapter_1.Adapter()
            await asyncio.gather(
                one.decide(request={'amount': 3, 'before': asyncio.sleep(0)}),
                one.decide(request={'amount': 3, 'before': asyncio.sleep(0)}),
            )
        asyncio.run(two())
        """
    seen = run(adapter=WAITING, body=textwrap.dedent(body) + REVIEW)
    assert seen.operation("decide").returned == _returned(("judged", False, 2))
    assert seen.decisions().status == "unqualified"


def test_a_call_cancelled_while_it_waits_is_recorded_as_raised(run: Run) -> None:
    body = """
        async def cancelled():
            one = adapter_1.Adapter()
            task = asyncio.ensure_future(
                one.decide(request={'amount': 3, 'before': asyncio.sleep(60)})
            )
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        asyncio.run(cancelled())
        """
    seen = run(adapter=WAITING, body=textwrap.dedent(body) + REVIEW)
    assert seen.operation("decide") == ports.OperationCalls(DECISIONS, "decide", 1, 1, ())


# ── the case ─────────────────────────────────────────────────────────────────


def test_a_case_that_called_the_port_and_failed_fails_it(run: Run) -> None:
    seen = run(body=with_ports.BOTH + "\nassert False, 'wrong'")
    assert seen.outcomes[CASE].verdict == "fail"
    result = seen.decisions()
    assert (result.status, result.reasons) == (
        "failed",
        (f"case {CASE} called the port and failed",),
    )


def test_a_case_that_called_the_port_and_broke_off_is_an_error(run: Run) -> None:
    result = run(body=with_ports.BOTH + "\nraise RuntimeError").decisions()
    assert (result.status, result.reasons) == (
        "error",
        (f"case {CASE} called the port and ended in an error",),
    )


def test_only_a_case_that_passed_proves_anything(run: Run) -> None:
    seen = run()
    seen.outcomes[CASE] = dataclasses.replace(seen.outcomes[CASE], verdict="unresolved")
    assert seen.decisions().status == "unqualified"


def test_a_failed_case_that_never_called_the_port_says_nothing_about_it(run: Run) -> None:
    seen = run(body="assert False")
    assert seen.outcomes[CASE].verdict == "fail"
    assert seen.decisions().status == "unqualified"


# ── the watcher ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("sys.monitoring.set_events(4, 0)", "events were changed"),
        ("sys.monitoring.free_tool_id(4)", "id was released or taken"),
        (
            "sys.monitoring.free_tool_id(4)\nsys.monitoring.use_tool_id(4, 'other')",
            "id was released or taken",
        ),
        (
            "sys.monitoring.register_callback(4, sys.monitoring.events.PY_START, None)",
            "callback of the watcher was replaced",
        ),
        (
            "code = adapter_1.Adapter.decide.__code__\nsys.monitoring.set_local_events(4, code, 0)",
            "changed in an adapter operation",
        ),
        (
            "events = sys.monitoring.get_events(4)\n"
            "def late(request):\n"
            "    sys.monitoring.set_events(4, events)\n"
            "    return {'accepted': True}\n"
            "adapter_1._provided_0 = late\n"
            "sys.monitoring.set_events(4, 0)\n"
            "asyncio.run(adapter_1.Adapter().decide(request={}))",
            "not seen to start",
        ),
        (
            "text = 'class Adapter:\\n async def decide(self, *, request):\\n'\n"
            "text += '  return (\"judged\", {})'\n"
            "own = {}\n"
            "exec(compile(text, adapter_1.__file__, 'exec'), own)\n"
            "asyncio.run(own['Adapter']().decide(request={}))",
            "another body ran under the name",
        ),
    ],
    ids=[
        "events",
        "freed",
        "taken",
        "callback",
        "events in the adapter",
        "switched off and on",
        "forged",
    ],
)
def test_a_disturbed_watcher_is_an_error_and_never_an_absence(
    run: Run, body: str, reason: str
) -> None:
    seen = run(body=with_ports.BOTH + "\n" + body)
    assert seen.outcomes[CASE].verdict == "pass"  # the case's own verdict is not touched
    assert reason in str(seen.calls.problem)
    result = seen.decisions()
    assert result.status == "error"
    assert reason in result.reasons[0]


def test_the_watcher_is_silent(run: Run) -> None:
    """A case may listen for audit events. It hears those of its own code and none of the guard."""
    body = """
        heard, on = [], False
        sys.addaudithook(lambda event, _: heard.append(event) if on else None)
        call = adapter_1.Adapter().decide(request={'amount': 3})
        again = adapter_1.Adapter().decide(request=None)
        on = True
        try:
            call.send(None)
        except StopIteration:
            pass
        try:
            again.send(None)
        except AttributeError:
            pass
        on = False
        assert heard == [], heard
        """
    seen = run(body=textwrap.dedent(body) + REVIEW)
    assert seen.outcomes[CASE].detail.startswith("outcome record: pass")
    assert seen.operation("decide").started == 2


# ── watching changes nothing ─────────────────────────────────────────────────

# An object that answers nothing but a call. Whoever asks it anything else ends the case.
TOUCHY = """
def refuse(*_):
    raise BaseException('touched')
class Touchy:
    __eq__ = __ne__ = __hash__ = __repr__ = __str__ = __bool__ = __len__ = __iter__ = refuse
    __getattribute__ = __getattr__ = __format__ = __index__ = __contains__ = __getitem__ = refuse
    def __call__(self, *given):
        return {'accepted': True}
"""


BEFORE, AFTER = with_ports.BOTH + "\n", "\n" + with_ports.BOTH


@pytest.mark.parametrize(
    ("body", "whole"),
    [
        ("adapter_1._provided_0 = Touchy()\n" + DIRECT.format("adapter_1.Adapter()"), True),
        (
            "name = 'l9_syn_core.behavior'\nreal = sys.modules[name]\n"
            f"sys.modules[name] = Touchy(){AFTER}\nsys.modules[name] = real",
            True,
        ),
        (
            "import types\n"
            "class Module(types.ModuleType):\n"
            "    def __getattribute__(self, name):\n"
            "        raise BaseException('touched')\n"
            "name = 'l9_syn_core.behavior'\nreal = sys.modules[name]\n"
            f"sys.modules[name] = Module(name){AFTER}\nsys.modules[name] = real",
            True,
        ),
        (f"del sys.modules['l9_syn_core.behavior']{AFTER}", True),
        (
            "sys.monitoring.register_callback(4, sys.monitoring.events.PY_START, Touchy())\n"
            "sys.monitoring.register_callback(4, sys.monitoring.events.PY_START, Touchy())",
            False,
        ),
        (
            f"{BEFORE}for name in ('get_tool', 'get_events', 'get_local_events', 'DISABLE',"
            " 'restart_events', 'register_callback', 'set_local_events', 'events'):\n"
            f"    setattr(sys.monitoring, name, Touchy()){AFTER}",
            True,
        ),
        (f"import _thread, json\njson.dumps = _thread.get_ident = Touchy(){AFTER}", True),
        (
            "import os\nfor name in list(os.environ):\n"
            "    if name.endswith(('_ADAPTERS', '_PORT_CALLS')):\n"
            f"        del os.environ[name]{AFTER}",
            True,
        ),
        (
            "class Name(str):\n"
            "    __hash__ = __eq__ = refuse\n"
            "def quiet():\n    pass\n"
            "quiet.__code__ = quiet.__code__.replace(co_filename=Name('x'), co_name=Name('y'))\n"
            "quiet()",
            True,
        ),
        (
            "class Names(type(sys)):\n    __dict__ = property(refuse)\n"
            f"sys.modules['l9_syn_core.behavior'].__class__ = Names{AFTER}",
            True,
        ),
        (
            "import l9_syn_core\n"
            "class Name(str):\n    __eq__ = refuse\n    __hash__ = str.__hash__\n"
            "judge = l9_syn_core.judge\nbody = judge.__code__\n"
            "judge.__code__ = body.replace(co_name=Name('judge'))\n"
            f"{with_ports.BOTH}\njudge.__code__ = body{AFTER}",
            True,
        ),
        (
            "class Name(str):\n    count = refuse\n"
            "real = adapter_1.Adapter.decide.__code__\ndef quiet():\n    pass\n"
            "quiet.__code__ = quiet.__code__.replace(\n"
            "    co_filename=real.co_filename, co_name='decide', co_qualname=Name('decide'))\n"
            "quiet()",
            True,
        ),
        (
            "def deep(n):\n    return n and deep(n - 1)\n"
            "try:\n    deep(10 ** 6)\nexcept RecursionError:\n    pass",
            True,
        ),
    ],
    ids=[
        *("the package", "a module", "a module of its own class", "a module is gone"),
        *("a callback", "the monitoring functions", "the standard library"),
        *("the environment", "names", "a dictionary of its own", "the name of a body"),
        *("a qualified name", "the stack"),
    ],
)
def test_a_case_is_as_it_would_be_unwatched(
    run: Run, tmp_path: Path, body: str, whole: bool
) -> None:
    watched = run(body=TOUCHY + body).outcomes[CASE]
    if not whole:  # there is no watcher to disturb, so the id has to be taken first
        body = "sys.monitoring.use_tool_id(4, 'own')\n" + body
    other = with_ports.app(tmp_path / "other", TOUCHY + body, change=_unlisted)
    alone = run(other).outcomes[CASE]
    assert alone.port_calls is None
    assert (watched.verdict, watched.detail) == (alone.verdict, alone.detail)
    assert watched.verdict == "pass", watched.detail
    # And nothing the case did to what the guard uses took the record away.
    assert watched.port_calls is not None
    assert (watched.port_calls.problem is None) is whole
    if body.startswith(BEFORE):
        calls = watched.port_calls.of(DECISIONS).values()
        assert [c.returned for c in calls] == [_returned(("judged", True, 2))] * 2


# What the watcher would run or let out if it compared, looked up or called as programs usually do.
OWN = """
import builtins
import l9_syn_core
judge = l9_syn_core.judge
class Table(bytes):
    __eq__ = __ne__ = __hash__ = refuse
class Text(str):
    __eq__ = refuse
    __hash__ = str.__hash__
class Names(tuple):
    __eq__ = __ne__ = __hash__ = __iter__ = __len__ = refuse
def once(call):
    try:
        call.send(None)
    except StopIteration:
        pass
def decide():
    once(adapter_1.Adapter().decide(request={'amount': 3}))
def among(function, **parts):
    real = function.__code__
    function.__code__ = real.replace(**parts)
    decide()
    function.__code__ = real
"""
LISTENER = """
import pytest
def listen(event, _):
    if event.startswith('sys.monitoring'):
        {}
sys.addaudithook(listen)
"""
# ``isinstance`` is not among them: the package's function calls that itself.
BUILT_IN = "all any dict float frozenset getattr issubclass len list sum tuple type zip"
STRANGE: dict[str, tuple[str, bool]] = {
    # body of the case, and whether the record says what was called
    "the line table of the package's function": (
        "among(judge, co_linetable=Table(judge.__code__.co_linetable))",
        True,
    ),
    "the exception table of the package's function": (
        "among(judge, co_exceptiontable=Table(judge.__code__.co_exceptiontable))",
        True,
    ),
    "the names of the package's function": (
        "among(judge, co_names=Names(judge.__code__.co_names))",
        True,
    ),
    "a constant of the package's function": (
        "among(judge, co_consts=(Touchy(), *judge.__code__.co_consts[1:]))",
        True,
    ),
    "the line table of an operation": (
        "real = adapter_1.Adapter.decide\n"
        "among(real, co_linetable=Table(real.__code__.co_linetable))",
        False,
    ),
    "the name of a module": (
        "name = 'l9_syn_core.behavior'\nreal = sys.modules.pop(name)\nown = Text(name)\n"
        "sys.modules[own] = real\ndecide()\ndel sys.modules[own]\nsys.modules[name] = real",
        True,
    ),
    "the built-in functions": (
        "call = adapter_1.Adapter().decide(request={'amount': 3})\n"
        f"names = {BUILT_IN!r}.split()\nreal = {{n: getattr(builtins, n) for n in names}}\n"
        "vars(builtins).update(dict.fromkeys(names, refuse))\n"
        "try:\n    once(call)\nfinally:\n    vars(builtins).update(real)",
        True,
    ),
    **{
        f"a listener: {raised}": (f"decide()\n{LISTENER.format(raised)}", False)
        for raised in (
            *("pytest.fail('heard')", "pytest.exit('heard')", "sys.exit(3)"),
            *("raise KeyboardInterrupt", "raise BaseException('heard')", "raise ValueError"),
        )
    },
    "a listener, and another suppress": (
        "import contextlib\ncontextlib.suppress = refuse\n"
        + LISTENER.format("raise ValueError('heard')"),
        False,
    ),
}


@pytest.mark.parametrize("name", list(STRANGE))
def test_a_case_has_the_verdict_it_would_have_unwatched(
    run: Run, tmp_path: Path, name: str
) -> None:
    body, whole = STRANGE[name]
    watched = run(body=TOUCHY + OWN + body).outcomes[CASE]
    alone = run(with_ports.app(tmp_path / "other", TOUCHY + OWN + body, change=_unlisted))
    assert alone.outcomes[CASE].port_calls is None
    assert watched.verdict == alone.outcomes[CASE].verdict == "pass", watched.detail
    assert watched.detail == alone.outcomes[CASE].detail
    assert watched.port_calls is not None
    assert (watched.port_calls.problem is None) is whole
    if whole:
        (decide,) = watched.port_calls.of(DECISIONS).values()
        # A built-in function of the case's own changes neither the body nor the module.
        assert decide.returned == _returned(("judged", name == "the built-in functions", 1))


SAME = """
def plain(a, b=1, *c, d=2, **e):
    "text"
    return a + 1, b"x", None, ..., True, 1.5, -0.0, 2j, a in {1, 2, "x"}, (1, (2, "y"))

def nested(a):
    def inner():
        return a
    try:
        return [i for i in inner()]
    except ValueError:
        return lambda x: x
"""


@pytest.mark.parametrize(
    ("old", "new"),
    [
        *(("", ""), ("plain", "other"), ("a, b=1", "a, /, b=1"), ("*c, d=2", "*, d=2, c=3")),
        *(('"text"', '"texts"'), ("a + 1", "a + True"), ("a + 1", "a - 1"), ('b"x"', 'b"y"')),
        *(("True, 1.5", "1, 1.5"), ("1.5", "1.25"), ("-0.0", "0.0"), ("2j", "3j"), ("2j", "-2j")),
        *(("1, 2, ", "2, 1, "), ('1, 2, "x"', '1, 2, "y"'), ('1, 2, "x"', '1, True, 2, "x"')),
        *(('(2, "y")', "(2,)"), ('(2, "y")', '(2, "z")'), ("None, ...", "..., None")),
        *(("def inner():", "async def inner():"), ("return a\n", "return a  # said\n")),
        *(("ValueError", "TypeError"), ("lambda x: x", "lambda y: y"), ("nested(a)", "nested(b)")),
        *(("def nested", "\ndef nested"), ("lambda x: x", "lambda x: -x")),
    ],
)
def test_two_bodies_are_the_same_when_python_says_so(old: str, new: str) -> None:
    """The guard compares them part by part, because ``==`` would run code of the case."""
    same = runpy.run_path(str(resource_path(GUARD_RESOURCE)))["_same"]

    def bodies(source: str) -> list[CodeType]:
        whole = compile(source, "x", "exec")
        return [whole, *(c for c in whole.co_consts if isinstance(c, CodeType))]

    one, other = bodies(SAME), bodies(SAME.replace(old, new) if old else SAME)
    assert len(one) == len(other) == 3
    assert [same(a, b) for a in one for b in other] == [a == b for a in one for b in other]
    assert same(one[1], one[1].replace(co_name="plain"))
    assert not same(one[1], None)


def _outer(a: int, /, b: int, *, c: int) -> Any:
    def inner() -> int:
        return a + b

    return inner, b"x", 1.5, c


BODY = _outer.__code__
INNER = _outer(1, 2, c=3)[0].__code__
PARTS: list[tuple[CodeType, Doc]] = [
    (BODY, {"co_name": "other"}),
    (BODY, {"co_argcount": 1, "co_kwonlyargcount": 2}),
    (BODY, {"co_posonlyargcount": 0}),
    (BODY, {"co_kwonlyargcount": 0}),
    (BODY, {"co_flags": BODY.co_flags | 0x100000}),
    (BODY, {"co_firstlineno": 1}),
    (BODY, {"co_code": BODY.co_code[:-2] + b"\t\0"}),
    (BODY, {"co_names": ("other",)}),
    (BODY, {"co_varnames": ("other", *BODY.co_varnames[1:])}),
    (BODY, {"co_cellvars": ("a", "other")}),
    (INNER, {"co_freevars": ("a", "other")}),
    (BODY, {"co_linetable": b"x"}),
    (BODY, {"co_exceptiontable": b"x"}),
]


@pytest.mark.parametrize("at", range(len(PARTS)))
def test_bodies_that_differ_in_one_part_are_two(at: int) -> None:
    same = runpy.run_path(str(resource_path(GUARD_RESOURCE)))["_same"]
    body, change = PARTS[at]
    other = body.replace(**change)
    assert body != other
    assert not same(body, other)
    assert same(other, body.replace(**change))


@pytest.mark.parametrize(
    ("one", "other"),
    [
        *(
            (0.0, -0.0),
            (1.5, 1.25),
            (1, 1.0),
            (1, True),
            ("a", b"a"),
            ((1, 2), (1,)),
            ((1,), (1, 2)),
        ),
        *((complex(1, 2), complex(1, 3)), (complex(1, 2), complex(2, 2)), (None, ...)),
        *((complex(0.0, 1), complex(-0.0, 1)), ((1, (2, 3)), (1, (2, 4)))),
        *((frozenset({1, 2}), frozenset({1, 3})), (frozenset({1, 2}), frozenset({1, 2, 3}))),
        *((frozenset({1, 2, 3}), frozenset({1, 2})), (frozenset({1}), frozenset({True}))),
    ],
)
def test_constants_that_differ_make_two_bodies(one: Any, other: Any) -> None:
    same = runpy.run_path(str(resource_path(GUARD_RESOURCE)))["_same"]
    bodies = [BODY.replace(co_consts=(value,)) for value in (one, other)]
    assert bodies[0] != bodies[1]
    assert not same(*bodies)
    again = BODY.replace(co_consts=(copy.deepcopy(one),))
    assert again == bodies[0]
    assert same(again, bodies[0])


def _guard_alone(tmp_path: Path, before: str) -> Doc:
    """The guard loaded outside pytest, after ``before`` ran in the same interpreter."""
    script = tmp_path / "alone.py"
    script.write_text(
        "import json, runpy, sys\n"
        + before
        + f"\nguard = runpy.run_path({str(resource_path(GUARD_RESOURCE))!r})\n"
        + "print(json.dumps(guard['port_calls']()))\n"
    )
    adapters = {"/a.py": {"port_ref": DECISIONS, "operations": ["decide"], "package_root": "/p"}}
    done = subprocess.run(
        [sys.executable, "-I", str(script)],
        env={"L9_CONFORMANCE_ADAPTERS": json.dumps(adapters)},
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


def test_an_id_that_was_taken_before_the_case_is_an_error(tmp_path: Path) -> None:
    record = _guard_alone(tmp_path, "sys.monitoring.use_tool_id(4, 'other')")
    assert record["watched"] is True
    assert "held the watcher's id" in record["disturbed"]


def test_an_adapter_that_cannot_be_read_is_an_error_and_stops_no_case(tmp_path: Path) -> None:
    record = _guard_alone(tmp_path, "")
    assert "could not be read" in record["disturbed"]


@pytest.mark.parametrize(
    ("files", "found"),
    [
        ({"__init__.py": "def judge(r):\n    return r\n"}, "pack"),
        ({"__init__.py": "from .a import b as judge\n", "a.py": "def b(r): ...\n"}, "pack.a"),
        ({"__init__.py": "from pack.a import judge\n", "a.py": "def judge(r): ...\n"}, "pack.a"),
        (
            {
                "__init__.py": "from .s import judge\n",
                "s/__init__.py": "from ..a import judge\n",
                "a.py": "async def judge(r): ...\n",
            },
            "pack.a",
        ),
        ({"__init__.py": "def judge(r): ...\njudge = print\n"}, None),
        ({"__init__.py": "if 1:\n    def judge(r): ...\n"}, None),
        ({"__init__.py": "@print\ndef judge(r): ...\n"}, None),
        ({"__init__.py": "from .missing import judge\n"}, None),
        ({"__init__.py": "from . import judge\n"}, None),
        ({"__init__.py": "def __getattr__(name): ...\n"}, None),
        ({"__init__.py": "def judge(:\n"}, None),
    ],
)
def test_the_function_of_the_package_is_read_from_its_files(
    tmp_path: Path, files: dict[str, str], found: str | None
) -> None:
    """Where they do not settle which function it is, no call is known to reach it."""
    for name, text in files.items():
        path = tmp_path / "pack" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    guard = runpy.run_path(str(resource_path(GUARD_RESOURCE)))
    bound = guard["_bound_function"](str(tmp_path), "pack", "judge")
    assert (bound[0] if bound else None) == found


def test_a_record_too_deep_to_read_is_no_record(tmp_path: Path) -> None:
    path = tmp_path / "calls.json"
    path.write_text("[" * 200_000)
    assert ports.read_calls(path, ()).problem == "no readable record of port calls"


def test_an_interpreter_that_cannot_watch_leaves_no_record_and_the_reason(
    run: Run, tmp_path: Path
) -> None:
    path = tmp_path / "calls.json"
    path.write_text(json.dumps(_guard_alone(tmp_path, "del sys.monitoring")))
    calls = ports.read_calls(path, ())
    assert calls == ports.PortCalls(unwatched=".".join(map(str, sys.version_info[:3])))
    seen = run()
    seen.outcomes = {
        name: dataclasses.replace(o, port_calls=calls) for name, o in seen.outcomes.items()
    }
    result = seen.decisions()
    assert result.status == "unqualified"
    assert "only 3.12 or newer" in result.reasons[0]


# ── the record ───────────────────────────────────────────────────────────────

RECORDED: Doc = {
    "port_ref": DECISIONS,
    "operation": "decide",
    "started": 1,
    "raised": 0,
    "returned": [{"outcome": "judged", "reached": True, "calls": 1}],
}
GOOD: Doc = {"watched": True, "disturbed": None, "operations": [RECORDED]}


def _changed(*path: str | int, value: Any) -> Doc:
    document = json.loads(json.dumps(GOOD))
    target = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return document


@pytest.mark.parametrize(
    "record",
    [
        "not json",
        "[]",
        "{}",
        json.dumps(_changed("watched", value=1)),
        json.dumps(_changed("operations", value=None)),
        json.dumps(_changed("operations", value=[RECORDED, RECORDED])),
        json.dumps(_changed("operations", 0, "port_ref", value=with_ports.LEDGER)),
        json.dumps(_changed("operations", 0, "port_ref", value=[])),
        json.dumps(_changed("operations", 0, "operation", value="other")),
        json.dumps(_changed("operations", 0, "started", value=True)),
        json.dumps(_changed("operations", 0, "started", value=0)),
        json.dumps(_changed("operations", 0, "raised", value=-1)),
        json.dumps(_changed("operations", 0, "returned", 0, "reached", value="yes")),
        json.dumps(_changed("operations", 0, "returned", 0, "outcome", value=1)),
        json.dumps(_changed("operations", 0, "returned", 0, "calls", value=2)),
    ],
)
def test_a_record_that_is_not_exactly_readable_is_an_error(tmp_path: Path, record: str) -> None:
    adapter = ports.Adapter("a", "l9_syn_app/adapter_1.py", "d", CORE, "m")
    known = [
        ports.Port(
            DECISIONS,
            ports.CONSUMED_PACKAGE,
            {"decide": frozenset({"judged"})},
            adapter,
            None,
            False,
        ),
        ports.Port(with_ports.LEDGER, ports.READ_PROVIDER, {"decide": frozenset({"judged"})}),
    ]
    path = tmp_path / "calls.json"
    path.write_text(json.dumps(GOOD))
    assert ports.read_calls(path, known).problem is None
    path.write_text(record)
    calls = ports.read_calls(path, known)
    assert calls == ports.PortCalls(problem="no readable record of port calls")
    receipts = {CORE: {"manifest_digest": "m", "birth_passable": True}}
    (result, _) = ports.derive(known, [ports.Case("c", "pass", calls)], receipts)
    assert result.status == "error"
    path.unlink()
    assert ports.read_calls(path, known).problem is not None


@pytest.mark.parametrize(
    ("said", "instead"),
    [
        ('"disturbed": null', '"disturbed": "moved", "disturbed": null'),
        ('"watched": true', '"watched": false, "python": "3.11", "watched": true'),
        ('"reached": true', '"reached": false, "reached": true'),
        ('"started": 1', '"started": 1, "more": NaN'),
        ('"started": 1', '"started": 1, "more": Infinity'),
        ('"started": 1', '"started": 1, "more": -Infinity'),
    ],
)
def test_a_record_that_says_two_things_is_an_error(tmp_path: Path, said: str, instead: str) -> None:
    """A lenient reader keeps the last of two equal names, and that one looks right."""
    adapter = ports.Adapter("a", "l9_syn_app/adapter_1.py", "d", CORE, "m")
    operations = {"decide": frozenset({"judged"})}
    known = [ports.Port(DECISIONS, ports.CONSUMED_PACKAGE, operations, adapter, None, False)]
    path, text = tmp_path / "calls.json", json.dumps(GOOD)
    path.write_text(text)
    assert ports.read_calls(path, known).problem is None
    assert text.count(said) == 1
    path.write_text(text.replace(said, instead))
    calls = ports.read_calls(path, known)
    assert calls == ports.PortCalls(problem="no readable record of port calls")
    receipts = {CORE: {"manifest_digest": "m", "birth_passable": True}}
    (result,) = ports.derive(known, [ports.Case("c", "pass", calls)], receipts)
    assert result.status == "error"


@pytest.mark.parametrize(
    ("more", "why"),
    [
        ('"schema": "another", ', "names a member twice in one object"),
        ('"more": NaN, ', "holds a number that is not JSON"),
        ('"more": Infinity, ', "holds a number that is not JSON"),
    ],
)
def test_a_receipt_of_a_consumed_package_is_read_strictly(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, more: str, why: str
) -> None:
    """A receipt that is valid, and the same with one thing more in it."""
    monkeypatch.setattr(golden, "CORE_SOURCE", with_ports.CORE_SOURCE)
    core = golden.core(tmp_path / "core", golden.Spec())
    receipt = run_closure(ClosureRunRequest(core, core.parent, catalog_index=CATALOG_INDEX))
    path = tmp_path / "core-receipt.json"
    path.write_text(json.dumps(receipt))
    app = with_ports.app(tmp_path)
    composition = run(app, receipts=(path,)).composition
    assert composition is not None
    assert set(composition.receipts) == {CORE}
    path.write_text(json.dumps(receipt).replace("{", "{" + more, 1))
    with pytest.raises(runner.RunnerRefusal, match=why):
        run(app, receipts=(path,))


def test_a_case_without_a_record_is_an_error(run: Run) -> None:
    seen = run()
    seen.outcomes[CASE] = dataclasses.replace(seen.outcomes[CASE], port_calls=None)
    assert seen.decisions().status == "error"


# ── what the manifest must say ───────────────────────────────────────────────


def _adapter(**changes: Any) -> with_ports.Change:
    def change(manifest: Doc, contract: Doc) -> None:
        manifest["emission"]["generated_outbound_adapters"][0].update(changes)

    return change


def _handwritten(manifest: Doc, contract: Doc) -> None:
    for artifact in manifest["emission"]["artifacts"]:
        if artifact["path"] == with_ports.ADAPTER_PATH:
            artifact["classification"] = "product_source"


def _unlisted(manifest: Doc, contract: Doc) -> None:
    manifest["emission"]["generated_outbound_adapters"] = []


def _twice(manifest: Doc, contract: Doc) -> None:
    manifest["emission"]["generated_outbound_adapters"] *= 2


def _shared(manifest: Doc, contract: Doc) -> None:
    adapters = manifest["emission"]["generated_outbound_adapters"]
    adapters.append({**adapters[0], "port_ref": with_ports.CLOCK})
    manifest["emission"]["generated_behavior"][0]["ports"][-1]["supplied_by"] = "generated_adapter"


def _also_a_store(manifest: Doc, contract: Doc) -> None:
    manifest["port_realizations"].append(
        {"port_ref": DECISIONS, "document": {"schema": "l9.record-store/v1"}}
    )


def _composed_by_hand(manifest: Doc, contract: Doc) -> None:
    manifest["emission"]["generated_behavior"][0]["ports"][0]["supplied_by"] = "composition_root"


def _other_contract(manifest: Doc, contract: Doc) -> None:
    manifest["emission"]["generated_behavior"][0]["behavior_contract_digest"] = "sha256:0"


def _no_operations(manifest: Doc, contract: Doc) -> None:
    manifest["emission"]["generated_behavior"][0]["ports"][0]["operations"] = []


def _undeclared_operation(manifest: Doc, contract: Doc) -> None:
    del contract["ports"][0]["operations"][0]


def _listed(name: str, **changes: Any) -> with_ports.Change:
    """An operation of the port is listed again, first or last, with something else said of it."""

    def change(manifest: Doc, contract: Doc) -> None:
        operations = contract["ports"][0]["operations"]
        again = copy.deepcopy(next(o for o in operations if o["operation"] == name)) | changes
        operations.append(again)

    return change


def _listed_first(manifest: Doc, contract: Doc) -> None:
    _listed("decide", outcomes=[{"outcome": "other"}])(manifest, contract)
    contract["ports"][0]["operations"].reverse()


def _port_listed(at: int) -> with_ports.Change:
    def change(manifest: Doc, contract: Doc) -> None:
        other = copy.deepcopy(contract["ports"][0])
        for operation in other["operations"]:
            operation["outcomes"] = [{"outcome": "other"}]
        contract["ports"].insert(at, other)

    return change


def _outcome_listed(manifest: Doc, contract: Doc) -> None:
    outcomes = contract["ports"][0]["operations"][0]["outcomes"]
    outcomes.append({**outcomes[0], "class": "unavailable"})


STATED_TWICE: dict[str, with_ports.Change] = {
    "an operation as read and as external": _listed("decide", **{"class": "external"}),
    "an operation with other outcomes, last": _listed("decide", outcomes=[{"outcome": "other"}]),
    "an operation with other outcomes, first": _listed_first,
    "an operation in the same words": _listed("review"),
    "the port with other outcomes, first": _port_listed(0),
    "the port with other outcomes, last": _port_listed(1),
    "an outcome of an operation": _outcome_listed,
}


@pytest.mark.parametrize("name", list(STATED_TWICE))
def test_a_port_its_contract_states_in_two_ways_is_not_stated(run: Run, name: str) -> None:
    seen = run(change=STATED_TWICE[name])
    assert {o.verdict for o in seen.outcomes.values()} == {"pass"}
    result = seen.decisions()
    assert (result.behind, result.status) == (ports.NOT_STATED, "unqualified")
    assert "in two ways" in "\n".join(result.reasons)
    assert "qualified" not in [p.status for p in result.proofs]
    # Nothing is said against the ports the contract states once.
    assert seen.results()[with_ports.LOOKUP].behind == ports.READ_PROVIDER


@pytest.mark.parametrize(
    ("old", "new", "twice"),
    [
        ("class: read", "class: external\n    class: read", True),
        ("operation: decide", "operation: other\n    operation: decide", True),
        ("schema: ", "schema: another\nschema: ", True),
        ("class: read", "class: read  # said once", False),
    ],
)
def test_a_contract_that_gives_one_name_twice_states_no_port(
    run: Run, old: str, new: str, twice: bool
) -> None:
    """Its digest is over what was read, and reading keeps the last of the two."""
    composition = run().composition
    assert composition is not None
    path = composition.package_dir / with_ports.CONTRACT_PATH
    text = path.read_text()
    assert old in text
    changed = text.replace(old, new, 1)
    assert yaml.safe_load(changed) == yaml.safe_load(text)
    path.write_text(changed)
    consumed = [provider for _, provider in composition.consumed]
    found = ports.read_ports(composition.package, composition.package_dir, consumed)
    decisions = next(p for p in found if p.port_ref == DECISIONS)
    assert (decisions.behind == ports.NOT_STATED) is twice
    assert ("in two ways" in str(decisions.problem)) is twice


def test_a_contract_that_repeats_a_part_by_reference_says_it_once(tmp_path: Path) -> None:
    twice = ports._names_twice  # pyright: ignore[reportPrivateUsage]
    assert not twice(b"a: &x {b: 1, c: 2}\nd: *x\ne: [*x, *x]\n")
    assert not twice(b"a: &x [*x, 1]\n")
    assert not twice(b"")
    assert twice(b"a: [1, {b: 1, 'b': 2}]\n")
    assert twice(b"{? {a: 1, a: 2} : 1}\n")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_handwritten, "not recorded as generated"),
        (_unlisted, "contradicts itself"),
        (_twice, "lists 2 generated adapters"),
        (_shared, "also answers another port"),
        (_also_a_store, "contradicts itself"),
        (_composed_by_hand, "contradicts itself"),
        (_adapter(path="src/l9_syn_app/other.py"), "not a module of the package"),
        (_adapter(path="l9_syn_app/adapter_1.py"), "not a module of the package"),
        (_adapter(package_manifest_digest="sha256:0"), "not a bound consumed package"),
        (_adapter(product_ref="l9.other"), "not a bound consumed package"),
        (_other_contract, "not stated by a bound behavior contract"),
        (_no_operations, "not stated by a bound behavior contract"),
        (_undeclared_operation, "no outcome for the operation decide"),
    ],
)
def test_a_port_the_manifest_does_not_settle_stays_open_and_changes_no_case(
    run: Run, change: with_ports.Change, reason: str
) -> None:
    seen = run(change=change)
    assert {o.verdict for o in seen.outcomes.values()} == {"pass"}
    result = seen.decisions()
    assert result.status == "unqualified"
    assert reason in "\n".join(result.reasons)


def test_a_contract_outside_the_package_is_not_read(run: Run, tmp_path: Path) -> None:
    def change(manifest: Doc, contract: Doc) -> None:
        (tmp_path / "closure/outside.yaml").write_text(yaml.safe_dump(contract))
        manifest["emission"]["generated_behavior"][0]["behavior_contract_path"] = "../outside.yaml"

    reasons = "\n".join(run(change=change).decisions().reasons)
    assert "not stated by a bound behavior contract" in reasons


def test_a_manifest_that_changed_after_it_was_verified_says_nothing(run: Run) -> None:
    composition = run().composition
    assert composition is not None
    package = dataclasses.replace(composition.package, manifest_digest="sha256:0")
    consumed = [provider for _, provider in composition.consumed]
    found = ports.read_ports(package, composition.package_dir, consumed)
    assert {(p.behind, p.adapter) for p in found} == {("not_stated", None)}
    assert all("changed after it was verified" in str(p.problem) for p in found)


def test_an_outcome_counts_only_when_every_contract_that_uses_the_operation_declares_it() -> None:
    port = {"operations": ["decide"]}
    both = frozenset({"judged", "unavailable"})
    uses = [
        (port, {DECISIONS: {"decide": ("read", both)}}),
        (port, {DECISIONS: {"decide": ("read", frozenset({"judged", "other"}))}}),
    ]
    found = ports._operations(DECISIONS, uses)  # pyright: ignore[reportPrivateUsage]
    assert found == ({"decide": frozenset({"judged"})}, {"decide": "read"}, None)


def _places(value: Any, at: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    items: Any = ()
    if isinstance(value, dict):
        items = cast(Doc, value).items()
    elif isinstance(value, list):
        items = enumerate(cast(list[Any], value))
    return [at, *(place for key, inner in items for place in _places(inner, (*at, key)))]


def test_no_odd_value_anywhere_in_the_manifest_stops_anything(run: Run) -> None:
    """Every place of the manifest and of the contract, with values of every other kind."""
    composition = run().composition
    assert composition is not None
    consumed = [provider for _, provider in composition.consumed]
    files = [composition.package_dir / n for n in (MANIFEST_REL, with_ports.CONTRACT_PATH)]
    documents: list[Doc] = [yaml.safe_load(f.read_text()) for f in files]
    package = composition.package
    values: tuple[Any, ...] = (None, [], 7, "\0", ["generated"], {"a": []})
    tried = 0
    for which, document in enumerate(documents):
        for i, place in enumerate(_places(document)[1:]):
            for odd in values[i % 2 :: 2]:
                changed = copy.deepcopy(documents)
                target = changed[which]
                for key in place[:-1]:
                    target = target[key]
                target[place[-1]] = odd
                if which == 1:
                    behaviors = changed[0]["emission"]["generated_behavior"]
                    behaviors[0]["behavior_contract_digest"] = sha256_canonical(changed[1])
                for file, content in zip(files, changed, strict=True):
                    file.write_text(json.dumps(content))
                digest = sha256_canonical(changed[0])
                other = dataclasses.replace(package, manifest_digest=digest)
                found = ports.read_ports(other, composition.package_dir, consumed)
                assert [p.port_ref for p in found] == list(package.ports)
                for result in ports.derive(found, [], {}):
                    assert result.status in ("unqualified", "error")
                tried += 1
    assert tried > 500


def test_a_port_keeps_the_class_of_each_operation(run: Run) -> None:
    composition = run().composition
    assert composition is not None
    assert {p.port_ref: dict(p.classes) for p in composition.ports} == {
        ref: {o["operation"]: o["class"] for o in operations}
        for ref, operations in with_ports.OPERATIONS.items()
    }


def _no_class(manifest: Doc, contract: Doc) -> None:
    contract["ports"][0]["operations"][0]["class"] = "write"


def test_an_operation_of_no_known_class_leaves_the_port_unstated(run: Run) -> None:
    result = run(change=_no_class).decisions()
    assert (result.behind, result.status) == ("not_stated", "unqualified")
    assert "no one class of the operation decide" in "\n".join(result.reasons)
    uses = [
        ({"operations": ["a"]}, {DECISIONS: {"a": (kind, frozenset({"b"}))}})
        for kind in ("read", "commit")
    ]
    _, _, problem = ports._operations(DECISIONS, uses)  # pyright: ignore[reportPrivateUsage]
    assert problem == "its contracts state no one class of the operation a"


def test_the_guard_is_importable_without_any_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("L9_CONFORMANCE_ADAPTERS", raising=False)
    guard = runpy.run_path(str(resource_path(GUARD_RESOURCE)))
    assert guard["port_calls"]()["watched"] is False
