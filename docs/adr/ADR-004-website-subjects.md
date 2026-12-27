# ADR-004: Website subjects, website criteria, and receipt @5

- **Status:** Proposed (2026-12-27). It becomes Accepted when the owner merges it. The rulings
  under "Owner-confirmable" take effect with that acceptance.
- **Decision source:** campaign WB-SCE-CANONICAL-REALIZATION-01 and the operator's instruction of
  2026-12-27: independent conformance for websites still has to be built in l9-conformance.
- **Extends:** ADR-003. Closures v1 to v3, receipts @1 to @4 and profiles core@1 and core@2 keep
  their bytes and their meaning.

## Context

Quantum-L9/.github v3.64.0 admits the product kind `website`, the archetype
`l9.website-archetype/static-client-site@1` and the binding `l9.binding/astro-static-website@1`. The
compiler now compiles a website to its complete site source (compiler ADR-0024) and states that
realization is not claimed before independent conformance. This runner could not give it any: every
closure it reads carries an executable suite, and a website has nothing to call.

## Decision

### 1. Closure `l9.conformance-closure/v4`

A closed field set for `subject.kind: website` only: `product_ref`, `source_revision`, `subject`
(`kind`, `archetype_ref`), `package` (`dir`, `manifest_digest`), `profile_refs`,
`authority_revision`, `authority_status` and `compiler`. It has no IR, fixture IR or suite, because
there is no case to run. The compiler emits no such closure and leaves the binding to the consumer,
so `scripts/build_site_closure.py` derives one from a package. The runner verifies all it states.

Before anything is judged the run verifies the tree byte for byte against the artifact manifest,
the compilation receipt, the product, the authority, what every file was read from, and that every
declared route names an emitted file. A file edited by hand refuses. `admitted` is recognized from
the pinned release record exactly as in ADR-003, and also requires the package's binding and
archetype to be website ones of that release.

### 2. `l9.fixture-profile/core@3`: five obligations, each existing law

| Obligation | Law | Evidence |
|---|---|---|
| publishable artifact | `kinds.website.requires publishable_site_artifact` | two builds complete, are identical, and yield files |
| declared origin | `kinds.website.requires declared_public_origin` | every page states its own https address, all at one origin |
| no implicit Gate registration | `kinds.website.forbidden implicit_gate_registration` | source inspection |
| declared routes | archetype `declared_public_routes` | each route is served by one built file, and nothing else is published |
| no request-time execution | archetype `forbidden request_time_server_execution` | source inspection |

The profile is a candidate, in no release's ledger. The laws it does not carry are listed in it,
with the reason. It names no visual, accessibility, performance or content criterion, because the
law names none: those stay the product's own release policy.

### 3. Builds are observed outside the run and judged inside it

`python -m l9_conformance.site.build_probe` builds the recorded files twice in new directories, from
the caller's lockfile, installing the dependencies again for each, without install scripts, and without
the caller's proxy or credentials in the build. A package that ships a lockfile of its own refuses,
because the build would not use the recorded one. It writes `l9-conformance/site-build-evidence@1`, which states observations and no verdict. The
run reads it only when the caller binds its sha256, and judges it with the pinned criteria
`l9-conformance/site-criteria/website@1`.

### 4. The source rules allow, they do not forbid

A list of forbidden files passes whatever it forgot, and a hosting platform can run code from many
places. So the criteria name what a static site is made of: the files per directory, the host
settings, the build commands, the sources a dependency and the site configuration may come from.
Anything else is a finding until the criteria name it. Rules that search text stay for what an
allowed file can still hold: a server output, an adapter, a page rendered on request, a Gate
registration. They can report a mention that is harmless; they cannot follow a value computed at run
time, which is why a module named at run time is itself a finding.

### 5. Receipt @5

Every obligation stays `unresolved`: none is replayed, so none can pass. What was established is its
qualification. The birth gate requires every declared obligation qualified, the `canonical` grade,
and a profile for each class the archetype requires. The receipt carries the observation, so
verification judges the builds, and everything that follows from the names of the source files, again
from the receipt alone. `l9_conformance.site.run.rederive` also
inspects the source again, given the closure.

## Consequences

- No website receipt can be `canonical` yet. That needs core@3 in the admitted ledger of a recorded
  release and, for a package compiled at a candidate authority, that authority's admission.
- The package pins the site's direct dependencies only. The lockfile is the caller's and is recorded.
- A site with an unusual but harmless file or setting fails until the criteria name it.
- Evidence is about the built site. A deployed origin is not looked at.
- The runner's top-level module set is unchanged. `l9_conformance/site` is bound by
  `producer_identity.site_code_digest`.

## Owner-confirmable

- The verification class of each of the five obligations (core@3 `verification_class_ruling`).
- The laws left out of the class profile (core@3 `kind_requirements_scope`).

## Evidence

- `tests/test_site.py`: conforming site, ordinary variants of it, every rule broken, every refusal,
  tampered receipts.
- An adversarial review of the first version found eight classes of defect, among them five hosting
  forms of request-time code and a second build that reused the first one's cache. Each is a test now.
- Two real packages, the Quantum AI Partners and Scrap Management sites, compiled by
  l9-semantic-compiler-engine `16083ad8` at candidate authority: all five obligations qualified on each, two identical builds,
  grade `candidate_authority_rehearsal`, not birth-passable
  ([results](../campaigns/WB-SCE-CANONICAL-REALIZATION-01/README.md)).
