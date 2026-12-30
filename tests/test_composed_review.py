"""Regressions from the adversarial review of ADR-003: ways a composed run or an edited receipt
once claimed more than its evidence, and legitimate products it once refused."""

from __future__ import annotations

import copy
import json
import venv
from collections.abc import Callable
from pathlib import Path

import composed_closure_golden as golden
import pytest
from test_composed_closure import (
    Doc,
    Spec,
    _cases,  # pyright: ignore[reportPrivateUsage]
    _evidence,  # pyright: ignore[reportPrivateUsage]
    _outcome,  # pyright: ignore[reportPrivateUsage]
    _qualified_core,  # pyright: ignore[reportPrivateUsage]
    _reasons,  # pyright: ignore[reportPrivateUsage]
    _refused,  # pyright: ignore[reportPrivateUsage]
    _resigned,  # pyright: ignore[reportPrivateUsage]
    _run,  # pyright: ignore[reportPrivateUsage]
    ledger,  # pyright: ignore[reportUnusedImport]  # noqa: F401
)

from l9_conformance.closure import FIXTURE_IR_SCHEMAS
from l9_conformance.composed import authority, install_probe
from l9_conformance.qualifiers import installation
from l9_conformance.receipt import (
    FIXTURE_IR_REFS,
    ReceiptInvalid,
    composed_birth_gate,
    verify_receipt,
)

Ledger = Callable[..., None]


def _forged(receipt: Doc, mutate: golden.Mutate) -> Doc:
    """Edited, with the birth gate recomputed as well: nothing is left but the claim itself."""

    def whole(changed: Doc) -> None:
        mutate(changed)
        _outcome(changed)["birth_gate"] = composed_birth_gate(changed)

    return _resigned(receipt, whole)


def _invalid(receipt: Doc, mutate: golden.Mutate, match: str) -> None:
    with pytest.raises(ReceiptInvalid, match=match):
        verify_receipt(_forged(receipt, mutate))


# ── edited receipts ──────────────────────────────────────────────────────────


def test_obligations_cannot_be_invented_for_an_admitted_profile(tmp_path: Path) -> None:
    """The real core@1 is in the real ledger and carries no obligation."""
    ref = "l9.fixture-profile/core@1"

    def bind_core_1(document: Doc) -> None:
        document["profile_refs"] = [ref]
        document["fixture_case_sets"] = []

    path = golden.core(tmp_path, Spec(profile_ref=ref, closure=bind_core_1))
    receipt = _run(path)
    assert receipt["evidence_grade"] == "candidate_authority_rehearsal"

    def claim(changed: Doc) -> None:
        entry = changed["governing_coordinates"]["profile_coverage"][0]
        entry.update(declared_obligations=1, law_refs=["SYN-LIMIT"])
        changed["evidence_grade"] = "canonical"

    _invalid(receipt, claim, "law_refs are not the profile's obligations")


def test_a_canonical_grade_needs_the_profile_bytes(
    tmp_path: Path,
    ledger: Ledger,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    receipt = _qualified_core(tmp_path, ledger)
    monkeypatch.setattr(authority, "catalog_index", lambda: golden.REAL_CATALOG)
    with pytest.raises(ReceiptInvalid, match="is not in the catalog as bound"):
        verify_receipt(receipt)


def test_a_failed_behaviour_cannot_be_relabelled_as_open_evidence(
    tmp_path: Path,
    ledger: Ledger,  # noqa: F811
) -> None:
    receipt = _qualified_core(tmp_path, ledger)

    def relabel(changed: Doc) -> None:
        obligation = _outcome(changed)["obligations"][0]
        obligation.update(verdict="unresolved", cases=[])
        obligation["governing_laws"][0]["verification_class"] = "static_inspection"

    _invalid(receipt, relabel, "verification class is not its laws'")


def _drop_sources(changed: Doc) -> None:
    changed["governing_coordinates"]["semantic_source_digests"] = []


def _unbind_evidence(changed: Doc) -> None:
    changed["governing_coordinates"]["runtime_evidence"]["bound_digest"] = "sha256:" + "0" * 64
    for record in _outcome(changed)["qualifications"]:
        if record["evidence"].get("input"):
            record["evidence"]["input"]["bound_digest"] = "sha256:" + "0" * 64
            record["evidence_digest"] = golden.sha256_canonical(record["evidence"])


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        (_drop_sources, "an admitted authority binds the schemas"),
        (_unbind_evidence, "the evidence judged is not the evidence bound"),
    ],
)
def test_emptied_coordinates_are_invalid(
    tmp_path: Path,
    ledger: Ledger,  # noqa: F811
    mutate: golden.Mutate,
    match: str,
) -> None:
    _invalid(_qualified_core(tmp_path, ledger), mutate, match)


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"authority_revision": "evil/x@" + "1" * 40}, "other authority"),
        ({"evidence_grade": "candidate_authority_rehearsal"}, "contradicts itself"),
        ({"overall_verdict": "fail"}, "contradicts itself"),
    ],
)
def test_an_invented_core_receipt_summary_is_invalid(
    tmp_path: Path, changes: Doc, match: str
) -> None:
    receipt = _run(golden.app(tmp_path))
    consumed = _outcome(receipt)["composition"]["consumed_packages"][0]
    summary = {
        "receipt_identity": receipt["receipt_identity"],
        "product_ref": consumed["product_ref"],
        "manifest_digest": consumed["manifest_digest"],
        "authority_revision": golden.REVISION,
        "overall_verdict": "pass",
        "evidence_grade": "canonical",
        "birth_passable": True,
        **changes,
    }

    def insert(changed: Doc) -> None:
        _outcome(changed)["composition"]["consumed_packages"][0]["receipt"] = summary

    _invalid(receipt, insert, match)


# ── runs that evidenced something else ───────────────────────────────────────


@pytest.mark.parametrize(
    "rel", ["behavior/__init__.py", "behavior.cpython-312-x86_64-linux-gnu.so"]
)
def test_a_file_that_takes_a_compiled_module_s_place_refuses(tmp_path: Path, rel: str) -> None:
    spec = Spec(extra_source={f"l9_syn_core/{rel}": "def judge(request):\n    return {}\n"})
    _refused(golden.core(tmp_path, spec), "would take the place of the compiled")


def test_an_async_witness_that_never_ran_is_an_error(tmp_path: Path) -> None:
    source = golden.WITNESSES + (
        "\n\nasync def _never():\n    assert False\n\n\n"
        'WITNESSES["spend.over_the_limit_writes_nothing"] = _never\n'
    )
    receipt = _run(golden.app(tmp_path, Spec(witnesses=source)))
    assert _cases(receipt)["spend.over_the_limit_writes_nothing"][0] == "error"


def test_importing_the_core_alone_composes_nothing(tmp_path: Path) -> None:
    names = ("spend.within_the_limit_is_written", "spend.over_the_limit_writes_nothing")
    source = f"import l9_syn_core\n\nWITNESSES = {{n: (lambda: None) for n in {names!r}}}\n"
    receipt = _run(golden.app(tmp_path, Spec(witnesses=source)))
    assert _outcome(receipt)["composition"]["verdict"] == "unresolved"
    assert {v for v, _ in _cases(receipt).values()} == {"error"}


def test_a_profile_of_another_scope_refuses(tmp_path: Path) -> None:
    scope = {"product_kind": "node", "archetype_ref": "l9.node-archetype/worker@1"}
    index, _ = golden.catalog(tmp_path, scope=scope)
    path = golden.core(tmp_path, Spec(profile=True))
    _refused(path, "does not apply: its scope is", catalog_index=index)


def test_a_core_compiled_against_an_unbound_package_refuses(tmp_path: Path) -> None:
    base = golden.Package("l9.synthetic-base", "l9_syn_base", golden.CORE_SOURCE, "judge")
    record = base.record(base.write(tmp_path / "base"))
    _refused(
        golden.app(tmp_path / "app", bound_core=golden.core_package(consumed=[record])),
        "was compiled against l9.synthetic-base at",
    )


def test_two_products_under_one_distribution_name_refuse(tmp_path: Path) -> None:
    def rename(manifest: Doc) -> None:
        fields = manifest["emission"]["installable_artifact"]["fields"]
        fields["package_identity"]["value"] = "L9_syn.core"

    _refused(golden.app(tmp_path, Spec(package=rename)), "shares the subject's name")


@pytest.mark.parametrize("module", ["pluggy", "iniconfig", "yaml"])
def test_an_undeclared_third_party_import_is_an_error(tmp_path: Path, module: str) -> None:
    """Also for what the test tool itself had already imported."""
    source = {"l9_syn_app/extra.py": f"import {module}\n"}
    witnesses = golden.WITNESSES.replace("import l9_syn_app", "import l9_syn_app.extra")
    receipt = _run(golden.app(tmp_path, Spec(witnesses=witnesses, extra_source=source)))
    assert all("outside every bound package" in detail for _, detail in _cases(receipt).values())
    assert {v for v, _ in _cases(receipt).values()} == {"error"}


def test_a_law_without_an_obligation_refuses(tmp_path: Path) -> None:
    _refused(golden.core(tmp_path, Spec(drop_obligation="SYN-LIMIT")), "govern no obligation")


def test_a_gate_needs_behaviour_that_passed(tmp_path: Path) -> None:
    receipt = _run(golden.core(tmp_path))
    changed = copy.deepcopy(receipt)
    _outcome(changed)["obligations"][0]["verdict"] = "unresolved"
    assert "no behaviour of the subject was executed" in "\n".join(
        composed_birth_gate(changed)["reasons"]
    )
    assert "no behaviour" not in _reasons(receipt)


def test_a_suite_file_cannot_stand_in_for_the_runner(tmp_path: Path) -> None:
    path = golden.app(tmp_path)
    document = json.loads(path.read_text())
    digest = golden.write(path.parent / "suite/pytest.py", b"")
    document["suite_files"].append({"path": "pytest.py", "sha256": digest})
    path.write_text(json.dumps(document))
    _refused(path, "would shadow a module the runner needs")


def test_a_consumed_receipt_that_is_no_document_refuses(tmp_path: Path) -> None:
    (tmp_path / "r.json").write_text("[]")
    _refused(
        golden.app(tmp_path / "app"), "not a receipt", consumed_receipts=(tmp_path / "r.json",)
    )


# ── legitimate products ──────────────────────────────────────────────────────


def test_a_namespace_subpackage_is_bound_code(tmp_path: Path) -> None:
    witnesses = golden.WITNESSES.replace(
        "import l9_syn_app", "import l9_syn_app\nimport l9_syn_app.ns.mod"
    )
    receipt = _run(
        golden.app(
            tmp_path, Spec(witnesses=witnesses, extra_source={"l9_syn_app/ns/mod.py": "X = 1\n"})
        )
    )
    assert {v for v, _ in _cases(receipt).values()} == {"pass"}


@pytest.mark.parametrize(
    ("declared", "installed"),
    [
        ("1.0.0", "1.0.0"),
        ("1.0.0-rc.1", "1.0.0rc1"),
        ("v2.0-alpha", "2.0a0"),
        ("1.0-1", "1.0.post1"),
        ("1!1.0.dev3", "1!1.0.dev3"),
        ("1.0+Ubuntu-1", "1.0+ubuntu.1"),
        ("01.02", "1.2"),
        ("not a version", "not a version"),
    ],
)
def test_a_version_equals_its_installed_spelling(declared: str, installed: str) -> None:
    normalize: Callable[[str], str] = installation.normalized_version
    assert normalize(declared) == installed
    assert normalize("1.0.0") != normalize("1.0.1")


@pytest.mark.parametrize(
    ("source", "status"),
    [
        ("import importlib.resources\nimport importlib.metadata\n", "qualified"),
        ("import importlib\n", "failed"),
        ("import importlib.resources\nimportlib.import_module('x')\n", "failed"),
    ],
)
def test_reading_package_data_is_not_an_opaque_import(
    tmp_path: Path, source: str, status: str
) -> None:
    index, _ = golden.catalog(tmp_path)
    path = golden.core(tmp_path, Spec(profile=True, extra_source={"l9_syn_core/data.py": source}))
    receipt = _run(path, catalog_index=index, qualify=True, runtime_evidence=_evidence(path))
    record = next(
        q for q in _outcome(receipt)["qualifications"] if q["qualifier"]["id"].count("static")
    )
    assert record["status"] == status


@pytest.mark.parametrize("schema", ["l9.fixture-ir/v1", "l9.fixture-ir/v2"])
def test_an_admitted_core_may_bind_either_fixture_ir(
    tmp_path: Path,
    ledger: Ledger,  # noqa: F811
    schema: str,
) -> None:
    """0.4.0 refused its own receipt for an admitted package with a v2 fixture IR."""
    receipt = _qualified_core(tmp_path, ledger, Spec(profile=True, fixture_ir=schema))
    assert receipt["evidence_grade"] == "canonical"
    assert _outcome(receipt)["birth_gate"]["birth_passable"] is True


def test_every_fixture_ir_a_closure_may_bind_is_known_to_the_receipt() -> None:
    assert FIXTURE_IR_REFS == FIXTURE_IR_SCHEMAS


def test_an_admitted_authority_without_a_fixture_ir_is_invalid(
    tmp_path: Path,
    ledger: Ledger,  # noqa: F811
) -> None:
    def drop(changed: Doc) -> None:
        sources = changed["governing_coordinates"]["semantic_source_digests"]
        sources[:] = [s for s in sources if not s["ref"].startswith("l9.fixture-ir/")]

    _invalid(_qualified_core(tmp_path, ledger), drop, "an admitted authority binds the schemas")


def test_an_install_probe_without_its_tools_refuses_and_writes_no_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A missing pip used to be recorded as the package's failed installation."""
    bare = tmp_path / "bare"
    venv.create(bare, with_pip=False)
    python = str(bare / "bin" / "python")
    monkeypatch.setattr(install_probe.sys, "executable", python)
    evidence = tmp_path / "evidence.json"
    assert install_probe.main([str(golden.core(tmp_path / "core")), str(evidence)]) == 2
    refusal = capsys.readouterr().err
    assert refusal.startswith(f"REFUSED: {python} cannot build or install a package: pip and set")
    assert not evidence.exists()


def test_an_interpreter_without_pytest_refuses_before_any_case(tmp_path: Path) -> None:
    """The environment's fault is named, and never written into a receipt about the subject."""
    bare = tmp_path / "bare"
    venv.create(bare, with_pip=False)
    _refused(
        golden.core(tmp_path / "core"),
        "pytest is not installed there",
        python_executable=str(bare / "bin" / "python"),
    )
