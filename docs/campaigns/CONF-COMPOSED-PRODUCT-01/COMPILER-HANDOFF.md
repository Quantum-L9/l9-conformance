# Handoff to the compiler (`l9-semantic-compiler-engine`)

For the owner of SCE-FULL-PRODUCT-REALIZATION-01. Read against compiler `main` `16083ad8` (0.24.0).
Nothing in that repository was changed. The contract is
[ADR-003](../../adr/ADR-003-compiled-and-composed-subjects.md) section 2.

| # | What the compiler has to do | Where it is today | Accepted when |
|---|---|---|---|
| 1 | Emit `l9.conformance-closure/v3` for a dependency: the v2 fields, plus `subject.archetype_ref`, `package {dir, manifest_digest}` and `consumed_packages` | `product/dependency_closure.py` writes v2, and `birth-closure` already copies the package to `conformance/package` | the runner accepts the emitted closure with no rehearsal builder |
| 2 | Fill `consumed_packages` from the artifact manifest's own records, verbatim and in order, adding `dir`, and copy each consumed tree. `birth-closure` needs the `--consumed-package` input that `package-build` has | no such option on `birth-closure` | the composed subject runs, and a closure holding another core is refused |
| 3 | State `authority_status: admitted` only for a build whose authority revision is an admitted release, with schema digests from that release | `resources/conformance/BINDING.yaml` names v3.40.0 and `candidate_not_admitted` | the receipt records `admitted: true` with the release |
| 4 | Read a profile's status from the bound `.github` ledger instead of a constant | `_PROFILE_AUTHORITY_STATUS` in `product/compiler.py` marks every profile `candidate_not_admitted` | the lock states `admitted` for a profile the ledger holds at that digest |
| 5 | Emit a `local-witness/v1` index, or keep binding product cases as `local-call/v2` where a table suffices | no witness suite in the compiler | the composed product's witnesses run from an emitted closure |
| 6 | For a Service: the same closure with `subject.kind: service`, once a target binding of that kind is admitted (SCE-FPR-B07, B20) | refused before Stage 13 | the runner accepts it and reports only the obligations that are really open |

Two rules the runner applies to every emitted closure:

- whatever a consumed package was itself compiled against must be bound too, at the same digest;
- a file the compiler did not emit may not be importable under a compiled module's name.

The shape of 1 and 2 is executable: `scripts/build_composed_closure.py` derives it from today's
compiler output. It is a rehearsal tool and names itself as the closure's compiler.

## A consequence for composed builds

Binding `core@2` to the core changes the core's package digest although no behaviour changes. The
generated package docstring names the ImplementationIR digest, which covers the topology. The
composed product must therefore be recompiled against the new core. The runner refuses the old
pairing, which is correct.

## Accepted conformance coordinates

Take these from the release that carries ADR-003, by tag and digest. Do not pin the pull request.
