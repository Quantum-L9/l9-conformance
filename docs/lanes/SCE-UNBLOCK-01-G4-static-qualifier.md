# Lane SCE-UNBLOCK-01 G4 — independent static-inspection qualifier (spec)

Brief-SHA256: ec902ef10875865fac498e1691de5241ba383500a3c06df3ba7cde6c6f74d79b

The digest is over the UTF-8 text of the CTO's builder brief "SCE-UNBLOCK-01 — builder B1 — lanes G4
then G5", from its `#` title through its DECISIONS section, with a trailing newline.

Repo: Quantum-L9/l9-conformance. Base: `main` (42dcd69). One PR for this lane. G5 stacks on this PR's head.

## Gap

l9-semantic-compiler-engine `docs/evidence/realization-fidelity-w4/STATE/STATE-354a177-realization.md` §4
row G4: the static-inspection laws STATE-DOMAIN-001, STATE-PROVIDER-001 and STATE-BIRTH-001 have no
independent qualifier. The runner lists them as open evidence obligations
(`rehearsal-354a177/conformance-receipt.json` `observation_or_outcome.birth_gate.open_evidence_obligations`).

## Governing semantics

- Quantum-L9/.github v3.48.0 (lock 575ed15e) `semantics/fixture_ir.schema.yaml` `verification_classes.static_inspection`:
  "The law is proven by inspecting the product's declared artifacts without running it. No fixture case proves
  it, so its obligation is never executable and never passes through fixture replay."
- `semantics/conformance_ir.schema.yaml`: a non-replay obligation is unresolved and never a pass through fixture
  replay.
- `semantics/receipt_catalog.yaml` `l9.receipt/conformance@1`: `semantic_owner` and `result_semantics_source`
  are l9-conformance; `system_under_test_must_not_define_expected_semantics`.

## Acceptance criteria (restated from the brief)

- [x] Qualifiers are independent of the compiler: no import of, or input produced by, l9-semantic-compiler code
  beyond the already-bound IR and artifact files.
- [x] The fixture-replay verdict semantics are unchanged: an obligation's `verdict` for a non-replay class stays
  as the admitted conformance_ir rules require (never `pass` via fixture replay); qualification is a separate,
  schema-validated, digest-bound evidence record that `verify_receipt` re-derives or re-checks independently.
- [x] birth_gate distinguishes a qualified open-evidence obligation from an unqualified one; no obligation becomes
  qualified without executed evidence, and a missing/malformed input or failed inspection is recorded, never
  silently passed.
- [x] The runner is not weakened: every existing test still passes unmodified; new tests cover qualified, failed,
  missing-evidence and tampered-evidence cases.
- [x] A re-run of the runner against l9-state 354a177 (a fresh `birth-closure`) is recorded in the PR body,
  quoting the receipt's qualification entries for the G4 obligations.

## Design

| Element | Where | What |
|---|---|---|
| Qualifier | `l9_conformance/qualifiers/static_inspection.py` | Reads the bytes of the node-artifact files the receipt binds, re-hashes each as it reads it, parses Python with `ast` (no import, no execution) and applies the criteria. |
| Criteria | `l9_conformance/qualifiers/criteria/static-inspection-authoritative-state-1.yaml` | l9-conformance-owned rules per law, each binding the exact law statement it inspects; pinned by digest in code (`CRITERIA`). A different statement makes the record an `error`, never a reinterpretation. |
| Record | receipt@2 `observation_or_outcome.qualifications[]` | One per (static obligation, governing law): qualifier id, code digest, criteria ref and digest, `status`, evidence (statement digest, scope, inspected files, executed rules, findings, errors) and `evidence_digest`. |
| Status | `derive_status` | `error` if any error, else `failed` if any finding, else `unqualified` if no rule executed, else `qualified`. Derived from the evidence alone. |
| Birth gate | `receipt.birth_gate(obligations, qualifications)` | With qualifications, each open evidence obligation carries `qualification`; a `failed` or `error` qualification is a reason. Without qualifications the gate is byte-identical to before. |
| Verify | `verify_receipt` → `qualifiers.check_records` | Re-checks status, evidence digest, criteria pin, executed rules, scope, that inspected files are exactly the in-scope bound files, coverage (one record per static obligation and law), and that no non-static obligation is qualified. |
| Re-derive | `receipt.verify_qualifications(receipt, artifact_dir=…, fixture_ir_bytes=…)` | Re-executes the qualifier over supplied bytes and requires identical records. `verify_receipt_inputs` also checks recorded statement digests against the fixture IR. |
| Entry point | `l9-conformance-run --qualify`, `RunRequest.qualify`, `ClosureRunRequest.qualify` | Opt-in. Qualification runs after input verification and before any peer code executes. |

## Decisions (lane-local)

- **Opt-in qualification.** A run without `qualify` emits exactly the previous receipt, so the golden receipts
  (`tests/test_receipt_golden.py`) and every existing test pass unmodified.
- **Qualifiers in a subpackage.** The producer label set is pinned to b9d8153 (`tests/test_audit_l1_producer_labels.py`).
  The qualifier code lives in `l9_conformance/qualifiers/` and binds its own `code_digest` in each record.
- **Successor receipt schema `conformance-receipt@2`.** `tests/test_receipt_golden.py` pins the @1 schema bytes, and
  every @1 object is closed, so @1 cannot carry qualifications. `l9_conformance/schemas/conformance-receipt-2.schema.json`
  is @1 plus a required `qualifications` array, a required `qualification` on each birth-gate open obligation, the
  qualified birth-gate `rule`, and `producer_identity.receipt_schema_digest` (the @2 schema bytes, which the pinned
  producer label set does not cover). Only a qualifying run emits @2. @1 receipts and bytes are unchanged and
  `verify_receipt` validates each receipt against the schema it names. @2 is additive. Confirmed by the CTO
  ([SU-M4]): l9-conformance owns the receipt (ADR-001), and Quantum-L9/.github@575ed15e does not pin its version.
  `test_recorded_v1_receipt_still_verifies` checks that the recorded @1 receipt
  `receipts/l9.state/970cb0ae….json` still verifies.
- **Criteria are pinned in code, not the profile catalog.** The catalog index, `SHA256SUMS` and
  `scripts/check_catalog.py` are outside this lane's write paths. The criteria file's digest is pinned in
  `static_inspection.CRITERIA` and a test holds the bytes to it.
- **A failed or errored qualification blocks `birth_passable`** (CTO answer [SU-M4]). A `failed`
  qualification blocks because an executed inspection found a violation. An `error` blocks because the
  inspection could not complete, so the gate fails closed. `unqualified` never blocks. Without `--qualify`
  the gate stays byte-identical to the L9-NODE-PIPELINE-01 rule.
- **Audit findings F1–F3** (auditor, #14 @ 844a93b; fixed in code, criteria bytes unchanged):
  - F1: relative imports are inspected like absolute ones. The dotted name keeps its leading dots, and
    `from . import x` imports `.x`.
  - F2: an f-string is also inspected as the whole literal it spells, with each interpolated value as `{}`.
  - F3: `forbidden_string_patterns` also match the literal with its whitespace runs collapsed, so an SQL
    statement split one column per line is still a statement.
  Re-checked against l9-state 354a177: the three static laws stay `qualified`, with no finding.
- **Scope choices.** STATE-DOMAIN-001 and STATE-PROVIDER-001 inspect `src/l9_state/**/*.py` without the
  storage-provider adapters (`src/l9_state/adapters/**`). STATE-BIRTH-001 inspects all of `src/l9_state/**/*.py`
  and leaves out the compiler-generated `src/l9_state_node`. Docstrings and comments are not inspected.

## Write paths

`l9_conformance/**`, `tests/**`, `docs/lanes/SCE-UNBLOCK-01-G4-static-qualifier.md`, `CHANGELOG.md`, `README.md`.
`Repo.mk`, limited to the `REPO_TEST_FAST_PATHS` entry `tests/test_qualifiers_static.py` (CTO answer [SU-M4]).

## Non-goals

G1/G1-D, G3, G5 (stacked lane), G8 (profile admission), any Quantum-L9/.github change, any l9-state change, C1 or deploy.
