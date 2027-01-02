"""A synthetic service a service run can start, written for this repository.

It has the form the compiler gives a package of ``l9.binding/python-http-service@1``: an entrypoint,
a module of tables, a fixed HTTP side, one behavior with its contract, and an adapter its product
wrote. The bytes are this repository's own. It consumes the synthetic core of
``composed_closure_golden.py`` and locks one distribution, the server of ``standin_server.py``.

:func:`service` writes a whole closure. An edit replaces one text in one file before any digest is
taken, so a broken version differs from the conforming one in that text and in nothing else.
"""

from __future__ import annotations

import base64
import hashlib
import json
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import composed_closure_golden as golden
import yaml

Doc = dict[str, Any]

SERVICE: Final = "l9.synthetic-service"
RUNTIME: Final = f"{SERVICE}.runtime"
NAME: Final = "l9_syn_service"
SIGN_IN: Final = "urn:l9:synthetic-service:port:sign-in:1.0"
VARIABLE: Final = "SYNTHETIC_SESSION"
SESSION: Final = "the-word-that-lets-you-in"
CASE: Final = ("spend.within_the_limit", "ask")
SERVER: Final = "uvicorn-0.0.1-py3-none-any.whl"

BEHAVIOR: Final = """\
from l9_syn_core import judge


async def spend(*, request, ports):
    session = request.get("session") if isinstance(request, dict) else None
    if not isinstance(session, str):
        return "refusal", {"reason": "malformed"}
    if not (await ports["sign_in"].who(session=session))["active"]:
        return "refusal", {"reason": "closed"}
    verdict = judge(request)
    return ("success" if verdict["accepted"] else "refusal"), verdict
"""
TABLES: Final = f"""\
from .behavior import spend
from .http_service_runtime import Application

SURFACES = {{"spend": spend}}
PRODUCT_REF = "{SERVICE}"
RUNTIME_IDENTITY_REF = "{RUNTIME}"
DISTRIBUTION = "l9-syn-service"


def create_app(ports, startup=()):
    return Application(SURFACES, ports, startup, PRODUCT_REF, RUNTIME_IDENTITY_REF, DISTRIBUTION)
"""
HTTP: Final = """\
import json
from importlib.metadata import version

HEALTH_PATH = "/health"
READY_PATH = "/ready"
STATUSES = {"success": 200, "refusal": 422}


class Application:
    def __init__(self, surfaces, ports, startup, product_ref, runtime_ref, distribution):
        self._surfaces, self._ports, self._startup = surfaces, ports, startup
        self._identity = {
            "product_ref": product_ref,
            "runtime_identity_ref": runtime_ref,
            "version": version(distribution),
        }

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await receive()
            try:
                for item in self._startup:
                    await item.startup()
            except Exception:
                await send({"type": "lifespan.startup.failed"})
                return
            await send({"type": "lifespan.startup.complete"})
            await receive()
            await send({"type": "lifespan.shutdown.complete"})
            return
        status, value = await self._answer(scope["method"], scope["path"], receive)
        await send({"type": "http.response.start", "status": status, "headers": []})
        await send({"type": "http.response.body", "body": json.dumps(value).encode()})

    async def _answer(self, method, path, receive):
        if path == HEALTH_PATH:
            return 200, self._identity
        if path == READY_PATH:
            return 200, {"ready": True}
        surface = self._surfaces.get(path[1:])
        if surface is None:
            return 404, {"error": "not_found"}
        if method != "POST":
            return 405, {"error": "method_not_allowed"}
        try:
            request = json.loads((await receive())["body"])
        except ValueError:
            return 400, {"error": "body_is_not_json"}
        outcome, value = await surface(request=request, ports=self._ports)
        return STATUSES[outcome], value
"""
ENTRYPOINT: Final = f"""\
import os

from .adapters import Pool, SignIn
from .http_service import create_app

REQUIRED_ENVIRONMENT = ("{VARIABLE}",)


def build_app():
    return create_app({{"sign_in": SignIn(os.environ["{VARIABLE}"])}}, (Pool(),))
"""
ADAPTERS: Final = """\
class SignIn:
    def __init__(self, word):
        self.word = word

    async def who(self, *, session):
        return {"active": session == self.word}


class Pool:
    async def startup(self):
        pass
"""
CALLS: Final = """\
def spend(request):
    return {"accepted": True}
"""
CONTRACT: Final[Doc] = {
    "inputs": [{"name": "session", "from": "request", "path": ["session"], "sort": "string"}],
    "steps": [
        {
            "read": {
                "port_ref": SIGN_IN,
                "operation": "who",
                "arguments": {"session": {"var": "input.session"}},
            }
        }
    ],
}
COMPILED: Final = {
    "behavior.py": BEHAVIOR,
    "http_service.py": TABLES,
    "http_service_runtime.py": HTTP,
    "asgi.py": ENTRYPOINT,
}
WRITTEN: Final = {"adapters.py": ADAPTERS, "calls.py": CALLS}


@dataclass
class Spec:
    # file -> (the text that is there, the text instead)
    edits: Mapping[str, tuple[str, str]] = field(default_factory=lambda: {})
    extra: Mapping[str, str] = field(default_factory=lambda: {})  # further files of the product
    locked: bool = True
    lock: Callable[[str], str] = lambda text: text
    contract: Callable[[Doc], None] = lambda _: None
    manifest: Callable[[Doc], None] = lambda _: None  # what else the compiler states
    request: Any = field(default_factory=lambda: {"session": SESSION, "amount": 3})
    requires_python: str = ">=3.11"


def wheel(directory: Path) -> str:
    """The server as a wheel; its sha256."""
    directory.mkdir(parents=True, exist_ok=True)
    source = (Path(__file__).parent / "standin_server.py").read_text()
    files = {
        "uvicorn/__init__.py": "",
        "uvicorn/__main__.py": source,
        "uvicorn-0.0.1.dist-info/METADATA": (
            "Metadata-Version: 2.1\nName: uvicorn\nVersion: 0.0.1\n"
        ),
        "uvicorn-0.0.1.dist-info/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: synthetic\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
        ),
    }
    record = [
        f"{path},sha256={_url_safe(text)},{len(text.encode())}" for path, text in files.items()
    ]
    files["uvicorn-0.0.1.dist-info/RECORD"] = "\n".join(
        [*record, "uvicorn-0.0.1.dist-info/RECORD,,", ""]
    )
    with zipfile.ZipFile(directory / SERVER, "w") as archive:
        for path, text in files.items():
            archive.writestr(zipfile.ZipInfo(path), text)
    return hashlib.sha256((directory / SERVER).read_bytes()).hexdigest()


def _url_safe(text: str) -> str:
    digest = hashlib.sha256(text.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _lock(wheels: Path) -> str:
    return f"""\
version = 1
revision = 3
requires-python = ">=3.11"

[[package]]
name = "l9-syn-core"
version = "1.0.0"
source = {{ registry = "{wheels}" }}
wheels = [{{ path = "l9_syn_core-1.0.0-py3-none-any.whl", hash = "sha256:{"0" * 64}" }}]

[[package]]
name = "l9-syn-service"
version = "1.0.0"
source = {{ virtual = "." }}
dependencies = [{{ name = "l9-syn-core" }}, {{ name = "uvicorn" }}]

[[package]]
name = "uvicorn"
version = "0.0.1"
source = {{ registry = "{wheels}" }}
wheels = [{{ path = "{SERVER}", hash = "sha256:{wheel(wheels)}" }}]
"""


def service(root: Path, spec: Spec | None = None) -> Path:
    """Write the closure of the service; return its closure.json."""
    spec = spec or Spec()

    def text(name: str, source: str) -> str:
        old, new = spec.edits.get(name, ("", ""))
        assert not old or source.count(old) == 1, (name, old)
        return source.replace(old, new) if old else source

    core = golden.core_package()
    record = core.record(core.write(root / "closure/consumed/0"))
    tree = root / "closure/package"

    def compile_more(manifest: Doc) -> None:
        """What the compiler emits for a service beside the two files of every golden package."""
        emission = manifest["emission"]
        contract = json.loads(json.dumps(CONTRACT))
        spec.contract(contract)
        files = {f"src/{NAME}/{n}": text(n, s) for n, s in COMPILED.items() if n != "behavior.py"}
        files["evidence/behavior-contracts/spend.yaml"] = yaml.safe_dump(contract)
        if spec.locked:
            files["uv.lock"] = spec.lock(_lock(root / "wheels"))
        for path, source in files.items():
            digest = golden.write(tree / path, source.encode())
            emission["artifacts"].append({"path": path, "digest": digest})
        (behavior,) = emission["generated_behavior"]
        behavior["behavior_contract_path"] = "evidence/behavior-contracts/spend.yaml"
        behavior["ports"] = [{"port_ref": SIGN_IN, "supplied_by": "composition_root"}]
        emission["installable_artifact"]["fields"]["python_runtime_constraint"] = {
            "value": spec.requires_python
        }
        spec.manifest(manifest)

    package = golden.Package(
        product=SERVICE,
        import_package=NAME,
        source=text("behavior.py", BEHAVIOR),
        surface="spend",
        consumed=[record],
        dependencies=["l9-syn-core==1.0.0", "uvicorn>=0.0.1"],
        binding="l9.binding/python-http-service@1",
        mutate=compile_more,
    )
    case, call = CASE
    table = {
        "binding": "local-call/v2",
        "call_convention": "single_mapping_argument",
        "product_ref": SERVICE,
        "closure_digest": golden.CLOSURE_DIGEST,
        "surfaces": {"spend": f"{NAME}.calls:spend"},
        "cases": [
            {
                "id": case,
                "disposition": "executable",
                "source_law_refs": ["SYN-SPEND"],
                "setup": [],
                "calls": [{"id": call, "surface": "spend", "request": spec.request}],
                "assertions": [
                    {
                        "id": "accepted",
                        "law_ref": "SYN-SPEND",
                        "step": call,
                        "path": "accepted",
                        "predicate": "equals",
                        "operand": True,
                    }
                ],
            }
        ],
    }
    suite = root / "closure/suite"
    golden.write(suite / "l9_local_call_cases.json", json.dumps(table).encode())
    written = {f"{NAME}/{n}": text(n, s) for n, s in WRITTEN.items()}
    closure = golden._finish(  # pyright: ignore[reportPrivateUsage]
        root,
        golden.Spec(
            kind="service",
            archetype=golden.SERVICE_ARCHETYPE,
            extra_source={**written, **spec.extra},
        ),
        package,
        {"SYN-SPEND": [case]},
        suite,
    )
    closure["suite_binding"] = "local-call/v2"
    closure["consumed_packages"] = [{**record, "dir": "consumed/0"}]
    golden.write(root / "closure/closure.json", json.dumps(closure).encode())
    return root / "closure/closure.json"


def plan(root: Path, **changes: Any) -> Path:
    """What a caller gives the run for this service."""
    case, call = CASE
    document = {
        "schema": "l9-conformance/service-run-plan@1",
        "synthetic": True,
        "environment": {VARIABLE: SESSION},
        "valid_requests": {"spend": {"case": case, "call": call}},
        **changes,
    }
    path = root / "plan.json"
    path.write_text(json.dumps(document))
    return path
