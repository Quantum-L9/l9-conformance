# CONV-STATE-12-10 lane B7 — CONF-G5RUN (spec and verdict record)

Campaign: CONV-STATE-12-10 (Convergence Day 2026-12-10, P0 #1: State as the first fully qualified Node).
Repo: Quantum-L9/l9-conformance. Base: `main` @ `04cea05` (includes #18 at `ed94d755`). One PR.
Operator mandate: architecture frozen, no new features, configuration before construction.
Consumer: lane B6 (State qualification bundle) reads the verdict receipts below.

## Brief (restated)

- Take l9-state `main` after its successor merge wave: `af7e1bd` (#15–#22, #24 merged), as the CTO directed.
  #23 merged later as `27fa6d38`. It adds only the two runtime-evidence documents, so `af7e1bd` stays the
  subject of record.
- Run the existing G4 static-inspection qualifier and G5 runtime-evidence qualifier exactly as
  l9-conformance documents them (README "Qualification of open evidence obligations";
  `docs/lanes/SCE-UNBLOCK-01-G4-static-qualifier.md`, `docs/lanes/SCE-UNBLOCK-01-G5-runtime-qualifier.md`).
- Feed G5 the bound State evidence (`state-evidence-binding.yaml`): the replica-set evidence of l9-state
  #18, and the failover/ExecutionBudget evidence of #22/#23 (`sha256:e386f8d4…b404`, `sha256:486c6339…9e41`).
- Record each obligation's verdict with the input digests and the qualifier version. STATE-BUDGET-002
  stays an explicit non-pass until a deploy emits runtime-evidence@1. A missing input never passes.
- Configuration and fixtures only. No new qualifier code.

## Subject and inputs

| Input | Coordinate | Digest |
|---|---|---|
| l9-state | `main` @ `af7e1bd948aa12c048d16eb8f9e291a611c61dd3` (after #24) | `git archive`; never written |
| State fixture IR (law_index) | `fixtures/conformance/STATE_FIXTURE_CASES.yaml` | `sha256:90e55346…b1e8` (= `product-topology.yaml` `fixture_case_refs[0].digest`; unchanged since `354a177`) |
| Qualifier | l9-conformance `04cea05cb4dbbc24dc128921177518bd647511c7`, package unchanged by this PR | runner `code_digest` `sha256:00d55fd5…b68a`; qualifier `code_digest` `sha256:055102fc…ec56`; runtime-evidence@1 schema `sha256:96d327a2…08e2` |
| #23 budget-1000ms | `docs/campaigns/state-first/OPQ/evidence/state-budget-002/runtime-evidence.budget-1000ms.json`, bound at #23 head `4d609630` and re-pinned to State `main` @ `27fa6d38` (#23 merge; same bytes) | `sha256:e386f8d429f71f055fd602586bb9897ce7c3f044d42fc3dc0031d4f633c9b404` |
| #23 budget-5000ms | same directory, `runtime-evidence.budget-5000ms.json` | `sha256:486c6339c5b5c9dc5faa0db8d847e179e2281d16ccd7aeb9c1a7abf787a69e41` |
| #18 replica-set | `docs/campaigns/state-first/S-RSET/evidence/after.junit.xml` @ State `main` | `sha256:19db0053de74bce423f30f0c89500261bf48022bdd3e8d38cc9895f780eff49c` |

## Two runs, one result

**Run A, the documented runner path.** l9-semantic-compiler-engine `tools/g1d_state_witness.sh`
(State `af7e1bd`, compiler `c45df60`, runner venv: Python 3.13, l9-conformance `04cea05`, State's runtime
dependencies, pytest 9.1.1). Then, in a copy of its work directory per binding,
`l9-conformance-run --qualify --timeout 60`, plus `--runtime-evidence-digest sha256:<hex>` with the document
as `runtime-evidence.json` when evidence is bound. Each run emits one `l9-conformance/conformance-receipt@2`.

**Run B, the frozen compiler.** Published compiler v0.20.0 (`7d14ca7`) refuses `birth-closure` on State
`main`: `harness_surface: $.schema: expected const 'l9.harness-surface/v1'`. State has declared
harness-surface v2 since l9-state #19. So `l9-semantic-compiler node-build` @ `7d14ca7` built the node artifact
(manifest `sha256:6a51f106…c027`), and [`B7/run_qualifiers.py`](B7/run_qualifiers.py) called the unchanged
qualifiers on it the way `runner.qualify` calls them. That script is a driver only: it adds no criterion, rule
or status. Output:
[`B7/receipts/frozen-compiler-0.20.0-node-build.qualification-run.json`](B7/receipts/frozen-compiler-0.20.0-node-build.qualification-run.json).

Every qualification `evidence_digest` is byte-identical between Run A and Run B. The verdicts do not depend
on which compiler built the node.

Compiler `c45df60` is l9-semantic-compiler-engine `main`, past tag v0.20.0. It still reports version
`0.20.0` in the closure, and it reads harness-surface v2. Whether B6 may consume a closure built from it is a
CTO-QUESTION (release identity is reserved to the operator).

## Verdicts

Run A receipts (State `af7e1bd`, node artifact manifest `sha256:29db3203…e2ea`, closure `sha256:7895dff2…a7d`,
conformance IR `sha256:83c4ac03…adb2`, fixture IR `sha256:f7b521b3…9e00`, Quantum-L9/.github `575ed15e`,
not admitted):

| Binding | Receipt identity | File |
|---|---|---|
| none | `sha256:306e57db…dc7d` | [`B7/receipts/run-a-none.receipt.json`](B7/receipts/run-a-none.receipt.json) |
| #23 budget-1000ms | `sha256:2ea4aecf…185e` | [`B7/receipts/run-a-state-23-budget-1000ms.receipt.json`](B7/receipts/run-a-state-23-budget-1000ms.receipt.json) |
| #23 budget-5000ms | `sha256:04ab9476…5811` | [`B7/receipts/run-a-state-23-budget-5000ms.receipt.json`](B7/receipts/run-a-state-23-budget-5000ms.receipt.json) |
| #18 replica-set | `sha256:3f9efcfc…8322` | [`B7/receipts/run-a-state-18-replica-set.receipt.json`](B7/receipts/run-a-state-18-replica-set.receipt.json) |

Full identities and file digests are in [`B7/receipts/SHA256SUMS`](B7/receipts/SHA256SUMS). Each Run A
receipt passes `l9_conformance.receipt.verify_qualifications` against the closure's node and fixture IR, and,
where evidence is bound, against the bound evidence file. That call re-validates the schema and re-executes
the qualifiers.

### G4 static inspection (every receipt above)

| Obligation | Status | Detail | evidence_digest |
|---|---|---|---|
| obl.STATE-DOMAIN-001 | qualified | 1 rule(s) executed over 18 bound file(s); no finding | `sha256:c9567608…c838` |
| obl.STATE-PROVIDER-001 | qualified | 2 rule(s) executed over 18 bound file(s); no finding | `sha256:bb59ef34…c557` |
| obl.STATE-BIRTH-001 | qualified | 3 rule(s) executed over 22 bound file(s); no finding | `sha256:9b2b14bd…40b1` |

The evidence digests equal the #17 run against `354a177`: the inspected `src/l9_state` sources did not change
in a way the criteria see. A qualification is evidence only. Each obligation's `verdict` stays `unresolved`,
as conformance_ir requires.

### G5 runtime evidence, STATE-BUDGET-002 (verbatim)

| Binding | Status | Detail | evidence_digest |
|---|---|---|---|
| none | unqualified | no runtime evidence input is bound to the run | `sha256:7c4b60b3…3a16` |
| #23 budget-1000ms, bound | error | runtime evidence is about a different subject (node_artifact_manifest_digest, source_revision) | `sha256:045ac356…93a1` |
| #23 budget-5000ms, bound | error | runtime evidence is about a different subject (node_artifact_manifest_digest, source_revision) | `sha256:2c933f55…d08d` |
| #18 replica-set JUnit, bound | error | runtime evidence is not JSON: JSONDecodeError | `sha256:ef8ec2da…6616` |

**STATE-BUDGET-002 is a non-pass for State `main` under every binding.** The #23 documents name subject
`354a177` / `sha256:a4c7118d…4902` (SCE-S-LOAD-SPEC.md: a compiler-7d14ca7 closure of `354a177`), not State
`main`. G5 judges evidence only against the run's own subject. It never adopts the subject the evidence names,
because the system under test does not define what it is judged against. Independently of the subject, the
#23 documents come from `producer.kind: load_test` on a local three-member replica set. Under ruling SU-M13
that is never runtime evidence for STATE-BUDGET-002. The obligation qualifies only when a deployed l9-state
emits runtime-evidence@1 for the subject under judgment, and that deploy is reserved to the operator.

### Whole receipt (Run A, every binding)

Obligations: 24 pass, 7 unresolved, 0 fail, 0 error; `overall_verdict: unresolved`; `birth_passable: false`.
Birth-gate reasons: `obl.STATE-IDEMP-001`, `obl.STATE-GATE-001` and `obl.STATE-PROBLEM-001` are unresolved under a
fixture_replay law (the G3 case). With evidence bound, the gate also lists
`obl.STATE-BUDGET-002: qualification error`.

## Acceptance blockers removed

- B6 has a digest-bound G4/G5 verdict for State `main` after the merge wave. Before this lane, the only G4/G5
  record was for `354a177` (#17).
- The #22/#23 ExecutionBudget evidence is bound by digest, and its G5 outcome is recorded. A reader cannot
  read a pass into it: it is `error` against State `main`, and SU-M13 rules it inadmissible.

## Decision record (L9-AUTONOMY-001, CTO DIRECTIVE B7)

- **Two runs.** Run A follows the documented path end to end. Run B shows that the frozen compiler gives the
  same qualification evidence. Neither run changes qualifier code, criteria or schema.
- **No self-subject probe.** I did not judge the #23 documents against the subject they name. That would let the
  evidence define its own subject. A frozen-0.20.0 `node-build` of `354a177` yields manifest `sha256:2cc97a20…5261`,
  not `a4c7118d…` (that value came from a `birth-closure`), so the evidence's declared subject is not
  reproducible from the frozen `node-build`.
- **The binding was updated, not rewritten.** `state-evidence-binding.yaml` keeps B4's entries as recorded
  at their heads. It gains the #23 documents and the B7 results against State `main`.
- **No qualifier defect found.** G5 accepts `producer.kind: load_test` by design. The schema lists it, and the
  lane spec says "the producer is recorded, not trusted". SU-M13 is enforced where evidence is bound. This
  record binds the #23 documents only to show their outcome, never as admitted evidence.

## Non-goals

Any change to the G4/G5 code, criteria or schema. Any change to l9-state or to Quantum-L9/.github. A deploy.
Fabricating runtime evidence. A compiler release.
