"""One full run of the compiler's SYNTHETIC order service, from its compilation to receipt @6.

    uv run python tests/full_service_run.py run --compiler <checkout> --out <new folder>
    uv run python tests/full_service_run.py compare --out <folder> --document <lane document>

This is step 8 of section 5.3 of SERVICE-CONFORMANCE-SPEC.md. ``run`` takes two checkouts, the
compiler's and the one this file is in, and does everything from there: it builds the service with
the compiler, locks it, closes it, installs, starts and asks it, runs its cases, judges both service
profiles, seals receipt @6 and verifies it again. Then it does all of it once more and compares.
The folder gets ``first/`` and ``second/``, each with the closure, the evidence and the receipt, and
``report.md``, whose every status is read from the first receipt. ``compare`` verifies that receipt,
writes the report from it again, and says whether a document holds exactly that text.

The expected end is a REFUSAL. A service that somebody made up is never birth-passable, and a run
whose gate opens ends with an error.

Nothing is written into either repository. Both must be at a commit without changes, because the
report names commits. The compiler runs from a clone of that commit in an environment of its own.
It needs ``uv``, and a package index for what the compiler's lock and the service's lock name.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import difflib
import hashlib
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final, cast

sys.dont_write_bytecode = True  # neither repository gets a file, and no process started here either

ROOT: Final = Path(__file__).resolve().parents[1]
CORE: Final = "l9.fixture-profile/standalone-service-core@1"
RUNTIME: Final = "l9.fixture-profile/standalone-service-runtime@1"
PROFILE_FILES: Final = ("standalone-service-core-1", "standalone-service-runtime-1")
# Newer distributions do not count, so that a repetition locks the same ones.
LOCKED_BEFORE: Final = "2027-01-01T00:00:00Z"
CATALOG: Final = "l9_conformance/catalog"
PRICING: Final = "example-pricing"  # the distribution the service consumes
SESSION: Final = "open sesame"  # the word the synthetic service's own cases sign in with
VALID: Final = ("order.costs_the_quoted_price", "ask")
BEGIN: Final = "<!-- full-service-run:begin -->"
END: Final = "<!-- full-service-run:end -->"
MADE_UP: Final = (
    "**SYNTHETIC.** The service is a made-up one. Nothing here says anything about a product."
)

Doc = dict[str, Any]


class Refused(Exception):
    """The run cannot be done as described, so it is not done."""


def told(*command: str | Path, cwd: Path, env: Mapping[str, str] | None = None) -> str:
    """What the command prints. One that fails ends the run with its own words."""
    done = subprocess.run(
        [str(c) for c in command],
        cwd=cwd,
        env={**(os.environ if env is None else env), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        said = f"{done.stdout}{done.stderr}"[-4000:]
        raise Refused(f"{Path(str(command[0])).name} {command[1]} ended {done.returncode}:\n{said}")
    return done.stdout


def put(path: Path, document: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


# ── the two checkouts ────────────────────────────────────────────────────────


def commit_of(checkout: Path, code: Sequence[str]) -> str:
    """The commit of a checkout that holds nothing else: no changed file, and no file beside the
    commit where code is imported from."""
    changed = told("git", "status", "--porcelain", "--untracked-files=no", cwd=checkout)
    every = ("git", "status", "--porcelain", "--untracked-files=all", "--")
    beside = told(*every, *code, cwd=checkout)
    if found := (changed + beside).strip():
        raise Refused(f"{checkout.name} is not at a commit without changes:\n{found}")
    return told("git", "rev-parse", "HEAD", cwd=checkout).strip()


def held_by(checkout: Path) -> str:
    """Every file git sees beside the commit, ignored ones too, to compare before and after. The
    environment of this interpreter is none of them: Python keeps compiled modules there."""
    every = ("git", "status", "--porcelain", "--ignored", "--untracked-files=all", "--", ".")
    own = Path(sys.prefix)
    inside = own.is_relative_to(checkout)
    left_out = [f":(exclude){own.relative_to(checkout).as_posix()}"] if inside else []
    return told(*every, *left_out, cwd=checkout)


# ── the compiler's half, in the compiler's own environment ───────────────────


def compiler_environment(compiler: Path, commit: str, work: Path) -> tuple[Path, Path]:
    """(a clone of the compiler at *commit*, the interpreter of its locked environment)."""
    clone, environment = work / "compiler", work / "compiler-environment"
    told("git", "clone", "--quiet", "--shared", "--no-checkout", compiler, clone, cwd=work)
    told("git", "checkout", "--quiet", "--detach", commit, cwd=clone)
    told("uv", "venv", "--quiet", "--python", sys.executable, environment, cwd=work)
    python = environment / "bin" / "python"
    wanted = work / "compiler-requirements.txt"
    told(
        *("uv", "export", "--quiet", "--frozen", "--no-emit-project", "--extra", "dev"),
        *("--output-file", wanted),
        cwd=clone,
    )
    # --no-config: the compiler's own settings take pytest out, which its CI file names instead
    install = ("uv", "pip", "install", "--quiet", "--no-config", "--python", python)
    told(*install, "--only-binary", ":all:", "--require-hashes", "-r", wanted, cwd=work)
    tools = (clone / "requirements-ci.txt").read_text(encoding="utf-8").splitlines()
    (pytest_,) = [line for line in tools if line.startswith("pytest==")]
    told(*install, "--only-binary", ":all:", pytest_, cwd=work)
    told(*install, "--no-deps", clone, cwd=work)
    return clone, python


def compiled(clone: Path, python: Path, revision: str, registry: Path, at: Path) -> Doc:
    """Compile the service into *at* in a process of the compiler's environment."""
    at.mkdir(parents=True)
    given = (clone, ROOT, revision, registry, at)
    told(python, Path(__file__).resolve(), "compile", *given, cwd=clone)
    return json.loads((at / "compiled.json").read_text(encoding="utf-8"))


def compile_service(clone: Path, owner: Path, revision: str, registry: Path, at: Path) -> None:
    """Runs in the compiler's environment. Everything it builds with is the compiler's: the
    synthetic service and the store of the authority are modules of its tests."""
    sys.path.insert(0, str(clone / "tests"))
    main = importlib.import_module("l9_semantic_compiler.cli").main
    shs = importlib.import_module("synthetic_http_service")
    sdp = importlib.import_module("synthetic_dependency_product")
    test_product = importlib.import_module("test_product")
    closes = importlib.import_module("test_service_closure")

    def does(*arguments: str | Path) -> None:
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = main([str(a) for a in arguments])
        if code != 0:
            raise Refused(f"{arguments[0]} ended {code}:\n{printed.getvalue()[-4000:]}")

    store = test_product._canonical_authority_store(at / "authority")
    authority = str(test_product._CANONICAL_AUTHORITY_REVISION)
    pricing = closes._provider(store, at)

    def binds(topology: Doc) -> None:
        topology["conformance"]["profile_refs"] = [CORE, RUNTIME]

    # write_service locks the product without an owner of profiles. This lock names one.
    root = shs.write_conforming_service(at / "service", store, edit_topology=binds)
    does(
        "product-lock",
        *("--topology", root / "product-topology.yaml"),
        *("--repository-spec", root / "repository-spec.yaml"),
        *("--workflow-spec", root / "workflow-spec.yaml"),
        *("--authority-root", store, "--authority-revision", authority),
        *("--conformance-root", owner, "--conformance-revision", revision),
        *("--output", root / "semantics.lock.yaml"),
    )
    shutil.copyfile(locked(store, root, pricing, registry, at, does), root / "uv.lock")
    commit = sdp.commit(root)
    does(
        "birth-closure",
        *("--source-root", root, "--output-dir", at / "born"),
        *("--authority-root", store, "--consumed-package", pricing),
        *("--source-revision", f"example/order-service@{commit}"),
    )
    lock = importlib.import_module("yaml").safe_load((root / "semantics.lock.yaml").read_text())
    put(
        at / "compiled.json",
        {
            "compiler": importlib.import_module("importlib.metadata").version(
                "l9-semantic-compiler"
            ),
            "authority_revision": authority,
            "source_revision": commit,
            "profiles": lock["resolved_product_closure"]["conformance_profiles"],
        },
    )


def published(pricing: Path, registry: Path, at: Path) -> str:
    """The consumed package as a wheel in an index of one page; the address of the index.

    Nobody published this package, and a lock holds no hash for a wheel it finds in a folder. The
    service run asks every registry of the lock, so this one stays where it is. Like any registry
    it takes other bytes for a version it holds from nobody."""
    shutil.copytree(pricing, at / "pricing")  # building writes beside the source
    told(
        *("uv", "build", "--quiet", "--wheel", "--no-build-isolation", "--python", sys.executable),
        *("--out-dir", at / "wheel", at / "pricing"),
        cwd=at,
        env={**os.environ, "SOURCE_DATE_EPOCH": "315532800"},  # a wheel holds the time of its files
    )
    (wheel,) = (at / "wheel").glob("*.whl")
    page = registry / PRICING / "index.html"
    held = page.with_name(wheel.name)
    if held.is_file() and held.read_bytes() != wheel.read_bytes():
        raise Refused("the consumed package built twice gives two wheels")
    page.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(wheel, held)
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    link = f'<a href="{wheel.name}#sha256={digest}">{wheel.name}</a>'
    page.write_text(f"<!DOCTYPE html>{link}\n", encoding="utf-8")
    return registry.as_uri()


def locked(
    store: Path, root: Path, pricing: Path, registry: Path, at: Path, does: Callable[..., None]
) -> Path:
    """The lock uv writes for the package's own pyproject.toml, as the product would."""
    does(
        "package-build",
        *("--source-root", root, "--output-dir", at / "unlocked"),
        *("--authority-root", store, "--consumed-package", pricing),
    )
    project = at / "project"
    project.mkdir()
    shutil.copyfile(at / "unlocked/package/pyproject.toml", project / "pyproject.toml")
    told(
        *("uv", "lock", "--quiet", "--no-config", "--python", sys.executable),
        *("--index", published(pricing, registry, at), "--exclude-newer", LOCKED_BEFORE),
        *("--exclude-newer-package", f"{PRICING}=false"),  # the page states no time
        cwd=project,
    )
    return project / "uv.lock"


# ── l9-conformance's half, in this interpreter ───────────────────────────────


def catalog_for(closure: Doc, at: Path) -> Path:
    """A copy of the catalog in which the cases of this service are pinned. The published catalog
    pins none for a service, and the runner refuses one whose cases are not pinned."""
    import yaml

    shutil.copytree(ROOT / CATALOG, at)
    index = at / "INDEX.yaml"
    document = yaml.safe_load(index.read_text(encoding="utf-8"))
    for bound in closure["fixture_case_sets"]:
        document["product_fixture_sets"][bound["profile_ref"]] = [
            {
                "product_ref": closure["product_ref"],
                "ref": bound["fixture_case_ref"],
                "digest": bound["fixture_case_digest"],
            }
        ]
    index.write_text(yaml.safe_dump(document), encoding="utf-8")
    return index


def plan_for(environment: Mapping[str, str], surface: str, valid: tuple[str, str]) -> Doc:
    return {
        "schema": "l9-conformance/service-run-plan@1",
        "synthetic": True,
        "environment": dict(environment),
        "valid_requests": {surface: {"case": valid[0], "call": valid[1]}},
    }


def probed(closure: Path, plan: Path, evidence: Path) -> None:
    """The service run, by its own command."""
    module = ("-m", "l9_conformance.service.run_probe")
    told(sys.executable, *module, closure, plan, evidence, cwd=ROOT)


def sealed(closure: Path, index: Path, evidence: Path, digest: str) -> Doc:
    """The cases are run, both profiles are judged, and receipt @6 is sealed."""
    from l9_conformance.qualifiers.runtime_evidence import EvidenceInput
    from l9_conformance.runner import ClosureRunRequest, ServiceEvidence, run_closure

    return run_closure(
        ClosureRunRequest(
            closure,
            closure.parent,
            catalog_index=index,
            service_evidence=ServiceEvidence(service_run=EvidenceInput(evidence, digest)),
            reproduction="python tests/full_service_run.py run --compiler <checkout> --out <new>",
        )
    )


def gate_of(receipt: Doc) -> Doc:
    return receipt["observation_or_outcome"]["birth_gate"]


def judged(at: Path, plan: Doc, work: Path) -> None:
    """From ``at/closure`` to ``at/service-run.json`` and ``at/receipt.json``, verified again."""
    from l9_conformance.digests import sha256_file

    closure, evidence = at / "closure/closure.json", at / "service-run.json"
    work.mkdir(parents=True)
    index = catalog_for(json.loads(closure.read_text(encoding="utf-8")), work / "catalog")
    probed(closure, put(work / "plan.json", plan), evidence)
    put(at / "receipt.json", sealed(closure, index, evidence, sha256_file(evidence)))
    verified(at)


NOT_PINNED: Final = "the published catalog pins no cases of "


def verified(at: Path) -> Doc:
    """The receipt as the file holds it: alone, then with its closure. It has to be a refusal."""
    from l9_conformance.receipt import SCHEMA_ID_V6, verify_receipt
    from l9_conformance.service_receipt.receipt import SYNTHETIC, verify_with_closure

    receipt: Doc = json.loads((at / "receipt.json").read_text(encoding="utf-8"))
    verify_receipt(receipt)
    verify_with_closure(receipt, at / "closure/closure.json")
    gate = gate_of(receipt)
    if receipt["schema"] != SCHEMA_ID_V6 or gate["birth_passable"]:
        raise Refused("the gate opened for a made-up service, or the receipt is no receipt @6")
    if SYNTHETIC not in gate["reasons"]:
        raise Refused("the gate does not name that the service is synthetic")
    if not any(reason.startswith(NOT_PINNED) for reason in gate["reasons"]):
        raise Refused("the gate does not name that the published catalog pins no such cases")
    return receipt


# ── taking out the mark ──────────────────────────────────────────────────────


def without_the_mark(at: Path, work: Path) -> list[Doc]:
    """Every way to take "synthetic" out, and what became of it. One that is let through ends the
    run with an error."""
    from l9_conformance.digests import sha256_file
    from l9_conformance.receipt import ReceiptInvalid, finalize, verify_receipt
    from l9_conformance.runner import RunnerRefusal
    from l9_conformance.service_receipt.receipt import SYNTHETIC

    closure, index = at / "closure/closure.json", work / "catalog/INDEX.yaml"
    evidence, receipt = at / "service-run.json", verified(at)
    plan: Doc = json.loads((work / "plan.json").read_text(encoding="utf-8"))
    said: Doc = json.loads(evidence.read_text(encoding="utf-8"))
    denied = put(work / "denied.json", {**said, "synthetic": False})

    def unmarked_plan() -> None:
        del plan["synthetic"]
        probed(closure, put(work / "unmarked.json", plan), work / "never-written.json")

    def another_document() -> None:
        sealed(closure, index, denied, sha256_file(evidence))

    def changed(change: Callable[[Doc], None]) -> Callable[[], None]:
        def sealed_again() -> None:
            body = copy.deepcopy(receipt)
            del body["receipt_identity"], body["receipt_digest"]
            change(body)
            finalize(body)

        return sealed_again

    def outcome(body: Doc) -> None:
        body["observation_or_outcome"]["synthetic"]["service_run"] = False
        gate_of(body)["reasons"].remove(SYNTHETIC)

    def reason(body: Doc) -> None:
        gate_of(body)["reasons"].remove(SYNTHETIC)

    def text(body: Doc) -> None:
        held = body["governing_coordinates"]["evidence"]["service_run"]
        held["text"] = denied.read_text(encoding="utf-8")

    attempts = {
        "the plan of the service run without the mark": unmarked_plan,
        "evidence that denies it, under the digest of the true one": another_document,
        "the reason taken out of the gate, and every digest made again": changed(reason),
        "the mark denied in the outcome and the gate, and every digest made again": changed(
            outcome
        ),
        "the mark denied in the embedded evidence, under its old digest": changed(text),
    }
    found: list[Doc] = []
    for what, attempt in attempts.items():
        try:
            attempt()
        except (Refused, RunnerRefusal, ReceiptInvalid) as exc:
            found.append({"attempt": what, "end": "refused", "because": last_line(exc)})
        else:
            raise Refused(f"let through: {what}")
    other = sealed(closure, index, denied, sha256_file(denied))
    verify_receipt(other)
    if gate_of(other)["birth_passable"]:
        raise Refused("the gate opened for evidence that denies the mark")
    found.append(
        {
            "attempt": "a whole new receipt over evidence that denies it and is bound as it is",
            "end": "sealed, and its gate refuses",
            "because": f"{len(gate_of(other)['reasons'])} other reasons are left",
        }
    )
    return found


def last_line(exc: Exception) -> str:
    return str(exc).strip().splitlines()[-1]


# ── the repetition ───────────────────────────────────────────────────────────

CLOCK: Final = "how long an answer took, or whether the start was seen before it was ready"
RESTS: Final = "follows from the evidence document"
# Where two runs of the same commits may differ, and why. Anything else ends the run.
DIFFERS: Final[Mapping[str, tuple[tuple[str, str], ...]]] = {
    "service-run.json": (
        (r"observation\.((health|ready)\.milliseconds|start\.unready_seen)", CLOCK),
    ),
    "receipt.json": (
        (r"emitted_at", "when the receipt was sealed"),
        (
            r"verification_basis\.case_records\[\]\.junit_digest",
            "pytest writes how long a case took",
        ),
        (
            r"observation_or_outcome\.obligations\[\]\.cases\[\]\.record_digest",
            "covers what pytest wrote",
        ),
        (r"governing_coordinates\.evidence\.service_run\.(digest|text)", RESTS),
        (r"observation_or_outcome\.qualifications\[\]\.evidence\.input\.(bound_)?digest", RESTS),
        (r"observation_or_outcome\.qualifications\[\]\.evidence_digest", RESTS),
        (r"receipt_(digest|identity)", "covers all of the above"),
    ),
}


def leaves(document: Any, at: str = "") -> dict[str, Any]:
    """Every value by its place. A mapping and a list have an entry too, so an empty one counts."""
    found: dict[str, Any] = {at: type(document).__name__}
    if isinstance(document, dict):
        for key, value in cast(Doc, document).items():
            found |= leaves(value, f"{at}.{key}" if at else key)
    elif isinstance(document, list):
        for i, value in enumerate(cast(list[Any], document)):
            found |= leaves(value, f"{at}[{i}]")
    else:
        found[at] = document
    return found


def differences(name: str, first: Any, second: Any) -> list[tuple[str, str]]:
    """(place, why) for each place where two documents of this name differ."""
    a, b = leaves(first), leaves(second)
    places = {
        re.sub(r"\[\d+\]", "[]", k) for k in a.keys() | b.keys() if a.get(k, ...) != b.get(k, ...)
    }
    found: list[tuple[str, str]] = []
    for place in sorted(places):
        why = [reason for pattern, reason in DIFFERS[name] if re.fullmatch(pattern, place)]
        if not why:
            raise Refused(f"two runs of the same commits differ in {name} at {place}")
        found.append((place, why[0]))
    return found


def files_of(root: Path) -> dict[str, str]:
    from l9_conformance.digests import sha256_file

    found = sorted(p for p in root.rglob("*") if p.is_file())
    return {p.relative_to(root).as_posix(): sha256_file(p) for p in found}


# ── the report ───────────────────────────────────────────────────────────────


def table(*rows: Sequence[Any]) -> list[str]:
    cells = [[str(c).replace("|", "\\|").replace("\n", " ") for c in row] for row in rows]
    lines = ["| " + " | ".join(row) + " |" for row in cells]
    return [lines[0], "| " + " | ".join("---" for _ in cells[0]) + " |", *lines[1:], ""]


def rule_names() -> dict[str, str]:
    """law -> C1 or R1 to R5, from the two profiles."""
    import yaml

    found: dict[str, str] = {}
    for name in PROFILE_FILES:
        path = ROOT / CATALOG / f"fixture-profile-{name}.yaml"
        for obligation in yaml.safe_load(path.read_text(encoding="utf-8"))["obligations"]:
            found[obligation["law_ref"]] = obligation.get("rule", "C1")
    return found


def report(out: Path) -> str:
    """The report of a folder. No status stands in this file: each is read from the receipt, which
    is verified first."""
    from l9_conformance.digests import sha256_file

    receipt = verified(out / "first")
    run: Doc = json.loads((out / "run.json").read_text(encoding="utf-8"))
    outcome, coordinates = receipt["observation_or_outcome"], receipt["governing_coordinates"]
    service: Doc = json.loads((out / "first/service-run.json").read_text(encoding="utf-8"))
    subject, gate, made = service["subject"], gate_of(receipt), run["compiled"]
    names = rule_names()
    laws = sorted(outcome["qualifications"], key=lambda q: names[q["law_ref"]])
    cases = [c for o in outcome["obligations"] for c in o["cases"]]
    criteria = {q["qualifier"]["criteria_ref"]: q["qualifier"]["criteria_digest"] for q in laws}
    marks = ", ".join(f"`{k}`: {v}" for k, v in sorted(outcome["synthetic"].items()))
    lines = [BEGIN, MADE_UP, "", "**What ran**", ""]
    lines += table(
        ("", ""),
        ("l9-conformance", f"`{run['conformance_commit']}`"),
        ("l9-semantic-compiler-engine", f"`{run['compiler_commit']}` ({made['compiler']})"),
        ("Foundation", f"`{made['authority_revision']}`"),
        ("Python, uv", f"{service['toolchain']['python']}, {service['toolchain']['uv']}"),
        *(
            (
                f"`{p['semantic_ref']}`",
                f"{p['authority_status']}, `{p['digest']}`, read at `{p['owner_revision']}`",
            )
            for p in made["profiles"]
        ),
    )
    lines += ["**Digests**", ""]
    lines += table(
        ("", ""),
        ("`closure/closure.json`", f"`{sha256_file(out / 'first/closure/closure.json')}`"),
        ("the package manifest", f"`{subject['package_manifest_digest']}`"),
        ("the subject manifest", f"`{subject['subject_manifest_digest']}`"),
        ("the lock", f"`{subject['lock_digest']}`"),
        (
            "the evidence, `service-run.json`",
            f"`{coordinates['evidence']['service_run']['digest']}`",
        ),
        ("receipt `@6`, `receipt_digest`", f"`{receipt['receipt_digest']}`"),
        *((f"`{ref}`", f"`{digest}`") for ref, digest in sorted(criteria.items())),
    )
    lines += ["The receipt was verified from its body alone, and then with its closure.", ""]
    lines += ["**The profiles**", ""]
    lines += table(
        ("Rule", "Law", "Status", "Detail"),
        *((names[q["law_ref"]], f"`{q['law_ref']}`", q["status"], q["detail"]) for q in laws),
    )
    lines += ["**The ports**", ""]
    lines += table(
        (
            "Port",
            "Behind it",
            "Proof it needs",
            "Status of the proof",
            "Status of the port",
            "Reasons",
        ),
        *(
            (
                f"`{port['port_ref']}`",
                port["behind"]["kind"],
                proof["kind"],
                proof["status"],
                port["status"],
                "; ".join(proof["reasons"]),
            )
            for port in outcome["ports"]
            for proof in port["proofs"]
        ),
    )
    lines += ["**The cases**", ""]
    lines += table(("Case", "Verdict"), *((f"`{c['case_id']}`", c["verdict"]) for c in cases))
    lines += ["**The gate**", ""]
    lines += table(
        ("", ""),
        ("`birth_passable`", str(gate["birth_passable"]).lower()),
        ("rule", f"`{gate['rule']['name']}`, `{gate['rule']['digest']}`"),
        ("overall verdict", outcome["overall_verdict"]),
        ("evidence grade", receipt["evidence_grade"]),
        ("synthetic", marks),
    )
    lines += [f"{n}. {reason}" for n, reason in enumerate(gate["reasons"], 1)]
    lines += ["", "**Taking out the mark**", ""]
    lines += table(
        ("Attempt", "End", "Because"),
        *((m["attempt"], m["end"], m["because"]) for m in run["without_the_mark"]),
    )
    return "\n".join([*lines, *repeated(out), END]) + "\n"


def repeated(out: Path) -> list[str]:
    from l9_conformance.digests import sha256_file

    verified(out / "second")
    first, second = (files_of(out / n / "closure") for n in ("first", "second"))
    if first != second:
        raise Refused("two runs of the same commits gave two closures")
    lines = ["**The repetition**", "", f"Equal in both: all {len(first)} files of the closure."]
    rows: list[tuple[str, str, str]] = []
    for name in DIFFERS:
        a, b = (out / n / name for n in ("first", "second"))
        found = differences(name, json.loads(a.read_text()), json.loads(b.read_text()))
        rows += [(f"`{name}`", f"`{place}`", why) for place, why in found]
        if sha256_file(a) == sha256_file(b):
            lines.append(f"Equal in both: `{name}`.")
    lines += [
        "Equal in both: every other value of every document, so each status and each reason.",
        "",
    ]
    return lines + table(("Differs in", "At", "Why"), *rows)


def compare(out: Path, document: Path) -> list[str]:
    """What is wrong with the report in a document: nothing, when it is the one of the folder."""
    wanted, text = report(out), document.read_text(encoding="utf-8")
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        return ["the document does not hold exactly one report"]
    held = BEGIN + text.partition(BEGIN)[2].partition(END)[0] + END + "\n"
    lines = difflib.unified_diff(
        wanted.splitlines(), held.splitlines(), "folder", "document", "", "", 0
    )
    return [line for line in lines if line.strip()]


# ── the whole run ────────────────────────────────────────────────────────────


def full_run(compiler: Path, out: Path) -> Path:
    import l9_conformance

    if not Path(l9_conformance.__file__).resolve().is_relative_to(ROOT):
        raise Refused("this interpreter has the l9_conformance of another checkout")
    compiler, out = compiler.resolve(), out.resolve()
    if out.exists() or out.is_relative_to(ROOT) or out.is_relative_to(compiler):
        raise Refused("the folder has to be a new one, outside of both repositories")
    commit = commit_of(compiler, ("src", "tests"))
    here = commit_of(ROOT, ("l9_conformance", "tests"))
    before = held_by(compiler), held_by(ROOT)
    work = out / "work"
    work.mkdir(parents=True)
    clone, python = compiler_environment(compiler, commit, work)
    # The commit that last changed the catalog, so that the closure keeps its digest as long as the
    # profiles keep their bytes.
    owner = told("git", "log", "-1", "--format=%H", "--", CATALOG, cwd=ROOT).strip()
    made: list[Doc] = []
    for name in ("first", "second"):
        built = work / name / "compile"
        made.append(compiled(clone, python, owner, out / "registry", built))
        shutil.copytree(built / "born/conformance", out / name / "closure")
        plan = plan_for({"EXAMPLE_SESSION": SESSION}, "order", VALID)
        judged(out / name, plan, work / name / "judge")
    if made[0] != made[1]:
        raise Refused("the compiler says two things about two equal compilations")
    put(
        out / "run.json",
        {
            "compiler_commit": commit,
            "conformance_commit": here,
            "compiled": made[0],
            "without_the_mark": without_the_mark(out / "first", work / "first/judge"),
        },
    )
    (out / "report.md").write_text(report(out), encoding="utf-8")
    if (held_by(compiler), held_by(ROOT)) != before:
        raise Refused("the run left a file in one of the repositories")
    return out / "report.md"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="everything, into a new folder")
    run.add_argument("--compiler", type=Path, required=True, help="a checkout of the compiler")
    run.add_argument("--out", type=Path, required=True, help="a new folder outside of both")
    check = commands.add_parser("compare", help="the report in a document with a folder")
    check.add_argument("--out", type=Path, required=True)
    check.add_argument("--document", type=Path, required=True)
    given = parser.parse_args(argv)
    try:
        if given.command == "run":
            path = full_run(given.compiler, given.out)
            print(path.read_text(encoding="utf-8"))
            return 0
        wrong = compare(given.out.resolve(), given.document)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print("\n".join(wrong) or "the document holds the report of this folder")
    return 1 if wrong else 0


if __name__ == "__main__" and sys.argv[1:2] == ["compile"]:
    _clone, _owner, _revision, _registry, _at = sys.argv[2:]
    compile_service(Path(_clone), Path(_owner), _revision, Path(_registry), Path(_at))
    raise SystemExit(0)
if __name__ == "__main__":
    raise SystemExit(main())
