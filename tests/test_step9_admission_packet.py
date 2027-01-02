"""The packet for the owner (lane STEP9-ADMISSION-PACKET) says what the files say.

Each object it names is the file with that digest, each obligation has the source its profile
states, and each status is the one of the report of step 8. When a profile changes, the packet is
about another one, and a test fails until it is brought up to date.
"""

from __future__ import annotations

import re

import service_law_trace as law

from l9_conformance.digests import sha256_file

LANES = law.ROOT / "docs/campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes"
PACKET = (LANES / "STEP9-ADMISSION-PACKET.md").read_text(encoding="utf-8")
REPORT = (LANES / "STEP8-FULL-RUN.md").read_text(encoding="utf-8")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def _rows(text: str, heading: str) -> list[list[str]]:
    """The body of the first table after a heading, without the marks of code."""
    lines = text.partition(heading)[2].lstrip("\n").splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("|"))
    rows: list[list[str]] = []
    for line in lines[first:]:
        if not line.startswith("|"):
            break
        rows.append([c.strip().replace("`", "") for c in line.strip("|").split(" | ")])
    return rows[2:]


OBJECTS = {row[2]: row for row in _rows(PACKET, "## 1. The exact objects")}


def test_it_names_both_profiles_their_fixtures_and_their_criteria_and_nothing_else() -> None:
    named: dict[str, str] = {}
    for ref, (profile, criteria) in law.PROFILES.items():
        document = law.load(law.ROOT / profile)
        named |= {profile: ref, criteria: law.load(law.ROOT / criteria)["id"]}
        (fixture,) = document["membership"]
        index = law.load(law.ROOT / "l9_conformance/catalog/INDEX.yaml")
        (entry,) = [p for p in index["profiles"] if p["id"] == ref]
        (member,) = entry["membership"]
        assert member["id"] == fixture
        named[f"l9_conformance/{member['path']}"] = fixture
    assert {path: row[1] for path, row in OBJECTS.items()} == named


def test_each_digest_is_the_one_of_the_file() -> None:
    assert {path: row[3] for path, row in OBJECTS.items()} == {
        path: sha256_file(law.ROOT / path) for path in OBJECTS
    }


def test_each_obligation_has_the_source_its_profile_states() -> None:
    expected: list[tuple[str, str, str, str]] = []
    for profile, _ in law.PROFILES.values():
        for o in law.load(law.ROOT / profile)["obligations"]:
            source = o["law_source"]
            file = source["path"].removeprefix("semantics/")
            expected.append((o.get("rule", "C1"), o["id"], file, source["member"]))
    found = [
        (rule, obligation, source.partition(",")[0], source.rpartition(": ")[2])
        for rule, obligation, source in _rows(PACKET, "## 2. Where each obligation comes from")
    ]
    assert found == expected


def test_it_names_every_entry_that_was_open_and_none_is_left() -> None:
    settled: list[str] = []
    for profile, _ in law.PROFILES.values():
        document = law.load(law.ROOT / profile)
        assert document["unresolved"] == []
        settled += [
            document[name]["resolves"]
            for name in ("invalid_credential_ruling", "runtime_identity_ruling")
            if name in document
        ]
    assert settled == ["U-SERVICE-RUNTIME-3", "U-SERVICE-RUNTIME-4"]
    for entry in settled:
        assert PACKET.count(entry) >= 2, entry


def test_only_the_owner_s_questions_are_asked_of_the_owner() -> None:
    """The numbers stay those under which the questions were asked first."""
    words = "decided by the compiler CTO under delegated authority (2027-01-02)"
    asked = _rows(PACKET, "## 6. What only the owner can decide")
    decided = _rows(PACKET, "### What is decided")
    assert [row[0] for row in asked] == ["1", "6", "8"]
    assert [row[0] for row in decided] == ["2", "3", "4", "5", "7"]
    assert words in PACKET.partition("### What is decided")[2].partition("\n|")[0]


def test_each_status_is_the_one_of_the_report_of_step_8() -> None:
    expected = {row[0]: row[2] for row in _rows(REPORT, "**The profiles**")}
    expected |= {f"port {row[0]}": row[4] for row in _rows(REPORT, "**The ports**")}
    expected |= {f"case {row[0]}": row[1] for row in _rows(REPORT, "**The cases**")}
    name, value = _rows(REPORT, "**The gate**")[0]
    assert name == "birth_passable"
    expected[name] = value
    shown = {row[0]: row[1] for row in _rows(PACKET, "## 3. What was shown")}
    assert shown == expected


def test_every_digest_has_a_source() -> None:
    computed = {sha256_file(law.ROOT / path) for path in OBJECTS}
    assert {*DIGEST.findall(PACKET)} <= computed | {*DIGEST.findall(REPORT)}


def test_it_says_first_that_nothing_is_admitted() -> None:
    opening = PACKET.partition("## 1.")[0]
    assert "Neither profile is admitted." in opening
    assert "Proposed and not in effect" in opening
