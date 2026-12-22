"""``driver_factory.data_files`` on the closure route (l9-conformance#10).

State's harness reads product data files at fixed product-relative paths. The closure
route bound only the harness root, so those cases errored in setup. A closure now names
the files in ``driver_factory.data_files`` (product-relative, outside the harness root,
sorted and unique, each with a raw-byte sha256); they reach the existing harness
binding and layout, and each must be bound at exactly the closure's digest. A closure
without the field binds no data file, exactly as before (tests/test_closure.py is
unchanged and covers that route).

Every closure here is the real compiled closure (the same fixture the closure tests use),
copied into a temporary directory; the data files are written into the copy's product.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from l9_conformance import closure, harness
from l9_conformance.digests import sha256_file
from l9_conformance.receipt import verify_receipt
from l9_conformance.runner import ClosureRunRequest, RunnerRefusal, run_closure

FIXTURE = Path(__file__).resolve().parents[1] / "testdata/compiled-closures/l9-state-711da68"
HARNESS = "src/l9_state_conformance_harness"
DATA_FILES = ("contracts/harness.yaml", "topology/state.json")


def _copy(dest: Path) -> tuple[Path, Path]:
    shutil.copytree(FIXTURE, dest)
    return dest / "closure" / "closure.json", dest / "product"


def _request(closure_json: Path, product: Path) -> ClosureRunRequest:
    return ClosureRunRequest(closure_path=closure_json, product_root=product)


def _closure_doc(closure_json: Path) -> dict[str, Any]:
    return json.loads(closure_json.read_text(encoding="utf-8"))


def _rewrite(closure_json: Path, mutate: Callable[[dict[str, Any]], None]) -> None:
    doc = _closure_doc(closure_json)
    mutate(doc)
    closure_json.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def _refused(closure_json: Path, product: Path, match: str) -> None:
    request = _request(closure_json, product)
    with pytest.raises(RunnerRefusal, match=match):
        run_closure(request)


@pytest.fixture
def compiled(tmp_path: Path) -> tuple[Path, Path]:
    return _copy(tmp_path / "fixture")


def _write_data_files(product: Path) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    for rel in DATA_FILES:
        path = product / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"data for {rel}\n", encoding="utf-8")
        entries.append({"path": rel, "sha256": sha256_file(path)})
    return entries


def _with_data_files(closure_json: Path, entries: Any) -> None:
    def mutate(doc: dict[str, Any]) -> None:
        doc["driver_factory"]["data_files"] = entries

    _rewrite(closure_json, mutate)


def test_a_closure_without_data_files_binds_none(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    loaded = closure.load(closure_json)

    assert "data_files" not in _closure_doc(closure_json)["driver_factory"]
    assert loaded.driver is not None
    assert loaded.driver.data_files == ()
    assert closure.harness_request(loaded, product).data_files == ()


def test_declared_data_files_reach_the_harness_binding(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    entries = _write_data_files(product)
    _with_data_files(closure_json, entries)
    loaded = closure.load(closure_json)

    request = closure.harness_request(loaded, product)
    binding = harness.bind(request)
    closure.check_driver(loaded, binding)

    assert request.data_files == DATA_FILES
    assert binding.data_files == DATA_FILES
    bound = {f["path"]: f["sha256"] for f in binding.files}
    assert {rel: bound[rel] for rel in DATA_FILES} == {e["path"]: e["sha256"] for e in entries}


def test_a_closure_run_lays_out_and_receipts_the_data_files(
    compiled: tuple[Path, Path],
) -> None:
    closure_json, product = compiled
    entries = _write_data_files(product)
    _with_data_files(closure_json, entries)

    receipt = run_closure(_request(closure_json, product))

    verify_receipt(receipt)
    files = {f["path"]: f["sha256"] for f in receipt["governing_coordinates"]["harness"]["files"]}
    assert {rel: files[rel] for rel in DATA_FILES} == {e["path"]: e["sha256"] for e in entries}


def test_a_data_file_digest_mismatch_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    entries = _write_data_files(product)
    (product / DATA_FILES[0]).write_text("drift\n", encoding="utf-8")
    _with_data_files(closure_json, entries)
    _refused(closure_json, product, "driver data file digest mismatch")


def test_a_missing_data_file_refuses(compiled: tuple[Path, Path]) -> None:
    closure_json, product = compiled
    entries = _write_data_files(product)
    (product / DATA_FILES[1]).unlink()
    _with_data_files(closure_json, entries)
    _refused(closure_json, product, "missing or not a regular file")


_DIGEST_A = "sha256:" + "a" * 64
_DIGEST_B = "sha256:" + "b" * 64


@pytest.mark.parametrize(
    ("entries", "match"),
    [
        ([{"path": f"{HARNESS}/data.json", "sha256": _DIGEST_A}], "inside the harness root"),
        ([{"path": HARNESS, "sha256": _DIGEST_A}], "inside the harness root"),
        ([{"path": "../outside.json", "sha256": _DIGEST_A}], "relative and contained"),
        ([{"path": "/etc/passwd", "sha256": _DIGEST_A}], "relative and contained"),
        (
            [{"path": "a.json", "sha256": _DIGEST_A}, {"path": "a.json", "sha256": _DIGEST_B}],
            "bound more than once",
        ),
        (
            [{"path": "b.json", "sha256": _DIGEST_A}, {"path": "a.json", "sha256": _DIGEST_B}],
            "not sorted",
        ),
        ([{"path": "a.json", "sha256": "a" * 64}], r"sha256:<64 hex>"),
        ([{"path": "a.json"}], "sha256"),
        ("contracts/harness.yaml", "expected list"),
    ],
)
def test_invalid_data_files_refuse(compiled: tuple[Path, Path], entries: Any, match: str) -> None:
    closure_json, product = compiled
    _with_data_files(closure_json, entries)
    with pytest.raises(closure.ClosureRefused, match=match):
        closure.load(closure_json)
    _refused(closure_json, product, match)


# --- Auditor findings (auditor-2, CONF-G1 contract, l9-conformance#12) ---


def test_auditor_a_data_file_behind_a_symlinked_directory_refuses(
    compiled: tuple[Path, Path], tmp_path: Path
) -> None:
    """CONF-G1: a symlink fails closed. Only the leaf is checked today, so a product
    directory that is a symlink to a tree outside the product lets the closure bind and
    lay out a file that is not in the product at all."""
    closure_json, product = compiled
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "state.json"
    secret.write_text("not product data\n", encoding="utf-8")
    (product / "linked").symlink_to(outside, target_is_directory=True)
    _with_data_files(closure_json, [{"path": "linked/state.json", "sha256": sha256_file(secret)}])

    def bind_and_check() -> None:
        loaded = closure.load(closure_json)
        closure.check_driver(loaded, harness.bind(closure.harness_request(loaded, product)))

    with pytest.raises((closure.ClosureRefused, harness.HarnessRefused)):
        bind_and_check()
    with pytest.raises(RunnerRefusal):
        run_closure(_request(closure_json, product))
