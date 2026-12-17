# K2 CONF-FIXIR2: l9-conformance accepts `l9.fixture-ir/v2` (brief B10)

Spec carried by the lane's pull requests. Builder: K2. Coordinator: the campaign CTO.

## Decision

Operator decision CNV-18 = option A (binding, 2026-12-10): build from the
fixture-ir@2 candidate, now folded into the v3.57.0 candidate `Quantum-L9/.github#369` head
`d8ad145` (after #356 `1555bfbd` and #346, which carry the same bytes). `l9.fixture-ir/v1` is preserved. The minimal successor
`l9.fixture-ir/v2` expresses the existing transport-idempotency obligation. The State scenario
is not deleted and coverage is not reduced.

Candidate read (read-only, `git fetch origin pull/<n>/head`):

| Field | Value |
|---|---|
| Repository | `Quantum-L9/.github` |
| Release candidate (CTO REMEDIATE) | PR #369 (combined v3.57.0 candidate, superseding the closed #367; folds fixture-ir@2 and CNV-17), head `d8ad1454894df20046941ca3c7f4dc93a0ca067a` |
| Schema | `semantics/fixture_ir_v2.schema.yaml` at #369, blob `dd42f11e`, sha256 `e513d69947877ac90c1d533f080ec80ecf87ec6ddf901ffd7e4d733ef5e3550f`. Byte-identical to the pinned golden schema. `@1` (`semantics/fixture_ir.schema.yaml`) is still `8d9443ba…`. |
| Completed candidate | PR #356, head `1555bfbd83d6ebaf5f51fd5432294bc661c90c47`, the same bytes under `docs/candidates/304-fixture-context-idempotency/candidate/semantics/` |
| Predicted subject | schemas `[fixture_ir_v2.schema.yaml]`; canonical_sources `[l9.source/ir-catalog@1]` |
| Earlier candidate | PR #346, head `6b30f168…`, README sha256 `d3f76056…`. Its section 3.2 diff rebuilds the same bytes. |
| Status | admitted in v3.57.0 (see below). Section 5.3 of the README names this repository's changes. |

Admission (re-pinned, CTO ASSIGN 2026-12-17): Foundation admitted v3.57.0 (ADR-048; packet
`docs/semantic-foundation/v3.57.0/admission-decision.json`, `decision: admit`, candidate commit
`34616cf4`, subject `sha256:6ffc2344b5af2bf1bf4a49f346949b6b646f24e59a026ac15e9f38bbb95b9c90`,
owner comment 7651909924). It is on `Quantum-L9/.github` `main` at
`f2e8d0a54562749d16c6aec70a062b09616b8951` (#391), `semantics/` tree `436f9c6a`. There
`semantics/fixture_ir_v2.schema.yaml` is still blob `dd42f11e` (sha256 `e513d699…`), so the v2
binding now cites the admitted commit and no byte or digest changed.

## Requirements

1. Accept `l9.fixture-ir/v2` alongside v1 in `l9_conformance/closure.py`: the schema const,
   `law_index`, and `suite_binding` (the fixture IR's own schema, not a fixed v1).
2. v1 closures verify exactly as before. v1 golden receipts stay byte-identical.
3. Validate the v2 invocation context exactly as the candidate defines it: optional
   `idempotency_key: string` on the four context descriptors (given `interface_action` step,
   `when`, `when.steps[]`, `expect.observations[]`), with no new semantic rule (candidate Q5).
4. Pass the context's `idempotency_key` through to the product driver interface, provided the
   existing harness contract carries context. Finding: it does. The rendered `pytest/v2` suite
   calls `driver.interface_action(operation, request, context)` with each step's `context`
   verbatim. The runner never reads `context`, which matches candidate section 5.3. No runner
   or replay change is required, and no interface is invented.
5. A v2 golden closure plus tests. Every existing test stays green.
6. No change to the G4/G5 qualifiers.

## Split (CTO directive, merge-early rule)

| Part | Depends on the candidate? | PR |
|---|---|---|
| Version-table acceptance path. `FIXTURE_IR_SCHEMAS` holds v1 only. The fixture IR schema must equal `schema_binding.schemas.fixture_ir.ref`, and the suite binding carries the fixture IR's own schema. v1 regression and refusal tests. | no: inert for v2 until v2 is in the table | mergeable |
| `l9.fixture-ir/v2` in the table, v2 context validation, the v2 golden closure and its tests | yes: binds candidate bytes | `HELD — do not merge:` until admission |

## v2 binding (HELD PR)

- `FIXTURE_IR_V2_SCHEMA = "l9.fixture-ir/v2"` is in `FIXTURE_IR_SCHEMAS`.
- For a v2 fixture IR, an `idempotency_key` in any of the four declared context positions must
  be a non-empty string literal. A number, `""`, a `$from` mapping or null refuses (candidate N1
  and N3). It is optional (P2). v1 documents are not inspected, so they behave exactly as
  before.
- v2 golden: `testdata/compiled-closures/l9-state-711da68-fixture-ir-v2` (an overlay on the
  v1 compiler closure, with its PROVENANCE). It pins the admitted v3.57.0 schema bytes,
  byte-identical to `semantics/fixture_ir_v2.schema.yaml` at `.github` `main` `f2e8d0a` (blob
  `dd42f11e`, sha256 `e513d699…`), the same bytes as the #369 candidate.
- Evidence: the run over the v2 golden gives the same obligations and verdicts as the v1 run.
  The bound suite hands `idempotency_key` verbatim to `driver.interface_action`.
- Re-pinned on admission (v3.57.0, `f2e8d0a`): the admitted bytes equal the candidate bytes,
  so the schema file and the pinned digest are unchanged.

## Finding (not changed here)

F-304-1, carried over from the candidate: a v1 fixture IR that carries `idempotency_key` is not
refused by this runner, which reads no v1 context. The engine refuses it at compile time
through its no-law check. Refusing it here would change v1 behavior, which this lane
preserves. It is reported to the CTO.

## Decisions recorded (lane-local)

- The closure's schema binding must name the fixture IR schema, and it must be one this runner
  interprets. A closure that binds no fixture IR schema refuses. Every real compiler closure
  binds one (`l9.binding/conformance-closure@1`), so this only narrows.
- A mismatch between the fixture IR's `schema` and the binding's `fixture_ir.ref` refuses in
  both directions. With a new const, a consumer that has not moved refuses a v2 document by its
  const (candidate section 3.1, point 2).
