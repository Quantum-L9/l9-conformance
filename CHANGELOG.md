# Changelog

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
