"""Catalog integrity: real catalog passes; tampered copies fail."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from check_catalog import _check_law, check  # pyright: ignore[reportPrivateUsage]

ROOT = Path(__file__).resolve().parents[1]
AS_PROFILES = [
    f"l9.fixture-profile/authoritative-state-{c}@1"
    for c in ("core", "capability", "runtime", "adapter")
]


@pytest.fixture
def copy_root(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "l9_conformance" / "catalog", tmp_path / "l9_conformance" / "catalog")
    shutil.copy(ROOT / "SHA256SUMS", tmp_path / "SHA256SUMS")
    return tmp_path


def _rebind(root: Path, rel: str) -> None:
    """Re-record a changed file's digest in INDEX and SHA256SUMS (simulates a careless edit)."""
    new = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    index = root / "l9_conformance" / "catalog" / "INDEX.yaml"
    sums = root / "SHA256SUMS"
    old = next(
        line.split()[0] for line in sums.read_text().splitlines() if line.endswith("  " + rel)
    )
    index.write_text(index.read_text().replace(old, new))
    sums.write_text(sums.read_text().replace(old, new))
    for profile in (root / "l9_conformance" / "catalog").glob("fixture-profile-*.yaml"):
        profile.write_text(profile.read_text().replace(old, new))


def test_real_catalog_passes() -> None:
    assert check(ROOT) == []


def test_catalog_lists_four_authoritative_state_profiles() -> None:
    index: dict[str, Any] = yaml.safe_load(
        (ROOT / "l9_conformance" / "catalog" / "INDEX.yaml").read_text()
    )
    entries = {p["id"]: p for p in index["profiles"]}
    for pid in AS_PROFILES:
        assert entries[pid]["status"] == "candidate"
        assert len(entries[pid]["membership"]) == 1
    assert entries["l9.fixture-profile/core@1"]["status"] == "published"


AS_CLASSES = ("core", "capability", "runtime", "adapter")


def _as_profile(cls: str) -> dict[str, Any]:
    return yaml.safe_load(
        (
            ROOT
            / "l9_conformance"
            / "catalog"
            / f"fixture-profile-authoritative-state-{cls}-1.yaml"
        ).read_text()
    )


def test_profiles_record_unknowns_not_law() -> None:
    for cls in AS_CLASSES:
        profile = _as_profile(cls)
        # Route 1a (Quantum-L9/.github#351 section 3): no Unknown remains; each former Unknown is
        # resolved by a recorded scope ruling or a digest-bound product declaration, never by law.
        assert profile["unresolved"] == []
        scope = profile["archetype_requirements_scope"]
        assert scope["ruling"] == "out_of_class_profile_scope"
        assert scope["basis"]["path"] == "semantics/node_archetypes.yaml"
        assert scope["unassigned_archetype_requirements"]
        (fixture_set,) = profile["product_fixture_sets"]["sets"]
        assert fixture_set["ref"] == "urn:l9:state:fixtures:OperationConformance:1.0"
        # The product-declared set is the law_index bytes the profile already binds.
        assert fixture_set["digest"] == profile["obligation_source"]["law_index"]["sha256"]
        # ...read from the same product file at the same product revision (K3: both bind State's
        # fixture-ir@2 set at one commit, so the law_index cannot drift from the declared set).
        source = profile["obligation_source"]
        assert source["repository"] == fixture_set["repository"] == "Quantum-L9/l9-state"
        assert source["revision"] == fixture_set["revision"]
        assert source["law_index"]["path"] == fixture_set["path"]
        assert profile["publication"]["admitted"] is False


def test_classification_rule_stated_once_in_index() -> None:
    index: dict[str, Any] = yaml.safe_load(
        (ROOT / "l9_conformance" / "catalog" / "INDEX.yaml").read_text()
    )
    assert index["authoritative_state_classification"]["owner"] == "l9-conformance"
    for cls in AS_CLASSES:
        ref = _as_profile(cls)["classification_rule_ref"]
        assert ref == "catalog/INDEX.yaml#authoritative_state_classification"


def test_every_state_law_is_carried_by_exactly_one_profile_or_unresolved_everywhere() -> None:
    carried: dict[str, str] = {}
    unassigned: list[frozenset[str]] = []
    sources: set[str] = set()
    for cls in AS_CLASSES:
        profile = _as_profile(cls)
        sources.add(yaml.safe_dump(profile["obligation_source"], sort_keys=True))
        for ob in profile["obligations"]:
            assert ob["law_ref"] not in carried, f"{ob['law_ref']} in {carried.get(ob['law_ref'])}"
            assert ob["id"] == f"O-AS-{cls.upper()}-{ob['law_ref']}"
            carried[ob["law_ref"]] = cls
        pending = [u for u in profile["unresolved"] if u["kind"] == "law_class_assignment"]
        unassigned.append(frozenset(pending[0]["unassigned_laws"]) if pending else frozenset())
    # One source binding for all four profiles, and the same unassigned set in each.
    assert len(sources) == 1
    assert len(set(unassigned)) == 1
    assert not (unassigned[0] & set(carried))
    # Every class carries at least one law witness.
    assert set(carried.values()) == set(AS_CLASSES)
    # CTO ruling (INDEX authoritative_state_classification.ruling): every one of State's 31 laws
    # is assigned, so no profile carries a pending law_class_assignment Unknown.
    assert unassigned[0] == frozenset()
    assert len(carried) == 31


def test_tampered_profile_bytes_fail(copy_root: Path) -> None:
    path = (
        copy_root / "l9_conformance" / "catalog" / "fixture-profile-authoritative-state-core-1.yaml"
    )
    path.write_text(path.read_text() + "# edit\n")
    assert any("digest" in f for f in check(copy_root))


def test_orphan_sha256sums_line_fails(copy_root: Path) -> None:
    sums = copy_root / "SHA256SUMS"
    sums.write_text(sums.read_text() + "0" * 64 + "  catalog/ghost.yaml\n")
    assert any("no INDEX entry binds" in f for f in check(copy_root))


def test_missing_sha256sums_line_fails(copy_root: Path) -> None:
    sums = copy_root / "SHA256SUMS"
    sums.write_text(
        "\n".join(line for line in sums.read_text().splitlines() if "runtime-1.yaml" not in line)
        + "\n"
    )
    assert any("SHA256SUMS entry None" in f for f in check(copy_root))


def test_fixture_class_drift_fails_even_when_rebound(copy_root: Path) -> None:
    rel = "l9_conformance/catalog/fixtures/authoritative-state-requires-adapter.yaml"
    path = copy_root / rel
    path.write_text(
        path.read_text().replace("conformance_class: adapter", "conformance_class: core")
    )
    _rebind(copy_root, rel)
    # Profile bytes changed too (membership_digests), so rebind the profile as well.
    _rebind(copy_root, "l9_conformance/catalog/fixture-profile-authoritative-state-adapter-1.yaml")
    failures = check(copy_root)
    assert any("differs from profile" in f for f in failures)


def _law(tmp_path: Path, classes: list[str]) -> tuple[Path, dict[str, Any]]:
    law = tmp_path / "law"
    (law / "semantics").mkdir(parents=True)
    doc = {"archetypes": [{"id": "x/arch@1", "requires": {"conformance_classes": classes}}]}
    path = law / "semantics" / "node_archetypes.yaml"
    path.write_text(yaml.safe_dump(doc))
    fixture: dict[str, Any] = {
        "id": "x/fixture@1",
        "conformance_class": "adapter",
        "source_law": {
            "path": "semantics/node_archetypes.yaml",
            "sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
        },
        "observable": {"archetype_id": "x/arch@1", "required_conformance_classes": classes},
    }
    return law, fixture


def test_law_trace_positive(tmp_path: Path) -> None:
    law, fixture = _law(tmp_path, ["core", "adapter"])
    failures: list[str] = []
    _check_law(fixture, law, failures)
    assert failures == []


def test_law_trace_refuses_invented_class(tmp_path: Path) -> None:
    law, fixture = _law(tmp_path, ["core"])
    fixture["observable"]["required_conformance_classes"] = ["core", "adapter"]
    failures: list[str] = []
    _check_law(fixture, law, failures)
    assert any("does not require class adapter" in f for f in failures)


def test_law_trace_refuses_changed_law_bytes(tmp_path: Path) -> None:
    law, fixture = _law(tmp_path, ["core", "adapter"])
    (law / "semantics" / "node_archetypes.yaml").write_text("archetypes: []\n")
    failures: list[str] = []
    _check_law(fixture, law, failures)
    assert any("differs from pinned" in f for f in failures)
