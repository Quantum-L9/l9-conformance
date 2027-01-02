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
| `l9_conformance/qualifiers/runtime_evidence.py` | a document nested too deep to read is an error, and no longer a crash. Evidence of every kind is read strictly: a name twice in one object, `NaN` and `Infinity` are errors |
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

Every record repeats whether the service is synthetic, as soon as the document could be read. It also holds the digest of `rules.py`,
`coherence.py` and `declared.py`, because the digest of the qualifiers does not cover them.

## Which facts can contradict each other

Found by going through `service/run_probe.py` and the evidence schema field by field: what does the run write here, and what else says the
same? A part that is `null` says nothing. It is missing, and contradicts nothing. Each line is an `error` for all five.

| Facts | What is checked |
| --- | --- |
| two members of one name in one object; `NaN`, `Infinity` | refused while reading, for every kind of evidence |
| two entries about one question, valid request, start without a variable, package, installed file or distribution | each is recorded once |
| `stopped` and every later part | nothing is recorded after the step it names. Only the step `server` comes after the installation |
| the outcome of the installation, its `failure`, its contents, and every later part | `installed` names no failure; `failed` has no contents and nothing after it |
| the installation, and the lock and entrypoint of the closure | without one of them the run installs nothing |
| the installed packages and the closure | none is there that the closure does not bind. Other files, or a package less, is a finding of R1 |
| the files listed and `native_files` | no more native files are listed than counted |
| the server among the distributions, the start, and the stop for want of a server | started: it is there. Stopped for want of it: it is not |
| the outcome of a start, its exit code and its exception, also without a variable | `serving`: neither. `ended`: a code from 0. `ended_by_signal`: a code below 0. `no_answer` may have either, because a start whose port was taken keeps them |
| a start that did not serve, and every later part | nothing is recorded after it |
| the status of `/health` and the identity | no identity without an answer |
| a question's surface, method and name, the closure, and the bound valid request | it is one the run asks: this method, a declared surface, a complete request, and a stranger only where the request holds a credential |
| a start without a variable, and the entrypoint | the entrypoint requires the variable |
| every valid request, asked or not, the suite and the declared surfaces | the surface is declared, and the case calls it |
| the ports and the closure | the same ports with the same suppliers |
| the subject and the closure | the same |

Two facts can also disagree where no obligation can become `qualified` by it, and these are not checked:

- the reason of a stop against its step or against the closure: a run that stopped qualifies nothing;
- the step of a failed installation against its reason: R1 is broken by either;
- a text the run would have masked (`<another>`, `<undeclared>`): any other text than the declared one is a finding;
- the route table against an answer: R4 compares each with the closure;
- a valid request of the bound suite that nobody sent: R4 and R5 stay open;
- a route that is recorded twice: it says the same twice;
- a stop that is `ended` with the exit code of a signal: a real run can record it;
- the producer and the toolchain: recorded and not judged, as the schema says. Nobody can tell from a document who wrote it.

Five documents of `tests/test_service_runtime_profile.py` contradicted themselves in this way. Each has now the facts a run records with the
one it is about, and expects what it expected before. Where `/health` is silent, R2 and R3 are both `unqualified`.

## Found in merged code, and repaired since

Repaired by [CONF-FIX-SERVICE](CONF-FIX-SERVICE.md), which says what each ends as now.

`rules.judge` took for granted that a document is one the run wrote. The evidence schema allows more. Each of these had five times `met`:

- the installation is `null`;
- one question is recorded twice, and the first time a stranger was answered 200;
- no valid request is named, although one was answered;
- the closure declares no surface.

`names_its_runtime` called R2 `broken` when `/health` gave no answer: the run then records no identity, and nothing is not the declared
product. R3 had the same silence as not decidable, and R2 has it now too.

With `null` for the start, `/health`, `/ready` or the stop it raised a `TypeError`. The run itself writes none of these documents. Only the
closure without a surface can reach it, because `declared.load` accepts one. The qualifier refused or left open all of them before the repair.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | `test_the_profile_is_a_candidate_with_five_obligations_and_claims_no_admission`, and `tests/service_law_trace.py --law-root <checkout of d0078430>`: PASS for both profiles. CI has no checkout of the law, so this is run by hand; its logic is tested on a synthetic one |
| **AC-2** | the same trace: the four lists of the core profile, and the list of the architecture rule |
| **AC-3** | `test_every_end_of_a_rule_has_its_status` with each fact of `tests/test_service_run.py` that ends one rule; `test_the_ends_are_those_of_the_service_rules`; `test_unreadable_evidence_is_an_error`, `test_evidence_of_another_closure_is_an_error` |
| **AC-4** | `test_the_conforming_service_has_five_qualified` and `test_a_broken_version_fails_exactly_its_obligation`, six real runs; `test_no_evidence_…`, `test_a_document_that_lacks_a_part_…` and `test_a_run_that_could_not_go_on_…` |
| **AC-5** | no existing schema, profile, fixture, criteria file, receipt or test is in the diff, and `receipt.py` is not either. `test_under_receipt_4_the_five_stay_open_and_the_gate_closed` compares the reasons: two go, five come |
| **AC-6** | `test_every_record_says_whether_the_service_is_synthetic`, for a record of every status |
| **AC-7** | each of 53 checks and parts of a check in `service_run.py`, `load_bound` and the trace was taken out or turned once, and a test failed each time. Five had survived at first; each has its test now. So did 49 checks and parts of a check added after the first audit, six of which had survived. The test file takes 15 seconds and stands in `REPO_TEST_FAST_PATHS` |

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

`make test-fast`: 1305 passed. `make check` and `make validate` pass. After these runs only the check of every valid request (F65-4) was added;
`tests/test_service_runtime_profile.py` and `tests/test_service_run.py` were run again with it: 317 passed.

## Not covered

- A receipt. Under `@4` the five stay `unqualified`, with the detail "publishes no service criteria", which is about installation
  evidence. The text is part of recorded receipts and was left alone. The receipt that takes this evidence is the second half of step 7.
- Checking a record again from a receipt alone. What such a receipt holds is not decided.
- A closure from the compiler itself with this profile. The compiler takes profiles from the release it pins, and this one is in none.
