# CONF-NOTES: what the audits noted and nobody had repaired
Brief-SHA256: 788611e41b592e346e16c107db3089273cef6f5b08adb63a1a08b3498d572e3c

The audits of #66, #67 and #70 left seven notes open, because none gives a false pass. Each is repaired here, with a test that fails on `main`
at `8867bbf4`. No profile, fixture, criterion, catalog entry, schema or decision of an ADR changes. Receipt `@6` stays Proposed and not in
effect.

| Note | Was | Now |
| --- | --- | --- |
| #67, 1 | at its end the command also ended what a child of the caller had started meanwhile | it ends what the run started, and nothing else. See "Whose a process is" |
| #67, 2 | a status such as 0 counted as a refusal, and any exit code as an end | a number no run can write is not read, and the rules that read it stay open. See "Which numbers are possible" |
| #67, 3 | the exception of a start without a variable was bounded only when written | reading asks the same function, `coherence.built_in`. The exception of the start itself had the same gap, and R1 quoted it. It is compared as well |
| #67, 4 | three tests failed after 30 seconds under `nohup` | the tests start the command with the signal heard. The command still respects a signal its caller ignores, and a test says so |
| #70 | a receipt nested too deeply ended the run with a `RecursionError` | the run is refused: "nested too deeply to be read" |
| #66, words | a manifest that says "no port is a sign-in" was told that it does not say which one is | "the package manifest says that no port is a sign-in, which nothing here can check, so one may be and may need that proof too". The gate stays closed |
| #66, F66-2 | sign-in evidence without the tools of the run was `qualified` | `unqualified`, "the evidence lacks the tool uv", as ADR-008 section 4 says of a missing part. A run that asked a port has always found them |

## Which numbers are possible

| | Possible | Why |
| --- | --- | --- |
| status of an answer | 101 to 999 | the run asks with Python's `http.client`. It refuses a status line outside 100 to 999, and after a 100 it reads the next one |
| exit code of a process that ends by itself | 0 to 255 | Linux keeps one byte |
| exit code of a process that a signal ended | -1 to -64 | `subprocess` gives the signal as a negative number, and Linux has 64. Not -17 to -23 and -28: those signals stop a process, let it go on or do nothing |

- **What a service that leaves by its `SIGTERM` records stays accepted:** -15, or any code it chooses itself. So does -9 and every other possible
  code of a stop.
- An answer with an impossible status counts as no answer. A start or a stop with an impossible end counts as not recorded. So it can neither
  meet a rule nor break one.
- The reason names the number. It never repeats the name of an exception, because that can be any text.
- The numbers of the signals are those of Linux on x86-64 and arm64.

## Whose a process is

A process that leaves its parent, its group and its session becomes a child of the command. So does one that a child of the caller left behind,
because the command takes in every process below it that loses its parent. Nothing in the process tree tells the two apart.

What a process does not lose is its limits. So whatever the run starts gets a mark there: a random value of `RLIMIT_RTTIME`, which counts only
for a process with a realtime schedule, and is thousands of years high. The command itself has its own limit back at once. At the end it ends
only what carries the mark.

**What this does not cover:** a process of the service that detaches itself **and** changes that one limit is left running. Before, it was ended.
What does only one of the two is ended as before.

## What does not change

- **The full run of step 8, once more.** `tests/full_service_run.py run` on this code at `20613f24`, with the compiler at the same commit as in
  [STEP8-FULL-RUN](STEP8-FULL-RUN.md). Of the 100 lines of the two reports seven differ: the commit of l9-conformance, and six digests. Every
  status, reason, case and count of the gate is the same. The digests follow from the folder of the run, whose path is in the lock, and the
  evidence also names the digest of the code that wrote it.
- **The recorded receipts** of `tests/test_receipt_golden.py`.
- **The earlier assertions.** None was changed or taken out. Two edits touch what earlier tests stand on: the made-up sign-in evidence of
  `tests/service_receipt_golden.py` names its tools now, as a real one does, and two process tests start the command inside `heard`.

The digests that name the code itself do change in new documents, as with every change of the code: `code_digest` of the evidence,
`rules_digest` of a record of the service run, and the digests of `composed/` and `service_receipt/` in a receipt. That is what they are for.
Reading an earlier document does not compare them.

A receipt `@6` that was made before with `sign_in_ports: []`, or over sign-in evidence without tools, no longer verifies, because its words are
derived again. None is recorded anywhere, and `@6` is not in effect.

A receipt is read with the exceptions of the reader's Python. One that Python 3.13 added is unknown to 3.12, which then leaves the rule open.

## Tests

| File | Passed | New |
| --- | --- | --- |
| `tests/test_service_run_evidence.py` | 144 | 89 |
| `tests/test_service_run_process.py` | 19 | 3 |
| `tests/test_sign_in_run_process.py` | 15 | 2 |
| `tests/test_service_receipt.py` | 166 | 5 |
| `tests/test_composed_closure.py` | 83 | 1 |
| `tests/test_service_run.py`, `tests/test_service_run_text.py` | 173 | |
| `tests/test_sign_in.py`, `tests/test_sign_in_run.py`, `tests/test_sign_in_run_evidence.py`, `tests/test_sign_in_run_text.py`, `tests/test_service_run_audit.py` | 241 | |
| `tests/test_composed_ports.py`, `tests/test_composed_ports_audit.py`, `tests/test_composed_review.py`, `tests/test_composed_tools.py` | 264 | |
| `tests/test_service_runtime_profile.py`, `tests/test_service_core_profile.py`, `tests/test_service_criteria.py`, `tests/test_receipt_golden.py`, `tests/test_receipt_schema.py`, `tests/test_repo_test_paths.py`, `tests/test_full_service_run.py`, `tests/test_audit_l1_producer_labels.py` | 326 | |

- **On `main`:** 86 of the new tests fail on the code of `8867bbf4`. The others say what has to stay as it is, such as the code -15.
- **Under an ignored `SIGHUP`:** on `main` three of the nine cases fail after 30 seconds. Here both process files pass, 34 tests.
- `make check` passes. The full suite was not run here. CI runs its own selection.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | `test_what_a_child_of_the_caller_starts_meanwhile_is_not_ended`: a child and a daemon of the caller's child stay, and the run's own daemon is ended |
| **AC-2** | "Which numbers are possible"; `test_a_status_no_answer_has_is_none`, `test_an_exit_code_no_process_has_says_nothing`, `test_a_service_that_leaves_when_told_may_leave_with_any_code` |
| **AC-3** | `test_an_exception_is_compared_with_the_list_that_bounds_it` |
| **AC-4** | `test_a_build_ends_with_the_command_also_under_nohup`, `test_both_end_also_under_nohup`, `test_the_command_respects_a_signal_its_caller_ignores` |
| **AC-5** | `test_a_core_receipt_nested_too_deeply_refuses` |
| **AC-6** | `test_a_manifest_that_says_no_port_is_a_sign_in_is_not_told_that_it_says_nothing`, and four cases of `test_a_sign_in_document_no_run_wrote_qualifies_nothing` |
| **AC-7** | "What does not change" |
| **AC-8** | "On `main`" |
