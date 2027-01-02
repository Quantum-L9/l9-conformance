# ADR-007: The proof of a generated sign-in

- **Status:** Proposed (2027-01-02). It becomes Accepted when the owner merges it.
- **Decision source:** campaign SCE-FULL-PRODUCT-REALIZATION-01, lane CONF-SIGNIN, rulings SCEF-M314,
  M316 and M324; `SERVICE-CONFORMANCE-SPEC.md`, section 4.2, in Quantum-L9/l9-semantic-compiler-engine.
- **Extends:** ADR-006, whose table had no proof for a sign-in. The closures, the receipts, the birth
  gate and every schema that exists keep their bytes and their meaning.

## Context

A surface of a service is closed: its behavior asks the sign-in port before anything else. The service
run shows that over HTTP with four changed credentials (R5). It does not show that the port itself
knows a genuine token from a forged one. The package manifest now says which port is the sign-in and
what the generated check asks of a token (`emission.sign_in_ports`, ADR-0047 of the compiler). So a
program can make good and bad tokens and ask.

## Decision

### 1. The run

`python -m l9_conformance.sign_in.run_probe <closure.json> <plan.json> <evidence.json>`

- It installs the service with the code of the service run: from its lock, by hash.
- It starts a PostgreSQL of its own, on 127.0.0.1, empty, with passwords made for the run. The tables of
  a store come from the constant `DATABASE_SCHEMA` of its bound module, which is read and not imported.
- It starts an issuer of its own, and the service trusts its certificate through `SSL_CERT_FILE`.
- It builds the application with the generated entrypoint, starts it as a server would, and calls the
  operation of the port in the composition. No HTTP is involved: that the surfaces ask this port is R5.
- The launcher of the service run watches the process. The ports of the issuer and the database are the
  only ones beyond the service itself. The run that started them names them; the list is empty by default.

### 2. Three starts

| Start | What is right |
| --- | --- |
| the issuer runs | every genuine token signs in, and no other |
| the issuer is stopped, and no key was read before | nobody signs in |
| the issuer's metadata names another issuer | nobody signs in |

Each is a new process with an issuer of its own.

### 3. The records

One caller has a record in force, one has a record that is not, and the third has none. The store document
says under which claim a record is looked up and which column is the verdict. The closure binds that
document by digest and does not hold it. So the plan names the file, and another digest is refused.

### 4. Who says what is right

| Source | Rules |
| --- | --- |
| the floor, this repository's own | a published key of the issuer signed it, no `none`, nothing symmetric, issuer and audience exact, an end, a caller |
| the definition of a signed token | RFC 7515 and RFC 7519 |
| the declaration | algorithms, types, required claims, and the record |

**The declaration is the compiler's.** The evidence says so (`valid_credential_stated_by: compiler`). It is
neither the authentication contract of the product nor the Foundation (question Q5 of the specification
stays open). A declaration below the floor is `failed`, whatever was seen.

### 5. The status

| Status | When |
| --- | --- |
| `failed` | a credential was let in that must not be, in any start, or the declaration is below the floor |
| `error` | the answers are not whole, or the issuer did not behave as its start says |
| `unqualified` | anything that is missing or could not be seen, with every reason |
| `qualified` | nothing of the above |

They decide in this order. `unqualified`, and never a failure, are:

- no PostgreSQL, no extra `sign-in`, no `uv`, a lock that does not install;
- a genuine token that does not sign in, because then a refusal proves nothing;
- a service that does not start, ends, hangs, or asks for a server the run does not give it;
- a sign-in the product wrote itself, or a value the manifest leaves open;
- a file of the store that is not the one the compiler wrote, or an installation that is not what is bound;
- a store that is not of the plain form: the caller's row, found by the claim that names the caller, with a
  column that says whether it is in force.

### 6. The evidence

`l9-conformance/sign-in-evidence@1`. It holds whether the service is synthetic, the digests of what was
asked, the servers with their versions and that the probe started them, and for each start one of three
words for every question. It holds no token, address, password or caller. Every object is closed, and every
reason is from a list. The status is no part of it. It is derived again from the evidence and the closure.

Nothing reads the result yet. The successor of receipt `@4` is a later lane.

## Limits

- **The deployed issuer and database are not proven.** The ones here are real servers, and the probe's.
- **The generated check and the declaration come from the same constants.** A constant that is wrong is
  wrong in both. Only the floor does not move with it.
- **How long keys are used while the issuer is down is not tried.** The declaration states it
  (`keys_kept_seconds`). Only a start without any key is tried.
- **A change of the issuer's keys is not tried.**
- **One tenant.** That a record of one tenant does not count for another is not asked.
- A token that is used twice is not asked about. No rule here decides it.
- Tokens that only RFC 9068 refuses (no `client_id`, no `jti`) are recorded and not judged.
- The launcher does not see what native code connects to. A generated store uses such code for its
  database and its signatures. The evidence counts the installed files.
- The questions are asked in the process of the service. Code written to deceive the probe can answer
  in place of the port, as in ADR-006.
- PostgreSQL is the only provider the probe starts.

## Consequences

- The launcher has a third mode, `script`, and a list of further ports. With none it refuses what it refused.
- The digest of the service run's code differs from that of an earlier version. Its evidence has the same form.
- The extra `sign-in` (`cryptography`) is needed for a run only. A reader of the evidence needs neither it nor a
  database.

## Evidence

`tests/test_sign_in.py` holds the questions and the status. `tests/test_sign_in_run.py` runs a synthetic
service written for this repository, which fetches nothing: honest, dishonest in six ways, and in every way
that leaves the proof open. It is skipped where no PostgreSQL is installed.

By hand, and not in a test: the compiler's own synthetic sign-in service. See
[the lane](../lanes/CONF-SIGNIN.md).

## Addendum, 2027-01-02: after the audit of the merged change

The decision stands. The audit showed that the run did not keep to it in four places
([the repair](../campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes/CONF-FIX-SERVICE.md)):

- **Section 4, what is asked.** A token that ended just beyond the declared clock skew, one that is valid only later than the skew allows,
  and one with a list of other audiences are asked as well. The first two are judged by the declaration, the third by the floor. A token
  inside the skew is still recorded and not judged.
- **Section 5, the status.** It is derived from whole evidence only. What is missing is `unqualified`. Two statements that cannot both hold
  are an `error`. A credential that was let in is `failed` before either, in whichever record it stands.
- **Section 6, the evidence.** The name of an exception is that of a built-in type or null, because the service can write where the run
  reads it.
- **The servers.** When the command is told to end, PostgreSQL is told first and killed only when it does not end, so that no shared memory
  stays.

Evidence from before this has no answer to the new questions. Its form is accepted, and its status is `error`.
