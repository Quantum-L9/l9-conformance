# Lane SCE-UNBLOCK-01 G5 — runtime-evidence qualifier and evidence input (spec)

Brief-SHA256: ec902ef10875865fac498e1691de5241ba383500a3c06df3ba7cde6c6f74d79b

The digest is over the UTF-8 text of the CTO's builder brief "SCE-UNBLOCK-01 — builder B1 — lanes G4
then G5", from its `#` title through its DECISIONS section, with a trailing newline.

Repo: Quantum-L9/l9-conformance. Base: the G4 PR head (stacked, `PR_STACK=auto`). One PR for this lane.

## Gap

l9-semantic-compiler-engine `docs/evidence/realization-fidelity-w4/STATE/STATE-354a177-realization.md` §4
row G5: the external-runtime-evidence law STATE-BUDGET-002 has no independent qualifier and no evidence input
(`rehearsal-354a177/conformance-receipt.json` `birth_gate.open_evidence_obligations`).

## Governing semantics

- Quantum-L9/.github v3.48.0 (lock 575ed15e) `semantics/fixture_ir.schema.yaml`
  `verification_classes.external_runtime_evidence`: "The law is proven only by evidence produced outside the
  fixture harness (for example production telemetry). Its obligation is never executable and never passes
  through fixture replay."
- `semantics/conformance_ir.schema.yaml`: a non-replay obligation is unresolved and never a pass through fixture
  replay.
- `semantics/receipt_catalog.yaml` `l9.receipt/conformance@1`: l9-conformance owns the result semantics, and the
  system under test never defines expected semantics.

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
- [x] The evidence input schema is published in `l9_conformance/schemas/`, bound by digest in the receipt, and
  documented.
- [x] A re-run of the runner against l9-state 354a177 (a fresh `birth-closure`) is recorded in the PR body,
  quoting the receipt's qualification entries for the G4 and G5 obligations.

## Design

| Element | Where | What |
|---|---|---|
| Evidence input | `l9_conformance/schemas/runtime-evidence-1.schema.json` (`l9-conformance/runtime-evidence@1`) | An externally produced document. It names its exact subject (product, source revision, node-artifact manifest digest) and its producer. Per law, it carries the statement digest it was collected for and the observed operations, each with its ExecutionBudget (`budget_ms`) and every provider retry, transaction retry, commit attempt and reconciliation (`started_ms`, `ended_ms`). It carries no verdict. |
| Binding | `RunRequest.runtime_evidence` / `ClosureRunRequest.runtime_evidence` (`EvidenceInput(path, digest)`); CLI `<work>/runtime-evidence.json` with `--runtime-evidence-digest sha256:…` (requires `--qualify`) | The caller binds the sha256. Unbound evidence is recorded and never read. Bytes that differ from the binding are an `error`. |
| Receipt coordinate | receipt@2 `governing_coordinates.runtime_evidence` | Input schema ref, packaged schema digest, caller-bound digest and read digest. Every runtime qualification record carries the same input, and `verify_receipt` requires them to agree. |
| Criteria | `l9_conformance/qualifiers/criteria/runtime-evidence-authoritative-state-1.yaml`, pinned in `runtime_evidence.CRITERIA` | STATE-BUDGET-002, bound to its exact statement. `minimum_governed_attempts` (at least 1; less is insufficient evidence, an `error`) and `attempts_end_within_budget` (every governed attempt has `ended_ms <= budget_ms`; an attempt that ends before it starts is an `error`). |
| Qualifier | `l9_conformance/qualifiers/runtime_evidence.py` | Statuses: absent or unbound evidence, or evidence without observations for the law, is `unqualified`. A missing file, tampered bytes, invalid JSON or schema, another subject, another law statement, or insufficient evidence is `error`. An overrun is `failed`. Otherwise `qualified`. |
| Verify | `verify_receipt` (`runtime_evidence.check_record`) | Re-checks status derivation, criteria pin, executed rules, statement digest, input coordinate and schema digest, that every finding really is an overrun of an executed rule, and that a judged outcome had enough governed attempts. |
| Re-derive | `receipt.verify_qualifications(…, runtime_evidence_path=…)` | Re-reads the supplied evidence against the receipt's bound digest and requires identical records. The path must be given exactly when the receipt binds evidence. |

The receipt@2 schema gains a per-class `evidence` shape (`staticInspectionEvidence`, `runtimeEvidenceEvidence`)
and the optional `governing_coordinates.runtime_evidence`.

## Evidence input and its binding (master ruling SU5=A, CTO [SU-M13])

- **Input path and schema.** The external runtime evidence is an `l9-conformance/runtime-evidence@1` document
  (`l9_conformance/schemas/runtime-evidence-1.schema.json`). It reaches the runner as
  `RunRequest.runtime_evidence` / `ClosureRunRequest.runtime_evidence` (`EvidenceInput(path, digest)`), or on the CLI
  as `<work>/runtime-evidence.json` with `l9-conformance-run --qualify --runtime-evidence-digest sha256:<hex>`.
- **Digest binding in the receipt.** The runner reads the file once. Receipt@2 `governing_coordinates.runtime_evidence`
  records the input schema ref, the packaged schema digest, the caller-bound digest and the digest of the bytes
  read. Every STATE-BUDGET-002 qualification record carries the same input, and `verify_receipt` requires them to
  agree.
- **When STATE-BUDGET-002 qualifies.** Only when real external runtime evidence, observed from a deployed l9-state,
  is bound. Deploying l9-state is out of scope for SCE-UNBLOCK-01, so for l9-state 354a177 the obligation stays
  `unqualified` with the reason "no runtime evidence input is bound to the run". A CI run or a fixture run is never
  external runtime evidence and is never bound as such.

## Decisions (lane-local)

- **Unbound is not read.** A present file without a caller digest is recorded with `bound_digest: null` and stays
  `unqualified`. A digest without a file is an `error`. Neither is ever defaulted.
- **Insufficient evidence is an error, not a qualification.** Evidence that holds no governed attempt cannot show
  the law holds.
- **One entry per law** (auditor finding F4 on #15). A document with more than one `laws[]` entry for a law is
  ambiguous and is refused as an `error`. Judging only the first entry, or the union of the entries, would reconcile
  conflicting evidence silently (L9-UNKNOWN-001).
- **One read, one binding** (auditor observation on #15). The runner reads the evidence once
  (`runtime_evidence.load_input`). The records judge that read, and `governing_coordinates.runtime_evidence` binds
  it, so the bytes judged are the bytes bound.
- **Ordered collection window** (auditor observation on #15). Evidence whose `collection.from` is after
  `collection.to`, or whose times carry no UTC offset, is refused as an `error`.
- **The subject must match exactly.** Evidence about another product, revision or node artifact is an `error`.
- **The producer is recorded, not trusted.** The qualifier checks form, subject, statement and arithmetic, and
  cannot check that the observations were faithful. The criteria state this limitation.
- **Runtime evidence without `qualify` refuses** (`RunnerRefusal`). A run never accepts an input it will not read.
- **The re-run records `unqualified` for STATE-BUDGET-002.** No external runtime evidence for l9-state 354a177
  exists, and none is fabricated. The CTO confirmed this ([SU-M4]); a follow-on lane supplies real evidence.
- **Birth gate** (CTO answer [SU-M4]): `failed` and `error` block `birth_passable`, and `unqualified` never blocks.

## Write paths

`l9_conformance/**`, `tests/**`, `docs/lanes/SCE-UNBLOCK-01-G5-runtime-qualifier.md`, `CHANGELOG.md`, `README.md`.
`Repo.mk`, limited to the `REPO_TEST_FAST_PATHS` entry `tests/test_qualifiers_runtime.py` (CTO answer [SU-M4]). It
is published as a stacked child of #15 (CTO ruling [SU-M6]), because the ADR-0052 footprint check refuses
`Repo.mk` on #15 itself.

## Non-goals

G1/G1-D, G3, G8 (profile admission), any Quantum-L9/.github change, any l9-state change, C1 or deploy, and producing
runtime evidence for any product.
