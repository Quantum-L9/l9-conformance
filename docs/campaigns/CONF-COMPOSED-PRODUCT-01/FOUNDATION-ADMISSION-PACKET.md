# Admission packet: `l9.fixture-profile/core@2`

**Prepared, not submitted.** Only the owner of `Quantum-L9/.github` admits it, through that
repository's `ops/admit-profiles.py` and the owner's `ADMIT-SUBJECT` record. No pull request, branch
or comment was made there.

## Subject

| Field | Value |
|---|---|
| Profile | `l9.fixture-profile/core@2`, class `core` |
| Scope | kind `dependency`, archetype `l9.dependency-archetype/semantic-subsystem@1` |
| File | `l9_conformance/catalog/fixture-profile-core-2.yaml` |
| Digest | `sha256:4a8bd5aaf45dad4c6edbda665ab196c2ae4e7ef8a1c435d6f55c0d0baceb68e3` |
| Law | `.github` v3.64.0 `bd9cf6641f8cd11837c5abce220381539e862227`. The three cited files are byte-identical at `c5899802` (v3.65.0, merged 2026-12-27) |
| Change | one entry under `source_classes.conformance_profiles.admitted_profiles` in `semantics/projection_profiles.yaml` |

The status word in the file stays `candidate` after admission, because the ledger pins the bytes. The
four authoritative-state profiles were admitted the same way.

## Evidence

- **The admission tool's own check passes.** `ops/admit-profiles.py check` at `.github` `c5899802`,
  with a compiled `birth-requirements.json` of the Advertising-Bot core, reports `admissible` and no
  gap. [Output](admit-profiles-check.json).
- **The profile can be met and can fail.** The compiled core meets both obligations. A package that
  registers with the Gate, or whose installation differs from the bound bytes, does not
  (`tests/test_composed_closure.py`).
- **Both earlier Unknowns are ruled**, with their reasons in the profile: U-DEP-CORE-1 in
  `verification_class_ruling` and U-DEP-CORE-2 in `kind_requirements_scope`.

## What the owner decides

1. Accept the two rulings, by merging ADR-003 here.
2. Admit this digest in `.github`.

## Order

1. Merge the l9-conformance pull request. The admission needs its commit on `main` as
   `--catalog-revision`.
2. The product declares the profile (below) and is compiled, which gives `birth-requirements.json`.
3. Run `ops/admit-profiles.py check`, then `apply`, and take the release through the normal admission.
4. In l9-conformance, run `scripts/pin_foundation_release.py --pin <release>`, update the pinned
   digest and release. Only then can a receipt be canonical.

## Needed from the product (Advertising-Bot, l9-wip #58)

The check above used a scratch copy of the topology, compiled to
[birth-requirements.json](birth-requirements.json), the input `ops/admit-profiles.py` reads. It had these three
additions:

- `conformance.profile_refs: ['l9.fixture-profile/core@2']`;
- a decision record under `unknowns.non_material` with
  `decided_profile_identities.by_class: {core: l9.fixture-profile/core@2}`;
- the new topology digest in `repository-spec.yaml`.

`repository.birth_class` is also undeclared, and a dependency has no default. The factory needs it for
a birth; the conformance receipt does not.
