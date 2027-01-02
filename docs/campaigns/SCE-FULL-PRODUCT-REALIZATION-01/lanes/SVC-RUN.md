# SVC-RUN: a service is installed, started and asked

Ordered by SCEF-M302, point 3. This is step 4 of section 5.3 of `lanes/SERVICE-CONFORMANCE-SPEC.md` in
`Quantum-L9/l9-semantic-compiler-engine`, with the rules R1 to R5 of its section 3.2.

## What is built

`l9_conformance/service/`, a module of its own:

| File | What |
| --- | --- |
| `declared.py` | what the bound closure says about the service. Nothing in it comes from a run |
| `run_probe.py` | installs the joined tree, starts it, asks it, stops it, and writes one evidence document |
| `launcher.py` | the first code of the started process. It refuses every connection that is not to the service itself, every name lookup and every child process |
| `rules.py` | R1 to R5 as a function of the evidence and the declarations |

and two schemas, `service-run-plan@1` (what the caller gives) and `service-run-evidence@1` (what was seen).

It writes no receipt and changes no existing file of the package. The profile of class `runtime` and its criteria come later.

    python -m l9_conformance.service.run_probe <closure.json> <plan.json> <evidence.json>

## The joined tree

The artifacts of the package with the subject laid over its import root, as its repository holds them. The package's
manifest and its compilation receipt are about the package and not in it. Two digests identify it:
`package.manifest_digest` and `subject.manifest_digest`. The lock is the `uv.lock` among the package's own artifacts.

Versions are compared as PEP 440 compares them, because a build may spell `2027.01.01` as `2027.1.1`.

## The run

1. Verify the closure, and read from its bytes: the surfaces, the version, the runtime identity, the names of the environment
   variables, the lock.
2. Install into an empty environment: the distributions of the lock by hash and as wheels only, then the consumed packages
   and the joined tree, each built from its bound bytes.
3. Start the generated entrypoint as a process of its own, with the declared variables and nothing else.
4. Ask it over HTTP. Stop it. Start it once more for each required variable, without that one.

An answer counts only when the started process, and no other, holds the listening socket before and after the question. The
run reads that from `/proc`, and refuses a machine without one.

Everything it starts is stopped again, also after an error and when the command itself is told to end (`SIGTERM`, `SIGINT`,
`SIGHUP`). That holds for the installer and what it started as well. Nothing can be done after a `SIGKILL`.

A start that ends because somebody held its port is repeated on another one. The launcher notes that the port was refused, because
it can be free again when the run looks.

## What the evidence may say

No text that a foreign program or the service wrote, because it can hold an address or a secret. Why a run stopped or an
installation failed is a closed list in the schema. What the installer said goes to stderr and nowhere else. An exception is
named by its nearest built-in type, or not at all. A value of `/health` that is not the declared one is `<another>`, and a route nothing
declares has the path `<undeclared>`. Every field and what bounds it is listed in [the repair](CONF-FIX-SERVICE.md).

## Three ends

| End | When |
| --- | --- |
| met | every part of the rule was seen and is as the rule says. Evidence that lacks a part, says a fact twice or denies itself is never enough (see [the repair](CONF-FIX-SERVICE.md)) |
| broken | a part was seen and is not. This goes before "not decidable" |
| not decidable | a part was not seen, and the reason is named |

What is never held against the service:

- no lock, no value for a declared variable, another Python than the service needs, a distribution of the lock that
  cannot be fetched or has no wheel;
- a start that ends by a signal or gives no answer in time;
- a start that ends by itself after it asked for something the run does not give it: another server, a name lookup, a child
  process. The launcher refuses these and counts them. The same holds when native code is installed, because its
  connections cannot be seen;
- an end during the questions after such a refusal, or by a signal.

A service that ends by itself without any of this is broken, before it served or while it is asked.

**What the launcher cannot see:** what native code does by itself. That is an extension module, or a C library called
through `ctypes`. Installed native code is counted. The use of `ctypes` is not. Such code can reach another server or start
a process, and the run does not know it.

**Further ports.** A run that starts a server for the service can name its port to the launcher. The service run
names none. The sign-in proof does (ADR-007).

**What it refuses although it is harmless:** a Unix socket of the service's own, a second port of its own, shared memory
of `multiprocessing`, which starts a process to clean up, and `platform.processor()`, which starts `uname`. A service that
goes on without them is not broken, but each counts as a refusal. One that does this at import has a refusal in every
start, so R3 is not decidable and never met. `socket.getfqdn()` without a name is answered with the machine's own name
and counts for nothing.

## The rules as they are measured

| | Measured | Broken when | Not decidable when |
| --- | --- | --- | --- |
| R1 | installation, start, end after `SIGTERM` within 30 seconds | it does not install from its lock, holds other files or distributions than the bound and locked ones, ends by itself, also while it is asked, or has to be killed | see above |
| R2 | the three members of `/health` | one differs from the declaration | it does not serve, `/health` gives no answer, or the closure states no runtime identity |
| R3 | `/health`, `/ready`, and one start without each required variable | another status than 200, or it serves without the variable | the start without the variable neither ends nor answers, or ends after it was refused something |
| R4 | each surface with `GET`, with a body that is no JSON, and with a complete request; a path nobody declared; the route table | 405, 400 or 404 is missing, the complete request does not reach the behavior, or the table differs | no complete request, no readable table, or no surface |
| R5 | each surface with the valid credential, and with it absent, empty, changed and replaced | an invalid one is answered 200 | the valid one is not, no valid request is declared, or no surface |

The valid request is a case of the bound suite. The plan names the case and the call; it cannot write a request of its own. Which
member of the request is the credential follows from the bound behavior contract: the argument of its first port call.

The plan also says whether the service is synthetic. The evidence repeats it, and the command prints it: evidence about a made-up
service says nothing about a product.

## Left open, and not decided here

1. **What makes a credential invalid.** The authentication contract has no form a program can read (Q5, R39). The four kinds
   above are the probe's own. That R5 is met says that none of these four got through, and not that the contract knows no other.
   The proof of the sign-in port itself is step 6.
2. **The runtime identity in the closure.** The closure states it nowhere but in the generated module `http_service.py`. R2
   compares with that constant. If the topology's value should be compared, the closure has to carry it.
3. **The 503 of `/ready` before the start is complete.** It is recorded when it was seen, and its absence counts for nothing.
4. **Ports behind product code.** The evidence names each and says that the run started no server for it. Nothing about a
   provider follows from this run.
5. **More than the mapped health answer.** That a health contract asks for more is in its text, and the product answers it.
6. **A start without a variable when native code is installed.** Its end counts for R3, although the service could have
   asked a server through that code. The generated entrypoint checks every required variable before it constructs anything,
   so this needs an entrypoint that is not the generated one.

## After the first audit

`tests/test_service_run_audit.py` is the auditor's file. Its findings and what closes them:

| | Finding | Now |
| --- | --- | --- |
| F61-1 | without its variable a service asked a default server, and R3 was met | the refusal makes R3 not decidable |
| F61-2 | three ways to look up a name were not refused | every event of a socket that is not known to ask nobody is refused |
| F61-3 | `multiprocessing` started a process without an audit event | the function it starts them with is replaced as well |
| F61-4 | another process answered on the port | see "The run" |
| F61-5 | `SIGTERM` to the command left the service running | it is stopped first |
| F61-6 | the installer's text put an address into the evidence | the closed list |
| F61-7 | `connect`, `bind` and three more looked a name up before their audit event | the address is checked in front of them, in the class every socket is made of |
| F61-8 | another interpreter of the process had no hook | its start is refused, and counts as a child process |

Two more came up when this was compared with ADR-0046 of the compiler. Versions were compared as text, so that
`2027.01.01` installed as `2027.1.1` was called broken in R1 and R2. The joined tree held the package's manifest and its
compilation receipt. A third one is from the second repair: the code of a `.pth` file of an installed package ran before the
launcher, and when the run looked at the environment. Now the launcher adds the packages itself, and the look does not.

## Acceptance

The conforming service meets all five, and one broken version for each rule breaks that rule and no other.

`tests/test_service_run.py` runs a **synthetic** service written for this repository, with a stand-in for its server, because a
test fetches nothing. It holds the broken versions, every case of "not decidable", and the evidence of the conforming run with
one fact changed at a time. It was run with uv 0.13.8 and with 0.12.1, the version `Repo.mk` installs.

By hand, and not in a test: the compiler's own **synthetic** order service, as l9-semantic-compiler 0.27.0 builds it, given a
`uv.lock` and served by uvicorn 0.58.0 from the package index, meets all five. The lock was put into its package by a script,
because no released compiler does that yet.
