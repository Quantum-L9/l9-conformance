# l9-conformance

Executable conformance owner for published fixture profiles.

This repository admits and publishes conformance profiles. It does not own global constitutional law, and it does not admit memory releases. `Quantum-L9/.github` records the reachable profile coordinate so consumers can resolve it. The profile body stays here.

## Admitted profile

| Identity | Class | Scope | Digest |
|---|---|---|---|
| `l9.fixture-profile/core@1` | `core` | `l9.dependency-archetype/semantic-subsystem@1` | `sha256:3d2cb01a2b872215a3e2298b4e3b3d7ae99ecf867d6486f5730a3f98aba2bb2f` |

The profile is published and resolvable. Its membership is the normative fixture `l9.fixture/semantic-subsystem-requires-core@1`, which witnesses the conformance class `core` already required by that archetype in `semantics/dependency_archetypes.yaml` blob `b0e4125d80c30dae38e0d6b8a36b2d394f6aa79a`. The fixture does not create a requirement and does not describe `l9-graphiti-memory` behavior.

Check the witness:

```bash
python3 scripts/check_core_profile.py
```

## Candidate node-class profiles (not admitted)

Archetype `l9.node-archetype/authoritative-state@1` requires conformance classes `core`, `capability`, `runtime` and `adapter` (`semantics/node_archetypes.yaml`, Quantum-L9/.github `dcd9d009`, blob `c1d0b422`). One profile per class, each versioned independently:

| Identity | Class | Status |
|---|---|---|
| `l9.fixture-profile/authoritative-state-core@1` | `core` | candidate |
| `l9.fixture-profile/authoritative-state-capability@1` | `capability` | candidate |
| `l9.fixture-profile/authoritative-state-runtime@1` | `runtime` | candidate |
| `l9.fixture-profile/authoritative-state-adapter@1` | `adapter` | candidate |

Each profile's membership is one normative fixture witnessing that the archetype requires the class. Each profile's `obligations` are the State laws (by `law_ref`, from the State fixture IR `law_index`, source pinned in `obligation_source`) that the class imposes, assigned by the single rule in `l9_conformance/catalog/INDEX.yaml` `authoritative_state_classification` (l9-conformance owns profile resolution). A law whose own statement does not decide one class is carried by no profile and listed as `law_class_assignment` in every profile. Assignment of the archetype's own requirements to classes and the product-declared per-class fixture sets remain `unresolved` entries. Digests are in `l9_conformance/catalog/INDEX.yaml` and `SHA256SUMS`.

```bash
python3 scripts/check_catalog.py                       # integrity
python3 scripts/check_catalog.py --law-root <.github>  # plus trace to pinned law
```

## Dependency core profile

`l9.fixture-profile/core@2` is the successor for the same scope as `core@1` (issue #13, [ADR-002](docs/adr/ADR-002-dependency-subject-and-in-process-suite-binding.md)). `.github` v3.67.1 admits it; its file still says `candidate`, because the ledger pins its bytes. It carries two obligations that cite `semantics/product_kinds.yaml` (`implicit_gate_registration`, `installable_artifact`), neither provable by fixture replay, both open in every receipt and qualified by the static-inspection and installation qualifiers ([ADR-003](docs/adr/ADR-003-compiled-and-composed-subjects.md)). Product fixture sets are pinned in `catalog/INDEX.yaml`, not in the profile. `core@1` is unchanged.

## Service profiles (candidates, not admitted)

Archetype `l9.service-archetype/standalone-service@1` requires the classes `core` and `runtime` ([ADR-005](docs/adr/ADR-005-service-core-profile.md)).

| Profile | Class | Status |
|---|---|---|
| `l9.fixture-profile/standalone-service-core@1` | `core` | candidate |
| `l9.fixture-profile/standalone-service-runtime@1` | `runtime` | candidate |

The first carries one obligation, qualified by static inspection. The second carries five, qualified from the evidence of a service run (`python -m l9_conformance.service.run_probe`). In receipt `@4` the five stay `unqualified` and the birth gate of a service stays closed.

A receipt `@6` that takes this evidence is proposed and **not in effect** ([ADR-008](docs/adr/ADR-008-receipt-6-and-the-birth-gate-of-a-service.md)). No command offers it. Its gate also asks that `catalog/INDEX.yaml` of this package pins the cases of the product; none is pinned for a service.

## Conformance runner and receipts

`scripts/run_conformance.py` verifies every bound digest (conformance IR, fixture IR, catalog profiles, rendered suite, node artifact), runs each case in a fresh temporary directory and process, and emits an `l9-conformance/conformance-receipt@1` receipt (`l9_conformance/schemas/conformance-receipt-1.schema.json`). A receipt is evidence only: it is not admission and grants no authority.

### Installing

`l9_conformance` is the only package. The profile catalog (`l9_conformance/catalog/`) and the receipt schema (`l9_conformance/schemas/`) ship inside it as package data and are resolved from the package's own directory, so a checkout and an installed wheel read the same bytes; a missing resource raises `l9_conformance.PackagedResourceMissing` naming it. Receipts keep the logical labels `l9_conformance/<module>.py` and `schemas/conformance-receipt-1.schema.json` in `producer_identity.code_digest`.

```bash
pip install git+https://github.com/Quantum-L9/l9-conformance@<revision>
cd <work dir>                     # holds closure/closure.json and product/
l9-conformance-run [--timeout SECONDS]   # writes ./receipt.json; exit 0 pass, 1 non-pass, 2 refused
```

`l9-conformance-run` is `scripts/run_conformance.py` with the current working directory as the work directory; like the script it takes no path arguments.

### Compiler closures (`l9.conformance-closure/v1`)

Since 0.2.0 the runner consumes the conformance closure `l9-semantic-compiler birth-closure` (0.16.0+) writes. The script takes no path arguments: inputs and output live under the fixed, git-ignored work directory `work/` at the repository root.

```bash
# copy (or link) the compiler's <out>/conformance/ to work/closure, and the product checkout to work/product
cp -r <out>/conformance work/closure
cp -r <product checkout> work/product
python3 scripts/run_conformance.py [--timeout SECONDS]   # writes work/receipt.json
```

A receipt from an earlier run is removed first, so a refusal (exit 2) leaves none. Other input forms (synthetic IR, a v1 IR with a suite binding) are the Python API (`l9_conformance.runner.RunRequest`) and `scripts/rehearse.py`. Every case the IR plans must be a case of the suite's own case table before anything executes.

Every binding comes from the closure and is verified before anything executes, failing closed on any mismatch or unknown schema/status: the closure fields and contained paths; the conformance IR raw digest and its coordinates (product, fixture IR and closure digests, authority revision, profile refs); the fixture IR semantic digest, subject and `law_index`; the `pytest/v2` suite file set byte-exact and its case table; the node artifact (manifest semantic digest, compilation receipt, exact file set including `birth.artifacts[]`). The product root supplies only the conformance driver harness, bound per ruling D5 (every file under the declared harness root, recorded in `governing_coordinates.harness`); the driver module must hold exactly the closure's `driver_factory.digest`. Cases then run exactly as for a v1 IR (one fresh directory and process per case, verdict from the suite's outcome record cross-checked with JUnit). The receipt records the closure in `governing_coordinates.conformance_closure`. Closures over the v3.40.0 candidate schemas are `candidate_not_admitted`, so the grade is at most `candidate_authority_rehearsal`.

### Dependency closures (`l9.conformance-closure/v2`)

A product consumed by local composition has no node artifact, no Gate action and no driver. Its closure is the successor `l9.conformance-closure/v2` ([ADR-002](docs/adr/ADR-002-dependency-subject-and-in-process-suite-binding.md) fixes the exact contract): a `subject` of kind `dependency` bound by `l9-conformance/source-subject-manifest@0`, and the suite binding `local-call/v2`, whose bound suite is one case table. The runner's own executor calls each bound `module:callable` in-process with one mapping argument, in a fresh directory and process per case. The work directory needs only `closure/`; no `product/` is read.

- Refused before anything executes: node artifact or driver fields, a node manifest, a Gate action in the fixture IR, a field outside the closed case shape, a surface outside the subject's packages, `--qualify`.
- A raised exception, a result that is not plain JSON data, an unmet setup precondition or an absent relational path is `error`. An unresolved case is never called. Only a case whose every step ran and every assertion holds is `pass`.
- The receipt is `l9-conformance/conformance-receipt@3`: `exact_subject_ref.subject`, the executor's bytes (`suite_executor`) and what each bound profile requires (`profile_coverage`). Bound source on the import path is not evidence that a built artifact installs.

### Compiled and composed subjects (`l9.conformance-closure/v3`)

[ADR-003](docs/adr/ADR-003-compiled-and-composed-subjects.md) fixes the contract. A v3 closure also binds the compiled package, its archetype and every package it consumes. The runner refuses anything but the exact packages the subject was compiled against, and records which files each case really imported. The receipt is `l9-conformance/conformance-receipt@4`.

```bash
# in the work directory, with closure/ in place; needs pip and setuptools
python -m l9_conformance.composed.install_probe closure/closure.json runtime-evidence.json   # prints its digest
mkdir consumed-receipts && cp <each consumed package's receipt>.json consumed-receipts/      # composed subjects
l9-conformance-run --qualify --runtime-evidence-digest <printed digest>
```

- `authority_status: admitted` is accepted only for a release in `l9_conformance/foundation/foundation-releases.yaml`, which `scripts/pin_foundation_release.py` derives from a Quantum-L9/.github checkout and re-checks.
- A `local-witness/v1` suite runs the product's own witnesses against its reference ports. Every port stays `unresolved` in the receipt: no provider runs here.

### A subject with its own packages

The cases run under the runner's interpreter unless `--case-python <absolute path>` names another one. That environment holds `pytest` and the packages the subject needs, so they never enter the runner's own. It is refused when `pytest` is missing there, and for a website, which runs no case. The receipt's `reproduction` names the interpreter; it does not state what was installed there, so whoever builds the environment records its lock.

### Websites (`l9.conformance-closure/v4`)

[ADR-004](docs/adr/ADR-004-website-subjects.md) fixes the contract. A website has no case to call, so its closure binds the compiled package and profiles and no suite. Its source is inspected, and two builds of its recorded files are observed outside the run and judged inside it. The receipt is `l9-conformance/conformance-receipt@5`; every obligation stays `unresolved` and carries its qualification.

```bash
# needs node and npm; the probe runs the site's own build
python scripts/build_site_closure.py <compiled package> closure \
  --archetype-ref l9.website-archetype/static-client-site@1 --source-revision <repo>@<revision>
python -m l9_conformance.site.build_probe closure/closure.json <package-lock.json> runtime-evidence.json   # prints its digest
l9-conformance-run --qualify --runtime-evidence-digest <printed digest>
```

- `l9.fixture-profile/core@3` is the website core profile. `.github` v3.67.0 admits it together with `l9.binding/astro-static-website@2`. A website receipt can be `canonical` only for a package compiled at a recorded release that admits both; one built through the pending-admission gate stays a rehearsal.
- Only the site that is built is judged. A deployed origin and visual, accessibility, performance or content quality are not.

### Profile coverage

Resolving a profile proves only that its bytes are the catalog's. On every run, each obligation a bound profile carries must be governed by a conformance IR obligation of the same verification class; otherwise the run refuses. For a dependency closure a profile that pins `product_fixture_sets` must pin exactly the set the closure declares, and a run whose bound profiles declare no obligation (none bound, or only `core@1`) is recorded but is not birth-passable.

### Birth gate (`observation_or_outcome.birth_gate`)

Every receipt carries a birth-gate classification (CTO ruling, campaign L9-NODE-PIPELINE-01), derived from the recorded obligations alone and re-derived by `verify_receipt`:

- `birth_passable` is true iff no obligation is `fail` or `error`, and every `unresolved` obligation is governed only by laws whose declared `verification_class` in the product's fixture IR `law_index` is `static_inspection` or `external_runtime_evidence` (recorded per obligation in `governing_laws`).
- Those obligations stay `unresolved` (never rewritten to `pass`) and are listed in `open_evidence_obligations`.
- An unresolved `fixture_replay` obligation, or an unresolved obligation whose law is not in the law index (`verification_class: null`, or no `governing_laws`), is not passable. `reasons` names every blocker.
- An obligation's verification class must equal its law's; an IR that relabels one refuses.

`overall_verdict` and the exit code (0 only on `pass`) are unchanged. The birth gate is evidence classification only: it is not admission and grants no authority.

### Qualification of open evidence obligations (`observation_or_outcome.qualifications`)

Fixture replay can never prove a `static_inspection` or `external_runtime_evidence` law, so its obligation stays `unresolved`. A run with `--qualify` (`l9-conformance-run --qualify`, or `qualify=True` on `RunRequest` / `ClosureRunRequest`) also runs the independent qualifiers in `l9_conformance/qualifiers/` and records their evidence in a `l9-conformance/conformance-receipt@2` receipt (`l9_conformance/schemas/conformance-receipt-2.schema.json`: @1 plus the qualification fields). A run without `--qualify` emits the unchanged @1 receipt. Qualifiers run after every input is verified and before any peer code executes. They import neither the product nor the semantic compiler.

- **Static inspection** (`l9-conformance/qualifier/static-inspection@1`): reads the bytes of the bound node-artifact files, re-hashes each one, parses Python with `ast` and applies the l9-conformance criteria for the product (`qualifiers/criteria/*.yaml`, pinned by digest). Each criterion binds the exact law statement it inspects. A different statement in the fixture IR is an `error`, never a reinterpretation.
- **External runtime evidence** (`l9-conformance/qualifier/runtime-evidence@1`): judges an externally produced `l9-conformance/runtime-evidence@1` document (schema `l9_conformance/schemas/runtime-evidence-1.schema.json`) against the pinned criteria. The caller binds the document's sha256: `EvidenceInput(path, digest)` on the request, or `<work>/runtime-evidence.json` with `l9-conformance-run --qualify --runtime-evidence-digest sha256:<hex>`. The receipt records the binding in `governing_coordinates.runtime_evidence`. Absent or unbound evidence stays `unqualified` and is never read. Tampered, malformed, insufficient or mismatched evidence (another subject or law statement) is an `error`. An attempt that outlives its ExecutionBudget is `failed`.
- Each record has `status` `qualified`, `failed` (a criterion matched), `error` (unreadable, tampered, unparseable or inapplicable input) or `unqualified` (no criteria or evidence; never defaulted). The status is derived from the record's evidence alone, and `evidence_digest` binds that evidence.
- With qualifications, each open evidence obligation in `birth_gate` carries its `qualification`. A `failed` or `error` qualification is a reason, and `birth_passable` is false.
- `verify_receipt` re-checks every record from the receipt: status, digests, criteria pin, executed rules, scope, that inspected files are exactly the in-scope bound files, and coverage. `verify_qualifications(receipt, artifact_dir=…, fixture_ir_bytes=…, runtime_evidence_path=…)` re-executes the qualifiers over supplied bytes and requires identical records.

A qualification never changes an obligation `verdict` or `overall_verdict`. It is evidence only: not admission, and it grants no authority.

Test data: `testdata/compiled-closures/` is real compiler output (`PROVENANCE.md`; check with `scripts/regen_compiled_closure.py --check`).

### Rehearsal (`scripts/rehearse.py`)

The rehearsal driver takes no path arguments: it reads its plan from the fixed work directory `rehearsal/plan.yaml` (git-ignored) and writes the receipt to `rehearsal/receipt.json`. A plan carrying `out` is refused.

### Qualifying a State revision (`.github/workflows/qualify-state.yml`)

`Qualify L9 State` is the automated form of the hand procedure in `docs/campaigns/CONV-STATE-12-10/STATE-G5-BIND-RUN.md`. It is `workflow_dispatch` only and wraps the existing CLI: it checks out Quantum-L9/l9-state at the given revision and Quantum-L9/.github at the authority revision that State revision locks, installs the compiler State pins (State's `scripts/ci/install_pinned_compiler.sh`), runs `l9-semantic-compiler birth-closure`, lays out the work directory and runs `l9-conformance-run --qualify --timeout 60` from the dispatched ref of this repository. The replay runs on State's in-memory store; no MongoDB is started.

```bash
# closure and static laws only (STATE-BUDGET-002 stays unqualified: no runtime evidence bound)
gh workflow run qualify-state.yml -f state-revision=<40-hex l9-state commit>
# with the runtime evidence of an l9-deploy "Fault Witness" run
gh workflow run qualify-state.yml -f state-revision=<commit> \
  -f fault-witness-run-id=<run id> -f runtime-evidence-digest=sha256:<64 hex>
# a negative run (for example a wrong digest): must be refused or left unqualified
gh workflow run qualify-state.yml -f state-revision=<commit> \
  -f fault-witness-run-id=<run id> -f runtime-evidence-digest=sha256:<64 hex> -f expect=refused-or-error
```

| Input | Meaning |
|---|---|
| `state-revision` | required; the l9-state commit to qualify (40 hex digits) |
| `fault-witness-run-id` | optional; the l9-deploy Fault Witness run whose artifact `fault-witness-<run id>` holds `evidence/runtime-evidence.fault-witness.json`. The file is copied byte for byte to `work/runtime-evidence.json` |
| `runtime-evidence-digest` | `sha256:<64 hex>` of that file; required exactly when a run id is given. The runner binds it; the workflow prints the file's own sha256 and rejects nothing itself |
| `expect` | `qualified` (default) or `refused-or-error` |

The job result is decided by `scripts/qualify_state_verdict.py`, which re-verifies the written receipt (`verify_receipt_inputs`, `verify_qualifications`) before reading it. The runner's exit code 1 with a receipt is the normal outcome: `overall_verdict` stays `unresolved` while static and runtime-evidence laws are open.

- `expect=qualified` succeeds when a receipt exists and verifies; its subject is product `l9.state`, the given revision and the closure's `artifact_manifest_digest`; `birth_passable` is true; no obligation is `fail` or `error`; and every qualification is `qualified`. Without a run id, STATE-BUDGET-002 `unqualified` is accepted and the summary says **RUNTIME EVIDENCE NOT BOUND**: that run qualifies the closure and the static laws only. With a run id, STATE-BUDGET-002 must be `qualified` and the receipt must record the given evidence digest.
- `expect=refused-or-error` succeeds only when the runner refused (exit 2, no receipt) or a verified receipt records STATE-BUDGET-002 as `error` or `unqualified`. `qualified` and `failed` fail the job.
- A missing or unparseable receipt, a missing field, an unknown verdict or status, or an unexpected exit code fails the job (except the expected refusal).

The step summary lists the inputs, pins, digests, verdict counts and one row per qualification. The artifact `state-qualification-<run id>` holds `receipt.json` (if any), `closure.json`, `runtime-evidence.json` (if any), `cli-output.txt`, `pip-freeze.txt` and `SHA256SUMS`. The workflow needs the organization secret `GH_TOKEN` with read access to l9-state, `.github` and l9-deploy (contents, and Actions artifacts on l9-deploy); it uses it for those reads only and writes nowhere. The result is evidence only: not admission, and it grants no authority.
