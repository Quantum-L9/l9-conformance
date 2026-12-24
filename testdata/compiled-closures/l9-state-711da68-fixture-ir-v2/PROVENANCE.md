# Golden closure: `l9.state @ 711da68` under `l9.fixture-ir/v2` (admitted v3.57.0)

This is not compiler output. When this golden was derived, no compiler emitted
`l9.fixture-ir/v2` (#304 README section 5.2).
The overlay is derived from the real compiler closure
`../l9-state-711da68` by `tests/fixture_ir_v2_golden.py`, and `tests/test_closure.py`
re-derives it and requires byte identity.

| File | Content |
|---|---|
| `overlay/fixture-ir.json` | v1 fixture IR with `schema: l9.fixture-ir/v2` and `when.context.idempotency_key: op.create.mismatch` on `state.create.transport_idempotency_key_must_match_operation` (candidate witness P1; the literal is illustrative and State's literal is UNKNOWN) |
| `overlay/suite/l9_conformance_cases.json` | the same key on the same case in the rendered case table |
| `overlay/conformance-ir.json` | `subject.fixture_ir_digest` and `provenance.fixture_ir_digest` re-bound to the v2 fixture IR's semantic digest |
| `overlay/closure.json` | `fixture_ir_digest`, `ir_digest`, the case table's `suite_files` digest, and `schema_binding.schemas.fixture_ir` (`l9.fixture-ir/v2` at the digest below) re-bound |
| `fixture_ir_v2.schema.yaml` | admitted bytes: `Quantum-L9/.github` `main` at the v3.57.0 admission commit `f2e8d0a54562749d16c6aec70a062b09616b8951` (#391), `semantics/fixture_ir_v2.schema.yaml` (blob `dd42f11e`), byte-identical. sha256 `e513d69947877ac90c1d533f080ec80ecf87ec6ddf901ffd7e4d733ef5e3550f` |

Admitted source: `Quantum-L9/.github` semantic-foundation v3.57.0, ADR-048. The decision packet
`docs/semantic-foundation/v3.57.0/admission-decision.json` records `decision: admit` for candidate
commit `34616cf4` (#369 merged; release commit `d8ad1454`) with subject digest
`sha256:6ffc2344b5af2bf1bf4a49f346949b6b646f24e59a026ac15e9f38bbb95b9c90`, on the owner's
ADMIT-SUBJECT comment 7651909924. It landed on `main` at `f2e8d0a54562749d16c6aec70a062b09616b8951`
(#391), approved `semantics/` tree `436f9c6a9930bed519c2e9633514e2b4166cc8ed`. There,
`semantics/fixture_ir_v2.schema.yaml` is blob `dd42f11e07bb12a8c1d3f8a2e064b90fa61491c9`, sha256
`e513d699…`, and `fixture_ir_v2.schema.yaml` here is byte-identical to it. The admitted bytes are
the candidate's bytes, so re-pinning to admission changed no byte and no digest. Admitted
subject (fixture-ir@2 part): schemas `[fixture_ir_v2.schema.yaml]`, canonical_sources
`[l9.source/ir-catalog@1]`.

Candidate history, carrying the same bytes: PR #369 head `d8ad1454894df20046941ca3c7f4dc93a0ca067a`
(the combined v3.57.0 candidate, superseding the closed #367), PR #356 head `1555bfbd`
(`docs/candidates/304-fixture-context-idempotency/candidate/semantics/fixture_ir_v2.schema.yaml`),
and PR #346 head `6b30f168` (section 3.2 diff, README sha256 `d3f76056…`).

Dispositions are left exactly as the compiler wrote them. Promoting the case and its three
obligations is compiler and State work (candidate sections 5.2 and 5.4). The run's obligations
and verdicts equal the v1 run's, so coverage is unchanged.

The product is the v1 closure's `product/`. `fixture_ir_v2_golden.assemble` copies the v1 tree
and lays the overlay over it.
