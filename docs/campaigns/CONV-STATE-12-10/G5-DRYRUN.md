# CONF-G5-DRYRUN: the runtime-evidence binding path, end to end, with a PLACEHOLDER subject

Lane CONF-G5-DRYRUN (CTO ASSIGN). Repo: Quantum-L9/l9-conformance, branched from `main` @ `0ef0b96`. One
PR. Architecture frozen; no qualifier code change.

**Nothing in this lane is qualification evidence.** Every document and run here is a PLACEHOLDER dry
run. STATE-BUDGET-002 (obligation 8) qualifies only on runtime-evidence@1 from a deployed l9-state,
emitted by `tests/test_state_budget_witness.py::test_deployed_state_budget_witness` with its l9-deploy
receipt bindings (SU-M13, B7).

## Why

This lane removes the risk that the G5 binding path refuses the witness's document shape at
qualification time. The deployed witness (l9-state #35) emits exactly this shape, so a refusal then
would waste a deploy.

## Spec (from the brief)

- Produce a runtime-evidence@1 document locally with State's existing #35 witness against a local
  replica set. Its subject is an explicitly labelled PLACEHOLDER equal to a real qualification run's
  subject (the last qualified State run).
- Run the qualifier the documented way, `l9-conformance-run --qualify --runtime-evidence-digest
  sha256:<hex>` with the file at `<work>/runtime-evidence.json`
  (`docs/lanes/SCE-UNBLOCK-01-G5-runtime-qualifier.md:63-68`). Record the STATE-BUDGET-002 verdict and
  the receipt@2 `governing_coordinates.runtime_evidence`.
- Negative cases: subject mismatch, missing digest binding, two `laws[]` entries for one law, no
  governed attempt.
- A regression test over a checked-in, labelled placeholder document that is never bound as evidence.
- Report exactly which attempt kinds were observed (criteria `limitations`, lines 23-25).

## Producing the placeholder

| Item | Value |
|---|---|
| Witness | l9-state `06724437a98e382963f28e313ca4dff399cce5dc` (#35 merge), `tests/test_state_budget_witness.py` plus `tests/test_mongodb_failover_load.py`, unchanged, imported by [`G5-DRYRUN/produce_placeholder_evidence.py`](G5-DRYRUN/produce_placeholder_evidence.py) |
| What the driver reuses | the witness's `subject`, `evidence_document`, `BudgetMeter`, `Worker`, command listener and store instrumentation. No fault injection; the commit count and deadline are the witness's. |
| What it skips, and why that makes the output a placeholder | the deploy bindings: the l9-deploy receipt PASS, the running image, and the installed bytes against the manifest. A local replica set is not a deployment. |
| Database | local single-node replica set, `docker run mongo:7.0 --replSet rs0` (container `g5rs`, removed afterwards), database `l9_state_g5_dryrun` |
| Measured code | `src/l9_state` at `06724437`. `git diff af7e1bd 06724437 -- src/ tests/test_mongodb_failover_load.py` is empty, so these are the subject's bytes. |
| Placeholder subject | B7 Run A: `l9.state`, `af7e1bd948aa12c048d16eb8f9e291a611c61dd3`, `sha256:29db32034deaa2a222c2e39dac25cf326b3c585e40f21a01eb81e9011ff3e2ea` |
| `producer` | `kind: other_external_runtime` (the witness's constant); `id` begins `PLACEHOLDER G5-DRYRUN NOT-QUALIFICATION-EVIDENCE` |
| Budget | 5000 ms |
| Output | [`testdata/runtime-evidence-placeholder/PLACEHOLDER.runtime-evidence.af7e1bd.budget-5000ms.json`](../../../testdata/runtime-evidence-placeholder/PLACEHOLDER.runtime-evidence.af7e1bd.budget-5000ms.json), sha256 `87550200183e4d439bca18157cfa1b7843ccb964bc9a26f9155924b4ed4fbaee` |

### Attempt kinds observed (criteria lines 23-25: "qualified" attests only these)

| Kind | Attempts |
|---|---|
| `transaction_retry` | 1401 |
| `commit_attempt` | 171 |
| `provider_retry` | **0, not observed** |
| `reconciliation` | **0, not observed** |

There were 171 operations and 1572 governed attempts, and the witness reported 0 overruns. Without fault
injection, a local single-node replica set never drives provider retries or reconciliation. Any
qualification over this shape therefore says nothing about those two kinds.

## The documented CLI path (positive)

The work directory is the B7 Run A one, rebuilt exactly with the compiler's own
`tools/g1d_state_witness.sh` (l9-semantic-compiler-engine `c45df60`, State `af7e1bd`, runner venv Python
3.13, l9-conformance `main` @ `0ef0b96`). The rebuild reproduces B7's coordinates: closure
`sha256:7895dff2c1cb08a8b0f6d95c79abf13e444ba62678cc9cb3e2f47d36c218ea7d`, node artifact manifest
`sha256:29db3203…e2ea`. Then, in a copy of `<out>/work` with the placeholder at `runtime-evidence.json`:

    l9-conformance-run --qualify --timeout 60 \
      --runtime-evidence-digest sha256:87550200183e4d439bca18157cfa1b7843ccb964bc9a26f9155924b4ed4fbaee

Exit 1: `overall_verdict=unresolved`, `birth_passable=False`, grade `candidate_authority_rehearsal`,
receipt `l9-conformance/receipt:sha256:1afd96eb1856195a42f7ac570d063464c4032af89e542fcc050a5704b465379b`.

STATE-BUDGET-002 qualification record (verbatim):

| Field | Value |
|---|---|
| status | `qualified` |
| detail | `2 rule(s) executed over 171 observed operation(s), 1572 governed attempt(s); no finding` |
| evidence_digest | `sha256:08fab813e44c1b95f5ef31f0505f7b7420edfee9049324010d2a6e0c645c33d3` |
| qualifier | `l9-conformance/qualifier/runtime-evidence@1`, code `sha256:055102fc…ec56` (B7's), criteria `l9-conformance/runtime-evidence-criteria/authoritative-state@1` `sha256:a77c489f…fdcc` |
| obligation verdict | `unresolved`. External runtime evidence is never a pass through fixture replay. |

receipt@2 `governing_coordinates.runtime_evidence`:

```json
{
  "bound_digest": "sha256:87550200183e4d439bca18157cfa1b7843ccb964bc9a26f9155924b4ed4fbaee",
  "digest": "sha256:87550200183e4d439bca18157cfa1b7843ccb964bc9a26f9155924b4ed4fbaee",
  "schema_digest": "sha256:96d327a21da50dfefa3e5ea4a8c7330d98879fe324788ad00c467ef15f9e08e2",
  "schema_ref": "l9-conformance/runtime-evidence@1"
}
```

Birth gate: `birth_passable: false`. The only reasons are the three fixture_replay laws (the G3 case);
STATE-BUDGET-002 is not a reason. This placeholder receipt is not committed and is never bound.

**Result: the binding path accepts the #35 witness's document shape.** At qualification time the
remaining work is the deploy and the witness's own bindings, not the document shape.

## Negative cases

The four negatives are already covered, in CI, by unmodified tests that drive the same binding path
with synthetic documents on the checked-in compiler closure:

| Case | Documented outcome | Test |
|---|---|---|
| subject mismatch | `error`, "runtime evidence is about a different subject (…)" | `tests/test_qualifiers_runtime.py::test_evidence_about_another_subject_is_an_error` |
| missing digest binding | `unqualified`, "present but unbound (no caller digest); it was not read" | `::test_unbound_evidence_is_not_read` |
| two `laws[]` entries for one law | `error`, "holds 2 entries for STATE-BUDGET-002; refused as ambiguous" | `::test_audit_f4_duplicate_law_entry_cannot_hide_an_overrun` |
| no governed attempt | `error`, insufficient evidence | `::test_insufficient_evidence_is_an_error` |

This lane adds two placeholder-based checks. The unbound placeholder is `unqualified` and not read. The
placeholder bound to the checked-in 711da68 closure is an `error`, "different subject", so the
placeholder cannot qualify any real subject. The CLI re-run of the four negatives with edited copies
of the placeholder was not executed: the session's permission policy denied it. See the PR.

## Regression test

`tests/test_qualifiers_runtime.py`, section "CONF-G5-DRYRUN" (the module is already registered in
`Repo.mk`):

- `test_g5_dryrun_placeholder_is_labelled_and_never_bound_as_evidence`: checks the digest, the
  `PLACEHOLDER` labels, and that no `.json` or `.yaml` under `docs/` cites the placeholder's digest.
- `test_g5_dryrun_placeholder_drives_the_binding_path_to_qualified`: `load_input` with the bound digest,
  then `qualify_obligation`. The result is `qualified` with the CLI run's exact detail and
  `evidence_digest`.
- `test_g5_dryrun_placeholder_observes_only_two_governed_kinds`
- `test_g5_dryrun_placeholder_unbound_is_not_read`
- `test_g5_dryrun_placeholder_never_qualifies_another_subject`

## Non-goals

Any qualifier, criteria or schema change. Any l9-state change. A deploy. Binding the placeholder as
evidence anywhere.
