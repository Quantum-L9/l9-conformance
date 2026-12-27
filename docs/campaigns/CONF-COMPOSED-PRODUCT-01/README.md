# CONF-COMPOSED-PRODUCT-01: compiled and composed subjects

Closes the l9-conformance side of compiler blockers SCE-FPR-B09 and SCE-FPR-B19, and qualifies
Advertising-Bot as the first subject. The design is
[ADR-003](../../adr/ADR-003-compiled-and-composed-subjects.md).

Runs of 2026-12-27 with l9-conformance 0.4.0 at `85c6b3d` (later commits change no runner code).
Subject source: l9-wip #58 at `33f827dd`, compiled by l9-semantic-compiler-engine 0.24.0 `e4609d54`
under `.github` v3.64.0 `bd9cf664`.

## Results

| Subject | Cases | Obligations | Verdict | Grade | Birth-passable | Receipt |
|---|---|---|---|---|---|---|
| [Core, as compiled](receipts/core.json) | 124 of 124 pass | 32 of 32 pass | `pass` | rehearsal | no | `428901a3…` |
| [Core, with core@2 bound](receipts/core-with-core-2.json) | 124 of 124 pass | 32 pass, 2 qualified | `unresolved` | rehearsal | no | `b2c6c7c0…` |
| [Service rehearsal](receipts/service-rehearsal.json) | 42 pass, 6 have no witness | 42 pass, 56 open | `unresolved` | rehearsal | no | `d57d3573…` |

- **Core.** The seven generated decision functions agree with every product case. Installation was
  judged apart from behaviour, from a wheel that was really built and installed. With core@2 bound,
  one birth-gate reason is left: the grade, which needs core@2 to be admitted. The verdict there is
  `unresolved` because a qualification never rewrites the verdict of an obligation replay cannot prove.
- **Service.** All 42 witnesses passed, and each imported both the service and the core it was compiled
  against, `sha256:b0e6b47e…`. This is a rehearsal and not operational evidence: the ports are
  reference ports, and the service was compiled as `kind: dependency` because no Service target
  binding is admitted. `decisions_adapter.py` is handwritten, and the receipt names it as uncompiled.
- **Open in the service:** 37 obligations need runtime evidence and 19 replay obligations have no
  complete witness.

Refused, as they must be:

| Closure | Refusal |
|---|---|
| the service with another build of the core | `package manifest digest mismatch: bound sha256:b0e6b47e…, actual sha256:bde6a8d7…` |
| the service with a valid receipt about another build of the core | `is about l9.advertising-bot at sha256:bde6a8d7…, which the subject does not consume` |

The closures were derived by `scripts/build_composed_closure.py`, because the compiler does not emit v3
yet. The core with core@2 used a scratch copy of the topology. Neither is a product release.

## Open, by owner

| # | What | Owner | Unblocks |
|---|---|---|---|
| 1 | Accept ADR-003 by merging it | l9-conformance owner | everything below |
| 2 | Admit `core@2`: [packet](FOUNDATION-ADMISSION-PACKET.md) | `.github` owner | a canonical grade for the core |
| 3 | Emit closure v3: [handoff](COMPILER-HANDOFF.md) | compiler campaign | runs without the rehearsal builder |
| 4 | Declare `core@2` and `repository.birth_class` | Advertising-Bot (l9-wip #58) | profile coverage of the real core |
| 5 | Service target binding (SCE-FPR-B07) and generated adapter (B16) | FND-COMPOSITIONAL-REALIZATION-01 | a subject of kind `service` |
| 6 | PostgreSQL provider binding (B17) and runtime evidence | the same campaign, then the product | the 37 runtime obligations |
| 7 | Witnesses for the 6 named cases that have none | Advertising-Bot | part of the 19 replay obligations |
| 8 | Conformance profiles for a Service | `.github` and l9-conformance, once 5 is admitted | profile coverage of the service |
