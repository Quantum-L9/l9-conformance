"""A compiled website is judged against the law of its kind (ADR-004)."""

from __future__ import annotations

import copy
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import site_golden as golden
from build_site_closure import build
from build_site_closure import main as build_main

from l9_conformance import runner
from l9_conformance.composed import authority
from l9_conformance.digests import sha256_bytes, sha256_canonical
from l9_conformance.qualifiers import site as qualifier
from l9_conformance.qualifiers.runtime_evidence import EvidenceInput
from l9_conformance.receipt import IDENTITY_PREFIX, ReceiptInvalid, body_digest, verify_receipt
from l9_conformance.runner import ClosureRunRequest, RunnerRefusal, run_closure
from l9_conformance.site import PACKAGE_DIR, build_probe, code_digest
from l9_conformance.site.run import rederive

ARTIFACT = "O-SITE-CORE-PUBLISHABLE-ARTIFACT"
ADDRESS = "O-SITE-CORE-DECLARED-ORIGIN"
GATE = "O-SITE-CORE-NO-IMPLICIT-GATE-REGISTRATION"
ROUTES = "O-SITE-CORE-DECLARED-ROUTES"
SERVER = "O-SITE-CORE-NO-REQUEST-TIME-EXECUTION"
Json = dict[str, Any]


def judge(
    closure: Path, observed: Json | None = None, *, evidence: bool = True, **subject: str
) -> Json:
    bound = None
    if evidence:
        bound = EvidenceInput(
            *golden.write_evidence(closure, observed or golden.observation(), **subject)
        )
    return run_closure(
        ClosureRunRequest(
            closure_path=closure, product_root=closure, qualify=True, runtime_evidence=bound
        )
    )


def statuses(receipt: Json) -> dict[str, str]:
    records = receipt["observation_or_outcome"]["qualifications"]
    return {r["obligation_id"]: r["status"] for r in records}


def findings(receipt: Json, obligation: str) -> list[str]:
    records = receipt["observation_or_outcome"]["qualifications"]
    [record] = [r for r in records if r["obligation_id"] == obligation]
    return [f["rule_id"] for f in record["evidence"]["findings"]]


# ── what a conforming site gets ──────────────────────────────────────────────


def test_a_conforming_site_is_qualified_and_nothing_is_passed(tmp_path: Path) -> None:
    receipt = judge(golden.build_site(tmp_path))
    assert receipt["schema"] == "l9-conformance/conformance-receipt@5"
    assert set(statuses(receipt).values()) == {"qualified"}
    assert set(statuses(receipt)) == {ARTIFACT, ADDRESS, GATE, ROUTES, SERVER}
    outcome = receipt["observation_or_outcome"]
    assert outcome["overall_verdict"] == "unresolved"
    assert {o["verdict"] for o in outcome["obligations"]} == {"unresolved"}
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
    assert not outcome["birth_gate"]["birth_passable"]


def test_an_admitted_authority_does_not_admit_the_profile(tmp_path: Path) -> None:
    """core@3 is not in v3.64.0's ledger, so the grade stays a rehearsal and says why."""
    receipt = judge(golden.build_site(tmp_path, admitted=True))
    coordinates = receipt["governing_coordinates"]
    assert coordinates["canonical_authority"]["admitted"]
    assert coordinates["required_conformance_classes"] == ["core"]
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"
    assert receipt["observation_or_outcome"]["birth_gate"]["reasons"] == [
        "evidence grade is candidate_authority_rehearsal, not canonical"
    ]


def test_a_site_built_on_the_release_that_admits_its_profile_is_canonical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v3.67.0 admits core@3 and the binding; no record is patched here."""
    release = next(r for r in authority.releases().values() if r.version == "v3.67.0")
    monkeypatch.setattr(golden, "ADMITTED_REVISION", release.coordinate)
    monkeypatch.setattr(golden, "ADMITTED_BINDING", "l9.binding/astro-static-website@2")
    receipt = judge(golden.build_site(tmp_path / "admitted", admitted=True))
    assert receipt["evidence_grade"] == "canonical"
    gate = receipt["observation_or_outcome"]["birth_gate"]
    assert (gate["birth_passable"], gate["reasons"]) == (True, [])
    # Without build evidence, or built on a candidate, the same site opens nothing.
    closed = [
        judge(golden.build_site(tmp_path / "unbuilt", admitted=True), evidence=False),
        judge(golden.build_site(tmp_path / "candidate")),
    ]
    for other in closed:
        assert not other["observation_or_outcome"]["birth_gate"]["birth_passable"]


def test_without_build_evidence_only_the_source_is_judged(tmp_path: Path) -> None:
    receipt = judge(golden.build_site(tmp_path), evidence=False)
    assert statuses(receipt) == {
        ARTIFACT: "unqualified",
        ADDRESS: "unqualified",
        ROUTES: "unqualified",
        GATE: "qualified",
        SERVER: "qualified",
    }
    assert receipt["observation_or_outcome"]["site_build"] is None


# ── what a site that breaks the law gets ─────────────────────────────────────


@pytest.mark.parametrize(
    ("changed", "obligation", "rule"),
    [
        (
            {"package.json": '{"dependencies": {"@l9/gate-sdk": "1"}}'},
            GATE,
            "gate-sdk-package",
        ),
        ({"src/lib/a.ts": 'import { x } from "l9-gate-sdk/client";'}, GATE, "gate-sdk-import"),
        ({"src/lib/a.ts": 'import "@x/constellation-node-sdk";'}, GATE, "gate-sdk-import"),
        ({"src/lib/a.ts": "registerNode(site);"}, GATE, "gate-registration-name"),
        ({"src/lib/a.ts": "await import(name);"}, GATE, "opaque-import"),
        (
            {"package.json": '{"devDependencies": {"@astrojs/node": "9"}}'},
            SERVER,
            "server-adapter-package",
        ),
        (
            {"astro.config.mjs": "export default { output: mode };"},
            SERVER,
            "configured-output-is-static",
        ),
        (
            {"astro.config.mjs": "export default { adapter: node() };"},
            SERVER,
            "configured-server-or-directory",
        ),
        (
            {"src/pages/about.astro": "export const prerender = false;"},
            SERVER,
            "page-rendered-on-request",
        ),
        ({"api/lead.ts": "export default 1;"}, SERVER, "only-files-a-static-site-is-made-of"),
        ({"src/middleware.ts": "export const x = 1;"}, SERVER, "server-function-file"),
        ({"public/_worker.js": "1"}, SERVER, "server-function-file"),
        ({"vercel.json": '{"functions": {}}'}, SERVER, "known-host-settings"),
        # Found by review of the first version, which named what is forbidden and passed the rest.
        ({"public/_worker.js/index.js": "1"}, SERVER, "server-function-file"),
        ({"public/contact.php": "<?php"}, SERVER, "only-files-a-static-site-is-made-of"),
        ({"netlify.toml": "[functions]"}, SERVER, "only-files-a-static-site-is-made-of"),
        ({"wrangler.toml": "main = 'w'"}, SERVER, "only-files-a-static-site-is-made-of"),
        ({"site/pages/x.astro": "x"}, SERVER, "only-files-a-static-site-is-made-of"),
        ({"src/lib/run.py": "1"}, GATE, "only-files-that-can-be-judged"),
        (
            {"vercel.json": '{"rewrites": [{"source": "/(.*)", "destination": "https://x"}]}'},
            SERVER,
            "known-host-settings",
        ),
        ({"vercel.json": '{"buildCommand": "node x"}'}, SERVER, "known-host-settings"),
        (
            {"package.json": '{"dependencies": {"host": "npm:@astrojs/node@9"}}'},
            SERVER,
            "server-adapter-package",
        ),
        (
            {"package.json": '{"dependencies": {"l9": "github:Example/kit"}}'},
            GATE,
            "dependency-from-the-package-index",
        ),
        (
            {"package.json": '{"scripts": {"build": "astro build --config x.mjs"}}'},
            SERVER,
            "known-build-command",
        ),
        (
            {"package.json": '{"scripts": {"build": "astro build", "postbuild": "x"}}'},
            SERVER,
            "known-build-command",
        ),
        (
            {"astro.config.mjs": 'const output = "server"; export default { output };'},
            SERVER,
            "configured-output-is-static",
        ),
        (
            {"astro.config.mjs": 'export default { "output":"server" };'},
            SERVER,
            "configured-output-is-static",
        ),
        (
            {"astro.config.mjs": 'export default { "adapter": host() };'},
            SERVER,
            "configured-server-or-directory",
        ),
        (
            {"astro.config.mjs": 'import c from "./src/c.ts"; export default c;'},
            SERVER,
            "configuration-read-from-elsewhere",
        ),
        (
            {"src/pages/about.astro": "export const prerender: boolean = false;"},
            SERVER,
            "page-rendered-on-request",
        ),
    ],
)
def test_source_that_breaks_the_law_fails(
    tmp_path: Path, changed: dict[str, str | None], obligation: str, rule: str
) -> None:
    receipt = judge(golden.build_site(tmp_path, changed=changed))
    assert statuses(receipt)[obligation] == "failed"
    assert rule in findings(receipt, obligation)
    gate = receipt["observation_or_outcome"]["birth_gate"]
    assert f"{obligation}: failed" in gate["reasons"]


@pytest.mark.parametrize(
    ("changed", "problem"),
    [
        ({"vercel.json": "{"}, "could not be inspected"),
        ({"package.json": None}, "could not be inspected"),
        ({"package.json": "[]"}, "could not be inspected"),
        ({"package.json": '{"dependencies": [1]}'}, "could not be inspected"),
    ],
)
def test_source_that_cannot_be_inspected_is_an_error_not_a_pass(
    tmp_path: Path, changed: dict[str, str | None], problem: str
) -> None:
    receipt = judge(golden.build_site(tmp_path, changed=changed))
    records = receipt["observation_or_outcome"]["qualifications"]
    [record] = [r for r in records if r["obligation_id"] == SERVER]
    assert record["status"] == "error" and problem in record["detail"]


def test_pictures_and_fonts_are_not_code(tmp_path: Path) -> None:
    receipt = judge(golden.build_site(tmp_path, changed={"src/assets/team.webp": "picture"}))
    assert statuses(receipt)[SERVER] == "qualified"


@pytest.mark.parametrize(
    "changed",
    [
        {
            "astro.config.mjs": 'import { defineConfig } from "astro/config";\n'
            'export default defineConfig({ output: "static", '
            "vite: { build: { rollupOptions: { output: { x: 1 } } } } });"
        },
        {"src/lib/a.ts": "navigateClient();"},
        {"src/pages/about.astro": '---\nimport C from "../components/Constellation.astro";\n---\n'},
        {"src/pages/about.astro": "<p>We import (and export). We require (at minimum) one.</p>"},
        {"package.json": golden.package_json({"@kinde/node-sdk": "^2.1.0"})},
        {"src/pages/about.astro": "---\nexport const prerender = true;\n---\n"},
    ],
)
def test_an_ordinary_site_is_not_refused(tmp_path: Path, changed: dict[str, str | None]) -> None:
    receipt = judge(golden.build_site(tmp_path, changed=changed))
    assert {GATE: "qualified", SERVER: "qualified"}.items() <= statuses(receipt).items()


def _second_differs(o: Json) -> None:
    o["builds"][1]["files"][0]["sha256"] = sha256_bytes(b"other")


def _build_fails(o: Json) -> None:
    o["builds"] = [{"exit_code": 1, "detail": "npm run build: no", "files": []}]


def _one_build(o: Json) -> None:
    del o["builds"][1]


def _nothing_built(o: Json) -> None:
    for made in o["builds"]:
        made["files"] = []


def _link(o: Json) -> None:
    for made in o["builds"]:
        made["files"][0]["sha256"] = "link"


def _hidden_link(o: Json) -> None:
    for made in o["builds"]:
        made["files"].insert(0, {"path": "index.html", "sha256": "link"})


def _drop(path: str) -> Callable[[Json], None]:
    def change(o: Json) -> None:
        for made in o["builds"]:
            made["files"] = [f for f in made["files"] if f["path"] != path]

    return change


def _add(path: str) -> Callable[[Json], None]:
    def change(o: Json) -> None:
        for made in o["builds"]:
            made["files"].append({"path": path, "sha256": sha256_bytes(b"x")})

    return change


def _address(*urls: str) -> Callable[[Json], None]:
    def change(o: Json) -> None:
        o["pages"][1]["canonical_urls"] = list(urls)

    return change


@pytest.mark.parametrize(
    ("change", "obligation", "rule"),
    [
        (_build_fails, ARTIFACT, "both-builds-complete"),
        (_one_build, ARTIFACT, "both-builds-complete"),
        (_second_differs, ARTIFACT, "both-builds-are-identical"),
        (_nothing_built, ARTIFACT, "the-output-is-static-files"),
        (_link, ARTIFACT, "the-output-is-static-files"),
        (_hidden_link, ARTIFACT, "the-output-is-static-files"),
        (_drop("about/index.html"), ROUTES, "every-route-is-served-once"),
        (_add("about.html"), ROUTES, "every-route-is-served-once"),
        (_add("hidden/index.html"), ROUTES, "every-published-file-is-declared"),
        (_add("_astro/page.html"), ROUTES, "every-published-file-is-declared"),
        (_add("notes.txt"), ROUTES, "every-published-file-is-declared"),
        (_address(), ADDRESS, "every-page-states-its-address-at-one-origin"),
        (_address("/about"), ADDRESS, "every-page-states-its-address-at-one-origin"),
        (
            _address("http://www.acme.example/about"),
            ADDRESS,
            "every-page-states-its-address-at-one-origin",
        ),
        *(
            (_address(url), ADDRESS, "every-page-states-its-address-at-one-origin")
            for url in (
                "https://[www.acme.example/about",
                "https://user:pw@www.acme.example/about",
                "https://localhost/about",
                "https://www.acme.example:99999/about",
            )
        ),
        (_address(golden.ORIGIN + "/"), ADDRESS, "every-page-states-its-address-at-one-origin"),
        (
            _address("https://other.example/about"),
            ADDRESS,
            "every-page-states-its-address-at-one-origin",
        ),
    ],
)
def test_a_build_that_breaks_the_law_fails(
    tmp_path: Path, change: Callable[[Json], None], obligation: str, rule: str
) -> None:
    observed = golden.observation()
    change(observed)
    receipt = judge(golden.build_site(tmp_path), observed)
    assert statuses(receipt)[obligation] == "failed"
    assert rule in findings(receipt, obligation)


# ── evidence that is not evidence about this site ────────────────────────────


def test_evidence_about_another_package_is_an_error(tmp_path: Path) -> None:
    receipt = judge(golden.build_site(tmp_path), package_manifest_digest=sha256_bytes(b"other"))
    assert statuses(receipt)[ARTIFACT] == "error"


def test_evidence_that_changed_or_is_unbound_is_never_read(tmp_path: Path) -> None:
    closure = golden.build_site(tmp_path)
    path, _ = golden.write_evidence(closure, golden.observation())
    for digest, expected in ((sha256_bytes(b"other"), "error"), (None, "unqualified")):
        request = ClosureRunRequest(
            closure_path=closure,
            product_root=closure,
            qualify=True,
            runtime_evidence=EvidenceInput(path, digest),
        )
        receipt = run_closure(request)
        assert statuses(receipt)[ROUTES] == expected
        assert receipt["observation_or_outcome"]["site_build"] is None


# ── what refuses, with no receipt ────────────────────────────────────────────


def _set(*keys: str, to: Any) -> Callable[[Json], None]:
    def change(document: Json) -> None:
        for key in keys[:-1]:
            document = document[key]
        document[keys[-1]] = to

    return change


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (_set("ir", to="ir.json"), "fields are"),
        (_set("subject", "kind", to="dependency"), "is not website"),
        (_set("subject", "archetype_ref", to="l9.website-archetype/other@1"), "does not apply"),
        (_set("package", "dir", to="../package"), "is not inside"),
        (_set("package", "manifest_digest", to=sha256_bytes(b"x")), "digest mismatch"),
        (_set("product_ref", to="example.site/other"), "not example.site/other"),
        (_set("profile_refs", to=[]), "declare no obligation"),
        (_set("profile_refs", to=["l9.fixture-profile/core@2"]), "does not apply"),
        (_set("profile_refs", to=["l9.fixture-profile/core@9"]), "does not resolve"),
        (_set("profile_refs", to=["l9.fixture-profile/core@3"] * 2), "distinct"),
        (_set("authority_revision", to="Quantum-L9/.github@" + "4" * 40), "was compiled at"),
        (_set("authority_status", to="admitted"), "not a recorded admitted release"),
    ],
)
def test_a_closure_that_does_not_verify_refuses(
    tmp_path: Path, change: Callable[[Json], None], problem: str
) -> None:
    closure = golden.build_site(tmp_path)
    document = json.loads(closure.read_text())
    change(document)
    with pytest.raises(RunnerRefusal, match=problem):
        judge(golden.write_closure(tmp_path, document), evidence=False)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (_set("emission", "schema", to="other/v1"), "is not a website"),
        (_set("emission", "routes", to=[]), "declares no route"),
        (_set("emission", "routes", to=[{"path": "/x", "output": "x.astro"}]), "does not hold"),
        (_set("binding_admission", to="admitted"), "binding_admission is 'admitted'"),
        (_set("emission", "semantic_inputs", to=[]), "inputs the site does not bind"),
    ],
)
def test_a_package_that_does_not_verify_refuses(
    tmp_path: Path, change: Callable[[Json], None], problem: str
) -> None:
    manifest = golden.manifest_of(golden.FILES, admitted=False)
    change(manifest)
    golden.write_package(tmp_path / "package", golden.FILES, manifest)
    closure = {**golden.closure_of(manifest), "authority_status": "candidate_not_admitted"}
    with pytest.raises(RunnerRefusal, match=problem):
        judge(golden.write_closure(tmp_path, closure), evidence=False)


def test_an_asset_that_is_not_a_copy_refuses(tmp_path: Path) -> None:
    manifest = golden.manifest_of(golden.FILES, admitted=False)
    for artifact in manifest["emission"]["artifacts"]:
        if artifact["path"] == "public/logo.svg":
            artifact["read_from"]["digest"] = sha256_bytes(b"another picture")
    golden.write_package(tmp_path / "package", golden.FILES, manifest)
    with pytest.raises(RunnerRefusal, match="not a copy"):
        judge(golden.write_closure(tmp_path, golden.closure_of(manifest)), evidence=False)


def test_a_binding_the_release_does_not_admit_refuses(tmp_path: Path) -> None:
    manifest = golden.manifest_of(golden.FILES, admitted=True)
    manifest["target_binding"] = "l9.binding/astro-static-website@2"
    golden.write_package(tmp_path / "package", golden.FILES, manifest)
    with pytest.raises(RunnerRefusal, match="not a website binding"):
        judge(golden.write_closure(tmp_path, golden.closure_of(manifest)), evidence=False)


def test_a_file_hidden_among_the_evidence_refuses(tmp_path: Path) -> None:
    closure = golden.build_site(tmp_path, changed={"evidence/gate.ts": "registerNode();"})
    with pytest.raises(RunnerRefusal, match="are not evidence"):
        judge(closure, evidence=False)


@pytest.mark.parametrize(
    "change",
    [
        _set("package", "dir", to="p" * 300),
        _set("package", "dir", to="p\0"),
    ],
)
def test_a_path_the_system_cannot_read_refuses(
    tmp_path: Path, change: Callable[[Json], None]
) -> None:
    document = json.loads(golden.build_site(tmp_path).read_text())
    change(document)
    with pytest.raises(RunnerRefusal):
        judge(golden.write_closure(tmp_path, document), evidence=False)


@pytest.mark.parametrize(
    "change",
    [
        _set("emission", "routes", to=[{"path": "home", "output": "src/pages/index.astro"}]),
        _set("residual_obligations", "total", to=-1),
    ],
)
def test_a_package_no_receipt_can_state_refuses(
    tmp_path: Path, change: Callable[[Json], None]
) -> None:
    manifest = golden.manifest_of(golden.FILES, admitted=False)
    change(manifest)
    golden.write_package(tmp_path / "package", golden.FILES, manifest)
    with pytest.raises(RunnerRefusal):
        judge(golden.write_closure(tmp_path, golden.closure_of(manifest)), evidence=False)


@pytest.mark.parametrize("path", ["src/pages/index.astro", "src/pages/extra.astro"])
def test_a_changed_or_added_file_refuses(tmp_path: Path, path: str) -> None:
    closure = golden.build_site(tmp_path)
    (tmp_path / "package" / path).write_text("edited by hand")
    with pytest.raises(RunnerRefusal):
        judge(closure, evidence=False)


def test_a_run_that_does_not_qualify_refuses(tmp_path: Path) -> None:
    closure = golden.build_site(tmp_path)
    with pytest.raises(RunnerRefusal, match="only qualifies"):
        run_closure(ClosureRunRequest(closure_path=closure, product_root=closure))
    with pytest.raises(RunnerRefusal, match="consumes no package"):
        run_closure(
            ClosureRunRequest(
                closure_path=closure,
                product_root=closure,
                qualify=True,
                consumed_receipts=(closure,),
            )
        )


# ── the receipt can be checked again ─────────────────────────────────────────


def _reseal(receipt: Json) -> Json:
    receipt["receipt_digest"] = body_digest(receipt)
    receipt["receipt_identity"] = IDENTITY_PREFIX + receipt["receipt_digest"]
    return receipt


def _drop_page(r: Json) -> None:
    for observed in r["observation_or_outcome"]["site_build"]["observation"]["builds"]:
        del observed["files"][1]


def _claim_canonical(r: Json) -> None:
    r["evidence_grade"] = "canonical"


def _claim_passable(r: Json) -> None:
    r["observation_or_outcome"]["birth_gate"].update(birth_passable=True, reasons=[])


def _drop_obligation(r: Json) -> None:
    dropped = r["observation_or_outcome"]["obligations"].pop()["obligation_id"]
    outcome = r["observation_or_outcome"]
    outcome["qualifications"] = [
        q for q in outcome["qualifications"] if q["obligation_id"] != dropped
    ]


def _hide_file(r: Json) -> None:
    r["exact_subject_ref"]["subject"]["files"].pop(0)


def _claim_admitted(r: Json) -> None:
    r["governing_coordinates"]["canonical_authority"]["admitted"] = True


def _another_package(r: Json) -> None:
    built = r["observation_or_outcome"]["site_build"]["subject"]
    built["package_manifest_digest"] = sha256_bytes(b"other")


def _profile_twice(r: Json) -> None:
    coordinates, outcome = r["governing_coordinates"], r["observation_or_outcome"]
    for key in ("profiles", "fixture_profiles"):
        if key in coordinates:
            coordinates[key] *= 2
    outcome["obligations"] *= 2
    outcome["qualifications"] *= 2


def _change_detail(r: Json) -> None:
    r["observation_or_outcome"]["qualifications"][0]["detail"] = "nothing was found"


def _claim_binding(r: Json) -> None:
    r["exact_subject_ref"]["package"]["binding_admission"] = "admitted"


@pytest.mark.parametrize(
    "tamper",
    [
        _drop_page,
        _claim_canonical,
        _claim_passable,
        _drop_obligation,
        _hide_file,
        _claim_admitted,
        _claim_binding,
        _another_package,
        _profile_twice,
        _change_detail,
    ],
)
def test_a_receipt_that_says_more_than_its_evidence_is_invalid(
    tmp_path: Path, tamper: Callable[[Json], None]
) -> None:
    receipt = judge(golden.build_site(tmp_path))
    verify_receipt(receipt)
    changed = copy.deepcopy(receipt)
    tamper(changed)
    with pytest.raises(ReceiptInvalid):
        verify_receipt(_reseal(changed))


def test_an_unadmitted_binding_cannot_be_named_in_a_receipt(tmp_path: Path) -> None:
    receipt = judge(golden.build_site(tmp_path, admitted=True))
    receipt["exact_subject_ref"]["package"]["target_binding"] = "l9.binding/python-package@99"
    with pytest.raises(ReceiptInvalid, match="not a website binding"):
        verify_receipt(_reseal(receipt))


def test_a_finding_about_a_file_name_cannot_be_deleted(tmp_path: Path) -> None:
    receipt = judge(golden.build_site(tmp_path, changed={"api/lead.ts": "export default 1;"}))
    for record in receipt["observation_or_outcome"]["qualifications"]:
        if record["obligation_id"] in (SERVER, GATE):
            record["evidence"]["findings"] = []
            record["status"] = "qualified"
            count = len(record["evidence"]["rules"])
            record["detail"] = f"{count} rule(s) judged; 0 finding(s)"
            record["evidence_digest"] = sha256_canonical(record["evidence"])
    gate = receipt["observation_or_outcome"]["birth_gate"]
    gate["reasons"] = [r for r in gate["reasons"] if not r.endswith(": failed")]
    with pytest.raises(ReceiptInvalid, match="findings about the files"):
        verify_receipt(_reseal(receipt))


def test_a_receipt_re_derives_only_from_its_own_inputs(tmp_path: Path) -> None:
    closure = golden.build_site(tmp_path / "a")
    receipt = judge(closure)
    evidence = closure.parent / "runtime-evidence.json"
    rederive(receipt, closure, evidence)
    with pytest.raises(ReceiptInvalid, match="exactly when"):
        rederive(receipt, closure, None)
    other = golden.build_site(tmp_path / "b", changed={"src/pages/index.astro": "other"})
    with pytest.raises(ReceiptInvalid, match="does not re-derive"):
        rederive(receipt, other, evidence)


# ── the tools around a run ───────────────────────────────────────────────────


def test_the_site_code_digest_covers_every_module_of_the_package() -> None:
    assert {p.name for p in PACKAGE_DIR.glob("*.py")} == {
        *("__init__.py", "build_probe.py", "receipt.py", "run.py", "subject.py"),
    }
    assert code_digest().startswith("sha256:")


def test_the_criteria_judge_exactly_the_profile_obligations() -> None:
    from l9_conformance.site.receipt import catalog_profile

    _, profile = catalog_profile("l9.fixture-profile/core@3")
    laws = qualifier.load_criteria().laws
    assert {o["law_ref"] for o in profile["obligations"]} == set(laws)
    for obligation in profile["obligations"]:
        law = laws[obligation["law_ref"]]
        assert obligation["statement"] == law["statement"]
        assert obligation["verification_class"] == law["verification_class"]


def test_the_closure_builder_reads_everything_from_the_package(tmp_path: Path) -> None:
    golden.build_site(tmp_path / "source")
    package = tmp_path / "source" / "package"
    closure = build(
        package,
        tmp_path / "out",
        golden.ARCHETYPE,
        "Example/acme@1",
        ("l9.fixture-profile/core@3",),
    )
    assert set(statuses(judge(closure)).values()) == {"qualified"}
    (package / "vercel.json").write_text("{}")
    args = [str(package), str(tmp_path / "again"), "--archetype-ref", golden.ARCHETYPE]
    assert build_main([*args, "--source-revision", "Example/acme@1"]) == 2
    assert not (tmp_path / "again").exists()


def test_the_work_directory_entry_point_runs_a_website(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "closure").mkdir()
    closure = golden.build_site(tmp_path / "closure")
    _, digest = golden.write_evidence(closure, golden.observation())
    shutil.move(closure.parent / "runtime-evidence.json", tmp_path / "runtime-evidence.json")
    monkeypatch.chdir(tmp_path)
    assert runner.main(["--qualify", "--runtime-evidence-digest", digest]) == 1
    assert "overall_verdict=unresolved" in capsys.readouterr().out
    verify_receipt(json.loads((tmp_path / "receipt.json").read_text()))


def test_canonical_addresses_are_read_from_the_page() -> None:
    page = (
        '<LINK REL="Canonical" href="https://a.example/"><link rel=icon href=x><link rel=canonical>'
    )
    assert build_probe.canonical_urls(page) == ["https://a.example/", ""]


FAKE_NPM = """#!{python}
import json, os, pathlib, sys
here = pathlib.Path.cwd()
seen = pathlib.Path({seen!r})
seen.write_text(seen.read_text() + json.dumps([sys.argv[1:], sorted(os.environ)]) + "\\n")
if sys.argv[1] == "--version":
    print("9.9.9")
elif sys.argv[1] == "ci":
    (here / "node_modules").mkdir()
elif {fails!r}:
    sys.exit("the build broke in " + str(here))
else:
    assert (here / "node_modules").is_dir() and not (here / "evidence").exists()
    (here / "dist").mkdir()
    (here / "dist/index.html").write_text('<link rel="canonical" href="https://a.example/">')
    (here / "dist/alias").symlink_to("index.html")
"""


@pytest.fixture
def fake_npm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[bool], Path]:
    def install(fails: bool) -> Path:
        tools, seen = tmp_path / "tools", tmp_path / "seen"
        tools.mkdir()
        seen.write_text("")
        for name in ("npm", "node"):
            text = FAKE_NPM.format(python=sys.executable, seen=str(seen), fails=fails)
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        monkeypatch.setenv("PATH", str(tools))
        monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example")
        monkeypatch.setenv("NPM_TOKEN", "do-not-pass")
        return seen

    return install


def test_the_probe_builds_twice_from_the_recorded_files_alone(
    tmp_path: Path, fake_npm: Callable[[bool], Path]
) -> None:
    seen = fake_npm(False)
    closure = golden.build_site(tmp_path / "site")
    lockfile = tmp_path / "package-lock.json"
    lockfile.write_text("{}")
    out = tmp_path / "evidence.json"
    assert build_probe.main([str(closure), str(lockfile), str(out)]) == 0
    document = json.loads(out.read_text())
    assert qualifier.load_input(EvidenceInput(out, None)).document is None
    observed = document["observation"]
    assert [b["exit_code"] for b in observed["builds"]] == [0, 0]
    assert observed["builds"][0]["files"][0] == {"path": "alias", "sha256": "link"}
    assert observed["pages"] == [
        {"path": "index.html", "canonical_urls": ["https://a.example/"]},
    ]
    calls = [json.loads(line) for line in seen.read_text().splitlines()]
    installs = [env for args, env in calls if args[0] == "ci"]
    builds = [env for args, env in calls if args[0] == "run"]
    # A site builder keeps its cache in node_modules, so one shared install would hide a difference.
    assert len(installs) == 2 and len(builds) == 2
    assert all("HTTPS_PROXY" in env for env in installs)
    assert all("HTTPS_PROXY" not in env and "NPM_TOKEN" not in env for env in builds)
    assert all("NPM_TOKEN" not in env for env in installs)


def test_the_probe_records_a_failed_build_and_does_not_judge_it(
    tmp_path: Path, fake_npm: Callable[[bool], Path]
) -> None:
    fake_npm(True)
    closure = golden.build_site(tmp_path / "site")
    lockfile = tmp_path / "package-lock.json"
    lockfile.write_text("{}")
    [failed] = build_probe.probe(closure, lockfile)["observation"]["builds"]
    assert failed["exit_code"] == 1 and failed["files"] == []
    assert failed["detail"] == "npm run build: the build broke in <work>/build-0"


def test_the_probe_refuses_what_it_cannot_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closure = golden.build_site(tmp_path)
    args = [str(closure), str(tmp_path / "package-lock.json"), str(tmp_path / "evidence.json")]
    assert build_probe.main(args) == 2
    assert "lockfile" in capsys.readouterr().err
    (tmp_path / "package-lock.json").write_text("{}")
    own = golden.build_site(tmp_path / "own", changed={"package-lock.json": "{}"})
    assert build_probe.main([str(own), *args[1:]]) == 2
    assert "would not use the lockfile given" in capsys.readouterr().err
    monkeypatch.setenv("PATH", str(tmp_path))
    assert build_probe.main(args) == 2
    assert "node is not installed" in capsys.readouterr().err
