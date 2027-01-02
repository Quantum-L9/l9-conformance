# ADR-005: The core profile of a service, and how its six proofs are divided

- **Status:** Accepted. It was proposed on 2027-01-01, and its rulings were decided by the compiler CTO under delegated
  authority (2027-01-02). They are listed in "Decided 2027-01-02" below. **Neither profile is admitted by that.** The
  admission stays the owner's decision.
- **Decision source:** campaign SCE-FULL-PRODUCT-REALIZATION-01, lane CONF-CORE. What a service has to
  show is worked out in
  [SERVICE-CONFORMANCE-SPEC.md](https://github.com/Quantum-L9/l9-semantic-compiler-engine/blob/0baa4bb904d9aca939c3a7e90d388f0e51631ab3/docs/campaigns/SCE-FULL-PRODUCT-REALIZATION-01/lanes/SERVICE-CONFORMANCE-SPEC.md)
  of the compiler. C1 and R1 to R5 below are its names.
- **Extends:** ADR-003. Closures, receipts, the birth gate and every existing profile, fixture and
  criteria file keep their bytes and their meaning.

## Context

Quantum-L9/.github v3.66.0 admits the first target binding for a service. A closure of kind `service`
runs here since ADR-003, but no profile has the scope of a service, and no criteria exist for the
kind. So its one law that reading can decide, that it does not register with the Gate, stayed
`unqualified` whatever the service contained. The archetype
`l9.service-archetype/standalone-service@1` requires the classes `core` and `runtime`.

## Decision

### 1. One proof is read, five are observed

| Proof | Class of profile | Verification class |
|---|---|---|
| C1 it does not register with the Gate | core | `static_inspection` |
| R1 it runs by itself | runtime | `external_runtime_evidence` |
| R2 it says which runtime it is | runtime | `external_runtime_evidence` |
| R3 it says whether it lives and whether it is ready | runtime | `external_runtime_evidence` |
| R4 it serves what it declares and nothing else | runtime | `external_runtime_evidence` |
| R5 nobody gets through without a valid sign-in | runtime | `external_runtime_evidence` |

The law assigns none of them a verification class, and l9-conformance owns executable conformance.
What bound source does not contain is decided by reading it. What a process answers is seen only from
outside. Nothing of R1 to R5 is built here.

### 2. Names follow the archetype

`l9.fixture-profile/standalone-service-core@1`, and later
`l9.fixture-profile/standalone-service-runtime@1`, as the four profiles of the authoritative-state
archetype are named. They are not the next numbers of `core@N`: a service needs two classes, and one
profile has one scope.

### 3. The profile carries one obligation and is a candidate

It lists each requirement of the kind and of the archetype that it does not carry, as `core@2` and
`core@3` do. It is in no release's ledger, and no admission is asked for.

### 4. The criteria are those of a dependency, each rule re-checked

`l9-conformance/static-inspection-criteria/service@1` inspects every Python file of the bound subject,
the product's own adapters included, because the binding speaks only of what it emits itself.

| Rule of a dependency | For a service |
|---|---|
| `gate-sdk-import` | kept. It also hits a service that would use the SDK as a client only, see "Open" |
| `opaque-import` | kept, with five more modules whose use is to import what a text names. It also hits a service that loads its own plugins by name |
| `gate-registration-name` | kept without `register handler`. A service registers handlers for signals, errors and events. The function of that name in the SDK cannot be called without the import the first rule finds |
| the other terms of that rule | kept. `register node` or `gate registration` also hits a service whose own domain has such words |

Three rules are new, all after the first audit of this decision:

- **`hidden-import`.** An import needs no import statement: `__import__`, another function of importlib, the
  `load` of an entry point. The rule finds these by their whole name, so `import_orders` is no finding. This
  needed a new kind of rule, `forbidden_references`; no existing rule changes.
- **`gate-sdk-in-text`.** A string literal that names the SDK is a finding, whatever code imports the module it
  names.
- **`gate-registration-request`.** The SDK is not the only way to register. It sends `POST .../v1/admin/register`, and
  a service can send that itself. A string literal with this path is a finding, wherever in
  the literal it stands, because a command or a whole HTTP request can be one literal.

What stays unseen is a name or a path put together at run time, given to code a service has for another
purpose, such as `logging.config`. The file says so, and names every difference to the rules of a dependency. One
it does not name fails a test.

The criteria of a dependency keep their bytes. They have both gaps, and closing them there needs a successor.

### 5. Cases are pinned as for `core@2`

One document per product, in `catalog/INDEX.yaml`. None is pinned for a service, so no real service can
bind the profile yet.

## Consequences

- A conforming service that binds the profile has C1 `qualified`. It is never a `pass`: nothing was
  replayed.
- The birth gate of a service stays closed. Two of its reasons go, both for the one missing profile:
  that no bound profile declares an obligation, and that the class `core` has none. The class `runtime`,
  the grade, the receipts of consumed packages and the evidence for every port stay.
- A file that is not the bound one refuses the run before any verdict. A file that cannot be parsed is an
  `error`, which closes the gate and says nothing against the product.
- The qualifier's code digest in new receipts changes, because it covers the criteria files. Recorded
  receipts verify as before.

## Open

- **May a service reach a Node as a client of the Gate?** `kinds.service.forbidden` has
  `direct_invocation_of_a_node_capability`, and no rule says what is allowed instead. Until one does, an
  import of the SDK is a finding.
- **Who may vouch for the cases of a product.** The other choice to decision 5 is that the closure alone
  binds them, so a new product needs no release of l9-conformance.

## Owner-confirmable

Both hold since 2027-01-02, see "Decided 2027-01-02" below.

- The verification class of C1 and of R1 to R5.
- The laws left out of the class profile (`kind_requirements_scope`).

## Evidence

- `tests/test_service_core_profile.py`: a synthetic service, a broken version of it for each rule, one
  line of source for each module and term, and the gate before and after.
- `tests/service_law_trace.py --law-root <checkout of d0078430>`: every rule the profile names is found at
  that revision, and the list of requirements it does not carry is complete.

## Added 2027-01-02: the runtime profile

Lane CONF-RUNTIME-PROFILE. Status and owner as above. Nothing decided above changes. The sentence of the core profile that no runtime
profile exists was true when it was written; its bytes stay.

`l9.fixture-profile/standalone-service-runtime@1` is the candidate that decisions 1 and 2 name. Decisions 3 and 5 hold for it as they
stand: it lists what it does not carry, it is in no ledger, and its cases are pinned in the catalog index.

1. **Each obligation is one rule of the service run.** `l9-conformance/service-run-criteria/service@1` names, for each law, the rule R1 to R5
   that judges it. What a rule asks stands in `l9_conformance/service/rules.py` alone.
2. **The expectation is the bound closure.** The qualifier takes the declarations read from it, and evidence about another closure is an
   `error`.
3. **Not decidable is `unqualified`.** The record holds every reason and lists no rule as judged, so that it can never read as `qualified`.
4. **Incomplete and contradictory documents.** Evidence that lacks a part a run always writes leaves all five `unqualified`. Evidence that says
   two things about one fact, or names a request the bound suite does not hold, is an `error`. A name that stands twice in one object is
   two statements, and so are an outcome and what was recorded after it. The lane document lists the facts that can contradict each other.
5. **A record names the code its end follows from.** The digest of the qualifiers does not cover `service/`, so the record holds the digest
   of `rules.py` and `declared.py`.
6. **No receipt takes this evidence.** Under receipt `@4` the five stay `unqualified`. Which receipt takes it, and what the gate then asks, is
   not decided here.

Open, and recorded as `unresolved` in the profile: what makes a credential invalid, and whether the runtime identity has to be compared
with the topology instead of the generated module.

Evidence: `tests/test_service_runtime_profile.py`, and `tests/service_law_trace.py`, which traces both profiles.

## Amended 2027-01-02: what the digest of the rules covers

Lane CONF-FIX-SERVICE. No decision changes. Point 5 above named the files that held the rules when it was written. Since then
`l9_conformance/service/coherence.py` decides with them what a document can show, so the digest in a record covers `rules.py`,
`coherence.py` and `declared.py`. Decision 5 stays: a record names the code its end follows from.

## Decided 2027-01-02: which rulings hold

Lane PROFILE-RULINGS. Each of these was decided by the compiler CTO under delegated authority (2027-01-02):

| Ruling | In the profile |
| --- | --- |
| C1 is decided by reading the source, and R1 to R5 by observing a run | `verification_class_ruling` of both |
| neither profile carries the other requirements of the kind and the archetype, and each lists them | `kind_requirements_scope` of both |
| the four kinds of invalid credential the run tries (absent, empty, changed, replaced) are the least that is asked. A stricter version follows as `standalone-service-runtime@2` | `invalid_credential_ruling` of the runtime profile, was `U-SERVICE-RUNTIME-3` |
| the runtime identity is compared with the module the compiler generated from the declared identity, and not with the topology | `runtime_identity_ruling` of the runtime profile, was `U-SERVICE-RUNTIME-4` |

None of them changes what a rule asks. They write down what the rules ask already, and that nobody has to decide it again before an
admission. So no service passes or fails that did not before.

Three statements above are answered by this or by later decisions, and stay as they were written:

- the sentence under "the runtime profile" that two meanings are open;
- its point 6, that no receipt takes the evidence. Receipt `@6` of ADR-008 does, and is not in effect;
- that the sentence of the core profile about a missing runtime profile keeps its bytes. It is corrected, with two others, because neither
  profile was admitted yet.

**Still the owner's:** whether both profiles are admitted, whether a synthetic service is enough for that, and whether the pull request for it
may be opened. Both are candidates and in no release's ledger.
