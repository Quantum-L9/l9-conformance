# Lane CONF-PORT: the proof of a port that a consumed package answers (spec)

Repository: Quantum-L9/l9-conformance. Base: `origin/main` at `02bab7ca`. One pull request. Campaign
SCE-FULL-PRODUCT-REALIZATION-01, step 5 of the service conformance order; ruling SCEF-M304.

## Spec

- The composition guard records, for each case, which operations of a generated adapter started,
  raised and returned, whether that same call reached the consumed package, and the outcome it named.
  The product writes nothing. The guard makes no audited call while a case runs.
- The guard notices when its events were cleared or its tool id was taken. The result is then `error`.
- Without Python 3.12 there is no record. The port stays open and says why.
- The required proofs of a port are a list derived from what stands behind it.
- The status is `qualified`, `failed`, `error` or `unqualified`, never `pass`. The consumed package's own
  receipt is verified and matched by digest.
- Which port is the sign-in will come from the package manifest. Until then a port is `unqualified` with
  that reason.
- ADR-006 records the decision, its limits, and the planned receipt `@6` as planned.

## Not in this lane

`receipt.py`, the birth gate, the closures and every existing schema. The receipt's successor. The proofs
of a sign-in, of a store and of an effect.

## Acceptance

- [ ] Every way around the record has a test that fails when its check is taken out.
- [ ] Every existing test file is unedited and passes, run one by one. One exception, ruling SCEF-M311:
      `tests/test_composed_tools.py` lists the modules of `l9_conformance/composed/`, so that a new one
      is noticed and covered by `composed_code_digest`. `ports.py` is new and is added to that list. Its
      purpose stays, and nothing else in the file changes.
- [ ] The verdicts of all existing cases are unchanged.
- [ ] Synthetic fixtures only.

## Write paths

`l9_conformance/local_call/composition_guard.py`, `l9_conformance/composed/composition.py`,
`l9_conformance/composed/ports.py`, `l9_conformance/runner.py` (only to pass the record on),
`docs/adr/ADR-006-proof-of-a-consumed-package-port.md`, this file, the new tests, and one line each
in `Repo.mk` and `tests/test_composed_tools.py`. The audit's tests are in
`tests/test_composed_ports_audit.py`. The index `docs/adr/README.md` gets the row of ADR-006.

The findings of the audits after the merge are repaired in
[CONF-FIX-PORT](../campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes/CONF-FIX-PORT.md).
