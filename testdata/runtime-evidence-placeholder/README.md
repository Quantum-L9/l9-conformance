# PLACEHOLDER runtime evidence. NOT QUALIFICATION EVIDENCE.

`PLACEHOLDER.runtime-evidence.af7e1bd.budget-5000ms.json` (sha256
`87550200183e4d439bca18157cfa1b7843ccb964bc9a26f9155924b4ed4fbaee`) exists only for the
CONF-G5-DRYRUN regression test (`tests/test_qualifiers_runtime.py`, section "CONF-G5-DRYRUN"). It
proves that the G5 runtime-evidence binding path accepts the shape State's #35 witness emits. It
is never bound as evidence for STATE-BUDGET-002 or for any qualification. The regression test
fails if any binding or receipt under `docs/` cites its digest.

| Field | Value |
|---|---|
| Producer | l9-state `06724437` `tests/test_state_budget_witness.py` (#35, merged), driven by `docs/campaigns/CONV-STATE-12-10/G5-DRYRUN/produce_placeholder_evidence.py` |
| Database | a LOCAL single-node replica set (`mongo:7.0 --replSet rs0`). No deployment, no l9-deploy receipt, no running image, no installed-bytes check. |
| `producer.id` | starts with `PLACEHOLDER G5-DRYRUN NOT-QUALIFICATION-EVIDENCE` |
| Subject (placeholder) | the last qualified State run (B7 Run A): `l9.state`, `af7e1bd948aa12c048d16eb8f9e291a611c61dd3`, `sha256:29db32034deaa2a222c2e39dac25cf326b3c585e40f21a01eb81e9011ff3e2ea` |
| Measured code | `src/l9_state` at `06724437`, which has no diff to `af7e1bd` |
| Budget | 5000 ms per operation |
| Observed attempt kinds | `transaction_retry` 1401, `commit_attempt` 171 (171 operations). `provider_retry` and `reconciliation` were not observed. |

A `qualified` outcome over this document attests only the observed kinds (criteria `limitations`),
and only for a placeholder: it is never a pass, and never qualification of State.
