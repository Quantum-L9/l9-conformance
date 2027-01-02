# CONF-RUNTIME-PROFILE: the runtime profile of a service
Brief-SHA256: 7d50fab5e3cb36d6159e011081aee8c8a5f2cd03a01464675f90540e00467211

This is the first half of step 7 of `lanes/SERVICE-CONFORMANCE-SPEC.md` in `Quantum-L9/l9-semantic-compiler-engine`, and the
candidate of step 8 for the class `runtime`. The decisions are in [ADR-005](../../../adr/ADR-005-service-core-profile.md).

## Before

The service run ([SVC-RUN](SVC-RUN.md)) writes evidence, and `l9_conformance/service/rules.py` derives the ends of R1 to R5 from it.
No profile, criteria or qualifier read them.

## What is added

| File | What |
| --- | --- |
| `l9_conformance/catalog/fixture-profile-standalone-service-runtime-1.yaml` | the profile, a candidate with five obligations |
| `l9_conformance/catalog/fixtures/standalone-service-requires-runtime.yaml` | its fixture |
| `l9_conformance/qualifiers/criteria/service-run-service-1.yaml` | which rule judges which law |
| `l9_conformance/qualifiers/service_run.py` | the qualifier |
| `l9_conformance/qualifiers/runtime_evidence.py` | one word: a document nested too deep to read is an error, and no longer a crash |
| `l9_conformance/catalog/INDEX.yaml`, `SHA256SUMS` | one entry, two digests |
| `tests/service_law_trace.py` | traces both service profiles |
| `tests/test_service_runtime_profile.py` | the tests |

## The five obligations

| | Law | Also cited |
| --- | --- | --- |
| R1 | `independent_runtime` of `l9.arch-rule/product-kind-service@1` | the deployment model of the kind, and the term in the vocabulary |
| R2 | `independent_runtime_identity` of the kind | `runtime_identity` of the binding |
| R3 | `independent_health_and_readiness` of the kind | `health`, `readiness` and `process_entrypoint` of the binding |
| R4 | `declared_operated_endpoint` of the kind | the binding's rule on the routed surfaces |
| R5 | the binding's rule on a surface that does not meet the authentication boundary | `authentication_boundary` of the binding |

The law of R1 is the architecture rule, because the kind states its deployment model as one value, and `scripts/check_catalog.py`
traces an obligation to an entry of a list. The value is cited beside it.

Two meanings are open and stand under `unresolved`: what makes a credential invalid, and which statement of the runtime identity is
compared.

## From an end to a status

| The evidence | Status |
| --- | --- |
| the rule is met | `qualified` |
| it is broken | `failed`, with every finding |
| it is not decidable | `unqualified`, with every reason. The rule is not listed as judged |
| there is none, it is not bound, or it lacks a part a run always writes | `unqualified`, all five |
| the closure declares no surface | `unqualified` where the rule would be met |
| it cannot be read, is about another closure, says two things about one fact, or names a request the bound suite does not hold | `error`, all five |

Every record repeats whether the service is synthetic, as soon as the document could be read. It also holds the digest of `rules.py`
and `declared.py`, because the digest of the qualifiers does not cover them.

## Found in merged code, and not repaired here

`rules.judge` takes for granted that a document is one the run wrote. The evidence schema allows more. Each of these had five times `met`:

- the installation is `null`;
- one question is recorded twice, and the first time a stranger was answered 200;
- no valid request is named, although one was answered;
- the closure declares no surface.

With `null` for the start, `/health`, `/ready` or the stop it raises a `TypeError`. The run itself writes none of these documents. Only the
closure without a surface can reach it, because `declared.load` accepts one. The qualifier refuses or leaves open all of them.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | `test_the_profile_is_a_candidate_with_five_obligations_and_claims_no_admission`, and `tests/service_law_trace.py --law-root <checkout of d0078430>`: PASS for both profiles. CI has no checkout of the law, so this is run by hand; its logic is tested on a synthetic one |
| **AC-2** | the same trace: the four lists of the core profile, and the list of the architecture rule |
| **AC-3** | `test_every_end_of_a_rule_has_its_status` with each fact of `tests/test_service_run.py` that ends one rule; `test_the_ends_are_those_of_the_service_rules`; `test_unreadable_evidence_is_an_error`, `test_evidence_of_another_closure_is_an_error` |
| **AC-4** | `test_the_conforming_service_has_five_qualified` and `test_a_broken_version_fails_exactly_its_obligation`, six real runs; `test_no_evidence_…`, `test_a_document_that_lacks_a_part_…` and `test_a_run_that_could_not_go_on_…` |
| **AC-5** | no existing schema, profile, fixture, criteria file, receipt or test is in the diff, and `receipt.py` is not either. `test_under_receipt_4_the_five_stay_open_and_the_gate_closed` compares the reasons: two go, five come |
| **AC-6** | `test_every_record_says_whether_the_service_is_synthetic`, for a record of every status |
| **AC-7** | each of 53 checks and parts of a check in `service_run.py`, `load_bound` and the trace was taken out or turned once, and a test failed each time. Five had survived at first; each has its test now. The test file takes 15 seconds and stands in `REPO_TEST_FAST_PATHS` |

Every service here is synthetic and says so.

## Run by hand

CI's fast list does not hold these files. Each was run once on the final code:

| File | Result |
| --- | --- |
| `tests/test_closure.py` | 90 passed |
| `tests/test_closure_data_files.py` | 15 passed |
| `tests/test_packaging.py` | 19 passed |
| `tests/test_qualifiers_runtime.py` | 42 passed |
| `tests/test_qualifiers_static.py` | 61 passed |
| `tests/test_receipt_golden.py` | 4 passed |

`make test-fast`: 1251 passed. `make check` and `make validate` pass.

## Not covered

- A receipt. Under `@4` the five stay `unqualified`, with the detail "publishes no service criteria", which is about installation
  evidence. The text is part of recorded receipts and was left alone. The receipt that takes this evidence is the second half of step 7.
- Checking a record again from a receipt alone. What such a receipt holds is not decided.
- A closure from the compiler itself with this profile. The compiler takes profiles from the release it pins, and this one is in none.
