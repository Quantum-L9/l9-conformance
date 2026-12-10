# CONV-STATE-12-10 lane B4 — CONF-G5 (spec)

Campaign: CONV-STATE-12-10 (Convergence Day 2026-12-10, P0 #1: State as the first fully qualified Node).
Repo: Quantum-L9/l9-conformance. Base: `main` @ `33d16d3`. One PR for the evidence work, separate from #3.
Operator mandate: architecture frozen, no new features, configuration before construction.

## 1. l9-conformance #3 (auto-seed governance templates)

Green, not superseded. Head `b05bb4913ade2588ec5552851ae204bf325e370c`: every check is green (CodeQL,
SonarCloud, `pr / body`, `pr / gates`, `Analyze (central Core)`, `Analyze (python)` ×2; `issue` skipped
because its event did not fire), `mergeable_state: clean`. Main carries no `.github/` tree, so nothing
supersedes it. Its one review thread (fork PRs and the PR-body write) was answered and resolved: the pinned
callee `Quantum-L9/.github/.github/workflows/governance-pr.yml@02ea092a`, lines 152-158, already turns a
fork's 403/404 into a non-failing `BLOCKED_PERMISSION` warning. No change to #3.

## 2. State evidence through G5

Governing: `docs/lanes/SCE-UNBLOCK-01-G5-runtime-qualifier.md` (ruling SU-M13, master SU5=A). G5 judges one
law, STATE-BUDGET-002, only from an `l9-conformance/runtime-evidence@1` document produced by a deployed
l9-state. A CI, fixture or local run is never that evidence. G5 code, criteria and schema are unchanged.

Binding: [`state-evidence-binding.yaml`](state-evidence-binding.yaml) names each piece of State evidence by
coordinate and sha256, and records how G5 treats it.

| Evidence | Obligations | G5 result |
|---|---|---|
| none bound | STATE-BUDGET-002 | `unqualified`: no runtime evidence input is bound to the run |
| l9-state #18 @`4e4ff76` `after.junit.xml` (`sha256:19db0053…f49c`), bound | MONGODB_RUNTIME 1-5, 7-10 | `error`: runtime evidence is not JSON |
| the same file, unbound | same | `unqualified`: present but unbound; not read |
| l9-state #22 @`9c9db29` JUnit (`sha256:57c23dee…2cef`, not committed) | MONGODB_RUNTIME 6 | `error`: runtime evidence file is missing |

So G5 reports no PASS for State today. STATE-BUDGET-002 is the only obligation it covers, and it is
`unqualified`. The ten MONGODB_RUNTIME obligations are outside G5 (`covered_by_g5: false`). No missing input
defaults to pass.

The one step that would make STATE-BUDGET-002 judgeable is a deployed l9-state emitting a
runtime-evidence@1 document. Deploy is operator-reserved (CTO-BLOCKER).

Run (G5 qualifier of this tree, `l9_conformance.qualifiers.runtime_evidence.load_input` +
`qualify_obligation`, obligation `obl.STATE-BUDGET-002`, product `l9.state`, source revision `354a177`):
one call per binding above; output reproduced in the table verbatim.

## 3. G8 ownership map (Quantum-L9/.github #351 @ `01ffb83ec2`)

| Item | Owner | Disposition |
|---|---|---|
| U-AS-{CORE,CAPABILITY,RUNTIME,ADAPTER}-2 `class_assignment` | l9-conformance | Fixed here. Route 1a: `.github@55eb7aa semantics/node_archetypes.yaml` names the authoritative-state archetype's `conformance_classes` but assigns no requirement to a class, so the requirements are recorded as outside the class profile's scope (`archetype_requirements_scope`), neither verified nor waived. |
| U-AS-*-3 `product_fixture_sets` | l9-conformance | Fixed here. Bound to State's own declaration, `product-topology.yaml` `conformance.fixture_case_refs` at l9-state `354a177` (`sha256:90e55346…b1e8`), the same bytes as each profile's `obligation_source.law_index`. The product's `candidate_pending_fixture_ir_admission` status is recorded, not promoted. |
| INDEX digests and `SHA256SUMS` | l9-conformance | Updated with the reissued bodies. |
| `semantics/projection_profiles.yaml:113` `distribution_path` of `l9.fixture-profile/core@1` | .github | CTO-QUESTION: `catalog/…` to `l9_conformance/catalog/fixture-profile-core-1.yaml`. |
| #344 registration entries and the release number | .github | CTO-QUESTION: regenerate from `admit-profiles.py apply` at this lane's merge sha, with the new digests below. |
| factory pins (`activation.pin.json`, `birth_conformance.py`, `semantic-compiler.pin.json`) | l9-repo-template | CTO-QUESTION (outside the campaign set). |

Reissued digests (same `@1` ids; the candidates are neither published nor admitted, so AGENTS.md's
published-bytes immutability does not apply, and l9-state's decided identities stay valid):

| Profile | Before | After |
|---|---|---|
| authoritative-state-core@1 | `123cb658…99cc` | `f7bb8d7c…5737` |
| authoritative-state-capability@1 | `7f43d1db…bed9` | `e5cff395…1869` |
| authoritative-state-runtime@1 | `657cf994…0ce9` | `cdd05004…79b4` |
| authoritative-state-adapter@1 | `98d37fe9…1785` | `43dbf28c…b31f` |

Check: `.github#351` `ops/admit-profiles.py check` with State's recorded birth requirements
(compiler `c45df60` rehearsal, `sha256:dd31de57…408c`) and this catalog: exit 0, all four `admissible`.
Before: exit 1, eight `underspecified`.

## Acceptance blockers removed

- G8 admission: the eight Unknowns that kept `admit-profiles.py check` at exit 1.
- G5 for State: an explicit, digest-bound record that State's current evidence leaves STATE-BUDGET-002
  `unqualified` and the storage obligations outside G5, so no consumer can read a pass into it.

## Write paths

`l9_conformance/catalog/fixture-profile-authoritative-state-*-1.yaml`, `l9_conformance/catalog/INDEX.yaml`,
`SHA256SUMS`, `docs/campaigns/CONV-STATE-12-10/**`, and `tests/test_catalog.py:71-77`
(`test_profiles_record_unknowns_not_law`), per CTO DIRECTIVE (master ruling Route 1a, CTO-Foundation): the test
asserted the Unknowns this lane resolves. It now asserts that none remains, that each profile records the
scope ruling with its basis, and that the product fixture set is the law_index the profile already binds.

## Decision record (operator ACTIVE AUTONOMY DIRECTIVE, 2026-12-10)

Resolved without escalating, from evidence:

- #3's single review thread: answered from the pinned callee's source; no change. A guard in the caller
  would have diverged from the managed template.
- @1 reissue, not @2: the four bodies are `status: candidate` and `admitted: false`. AGENTS.md's
  immutability covers published bytes. Keeping @1 leaves l9-state's decided profile identities
  (`product-topology.yaml` `decided_profile_identities`) valid.
- `product_fixture_sets`: read independently from l9-state `354a177`. The file hashes to the declared
  digest, which equals each profile's `law_index` digest. The product's candidate status is recorded
  as `product_status`, never promoted (L9-PROMOTION-001).
- The G5 State binding as configuration: a YAML record plus a run of the unchanged qualifier, with no
  new criteria, schema, receipt or module.
- No fresh `birth-closure` re-run: compiler 0.20.0 refuses State `354a177` at the product gate, whether
  run with the engine's authority (`575ed15`) or State's own lock (`dcd9d00`). STATE-BUDGET-002's G5
  status depends only on the evidence input, which is the same in every run. The #17 re-run already
  records it as `unqualified`.

Escalations that turned out unnecessary:

- B3's spec section for #22. Whatever it says, ruling SU-M13 makes a local replica-set run inadmissible as
  G5 evidence, and #22's own spec says it measures no ExecutionBudget timing.
- The `tests/test_catalog.py` question. The CTO directive later settled it. The test only encoded the
  Unknowns this lane exists to resolve.

Constraints that were ambiguous in the brief:

- "G5 ... reports PASS for the obligations it covers": G5 covers one law, STATE-BUDGET-002, and that law
  cannot pass on a local run. The outcome is an explicit non-pass, not a PASS.
- "separate from the G5 evidence work if they diverge": they did not diverge (both are configuration and
  docs), so they remain one PR, as the brief said.

Escalated (reserved authority or outside the lane): the operator-reserved deploy that would produce
runtime-evidence@1. The `.github` items in section 3. The l9-repo-template pins.

## Non-goals

Any G5 code, criteria or schema change. Any Quantum-L9/.github or l9-state change. Deploy. Fabricating
runtime evidence.
