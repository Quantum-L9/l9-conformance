"""The core profile of a service and its static-inspection criteria (ADR-005).

The service is synthetic and written for this repository: the composed application of
``composed_closure_golden.py``, stated as a service, with an adapter and an entry point its product
wrote by hand. It is conforming as it stands, and each broken version adds one file to it.
"""

from __future__ import annotations

import copy
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import pytest
import service_law_trace as law
import yaml

from l9_conformance.composed import authority
from l9_conformance.qualifiers import derive_status, static_inspection
from l9_conformance.receipt import verify_receipt
from l9_conformance.runner import ClosureRunRequest, RunnerRefusal, run_closure

Doc = dict[str, Any]

PROFILE = law.load(law.ROOT / law.PROFILE)
CRITERIA = law.load(law.ROOT / law.CRITERIA)
DEPENDENCY_CRITERIA = law.load(
    law.ROOT / "l9_conformance/qualifiers/criteria/static-inspection-dependency-1.yaml"
)
LAW = {k: PROFILE["obligations"][0][k] for k in ("law_ref", "statement", "verification_class")}
NO_PROFILE = {
    "no bound profile declares an obligation",
    "required conformance class core has no profile with an obligation",
}

# What a service legitimately has: handlers of its own, its version, packaged files.
ADAPTER = """\
import importlib.metadata
import importlib.resources


class Ledger:
    \"\"\"Not a Gate client: nothing here registers a node.\"\"\"

    def __init__(self, url):
        self.url = url
        self.rows = []

    def append(self, amount):
        self.rows.append(amount)


def version():
    return importlib.metadata.version("l9-syn-app")
"""
ENTRYPOINT = """\
import signal

from l9_syn_app import adapters, spend


def register_handler(stop):
    signal.signal(signal.SIGTERM, lambda *_: stop())


def create_app(environ):
    ledger = adapters.Ledger(environ["LEDGER_URL"])
    return lambda request: spend(request, {"ledger": ledger})
"""
SERVICE = {"l9_syn_app/adapters.py": ADAPTER, "l9_syn_app/asgi.py": ENTRYPOINT}
EXTRA = "l9_syn_app/extra.py"
BROKEN = {
    "gate-sdk-import": "from constellation_node_sdk import runtime\n",
    "opaque-import": "import runpy\n\nhidden = runpy.run_module\n",
    "gate-registration-name": "def register_node(post):\n    post('https://gate.example')\n",
}


@pytest.fixture(autouse=True)
def admitted_release(monkeypatch: pytest.MonkeyPatch) -> None:
    """Compile for the newest recorded release; it admits the target binding of a service."""
    release = next(r for r in authority.releases().values() if r.version == "v3.67.1")
    monkeypatch.setattr(golden, "RELEASE", release)
    monkeypatch.setattr(golden, "REVISION", release.coordinate)


def _index(root: Path) -> tuple[Path, Doc]:
    """A copy of the real catalog with the cases of the synthetic service pinned in it."""
    cases = {"ref": "urn:l9:synthetic:service-fixtures:1.0", "digest": "sha256:" + "7" * 64}
    index = root / "catalog/INDEX.yaml"
    shutil.copytree(golden.REAL_CATALOG.parent, index.parent)
    document = yaml.safe_load(index.read_text())
    document["product_fixture_sets"][law.PROFILE_ID] = [{"product_ref": golden.APP, **cases}]
    index.write_text(yaml.safe_dump(document))
    return index, cases


def _closure(root: Path, extra: dict[str, str], *, bound: bool = True) -> tuple[Path, Path]:
    index, cases = _index(root)

    def declare(closure: Doc) -> None:
        closure["fixture_case_sets"] = [
            {
                "profile_ref": law.PROFILE_ID,
                "fixture_case_ref": cases["ref"],
                "fixture_case_digest": cases["digest"],
            }
        ]

    spec = golden.Spec(
        kind="service",
        archetype=golden.SERVICE_ARCHETYPE,
        binding="l9.binding/python-http-service@1",
        extra_source={**SERVICE, **extra},
    )
    if bound:
        spec.profile, spec.profile_laws = True, [LAW]
        spec.profile_ref, spec.closure = law.PROFILE_ID, declare
    return golden.app(root / "service", spec), index


def _run(path: Path, index: Path) -> Doc:
    receipt = run_closure(
        ClosureRunRequest(
            closure_path=path, product_root=path.parent, catalog_index=index, qualify=True
        )
    )
    verify_receipt(receipt)
    return receipt


def _judge(root: Path, extra: dict[str, str] | None = None) -> tuple[Doc, Doc]:
    """(the receipt, its one qualification)"""
    receipt = _run(*_closure(root, extra or {}))
    (record,) = receipt["observation_or_outcome"]["qualifications"]
    assert record["law_ref"] == LAW["law_ref"]
    return receipt, record


def _gate(receipt: Doc) -> Doc:
    return receipt["observation_or_outcome"]["birth_gate"]


# ── a closure of a service that binds the profile ────────────────────────────


def test_a_conforming_service_is_qualified_and_not_passed(tmp_path: Path) -> None:
    receipt, record = _judge(tmp_path)
    assert record["status"] == "qualified"
    assert record["qualifier"]["criteria_ref"] == CRITERIA["id"]
    # The product's own files are inspected beside the compiled ones.
    assert {f["path"] for f in record["evidence"]["inspected_files"]} >= set(SERVICE)
    (coverage,) = receipt["governing_coordinates"]["profile_coverage"]
    assert coverage["conformance_class"] == "core"
    assert coverage["law_refs"] == [LAW["law_ref"]]
    (obligation,) = [
        o
        for o in receipt["observation_or_outcome"]["obligations"]
        if o["verification_class"] == "static_inspection"
    ]
    assert obligation["verdict"] == "unresolved"


@pytest.mark.parametrize("rule", list(BROKEN))
def test_each_broken_version_fails_with_its_finding(tmp_path: Path, rule: str) -> None:
    _, record = _judge(tmp_path, {EXTRA: BROKEN[rule]})
    assert record["status"] == "failed"
    findings = record["evidence"]["findings"]
    assert {(f["rule_id"], f["path"]) for f in findings} == {(rule, EXTRA)}


def test_a_file_that_cannot_be_parsed_is_not_counted_against_the_product(tmp_path: Path) -> None:
    receipt, record = _judge(tmp_path, {EXTRA: "def broken(:\n"})
    assert record["status"] == "error"
    assert record["evidence"]["findings"] == []
    assert f"{EXTRA}: unparseable Python source" in record["detail"]
    assert receipt["observation_or_outcome"]["overall_verdict"] != "fail"
    assert _gate(receipt)["birth_passable"] is False


def test_a_file_that_is_not_the_bound_one_refuses_before_a_verdict(tmp_path: Path) -> None:
    path, index = _closure(tmp_path, {})
    target = path.parent / "subject/l9_syn_app/adapters.py"
    target.write_text(target.read_text() + "import constellation_node_sdk\n")
    with pytest.raises(RunnerRefusal, match=r"adapters\.py"):
        _run(path, index)


def test_the_qualifier_itself_never_judges_a_file_that_is_not_the_bound_one(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import constellation_node_sdk\n")
    evidence = static_inspection.inspect(
        CRITERIA["laws"][0], tmp_path, [{"path": "a.py", "sha256": "sha256:" + "0" * 64}]
    )
    assert derive_status(evidence) == "error"
    assert evidence["findings"] == []


def test_the_gate_stays_closed_for_every_other_reason_it_had(tmp_path: Path) -> None:
    before = _gate(_run(*_closure(tmp_path / "before", {}, bound=False)))
    after = _gate(_judge(tmp_path / "after")[0])
    assert after["birth_passable"] is before["birth_passable"] is False
    gone = [r for r in before["reasons"] if r not in after["reasons"]]
    # One missing profile was two reasons: nothing declared an obligation, and core had no profile.
    assert len(gone) == 2
    assert all(any(r.startswith(known) for known in NO_PROFILE) for r in gone)
    assert after["reasons"] == [r for r in before["reasons"] if r not in gone]
    assert (
        "required conformance class runtime has no profile with an obligation" in after["reasons"]
    )


def test_a_service_without_pinned_cases_is_refused(tmp_path: Path) -> None:
    path, _ = _closure(tmp_path, {})
    with pytest.raises(RunnerRefusal, match="pins 0 product fixture sets"):
        _run(path, golden.REAL_CATALOG)


# ── the criteria ─────────────────────────────────────────────────────────────

# One line of source for every module and every term the rules name.
HITS = {
    "gate-sdk-import": {
        "constellation_node_sdk": "import constellation_node_sdk",
        "constellation_gate": "from constellation_gate.api import join",
        "gate_sdk": "import gate_sdk",
        "gate sdk": "import l9_gate_sdk",
        "node sdk": "from vendored.node_sdk import run",
    },
    "opaque-import": {
        "importlib": "from importlib import metadata",
        "runpy": "import runpy",
        "pkgutil": "import pkgutil",
    },
    "gate-registration-name": {
        "gate registration": "gate_registration = 1",
        "register node": "client.register_node()",
        "node registration": "class NodeRegistration: ...",
        "register from env": "register_from_env()",
        "create node app": "create_node_app()",
        "gate client": "call(gate_client=1)",
        "transport packet": "kind = 'transport-packet'",
        "import module": "import_module('x')",
    },
}


def _rules(text: str) -> set[str]:
    import ast

    facts = static_inspection._facts(ast.parse(text))  # pyright: ignore[reportPrivateUsage]
    return {
        found[0]
        for rule in CRITERIA["laws"][0]["rules"]
        for found in static_inspection._apply(rule, "a.py", facts)  # pyright: ignore[reportPrivateUsage]
    }


@pytest.mark.parametrize(
    ("rule", "source"), [(rule, line) for rule, lines in HITS.items() for line in lines.values()]
)
def test_every_module_and_term_finds_its_line(rule: str, source: str) -> None:
    assert _rules(source + "\n") == {rule}


# tests/test_service_criteria.py tests that every name of a rule has its line, and that every
# difference to the rules of a dependency is named.


# ── the profile and the law ──────────────────────────────────────────────────


def test_the_profile_is_a_candidate_and_claims_no_admission() -> None:
    index = yaml.safe_load(golden.REAL_CATALOG.read_text())
    entry = next(p for p in index["profiles"] if p["id"] == law.PROFILE_ID)
    assert entry["status"] == PROFILE["status"] == "candidate"
    assert PROFILE["publication"]["admitted"] is False
    assert PROFILE["draft"]["status"] == "draft_not_admitted"
    assert all(law.PROFILE_ID not in r.conformance_profiles for r in authority.releases().values())


def _law_root(root: Path) -> Path:
    """The lists the profile traces to, in the shape of the law files (not their bytes)."""
    unassigned = PROFILE["kind_requirements_scope"]["unassigned_requirements"]
    service = {
        "requires": list(unassigned["kinds.service.requires"]),
        "forbidden": ["implicit_gate_registration", *unassigned["kinds.service.forbidden"]],
    }
    archetype = PROFILE["scope"]["archetype_ref"]
    documents: Doc = {
        "product_kinds": {"kinds": {"service": service}},
        "service_archetypes": {
            "archetypes": [
                {
                    "id": archetype,
                    "properties": list(unassigned[f"{archetype}.properties"]),
                    "forbidden": ["implicit_gate_registration", "provider_becomes_semantic_owner"],
                }
            ]
        },
        "binding_catalog": {
            "bindings": [
                {
                    "id": "l9.binding/python-http-service@1",
                    "rules": [
                        c["member"]
                        for c in PROFILE["obligation_source"]["cited_rules"]
                        if c["path"] == "semantics/binding_catalog.yaml"
                    ],
                }
            ]
        },
        "conformance_model": {
            "ownership_boundary": {"l9_conformance_owns": ["executable_conformance"]}
        },
    }
    (root / "semantics").mkdir()
    for name, document in documents.items():
        (root / f"semantics/{name}.yaml").write_text(yaml.safe_dump(document))
    return root


def test_what_the_profile_names_traces_to_the_law(tmp_path: Path) -> None:
    assert law.trace(PROFILE, CRITERIA, _law_root(tmp_path)) == []


def _cite_another(profile: Doc, _: Doc) -> None:
    profile["obligation_source"]["cited_rules"][1]["member"] = "emits_nothing"


def _leave_one_out(profile: Doc, _: Doc) -> None:
    profile["kind_requirements_scope"]["unassigned_requirements"]["kinds.service.requires"].pop()


def _add_one(profile: Doc, _: Doc) -> None:
    names = profile["kind_requirements_scope"]["unassigned_requirements"]
    names["kinds.service.forbidden"].append("invented")


def _other_statement(_: Doc, criteria: Doc) -> None:
    criteria["laws"][0]["statement"] += " Mostly."


@pytest.mark.parametrize(
    ("change", "failure"),
    [
        (_cite_another, "emits_nothing is not one entry of semantics/binding_catalog.yaml"),
        (_leave_one_out, "kinds.service.requires: the law lists"),
        (_add_one, "kinds.service.forbidden: the law lists"),
        (_other_statement, "the criteria's statement is not the profile's"),
    ],
)
def test_a_name_the_law_does_not_have_is_found(
    tmp_path: Path, change: Callable[[Doc, Doc], None], failure: str
) -> None:
    profile, criteria = copy.deepcopy(PROFILE), copy.deepcopy(CRITERIA)
    change(profile, criteria)
    (found,) = law.trace(profile, criteria, _law_root(tmp_path))
    assert found.startswith(failure)


# ── audit of CONF-CORE: a registration with the Gate that C1 did not see ─────

# Each of these loads the Gate SDK when it runs, and names it in no import statement. The criteria
# say that the import machinery itself is a finding, because it would hide an import.
HIDDEN_IMPORTS = {
    "literal": "__import__('constellation_node_sdk')",
    "computed": "sdk = __import__('constellation_' + 'node_sdk')",
    "renamed": "from builtins import __import__ as load\nload('constellation_node_sdk')",
    "beside an allowed module": (
        "import importlib.metadata\nimportlib.__import__('constellation_node_sdk')"
    ),
    "entry point": (
        "from importlib.metadata import EntryPoint\n"
        "EntryPoint(name='a', value='constellation_node_sdk:run', group='g').load()"
    ),
}


@pytest.mark.parametrize("source", list(HIDDEN_IMPORTS.values()), ids=list(HIDDEN_IMPORTS))
def test_an_import_that_no_import_statement_shows_is_a_finding(source: str) -> None:
    """F59-1. All of them were ``qualified``."""
    assert _rules(source + "\n")


def test_the_gate_s_own_registration_path_is_a_finding() -> None:
    """F59-2. The SDK registers with this request, so a service can do it without the SDK."""
    source = (
        "def announce(http, url, body):\n    http.post(f'{url}/v1/admin/register', json=body)\n"
    )
    assert _rules(source)


@pytest.mark.parametrize(
    "source",
    [
        "def import_orders(rows): ...",
        "message = 'import of 12 orders is done'",
        "def sign_up(http, url): http.post(f'{url}/v1/register')",
        "import importlib.metadata\nversion = importlib.metadata.version('l9-syn-app')",
        "def register_handler(stop): ...",
    ],
)
def test_what_a_service_legitimately_has_stays_without_a_finding(source: str) -> None:
    """The other side of F59-1 and F59-2: orders are imported, and customers register."""
    assert _rules(source + "\n") == set()


# ── audit of CONF-CORE, second look ──────────────────────────────────────────


@pytest.mark.parametrize(
    "source",
    [
        "run('curl -X POST https://gate.example/v1/admin/register -d @body.json')",
        "send('POST /v1/admin/register HTTP/1.1\\r\\n')",
        'spec = \'{"url": "https://gate.example/v1/admin/register"}\'',
        "spec = '''\nurl: https://gate.example/v1/admin/register\nmethod: POST\n'''",
    ],
    ids=["command", "request line", "JSON", "YAML"],
)
def test_the_registration_path_is_found_wherever_one_literal_holds_it(source: str) -> None:
    """F59-3. The criteria say so, and the rule found the path at the end of a literal only."""
    assert _rules(source) == {"gate-registration-request"}


@pytest.mark.parametrize(
    "source",
    [
        "text = 'GET /v1/admin/registers HTTP/1.1'",
        "text = 'see /v1/admin/register-office for the address'",
        "text = 'POST /v1/register HTTP/1.1'",
        "text = 'every admin registers at /v1/administrators'",
    ],
)
def test_another_path_in_a_longer_text_is_no_finding(source: str) -> None:
    """The other side of F59-3."""
    assert _rules(source) == set()
