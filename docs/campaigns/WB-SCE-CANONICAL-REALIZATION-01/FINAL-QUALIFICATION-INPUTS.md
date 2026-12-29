# Final website qualification: inputs and second rehearsal

For the final receipts of `website-bot.site/quantumaipartners_com` first, then
`website-bot.site/scrapmanagement_com` (marketing pack item C08). **The runs below are rehearsals.**

## What the final run needs

From Website-Bot, for each site:

| # | Input | Why |
|---|---|---|
| 1 | The commit on `main`, 40 hex, and the path of the compile request | it is the receipt's `source_revision` |
| 2 | The whole `package-build` output, unedited: `product/`, `implementation/` and `package/` with `package/evidence/artifact-manifest.yaml` and `compilation-receipt.yaml` | the product, manifest, IR, emission record and site files are bound by digest from it |
| 3 | `package/evidence/artifact-manifest.yaml` with the target binding `admitted`: built without the pending-admission gate | a pending binding cannot give a canonical receipt |
| 4 | The exact `package-lock.json` its own build used, and its sha256 | both observed builds install from it and from nothing else |
| 5 | Its `website-bot.site-qualification/v1` record for that package, with the `dist` digest | compared with the builds observed here. It is producer evidence and is not trusted |

From others, before the run:

| # | What | Owner |
|---|---|---|
| 6 | `.github` v3.67.0 admitted (`l9.binding/astro-static-website@2` and `l9.fixture-profile/core@3`, #479) | the owner of `.github` |
| 7 | A compiler release whose authority pin is that release | l9-semantic-compiler-engine |
| 8 | That release in `foundation-releases.yaml`, and an l9-conformance release | l9-conformance |

A website does **not** need `l9.fixture-profile/core@2`. That profile covers dependencies; the website
profile is core@3.

## Rehearsal of 2026-12-29

Website-Bot `main` `42f2d2ac276a524c67d9c07e97d26dfdd5b667ee`, documents written by `npm run site:product`,
compiled by the released l9-semantic-compiler-engine 0.25.0 at `.github` v3.64.0 with the candidate binding
of `36d2c760`. Lockfiles come from Website-Bot's own `sandboxLockfileFor`. l9-conformance ran at `aa5bcd9c`.

| Site | Package manifest | Files | Routes | Obligations | Verdict | Grade | Receipt |
|---|---|---|---|---|---|---|---|
| [Quantum AI Partners](receipts/rehearsal-2/qap.json) | `6eccb49b…` | 44 | 10 | 5 of 5 qualified | `unresolved` | rehearsal | `7b718328…` |
| [Scrap Management](receipts/rehearsal-2/scrap.json) | `ba34d45d…` | 78 | 10 | 5 of 5 qualified | `unresolved` | rehearsal | `ef77e28d…` |

Against the first rehearsal, Quantum AI Partners has the same 44 site files, byte for byte. Scrap
Management has 25 files more and one changed (`src/data/site.ts`): the smaller photo copies of
Website-Bot #570. Neither receipt is birth-passable, for the two reasons the first rehearsal names.
