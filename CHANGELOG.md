# Changelog

## Unreleased

- Candidate `l9.fixture-profile/standalone-service-core@1`, the core profile of a service (ADR-005), with
  the criteria `l9-conformance/static-inspection-criteria/service@1`. That a service does not register
  with the Gate can be qualified now; it was always `unqualified`. The profile is not admitted, no
  product's cases are pinned for it, and the birth gate of a service stays closed.
- Candidate `l9.fixture-profile/standalone-service-runtime@1`, the runtime profile of a service (ADR-005),
  with the criteria `l9-conformance/service-run-criteria/service@1` and a qualifier that reads the evidence
  of a service run. Each of its five obligations can be `qualified`, `failed`, `unqualified` or an `error`.
  The profile is not admitted, no receipt in effect takes that evidence, and the birth gate of a service
  stays closed.
- The two open meanings of that profile are settled as rulings, and outdated sentences of both service
  profiles are corrected (ADR-005, accepted). Both have other digests now and stay candidates. No rule
  changes.
- Proposed, not in effect (ADR-008): `l9-conformance/conformance-receipt@6` for a service, with its evidence
  embedded, a status for every port and proof, and a birth gate that is derived from it. A service gets it
  only when its caller asks for it in Python, and keeps `@4` otherwise. No service passes its gate today.
  The gate also asks that the catalog inside this package pins the cases of the run for exactly this
  product, and that this catalog is the newest published one, so a made-up service needs a reviewed
  change here. Its rule is called `service@2`.
- Fixed: the service run asks only the registries that the lock names for the packages it installs from it. The
  registry of a consumed package, whose bytes are in the closure, could stop the run when nobody reached it.
- Fixed: a status, an exit code or the name of an exception that no service run can write is not read, and leaves
  the rules open. A status of 0 had counted as a refusal.
- Fixed: the receipt of a consumed package that is nested too deep to read refuses the run with a reason.
- Receipt `@6`, which is not in effect: sign-in evidence that does not name its tools is `unqualified`, and a
  manifest that says that no port is a sign-in is no longer told that it does not say so.
- Fixed: an evidence document nested too deep to read is an `error`. It ended the run without a receipt.
- Fixed: a port that its behavior contract states in two ways is not stated, and its proof is not
  `qualified` (ADR-006).
- Fixed: the record of port calls and the receipt of a consumed package are read strictly. A name that
  stands twice in one object is an `error` of the port, or refuses the run.
- Fixed: a watched case keeps its verdict when it gives a body, a module name or a built-in function of its
  own, or leaves an audit listener that raises (ADR-006).
- Fixed: evidence of every kind is read strictly. A name that stands twice in one object, `NaN` and
  `Infinity` are an `error`. Of two members the reader had kept the last one.
- `l9-conformance-run` and `scripts/run_conformance.py` take `--case-python <absolute path>`, the
  interpreter that runs the cases. A subject with its own packages, such as State, can be judged in an
  environment built from its own lock. Without the option nothing changes.
- Fixed: the install probe refuses an environment without `pip` or `setuptools` and names what is
  missing. It recorded that as a failed installation of the package, so the receipt blamed the product.
- Added: the service run, `python -m l9_conformance.service.run_probe <closure> <plan> <evidence>`. It
  installs a compiled service from its `uv.lock`, starts it, asks it over HTTP and stops it, and writes
  `l9-conformance/service-run-evidence@1`. Five rules follow from that, each met, broken or not
  decidable. No receipt reads it yet. The package needs `packaging` now, which pytest already brought.
- Added: the proof of a generated sign-in, `python -m l9_conformance.sign_in.run_probe <closure> <plan>
  <evidence>` (ADR-007). It starts the service with a PostgreSQL and an issuer of its own, asks the sign-in
  port with good and bad tokens, and writes `l9-conformance/sign-in-evidence@1`. It needs the extra
  `sign-in` and an installed PostgreSQL. No receipt reads it yet.
- Fixed, after the audit of both: a rule is never met and a sign-in never `qualified` from evidence that lacks a part,
  says a fact twice or denies itself. No text of the service or of a build reaches the evidence. A silent `/health` or a
  port somebody held for a moment is no fault of the service. The sign-in is asked with tokens just beyond the declared
  clock skew and with a list of other audiences. A command that is told to end leaves no process of a build and no shared
  memory of PostgreSQL behind.

## 0.5.1 - 2026-12-30

- Fixed: the package declares `pytest`, which its runner starts for every case. With only the 0.5.0
  wheel installed, every case of a closure ended as an `error` with "no junit report produced". An
  interpreter without `pytest` is now refused by name before any case runs. Websites run no case and
  were not affected.

## 0.5.0 - 2026-12-30

- `Quantum-L9/.github` v3.67.1 (`d0078430`) is recorded as an admitted release. It admits
  `l9.fixture-profile/core@2`, so a dependency compiled at that release, with its fixture set pinned in
  `catalog/INDEX.yaml`, can get a canonical, birth-passable receipt.
- `Quantum-L9/.github` v3.67.0 (`4926bd02`) is recorded as an admitted release. It admits
  `l9.fixture-profile/core@3` and `l9.binding/astro-static-website@2`, so a website compiled at that
  release can get a canonical receipt.
- `Quantum-L9/.github` v3.66.0 (`6f4ab2cf`) is recorded as an admitted release. It holds the first
  service target binding, `l9.binding/python-http-service@1`, so a `kind: service` closure can state
  an admitted authority. v3.65.0 is not recorded: at the commit that admitted it, `main` already held
  v3.66.0's sources.
- Fixed: a receipt for an admitted package that binds `l9.fixture-ir/v2` was refused as invalid, so the
  run ended without one. 0.4.0 accepted `l9.fixture-ir/v1` only.
- Website subjects (ADR-004, campaign WB-SCE-CANONICAL-REALIZATION-01). Closures v1 to v3, receipts
  @1 to @4 and profiles core@1 and core@2 are unchanged.
  - Successor closure `l9.conformance-closure/v4` for a subject of kind `website`: it binds the
    compiled package and has no suite. `scripts/build_site_closure.py` derives one from a package.
  - Catalog: `l9.fixture-profile/core@3`, the core profile for
    `l9.website-archetype/static-client-site@1` with five obligations.
  - Website qualifier with pinned criteria `l9-conformance/site-criteria/website@1`, and a build
    probe (`python -m l9_conformance.site.build_probe`) that writes
    `l9-conformance/site-build-evidence@1`.
  - Successor receipt `l9-conformance/conformance-receipt@5`: the site's files and routes, the
    observed builds, and one qualification per obligation. No obligation of a website is a pass.

## 0.4.0 - 2026-12-27

- Compiled and composed subjects (ADR-003, campaign CONF-COMPOSED-PRODUCT-01, compiler blockers
  SCE-FPR-B09 and SCE-FPR-B19). Closures v1 and v2 and receipts @1, @2 and @3 are unchanged.
  - Successor closure `l9.conformance-closure/v3`: binds the compiled package, its archetype and
    the exact packages it consumes, for a subject of kind `dependency` or `service`. A substituted,
    stale, incompatible, missing or ambiguous package refuses. Every case's imports are compared
    with the bound bytes.
  - Suite binding `local-witness/v1` for a product's own witness modules over reference ports.
  - Successor receipt `l9-conformance/conformance-receipt@4`: separate core, composition and
    runtime evidence, and a stricter birth gate. It can bind the consumed packages' own receipts.
  - `authority_status: admitted` in a v2 or v3 closure is accepted only for a Quantum-L9/.github
    release in the pinned record (`scripts/pin_foundation_release.py`); v3.64.0 is recorded.
  - Qualifiers for `kind: dependency`: static-inspection criteria, and the installation qualifier
    with its probe (`python -m l9_conformance.composed.install_probe`).
  - Catalog: `l9.fixture-profile/core@2` is completed as a candidate and still not admitted.
    Product fixture sets are pinned in `catalog/INDEX.yaml`.
  - `scripts/build_composed_closure.py` derives a rehearsal v3 closure from today's compiler output.
- Dependency qualification (issue #13, ADR-002, campaign COG-SEMANTIC-REBIRTH-01 lane CONF).
  - Successor closure `l9.conformance-closure/v2`: a closed field set and an explicit
    `subject` of kind `dependency`, bound by `l9-conformance/source-subject-manifest@0` (bound
    source on the import path). It carries no node artifact and no driver factory; either one, a
    Gate action in the fixture IR, or an unknown field refuses. `l9.conformance-closure/v1` and
    every node run are read exactly as before.
  - Suite binding `local-call/v2`: the bound suite is one case table
    (`l9_local_call_cases.json`), executed by the runner's own packaged executor
    (`l9_conformance/local_call/test_l9_local_call.py`) in a fresh process per case. Cases have
    setup steps, calls, `$from` and `$observed` across steps, and assertions over typed result
    values. A raised exception or a result that is not plain JSON data is `error`; an unresolved
    case is never called.
  - Profile coverage, on every run: an obligation a bound profile carries must be governed by a
    conformance IR obligation of the same verification class, or the run refuses. For a
    dependency closure a profile that pins product fixture sets must pin exactly the set the
    closure declares (`fixture_case_sets`).
  - Successor receipt `l9-conformance/conformance-receipt@3`
    (`schemas/conformance-receipt-3.schema.json`), emitted only for a v2 closure:
    `exact_subject_ref.subject`, `governing_coordinates.suite_executor` and `profile_coverage`.
    Its birth gate is not passable when the bound profiles declare no obligation. @1 and @2 bytes
    are unchanged. `--qualify` refuses for a dependency subject (no qualifier is defined).
  - Catalog: draft `l9.fixture-profile/core@2` (`status: candidate`, not admitted, not in the
    Quantum-L9/.github ledger) with two obligations that cite `semantics/product_kinds.yaml`,
    three recorded Unknowns and an empty `product_fixture_sets`. `core@1` is byte-identical.
    `scripts/check_catalog.py` traces such obligations to pinned law files (`--law-root`).
  - Test data: the synthetic golden closure `testdata/dependency-closures/synthetic-dependency`
    (`tests/dependency_closure_golden.py --write`).

## 0.3.1 - 2026-12-11

- Runner version (STN-L6, released here by STN-L7): `RUNNER_VERSION` is the package version
  (`0.3.1` in this release); 0.3.0 (v0.3.0) shipped it unchanged at `0.2.0`, so receipts from
  that tag claim `producer_identity.version` `0.2.0` although 0.3.0 changed the runner. Receipts
  from 0.3.1 record `0.3.1`. It is a literal kept equal to pyproject.toml's
  `[project] version`; `tests/test_packaging.py` fails when the two, or the built wheel's
  metadata, diverge. The receipt goldens (`tests/golden/*.json`) were regenerated by
  `tests/test_receipt_golden.py --write`; only `producer_identity.version` moved. Recorded
  receipts under `receipts/` and `docs/campaigns/` are records of past runs and are unchanged.

## 0.3.0 - 2026-12-11

- Runtime-evidence qualifier and evidence input (SCE-UNBLOCK-01 lane G5): the new input schema
  `l9_conformance/schemas/runtime-evidence-1.schema.json` (`l9-conformance/runtime-evidence@1`) carries
  externally produced observations. They are bound by the caller's sha256
  (`RunRequest.runtime_evidence` / `ClosureRunRequest.runtime_evidence`, or `<work>/runtime-evidence.json`
  with `--runtime-evidence-digest`) and recorded in receipt@2 `governing_coordinates.runtime_evidence`.
  `qualifiers/runtime_evidence.py` judges STATE-BUDGET-002 against pinned criteria. Absent or unbound
  evidence is `unqualified`; tampered, malformed, insufficient or mismatched evidence is `error`; an
  attempt past its ExecutionBudget is `failed`. Verdicts are unchanged.

- Static-inspection qualifier (SCE-UNBLOCK-01 lane G4): `l9_conformance/qualifiers/` inspects the bound
  node-artifact files without running them, against l9-conformance's pinned criteria
  (`qualifiers/criteria/static-inspection-authoritative-state-1.yaml`, laws STATE-DOMAIN-001,
  STATE-PROVIDER-001, STATE-BIRTH-001). Opt-in with `l9-conformance-run --qualify` / `qualify=True`;
  records land in `observation_or_outcome.qualifications` of a successor receipt
  `l9-conformance/conformance-receipt@2` (`schemas/conformance-receipt-2.schema.json`; status
  `qualified | failed | error | unqualified`, evidence digest-bound). The @1 schema bytes are unchanged. `verify_receipt` re-checks them, and the new
  `receipt.verify_qualifications` re-derives them from the artifact bytes. With qualifications, the
  birth gate's open obligations carry `qualification`, and a failed or errored qualification is a
  reason. Obligation verdicts are unchanged. A run without `--qualify` emits exactly the previous
  receipt.

- Packaging (lane L1): `pyproject.toml` declares a hatchling `[build-system]`; only
  `l9_conformance` is a package. The catalog and the receipt schema moved (`git mv`, bytes
  unchanged) to `l9_conformance/catalog/` and `l9_conformance/schemas/` and ship as package
  data, resolved from the package's own directory (`l9_conformance.resource_path`); a missing
  resource raises `PackagedResourceMissing`. `SHA256SUMS` paths follow the move; no digest
  changed.
- Console entry `l9-conformance-run` (`l9_conformance.runner:main`): runs the closure in the current
  working directory (`closure/closure.json`, `product/`, writes `receipt.json`), same exit
  codes and `--timeout` as `scripts/run_conformance.py`, which now delegates to it.
- Receipts are unchanged for the same inputs (golden test against b9d8153) apart from
  `producer_identity.code_digest`, which hashes the producer's source bytes; its label and
  file set stay exactly b9d8153's (`l9_conformance/<module>.py` for the same nine modules,
  plus `schemas/conformance-receipt-1.schema.json`), so no producer module was added.

## 0.2.0 - 2026-11-15

- The runner consumes the compiler's conformance closure `l9.conformance-closure/v1`
  (l9-semantic-compiler 0.16.0 `birth-closure`, campaign L9-NODE-PIPELINE-01 lane C):
  `scripts/run_conformance.py` (fixed work dir: `work/closure/`, `work/product/` in,
  `work/receipt.json` out; no path arguments, only `--timeout`), built on
  the `l9.conformance-ir/v1` adapter and the ruling-D5 harness binding. Every digest the
  closure names is verified fail-closed; the driver module must match the closure's digest.
- Birth gate: every receipt carries `observation_or_outcome.birth_gate` (`birth_passable`,
  `reasons`, `open_evidence_obligations`, `rule`) and per-obligation `governing_laws`; see
  README. Unresolved verdicts are never rewritten. `overall_verdict` and exit codes unchanged.
- Compiler node manifests: `birth.artifacts[]` files are bound by raw digest.
- Receipt `l9-conformance/conformance-receipt@1`: optional `governing_coordinates.conformance_closure`,
  `observation_or_outcome.birth_gate`, obligation `governing_laws`.
- `scripts/run_conformance.py` takes no path arguments (SonarCloud pythonsecurity:S8707,
  S8705): the former individual-input CLI (`--ir ... --out ...`) is removed; that form stays
  available through the Python API and `scripts/rehearse.py`.
- `.sonarcloud.properties` excludes `testdata/` (verbatim compiler output) from analysis
  and duplication.
- `scripts/rehearse.py` takes no path arguments (SonarCloud pythonsecurity:S8707): plan and
  receipt live in the fixed work directory `rehearsal/`. Receipts recorded earlier name the
  former `--plan <plan>` reproduction.
- SonarCloud cleanups without behavior change (S3776 splits, S1192, S1172, S6353, S5778, S9073).
- Test data: real compiled closure `testdata/compiled-closures/l9-state-711da68`
  (compiler 57f91c0) and `scripts/regen_compiled_closure.py --check`.
- Also in this release (PR #4): the `l9.conformance-ir/v1` adapter, pytest/v2 outcome-record
  verdicts, harness binding (ruling D5), governing semantic sources, source-subject node
  manifests, `scripts/rehearse.py`, and the M2 State trial receipt.

## 0.1.0 - 2026-11-12

- Receipt schema, fail-closed runner (synthetic conformance IR), candidate
  authoritative-state profiles.
