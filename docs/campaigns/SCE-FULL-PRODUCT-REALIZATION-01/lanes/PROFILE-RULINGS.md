# PROFILE-RULINGS: the two service profiles in the form the owner is asked to admit
Brief-SHA256: 0232a8e0d25676f89f7fbae8d241268c0a68dc2658519678c240b3a27638f140

Steps 2 and 3 of the plan in [STEP9-ADMISSION-PACKET](STEP9-ADMISSION-PACKET.md). Both profiles stay candidates. **Neither is admitted**, receipt
`@6` is not in effect, and no service can pass. Whether they are admitted is the owner's decision.

## What was written down

Each of these was decided by the compiler CTO under delegated authority (2027-01-02):

1. ADR-005 holds. C1 is decided by reading the source, and R1 to R5 by observing a run. Each profile lists the requirements it does not carry.
2. The four kinds of invalid credential the run tries are the least that is asked (`U-SERVICE-RUNTIME-3`).
3. The runtime identity is compared with the module the compiler generated from the declared identity (`U-SERVICE-RUNTIME-4`).
4. The outdated sentences are corrected.
5. The gate of receipt `@6` asks for a pin in the published catalog. [CATALOG-PIN](CATALOG-PIN.md) built that.

The two meanings were entries of `unresolved`. They are blocks with `resolves`, `statement` and `ruled_by` now, as `core@2` and `core@3` state
their rulings. `ruled_by` says who decided and when, where it said "in force when the owner accepts it".

## What changed in the two files, field by field

Both files were read before (`f1f774ca`) and after, and every value compared.

| Field | core | runtime |
| --- | --- | --- |
| `draft.statement` | changed | changed |
| `draft.relation_to_runtime` | changed | |
| `draft.relation_to_receipts` | | changed |
| `unresolved` | empty, as before | two entries gone |
| `invalid_credential_ruling`, `runtime_identity_ruling` | | new |
| `verification_class_ruling.ruled_by` | changed | changed |
| `kind_requirements_scope.statement` | changed | |
| `kind_requirements_scope.ruled_by` | changed | changed |
| `product_fixture_sets.statement` | changed | changed |

**Equal in both:** `obligations`, `obligation_source` with every cited rule, `membership` with its digests, `scope`, and the list of requirements
that are not carried. No rule, criterion or fixture changes. `l9_conformance/service/` and the criteria files are not touched by this lane. So no service is
judged otherwise than before, and nothing passes that was refused.

## Sentences that were outdated, or would have been

The bytes are fixed for good once they are admitted. So each sentence was read once with two questions: is it true today, and does it stay true?

| Where | It said | Now |
| --- | --- | --- |
| core, `relation_to_runtime` | no runtime profile exists | names the runtime profile. A service that binds the core profile alone lacks a class |
| core, `kind_requirements_scope` | the runtime profile does not exist yet | names it |
| runtime, `relation_to_receipts` | no receipt takes the evidence of a service run yet | receipt `@4` takes none and `@6` does. Whether `@6` is in effect is said by ADR-008 alone |
| both, `draft.statement` | in no ledger, and no admission requested | the ledger of `.github` alone says whether it is admitted. Otherwise an admission would have made its own subject untrue |
| both, `product_fixture_sets` | none is pinned for a service yet | the runner refuses a service without a pinned document. The index says what is pinned |

The first three are those of question 5. The other two are of the same kind and were found here. What stays is `status: candidate`,
`draft_not_admitted` and `admitted: false`. `core@2` has them as well, and the ledger counts.

**Two sentences elsewhere are outdated, and stay:**

- the criteria `l9-conformance/service-run-criteria/service@1` say that two meanings are open in the profile. This lane may not change a
  criterion. No rule reads the sentence, and the packet names it;
- the lane document CONF-RUNTIME-PROFILE says the same. It is the record of its own lane.

## The Foundation's own check

On a scratch copy of `Quantum-L9/.github` at `ea089846f427d022078d2d6db6b9d766a0adb585`, its `main` on 2027-01-02. The list of candidates was
written by hand, because no service declares the profiles. Nothing was written into `.github`.

    $ python ops/admit-profiles.py check --catalog-revision 2c8839a27253ec1cdb5d8b1b2db84f64d5ed2b8e
    {
      "admissible": [
        {
          "conformance_class": "core",
          "digest": "sha256:0fec7d854a9d870530a266b24fa0bb9ecf64a601a73021524e3d61f194dc2e79",
          "distribution_path": "l9_conformance/catalog/fixture-profile-standalone-service-core-1.yaml",
          "distribution_repository": "Quantum-L9/l9-conformance",
          "id": "l9.fixture-profile/standalone-service-core@1"
        },
        {
          "conformance_class": "runtime",
          "digest": "sha256:c82c41be843c99ed21756b654d0b12f9087e63eb419d98c97398384b56a9ba98",
          "distribution_path": "l9_conformance/catalog/fixture-profile-standalone-service-runtime-1.yaml",
          "distribution_repository": "Quantum-L9/l9-conformance",
          "id": "l9.fixture-profile/standalone-service-runtime@1"
        }
      ],
      "catalog_index": "l9_conformance/catalog/INDEX.yaml",
      "gaps": [],
      "present": [],
      "product_ref": "synthetic",
      "status": "admissible"
    }

"Admissible" means that the tool finds no gap. It admits nothing. `tests/service_law_trace.py` passes for both profiles at the same commit.

## The digests

| | Before | After |
| --- | --- | --- |
| core | `ce7f3252` | `0fec7d85` |
| runtime | `6ed1f686` | `c82c41be` |
| `INDEX.yaml` | `e2529bb6` | `1e75a624` |

They follow in `INDEX.yaml`, `SHA256SUMS`, `service_receipt/pins.py`, the report of step 8 and the packet. `pins.PUBLISHED` has the new digest of the index at its end, as the gate asks, and keeps the old one of
the index, because that catalog was published. A search for the old digests of the profiles finds this table and nothing else.

## The full run, once more

`tests/full_service_run.py run` at `8822edd5d9da99a0106f02c69b6203a493ab8ee9`. Its report replaces the earlier one in
[STEP8-FULL-RUN](STEP8-FULL-RUN.md). Compared line by line:

| Differs | Why |
| --- | --- |
| the commit, and the digests of both profiles with the commit they were read at | this lane |
| six digests: closure, both manifests, lock, evidence, receipt | they follow from the folder, the profiles and the code |
| the rule: `service@2` for `service@1`, which also asks that the catalog in the package is the newest published one | CATALOG-PIN |
| reason 8 is new: the published catalog pins no cases of this service | CATALOG-PIN |
| the attempt without the mark leaves 8 other reasons and not 7 | the same reason |

Every status of C1 and R1 to R5, both ports and both cases is the same, and so are the eight earlier reasons. As if both profiles were admitted, in
memory only, the gate keeps six reasons with the mark and five without it.

## Tests

| File | Passed | New |
| --- | --- | --- |
| `tests/test_service_runtime_profile.py`, `tests/test_service_criteria.py`, `tests/test_repo_test_paths.py` | 226 | 3 |
| `tests/test_service_receipt.py` | 196 | |
| `tests/test_service_core_profile.py`, `tests/test_full_service_run.py`, `tests/test_catalog.py` | 101 | |
| `tests/test_step9_admission_packet.py` | 8 | 1 |
| `tests/test_receipt_golden.py` | 4 | |

Two earlier tests asked for the two open entries by name. They ask for the two rulings now, and that nothing is open. `make check` and
`make validate` pass. The full suite was not run here. CI runs its own selection.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | "What changed in the two files"; `test_nothing_is_open_in_a_service_profile_and_each_ruling_says_who_decided` and `test_the_least_that_is_asked_is_what_the_run_asks` |
| **AC-2** | "Sentences that were outdated, or would have been" |
| **AC-3** | ADR-005, its status and "Decided 2027-01-02". No other ADR is changed by this lane |
| **AC-4** | "The Foundation's own check" |
| **AC-5** | "The digests"; `test_each_digest_is_the_one_of_the_file` and `scripts/check_catalog.py` |
| **AC-6** | "The full run, once more"; `compare` of the script |
| **AC-7** | the packet; `test_only_the_owner_s_questions_are_asked_of_the_owner` |
| **AC-8** | the lines at the top here, in the packet and in ADR-005; `test_it_says_first_that_nothing_is_admitted` and the two tests that each profile claims no admission |
