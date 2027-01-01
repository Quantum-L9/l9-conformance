"""The synthetic application of ``composed_closure_golden`` with a generated adapter (ADR-006).

The port ``decisions`` is answered by the consumed core through ``l9_syn_app/adapter_1.py``, in the
compiler's form: one asynchronous method for each operation, one call of the package, an outcome
with its fields. Four more ports have everything else that can stand behind one. All SYNTHETIC.

The first witness only imports the application. The second is the body a test gives.
"""

from __future__ import annotations

import json
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import composed_closure_golden as golden
import yaml

from l9_conformance.digests import sha256_canonical, sha256_file

Doc = dict[str, Any]
Change = Callable[[Doc, Doc], None]  # the package manifest and the behavior contract

PORT: Final = "urn:l9:synthetic-app:port:"
DECISIONS: Final = f"{PORT}decisions:1.0"
LEDGER: Final = f"{PORT}ledger:1.0"
LOOKUP: Final = f"{PORT}lookup:1.0"
PLATFORM: Final = f"{PORT}platform:1.0"
CLOCK: Final = f"{PORT}clock:1.0"
CASE: Final = "spend.over_the_limit_writes_nothing"
ADAPTER_PATH: Final = "src/l9_syn_app/adapter_1.py"
CONTRACT_PATH: Final = "evidence/behavior-contracts/spend.yaml"

CORE_SOURCE: Final = (
    golden.CORE_SOURCE
    + """

def again(request):
    return {"accepted": request["amount"] <= 10}
"""
)
ADAPTER: Final = '''\
"""Generated (synthetic)."""
from l9_syn_core import judge as _provided_0
from l9_syn_core.behavior import again as _provided_1


class Adapter:
    async def decide(self, *, request):
        given = _provided_0(request)
        if "reason" in given:
            return ("unavailable", {})
        return ("judged", {"accepted": given["accepted"]})

    async def review(self, *, request):
        given = _provided_1(request)
        return ("judged", {"accepted": given["accepted"]})
'''
BEHAVIOR: Final = """\
import asyncio

from l9_syn_app.adapter_1 import Adapter


async def _spend(request, ports):
    outcome, given = await ports["decisions"].decide(request=request)
    if outcome == "judged":
        outcome, given = await ports["decisions"].review(request=request)
    return {"accepted": bool(given.get("accepted"))}


def spend(request, ports=None):
    return asyncio.run(_spend(request, ports or {"decisions": Adapter()}))
"""
BOTH: Final = "assert not l9_syn_app.spend({'amount': 11})['accepted']"
_HEAD: Final = """\
import asyncio
import sys

import l9_syn_app
from l9_syn_app import adapter_1


def _nothing():
    assert callable(l9_syn_app.spend)


def _body():
"""
_TAIL: Final = f"""

WITNESSES = {{"spend.within_the_limit_is_written": _nothing, "{CASE}": _body}}
"""


def witnesses(body: str) -> str:
    return _HEAD + textwrap.indent(textwrap.dedent(body).strip("\n"), "    ") + "\n" + _TAIL


def _operation(name: str, kind: str, *outcomes: str) -> Doc:
    return {"operation": name, "class": kind, "outcomes": [{"outcome": o} for o in outcomes]}


OPERATIONS: Final[dict[str, list[Doc]]] = {
    DECISIONS: [
        _operation("decide", "read", "judged", "unavailable"),
        _operation("review", "read", "judged", "unavailable"),
    ],
    LEDGER: [
        _operation("find", "read", "found", "unavailable"),
        _operation("keep", "commit", "kept", "refused", "unknown"),
    ],
    LOOKUP: [_operation("look", "read", "found", "unavailable")],
    PLATFORM: [_operation("send", "external", "sent", "refused", "unknown")],
    CLOCK: [_operation("now", "read", "told", "unavailable")],
}


def _unchanged(manifest: Doc, contract: Doc) -> None:
    return None


def app(
    root: Path,
    body: str = BOTH,
    *,
    adapter: str = ADAPTER,
    change: Change = _unchanged,
    closure: golden.Mutate = lambda _: None,
    kind: str = "dependency",
) -> Path:
    """A whole closure; returns closure.json."""
    tree = root / "closure/package"

    def package(manifest: Doc) -> None:
        if manifest["product_ref"] != golden.APP:
            return
        digests = {
            "src/l9_syn_app/behavior.py": golden.write(
                tree / "src/l9_syn_app/behavior.py", BEHAVIOR.encode()
            ),
            ADAPTER_PATH: golden.write(tree / ADAPTER_PATH, adapter.encode()),
        }
        emission = manifest["emission"]
        artifacts = {a["path"]: a["digest"] for a in emission["artifacts"]} | digests
        emission["artifacts"] = [
            {"path": p, "digest": d, "classification": "generated"}
            for p, d in sorted(artifacts.items())
        ]
        core = manifest["consumed_packages"][0]
        emission["generated_outbound_adapters"] = [
            {
                "adapter_ref": "urn:l9:synthetic-app:adapter:CoreDecisions:1.0",
                "package_manifest_digest": core["manifest_digest"],
                "path": ADAPTER_PATH,
                "port_ref": DECISIONS,
                "product_ref": core["product_ref"],
            }
        ]
        manifest["port_realizations"] = [
            {"port_ref": LEDGER, "document": {"schema": "l9.record-store/v1"}},
            {"port_ref": LOOKUP, "document": {"schema": "l9.record-store/v1"}},
            {"port_ref": PLATFORM, "document": {"schema": "l9.unbound-port/v1"}},
        ]
        contract: Doc = {
            "schema": "l9.behavior-contract/v1",
            "ports": [{"port_ref": ref, "operations": ops} for ref, ops in OPERATIONS.items()],
        }
        contract = json.loads(json.dumps(contract))
        behavior = emission["generated_behavior"][0]
        behavior["behavior_contract_path"] = CONTRACT_PATH
        behavior["ports"] = [
            {
                "port_ref": ref,
                "operations": [o["operation"] for o in ops],
                "supplied_by": "generated_adapter" if ref == DECISIONS else "composition_root",
            }
            for ref, ops in OPERATIONS.items()
        ]
        behavior["behavior_contract_digest"] = None
        change(manifest, contract)
        if behavior["behavior_contract_digest"] is None:
            behavior["behavior_contract_digest"] = sha256_canonical(contract)
        digest = golden.write(tree / CONTRACT_PATH, yaml.safe_dump(contract).encode())
        emission["artifacts"].append(
            {"path": CONTRACT_PATH, "digest": digest, "classification": "generated"}
        )

    core = golden.core_package(source=CORE_SOURCE)
    spec = golden.Spec(
        kind=kind,
        witnesses=witnesses(body),
        package=package,
        ports=list(OPERATIONS),
        closure=closure,
    )
    return golden.app(root, spec, bound_core=core)


def call_table(root: Path) -> golden.Mutate:
    """The same application under ``local-call/v2``: the executor calls ``spend`` itself."""
    suite = root / "closure/suite"

    def mutate(closure: Doc) -> None:
        for path in suite.iterdir():
            path.unlink()
        cases = [
            {
                "id": name,
                "disposition": "executable",
                "source_law_refs": ["SYN-SPEND"],
                "setup": [],
                "calls": [{"id": "call", "surface": "spend", "request": {"amount": 11}}],
                "assertions": [
                    {
                        "id": "refused",
                        "law_ref": "SYN-SPEND",
                        "step": "call",
                        "path": "accepted",
                        "predicate": "equals",
                        "operand": False,
                    }
                ],
            }
            for name in ("spend.within_the_limit_is_written", CASE)
        ]
        table = {
            "binding": "local-call/v2",
            "call_convention": "single_mapping_argument",
            "product_ref": golden.APP,
            "closure_digest": golden.CLOSURE_DIGEST,
            "surfaces": {"spend": "l9_syn_app.behavior:spend"},
            "cases": cases,
        }
        golden.write(suite / "l9_local_call_cases.json", json.dumps(table).encode())
        closure["suite_binding"] = "local-call/v2"
        closure["suite_files"] = [
            {"path": p.name, "sha256": sha256_file(p)} for p in sorted(suite.iterdir())
        ]

    return mutate
