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
| State fixture set (lane S1, canonical) | `Quantum-L9/l9-state#37`, merged on main at `31715f0e058edb7a5f8263c97ad53c409b6c6f4a` (head was `996852acb4ed12d15985e56077835b0e07156803`; supersedes closed #36 at `cb1ac1f`; fixture bytes identical at all three) |
| `fixtures/conformance/STATE_FIXTURE_CASES.yaml` at `996852a` (and at superseded `cb1ac1f`) | sha256 `e84efed35d297812a903516aaefdee6987c2b8876a7e8f3ee0cee136fb2e7b62`, equal to the CTO's provisional value |
| State's own declaration at `996852a` | `product-topology.yaml` `conformance.fixture_case_refs`: `urn:l9:state:fixtures:OperationConformance:1.0`, digest `e84efed3…` |
| `invariants.yaml` at `996852a` | sha256 `f6fc5abb…`, the same bytes the profiles already bind as `law_source` |
| Fixture schema | `l9.fixture-ir/v2`, admitted in semantic-foundation v3.57.0 (ADR-048, `.github` main `f2e8d0a`, #391); consumed by K2, l9-conformance#25 |

Diff between the old set (`354a177`) and the new one: the header comment, `schema`, the case
`state.create.transport_idempotency_key_must_match_operation` (now `executable`, with
`when.context.idempotency_key`, `blocked_by` removed), and `unresolved: []`. The `law_index` is
unchanged, so every obligation, class assignment and law reference in the four profiles stays as
it is.

## Change

In each of `fixture-profile-authoritative-state-{core,capability,runtime,adapter}-1.yaml`:

- `product_fixture_sets.sets[0]`: `revision` becomes `31715f0…` (#37's merge commit) and `digest` becomes
  `e84efed3…`. `product_status` stays `candidate_pending_fixture_ir_admission`: State's status is
  recorded, not promoted.
- `obligation_source`: `Quantum-L9/l9-wip@da3f4bcb` becomes `Quantum-L9/l9-state@31715f0`, with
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

## HELD (lifted)

This PR was held until `l9.fixture-ir/v2` was admitted and S1 (l9-state#37) landed. Both have
happened: v3.57.0 is admitted (`.github` main `f2e8d0a`, #391), and #37 merged at `31715f0`.
Foundation's G8 apply is Foundation's, not this PR's; `check` below is its pre-validation.

## Revision pin

The profiles pinned l9-state#37's head `996852a`. #37 merged as `31715f0` (CTO ASSIGN
2026-12-17), so the revision is re-pinned to that merge commit on main. There
`fixtures/conformance/STATE_FIXTURE_CASES.yaml` is still sha256 `e84efed3…`, `invariants.yaml` is
still `f6fc5abb…`, and `product-topology.yaml` still declares `e84efed3…`, so only the revision
moves. G8 pins the revision that is actually on main.

## Foundation `admit-profiles check` against this PR (B10 pre-validation)

Run of Foundation's own tool, `ops/admit-profiles.py check`, at `Quantum-L9/.github` main
`56e0bb2570e32f45c9df3828348212e1e48f4dcd` (v3.57.0 admitted at `f2e8d0a` is an ancestor):

| Input | Value |
|---|---|
| Tool | `ops/admit-profiles.py`, sha256 `f8a41c4ea1f124b2d96a9cb83f01efd90c6e3a25a8b7535319570894a9778b13` (unchanged since the earlier run), run from a `git archive` of `.github` `56e0bb2` |
| Catalog revision | `--catalog-revision 40d1b883bd7438933b9de56462992cdadb945a8d` (the re-pin commit; `git archive` at `$RUNNER_TEMP/admission/catalog`) |
| Birth requirements | `l9-semantic-compiler-engine@c45df60` `docs/evidence/realization-fidelity-w4/STATE/rehearsal-354a177/closure/birth-requirements.json`, sha256 `dd31de5715f8d33a3ca47c0d04a7c7fb363fca9b7776b69af47b631ec6e9408c` (the input `g8-consolidated-admission` §1 uses) |

**Verdict: exit 0, `status: admissible`, `product_ref: l9.state`, `gaps: []`, `present: []`, 4 admissible.**
The catalog was read from `l9_conformance/catalog/INDEX.yaml`. The JSON report (stdout,
sha256 `fb8db8b0c013a4ceee776adcde08a877259c42ecfb6b458b01e9bfcfca5017cc`) is not committed:
it is outside this PR's footprint (ADR-0052). Its `admissible` entries are the four rows below,
verbatim.

| Profile | Class | Digest (`distribution_path` `l9_conformance/catalog/…`) |
|---|---|---|
| `l9.fixture-profile/authoritative-state-core@1` | core | `sha256:71ab9ff68ba58a85205e05342c9a5b678fac2e740a2591c04d1f2b86567b80ae` |
| `l9.fixture-profile/authoritative-state-capability@1` | capability | `sha256:2d9baa1de59a041276a8b8f591fe994da7fda817062087c84e5e2ffe299f2c71` |
| `l9.fixture-profile/authoritative-state-runtime@1` | runtime | `sha256:ad842e207e60048ae939155c7ceec4e416a1169e9c115192ca31f51042d17d4b` |
| `l9.fixture-profile/authoritative-state-adapter@1` | adapter | `sha256:e60846c84105f6438e3a2911ea8c3fc62d23dc007c5df457011c48476ca5e35e` |

Superseded run (pin `996852a`, `.github` `d7a7f02`, catalog `87bf5dc0`): admissible 4/4 with
digests `327bccd0…`, `4ece51cd…`, `ec3b9bfd…`, `75ad18ce…`, report `3e7c3ee2…`.

`check` is not admission: it decides nothing (the tool's own docstring). Admission is Foundation's
`apply` and the owner's decision.

## Second re-pin (2026-12-19): State main `b0da926`

State's fixture set moved after `31715f0`: l9-state#70 (`b01a6c4`) and #72 (`0215ea2`) added four
compiler-generated cases (74 to 78 `fixture_cases`). At l9-state main
`b0da926f336e45747c9ecd8de116b5b6b3f1d734`:

| Item | Value |
|---|---|
| `fixtures/conformance/STATE_FIXTURE_CASES.yaml` | sha256 `c15f7c65137228cc8169a6ff3017b2f7ba6f803b80e612030d931005bd0b29a5`, equal to `product-topology.yaml` `conformance.fixture_case_refs[0].digest` |
| `law_index` | equal to the one at `31715f0` (31 laws; only `fixture_cases` differs) |
| `invariants.yaml` | unchanged `f6fc5abb…` |

So obligations, class assignment and law references stay as they are. In each of the four profiles
only `obligation_source.revision`, `obligation_source.law_index.sha256`,
`product_fixture_sets.sets[0].revision` and `.digest` move. `INDEX.yaml` and `SHA256SUMS` are
re-recorded from `sha256sum` of the changed files:

| Class | Old digest | New digest |
|---|---|---|
| core | `71ab9ff6…` | `fc94cd8e4eb7e2df70b76855b8e8f6618e65f16e7c086dcce68f9d6d1cf2f4bf` |
| capability | `2d9baa1d…` | `b587bf15af621baaecc8e10be7efa58de781bafa36679a743287a05438a090e4` |
| runtime | `ad842e20…` | `a9ef89c0ab5e645dd8b965e43f0de613893404a5f9b99615983dfba1857f557e` |
| adapter | `e60846c8…` | `695340a81a5c5aeb86974140b1d0e87f76fde13147e20923215c12b0629d47a1` |

The bodies are reissued under `@1` again: they are still unpublished and unadmitted
(`publication.admitted: false`; Foundation's ledger lists only `l9.fixture-profile/core@1`).
`scripts/check_catalog.py`: PASS. `tests/test_catalog.py`, `tests/test_qualifiers_static.py`,
`tests/test_runner.py`: pass.
