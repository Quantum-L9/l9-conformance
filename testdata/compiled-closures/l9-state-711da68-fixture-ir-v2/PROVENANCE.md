# Golden closure: `l9.state @ 711da68` under `l9.fixture-ir/v2` (candidate)

This is not compiler output. No compiler emits `l9.fixture-ir/v2` yet (Quantum-L9/.github#346
candidate, section 5.2). The overlay is derived from the real compiler closure
`../l9-state-711da68` by `tests/fixture_ir_v2_golden.py`, and `tests/test_closure.py`
re-derives it and requires byte identity.

| File | Content |
|---|---|
| `overlay/fixture-ir.json` | v1 fixture IR with `schema: l9.fixture-ir/v2` and `when.context.idempotency_key: op.create.mismatch` on `state.create.transport_idempotency_key_must_match_operation` (candidate witness P1; the literal is illustrative and State's literal is UNKNOWN) |
| `overlay/suite/l9_conformance_cases.json` | the same key on the same case in the rendered case table |
| `overlay/conformance-ir.json` | `subject.fixture_ir_digest` and `provenance.fixture_ir_digest` re-bound to the v2 fixture IR's semantic digest |
| `overlay/closure.json` | `fixture_ir_digest`, `ir_digest`, the case table's `suite_files` digest, and `schema_binding.schemas.fixture_ir` (`l9.fixture-ir/v2` at the digest below) re-bound |
| `fixture_ir_v2.schema.yaml` | candidate bytes: `Quantum-L9/.github` main `semantics/fixture_ir.schema.yaml` (sha256 `8d9443ba…`) with the unified diff of the candidate's section 3.2 applied (`patch`, clean). sha256 `e513d69947877ac90c1d533f080ec80ecf87ec6ddf901ffd7e4d733ef5e3550f` |

Candidate source: `Quantum-L9/.github` PR #346, head `6b30f168154f0f567b40a0f4da5970068ddf3f35`,
`docs/candidates/304-fixture-context-idempotency/README.md`, sha256
`d3f760568340239a51437b38d15a63f538d55561836f1c8ec30de93c35bd1761`. `candidate_not_admitted`.

Dispositions are left exactly as the compiler wrote them. Promoting the case and its three
obligations is compiler and State work (candidate sections 5.2 and 5.4). The run's obligations
and verdicts equal the v1 run's, so coverage is unchanged.

Re-pin on admission: replace `fixture_ir_v2.schema.yaml` with the admitted bytes. Then run
`uv run python tests/fixture_ir_v2_golden.py --write` and update the pinned digest in
`tests/test_closure.py`.

The product is the v1 closure's `product/`. `fixture_ir_v2_golden.assemble` copies the v1 tree
and lays the overlay over it.
