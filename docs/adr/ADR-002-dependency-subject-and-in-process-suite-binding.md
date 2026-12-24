# ADR-002: Dependency subject, in-process suite binding, and profile coverage

- **Status:** Proposed (2026-12-22). Implemented on branch `agent/claude-code/COG-CONF-13`; it
  becomes Accepted when the owner merges it. The items under "Owner-confirmable" are open.
- **Decision source:** issue #13 ("No independent core conformance profile for the admitted
  dependency ProductKind"); CTO authorization of owner-native work for it and the CTO ruling on
  profile shape (campaign COG-SEMANTIC-REBIRTH-01, lane CONF): generic Dependency intake in the
  runner, product behavioural cases carried as product fixture sets under a successor profile,
  no product-scoped profile.

## Context

Quantum-L9/.github admits ProductKind `dependency` (`semantics/product_kinds.yaml`
`kinds.dependency`) and `l9.dependency-archetype/semantic-subsystem@1` requires conformance
class `core` (`semantics/dependency_archetypes.yaml`). No Dependency could be qualified here:

1. `closure.load` required a node artifact (`artifact_dir`, `artifact_manifest`,
   `artifact_manifest_digest`), a `driver_factory`, and `suite_binding: pytest/v2`. The compiler
   writes the artifact fields only for a node, and a `pytest/v2` suite drives a Gate product
   through `driver.interface_action`. A dependency has no Gate action and may not have one
   (`kinds.dependency.forbidden: implicit_gate_registration`).
2. `node_artifact.py` already verified a non-node subject
   (`l9-conformance/source-subject-manifest@0`), but no closure could carry it.
3. A profile was verified by id, digest and status only. Nothing compared the conformance IR
   with what the profile requires, so an IR that omitted obligations still bound the profile,
   and the obligation-free `l9.fixture-profile/core@1` bound any run mechanically.

Published bytes are immutable (AGENTS.md), so every change below is a successor.

## Decision

### 1. Successor closure `l9.conformance-closure/v2`: the subject is stated

`l9.conformance-closure/v1` is read exactly as before and stays node-only. A subject that is
not a node is bound by a successor schema id, not by an optional field on v1.

Reason: a v1 document is defined by required fields (`artifact_*`, `driver_factory`,
`suite_binding: pytest/v2`) that a dependency closure cannot have. Making them optional on v1
would change what the same schema id means and would let subject kind be inferred from which
keys happen to be present. A released v1 reader (0.3.1) refuses the new form either way.

v2 has a closed field set. A field outside it refuses. `subject.kind` is `dependency`; any
other value refuses (a node is bound by v1).

### 2. The Dependency subject is bound source; installability is a separate obligation

The subject is the product's importable source at a pinned revision, bound by the existing
`l9-conformance/source-subject-manifest@0`: raw-byte manifest digest, exact file set, every
file inside a declared package. The runner puts a copy of it on the import path of each case.

This does not evidence that a built artifact installs (`kinds.dependency.requires:
installable_artifact`). Installing a wheel inside the runner would need a build-or-receive
rule, a network policy for dependency resolution and new isolation claims. The minimal sound
option is taken: behaviour is evidenced on bound source, and installability is an explicit
obligation of the profile (`external_runtime_evidence` in the draft), which stays unresolved
open evidence and is never counted as a pass.

### 3. Suite binding `local-call/v2`: a bound case table, executed by this runner

The bound suite is one data file, `l9_local_call_cases.json`. The test code is this
repository's own executor (`l9_conformance/local_call/test_l9_local_call.py`), shipped as
package data, copied beside the table for each case and recorded in the receipt
(`governing_coordinates.suite_executor`). The peer supplies data only; a suite directory
holding any other file refuses.

Reason: the conformance owner owns executable conformance
(`semantics/conformance_model.yaml` `l9_conformance_owns`). With a data-only table the runner
can check every case before anything runs, and the multi-step semantics are defined once, here.

`local-call/v1` (the compiler's unwired single-call renderer, four rendered files) is not
accepted. A single-call case is a `local-call/v2` case with no setup step.

Execution is unchanged in kind: one case per fresh temporary directory and fresh process,
scrubbed environment, verdict from the outcome record cross-checked with JUnit.

### 4. Gate and Node evidence is refused for a dependency subject

Before anything executes, each of these refuses the run (no receipt):

- a v2 closure carrying `artifact_dir`, `artifact_manifest`, `artifact_manifest_digest` or
  `driver_factory`;
- a subject manifest that is not `l9-conformance/source-subject-manifest@0`;
- a fixture IR whose `interface_surface.actions` is non-empty;
- a case or step with any field outside the closed case shape (`context`, `kind`, `operation`,
  `given`, `when`, `expect`, `observations`, ...);
- a surface bound to a module outside the subject's packages;
- a harness request, `--qualify`, or runtime evidence (no qualifier is defined for a
  dependency subject).

Whether a subject's own code registers with the Gate is not decided by intake. It is the
profile obligation `implicit_gate_registration` (`static_inspection`), open evidence until a
qualifier with pinned criteria exists.

### 5. Profile coverage: fail closed

For every bound profile, on every run (node or dependency), each obligation the profile
carries (`obligations[].law_ref`, `verification_class`) must be governed by a conformance IR
obligation (`governing_refs`) of the same verification class. A missing law, a different
class, or an obligation the runner cannot read refuses the run.

For a dependency closure additionally:

- a profile with a `product_fixture_sets` block must pin exactly one set for the closure's
  product, and the closure's `fixture_case_sets` entry for that profile must declare the same
  `ref` and digest. Otherwise the run refuses;
- the receipt records `governing_coordinates.profile_coverage`, and the birth gate is not
  passable when the bound profiles declare no obligation at all (`profile_refs: []`, or only
  obligation-free profiles such as `core@1`). The cases still run and the receipt is emitted.

### 6. Successor receipt `l9-conformance/conformance-receipt@3`

@1 and @2 fix `conformance_closure.schema`, `suite_binding` and `node_artifact` by const, so a
dependency run is recorded by @3 (`schemas/conformance-receipt-3.schema.json`):
`exact_subject_ref.subject` (kind `dependency`) instead of `node_artifact`, `suite_executor`,
`profile_coverage`, the coverage birth-gate rule, no `harness`, no qualifications. @1 and @2
bytes and every node receipt are unchanged.

### 7. Draft successor profile `l9.fixture-profile/core@2`

`core@1` is published and unchanged. `core@2` is a catalog **candidate** (`status: candidate`,
`publication.admitted: false`), the form in which the four authoritative-state profiles are
staged. It is not in the Quantum-L9/.github `admitted_profiles` ledger and no admission is
claimed. It carries only obligations that cite admitted Foundation law, records what law does
not decide as `unresolved`, and holds product behaviour only as `product_fixture_sets`
(currently empty). See the profile file for the exact text.

## Contract for the compiler (normative)

A Dependency closure is the directory holding these files.

### `closure.json`

All fields required; no other field is allowed.

| Field | Value |
|---|---|
| `schema` | `"l9.conformance-closure/v2"` |
| `product_ref` | the product |
| `ir`, `ir_digest` | relative path of the `l9.conformance-ir/v1` document; sha256 of its raw bytes |
| `fixture_ir`, `fixture_ir_digest` | relative path of the fixture IR; its semantic digest (sha256 of canonical JSON) |
| `suite_dir`, `suite_files` | directory holding exactly `l9_local_call_cases.json`; `[{path, sha256}]` for that one file (raw bytes) |
| `suite_binding` | `"local-call/v2"` |
| `source_revision` | `<repo>@<40-hex>`, equal to the subject manifest's `source_revision` |
| `profile_refs` | list of profile ids, equal to the IR's `fixture_profile.profile_refs` |
| `authority_revision`, `authority_status` | as v1 (`candidate_not_admitted` is the only interpretable status) |
| `schema_binding` | as v1; `schemas.fixture_ir.ref` is the fixture IR's own schema |
| `product_manifest_closure_digest` | as v1; equal to the IR `subject.closure_digest`, the fixture IR `subject.closure_digest` and the case table `closure_digest` |
| `compiler` | `{name, version}` |
| `subject` | `{kind: "dependency", dir, manifest, manifest_digest}`: `dir` is the subject tree, `manifest` a file outside that tree, `manifest_digest` the sha256 of the manifest's raw bytes. Paths are relative to the closure directory and contained |
| `fixture_case_sets` | list, one entry per bound profile that pins a set: `{profile_ref, fixture_case_ref, fixture_case_digest}`. `fixture_case_digest` is the sha256 of the raw bytes of the product-authored fixture document the cases were lowered from. The compiler's other per-set keys (`conformance_class`, `case_ids`, `law_refs`, `profile_digest`, `profile_owner_repository`, `profile_owner_revision`, `authority_status`) are allowed and not read |

Forbidden: `artifact_dir`, `artifact_manifest`, `artifact_manifest_digest`, `driver_factory`.

### Subject manifest (`l9-conformance/source-subject-manifest@0`, YAML)

```yaml
schema: l9-conformance/source-subject-manifest@0
source_revision: <repo>@<40-hex>
source_path: <relative path the files were taken from, e.g. src>
packages: [<importable top-level package>, ...]
files:
  - {path: <package>/<...>, sha256: "sha256:<64 hex>"}   # raw bytes
```

The subject tree holds exactly `files`; every file is inside a listed package; every package
has a bound `__init__.py`; no symlink.

### Conformance IR and fixture IR

`l9.conformance-ir/v1` is unchanged. For every obligation of every bound profile the IR
carries an obligation whose `governing_refs` contains that profile obligation's `law_ref`,
with the same `verification_class`. The fixture IR (`l9.fixture-ir/v1` or `/v2`) carries
`subject`, `law_index` (every law the IR and the case table name, with its verification class)
and no Gate action (`interface_surface.actions` absent or empty). How a fixture IR names a
non-Gate surface is a Quantum-L9/.github decision; the runner reads none of it.

### Case table `l9_local_call_cases.json`

```json
{
  "binding": "local-call/v2",
  "call_convention": "single_mapping_argument",
  "product_ref": "<closure.product_ref>",
  "closure_digest": "<closure.product_manifest_closure_digest>",
  "surfaces": {"<surface id>": "<package.module>:<callable>"},
  "cases": [
    {
      "id": "<case id>",
      "disposition": "executable",
      "source_law_refs": ["<law_ref of the fixture IR law_index>"],
      "setup": [
        {"id": "<step id>", "surface": "<surface id>", "request": {},
         "precondition": {"<dotted path>": "<literal>"}}
      ],
      "calls": [
        {"id": "<step id>", "surface": "<surface id>", "request": {}}
      ],
      "assertions": [
        {"id": "<assertion id>", "law_ref": "<one of source_law_refs>",
         "step": "<step id>", "path": "<dotted path>", "predicate": "equals",
         "operand": "<literal>"}
      ]
    }
  ]
}
```

Rules, all checked before execution (a violation refuses the run):

- **Closed shapes.** The table, a case, a step and an assertion have exactly the keys shown
  (`precondition` only on a setup step; `operand` per predicate; `blocked_by` only on an
  unresolved case).
- **Surfaces.** Non-empty. A target is `module:callable` with dotted identifiers, and its
  top-level package is one of the subject manifest's `packages`. A surface id is the product's
  public programmatic surface id; the binding is explicit, never derived by the runner.
- **Cases.** Non-empty; ids unique. Every case the IR plans (`execution_plan.cases`) is in the
  table. `source_law_refs` is non-empty and every entry is a `law_index` law.
- **Unresolved case.** `"disposition": "unresolved"` with a non-empty `blocked_by` list of
  strings. It is never called and its verdict is `unresolved`. A case that needs something the
  table cannot say (`result_contract_is`, `count_where`, an observation, a harness control, a
  parallel group) must be emitted unresolved.
- **Steps.** `setup` (may be empty) then `calls` (at least one) run in order in one process.
  Step ids are unique in the case. `request` is a JSON object. Anywhere inside it, a mapping of
  the exact form `{"$from": {"step": "<earlier step id>", "path": "<dotted path>"}}` is
  replaced by that value of the earlier step's result; any other single-key `$name` mapping
  refuses.
- **Precondition** (setup steps only): a flat map of dotted path to literal (never a mapping,
  never a reference).
- **Assertions.** At least one; ids unique in the case. `step` names a step of the case.
  `path` is a string: dotted, an integer segment indexes a list, `""` is the whole result.
  Predicates: `equals`, `not_equals`, `greater_than`, `less_than`, `includes`, `excludes`
  (each takes `operand`) and `is_present`, `is_absent`, `is_null` (none takes one). An operand
  is a literal, or exactly `{"$observed": {"step": "<step id>", "path": "<dotted path>"}}`,
  allowed only with `equals`, `not_equals`, `greater_than`, `less_than` and never naming the
  assertion's own target.

Execution, per case:

- **Call convention.** Each step calls its surface's callable with one argument: a deep copy
  of the request mapping. The module must be imported from the bound subject.
- **Typed result.** A result must be plain JSON data: exactly `dict` (string keys), `list`,
  `str`, `int`, `float`, `bool` or `None`, recursively. A subclass or any other object is
  `error`.
- **Negative outcome.** A negative witness asserts on a typed result value (for example
  `outcome == "rejected"` and a reason code). A raised exception is `error` for every case; it
  never satisfies an expectation.
- **Equality.** A boolean never equals a number; numbers compare by value (`1 == 1.0`); other
  values must have the same type; lists and mappings compare element-wise. `greater_than` and
  `less_than` order two numbers or two strings. `includes`/`excludes` test list membership, a
  substring of a string, or a key of a mapping.
- **Verdict.** `unresolved`: the case is unresolved. `error`: a call raised, a result is not
  plain data, a precondition does not hold, a `$from` or `$observed` path is absent, a
  relational target path is absent, or the values do not compare. `fail`: an assertion does not
  hold. `pass`: every step ran and every assertion holds. `is_present`, `is_absent` and
  `is_null` inspect absence and are never an error for it (Quantum-L9/.github
  `fixture_ir_v2.schema.yaml` `evaluation`).

## Consequences

- A Dependency can be run to a verifiable receipt without Gate transport, a Node runtime or a
  constellation identity. The compiler must emit the form above; nothing emits it yet, so the
  golden closure is synthetic (`testdata/dependency-closures/synthetic-dependency`).
- Consumers of receipts must accept `conformance-receipt@3` for a dependency. The factory
  (`l9-repo-template` birth conformance) reads `birth_gate.birth_passable`; that field is
  unchanged in place and meaning.
- The coverage check applies to node runs too. A node run whose IR omits an obligation its
  bound profile carries now refuses. The committed golden closures bind no profile and are
  unaffected.
- `core@2` in the catalog has the same scope as `core@1`. A consumer that selects catalog
  profiles by scope will see both once a release carrying it is pinned; `core@2` is a candidate
  and is not admitted.
- Evidence grade stays at most `candidate_authority_rehearsal`: `authority_status` is
  `candidate_not_admitted` and the profile is unpublished.

## Owner-confirmable

1. **Installed wheel versus bound source** (decision 2). Bound source plus an explicit
   installability obligation is implemented. An installed-wheel subject would be a new manifest
   schema and execution path.
2. **`source-subject-manifest@0` as the Dependency manifest**, or a published `@1`.
3. **Runner-owned executor** (decision 3) instead of accepting a compiler-rendered suite.
4. **Closed v2 field set**, including whether `fixture_case_sets` is required when no profile
   pins a set (implemented: the key is required, the list may be empty).
5. **Birth gate under no declared obligation** (decision 5): not passable. This applies to
   receipt @3 only; @1 and @2 gates are unchanged.
6. **Coverage on node runs** (decision 5): refuse. Alternative: dependency closures only.
7. **`core@2` content**: the verification class of its two obligations and the scope ruling on
   the unassigned kind requirements (profile `unresolved` U-DEP-CORE-1, U-DEP-CORE-2).
8. **Product fixture document bytes.** The runner compares the digest the closure declares
   with the digest the profile pins. It does not read the document and cannot check that the
   case table was lowered from it faithfully; that is the compiler's derivation, as the
   `pytest/v2` rendering is.
9. **Strict equality** (a boolean never equals a number) is stricter than Python `==`, which
   the compiler's copied evaluator uses for `pytest/v2`.

## Evidence

- `l9_conformance/closure.py`: `_load_v2`, `check_local_call_table`, `check_no_gate_surface`,
  `check_dependency_subject`.
- `l9_conformance/runner.py`: `_profile_coverage`, `_pinned_fixture_set`, `_lay_out_executor`,
  the @3 receipt body in `run`.
- `l9_conformance/local_call/test_l9_local_call.py`: the executor.
- `l9_conformance/receipt.py`: `SCHEMA_ID_V3`, `birth_gate(profile_coverage=...)`,
  `_profile_coverage`.
- `l9_conformance/catalog/fixture-profile-core-2.yaml`; `scripts/check_catalog.py`
  `_check_profile_law` (trace of its obligations to pinned Foundation law).
- Tests: `tests/test_dependency_closure.py`, `tests/test_catalog.py` (core@2),
  `tests/dependency_closure_golden.py` (the golden builder).
