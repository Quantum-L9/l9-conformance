"""Packaging (L1): the wheel carries the catalog and schema; installed entry points run.

A wheel is built from this checkout and installed with pip into an isolated virtual
environment. Every check that matters runs in that environment's interpreter with ``-I``
(no checkout on ``sys.path``) from a directory unrelated to the checkout, so it can only
pass if the installed package itself carries the resources.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import pytest
import yaml
from test_receipt_golden import BASELINE_PRODUCER_LABELS

import l9_conformance as pkg
from l9_conformance import runner
from l9_conformance.receipt import verify_receipt

CHECKOUT = Path(__file__).resolve().parents[1]
CLOSURE_FIXTURE = CHECKOUT / "testdata/compiled-closures/l9-state-711da68"
TIMEOUT = 900


def _run(cmd: list[str], cwd: Path, **kwargs: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT, check=False, **kwargs
    )


def _ok(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    proc = _run(cmd, cwd)
    assert proc.returncode == 0, f"{cmd}: {proc.stdout}\n{proc.stderr}"
    return proc


def _uv() -> str:
    uv = shutil.which("uv")
    assert uv is not None, "uv is required to build the wheel (make setup installs it)"
    return uv


def _bin(venv: Path, name: str) -> Path:
    return venv / ("Scripts" if os.name == "nt" else "bin") / name


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("dist")
    _ok([_uv(), "build", "--wheel", "--out-dir", str(out), str(CHECKOUT)], out)
    built = sorted(out.glob("l9_conformance-*.whl"))
    assert len(built) == 1, built
    return built[0]


@pytest.fixture(scope="module")
def venv(wheel: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("venv") / "env"
    _ok([_uv(), "venv", "--seed", "--python", sys.executable, str(root)], root.parent)
    _ok([str(_bin(root, "python")), "-I", "-m", "pip", "install", str(wheel)], root.parent)
    return root


@pytest.fixture
def elsewhere(tmp_path: Path) -> Path:
    """An empty working directory unrelated to the checkout."""
    path = tmp_path / "elsewhere"
    path.mkdir()
    return path


def _installed(venv: Path, cwd: Path, code: str) -> Any:
    proc = _ok([str(_bin(venv, "python")), "-I", "-c", code], cwd)
    return json.loads(proc.stdout)


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _project_version() -> str:
    """``[project] version`` of pyproject.toml, the release version authority."""
    with (CHECKOUT / "pyproject.toml").open("rb") as handle:
        version = tomllib.load(handle)["project"]["version"]
    assert isinstance(version, str) and version, version
    return version


def test_runner_version_is_the_package_version() -> None:
    """The receipt producer version is the package version (STN-L6, finding on #29)."""
    assert _project_version() == pkg.RUNNER_VERSION


def test_installed_wheel_metadata_carries_the_runner_version(venv: Path, elsewhere: Path) -> None:
    code = (
        "import json, importlib.metadata as m, l9_conformance as p; "
        "print(json.dumps([m.version('l9-conformance'), p.RUNNER_VERSION]))"
    )
    metadata, runner_version = _installed(venv, elsewhere, code)
    expected = _project_version()
    assert metadata == expected
    assert runner_version == expected


def test_the_installed_wheel_alone_runs_the_cases_of_a_closure(venv: Path, tmp_path: Path) -> None:
    """0.5.0 declared no pytest, so a fresh environment ended every case as an error."""
    golden.core(tmp_path)
    proc = _run([str(_bin(venv, "l9-conformance-run"))], tmp_path)
    receipt = json.loads((tmp_path / "receipt.json").read_text())
    assert receipt["observation_or_outcome"]["overall_verdict"] == "pass", proc.stdout


def test_wheel_ships_only_the_package(wheel: Path) -> None:
    import zipfile

    names = zipfile.ZipFile(wheel).namelist()
    tops = {n.split("/", 1)[0] for n in names}
    assert tops == {"l9_conformance", wheel.name.split("-py3")[0] + ".dist-info"}, tops
    assert "l9_conformance/catalog/INDEX.yaml" in names
    assert "l9_conformance/schemas/conformance-receipt-1.schema.json" in names
    # ADR-002: the successor receipt schema and the runner-owned local-call/v2 executor.
    assert "l9_conformance/schemas/conformance-receipt-3.schema.json" in names
    assert "l9_conformance/local_call/test_l9_local_call.py" in names
    # ADR-003: what the composed subject is verified and executed with.
    assert "l9_conformance/schemas/conformance-receipt-4.schema.json" in names
    assert "l9_conformance/schemas/installation-evidence-1.schema.json" in names
    assert "l9_conformance/foundation/foundation-releases.yaml" in names
    assert "l9_conformance/local_call/test_l9_witness.py" in names
    assert "l9_conformance/local_call/composition_guard.py" in names
    # The wheel's producer modules are exactly the b9d8153 code_digest set.
    modules = sorted(n for n in names if n.count("/") == 1 and n.endswith(".py"))
    assert tuple(modules) == BASELINE_PRODUCER_LABELS[:-1]


INSPECT = """
import json, l9_conformance
import l9_conformance as pkg
from l9_conformance import receipt, runner
print(json.dumps({
    "package": l9_conformance.__file__,
    "index": str(runner.CATALOG_INDEX),
    "catalog": {
        k: [v[0], str(v[2])] for k, v in runner._load_catalog(runner.CATALOG_INDEX).items()
    },
    "schema": str(receipt.SCHEMA_PATH),
    "schema_id": receipt.load_schema().get("$id"),
    "index_resource": str(pkg.resource_path(pkg.CATALOG_INDEX_RESOURCE)),
}))
"""


def test_installed_package_reads_catalog_and_schema_from_itself(
    venv: Path, elsewhere: Path
) -> None:
    got = _installed(venv, elsewhere, INSPECT)
    package = Path(got["package"]).resolve().parent
    assert not package.is_relative_to(CHECKOUT), package
    assert package.is_relative_to(venv.resolve()), package
    index = Path(got["index"])
    assert index == package / "catalog" / "INDEX.yaml" == Path(got["index_resource"])
    assert index.read_bytes() == (CHECKOUT / "l9_conformance/catalog/INDEX.yaml").read_bytes()

    doc = yaml.safe_load(index.read_text(encoding="utf-8"))
    entries = doc["profiles"]
    assert entries, "installed catalog is empty"
    assert set(got["catalog"]) == {str(e["id"]) for e in entries}
    for entry in entries:
        digest, path = got["catalog"][str(entry["id"])]
        profile = Path(path)
        assert profile.is_relative_to(package / "catalog")
        assert _sha(profile) == digest == entry["digest"]
        for member in entry["membership"]:
            fixture = package / str(member["path"])
            assert fixture.is_file(), fixture
            assert _sha(fixture) == member["digest"]

    schema = Path(got["schema"])
    assert schema == package / "schemas" / "conformance-receipt-1.schema.json"
    assert schema.read_bytes() == pkg.resource_path(pkg.RECEIPT_SCHEMA_RESOURCE).read_bytes()
    assert got["schema_id"]


def test_installed_sha256sums_digests_match_shipped_bytes(venv: Path, elsewhere: Path) -> None:
    package = Path(_installed(venv, elsewhere, INSPECT)["package"]).resolve().parent
    for line in (CHECKOUT / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, rel = line.split(maxsplit=1)
        assert rel.startswith("l9_conformance/"), rel
        shipped = package / rel.removeprefix("l9_conformance/")
        assert hashlib.sha256(shipped.read_bytes()).hexdigest() == digest, rel


def _work_dir(root: Path) -> Path:
    work = root / "work"
    shutil.copytree(CLOSURE_FIXTURE / "closure", work / "closure")
    shutil.copytree(CLOSURE_FIXTURE / "product", work / "product")
    (work / "receipt.json").write_text("stale\n", encoding="utf-8")
    return work


def _receipt(work: Path) -> dict[str, Any]:
    receipt: dict[str, Any] = json.loads((work / "receipt.json").read_text(encoding="utf-8"))
    verify_receipt(receipt)
    return receipt


def test_console_entry_runs_a_closure_in_the_current_directory(venv: Path, tmp_path: Path) -> None:
    work = _work_dir(tmp_path)
    proc = _run([str(_bin(venv, "l9-conformance-run"))], work)
    # The compiled State closure is a non-pass run (see test_closure.py): exit 1, receipt.
    assert proc.returncode == 1, proc.stderr
    receipt = _receipt(work)
    assert receipt["verification_basis"]["reproduction"] == runner.CLI_REPRODUCTION
    assert receipt["exact_subject_ref"]["product_ref"] == "l9.state"
    assert receipt["producer_identity"]["version"] == _project_version()


def test_the_cases_run_under_the_interpreter_case_python_names(venv: Path, tmp_path: Path) -> None:
    """The runner keeps its own environment; every case starts under the named interpreter."""
    work = _work_dir(tmp_path)
    log = tmp_path / "started.log"
    named = tmp_path / "case python"
    target = shlex.quote(sys.executable)
    script = f'#!/bin/sh\necho "$@" >> {shlex.quote(str(log))}\nexec {target} "$@"\n'
    named.write_text(script, encoding="utf-8")
    named.chmod(0o755)
    entry = str(_bin(venv, "l9-conformance-run"))
    proc = _run([entry, "--case-python", str(named)], work)
    assert proc.returncode == 1, proc.stderr
    receipt = _receipt(work)
    cases = [c for o in receipt["observation_or_outcome"]["obligations"] for c in o["cases"]]
    started = [line for line in log.read_text(encoding="utf-8").splitlines() if "-m pytest" in line]
    assert started and len(started) == len(cases)
    assert receipt["verification_basis"]["reproduction"] == (
        f"{runner.CLI_REPRODUCTION} --case-python '{named}'"
    )


@pytest.mark.parametrize(
    ("closure", "case_python", "reason"),
    [
        ("{}", "python3", "is not an absolute executable file"),
        ('{"schema": "l9.conformance-closure/v4"}', sys.executable, "runs no case"),
    ],
)
def test_case_python_is_refused_where_it_cannot_apply(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], closure: str, case_python: str, reason: str
) -> None:
    work = _work_dir(tmp_path)
    if closure != "{}":
        (work / "closure/closure.json").write_text(closure, encoding="utf-8")
    assert runner.run_work_dir(work, 30.0, "test", case_python=case_python) == 2
    assert reason in capsys.readouterr().err
    assert not (work / "receipt.json").exists()


def test_console_entry_refuses_without_a_closure(venv: Path, elsewhere: Path) -> None:
    (elsewhere / "receipt.json").write_text("stale\n", encoding="utf-8")
    proc = _run([str(_bin(venv, "l9-conformance-run")), "--timeout", "30"], elsewhere)
    assert proc.returncode == 2
    assert "REFUSED: no closure" in proc.stderr
    assert not (elsewhere / "receipt.json").exists()


@pytest.mark.parametrize("argv", [["closure.json"], ["--timeout", "0"]])
def test_console_entry_takes_no_paths_and_validates_timeout(
    venv: Path, elsewhere: Path, argv: list[str]
) -> None:
    proc = _run([str(_bin(venv, "l9-conformance-run")), *argv], elsewhere)
    assert proc.returncode == 2


def test_checkout_script_runs_by_path_from_an_unrelated_directory(
    tmp_path: Path, elsewhere: Path
) -> None:
    """``python <checkout>/scripts/run_conformance.py`` uses <checkout>/work, whatever the cwd.

    A copy of the checkout's script and package stands in for the checkout so the test
    never writes the real ``work/`` directory.
    """
    checkout = tmp_path / "checkout"
    shutil.copytree(CHECKOUT / "scripts", checkout / "scripts")
    shutil.copytree(
        CHECKOUT / "l9_conformance",
        checkout / "l9_conformance",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    work = _work_dir(checkout)
    script = checkout / "scripts" / "run_conformance.py"
    proc = _run([sys.executable, "-I", str(script)], elsewhere)
    assert proc.returncode == 1, proc.stderr
    receipt = _receipt(work)
    assert receipt["verification_basis"]["reproduction"].startswith(
        "python3 scripts/run_conformance.py"
    )
    assert list(elsewhere.iterdir()) == []


@pytest.mark.parametrize(
    ("resource", "importing"),
    [
        (pkg.CATALOG_INDEX_RESOURCE, "l9_conformance.runner"),
        (pkg.RECEIPT_SCHEMA_RESOURCE, "l9_conformance.receipt"),
    ],
)
def test_missing_packaged_resource_fails_loudly(
    venv: Path, tmp_path: Path, elsewhere: Path, resource: str, importing: str
) -> None:
    """An installed package missing a shipped resource refuses to import, naming it."""
    package = Path(_installed(venv, elsewhere, INSPECT)["package"]).resolve().parent
    broken = tmp_path / "broken"
    shutil.copytree(package, broken / "l9_conformance")
    (broken / "l9_conformance" / resource).unlink()
    code = f"import sys; sys.path.insert(0, {str(broken)!r}); import {importing}"
    proc = _run([str(_bin(venv, "python")), "-I", "-c", code], elsewhere)
    assert proc.returncode != 0
    assert "PackagedResourceMissing" in proc.stderr
    assert f"l9_conformance/{resource} is missing" in proc.stderr


def test_resource_path_names_a_missing_resource() -> None:
    with pytest.raises(pkg.PackagedResourceMissing, match=r"catalog/absent\.yaml"):
        pkg.resource_path("catalog/absent.yaml")


def test_resource_path_resolves_inside_the_package() -> None:
    import l9_conformance

    package = Path(l9_conformance.__file__).resolve().parent
    assert pkg.resource_path(pkg.CATALOG_INDEX_RESOURCE).resolve() == (
        package / "catalog" / "INDEX.yaml"
    )


def test_the_install_probe_observes_a_real_installation(
    venv: Path, elsewhere: Path, tmp_path: Path
) -> None:
    """The evidence a qualifying run judges comes from a real build and install (ADR-003)."""
    python = str(_bin(venv, "python"))
    _ok([python, "-I", "-m", "pip", "install", "setuptools>=75"], elsewhere)
    probe = [python, "-I", "-m", "l9_conformance.composed.install_probe"]
    closure_path = golden.app(tmp_path / "app")
    evidence = tmp_path / "evidence.json"
    printed = _ok([*probe, str(closure_path), str(evidence)], elsewhere).stdout.strip()
    assert printed == _sha(evidence)
    observation = json.loads(evidence.read_text())["observation"]
    assert observation["install_exit_code"] == 0, observation["install_detail"]
    # The consumed core is installed beside its consumer, and nothing else is.
    assert [d["name"] for d in observation["distributions"]] == ["l9-syn-app", "l9-syn-core"]
    assert observation["surfaces"] == [{"exported_as": "l9_syn_app:spend", "outcome": "callable"}]

    # A dependency the closure does not bind is not fetched: the installation fails.
    unbound = golden.core(tmp_path / "unbound")
    pyproject = unbound.parent / "package/pyproject.toml"
    assert "dependencies = []" in pyproject.read_text()
    package = golden.core_package(dependencies=["l9-not-bound==1.0.0"])
    shutil.rmtree(unbound.parent / "package")
    document = json.loads(unbound.read_text())
    document["package"]["manifest_digest"] = package.write(unbound.parent / "package")
    unbound.write_text(json.dumps(document))
    _ok([*probe, str(unbound), str(evidence)], elsewhere)
    assert json.loads(evidence.read_text())["observation"]["install_exit_code"] != 0
