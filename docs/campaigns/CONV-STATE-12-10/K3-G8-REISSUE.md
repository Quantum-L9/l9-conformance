# K3 CONF-G8-REISSUE: the four authoritative-state G8 profiles bound to State's fixture-ir@2 set

Spec carried by the lane's pull request. Builder: K3 (the K2 builder, CTO ASSIGN). Coordinator:
the campaign CTO.

## Why

Foundation's G8 apply (FND-L5) needs this. The four authoritative-state profiles embedded the
`product_fixture_sets` digest `sha256:90e55346…b1e8` (State `354a177`, `l9.fixture-ir/v1`).
Operator decision CNV-18 = option A moves State's fixture set to `l9.fixture-ir/v2`, which makes
that digest stale.

## Inputs (verified, read-only)

| Item | Value |
|---|---|
| State fixture set (lane S1, canonical) | `Quantum-L9/l9-state#37`, head `996852acb4ed12d15985e56077835b0e07156803` (supersedes closed #36 at `cb1ac1f`; fixture bytes identical) |
| `fixtures/conformance/STATE_FIXTURE_CASES.yaml` at `996852a` (and at superseded `cb1ac1f`) | sha256 `e84efed35d297812a903516aaefdee6987c2b8876a7e8f3ee0cee136fb2e7b62`, equal to the CTO's provisional value |
| State's own declaration at `996852a` | `product-topology.yaml` `conformance.fixture_case_refs`: `urn:l9:state:fixtures:OperationConformance:1.0`, digest `e84efed3…` |
| `invariants.yaml` at `996852a` | sha256 `f6fc5abb…`, the same bytes the profiles already bind as `law_source` |
| Fixture schema | `l9.fixture-ir/v2`, `.github#356` `1555bfbd`, candidate (K2: l9-conformance#25) |

Diff between the old set (`354a177`) and the new one: the header comment, `schema`, the case
`state.create.transport_idempotency_key_must_match_operation` (now `executable`, with
`when.context.idempotency_key`, `blocked_by` removed), and `unresolved: []`. The `law_index` is
unchanged, so every obligation, class assignment and law reference in the four profiles stays as
it is.

## Change

In each of `fixture-profile-authoritative-state-{core,capability,runtime,adapter}-1.yaml`:

- `product_fixture_sets.sets[0]`: `revision` becomes `996852a…` and `digest` becomes
  `e84efed3…`. `product_status` stays `candidate_pending_fixture_ir_admission`: State's status is
  recorded, not promoted.
- `obligation_source`: `Quantum-L9/l9-wip@da3f4bcb` becomes `Quantum-L9/l9-state@996852a`, with
  paths `fixtures/conformance/STATE_FIXTURE_CASES.yaml` (`law_index`, `e84efed3…`) and
  `invariants.yaml` (`law_source`, unchanged `f6fc5abb…`). Decision: `test_catalog.py:84`
  requires the fixture set's digest to equal `law_index.sha256`, and the new bytes exist only in
  State, so the law index is read from the product file the fixture set declares.

`INDEX.yaml` and `SHA256SUMS`: each profile digest is re-recorded from `sha256sum` of the changed
file (old value replaced by new) and verified by `scripts/check_catalog.py` (`make validate`). No
digest is typed by hand. There is no catalog generator; this is the conf#18 procedure. The bodies
are reissued under `@1`, because the `@1` candidates are unpublished and unadmitted (as in conf#18).

`tests/test_catalog.py`: `:84` is unchanged and depends on no Foundation change. One assertion is
added: `obligation_source` and the fixture set name the same repository, revision and path.

Unchanged: `class_assignment` stays ruled out of scope (Route 1a, conformance#18); the `unresolved`
lists stay empty; `publication.admitted: false`.

## HELD

HELD until `l9.fixture-ir/v2` is admitted, Foundation's G8 apply runs, and S1 (l9-state#37)
lands. If S1's bytes change, the CTO relays the new digest and this PR re-binds.

## Revision pin

The profiles pin l9-state#37's head `996852a`. When #37 merges, the squash creates a new commit,
and the revision is re-pinned once more to #37's merge commit on main, with the digest unchanged
(CTO REMEDIATE). G8 pins the revision that is actually on main.

## Foundation `admit-profiles check` against this PR (B10 pre-validation)

Run of Foundation's own tool, `ops/admit-profiles.py check` (merged in `.github#351`), at
`Quantum-L9/.github` main `d7a7f02ca4a7347125e721fa7feee61992cc8e08`, which includes `.github#366`:

| Input | Value |
|---|---|
| Tool | `ops/admit-profiles.py`, sha256 `f8a41c4ea1f124b2d96a9cb83f01efd90c6e3a25a8b7535319570894a9778b13`, run from a `git archive` of `.github` `d7a7f02` |
| Catalog revision | `--catalog-revision 87bf5dc0358ffa1dd34026cdb8d3ec4839cd2cd4` (this PR's head; `git archive` at `$RUNNER_TEMP/admission/catalog`) |
| Birth requirements | `l9-semantic-compiler-engine@c45df60` `docs/evidence/realization-fidelity-w4/STATE/rehearsal-354a177/closure/birth-requirements.json`, sha256 `dd31de5715f8d33a3ca47c0d04a7c7fb363fca9b7776b69af47b631ec6e9408c` (the input `g8-consolidated-admission` §1 uses) |

**Verdict: exit 0, `status: admissible`, `product_ref: l9.state`, `gaps: []`, `present: []`, 4 admissible.**
The catalog was read from `l9_conformance/catalog/INDEX.yaml`. The JSON report (stdout,
sha256 `3e7c3ee2acbddb206e4dc824437c5ed0a50cbca573ec738950ce317d8dfc2065`) is not committed:
it is outside this PR's footprint (ADR-0052). Its `admissible` entries are the four rows below,
verbatim.

| Profile | Class | Digest (`distribution_path` `l9_conformance/catalog/…`) |
|---|---|---|
| `l9.fixture-profile/authoritative-state-core@1` | core | `sha256:327bccd0646512af5c6627806bf6a2c4b3f77695d11c0ab84fa053fd82158f8b` |
| `l9.fixture-profile/authoritative-state-capability@1` | capability | `sha256:4ece51cdc855de51f1cc0b6128f434cfacf6eaebf1d7bc9fa712b9e54d2817bc` |
| `l9.fixture-profile/authoritative-state-runtime@1` | runtime | `sha256:ec3b9bfde5bc3b9a464018963ad52b87f050b76a2f2e9ef6913fdf70022ef6e5` |
| `l9.fixture-profile/authoritative-state-adapter@1` | adapter | `sha256:75ad18cec063f7445f9ba32fa56f54b9dde0732e726f66b626af751bc6d05dbb` |

`check` is not admission: it decides nothing (the tool's own docstring). Admission is Foundation's
`apply` and the owner's decision. The revision re-pin to #37's merge commit changes these four
digests, so `check` is re-run then.
