# CONF-FIX-SERVICE: nine audit findings in the service run and the sign-in proof
Brief-SHA256: 52683886242c6b41739523677463a67d8f4b2f971c7b0321aab982d92a6b2436

The service run (#61) and the sign-in proof (#64) were audited after their merge. This lane repairs the nine findings of
the two verdicts. Every service and every sign-in named here is **synthetic**.

## What each finding was, and what holds now

| Finding | Was | Now |
| --- | --- | --- |
| F61-9 | a rule was met from evidence that lacks a part, says a fact twice or denies itself | not met. See "What can be missing or contradict" |
| F61-10 | R2 was broken when `/health` gave no answer | not decidable, as R3 is. See "A silent `/health`" |
| F61-11 | a start that failed on a port somebody held for a moment broke R1 | the launcher notes the refusal when it happens, and the start is repeated. After three times nothing is decided |
| F61-12 | a build went on after the command was told to end | every process the command started is ended with it, one that detached itself from its parent as well, and it waits until they are gone |
| F61-13, F64-3 | a text of the service reached the evidence | see "Text in the evidence" |
| F64-1 | three sign-ins that take a little too much were `qualified` | three more questions: ended 5 seconds beyond the declared skew, valid only 600 seconds beyond it, and a list of two other audiences |
| F64-2 | `qualified` from evidence that lacks a part or denies itself | `unqualified` for what is missing, `error` for what cannot both hold, and `failed` first when a credential was let in |
| F64-4 | PostgreSQL was killed and its shared memory stayed | it is told to end, has 10 seconds, and is killed only after that. `initdb` may finish in the same time |

The token that is valid too early is made before the service starts, and comes nearer while the service is asked. So it lies
further beyond the skew than the run can last.

## A silent `/health`

`SERVICE-CONFORMANCE-SPEC.md` lets R2 fail when one of the three members "differs or is absent". That can be read in two ways: absent from
the answer, or absent because there was no answer. The first is taken here. The same document calls it "not decidable" when there is no
evidence, a fail needs a finding, and R3 has the same silence as not decidable. So an answer that names nothing breaks R2, and no answer
leaves it open.

## Three points found beside the audit

The builder of the runtime profile found three more documents of the sign-in that were `qualified`. All three were defects:

| Document | Now |
| --- | --- |
| a run that is recorded as stopped and has answers | `unqualified` |
| tokens told apart although nobody read the keys of the issuer | `error` |
| a start that answered and was ended by an exception | `error` |

## What can be missing or contradict

`l9_conformance/service/coherence.py` and `l9_conformance/sign_in/coherence.py` hold these checks. What was seen to be wrong stays
wrong: a rule is `broken`, and a sign-in `failed`, before anything that is open. Of a fact that is recorded twice both records are read.
Evidence about another closure is refused, as before. Nothing else raises.

**The service run.** Each of these leaves the rules not decidable that read the fact:

| Fact | Missing | Twice | Against another fact |
| --- | --- | --- | --- |
| the whole document | a member or a value its schema asks for: all | | |
| what was installed | `null`: all. No reason for a failure: all | | installed with a failure, or not installed and started: all |
| the closure's lock | | | the closure holds none, and it was installed: all |
| the server | not among the distributions of a start: all | | |
| the start | `null`: all | | serving with an exit code or an exception: all. Ended without an exit code, or with that of a signal: R1 |
| the ports | one of the closure's: all | all | another supplier: all |
| a package, its files, a distribution | a bound package: R1 | R1 | a package nobody bound, or more files of native code than are counted: R1 |
| the stop | `null` after serving: R1 | | |
| `/health` | no answer: R2 and R3 | | an identity without an answer: R2 |
| `/ready` | no answer: R3 | | |
| a start without a variable | R3 | R3 | a variable nobody requires, or an end without an exit code of its own: R3 |
| a question | R4 or R5, as it is read there | the same | another method, a surface nobody declared, a question that is not one of a surface: the same |
| the valid request | answered, and none is named: R4 and R5 | R4 and R5 | no call of the bound suite, of another surface, or one that needs an earlier step: R4 and R5 |
| the surfaces | the closure declares none: R4 and R5 | | |
| the route table | `null`: R4 | R4 | |

**The sign-in proof.**

| Fact | Missing: `unqualified` | Cannot both hold: `error` |
| --- | --- | --- |
| the whole document | a member or a value its schema asks for | |
| a port | the evidence says nothing about it | twice, or one the closure does not let be asked |
| what was installed | `null` beside a start | a distribution twice; "as bound" with another distribution; a closure without a lock |
| the two servers | one of them beside a start | twice |
| the operation, the contract, the store document, its files | not stated beside a start | not the ones the closure binds; a contract twice |
| a start | no record | twice; answered and failed; answered without the answers |
| a stop | answers although the run, the port or the start is recorded as not having got that far | |
| the issuer | | a token signed in although it gave nobody its metadata or its keys |

What is not checked, because no rule reads it or nothing can be said: the toolchain and the producer, which are recorded and not
judged, and a locked distribution that is not installed, because a lock can hold one for another platform. Two equal names in one
object of the file are for the reader of the file: a parser keeps the last without a word, and both judges take a document that is
read already.

A reader can know less of the closure than the closure says. A receipt states no entrypoint, no supplier of a port, no request and no
behavior contract. What the reader does not know is not compared, and is no contradiction.

Two tests take every part of a whole document out, set it to `null`, say every entry twice and put seven values of another kind in its
place. None of it is met or `qualified`, and nothing raises.

## Text in the evidence (F61-13, F64-3)

The launcher's record lies beside the directory the service starts in. The service could write a line to it, and the run
took the name of an exception from there as it stood. So an address with a password, or a part of a token, could stand
in the evidence. When every text field was listed, three more ways were found, and they are closed too: the method in the
route table, the spelling of a version in `/health`, and the names, versions and paths of what was installed.

These are all fields of both documents whose text comes from the service, the installer or another program:

| Field | Who writes it | What bounds it |
| --- | --- | --- |
| `start.exception`, `without_variable[].exception`, sign-in `starts[].exception` | the launcher's record, which the service can write | the name of a built-in exception, or null |
| `start.refused`, sign-in `starts[].refused` | the same record | how often each of three known words stands there |
| `identity` | the service, in `/health` | the declared value when the answer says the same, `<another>` for any other, or null |
| `routes[]` | the launcher's file, which the service can write | a declared route as it is; otherwise a method of HTTP or `<another>`, and the path `<undeclared>`. A file of another form is null |
| sign-in `starts[].outcome` and `answers` | the asker's file, which the service can write | one word of a closed list; the names of the probe's own questions; one of three words each. A file of another form counts as not written |
| `installation.distributions[]` | the metadata of the installed packages, which the code that builds a package can write | a name that is bound or locked, and a version that is bound or locked with it; otherwise `<another>` |
| `installation.packages[].files[].path` | the same | a path of the bound files, or `<another>` |
| `installation.packages[].files[].sha256` | the probe | a digest |
| `stopped`, `installation.failure` | the probe | a step and a reason from a closed list, and a word of the bound closure. What the installer said goes to stderr only |
| `toolchain.uv`, sign-in `servers[].version` of PostgreSQL | `uv --version`, `postgres --version` | digits and dots, or `unknown` |

Statuses, exit codes, counts and times are numbers. Everything else is written by the probe from the bound closure, the
checked plan or its own environment.

## Limits

- A service that takes its own port twice is refused the second time as if somebody else held it. R1 is then not decidable.
- A server of native code does not pass the launcher's note. It is never broken for its port: with native code installed an end by
  itself is not decidable.
- A PostgreSQL that does not end within 10 seconds is killed, and its shared memory then stays.
- Evidence of the sign-in from before this lane holds no answer to the three new questions. Its form is still accepted, and its
  status is `error` now: nobody asked.

## Changed and not changed

- No schema changed.
- One line of an earlier test stated an old wrong answer and is gone: `health_silent` in `tests/test_service_run.py`. It kept an
  identity although `/health` gave no answer, and expected R2 to be met. The case is in `tests/test_service_run_evidence.py` for
  both rules. Every other earlier test passes unedited.

#65 merged first and stated the old answers. These lines were adapted with the merge of main:

| Where | Was | Now |
| --- | --- | --- |
| `tests/test_service_runtime_profile.py` | a closure without a surface has every rule `met` | R4 and R5 are not decidable |
| the same file | `health_silent` ends R2 as `failed` | `unqualified`, as R3 |
| `l9_conformance/qualifiers/service_run.py` | the digest of the rules covers `rules.py` and `declared.py` | and `service/coherence.py` |
| `docs/adr/ADR-005-service-core-profile.md` | the same sentence | a dated amendment; the decision stands |
| `lanes/CONF-RUNTIME-PROFILE.md` | the same sentence, and the defects as not repaired | the three files, and repaired |

#66 is a draft and states an old answer as well. Whoever merges it adapts one line:

| Where | Line | Now |
| --- | --- | --- |
| #66 at `28508502`, `tests/service_receipt_golden.py` | 224: sign-in evidence "as bound" with no distribution | it has to list the bound ones. With that line changed its 86 tests pass |

Nothing here reads an evidence file, so nothing here needed the `strict_json` of #65.

## Parked

Notes of the audit of `456d1c5f`. None gives a false pass or leaks a text, and none is repaired here. The last three are repaired since, in
[CONF-NOTES](CONF-NOTES.md), which also says why the first stays:

- `Interruption.end_detached` also ends a new child of a child process that the caller had before the command began. Started as documented, there is none.
- R5 takes any recorded status but 200 as a refusal, also 0 or -9, and R1 takes a stop that is `ended` with any exit code. No run writes the first.
- The exception of a start without a variable is bounded when the run writes it, and not compared with the list again when evidence is read. No rule reads it.
- With `SIGHUP` ignored, as under `nohup`, the `SIGHUP` cases of three tests fail after 30 seconds: the command respects an ignored signal.

## Evidence

The tests here are this lane's own. They were written from the two verdicts, not from the auditor's files, which the auditor runs itself.

| File | What | Passed |
| --- | --- | --- |
| `tests/test_service_run_evidence.py` | F61-9, F61-10 | 55 |
| `tests/test_service_run_process.py` | F61-11, F61-12 | 16 |
| `tests/test_service_run_text.py` | F61-13 | 21 |
| `tests/test_sign_in_run_evidence.py` | F64-2 | 40 |
| `tests/test_sign_in_run_process.py` | F64-1, F64-4, F61-12 for the sign-in | 13 |
| `tests/test_sign_in_run_text.py` | F64-3 | 5 |
| `tests/test_service_run.py`, `tests/test_service_run_audit.py` | earlier | 152, 15 |
| `tests/test_sign_in.py`, `tests/test_sign_in_run.py` | earlier | 99, 79 |

None is skipped: PostgreSQL 16 was installed. `make check` and `make validate` pass. The whole suite was not run here; the nightly run does that.

Each new check was taken out once in a copy of the tree, and a test failed each time: 97 of 97.
