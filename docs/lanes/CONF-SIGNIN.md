# Lane CONF-SIGNIN: the proof of a generated sign-in (finished)

Repository: Quantum-L9/l9-conformance. Campaign SCE-FULL-PRODUCT-REALIZATION-01, step 6 of the service
conformance order, section 4.2 of `SERVICE-CONFORMANCE-SPEC.md` in Quantum-L9/l9-semantic-compiler-engine.
Rulings SCEF-M314, M316 and M324. The decision is [ADR-007](../adr/ADR-007-proof-of-a-generated-sign-in.md).

## What is built

In `l9_conformance/sign_in/`:

| File | What |
| --- | --- |
| `declaration.py`, `credentials.py`, `forge.py`, `issuer.py`, `result.py` | the declaration and its floor, the questions, the tokens, the issuer and the status |
| `records.py` | which records a caller needs, read from the bound store document and contracts |
| `database.py` | the PostgreSQL of the probe |
| `asker.py` | the code that asks the port, inside the composed service |
| `run_probe.py` | the run, the three starts, the evidence, and the status derived from it |

Two schemas: `sign-in-plan@1` and `sign-in-evidence@1`. The installation, the processes and the launcher are those of
the service run. The launcher got a list of further ports, empty by default, and the mode `script`.

    python -m l9_conformance.sign_in.run_probe <closure.json> <plan.json> <evidence.json>

The plan names the store document and a value for every variable the probe does not set:

    {"schema": "l9-conformance/sign-in-plan@1", "synthetic": true, "environment": {},
     "store_documents": {"example.port/access": "stores/access.yaml"}}

Root cannot run PostgreSQL, so the server then runs as the user `postgres` or `nobody`. `L9_POSTGRES_BIN` names
another installation than the one on the path or the newest under `/usr/lib/postgresql`.

## Decided

- The probe starts a PostgreSQL of its own, on this machine only. Not installed or not startable:
  `unqualified`.
- What makes a token invalid comes from `credential` in `emission.sign_in_ports` (the compiler's ADR-0047). The
  evidence says that the compiler states it, and not the authentication contract or the Foundation (question
  Q5 of the specification stays open).
- The floor is this repository's own: a published key, no `none`, nothing symmetric, issuer and audience
  exact, an end and a caller required. A declaration below it is `failed`.
- Tokens that only RFC 9068 refuses (no `client_id`, no `jti`) are recorded and not judged.
- A `null`, an empty list or an absent field ends in `unqualified` with its reason.
- `cryptography` is the optional extra `sign-in`. Without it: `unqualified`.
- A sign-in the product wrote itself is not decidable. The same holds for a generated file that was changed.
- The closure holds the store document by digest only. The plan gives the file, and another digest is refused.
- A port whose store looks a caller up under another claim than the declared `subject_claim` is `unqualified`.

## The full run, by hand on 2027-01-02

The product is the compiler's own **synthetic** sign-in service (`tests/synthetic_sign_in_service.py`, compiler
`922afdd4`, 0.27.0). It was compiled unchanged, with its lock, and installed from the package index by hash. This is no
evidence about a product.

| Version of the service | Status | It let in |
| --- | --- | --- |
| as compiled | `qualified` | the 7 genuine tokens, and no other that is judged |
| accepts `alg: none` | `failed` | no algorithm |
| compares no audience | `failed` | another audience, and three more |
| ignores the end | `failed` | ended an hour ago, and an end that is no number |
| lets a caller without a record in | `failed` | caller nobody recorded |
| takes keys from an issuer that names another one | `failed` | every genuine token in the third start |
| opens when the issuer is down | `failed` | every credential it needed a key for, in the second and the third start |
| one comment of the generated store changed | `unqualified` | nothing. It is not the file the compiler wrote |

Python 3.14.10, uv 0.13.8, PostgreSQL 16.16, PyJWT 2.15.1, psycopg 3.3.11. The changed versions are copies of the closure with
one text of one subject file replaced and its digests set again.

### A real product, in scratch

On 2027-01-02 the probe also asked the sign-in of Advertising-Bot (`Quantum-L9/l9-wip@14b5e3e1`), compiled by the same compiler
with its store document unchanged: **`qualified`**. With the issuer running 11 tokens signed in, and none in the other two starts.
Nothing was refused by the launcher, and what was installed was what is bound. A copy whose check compares no audience is
`failed`, with the same four tokens as above.

That product has no `uv.lock`, so one was made for the run. Its settings were those of its own start check
(`authoring/run_started.py`), with no key and no address that leads anywhere. The evidence is not kept: it is about a closure that
only existed for the run. To have it for good the product needs a lock of its own.

## Tests

`tests/test_sign_in_run.py` runs a synthetic service of this repository. It fetches nothing and its database client is
plain Python, so every connection passes the launcher. Each check of the run was taken out once, and a test failed each
time. Without an installed PostgreSQL the whole runs are skipped.

## After the audit

The audit after the merge had four findings, F64-1 to F64-4. [The repair](../campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes/CONF-FIX-SERVICE.md)
adds three questions, reads no status from evidence that is not whole, and lets PostgreSQL clear up before it ends. The runs by hand
above were made before that and are not repeated.

## Left open

1. The limits in ADR-007. Nothing about a deployed issuer or database follows from this proof.
2. No receipt reads the result. That is the successor of receipt `@4`.
3. A service that also has a store of another provider than PostgreSQL cannot be started here, and stays `unqualified`.
