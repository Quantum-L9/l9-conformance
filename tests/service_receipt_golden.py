"""The synthetic service of receipt @6: both service profiles, and two ports (ADR-008).

It is the service of ``service_run_golden.py``. Its sign-in port stands on the product's own file,
which the manifest lists as a generated store, so that the service run needs no database. A second
port is answered by the consumed core through a generated adapter. The sign-in evidence is made by
hand here and says what an honest sign-in answers. All of it is SYNTHETIC and says so.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import composed_closure_golden as golden
import service_law_trace as law
import service_run_golden as base
import sign_in_run_golden as signed
import yaml

from l9_conformance.digests import sha256_canonical, sha256_file
from l9_conformance.service import rules
from l9_conformance.service.declared import Declared
from l9_conformance.sign_in import records, run_probe
from l9_conformance.sign_in.credentials import questions

Doc = dict[str, Any]

SIGN_IN: Final = base.SIGN_IN
LIMITS: Final = "urn:l9:synthetic-service:port:limits:1.0"
ADAPTER_PATH: Final = f"src/{base.NAME}/adapter_1.py"
ADAPTER: Final = '''\
"""Generated (synthetic)."""
from l9_syn_core import judge as _provided_0


class Adapter:
    async def decide(self, *, request):
        given = _provided_0(request)
        return ("judged", {"accepted": given["accepted"]})
'''
CALLS: Final = """\
import asyncio

from .adapter_1 import Adapter


def spend(request):
    _, given = asyncio.run(Adapter().decide(request=request))
    return given
"""
DECIDE: Final[Doc] = {
    "operation": "decide",
    "class": "read",
    "parameters": [{"name": "request", "sort": "opaque"}],
    "outcomes": [{"outcome": "judged", "class": "returned", "fields": []}],
}
PROFILES: Final = (law.PROFILE, law.RUNTIME_PROFILE)
CASES: Final = {"ref": "urn:l9:synthetic:service-fixtures:1.0", "digest": "sha256:" + "7" * 64}
Change = Callable[[Doc], None]


def service(
    root: Path,
    *,
    manifest: Change = lambda _: None,
    sign_ins: Any = None,
    calls: str = CALLS,
    adapters: str = base.ADAPTERS,
) -> Path:
    """Write the closure with both profiles bound; return closure.json."""
    tree = root / "closure/package"
    held: Doc = {}

    def contract(made: Doc) -> None:
        made["ports"] = [
            {"port_ref": SIGN_IN, "operations": [signed.OPERATION]},
            {"port_ref": LIMITS, "operations": [DECIDE]},
        ]
        held["contract"] = made

    def compiled(made: Doc) -> None:
        emission = made["emission"]
        (behavior,) = emission["generated_behavior"]
        behavior["behavior_contract_digest"] = sha256_canonical(held["contract"])
        behavior["ports"] = [
            {"port_ref": SIGN_IN, "supplied_by": "composition_root", "operations": ["who"]},
            {"port_ref": LIMITS, "supplied_by": "generated_adapter", "operations": ["decide"]},
        ]
        digest = golden.write(tree / ADAPTER_PATH, ADAPTER.encode())
        emission["artifacts"].append(
            {"path": ADAPTER_PATH, "digest": digest, "classification": "generated"}
        )
        core = made["consumed_packages"][0]
        emission["generated_outbound_adapters"] = [
            {
                "adapter_ref": "urn:l9:synthetic-service:adapter:Limits:1.0",
                "package_manifest_digest": core["manifest_digest"],
                "path": ADAPTER_PATH,
                "port_ref": LIMITS,
                "product_ref": core["product_ref"],
            }
        ]
        emission["sign_in_ports"] = [signed.entry()] if sign_ins is None else sign_ins
        store = golden.sha256_bytes(base.ADAPTERS.encode())
        made["port_realizations"] = [
            {
                "port_ref": SIGN_IN,
                "provider_binding_ref": signed.DOCUMENT["provider_binding_ref"],
                "document": {
                    "schema": signed.DOCUMENT["schema"],
                    "digest": golden.sha256_bytes(yaml.safe_dump(signed.DOCUMENT).encode()),
                },
                "files": [{"path": f"src/{base.NAME}/adapters.py", "digest": store}],
            }
        ]
        manifest(made)

    spec = base.Spec(
        edits={"calls.py": (base.CALLS, calls), "adapters.py": (base.ADAPTERS, adapters)},
        contract=contract,
        manifest=compiled,
    )
    path = base.service(root, spec)
    bind_profiles(path)
    return path


def bind_profiles(path: Path) -> None:
    """Both profiles of a service with their laws, as the compiler carries them into a closure."""
    at = path.parent
    closure, ir, fixture_ir = (
        json.loads((at / name).read_text())
        for name in ("closure.json", "conformance-ir.json", "fixture-ir.json")
    )
    documents = [law.load(law.ROOT / profile) for profile in PROFILES]
    for obligation in (o for d in documents for o in d["obligations"]):
        keys = ("law_ref", "statement", "verification_class")
        fixture_ir["law_index"].append({k: obligation[k] for k in keys})
        bound = f"obl.{obligation['law_ref']}"
        ir["obligations"].append(
            {
                "id": bound,
                "subject_class": "product_invariant",
                "governing_refs": [obligation["law_ref"]],
                "verification_class": obligation["verification_class"],
                "witnessed_by": [],
                "disposition": "unresolved",
            }
        )
        reason = {"obligation_ref": bound, "result": "unresolved", "reason": "not replayable"}
        ir["unresolved"].append(reason)
    refs = [d["id"] for d in documents]
    golden.write(at / "fixture-ir.json", json.dumps(fixture_ir).encode())
    digest = sha256_canonical(fixture_ir)
    ir["subject"]["fixture_ir_digest"] = ir["provenance"]["fixture_ir_digest"] = digest
    ir["fixture_profile"] = {"status": "declared", "profile_refs": refs}
    closure |= {
        "fixture_ir_digest": digest,
        "ir_digest": golden.write(at / "conformance-ir.json", json.dumps(ir).encode()),
        "profile_refs": refs,
        "fixture_case_sets": [
            {
                "profile_ref": ref,
                "fixture_case_ref": CASES["ref"],
                "fixture_case_digest": CASES["digest"],
            }
            for ref in refs
        ],
    }
    golden.write(path, json.dumps(closure).encode())


def catalog(root: Path) -> tuple[Path, dict[str, str]]:
    """The real catalog with the cases of this service pinned in it, and the profile of the
    synthetic core beside the others; (index path, profile id -> digest)."""
    made, core = golden.catalog(root / "core")
    index = root / "catalog/INDEX.yaml"
    shutil.copytree(golden.REAL_CATALOG.parent, index.parent)
    shutil.copy(made.parent / "profile.yaml", index.parent / "profile.yaml")
    document = yaml.safe_load(index.read_text())
    for path in PROFILES:
        document["product_fixture_sets"][law.load(law.ROOT / path)["id"]] = [
            {"product_ref": base.SERVICE, **CASES}
        ]
    document["profiles"] += yaml.safe_load(made.read_text())["profiles"]
    index.write_text(yaml.safe_dump(document))
    digests = {law.load(law.ROOT / p)["id"]: sha256_file(law.ROOT / p) for p in PROFILES}
    return index, {golden.PROFILE: core, **digests}


def sign_in_evidence(declared: Declared) -> Doc:
    """What an honest sign-in answers, in the form of ADR-007. Nothing was started for it."""
    (port,) = run_probe.readable(declared)
    about = run_probe._about(port, declared)  # pyright: ignore[reportPrivateUsage]
    about["behavior_contract_digests"] = list(records.operation_of(port, declared).contracts)
    about["starts"] = [
        {
            "start": start,
            "outcome": "answered",
            "exception": None,
            "refused": {"connection": 0, "name_lookup": 0, "child_process": 0},
            "issuer_answered": {"metadata": metadata, "keys": keys},
            "answers": {
                q.name: "true" if q.expected == "true" and start == run_probe.RUNS else "not_true"
                for q in questions(port)
            },
        }
        for start, metadata, keys in (
            (run_probe.RUNS, 1, 1),
            (run_probe.STOPPED, 0, 0),
            (run_probe.NAMED_WRONGLY, 1, 0),
        )
    ]
    return {
        "schema": run_probe.EVIDENCE_SCHEMA,
        "synthetic": True,
        "subject": rules.subject(declared),
        "producer": {"id": run_probe.PRODUCER_ID, "code_digest": run_probe.code_digest()},
        "toolchain": {
            **{"python": "3.12.0", "platform": "linux"},
            **dict.fromkeys(("uv", "setuptools", "cryptography"), "0"),
        },
        "stopped": None,
        "installation": {
            "as_bound": True,
            "distributions": [
                {"name": name, "version": version}
                for name, version in sorted(declared.own_distributions() | declared.locked)
            ],
            "native_files": 0,
        },
        "servers": [
            {"name": name, "version": "0", "started_by": "the_probe"}
            for name in ("postgresql", "l9-conformance/sign-in-issuer")
        ],
        "ports": [about],
    }
