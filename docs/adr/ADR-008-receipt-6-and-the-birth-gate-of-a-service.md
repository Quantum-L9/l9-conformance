# ADR-008: Receipt @6 and the birth gate of a service

- **Status:** Proposed (2027-01-02). **Not in effect.** It is not in effect before the owner decides, and merging the
  code does not decide it. Until then a service keeps receipt `@4`, whose gate is closed for every service.
- **Decision source:** campaign SCE-FULL-PRODUCT-REALIZATION-01, lane CONF-RECEIPT-6, second half of step 7 of
  [SERVICE-CONFORMANCE-SPEC.md](https://github.com/Quantum-L9/l9-semantic-compiler-engine/blob/0baa4bb904d9aca939c3a7e90d388f0e51631ab3/docs/campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes/SERVICE-CONFORMANCE-SPEC.md).
- **Extends:** ADR-003, ADR-005, ADR-006 and ADR-007. Receipts `@1` to `@5`, their schemas and gates keep their bytes and
  their meaning. What ADR-006 plans under "Planned, not decided" is proposed here.

## What the owner decides

This receipt decides what may let a service be born. Three questions are the owner's:

1. Whether it takes effect at all, so that a service gets it without asking.
2. Whether the rule `l9-conformance/birth-gate/service@2` asks for enough.
3. Whether the two service profiles go to the Foundation for admission. Without that no service passes.

## Context

Receipt `@4` gives every port of a service the verdict `unresolved`, and its gate adds "no runtime evidence" for each
without looking at any. Three proofs exist now: the service run (ADR-005), the port of a consumed package (ADR-006) and
the generated sign-in (ADR-007). No receipt could hold them.

## Proposed

### 1. Who gets it

A subject of kind `service` whose caller asks for it with `ClosureRunRequest.service_evidence`. No command offers it.
Another kind is refused. Dependencies keep `@4` and websites keep `@5`.

### 2. What it holds beside what @4 holds

| Block | What |
| --- | --- |
| `governing_coordinates.service` | what the closure declares: the joined tree with its digest and its lock, the locked distributions, the names of the variables, the entrypoint, the runtime identity, the surfaces, the ports and their suppliers, the stores and what the manifest says about the sign-in. Of a request it says whether it is complete and whether it holds a credential. No request and no value |
| `governing_coordinates.evidence` | the evidence by role: `service_run` and `sign_in` as the exact text of the bound file, `port_calls` as the record of every case |
| `governing_coordinates.catalog_index_digest` | the catalog index the run took the pinned cases from, by digest. Which cases count is never read from it |
| `governing_coordinates.law_statements` | the statement of each law that external evidence is judged for |
| `observation_or_outcome.ports` | for each port what stands behind it, its adapter with digest and origin, its operations with their class, the proofs it needs, and for each proof the status, the reasons, the evidence and what the probe started |
| `observation_or_outcome.synthetic` | what each document says about the service being a made-up one |
| `birth_gate.rule` | the rule by name and the digest of its text |

The text is embedded and not the parsed document, because a digest over bytes can be checked only on these bytes.

There is no installation evidence. R1 is that proof for a service.

### 3. Everything is derived again from the receipt alone

One function derives every status. It is called when the receipt is sealed and whenever it is verified. A receipt is refused when a
status, a reason or a mark is not what follows, when a document is not the one its digest names, when a document is about another
closure, or when the stated facts do not fit together.

`verify_with_closure` reads the facts again from the closure, and the pinned cases with them. A receipt alone cannot show that they are the
closure's.

### 4. No judge is trusted with a document its run did not write

`rules.judge` and `sign_in.run_probe.judge` take for granted that a document is the record of a whole run. Receipt `@6` asks that first:

| | Status |
| --- | --- |
| a part of the run is missing | `unqualified` |
| one fact is recorded twice, a name stands twice in one object, or two parts contradict each other | `error` |
| a sign-in document about another operation, store, file or contract than the bound one | `error` |
| a call that reached a package the case never imported | `error` |

The lane documents CONF-RUNTIME-PROFILE and CONF-RECEIPT-6 list which facts can contradict each other, and what is checked for each.

### 5. A port needs every proof

Which proofs a port needs is derived as in ADR-006. The manifest names the sign-in ports now, and such a port needs the proof of ADR-007
*in addition* to the one for what stands behind it. A port is `qualified` only when each proof is, and it is never a `pass`.

Each of these keeps the gate closed with a reason of its own: a proof that does not exist, a provider nobody exercised, a stand-in of
the product's own witnesses, a port nobody provides, a port the manifest says nothing about, and a manifest that leaves the sign-in open.

### 6. The gate

Everything `@4` asks, with the ports as above. In addition:

- every bound profile is in the ledger of the recorded Foundation release the service was compiled at;
- no document says the service is synthetic, at least one says that it is not, they agree, and none is bound whose word nobody can read;
- the manifest says which port is the sign-in, also when it lists no port;
- the manifest lists every operation of a port that a bound behavior contract uses, and every such contract can be read;
- for every bound profile, the cases of the run are the one set that the published catalog pins for exactly this product.

### 7. The published catalog lets a product in

The mark "synthetic" is the word of whoever starts the run. Once the profiles are admitted, a made-up service that lacks nothing would be
refused for that word alone. So the gate also asks for a pin, and a pin is a reviewed change in this repository.

That the rule asks for it was decided by the compiler CTO under delegated authority (2027-01-02). When receipt `@6` takes effect stays the
owner's decision.

- **Which catalog.** The one inside the package that makes or verifies the receipt. No argument and no field of a document names another. A
  caller may run the cases with another catalog. Its digest is recorded, and its pins count for nothing.
- **It has to be the published one.** A file can be changed in place, an editable install shows a branch nobody reviewed, and `PYTHONPATH` or
  the working directory can put a changed copy of the package first. So the code names the digest of the newest published catalog, as it does
  for the release record, and the gate is closed when the package holds another.
- **What the gate cannot see** is a package whose code was changed as well. Then `service_code_digest` in the receipt is another one, for whoever
  compares it. And an unchanged package refuses the receipt.
- **An older receipt read by a newer package.** The newer catalog counts, as the newer release record does. A pin that was taken out or changed
  must stop counting at once, also for receipts that exist. Such a receipt is refused, and so is one that was made before its pin was added: it
  has to be made again. A change of the catalog that does not touch the pins of the product changes nothing, because the package knows the
  digest of every catalog published since this rule.
- **What closes the gate,** each with words of its own: no pin; other cases; the cases of another product; two entries for the product; a name
  that only looks the same; a catalog that cannot be read or gives a name twice; the right cases taken from a catalog nobody published; a
  catalog in the package that is not the newest published one.

**What the rule says is who let a product in. It does not say who ran it.** Somebody who has the pinned cases of a real product can still run
them against something else of the same name. Only signed evidence would show that, and there is none.

The rule is called `service@2`. `service@1` did not ask for the pin. It was never in effect, no receipt under it is recorded, and none is read.

## Consequences

- **No service passes today**, for these reasons, each read from a record and none from a constant:
  1. No recorded Foundation release holds `standalone-service-core@1` or `standalone-service-runtime@1`.
  2. A generated sign-in stands on a store that is read. The proof of a provider that is only read (section 4.4 of the
     specification) does not exist, so that port stays `unqualified` also when its sign-in is `qualified`.
  3. The service run starts no database. A service with a generated sign-in cannot start in it, or cannot answer a valid request, so
     R5 stays open for it, and mostly R1 to R4 as well.
  4. The published catalog pins no cases for a service.
- A receipt is larger, because it holds its evidence.
- The digest of the top-level code in a new receipt differs from that of an earlier version, and so does `qualifier.code_digest` in each
  qualification record. Nothing else in `@1` to `@5` does.

## Open, and not decided here

- **Whether the proof of the sign-in also proves the store it reads.** It exercises the store with a caller on record, one whose record
  ended and one without. Section 4.4 also asks for the answer while the store is stopped, and that nothing was changed.
- **Whether the service run may start a database for a service.** Point 3 above needs an answer before R5 can be met by such a service.
- **Whether a port may count as proven on a server the probe started** (R38 of the specification). The receipt says for each proof whether
  the probe started it, so that either answer can be read from it. The rule `service@2` as drafted counts such a server, because it asks
  only that each proof is `qualified`.
- **What makes a credential invalid** (R39), as ADR-005 and ADR-007 say.

## Limits

- The evidence is bound by digest and not signed. It is as trustworthy as the caller who ran the probe.
- Somebody who changes the facts, the evidence and every digest together makes another receipt that fits together. It is then about a
  closure that does not exist, and `verify_with_closure` shows it.
- The limits of ADR-005, ADR-006 and ADR-007 hold for what stands on them.

## Evidence

`tests/test_service_receipt.py`, on a synthetic service that is really run.
