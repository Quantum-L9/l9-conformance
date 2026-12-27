# SCE-V025-VERIFY: read-only verification of SCE main 3c7a6b6a (v0.25.0)

Run on 2026-12-27 (UTC) on the master's order of 09:19Z. Verification only: nothing was fixed, waived
or suppressed, and no test was skipped or weakened. Every build ran in a scratch directory, outside
any repository tree. Nothing was written to l9-semantic-compiler-engine, l9-state or Quantum-L9/.github.

| Check | Verdict |
|---|---|
| (1) Determinism | **FAIL**: SCE 3c7a6b6a builds no closure for State v0.1.3. The refusal is deterministic. |
| (2) Targeted tests | **PASS**: 3466 passed and 0 product failures over 66 files. 11 environment failures were repaired in the environment and pass when run again. |
| (3) Qualify | **FAIL**: not runnable, because (1) yields no closure. STATE-BUDGET-002 is not re-qualified on v0.25.0. |
| (4) Missing v3.63.0 admission evidence | **No** effect on (1)–(3). The evidence is also no longer missing. |

## Coordinates

| Item | Value |
|---|---|
| Compiler | l9-semantic-compiler-engine `3c7a6b6ae9d4f6a0193a35c94efcc37fdf258fd5`, v0.25.0 (#252) |
| Compiler authority pin | `Quantum-L9/.github@bd9cf6641f8cd11837c5abce220381539e862227`, **Semantic Foundation v3.64.0** (#248, ADR-0022; CHANGELOG 0.25.0) |
| Subject | l9-state `884c0750abdf09f0cc01e886ca66ac94c28e41fd`, tag v0.1.3: the commit [STATE-G5-CLOSE-RUN.md](../../CONV-STATE-12-10/STATE-G5-CLOSE-RUN.md) (#41) qualified. State main has moved on (`daf0064`), but #139 to #143 change only `.github/workflows/`. |
| Subject's authority lock | `semantics.lock.yaml` `authority.baseline_revision` `218057b03a76f7af51cf51f5cc647831b1de772e` (v3.62.0). The compiler pin it was derived under is v0.24.0 `289500ee`. |
| Conformance | l9-conformance `bffaffca48e53336b4b1b7de6663f520e511039b` (#43) |
| Toolchain | Python 3.12.3. pytest 9.1.1 and ruff 0.16.1 from SCE `requirements-ci.txt`; setuptools 84.1.0 and wheel 0.46.2 from SCE `pyproject.toml` `[build-system]`. |

Correction to the brief: v0.25.0 does not stop at v3.63.0. #247 moved the pin from v3.62.0 to v3.63.0,
and #248 moved it on to v3.64.0 (`bd9cf664`) inside the same release.

## (1) Determinism: FAIL

Command, run from a git checkout of State at `884c0750`, as in `.github/workflows/qualify-state.yml`:

```
l9-semantic-compiler birth-closure --source-root . --source-revision 884c0750abdf09f0cc01e886ca66ac94c28e41fd \
  --output-dir <clean dir> --authority-root <.github checkout>
```

| Run | Compiler | Authority root | Exit | Output tree | stdout sha256 |
|---|---|---|---|---|---|
| v025-218-1 | 3c7a6b6a | `218057b0` (State's lock, as the workflow does) | 2 | none written | `06f6fd8d006f0a4c27bebc1fda44207300c70d5b1c749906d423edf2f707a000` |
| v025-218-2 | 3c7a6b6a | `218057b0` | 2 | none written | `06f6fd8d…a000` |
| v025-bd9-1 | 3c7a6b6a | `bd9cf664` (the compiler's own pin, diagnostic) | 2 | none written | `06f6fd8d…a000` |
| v025-bd9-2 | 3c7a6b6a | `bd9cf664` | 2 | none written | `06f6fd8d…a000` |
| control | v0.24.0 `289500ee` | `218057b0` | 0 | `closure_compiled`, 48 files | — |

Both clean builds refuse with byte-identical output, so the refusal is deterministic. No closure or
node artifact is produced, so there is no sha256 manifest to record or compare. Because the acceptance
asks for a built artifact, the check fails.

The refusal is `status: refused`, `typed_failure: l9.semantic-compiler.error/UNSATISFIED_PRECONDITION`
("the product requires a conformance closure that cannot be built"). Every resolved-manifest gate is
false: `admission_authority_resolved`, `admission_requirements_resolved`,
`architecture_obligations_resolved`, `authority_boundaries_valid`, `conformance_requirements_resolved`,
`dependency_identity_dimensions_resolved`, `derived_authority_lock_verified`,
`product_archetype_resolved`, `product_kind_resolved`, `product_topology_schema_valid`,
`source_product_topology_valid` and `unresolved_hard_semantic_gaps_empty`.

Cause, from `product-build` over the same inputs: State's authority lock is not verified. The reported
items are `authority_lock:authority_revision_not_verified`,
`authority_lock:source_revision_incoherent_or_not_current`, and `authority_lock:source_revision:<catalog>`
for all 13 locked catalogs. Six catalogs also report `authority_lock:source_not_admitted_canonical:<catalog>`:
authority_model, binding_catalog, compilation_profiles, product_kinds, product_topology.schema and
technology_capabilities. Then `authority_lock:applicable_catalogs_unresolved`. In
`src/l9_semantic_compiler/product/compiler.py`, the lock verifier refuses a `baseline_revision` other
than `_CANONICAL_AUTHORITY_REVISION`, and catalog bytes other than the compiler's pinned bytes.
Every other gate is false because the lock is unverified.

This is the documented behavior of v0.25.0 (CHANGELOG 0.25.0, "Authority pin v3.64.0 (#248,
ADR-0022)"): "With `--authority-root`, a lock derived at `218057b0` or earlier is not verified and the
product is unresolved. A consumer derives its lock again with `product-lock`." State v0.1.3 has not
derived its lock again. This lane does not judge whether the compiler or State should move. Deriving
State's lock again would change the subject, which is outside a read-only lane.

Diff against the conf#41 build:

| | conf#41 (State 0.1.3, compiler v0.24.0) | This run (State 0.1.3, compiler v0.25.0) |
|---|---|---|
| `closure.json` sha256 | `74c52f342bb089d79d3c4a636031034ef84953cf3795c3fa48eb7bf941c77586` | none |
| Node artifact manifest | `sha256:1a84a4c2bbf6c52c5b7880007e60e7ea309ebfd7003dfc2ed479be12757de0c3` | none |
| IR / fixture IR | `sha256:9e74259f…c1bc` / `sha256:2d0ac9dd…fd0a` | none |
| Product manifest closure | `sha256:10c885a0…c311` | none |
| Files changed | — | all: nothing is produced |

The control shows that this environment reproduces conf#41. Compiler v0.24.0 over the same State
checkout and authority root wrote a `closure.json` byte-identical to the committed
`STATE-G5-CLOSE/receipts/closure.json` (sha256 `74c52f34…7586`). The output manifest of the control
(sha256 over the sorted list of `sha256sum` lines for its 48 files) is
`9e3a70175a5507249940a55a8c5a36a49151c37903bb9caba6f8d529d0960d18`.

An earlier attempt ran against `git archive` exports instead of checkouts. There the control also
refused, with `authority_lock:authority_revision_unavailable`: the compiler reads the authority
revision from git. Those runs are discarded as environment defects. All results above are from git
checkouts.

## (2) Targeted tests: PASS

The run was in a git checkout of SCE at 3c7a6b6a, in a fresh venv (`pip install -e .`). The selection
has 66 files, de-duplicated:

- **pin**: 46 test files that name the authority pin. They match `bd9cf664`, `_CANONICAL_AUTHORITY_REVISION`
  or `authority/admitted`; this includes the files covering `_behavior_authority` / `_behavior_catalogs`
  (`test_generated_behavior_node.py`, `test_generated_behavior_dependency.py`) and every
  `test_authority_pin_move*.py`.
- **changed**: 48 test files that `7bae748..3c7a6b6` (#245 to #252) changed.

28 files are in both groups. The whole selection ran in one call, as literal paths.

The first run had 3455 passed, 11 failed, 9 skipped and 1 xfailed (22 min 58 s). Each of the 11
failures was an environment defect:

- 9 were `No module named ruff`: `ruff` is pinned in SCE `requirements-ci.txt`, which the venv lacked.
- 2 were `No module named 'setuptools'`: these are wheel builds, and the build backend is pinned in
  `pyproject.toml`.

The fix was to install `requirements-ci.txt` plus `setuptools==84.1.0` and `wheel==0.46.2`. No test
was touched. Run again in that environment, the 11 failures plus the rest of their parametrized and
module neighbours gave **15 passed, 0 failed**.

The 11 tests run again:

- `test_generated_behavior_dependency.py`: `test_each_generated_surface_is_one_export_and_nothing_is_composed` and `test_the_wheel_is_installed_and_every_example_holds_outside_the_repository`
- `test_generated_behavior_node.py`: `test_an_object_of_another_package_is_annotated_as_the_formatter_lays_it_out`, and `test_the_node_is_labelled_linted_and_never_realized` `[orders]` and `[slots]`
- `test_package_build.py`: `test_the_emitted_tree_builds_installs_and_imports`
- `test_python_dependency_package.py`: `test_the_generated_python_is_accepted_by_the_core_lint_preset`
- `test_python_node_lint.py`: 4 tests (the whole file, 8 tests, was run again)

The 9 skips are the tests' own external-runtime conditions; none was added by this run:

- 4 need `L9_CONFORMANCE_PYTHON`.
- 4 need `L9_GATE_RUNTIME_PYTHON` with constellation-node-sdk.
- 1 needs an l9-deploy checkout beside the repository. The pins it cross-checks are verified unconditionally.

The 1 xfail is in `test_scu_p0_auditor_admission_witness.py`.

| Group | Files | Passed | Failed (first run) | Skipped | Xfailed |
|---|---|---|---|---|---|
| pin | 46 | 2228 | 2 (both environment; pass when run again) | 2 | 0 |
| changed | 48 | 2498 | 10 (all environment; pass when run again) | 9 | 1 |
| all 66 files | 66 | 3455 (+11 when run again = 3466) | 11 → 0 | 9 | 1 |

Per file, first run, as passed | failed | skipped | xfailed:

| File | Group | Passed | Failed | Skipped | Xfailed |
|---|---|---|---|---|---|
| `tests/test_a04b_revision_coherence.py` | pin | 81 | 0 | 0 | 0 |
| `tests/test_acceptance_l9_state.py` | pin+changed | 20 | 0 | 0 | 0 |
| `tests/test_admitted_behavior_route.py` | pin+changed | 9 | 0 | 0 | 0 |
| `tests/test_authority_pin_move.py` | pin+changed | 24 | 0 | 0 | 0 |
| `tests/test_authority_pin_move_v3_47.py` | pin+changed | 13 | 0 | 0 | 0 |
| `tests/test_authority_pin_move_v3_48.py` | pin+changed | 22 | 0 | 0 | 0 |
| `tests/test_authority_pin_move_v3_55.py` | pin+changed | 29 | 0 | 0 | 0 |
| `tests/test_authority_pin_move_v3_62.py` | pin+changed | 25 | 0 | 0 | 0 |
| `tests/test_authority_pin_move_v3_63.py` | pin+changed | 12 | 0 | 0 | 0 |
| `tests/test_authority_pin_move_v3_64.py` | pin+changed | 24 | 0 | 0 | 0 |
| `tests/test_behavior_contract.py` | changed | 168 | 0 | 0 | 0 |
| `tests/test_behavior_contract_cases.py` | changed | 177 | 0 | 0 | 0 |
| `tests/test_behavior_pilot_c3.py` | pin+changed | 5 | 0 | 0 | 0 |
| `tests/test_binding_without_gate_transport.py` | changed | 5 | 0 | 0 | 0 |
| `tests/test_birth_closure.py` | pin | 28 | 0 | 0 | 0 |
| `tests/test_composition_root_consumer_lifecycle.py` | changed | 60 | 0 | 0 | 0 |
| `tests/test_consumed_packages.py` | changed | 15 | 0 | 0 | 0 |
| `tests/test_content_to_record_specimen.py` | pin+changed | 8 | 0 | 0 | 0 |
| `tests/test_declared_shapes.py` | pin | 478 | 0 | 0 | 0 |
| `tests/test_dependency_realization_seam.py` | pin+changed | 21 | 0 | 0 | 0 |
| `tests/test_fixture_lowering.py` | changed | 22 | 0 | 0 | 0 |
| `tests/test_generated_behavior_closure.py` | changed | 10 | 0 | 0 | 0 |
| `tests/test_generated_behavior_conformance.py` | changed | 1 | 0 | 4 | 0 |
| `tests/test_generated_behavior_dependency.py` | changed | 115 | 2 | 0 | 0 |
| `tests/test_generated_behavior_node.py` | changed | 129 | 3 | 2 | 0 |
| `tests/test_generated_suite_traceability.py` | pin | 16 | 0 | 0 | 0 |
| `tests/test_harness_data_files.py` | pin | 9 | 0 | 0 | 0 |
| `tests/test_implementation.py` | pin+changed | 42 | 0 | 0 | 0 |
| `tests/test_json_schema_2_bounds.py` | changed | 48 | 0 | 0 | 0 |
| `tests/test_json_schema_2_candidate.py` | changed | 46 | 0 | 0 | 0 |
| `tests/test_mi_activation_lane_a.py` | pin+changed | 31 | 0 | 0 | 0 |
| `tests/test_named_target_binding.py` | changed | 38 | 0 | 0 | 0 |
| `tests/test_node_deploy.py` | changed | 41 | 0 | 1 | 0 |
| `tests/test_node_docs.py` | changed | 25 | 0 | 0 | 0 |
| `tests/test_package_build.py` | pin | 35 | 1 | 0 | 0 |
| `tests/test_pattern_derivation_lock.py` | pin | 39 | 0 | 0 | 0 |
| `tests/test_per_class_conformance.py` | pin | 30 | 0 | 0 | 0 |
| `tests/test_port_obligation_ir_conformance.py` | pin | 34 | 0 | 0 | 0 |
| `tests/test_product.py` | pin+changed | 164 | 0 | 0 | 0 |
| `tests/test_python_dependency_package.py` | pin+changed | 65 | 1 | 0 | 0 |
| `tests/test_python_node.py` | pin+changed | 47 | 0 | 2 | 0 |
| `tests/test_python_node_lint.py` | changed | 4 | 4 | 0 | 0 |
| `tests/test_reference_integrity.py` | pin | 27 | 0 | 0 | 0 |
| `tests/test_rehearsal_state.py` | pin | 12 | 0 | 0 | 0 |
| `tests/test_rehearse_product.py` | pin+changed | 18 | 0 | 0 | 0 |
| `tests/test_release_identity.py` | pin | 12 | 0 | 0 | 0 |
| `tests/test_repository_operations.py` | pin | 29 | 0 | 0 | 0 |
| `tests/test_sce06_authority_convergence.py` | pin | 22 | 0 | 0 | 0 |
| `tests/test_sce_br01_authority_activation.py` | pin+changed | 33 | 0 | 0 | 0 |
| `tests/test_sce_gdr_01_baseline.py` | pin+changed | 5 | 0 | 0 | 0 |
| `tests/test_sce_gdr_e3_templated_text.py` | changed | 25 | 0 | 0 | 0 |
| `tests/test_scu_a3_pattern_port_obligations.py` | pin+changed | 49 | 0 | 0 | 0 |
| `tests/test_scu_a4_obligation_binding_satisfaction.py` | pin+changed | 34 | 0 | 0 | 0 |
| `tests/test_scu_impl_ir_v2_candidate.py` | pin+changed | 23 | 0 | 0 | 0 |
| `tests/test_scu_p0_auditor_admission_witness.py` | changed | 5 | 0 | 0 | 1 |
| `tests/test_scu_w2_rg02_dependency_selection.py` | pin | 29 | 0 | 0 | 0 |
| `tests/test_seeds.py` | pin+changed | 7 | 0 | 0 | 0 |
| `tests/test_selfhost.py` | pin | 10 | 0 | 0 | 0 |
| `tests/test_stage13_declaration_shape.py` | pin+changed | 333 | 0 | 0 | 0 |
| `tests/test_static_site.py` | pin+changed | 59 | 0 | 0 | 0 |
| `tests/test_structural_requirements.py` | changed | 140 | 0 | 0 | 0 |
| `tests/test_topology_inputs_build.py` | changed | 153 | 0 | 0 | 0 |
| `tests/test_topology_provider_inputs.py` | pin+changed | 128 | 0 | 0 | 0 |
| `tests/test_w2_rg03_distribution_plan.py` | pin+changed | 21 | 0 | 0 | 0 |
| `tests/test_witness_state_unmodified.py` | pin | 2 | 0 | 0 | 0 |
| `tests/test_workflow_spec_seed_schema.py` | pin | 64 | 0 | 0 | 0 |

Full suite NOT RUN (gate): the whole catalog belongs to CI.

## (3) Qualify: FAIL

The qualify path at `bffaffca` takes a work directory with `closure/` from `birth-closure`
(`.github/workflows/qualify-state.yml`, steps "Realize the closure" and "Lay out the runner's work
directory"). (1) produced no closure, so `l9-conformance-run --qualify` was not run against a v0.25.0
build. STATE-BUDGET-002 is **not shown to be still `qualified`** on v0.25.0: there is no receipt
verdict, closure digest or receipt field to compare.

What remains true is the conf#41 record, which is unchanged and not re-run here:

- STATE-BUDGET-002 `qualified`, receipt `l9-conformance/conformance-receipt@2`, `receipt_digest`
  `sha256:9fe1325f48f8003c73880bd3c201f2f4b808982b8d5eff8889d5ac1f6a331b00`.
- Closure `l9.conformance-closure/v1`, sha256 `74c52f34…7586`, compiler 0.24.0, `authority_status`
  `candidate_not_admitted`.
- `overall_verdict` `unresolved`, `evidence_grade` `candidate_authority_rehearsal`.

It covers compiler v0.24.0 only.

Closure schema: conf#42 (`674f22d`) added `l9.conformance-closure/v3` with receipt @4, and #43 added
v4 with receipt @5 for websites. The State path in conf#41 consumed closure v1 and emitted receipt @2.
v0.25.0 emitted no closure here, so which version it would emit for State, and which receipt the
runner would then write, is UNKNOWN from this run.

## (4) The v3.63.0 admission evidence: No

The brief says that, per #247, the v3.63.0 admission evidence is missing from Quantum-L9/.github main.
SCE's `docs/evidence/authority-pin-v3.63.0/PIN-MOVE.md` records the same thing ("not on `main` when
this was written"). The evidence shows three things:

1. **It is no longer missing.** At `.github` origin/main `bd636be8` (fetched 2026-12-27):
   - `docs/semantic-foundation/admission-evidence/v3.63.0.json` was added by `6112932` at
     2026-12-26T21:09:03Z ("record v3.63.0's captured admission evidence").
   - `v3.64.0.json` was added by `6228a07` at 2026-12-26T23:06:03Z.
   - `61ca625` ("deliver admission evidence with the governance App") then repaired the delivery
     path. `v3.63.0.json` is also in the tree of the compiler's pin `bd9cf664`; `v3.64.0.json` is not
     (it landed after that revision).
2. **(1) does not depend on it.** The refusal is State's authority lock failing verification against
   the compiler's pinned revision and catalog bytes. `src/l9_semantic_compiler/` reads no admission
   evidence: `admission-evidence` and `admission_evidence` occur nowhere under `src/`.
3. **(2) and (3) do not depend on it.** The tests passed without it being read. (3) was not reachable
   for the reason in (1). l9-conformance reads only the **v3.64.0** evidence, by digest
   (`l9_conformance/foundation/foundation-releases.yaml`, used by its composed and site paths).

No credential was sought, and nothing in `.github` was touched.

## Reproduction

Sources were staged as local git clones at the exact commits above. Two venvs were used: SCE
3c7a6b6a in one, and SCE v0.24.0 in another for the control. The control's closure must equal the
conf#41 bytes. The test call is in (2).
