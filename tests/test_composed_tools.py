"""What surrounds a composed run (ADR-003): the release record, the rehearsal builder, the
witness executor, and the producer digest of the composed code."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import pin_foundation_release as pin
import pytest
import yaml
from build_composed_closure import build

from l9_conformance.composed import PACKAGE_DIR, authority, code_digest
from l9_conformance.local_call import test_l9_witness as executor
from l9_conformance.receipt import verify_receipt
from l9_conformance.runner import CATALOG_INDEX, ClosureRunRequest, run_closure

# ── the release record ───────────────────────────────────────────────────────


def test_the_record_holds_only_exact_admitted_coordinates() -> None:
    document = yaml.safe_load(pin.RECORD.read_bytes())
    assert pin.RECORD.read_text().startswith(pin.HEADER)
    for release in document["releases"]:
        assert release["repository"] == "Quantum-L9/.github"
        assert len(release["revision"]) == 40
        for part in ("decision", "hashes", "admission_evidence"):
            assert release[part]["sha256"].startswith("sha256:")


def test_each_successor_core_profile_is_admitted_from_exactly_the_release_that_added_it() -> None:
    """The owner admitted core@3 in v3.67.0 and core@2 in v3.67.1, each at its catalog digest."""
    index = yaml.safe_load(authority.catalog_index().read_bytes())
    digests = {p["id"]: p["digest"] for p in index["profiles"]}
    for ref, since in (
        ("l9.fixture-profile/core@3", ["v3.67.0", "v3.67.1"]),
        ("l9.fixture-profile/core@2", ["v3.67.1"]),
    ):
        ledgers = {r.version: r.conformance_profiles for r in authority.releases().values()}
        assert {v: d[ref] for v, d in ledgers.items() if ref in d} == dict.fromkeys(
            since, digests[ref]
        )


def test_no_bound_profile_is_not_admitted() -> None:
    assert not authority.profiles_admitted(golden.RELEASE, [], [])
    ref = "l9.fixture-profile/core@1"
    bound = [(ref, golden.RELEASE.conformance_profiles[ref])]
    assert authority.profiles_admitted(golden.RELEASE, bound, [1])
    assert not authority.profiles_admitted(golden.RELEASE, bound, [0])
    assert not authority.profiles_admitted(golden.RELEASE, [(ref, "sha256:" + "0" * 64)], [1])


def test_the_composed_code_digest_covers_every_module_of_the_package() -> None:
    assert {p.name for p in PACKAGE_DIR.glob("*.py")} == {
        "__init__.py",
        "authority.py",
        "composition.py",
        "install_probe.py",
        "ports.py",
    }
    assert code_digest().startswith("sha256:")


# ── the witness executor ─────────────────────────────────────────────────────


def _index(**case: Any) -> dict[str, Any]:
    return {
        "module": "synthetic_witnesses",
        "registry": "WITNESSES",
        "cases": [{"id": "c", "disposition": "executable", "witness": "w", **case}],
    }


@pytest.mark.parametrize(
    ("body", "case", "verdict"),
    [
        ("lambda: None", {}, "pass"),
        ("lambda: (_ for _ in ()).throw(AssertionError('no'))", {}, "fail"),
        ("lambda: 1 / 0", {}, "error"),
        ("lambda: False", {}, "error"),
        ("__import__('asyncio').sleep", {}, "error"),
        ("lambda: (x for x in ())", {}, "error"),
        ("lambda: __import__('sys').exit(0)", {}, "error"),
        ("lambda: None", {"witness": "absent"}, "error"),
        ("undefined_name", {}, "error"),
        ("undefined_name", {"disposition": "unresolved", "blocked_by": ["why"]}, "unresolved"),
    ],
)
def test_a_witness_passes_only_when_it_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, case: dict[str, Any], verdict: str
) -> None:
    (tmp_path / "synthetic_witnesses.py").write_text(f"WITNESSES = {{'w': {body}}}\n")
    monkeypatch.setattr(sys, "path", [str(tmp_path), *sys.path])
    monkeypatch.delitem(sys.modules, "synthetic_witnesses", raising=False)
    assert executor.execute(_index(**case), "c")[0] == verdict


def test_an_unknown_case_is_an_error() -> None:
    assert executor.execute(_index(), "other")[0] == "error"


# ── the rehearsal builder ────────────────────────────────────────────────────


def _plan(root: Path) -> dict[str, Any]:
    golden.app(root / "source")
    closure = root / "source/closure"
    duties: list[dict[str, Any]] = [
        {"id": "D-1", "says": "writes", "seen": ["spend.within_the_limit_is_written"]},
        {"id": "D-2", "says": "is stopped", "seen": ["spend.stopped"]},
        {"id": "D-3", "says": "is unseen", "seen": []},
    ]
    ports = [{"id": "P-1", "says": "keeps", "seen": ["spend.within_the_limit_is_written"]}]
    (root / "obligations.yaml").write_text(yaml.safe_dump({"duties": duties, "ports": ports}))
    keys = {
        "document": str(root / "obligations.yaml"),
        "id": "id",
        "statement": "says",
        "witnesses": "seen",
    }
    return {
        "package": str(closure / "package"),
        "archetype_ref": golden.ARCHETYPE,
        "kind": "dependency",
        "authority_status": "admitted",
        "source_revision": golden.SOURCE_REVISION,
        "source_roots": [],
        "consumed": {golden.CORE: str(closure / "consumed/0")},
        "witness": {
            "files": [str(closure / "suite/witnesses.py")],
            "module": "witnesses",
            "registry": "WITNESSES",
        },
        "obligations": [{**keys, "list": "duties"}, {**keys, "list": "ports", "of_port": True}],
    }


def test_a_rehearsal_closure_keeps_every_witness_and_every_gap(tmp_path: Path) -> None:
    path = build(_plan(tmp_path), tmp_path / "out")
    assert json.loads(path.read_text())["compiler"]["name"].startswith("l9-conformance/")
    receipt = run_closure(
        ClosureRunRequest(closure_path=path, product_root=tmp_path, catalog_index=CATALOG_INDEX)
    )
    verify_receipt(receipt)
    verdicts = {
        o["obligation_id"]: (o["verification_class"], o["verdict"])
        for o in receipt["observation_or_outcome"]["obligations"]
    }
    # A conforming reference port is replayed; that a provider conforms is not shown by it.
    assert verdicts["obl.P-1#with-a-conforming-port"] == ("fixture_replay", "pass")
    assert verdicts["obl.P-1"] == ("external_runtime_evidence", "unresolved")
    assert verdicts["obl.D-1"][1] == "pass"
    assert verdicts["obl.D-2"][1] == "unresolved"  # names a witness the suite does not hold
    assert verdicts["obl.D-3"][1] == "unresolved"  # names none
    unattributed = next(v for k, v in verdicts.items() if "unattributed" in k)
    assert unattributed == ("fixture_replay", "pass")
    assert receipt["observation_or_outcome"]["birth_gate"]["birth_passable"] is False
