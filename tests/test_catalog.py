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


# ── l9.fixture-profile/core@2: a draft candidate that cites Foundation law directly ──────

CORE_1_DIGEST = "sha256:3d2cb01a2b872215a3e2298b4e3b3d7ae99ecf867d6486f5730a3f98aba2bb2f"
CORE_2 = "l9.fixture-profile/core@2"


def _core_2() -> dict[str, Any]:
    return yaml.safe_load(
        (ROOT / "l9_conformance" / "catalog" / "fixture-profile-core-2.yaml").read_text()
    )


def test_core_1_is_unchanged_by_its_draft_successor() -> None:
    path = ROOT / "l9_conformance" / "catalog" / "fixture-profile-core-1.yaml"
    assert "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() == CORE_1_DIGEST
    index: dict[str, Any] = yaml.safe_load(
        (ROOT / "l9_conformance" / "catalog" / "INDEX.yaml").read_text()
    )
    entries = {p["id"]: p for p in index["profiles"]}
    assert entries["l9.fixture-profile/core@1"]["digest"] == CORE_1_DIGEST
    assert entries["l9.fixture-profile/core@1"]["status"] == "published"


def test_core_2_is_a_candidate_and_claims_no_admission() -> None:
    profile = _core_2()
    index: dict[str, Any] = yaml.safe_load(
        (ROOT / "l9_conformance" / "catalog" / "INDEX.yaml").read_text()
    )
    entry = next(p for p in index["profiles"] if p["id"] == CORE_2)
    assert entry["status"] == profile["status"] == "candidate"
    assert profile["lifecycle_stage"] == "candidate"
    assert profile["publication"]["admitted"] is False
    assert profile["draft"]["status"] == "draft_not_admitted"
    assert profile["successor_of"] == "l9.fixture-profile/core@1"
    core_1 = yaml.safe_load(
        (ROOT / "l9_conformance" / "catalog" / "fixture-profile-core-1.yaml").read_text()
    )
    assert profile["scope"] == core_1["scope"]


def test_core_2_carries_no_product_law_and_rules_on_its_unknowns() -> None:
    profile = _core_2()
    # Every obligation cites a pinned Quantum-L9/.github law file; none is fixture_replay,
    # because product behaviour is product law and enters only as a pinned fixture set.
    pinned = {f["path"] for f in profile["obligation_source"]["law_files"]}
    assert profile["obligation_source"]["repository"] == "Quantum-L9/.github"
    for ob in profile["obligations"]:
        assert ob["law_source"]["path"] in pinned
        assert ob["law_ref"].startswith("l9.product-kinds/global@1#kinds.dependency.")
        assert ob["verification_class"] in ("static_inspection", "external_runtime_evidence")
    # ADR-003: no product is named in the profile; the catalog index pins their fixture sets.
    assert profile["product_fixture_sets"]["pinned_in"] == "catalog_index"
    assert "sets" not in profile["product_fixture_sets"]
    assert "advertising" not in yaml.safe_dump(profile)
    assert profile["unresolved"] == []
    assert profile["verification_class_ruling"]["resolves"] == "U-DEP-CORE-1"
    assert profile["kind_requirements_scope"]["resolves"] == "U-DEP-CORE-2"
    assert profile["kind_requirements_scope"]["ruling"] == "out_of_class_profile_scope"


@pytest.mark.parametrize(
    ("change", "failure"),
    [
        ({"digest": "sha256:short"}, "has no sha256 digest"),
        ({"revision": "main"}, "has no exact revision"),
        ({"path": ""}, "fixture set of l9.advertising-bot is not"),
    ],
)
def test_an_inexact_pinned_fixture_set_fails(
    copy_root: Path, change: dict[str, str], failure: str
) -> None:
    index_path = copy_root / "l9_conformance" / "catalog" / "INDEX.yaml"
    index = yaml.safe_load(index_path.read_text())
    index["product_fixture_sets"][CORE_2][0].update(change)
    index_path.write_text(yaml.safe_dump(index, sort_keys=False))
    assert any(failure in f for f in check(copy_root))


def test_a_second_or_misplaced_fixture_set_fails(copy_root: Path) -> None:
    index_path = copy_root / "l9_conformance" / "catalog" / "INDEX.yaml"
    index = yaml.safe_load(index_path.read_text())
    sets = index["product_fixture_sets"]
    sets[CORE_2].append(dict(sets[CORE_2][0]))
    sets["l9.fixture-profile/core@1"] = [dict(sets[CORE_2][0])]
    index_path.write_text(yaml.safe_dump(index, sort_keys=False))
    failures = check(copy_root)
    assert any("more than one fixture set" in f for f in failures)
    assert any("core@1 does not defer to the catalog index" in f for f in failures)


def _core_2_law_root(tmp_path: Path, *, forbidden: list[str]) -> Path:
    law = tmp_path / "law"
    (law / "semantics").mkdir(parents=True)
    kinds = {
        "kinds": {
            "dependency": {"requires": ["installable_artifact"], "forbidden": forbidden},
        }
    }
    (law / "semantics" / "product_kinds.yaml").write_text(yaml.safe_dump(kinds))
    for name in ("dependency_archetypes.yaml", "binding_catalog.yaml"):
        (law / "semantics" / name).write_text("{}\n")
    return law


def _pin_core_2_law(root: Path, law: Path) -> None:
    rel = "l9_conformance/catalog/fixture-profile-core-2.yaml"
    profile = yaml.safe_load((root / rel).read_text())
    for entry in profile["obligation_source"]["law_files"]:
        entry["sha256"] = "sha256:" + hashlib.sha256((law / entry["path"]).read_bytes()).hexdigest()
    (root / rel).write_text(yaml.safe_dump(profile, sort_keys=False))
    _rebind(root, rel)


def test_core_2_obligations_trace_to_pinned_law(copy_root: Path, tmp_path: Path) -> None:
    law = _core_2_law_root(tmp_path, forbidden=["implicit_gate_registration"])
    _pin_core_2_law(copy_root, law)
    assert not [f for f in check(copy_root, law) if CORE_2 in f]


def test_core_2_obligation_absent_from_law_fails_the_trace(copy_root: Path, tmp_path: Path) -> None:
    law = _core_2_law_root(tmp_path, forbidden=[])
    _pin_core_2_law(copy_root, law)
    assert any(
        "implicit_gate_registration is not in semantics/product_kinds.yaml" in f
        for f in check(copy_root, law)
    )


def test_core_2_changed_law_bytes_fail_the_trace(copy_root: Path, tmp_path: Path) -> None:
    law = _core_2_law_root(tmp_path, forbidden=["implicit_gate_registration"])
    assert any(
        f"{CORE_2}: law file semantics/product_kinds.yaml sha256 differs" in f
        for f in check(copy_root, law)
    )


def test_core_2_obligation_outside_the_pinned_law_files_fails(copy_root: Path) -> None:
    rel = "l9_conformance/catalog/fixture-profile-core-2.yaml"
    profile = yaml.safe_load((copy_root / rel).read_text())
    profile["obligations"][0]["law_source"]["path"] = "semantics/invented.yaml"
    (copy_root / rel).write_text(yaml.safe_dump(profile, sort_keys=False))
    _rebind(copy_root, rel)
    assert any("is not a pinned law file" in f for f in check(copy_root))
