# STATE-G5-CLOSE: STATE-BUDGET-002 qualified on the deployed State 0.1.3

Run on 2026-12-25 (UTC). It closes the two gaps STATE-G5-BIND recorded
([STATE-G5-BIND-RUN.md](STATE-G5-BIND-RUN.md), #37). That record and its receipts are unchanged.

**Result: STATE-BUDGET-002 is `qualified`** for `l9.state` at `884c0750`, node artifact manifest
`sha256:1a84a4c2…e0c3`, on runtime evidence from the production deployment of that node.

It covers State v0.1.3 only. A later release has another subject and needs its own evidence.

## Before and after

| | STATE-G5-BIND (State 0.1.0) | STATE-G5-CLOSE (State 0.1.3) |
|---|---|---|
| Closure accepted by the runner | no: fixture IR v2 against a v1 binding | yes: `l9.fixture-ir/v2` bound |
| Closure's node manifest | `b874cbba…9266` | `1a84a4c2…e0c3` |
| Deployed node's manifest, named by the evidence | `25a661e3…0298` | `1a84a4c2…e0c3` |
| Fixture-replay laws (27) | not evaluated | 27 pass |
| STATE-DOMAIN-001, STATE-PROVIDER-001, STATE-BIRTH-001 | qualified (through the B7 driver) | qualified |
| STATE-BUDGET-002 | error: different subject | **qualified** |
| `birth_passable` | no receipt | true |

`overall_verdict` stays `unresolved`, as it always does here: replay never proves the four laws whose
class is static inspection or external runtime evidence, and a qualification never changes an
obligation's verdict (README). The grade stays `candidate_authority_rehearsal`: the
authoritative-state profiles are not admitted.

## Causes and repairs

1. **Fixture IR version.** The compiler bound `schemas.fixture_ir` to v1 for a v2 fixture IR. Fixed in
   l9-semantic-compiler-engine #226, released in v0.24.0 (`289500ee`). State took it, with an authority
   lock derived again, in l9-state #136.
2. **Node identity.** State's committed `node-image/`, which the release ships, was a stale compile
   that nothing regenerated or checked. l9-state #135 made it the pinned compiler's own output and
   refuses any other in the conformance and release workflows. #138 released it as 0.1.3.

No predicate, qualifier, criterion, schema or runner code changed here: `l9_conformance/` is identical
from `7115e2e` (the STATE-G5-BIND qualifier) to `2f51afc` (this run), and the runtime-evidence
qualifier's `code_digest` is still `sha256:055102fc…ec56`.

## Identity chain

| Step | Value |
|---|---|
| Source | l9-state `884c0750abdf09f0cc01e886ca66ac94c28e41fd`, tag v0.1.3 (#138) |
| Compiler | v0.24.0 `289500ee609c9fe238d57fe72dcd2d2b06cf8192`, authority `.github` `218057b0` |
| Node manifest: closure, committed `node-image/`, evidence | `sha256:1a84a4c2bbf6c52c5b7880007e60e7ea309ebfd7003dfc2ed479be12757de0c3` |
| Image, built from `node-image/` | `ghcr.io/quantum-l9/l9-state@sha256:3df3731327417e9115c9847d6d2906f025513baf4f60439ad5c8f3bdab22ae75` |
| Deployment | l9-deploy run 51704286195, plan `sha256:f11721dd…3665`, receipt `sha256:834a9b76…da25`, `PASS` |
| Evidence | l9-deploy Fault Witness run 51704898802, `sha256:350ba94e98c267daa1547cdcb167cb0519d4f8cb536bd1bc8454b4a1a82922ce`, collected 2026-12-25T01:53:12Z to 01:53:20Z |

The witness ran in the deployed image against its own throwaway MongoDB replica set. It did not put
load on the serving node.

## Runs

All are dispatches of `.github/workflows/qualify-state.yml` at l9-conformance `2f51afc`.

| Run | Input | Result |
|---|---|---|
| [51705102499](https://github.com/Quantum-L9/l9-conformance/actions/runs/51705102499) | the evidence above | STATE-BUDGET-002 `qualified`: 258 operations, 2510 governed attempts, no finding |
| [51705208521](https://github.com/Quantum-L9/l9-conformance/actions/runs/51705208521) | the same, again | the same verdicts and evidence digests; only `emitted_at`, the JUnit record digests and the receipt's own digest differ |
| [51705175486](https://github.com/Quantum-L9/l9-conformance/actions/runs/51705175486) | stale evidence: run 50810424377, State 0.1.0 | `error`: different subject (`node_artifact_manifest_digest`, `source_revision`) |
| [51705191976](https://github.com/Quantum-L9/l9-conformance/actions/runs/51705191976) | the evidence above under another digest | `error`: bytes do not match the bound digest |
| [51619028836](https://github.com/Quantum-L9/l9-conformance/actions/runs/51619028836) | State `54a70642`, compiler v0.23.0 | refused, exit 2: fixture IR v2 against a v1 binding |

A wrong node digest alone is covered by
`tests/test_qualifiers_runtime.py::test_subject_mismatch_names_exactly_the_fields_that_differ` (#39).

## Open

- Nothing starts the witness or this workflow after a State release. Both are dispatched.
- The four authoritative-state profiles are still candidates, and State binds none (l9-state #55).
