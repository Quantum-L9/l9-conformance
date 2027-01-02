"""The half of ``full_service_run.py`` that needs no compiler, on this repository's own service.

The synthetic service of ``service_receipt_golden.py`` stands in for a compiled one. It is really
installed, started and asked, twice. What the script does with the compiler is not tested here: that
is the run itself, whose report stands in the lane document STEP8-FULL-RUN.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import composed_closure_golden as golden
import full_service_run as full
import pytest
import service_receipt_golden as six
import service_run_golden as base

from l9_conformance import receipt as receipts
from l9_conformance.composed import authority
from l9_conformance.digests import sha256_file
from l9_conformance.service_receipt import receipt as service

Doc = dict[str, Any]
LANE = full.ROOT / ("docs/campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes/STEP8-FULL-RUN.md")
RULES = ("C1", "R1", "R2", "R3", "R4", "R5")


@pytest.fixture(scope="module", autouse=True)
def newest() -> Generator[None]:
    """The synthetic closures state the recorded release that admits a service."""
    release = next(r for r in authority.releases().values() if r.version == "v3.67.1")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(golden, "RELEASE", release)
        patch.setattr(golden, "REVISION", release.coordinate)
        yield


@pytest.fixture(scope="module")
def out(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder as ``run`` leaves it."""
    made = tmp_path_factory.mktemp("full-run")
    six.service(made / "first")
    shutil.copytree(made / "first/closure", made / "second/closure")
    plan = full.plan_for({base.VARIABLE: base.SESSION}, "spend", base.CASE)
    for name in ("first", "second"):
        full.judged(made / name, plan, made / "work" / name / "judge")
    full.put(
        made / "run.json",
        {
            "compiler_commit": "c" * 40,
            "conformance_commit": "d" * 40,
            "compiled": {"compiler": "0", "authority_revision": "a" * 40, "profiles": []},
            "without_the_mark": full.without_the_mark(made / "first", made / "work/first/judge"),
        },
    )
    return made


@pytest.fixture
def receipt(out: Path) -> Doc:
    return json.loads((out / "first/receipt.json").read_text())


def _rows(report: str, title: str) -> list[list[str]]:
    lines = report.partition(f"**{title}**")[2].partition("\n**")[0].splitlines()
    rows = [[c.strip(" `") for c in line.strip("|").split(" | ")] for line in lines if "|" in line]
    return rows[2:]


def _believed(monkeypatch: pytest.MonkeyPatch, receipt: Doc) -> None:
    """Every check of the receipt is passed, whatever it says."""

    def believed(*_: Any) -> None:
        return None

    def read(_: str) -> Doc:
        return receipt

    monkeypatch.setattr(receipts, "verify_receipt", believed)
    monkeypatch.setattr(service, "verify_with_closure", believed)
    monkeypatch.setattr(full.json, "loads", read)


# ── the report ───────────────────────────────────────────────────────────────


def test_each_status_of_the_report_is_the_one_of_the_receipt(out: Path, receipt: Doc) -> None:
    report, outcome = full.report(out), receipt["observation_or_outcome"]
    statuses = {q["law_ref"]: q["status"] for q in outcome["qualifications"]}
    profiles = _rows(report, "The profiles")
    assert [row[0] for row in profiles] == list(RULES)
    assert {row[1]: row[2] for row in profiles} == statuses
    ports = [
        [p["port_ref"], p["behind"]["kind"], proof["kind"], proof["status"], p["status"]]
        for p in outcome["ports"]
        for proof in p["proofs"]
    ]
    assert [row[:5] for row in _rows(report, "The ports")] == ports
    cases = [[c["case_id"], c["verdict"]] for o in outcome["obligations"] for c in o["cases"]]
    assert _rows(report, "The cases") == cases
    assert _rows(report, "The gate")[0] == ["birth_passable", "false"]
    for number, reason in enumerate(outcome["birth_gate"]["reasons"], 1):
        assert f"\n{number}. {reason}\n" in report


def test_the_report_follows_another_receipt(
    out: Path, receipt: Doc, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No status stands in the script: a receipt with another one gives a report with it."""
    for record in receipt["observation_or_outcome"]["qualifications"]:
        record["status"] = "failed"
    receipt["observation_or_outcome"]["ports"][0]["status"] = "error"

    def other(_: Path) -> Doc:
        return receipt

    monkeypatch.setattr(full, "verified", other)
    report = full.report(out)
    assert [row[2] for row in _rows(report, "The profiles")] == ["failed"] * len(RULES)
    assert _rows(report, "The ports")[0][4] == "error"


def test_the_report_says_that_the_service_is_made_up_and_refused(out: Path) -> None:
    report = full.report(out)
    assert full.MADE_UP in report
    assert service.SYNTHETIC in report


def test_a_document_has_to_hold_exactly_the_report(out: Path, tmp_path: Path) -> None:
    report, document = full.report(out), tmp_path / "lane.md"
    document.write_text(f"# before\n\n{report}\nafter\n")
    assert full.compare(out, document) == []
    document.write_text(report.replace("| qualified |", "| passed |", 1))
    assert any("| passed |" in line for line in full.compare(out, document))
    for text in ("nothing", report + report):
        document.write_text(text)
        assert full.compare(out, document) == ["the document does not hold exactly one report"]


def test_the_command_tells_equal_from_different(
    out: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document = tmp_path / "lane.md"
    arguments = ["compare", "--out", str(out), "--document", str(document)]
    document.write_text(full.report(out))
    assert full.main(arguments) == 0
    document.write_text(full.report(out).replace("false", "true"))
    assert full.main(arguments) == 1
    assert "`birth_passable` | true" in capsys.readouterr().out


# ── a receipt that is no refusal ends the run ────────────────────────────────


def _opened(receipt: Doc) -> None:
    full.gate_of(receipt)["birth_passable"] = True


def _unnamed(receipt: Doc) -> None:
    full.gate_of(receipt)["reasons"].remove(service.SYNTHETIC)


def _pinned(receipt: Doc) -> None:
    gate = full.gate_of(receipt)
    gate["reasons"] = [r for r in gate["reasons"] if not r.startswith(full.NOT_PINNED)]


def _older(receipt: Doc) -> None:
    receipt["schema"] = receipts.SCHEMA_ID_V4


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (_opened, "the gate opened"),
        (_older, "no receipt @6"),
        (_unnamed, "does not name that the service is synthetic"),
        (_pinned, "does not name that the published catalog pins no such cases"),
    ],
)
def test_a_run_that_is_no_refusal_is_an_error(
    out: Path,
    receipt: Doc,
    change: Callable[[Doc], None],
    problem: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    change(receipt)
    _believed(monkeypatch, receipt)
    with pytest.raises(full.Refused, match=problem):
        full.verified(out / "first")


def test_the_receipt_is_verified_alone(
    out: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifying it with its closure would do this as well, so that is taken away here."""

    def nothing(*_: Any) -> None:
        return None

    monkeypatch.setattr(service, "verify_with_closure", nothing)
    changed = json.loads((out / "first/receipt.json").read_text())
    changed["emitted_at"] = "2000-01-01T00:00:00Z"
    full.put(tmp_path / "receipt.json", changed)
    with pytest.raises(receipts.ReceiptInvalid, match="receipt_digest mismatch"):
        full.verified(tmp_path)


def test_the_receipt_is_verified_alone_and_with_its_closure(out: Path, tmp_path: Path) -> None:
    at = tmp_path / "first"
    shutil.copytree(out / "first", at)
    full.verified(at)
    changed = json.loads((at / "receipt.json").read_text())
    changed["emitted_at"] = "2000-01-01T00:00:00Z"
    full.put(at / "receipt.json", changed)
    with pytest.raises(receipts.ReceiptInvalid, match="receipt_digest mismatch"):
        full.verified(at)
    shutil.copy(out / "first/receipt.json", at)
    shutil.rmtree(at / "closure")
    six.service(at, calls=six.CALLS + "\n# another file\n")
    with pytest.raises(receipts.ReceiptInvalid, match="about another closure"):
        full.verified(at)


# ── the mark ─────────────────────────────────────────────────────────────────


def test_every_way_to_take_out_the_mark_is_refused(out: Path) -> None:
    *refused, whole = json.loads((out / "run.json").read_text())["without_the_mark"]
    assert [a["end"] for a in refused] == ["refused"] * 5
    # Each is refused for what was done, and not because something else does not work.
    for attempt, words in zip(
        refused,
        (
            "the plan is not valid",
            "the file is not the bound one",
            "birth_gate is not derived",
            "synthetic: not what follows",
            "the text is not the one its digest names",
        ),
        strict=True,
    ):
        assert words in attempt["because"]
    assert whole["end"] == "sealed, and its gate refuses"


def test_an_attempt_that_is_let_through_ends_the_run(
    out: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def lets_through(body: Doc) -> Doc:
        return body

    monkeypatch.setattr(receipts, "finalize", lets_through)
    monkeypatch.setattr(full, "probed", _refuses)
    with pytest.raises(full.Refused, match="let through: the reason taken out"):
        full.without_the_mark(out / "first", out / "work/first/judge")


def test_a_gate_that_opens_without_the_mark_ends_the_run(
    out: Path, receipt: Doc, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opened(receipt)
    verify = receipts.verify_receipt

    def opens(_: Path, __: Path, evidence: Path, digest: str) -> Doc:
        if sha256_file(evidence) != digest:
            raise full.Refused("not the bound one")
        return receipt

    def believes_it(other: Doc) -> None:
        if other is not receipt:
            verify(other)

    monkeypatch.setattr(full, "sealed", opens)
    monkeypatch.setattr(full, "probed", _refuses)
    monkeypatch.setattr(receipts, "verify_receipt", believes_it)
    with pytest.raises(full.Refused, match="the gate opened for evidence that denies the mark"):
        full.without_the_mark(out / "first", out / "work/first/judge")


def _refuses(*_: Any) -> None:
    raise full.Refused("not asked here")


# ── the repetition ───────────────────────────────────────────────────────────


def test_two_runs_differ_only_where_a_clock_is_written(out: Path) -> None:
    text = "\n".join(full.repeated(out))
    assert "files of the closure" in text
    assert "`receipt_digest`" in text
    assert "status" not in "".join(
        row[1] for row in _rows("**The repetition**" + text, "The repetition")
    )


def test_a_slower_answer_differs_in_what_follows_from_the_evidence(
    out: Path, tmp_path: Path
) -> None:
    made = tmp_path / "out"
    shutil.copytree(out, made)
    evidence = made / "second/service-run.json"
    document = json.loads(evidence.read_text())
    observed = json.loads((made / "first/service-run.json").read_text())["observation"]
    for path in ("health", "ready"):
        slower = observed[path]["milliseconds"] + 1
        document["observation"][path]["milliseconds"] = slower
    document["observation"]["start"]["unready_seen"] = not observed["start"]["unready_seen"]
    full.put(evidence, document)
    index = out / "work/second/judge/catalog/INDEX.yaml"
    closure = made / "second/closure/closure.json"
    other = full.sealed(closure, index, evidence, sha256_file(evidence))
    full.put(made / "second/receipt.json", other)
    rows = _rows("**The repetition**" + "\n".join(full.repeated(made)), "The repetition")
    assert "Equal in both: `service-run.json`" not in "\n".join(full.repeated(made))
    places = {row[1] for row in rows}
    assert {
        "observation.health.milliseconds",
        "observation.ready.milliseconds",
        "observation.start.unready_seen",
        "governing_coordinates.evidence.service_run.text",
        "observation_or_outcome.qualifications[].evidence_digest",
    } <= places


def test_the_second_receipt_is_verified_too(out: Path, tmp_path: Path) -> None:
    made = tmp_path / "out"
    shutil.copytree(out, made)
    changed = json.loads((made / "second/receipt.json").read_text())
    changed["emitted_at"] = "2000-01-01T00:00:00Z"
    full.put(made / "second/receipt.json", changed)
    with pytest.raises(receipts.ReceiptInvalid, match="receipt_digest mismatch"):
        full.repeated(made)


def test_another_closure_in_the_repetition_is_an_error(out: Path, tmp_path: Path) -> None:
    made = tmp_path / "out"
    shutil.copytree(out, made)
    (made / "second/closure/one-more").write_text("")
    with pytest.raises(full.Refused, match="two closures"):
        full.repeated(made)


def test_a_difference_nobody_explained_is_an_error(out: Path, receipt: Doc) -> None:
    other = copy.deepcopy(receipt)
    other["emitted_at"] = "another time"
    assert full.differences("receipt.json", receipt, other) == [
        ("emitted_at", "when the receipt was sealed")
    ]
    other["observation_or_outcome"]["ports"][1]["status"] = "error"
    with pytest.raises(full.Refused, match=r"observation_or_outcome\.ports\[\]\.status"):
        full.differences("receipt.json", receipt, other)


@pytest.mark.parametrize(
    "other", [{"a": []}, {"a": [1, 2]}, {"a": [1], "b": []}, {"a": {"0": 1}}, {}]
)
def test_an_empty_or_a_further_part_is_a_difference(other: Doc) -> None:
    with pytest.raises(full.Refused, match="two runs of the same commits differ"):
        full.differences("receipt.json", {"a": [1]}, other)


# ── the checkouts ────────────────────────────────────────────────────────────


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    at = tmp_path / "checkout"
    (at / "src").mkdir(parents=True)
    (at / "src/module.py").write_text("")
    (at / "README").write_text("")
    who = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")
    for command in (("init", "-q"), ("add", "."), (*who, "commit", "-q", "-m", "synthetic")):
        subprocess.run(["git", *command], cwd=at, check=True)
    return at


def test_a_checkout_is_named_by_its_commit_only_when_it_is_that_commit(checkout: Path) -> None:
    assert len(full.commit_of(checkout, ("src",))) == 40
    (checkout / "notes").write_text("beside the code")
    full.commit_of(checkout, ("src",))
    (checkout / "src/another.py").write_text("")
    with pytest.raises(full.Refused, match=r"another\.py"):
        full.commit_of(checkout, ("src",))
    (checkout / "src/another.py").unlink()
    (checkout / "README").write_text("changed")
    with pytest.raises(full.Refused, match="README"):
        full.commit_of(checkout, ("src",))
    (checkout / "README").write_text("")
    (checkout / "src/module.py").write_text("changed")
    with pytest.raises(full.Refused, match=r"module\.py"):
        full.commit_of(checkout, ("src",))


def test_a_file_left_in_a_repository_is_seen_and_the_own_environment_is_not(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (checkout / ".git/info/exclude").write_text("*.pyc\nenvironment/\n")
    monkeypatch.setattr(full.sys, "prefix", str(checkout / "environment"))
    before = full.held_by(checkout)
    (checkout / "environment").mkdir()
    (checkout / "environment/module.pyc").write_text("")
    assert full.held_by(checkout) == before
    for left in ("src/module.pyc", "notes"):
        (checkout / left).write_text("")
        assert full.held_by(checkout) != before
        (checkout / left).unlink()


def test_the_folder_is_a_new_one_outside_of_both_repositories(
    checkout: Path, tmp_path: Path
) -> None:
    for folder in (tmp_path, full.ROOT / "never-made", checkout / "never-made"):
        with pytest.raises(full.Refused, match="has to be a new one"):
            full.full_run(checkout, folder)
    assert not (full.ROOT / "never-made").exists()


# ── the lane document ────────────────────────────────────────────────────────


def test_the_lane_document_holds_one_report_of_a_refusal() -> None:
    """That it is the report of a run is checked by ``compare``, which needs the folder."""
    text = LANE.read_text(encoding="utf-8")
    assert text.count(full.BEGIN) == text.count(full.END) == 1
    report = text.partition(full.BEGIN)[2].partition(full.END)[0]
    assert full.MADE_UP in report
    assert [row[0] for row in _rows(report, "The profiles")] == list(RULES)
    assert _rows(report, "The gate")[0] == ["birth_passable", "false"]
    assert f". {service.SYNTHETIC}\n" in report
