# CONF-RECEIPT-6: receipt @6 and the birth gate of a service. DRAFT, not in effect
Brief-SHA256: 822a56589feed3ad75d3194687bc919f1826d37134ca705c977a1de7caa7168e

This is the second half of step 7 of `lanes/SERVICE-CONFORMANCE-SPEC.md` in `Quantum-L9/l9-semantic-compiler-engine`. It stands on
[CONF-RUNTIME-PROFILE](CONF-RUNTIME-PROFILE.md). What is proposed, and what the owner decides, is in
[ADR-008](../../../adr/ADR-008-receipt-6-and-the-birth-gate-of-a-service.md).

## What is added

| File | What |
| --- | --- |
| `l9_conformance/schemas/conformance-receipt-6.schema.json` | the form |
| `l9_conformance/service_receipt/facts.py` | what the closure declares, as a receipt states it, and read back from it |
| `l9_conformance/service_receipt/evidence.py` | the documents by role, and the calls of the ports |
| `l9_conformance/service_receipt/settle.py` | the status of each port and proof |
| `l9_conformance/service_receipt/receipt.py` | the one derivation, the gate and its rule, the verification |
| `l9_conformance/service_receipt/run.py` | the run |
| `l9_conformance/receipt.py`, `runner.py` | the hooks. The gate of `@4` is split in two functions and gives what it gave |
| `l9_conformance/qualifiers/` | `service_run.py` reads any evidence document by its schema, and checks a record's form |
| `tests/service_receipt_golden.py`, `tests/test_service_receipt.py` | the synthetic service and the tests |

A service gets `@6` only when its caller asks for it. The tests that stand say that a service gets `@4`, and they pass unedited.

## Found in merged code, and not repaired here

`sign_in.run_probe.judge` takes for granted that a document is one the probe wrote. The evidence schema allows more. Each of these was
`qualified`:

- no installation, or no servers;
- a port or a start recorded twice, where the first time everybody was let in;
- another operation, another store document or other adapter files than those of the closure;
- a port that could not be asked, with its starts.

Without the port it raises a `KeyError`, and with a start that answered without answers a `TypeError`. The probe writes none of these. Receipt
`@6` refuses or leaves open all of them. Those of `service/rules.py` are in the document of CONF-RUNTIME-PROFILE.

The record of port calls is checked where it is read (`ports.read_calls`). One thing was open: a call that reached a package the case did not
import. It is an error in `@6`.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | `test_a_service_keeps_receipt_4_unless_its_caller_asks`, `test_only_a_service_can_have_it`. No schema, golden file or test that existed is in the diff |
| **AC-2** | `test_it_holds_each_port_…` and `test_it_holds_the_evidence_the_lock_and_the_rule` |
| **AC-3** | `test_a_receipt_that_says_more_than_its_evidence_is_refused`, `test_a_gate_that_does_not_follow_is_refused`, `test_facts_that_do_not_fit_together_are_refused` |
| **AC-3a** | `test_an_incomplete_service_run_…`, `test_a_contradictory_service_run_…`, `test_a_closure_without_a_surface_…`, `test_a_sign_in_document_no_run_wrote_…`, `test_a_record_of_calls_that_is_not_whole_…` |
| **AC-4** | `test_every_kind_of_port_without_a_proof_…` runs an application with five ports; `test_one_proof_does_not_stand_for_another`; `test_a_port_is_never_a_pass` |
| **AC-5** | `test_a_synthetic_service_is_refused_by_exactly_that_reason`, `test_taking_the_mark_out_of_one_document_does_not_help` |
| **AC-6** | `test_no_real_service_passes_until_a_release_admits_both_profiles` |
| **AC-7** | `test_r1_to_r5_are_qualified_from_the_embedded_run_and_no_installation_is_asked` |
| **AC-8** | ADR-006 is not in the diff. ADR-008 is Proposed and not in effect |
| **AC-9** | each of 71 checks and parts of a check was taken out or turned once, and a test failed each time. One had survived at first and has its test now; a second repeated a check that stands elsewhere and was removed. The test file takes 20 seconds and stands in `REPO_TEST_FAST_PATHS` |

Two tests need more than exists. For AC-5 and AC-6 `_provider_proven` stands in for the proof of a provider that is only read, and the release
record is replaced by one that holds the profiles. The tests say so. The documents of AC-6 say "not synthetic", which is untrue.

`test_a_sign_in_that_was_really_asked` starts a PostgreSQL and is skipped where none is installed.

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

`make test-fast`: 1337 passed. `make check` and `make validate` pass.

## Not covered

- A command for it. None is offered while it is not in effect.
- A closure from the compiler itself with both profiles. The compiler takes profiles from the release it pins, and these are in none.
- The receipt of a service that another product consumes.
