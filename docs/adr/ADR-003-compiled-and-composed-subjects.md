# ADR-003: Compiled and composed subjects, recognized admission, and receipt @4

- **Status:** Proposed (2026-12-27). It becomes Accepted when the owner merges it. The rulings
  under "Owner-confirmable" take effect with that acceptance.
- **Decision source:** campaign CONF-COMPOSED-PRODUCT-01 (CTO brief): close compiler blockers
  SCE-FPR-B09 and SCE-FPR-B19 with product-independent machinery, without a new framework,
  resolver, orchestrator or profile family.
- **Extends:** ADR-002. Nothing in ADR-001 or ADR-002 is withdrawn. Closures v1 and v2 and
  receipts @1, @2 and @3 keep their bytes and their meaning.

## Context

ADR-002 made a Dependency runnable. Four things still kept one from being independently
qualified, and a product that consumes one could not be stated at all:

1. `authority_status: admitted` was refused outright, so no Dependency receipt could ever carry a
   canonical grade. Accepting the word instead would have let a closure admit itself.
2. The bound source had no relation to the package the compiler built. Behaviour was evidenced
   for files, not for the package.
3. `core@2`'s two obligations had no qualifier, so they stayed open in every receipt.
4. A closure had no field for the packages its subject consumes, no Service subject, and no
   suite binding for behaviour that needs injected ports.

## Decision

### 1. Admission is recognized from a pinned record, never from a word

`l9_conformance/foundation/foundation-releases.yaml` records the Quantum-L9/.github releases this
runner recognizes: revision, IR schema digests, archetypes and their conformance classes, target
bindings, and the admitted profile ledger. `scripts/pin_foundation_release.py` is its only
producer. It replays `.github`'s own `admission_runtime.evaluate_release` over that checkout's
committed evidence and writes nothing unless the verdict is ADMITTED; without `--pin` it re-derives
the record and compares it whole. The record's digest is pinned in code.

`admitted` in a v2 or v3 closure holds only when the authority revision is a recorded release and
every bound schema digest is the one that release admitted. Otherwise the run refuses. It is never
downgraded, and `candidate_not_admitted` is never upgraded.

The `canonical` grade also needs every bound profile in that release's ledger at its digest, and at
least one declared obligation. An admitted schema says nothing about a profile. Neither does the
status word in the catalog: the ledger pins exact bytes, so a profile admitted while its file says
`candidate`, as the four authoritative-state profiles were, says so forever.

A new Foundation release needs a new entry and therefore a new conformance release. That is the
cost of not letting the subject under test say what is admitted.

### 2. Successor closure `l9.conformance-closure/v3`

A v3 closure is a v2 closure, with its closed field set, plus:

| Field | Meaning |
|---|---|
| `subject.kind` | `dependency` or `service` |
| `subject.archetype_ref` | the archetype whose conformance classes the birth gate requires |
| `package` | `{dir, manifest_digest}`: the compiled package tree and the semantic digest of its `evidence/artifact-manifest.yaml` |
| `consumed_packages` | the subject manifest's own `consumed_packages` records, verbatim and in order, each with `dir`, the tree composed with it; `[]` for none |
| `suite_binding` | `local-call/v2` or `local-witness/v1` |

**This table is the contract for the compiler.** `package` and `consumed_packages` reuse the
artifact manifest and the consumed-package record it already emits. No new identity is defined.

Before anything executes the runner verifies:

- the package tree byte for byte, its compilation receipt, product, authority revision, binding
  admission and target binding, and that the binding and archetype are of the stated kind in the
  recorded release;
- that every module the package ships is in the subject, byte for byte. Subject files the compiler
  did not emit are allowed and named in the receipt (`uncompiled_files`), unless one would be
  imported in place of a compiled module;
- that the closure's consumed records equal the subject manifest's, that each bound tree is exactly
  the package its record names, and that it offers every recorded surface under the recorded
  capability, contract and behaviour contract;
- that whatever a consumed package was itself compiled against is bound too, at that digest;
- that every law of the fixture IR governs an obligation, and that each bound profile's scope is
  this kind and archetype.

A substituted, stale, incompatible or missing package refuses. So does an ambiguous composition:
a product, distribution or import package bound twice (the subject's own included, distribution
names compared normalized), or a subject that carries its own copy of a package it consumes.

### 3. What was bound is what ran

Each case gets its own copy of every bound package. An import guard records the file and digest of
every module a case imported from a bound package or from anywhere outside the standard library.
The runner compares the record with the bytes it bound. A case that ran on anything else is
`error`, whatever it returned, and so is one that imported no compiled module of the subject.
Composition is `pass` only when, for every consumed package, some case imported it together with
the subject. It is `unresolved` otherwise.

### 4. Suite binding `local-witness/v1`

A product with ports cannot be exercised by a table of plain calls. A `local-witness/v1` suite is
the product's own witness modules and an index that names a module, a registry and the cases. The
runner's executor runs one witness per process. It reports `pass` only when the witness returned
`None`, `fail` on `AssertionError`, and `error` on anything else. A coroutine that never ran its
body is therefore an `error`.

`port_evidence` has one legal value, `reference_ports`. This runner starts no provider, so every
port in the receipt has `runtime_verdict: unresolved`. Rehearsal evidence cannot be recorded as
operational conformance because no field can hold that claim.

### 5. Receipt @4 and its birth gate

`l9-conformance/conformance-receipt@4` is issued for a v3 closure only. It keeps core, composition
and runtime evidence in separate blocks. Its gate is the @3 gate and additionally requires:

- a canonical grade;
- behaviour that was executed and passed;
- a bound profile with an obligation for every conformance class the archetype requires;
- every open obligation a bound profile declares to be `qualified`;
- every consumed package imported, and holding its own birth-passable receipt;
- for a Service, runtime evidence for every port.

`verify_receipt` derives all of it again: from the receipt, from the release record, and from the
packaged bytes of each bound profile, whose obligations, class and scope the receipt only repeats.
A profile the catalog does not hold at the bound digest supports no canonical grade. A
consumed package's receipt is supplied by the caller in `consumed-receipts/`. It must verify, and
must be about that exact package at the same authority; any other receipt refuses.
`verify_consumed_receipts` checks a composed receipt together with the receipts it names.

### 6. Two qualifiers for `kind: dependency`

- Static inspection, already present for nodes, gets criteria for
  `kinds.dependency.forbidden.implicit_gate_registration`.
- Installation is new and judges `l9-conformance/installation-evidence@1`.
  `python -m l9_conformance.composed.install_probe` builds the package and what it consumes into
  wheels, installs them offline into an empty environment and records what it finds. The criteria
  compare that with the receipt's subject, never with the evidence's own statements.

As before, a qualification is not a pass. It opens the gate for an obligation that fixture replay
cannot prove; the obligation's verdict stays `unresolved`.

### 7. `core@2` is completed as a candidate

Its law is re-pinned to the admitted v3.64.0. Product fixture sets move from the profile to the
catalog index, so adding a product never changes the profile. `core@2` stays
`status: candidate`: only `.github` can admit it.

## Owner-confirmable

- **U-DEP-CORE-1:** l9-conformance assigns `static_inspection` to `implicit_gate_registration` and
  `external_runtime_evidence` to `installable_artifact`.
- **U-DEP-CORE-2:** the kind and archetype requirements that governing semantics assign to no
  class are out of this class profile's scope. They are neither verified nor waived. This is the
  route already ruled for `authoritative-state-core@1`.

## Consequences

- With `core@2` admitted and a release recording it, a Dependency closure that meets both
  obligations is birth-passable without further change here. The tests show this with a synthetic
  ledger; no real product has reached it.
- A Service cannot be birth-passable yet, by design. No admitted target binding realizes the kind,
  no service profile exists for the classes `core` and `runtime`, and no provider evidence format
  is defined. Each is reported as its own reason.
- A bound package may import only bound packages and the standard library. A product with
  third-party dependencies needs them stated in the closure first; until then its cases are
  `error`.
- Cases run in-process. The guard reads what is loaded when a case ends. It does not see a stand-in
  a witness puts in `sys.modules` and removes again, or code that hides its imports on purpose.
- Receipts and evidence are bound by digest, not signed. Checking a receipt proves that it is
  consistent, not who issued it: a wholly invented receipt can be made consistent. Take receipts
  from the run that produced them.
- `scripts/build_composed_closure.py` rearranges today's compiler output into a v3 closure for
  rehearsal. The closure names that script as its compiler. It is to be removed when the compiler
  emits v3.

## Evidence

`tests/test_composed_closure.py`, `tests/test_composed_review.py` (one test per finding of an
adversarial review of this change), `tests/test_composed_tools.py`, the probe test in
`tests/test_packaging.py`, and the Advertising-Bot runs in
`docs/campaigns/CONF-COMPOSED-PRODUCT-01/`.
