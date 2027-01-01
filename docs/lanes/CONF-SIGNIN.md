# Lane CONF-SIGNIN: the proof of a generated sign-in (spec, unfinished)

Repository: Quantum-L9/l9-conformance. Campaign SCE-FULL-PRODUCT-REALIZATION-01, step 6 of the service
conformance order, section 4.2 of `SERVICE-CONFORMANCE-SPEC.md` in Quantum-L9/l9-semantic-compiler-engine.
Rulings SCEF-M314, M316 and M324.

## Built

`l9_conformance/sign_in/`: the declaration and its floor, the questions, the tokens, the issuer and the
status that follows. Tests: `tests/test_sign_in.py`, on a synthetic sign-in.

## To build, after the service run (#61) is on `main`

1. The run: the probe installs the joined tree, starts PostgreSQL and its own issuer, and starts the service
   from its generated entrypoint. It calls the operation of the port directly, in the composed service.
   `SSL_CERT_FILE` makes the service trust the issuer. The launcher of #61 needs a list of further ports
   the run started; its default stays.
2. Three starts: issuer running; issuer stopped and no key read before; issuer whose metadata names
   another one. `result.derive` takes what they answered.
3. Records: one for the caller, one that is not in force, none for the third. The compiler's store document
   says under which claim a record is looked up.
4. The evidence document and its schema: `synthetic`, that the probe started the issuer and the database, and
   their versions. No token, address or caller.
5. ADR-007, and its row in the index.
6. The full run on the compiler's synthetic product (`tests/synthetic_sign_in_service.py` in its #302).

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
- A sign-in the product wrote itself is not decidable.

## Limits for ADR-007

How long keys are used while the issuer is down is recorded and not tried. Rotation of keys is not tried.
