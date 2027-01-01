# SVC-RUN: a service is installed, started and asked

Ordered by SCEF-M302, point 3. This is step 4 of section 5.3 of `lanes/SERVICE-CONFORMANCE-SPEC.md` in
`Quantum-L9/l9-semantic-compiler-engine`, with the rules R1 to R5 of its section 3.2.

## What is built

`l9_conformance/service/`, a module of its own:

| File | What |
| --- | --- |
| `declared.py` | what the bound closure says about the service. Nothing in it comes from a run |
| `run_probe.py` | installs the joined tree, starts it, asks it, stops it, and writes one evidence document |
| `launcher.py` | the first code of the started process. It refuses every connection that is not to the service itself |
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

Everything it starts is stopped again, also after an error.

## Three ends

| End | When |
| --- | --- |
| met | every part of the rule was seen and is as the rule says |
| broken | a part was seen and is not. This goes before "not decidable" |
| not decidable | a part was not seen, and the reason is named |

What is never held against the service:

- no lock, no value for a declared variable, another Python than the service needs, a distribution of the lock that
  cannot be fetched or has no wheel;
- a start that ends by a signal or gives no answer in time;
- a start that ends by itself after it asked for something the run does not give it: another server, a name lookup, a child
  process. The launcher refuses these and counts them. The same holds when native code is installed, because its
  connections cannot be seen.

A start that ends by itself without any of this is broken.

## The rules as they are measured

| | Measured | Broken when | Not decidable when |
| --- | --- | --- | --- |
| R1 | installation, start, end after `SIGTERM` within 30 seconds | it does not install from its lock, holds other files or distributions than the bound and locked ones, ends by itself, or has to be killed | see above |
| R2 | the three members of `/health` | one differs from the declaration | it does not serve, or the closure states no runtime identity |
| R3 | `/health`, `/ready`, and one start without each required variable | another status than 200, or it serves without the variable | the start without the variable neither ends nor answers |
| R4 | each surface with `GET`, with a body that is no JSON, and with a complete request; a path nobody declared; the route table | 405, 400 or 404 is missing, the complete request does not reach the behavior, or the table differs | no complete request, or no readable table |
| R5 | each surface with the valid credential, and with it absent, empty, changed and replaced | an invalid one is answered 200 | the valid one is not, or no valid request is declared |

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

## Acceptance

The conforming service meets all five, and one broken version for each rule breaks that rule and no other.

`tests/test_service_run.py` runs a **synthetic** service written for this repository, with a stand-in for its server, because a
test fetches nothing. It holds the broken versions, every case of "not decidable", and the evidence of the conforming run with
one fact changed at a time. It was run with uv 0.13.8 and with 0.12.1, the version `Repo.mk` installs.

By hand, and not in a test: the compiler's own **synthetic** order service, as l9-semantic-compiler 0.27.0 builds it, given a
`uv.lock` and served by uvicorn 0.58.0 from the package index, meets all five. The lock was put into its package by a script,
because no released compiler does that yet.
