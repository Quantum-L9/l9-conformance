# QUALIFICATION-ROLLOUT: how a new product comes to need a qualification, and how the existing ones follow
Brief-SHA256: 04abe32a8fa6e3627a9eae3b74c04c932ee4b8ddf43a097d7cc7273136941d3a

**This is a proposal. Nothing in it is in effect**, and nothing was changed, sent or switched on. Every date needs the operator's word first.

- **New products.** The check exists. The repository factory already refuses a birth whose receipt does not pass, but only when the product itself
  asks for the check. The proposal takes that choice away for a product born on or after a set date. Proposed: **2027-03-01**.
- **Existing products.** First a weekly report, then one step at a time in the order of risk. Only a product's owner can turn its report into a
  refusal.
- **What limits both.** Three of the eleven archetypes have an admitted profile. No product on the list has a receipt that is current and of the
  grade `canonical`.

Read on 2027-01-02: `Quantum-L9/.github` at `ea089846f427d022078d2d6db6b9d766a0adb585`, l9-conformance at
`b34fa39dbe5484acd654d06fa7b36d560a6e8f9d`, and each product at its `main` of that day. Two repositories of the platform are private and have no
name here: the **factory**, which creates repositories (at `48017bae`), and the **deployment platform** (at `1894fefa`). What is said about them
cannot be checked from public files.

# Part A: new products

## 1. Where the rule is checked

**In the factory, in the stage that activates a new repository: `scripts/birth-runner/birth_activation.py`, lines 721 to 812.** It is the only
place found where a product is refused today for want of a passing receipt. That stage:

- compiles the product's closure from the published commit;
- asks that `.github` has admitted every profile (`semantics/projection_profiles.yaml`);
- runs l9-conformance at a pinned release (v0.5.1, `cf8472fa`);
- stops unless the receipt says `birth_passable: true`, and commits the receipt to the new repository.

**The gap is in lines 741 to 754.** If the product's topology does not say `conformance.final_conformance_required: true`, the stage records
`NOT_REQUIRED` and goes on. The blank topology in `.github` leaves that field `null` (`templates/semantic-authoring/product-topology.yaml`, line
231). Only a service cannot opt out (`activation_support.py`, `require_checked`).

Other places looked at:

| Place | Why not there |
| --- | --- |
| `.github` `semantics/repository_registry.yaml`, entries | An entry is proposed before activation, so there is no receipt yet. The file says itself that an entry admits no product (`factory_born_entries`) |
| `.github`, the same file, `active_l9_scope.members` | It would catch every way in, hand-made repositories too. But `.github` holds no receipts, so its check would have to read other repositories. It would be a second gate |
| `.github` `policies/repo-classes.yml`, state `conformance_verified` | It names the evidence, a conformance receipt. Only the test of that file was found to read it |
| `.github` `l9.contract/product-release@1` (`semantics/contracts.yaml`) | It is the law for a release: required evidence that is missing, stale or failed cannot count as success. No file was found that records such an admission |
| l9-ci-core | It reads the product kind from `.l9/ci.json`, for the routing rules of a node. No check of a receipt was found. It runs for every repository, so a mistake would reach all of them |
| The deployment platform | Too late, and it could stop releases of today. No check of a receipt was found |
| l9-conformance | It issues the evidence and decides nothing about admission (ADR-001) |

### What "newly admitted" means

| | |
| --- | --- |
| Event | The factory activates a repository for the first time and finds a product in it, a `product-topology.yaml` |
| File | `.l9/birth-receipt.json` in that repository: `born_at`, and the commit of `.github` that applied. The root commit carries its digest |
| Date | `born_at` is on or after `qualification_required_from`, a new field in `.github` `policies/repo-classes.yml`, read at the commit the birth receipt names |

- **No existing product falls under it by accident.** None was born on or after the date. Most have no birth receipt, and that means "existing".
  A second activation of an older repository keeps the old `born_at`.
- **Without the field there is no rule.** Taking the field out is the way back.
- **A repository made by hand is not covered.** It gets a registry entry without a product kind (`organization_admission`). The weekly report of
  Part B names every one first seen after the date. That is a report and no second gate, so a product can still get around the rule this way.

## 2. What "independent" means

"At birth" is the run in the factory. "Later" is anybody who reads the receipt afterwards.

| | Condition | Decided at birth | Decided later |
| --- | --- | --- | --- |
| 1 | l9-conformance made the receipt | Yes. The factory starts the runner itself | **Somebody's word.** The receipt names its producer and is not signed (ADR-003, ADR-008) |
| 2 | It was a released version, by commit and digest | Yes. `assert_checkout_at` compares the commit and refuses a changed checkout | **Somebody's word.** `producer_identity` holds a version and a digest of the code, and `verify_receipt` compares neither with a release |
| 3 | It is about this commit | Yes. The factory hands over the commit it published | **Somebody's word.** The recorded receipts say so themselves: `source_revision_basis: caller_supplied` |
| 4 | It is about these files | Yes. Each file is in it with its digest | Yes, for whoever has the files and compares them |
| 5 | The profiles are admitted | Yes. `require_admitted` and `require_closure_admitted` | For the grade `canonical` yes: it is compared with the recorded releases (`receipt.py`, `_verify_authority`). For a rehearsal no |
| 6 | The product did not influence the result | **Only in part.** A dependency's own code runs beside the judge in the sandbox, and a node's run is not isolated. A hostile product could | The same |
| 7 | The product cannot change it afterwards | Does not arise yet | **No.** The receipt lies in the product's repository. Whoever can write there can write another one with a right digest |
| 8 | It was verified again where it is read | No. The factory takes the runner's own gate | Only if the reader calls `verify_receipt`, which derives the verdicts again. No digest can show that the run took place |

**For new products this is enough to start.** Conditions 1 to 5 are decided at birth, because the factory runs the judge itself and reads no
receipt that somebody brought. **For a receipt that is handed over it is not enough.** So the report in Part B runs the judge itself too. Closing
1, 2, 3 and 7 for a later reader needs a signed run. [STEP9-ADMISSION-PACKET](STEP9-ADMISSION-PACKET.md), section 4, names that as option B, and
nothing of it exists.

## 3. A product whose archetype has no admitted profile

**The answer: it is born, it is marked as waiting for its qualification, and it has no automatic releases until it has passed.** It does not count
as an admitted product. So no product is newly admitted without a qualification, and nobody's work stops.

| | |
| --- | --- |
| What it may do | Everything in its repository: develop, merge, test, run on its own machines, be used in another product's tests |
| What it does not get | Releases through the release engine. The factory leaves `.l9/release.json` out, which it can do today (`release_enrollment.py`, policy `hold`) |
| What its mark says | The archetype, each conformance class without an admitted profile, and who owes it |
| Who owes it | **l9-conformance** the profile and its cases (`.github` `semantics/conformance_model.yaml`, `l9_conformance_owns`). **The owner of `.github`** the admission, and before that an answer where the law is open |
| How it ends | The profile is admitted, l9-conformance records that release, the report of Part B qualifies the product, and its owner adds `.l9/release.json` |

Two limits:

- It is a hold, not a lock. The deployment platform reads no receipt, so a tag made by hand would still go through. The report would show it.
- A second activation cannot end the wait. The factory refuses one once the repository has a commit of its own or a green CI run
  (`birth_repair.py`). That is why the report does it.

| Alternative | What it costs |
| --- | --- |
| Let it pass, as today | No work. But the founder's rule would hold only for products that ask for it |
| Refuse the birth | Simple and strict. Eight of eleven archetypes could not be born at all |
| One general profile for everything | Quick. But it would say almost nothing, and the gate refuses profiles without an obligation (`receipt.py`, `NO_PROFILE_OBLIGATION`) |
| A time limit, then refusal | It presses the product, which cannot write the profile itself |

**A service is the exception, and already is today:** the factory refuses it (`SERVICE_CONFORMANCE_NOT_CHECKED`). This proposal leaves that alone.
Whether a service may wait as well is question 3 in section 9.

Archetypes and profiles (`.github` `semantics/*_archetypes.yaml` and `semantics/projection_profiles.yaml`):

| Kind | Archetype | Classes it requires | Admitted profile |
| --- | --- | --- | --- |
| node | authoritative-state | core, capability, runtime, adapter | all four |
| node | semantic-capability, worker, orchestrator | core, capability, runtime. The last two extend the first | none |
| dependency | semantic-subsystem | core | `core@2`. `core@1` is admitted too, and holds no obligation |
| dependency | infrastructure, adapter-package, contract-package, chassis | core, and adapter for the adapter-package | none |
| website | static-client-site | core | `core@3` |
| service | standalone-service | core, runtime | none. Both are candidates, see [STEP9-ADMISSION-PACKET](STEP9-ADMISSION-PACKET.md) |

## 4. What happens with each kind of receipt

| The receipt is | At birth, from the date on | Later, in the report |
| --- | --- | --- |
| **missing**, and the archetype has no admitted profile | Born and waiting, section 3 | "waiting", and who owes what |
| **missing**, although a profile exists | Refused. A topology that does not ask for the check is refused before the repository exists | "missing" |
| **old**: made with another profile, law or runner than the current one (`.github` `semantics/lifecycle.yaml`, `conformance_receipt`) | Cannot happen. The receipt is made in the same run | "due again". It stays true for what it was made for |
| **for another commit** | Refused | "missing" for this commit, with the older one named beside it |
| **failed**: a `fail`, an `error`, or a qualification that failed | Refused. The rehearsal before publication finds it while there is no repository. If only the activation finds it, the repository stays and is not activated | "failed", with the reasons of the gate |
| **unresolved** | As the gate says. Not passable: refused like a failure. Passable with open evidence: it goes on, and each open obligation is listed | The same two cases |
| **refused**: the runner wrote no receipt | Refused, with the runner's words | "not judged", with the runner's words. Never "failed" and never "passed" |

Nothing is deleted in any row, and Unknown is never a pass. A receipt that does not verify counts as missing.

## 5. The smallest change, file by file

| | File | Change | Owner |
| --- | --- | --- | --- |
| 1 | `.github` `policies/repo-classes.yml` | **A proposal in words:** one field `qualification_required_from` under `birth_obligations`. Absent means no rule | the owner of `.github` |
| 2 | factory `activation_support.py`, `require_checked` | The refusal a service gets today also holds for a product born on or after that date. Its three callers stay: `new_repo.py`, `node_birth.py`, `birth_activation.py` | the factory's owner |
| 3 | factory `birth_activation.py`, `node_birth.py`, `conformance_rehearsal.py` | A product whose archetype has no admitted profile is marked as waiting. It is neither refused nor `NOT_REQUIRED` | the same |
| 4 | factory `new_repo_legacy.py`, `_enroll_release` | A waiting product gets the policy `hold` | the same |
| 5 | factory `docs/ops/REPO_BIRTH.md`, and the tests of these files | Say it and show it | the same |
| 6 | factory, one scheduled workflow | The report of Part B. It is there and not here, because the logs of this public repository would name private products | the same |

No code changes in l9-conformance, l9-ci-core, the deployment platform or any product. There is no new receipt, profile or framework. Conditions 3
and 4 below need a release of l9-conformance, which is not part of this proposal.

Not tried: whether the compiler writes a closure for an archetype without a profile. If it refuses, change 3 has to look for the profile before it
compiles.

**All of this must be true before the date.** If something is missing, the date moves, and the rule does not start:

1. The operator has accepted this design and the date, and changes 1 to 5 are released.
2. For four weeks the factory has only reported which births it would have refused or marked, and somebody has read that list.
3. A product with packages of its own has passed the rehearsal. With l9-conformance v0.5.1 none could, because its cases ran without the
   packages. l9-conformance#56 repaired that and is in no release yet. The factory's pin has to move to one that has it.
4. l9-conformance has recorded the Foundation release the factory compiles at. Otherwise no receipt can say `canonical`, which the gates of a
   dependency and of a website ask for. The newest release it knows is v3.67.1. The newest admitted one is v3.70.0.

# Part B: existing products

## 6. The list

**Source:** `.github` `semantics/repository_registry.yaml`, `active_l9_scope.members`, 36 repositories. The file calls itself the single source of
active membership. Repositories that are registered but not active are not on this list. Of the 36, 22 are public and 14 private.

How each column was read:

- **Kind:** `product-topology.yaml`, else `product_kind` in `.l9/ci.json`. "Not declared" means that neither says it. It was not guessed.
- **Owner:** the code owners file, else `semantic_owner` in the topology. P is the platform team, O the operator. A `*` means that the file names an
  owner for `.github/` only. So for most products **nobody is declared as the owner of the product itself.**
- **Live:** its last deployment to production succeeded, in the run list of the deployment platform (`deploy-dispatch.yml`), or other repositories
  run its workflows or actions. No server was asked.
- **Harm:** the deployment contract (`.l9/deployment.yaml`, where `backup:` means that it holds data), and who names it in `pyproject.toml`,
  `package.json` or a workflow. Who else uses it is UNKNOWN.
- **Receipt:** no repository on the list holds a `.l9/conformance/conformance-receipt.json`. The column says what this repository holds.

| Repository | Kind, archetype | Owner | Live | What a failure would harm | Fitting profile | Receipt | Level |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Cognitive.Engine.Graphs | node (`.l9/ci.json`), archetype not declared | P, O * | yes, v2.9.0 | the data it holds, and who asks it | UNKNOWN until the archetype is declared | none | 1 |
| Enrichment.Inference.Engine | node (`.l9/ci.json`), archetype not declared | P, O * | yes, v3.3.0 | the data it holds, and who asks it | UNKNOWN, the same | none | 1 |
| l9-graphiti-memory | dependency, semantic-subsystem | `semantic_owner`: itself | yes, v3.4.13 | the memory of the agents | `core@2`, admitted. The topology names `core@1`. Neither judges the hosted service (`l9.product-kind-exception/memory-hosted-service@1`) | none | 1 |
| SEO-Bot | not declared | P, O * | yes, v2.3.0 | the data it holds, and its clients' work | UNKNOWN | none | 1 |
| l9-ci-core | not declared | P, O * | yes, run by others | the checks of the repositories that call it | UNKNOWN | none | 1 |
| .github | not declared | P | yes, run by others | the law, and the shared workflows | UNKNOWN | none | 1 |
| Cursor-Governance | dependency, infrastructure. Its topology says that this is not admitted | `semantic_owner`: itself. The code owners are commented out | yes, v5.3.0 | the rules agents work by | none exists | none | 2 |
| two client sites in Website-Bot (`semantic/foundation-aligned/`) | website, static-client-site | P, O * | UNKNOWN, counted as yes | two public sites | `core@3`, admitted | two each, of 2026-12-27 and 2026-12-29 (`docs/campaigns/WB-SCE-CANONICAL-REALIZATION-01/receipts/`). Rehearsals, not passable | 2 |
| l9-semantic-compiler-engine | dependency, semantic-subsystem | P, O * | no | Cursor-Governance and Website-Bot, whose workflows use it | `core@2` for core. Its topology names a profile of its own, not admitted, and more classes | none | 3 |
| Gate_SDK | not declared | P, O * | no | four products of this table that install it | UNKNOWN | none | 3 |
| LLM-Router | not declared | P | no | SEO-Bot and Website-Bot, which carry a copy | UNKNOWN | none | 3 |
| infisical-config | not declared | not declared | no | SEO-Bot and Website-Bot, which carry a copy | UNKNOWN | none | 3 |
| l9-ci-sdk | not declared | P, O * | no | l9-ci-debt-intelligence and l9-ci-debt-lsp, which install it | UNKNOWN | none | 3 |
| l9-assurance | not declared | P, O * | no | workflows of l9-ci-core | UNKNOWN | none | 3 |
| l9-harness | not declared | P, O * | no | workflows of l9-ci-core | UNKNOWN | none | 3 |
| l9-ci-debt-resolver | not declared | P, O * | no | workflows of l9-ci-core and l9-ci-debt-intelligence | UNKNOWN | none | 3 |
| l9-pr-repair | not declared | P, O * | no | a workflow of l9-ci-debt-resolver | UNKNOWN | none | 3 |
| l9-ci-debt-intelligence | not declared | P, O * | no | a workflow of l9-ci-debt-lsp | UNKNOWN | none | 3 |
| l9-conformance | not declared | P, O * | no | every qualification | **It cannot judge itself.** Nobody else is named | none | 3 |
| Website-Bot | not declared for itself | P, O * | no | the sites it builds | UNKNOWN | none | 4 |
| l9-ci-debt-lsp | not declared | P, O * | no | nobody found | UNKNOWN | none | 4 |
| l9-dependency-template | not declared | P | no | nobody found | UNKNOWN | none | 4 |
| l9-observability-core | **on hold, no dates** | | | | | | |

The 14 private ones, without names, counted by kind and in the order of the steps:

| Level | Kind | Count | Live | Fitting profile | Receipt |
| --- | --- | --- | --- | --- | --- |
| 1 | node, authoritative-state | 1 | yes | all four classes admitted | one of 2026-12-25 that passed. It is a rehearsal, binds no profile, and is two releases behind: old |
| 1 | not declared | 3 | yes | UNKNOWN | none |
| 2 | not declared | 1 | yes | UNKNOWN | none |
| 3 | not declared | 2 | no | UNKNOWN | none |
| 4 | not declared | 4 | no | UNKNOWN | none |
| | on hold, no dates | 3 | | | |

One more product is on hold. It is not on the active list and was not found among the public repositories.

## 7. The risk rule and the dates

The first line that fits decides, for every product alike. UNKNOWN counts as yes.

1. It is live, and it holds data or the work of other products goes through it.
2. It is live.
3. It is not live, and another repository installs, pins or runs it.
4. Everything else.

Within a level, whoever has an admitted profile goes first. That decides only when, and never how much is asked.

| Step | Date | Who | What | What must be true before |
| --- | --- | --- | --- | --- |
| 0 | 2027-01-18 | the operator | Accepts the plan and the dates | The questions of section 9 are answered |
| 1 | 2027-02-01 | all 32 that are not on hold | The weekly report starts, with the words of section 4 | Step 0. Change 6 of section 5 is released, and no check of another repository waits for the report |
| 2 | 2027-02-15 | level 1 | Declares kind, archetype and owner, or says "not a product" and leaves the list | Step 1. A person is named for each |
| 3 | 2027-03-01 | level 1 with a profile: l9-graphiti-memory and the private node | First qualification, in the report | The topologies name `core@2` and the node's four profiles. Conditions 3 and 4 of section 5 hold |
| 4 | 2027-03-15 | levels 2 to 4 | As step 2 | Step 2 went through without a wrong entry |
| 5 | 2027-03-29 | level 2 with a profile: the two sites | First qualification, in the report | The two reasons of their last receipts are gone: the grade, and that the classes the archetype requires were not known |
| 6 | 2027-04-12 | level 3 with a profile: l9-semantic-compiler-engine | First qualification for core, in the report | Its topology says what becomes of the classes that have no profile |
| 7 | **no date: eight weeks after its profile** | everybody else, in the order of the levels | First qualification, in the report | Its profile is admitted, l9-conformance has recorded and released it, and the product declares it |

**Step 7 is the largest, and it hangs on profiles that do not exist.** They should be written in the order of the levels. Cognitive.Engine.Graphs and
Enrichment.Inference.Engine come first: both are live nodes, and three of the four archetypes of a node have no profile. A missed date has one
result, which is that the report says so.

## 8. From a report to a refusal

- **Every step only reports.** The report is no required check and comments nowhere. No release, deployment or merge waits for it.
- **When it may become a refusal.** All four must hold: the profile is admitted, the product passed for two releases in a row, the report had no
  wrong entry about it in that time, and its receipt is `canonical`.
- **Who decides:** the owner of that product, for that product alone. No date and no report does it for them. Without a declared owner nobody can,
  and it stays a report.
- **What is refused then:** the product's own next release, when its commit has no passing receipt. Never a merge, a deployment of something
  already released, a way back to an older release, or the repair of a live fault.
- **How:** the owner adds the check to the product's own release workflow. There is no central switch, so nobody can turn it on for all.
- **The way back:** the owner reverts that one commit. It needs no approval, and the report goes on.

| Step | Does it stop a release, a deployment or a merge of today? |
| --- | --- |
| 0, 2, 4 | No. A decision, or a declaration in a file |
| 1, 3, 5, 6, 7 | No. A report in another repository |
| A refusal | Only releases of a product whose owner asked for it |

One side effect has to be avoided: `"product_kind": "node"` in `.l9/ci.json` turns on l9-ci-core's routing rules for that repository (l9-ci-core
`AGENTS.md`, lines 784 to 867). So steps 2 and 4 declare the kind in `product-topology.yaml`. It goes into `.l9/ci.json` only when the owner wants
those rules.

## 9. What only the operator can decide

| | Question | Recommended | Why | What a no costs |
| --- | --- | --- | --- | --- |
| 1 | Does the rule for new products sit in the factory, from 2027-03-01? | Yes, if the four conditions of section 5 hold | The gate is there, and only the way around it closes | New products go on choosing for themselves |
| 2 | May a new product without a profile be born and wait, without automatic releases? | Yes | It works, and it is not called admitted | Eight of eleven archetypes cannot be born |
| 3 | Does a service stay refused instead of waiting? | Yes, until its two profiles are decided | That is how the factory is today, and these profiles are the nearest to an admission | It would be born without any check of who may call it |
| 4 | Who owns each product that declares no owner? | One person for each of level 1, before 2027-02-15 | Section 8 needs somebody who can decide | The plan stays a report |
| 5 | Who judges l9-conformance? | Leave it open, and let the report say so | Nothing today could do it honestly | Somebody has to be named now |
