# WB-SCE-CANONICAL-REALIZATION-01: independent conformance of a compiled website

The design is [ADR-004](../../adr/ADR-004-website-subjects.md). Runs of 2026-12-27 over the two
sites Website-Bot qualifies the campaign with, compiled by l9-semantic-compiler-engine `16083ad8`
(compiler version 0.24.0) at `.github` candidate revision `36d2c760`.

A second rehearsal on current sources, and what the final run needs, are in
[FINAL-QUALIFICATION-INPUTS.md](FINAL-QUALIFICATION-INPUTS.md).

## Results

| Site | Files | Routes | Built files | Obligations | Verdict | Grade | Birth-passable | Receipt |
|---|---|---|---|---|---|---|---|---|
| [Quantum AI Partners](receipts/qap.json) | 44 | 10 | 21, twice identical | 5 of 5 qualified | `unresolved` | rehearsal | no | `7ba04dfe…` |
| [Scrap Management](receipts/scrap.json) | 53 | 10 | 30, twice identical | 5 of 5 qualified | `unresolved` | rehearsal | no | `eb05b1c1…` |

- **What it establishes.** The files the compiler recorded build into a static site without anything
  else but the recorded lockfile. Every declared route is served by one built file and nothing
  undeclared is published. Every page states its own address at one https origin. The source has no
  Gate registration and no code that runs on request.
- **What it does not.** Nothing was deployed or looked at in a browser. Accessibility, performance and
  layout are Website-Bot's release policy. Each package states 23 residual obligations of its compiler,
  and they are recorded, not judged.
- The verdict stays `unresolved` because no website obligation is proven by fixture replay.
- Toolchain: node v22.24.0, npm 10.9.9, Linux. Lockfile digests are in the receipts.

Both birth gates name the same two reasons:

| Reason | Closed by |
|---|---|
| the grade is a rehearsal | admission of `l9.fixture-profile/core@3` and of `l9.binding/astro-static-website@2`, by the human CTO in `Quantum-L9/.github`; then that release in `foundation-releases.yaml` |
| the archetype's conformance classes are not known | the same release: the packages were compiled at a candidate revision, which no record holds |
