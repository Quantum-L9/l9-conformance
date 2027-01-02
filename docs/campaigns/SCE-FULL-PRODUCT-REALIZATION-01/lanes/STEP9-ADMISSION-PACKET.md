# STEP9-ADMISSION-PACKET: what the owner needs to decide on the two service profiles
Brief-SHA256: fe4789e0c99cc58b5910add0aba7638fc66211d7a1a2a161167c3d2e932ab661

**What is asked of the owner:**

1. Say whether the Foundation should admit `l9.fixture-profile/standalone-service-core@1`.
2. Say whether the Foundation should admit `l9.fixture-profile/standalone-service-runtime@1`.
3. Answer the questions in section 6, because the second profile cannot be admitted as it is today.

**This is a proposal.** Neither profile is admitted. Nothing was sent, and nothing was written into `Quantum-L9/.github`. Receipt `@6` and
[ADR-008](../../../adr/ADR-008-receipt-6-and-the-birth-gate-of-a-service.md) are Proposed and not in effect. No service can pass today, real or
made up.

**Recommendation: admit both in one release, but not in today's form.** The Foundation's own check refuses the runtime profile, because two
meanings in it are open. Settle them first, accept ADR-005, on which both rest, and correct three outdated sentences in the same step. Once
admitted, the bytes are fixed.

The core profile alone could go ahead. It would open nothing: the archetype requires both classes.

## 1. The exact objects

At l9-conformance `d34818ff52664d4d96187112d688690d069ac7d2`, which is on `main`. The last column is the commit that last changed the file.
`tests/test_step9_admission_packet.py` computes each digest again and fails when one is another.

| Object | Name | Path | Digest | Changed by |
| --- | --- | --- | --- | --- |
| profile, class `core` | `l9.fixture-profile/standalone-service-core@1` | `l9_conformance/catalog/fixture-profile-standalone-service-core-1.yaml` | `sha256:ce7f3252fad7fb9b06b32795a59cb543f83fe5994edd10836fe5a8e3d475d616` | `7503530` |
| profile, class `runtime` | `l9.fixture-profile/standalone-service-runtime@1` | `l9_conformance/catalog/fixture-profile-standalone-service-runtime-1.yaml` | `sha256:6ed1f6869b9cdc6c1ebbd0d005b9da0f69ae4ad126c5f1668fa6c16139a2eebc` | `00e0204` |
| fixture | `l9.fixture/standalone-service-requires-core@1` | `l9_conformance/catalog/fixtures/standalone-service-requires-core.yaml` | `sha256:fe67f1ce145fc1200461a508c634e8bdc1669ecd192c1b624db52bc86e9b88a9` | `7503530` |
| fixture | `l9.fixture/standalone-service-requires-runtime@1` | `l9_conformance/catalog/fixtures/standalone-service-requires-runtime.yaml` | `sha256:e941000a3e0e30964a99cab195a51f7dd4ae01f632bfa0ba023b078800a87396` | `00e0204` |
| criteria | `l9-conformance/static-inspection-criteria/service@1` | `l9_conformance/qualifiers/criteria/static-inspection-service-1.yaml` | `sha256:06475440e125153333eff41b8ab9a4de79d83b0b074425e1b7234ccc96835fbe` | `7503530` |
| criteria | `l9-conformance/service-run-criteria/service@1` | `l9_conformance/qualifiers/criteria/service-run-service-1.yaml` | `sha256:d9cc3d28cc1cd642a58878c13129c4ae429dc9ceea5ed851072b156d868e5aff` | `00e0204` |

An admission covers the two profiles only, each by its digest. A profile names its fixture with its digest. The criteria belong to
l9-conformance, and the Foundation's ledger does not hold them.

## 2. Where each obligation comes from

`uv run python tests/service_law_trace.py --law-root <checkout>` passes for both profiles at `Quantum-L9/.github`
`ea089846f427d022078d2d6db6b9d766a0adb585`, its `main` on 2027-01-02. The profiles name the law at
`d00784301547a2e3fd97ff2fbb36b22093d7deff` (v3.67.1). `git diff` between the two shows no change in the six law files they cite.

| | Obligation | The law: file under `semantics/`, then the entry |
| --- | --- | --- |
| C1 | `O-SERVICE-CORE-NO-IMPLICIT-GATE-REGISTRATION` | `product_kinds.yaml`, `kinds.service.forbidden`: `implicit_gate_registration` |
| R1 | `O-SERVICE-RUNTIME-RUNS-BY-ITSELF` | `architecture_rules.yaml`, rule `l9.arch-rule/product-kind-service@1`: `independent_runtime` |
| R2 | `O-SERVICE-RUNTIME-NAMES-ITS-RUNTIME` | `product_kinds.yaml`, `kinds.service.requires`: `independent_runtime_identity` |
| R3 | `O-SERVICE-RUNTIME-LIVES-AND-IS-READY` | `product_kinds.yaml`, `kinds.service.requires`: `independent_health_and_readiness` |
| R4 | `O-SERVICE-RUNTIME-SERVES-WHAT-IT-DECLARES` | `product_kinds.yaml`, `kinds.service.requires`: `declared_operated_endpoint` |
| R5 | `O-SERVICE-RUNTIME-LETS-NO-STRANGER-IN` | `binding_catalog.yaml`, rules of `l9.binding/python-http-service@1`: `a_surface_whose_behavior_does_not_meet_the_authentication_boundary_is_refused` |

Every obligation has a source in the law. Three things do not:

- **How each is verified.** The law assigns no verification class. l9-conformance does, in ADR-005. That is for the owner to confirm (question 2).
- **What makes a credential invalid** (R5, `U-SERVICE-RUNTIME-3` in the profile). The run tries four kinds of its own.
- **Which statement of the runtime identity is compared** (R2, `U-SERVICE-RUNTIME-4`). The run compares with the module the compiler generated.

Each profile also lists the requirements of the kind and the archetype that it does not carry. The trace checks that this list is complete.
That these may be left out is the other ruling of ADR-005 for the owner to confirm.

## 3. What was shown

One full run of a **synthetic** service, which the compiler's own tests define ([STEP8-FULL-RUN](STEP8-FULL-RUN.md)). Everything in it says
synthetic. It ran on l9-conformance `ba5356e02cb6f240646e407a4973e83818db79ea`. That is `b92f998a67cff92ce3666ae540cffad6c2649113` with the files
of that lane merged in, and both are on `main`. The compiler was at `1f5bac5731c885d7893be9fde34783715dad2834`, the Foundation at v3.67.1.

| From the report of that run | Status |
| --- | --- |
| C1 | qualified |
| R1 | qualified |
| R2 | qualified |
| R3 | qualified |
| R4 | qualified |
| R5 | qualified |
| case `order.refuses_a_stranger` | pass |
| case `order.costs_the_quoted_price` | pass |
| port `example.port/access` | unqualified |
| port `example.port/pricing` | unqualified |
| `birth_passable` | false |

The gate gave eight reasons, and being synthetic is one of them. Since [CATALOG-PIN](CATALOG-PIN.md) it gives a ninth for the same service: the
published catalog pins no cases of it. Every status stayed the same when that lane repeated the run. The digest of the receipt is
`sha256:78a44fb6a8ee7c343fc86efcd6f65d2f0d77fc94a22bf38b2bcfaa4fa1c14eda`, that of the evidence
`sha256:a0750f80ac8985b21ba1e94027dbbae479daef059f57dbf17cb12a9edb69605f`, and that of the closure
`sha256:6e4a1974c3f083bfadd181ff1221e5e53bfab0c3d5bbcbded0aa3a45ccb5eb62`.

**Nobody can check these three from the repository.** The files are not committed. The digests of the closure hold only for a folder of the same
name, its full path included, because the lock names that path. What can be checked is the run itself: the audit of that lane repeated it twice,
in a folder of its own, and got the same statuses and reasons.

That each rule finds a broken service is shown elsewhere, on services written for this repository: `tests/test_service_core_profile.py`,
`tests/test_service_run.py` and `tests/test_service_runtime_profile.py`.

## 4. What was not shown

From step 8:

- anything about a real product, or that a service can pass: none did;
- the proof of a sign-in. The synthetic service has one its product wrote itself, and nothing readable says what is valid for it;
- a port with every proof. The consumed package has no receipt of its own;
- a store, a provider that is only read, or an effect outside;
- an admitted profile, or a grade of `canonical`;
- a service whose consumed package lies in a registry the run cannot reach. At the time of that run R1 to R5 stayed undecided for it. The defect
  never gave a false pass. #72 repaired it afterwards, so the run of step 8 was made before the repair;
- another machine, another Python or another uv.

### The mark "synthetic" has to carry more after an admission

The mark is the word of whoever starts the run, and evidence is not signed. Today that matters little, because the gate has reasons no
caller can remove. After an admission they fall away. For a service that is proven otherwise, **only the mark then separated a made-up
service from a product.** The audit of step 8 found this. Option A below is built since, and now a pin in the published catalog is asked for
as well.

It was tried on the files of a full run, with a release record that holds both profiles **in memory only**:

| | Today | As if both were admitted |
| --- | --- | --- |
| grade | `candidate_authority_rehearsal` | `canonical` |
| reasons of the gate, mark true | 9 | 6 |
| reasons of the gate, mark denied | 8 | 5 |

Before A was built, each number was one less. Three reasons fall away: the grade, and one for each profile. The audit named the two about the
profiles. Of the five that are left, four come from what this service lacks, and one that lacks nothing would not have them. The fifth is the
missing pin, which only a reviewed change in l9-conformance removes. `test_no_real_service_passes_until_a_release_admits_both_profiles` in
`tests/test_service_receipt.py` shows that end.

What the owner could ask for:

| | What | For | Against |
| --- | --- | --- | --- |
| A | The gate also asks that the product's cases are pinned in the **published** catalog | Small. A pin is a reviewed change in l9-conformance, so a made-up service needs somebody to let it in | It changes the rule of receipt `@6`. It says who let a product in, and not who ran it |
| B | Evidence comes from a CI run that signs it | Says who ran what | Needs a place for the keys and a runner for services. Nothing exists |
| C | Leave it, and say so | No work | One untrue word is enough |

**Recommended: A, before receipt `@6` takes effect**, and B when the first real service is born. Until then nothing can pass, so an admission
does not have to wait for A. When this was written, a receipt recorded which cases were pinned, and nothing compared that with the published
catalog. **The gate of receipt `@6` compares it now** (rule `service@2`, [ADR-008](../../../adr/ADR-008-receipt-6-and-the-birth-gate-of-a-service.md)
section 7). It also asks that the catalog in the package is the published one, and not one that was changed there. The audit of CATALOG-PIN
found that gap. The text of the rule says both, and its digest stands in [CATALOG-PIN](CATALOG-PIN.md). Step 8 is the witness for the pin: it
pins its cases in a copy, and the gate says so. Building A put nothing into effect.

## 5. What an admission would change

### How it went before

`core@2` was the last one (v3.67.1, 2026-12-29). Its pull request held one entry in the ledger, a release record of four files, a candidate folder
with evidence, and the decision. l9-conformance recorded the release afterwards (#52) and was released (0.5.0 and 0.5.1).

Two things are different now:

- **No further question would reach the owner.** Since 2026-12-30 a standing decision lets a release be admitted by the merge of the pull
  request that carries its decision packet (`policies/admission-delegation.yaml`). The ledger of profiles is not among its exceptions. So the
  decision has to be made here, before such a pull request is opened.
- **The newest release is v3.70.0.** `admission_runtime` reads it as ADMITTED. l9-conformance has recorded none after v3.67.1.

### Why not as it is

`ops/admit-profiles.py check` in `.github`, run without writing on both profiles at `d34818ff`:

| Profile | Result |
| --- | --- |
| core | admissible |
| runtime | refused, `underspecified`, for `U-SERVICE-RUNTIME-3` and `U-SERVICE-RUNTIME-4` |

The tool takes its candidates from the compiled requirements of a product that declares the profiles. No service does, so the list was written by
hand for this check. In a throwaway copy, with the two entries taken out, it accepted both and proposed v3.70.1, and the Foundation's semantic
validator passed.

### The plan

| | Step | Files | Who |
| --- | --- | --- | --- |
| 1 | Answer section 6 | | the owner |
| 2 | Settle the two open meanings as rulings, and correct the three sentences. Still a candidate, so the version stays `@1` | l9-conformance: both profile files, their digests in `l9_conformance/catalog/INDEX.yaml` and `SHA256SUMS`; ADR-005 for the rulings and its own status | a builder there |
| 3 | Repeat the full run, and bring this packet up to date. Both digests of section 1 change | l9-conformance: `STEP8-FULL-RUN.md`, this file | a builder there |
| 4 | Propose the release. On 2027-01-02 it would be v3.70.1 | `.github`: two entries in `semantics/projection_profiles.yaml`; `MANIFEST.md`, `README.md`, `RELEASE_VALIDATION.md` and `HASHES.sha256` in a new `docs/semantic-foundation/v3.70.1/`; a folder under `docs/candidates/` with the evidence | a builder in `.github`, only after step 1 |
| 5 | Add the decision packet to that pull request | `.github`: `admission-decision.json` in the new release folder | the same builder, with `materialize_packet.py` |
| 6 | Merge through the queue. **This is the admission** | | the merge queue of `.github` |
| 7 | Record the evidence of the admission | `.github`: `docs/semantic-foundation/admission-evidence/v3.70.1.json` | its CI, by itself |
| 8 | Recognise the release | l9-conformance: `l9_conformance/foundation/foundation-releases.yaml`, written by `scripts/pin_foundation_release.py`; its digest in `l9_conformance/composed/authority.py`; `README.md`, `CHANGELOG.md`; the tests that say no release holds the two, at least `tests/test_service_receipt.py` | a builder in l9-conformance |
| 9 | Release l9-conformance | `pyproject.toml`, `uv.lock`, `l9_conformance/__init__.py`, `CHANGELOG.md`, the recorded receipts of the tests | whoever releases it, on the owner's word |
| 10 | Move the compiler to the new release, and then the tools that create a repository | not worked out here | their builders |

The files of step 4 are those the throwaway run wrote. Those of steps 7 to 9 are those of v3.67.1, #52 and #55.

### What stays closed afterwards

- **The birth gate, for every service.** Receipt `@4` is the one in effect. In the trial above it kept eight reasons for this service, among them
  "no runtime evidence" for each port, which it gives every service with a port.
- **Receipt `@6`.** An admission does not put it into effect. ADR-008 is a decision of its own.
- **Every real service.** The published catalog pins no cases for one, so the runner refuses it, and the gate of `@6` would as well.
- **Two proofs.** A provider that is only read has none yet, and neither has a sign-in the product wrote itself.

**The grade does not stay closed.** Once l9-conformance has recorded the release and a service is compiled at it, its receipt can say
`canonical`. That grade is about the authority behind the checks. It does not say that the service passed.

## 6. What only the owner can decide

Each can be answered with yes or no.

| | Question | Recommended | Why | What a no costs |
| --- | --- | --- | --- | --- |
| 1 | Should both profiles be admitted, in one release? | Yes, after 2 to 5 | Each obligation has a source in the law, and each was judged on a service that really ran | No service can pass as long as they are not admitted, and its grade stays a rehearsal |
| 2 | Is ADR-005 accepted, with its two rulings below? | Yes | Both profiles rest on them and call them "in force when the owner accepts it". What source cannot show has to be observed, and each profile lists what it leaves out | Both profiles are written again with the other ruling, and the full run is repeated. Admitted without an answer, their bytes would be fixed for good and still call the rulings not in force |
| 3 | May a ruling in the runtime profile say that the four kinds of invalid credential are the least that is asked (`U-SERVICE-RUNTIME-3`)? | Yes | The law has no readable answer. A stricter version can follow as `@2` | The Foundation's check goes on refusing the runtime profile until the law answers |
| 4 | May a ruling in it say that the runtime identity is compared with the generated module (`U-SERVICE-RUNTIME-4`)? | Yes | The law has no readable answer. The compiler writes that module from the declared identity | The same. Each of 3 and 4 stops the check alone |
| 5 | Should three outdated sentences be corrected in the same step? | Yes | The bytes are fixed for good once they are admitted | Three untrue sentences stay in admitted files |
| 6 | May the admission rest on a synthetic service alone? | Yes, and the release should say so | It is about the checks and not about a product. Without it no real service could be judged for a canonical grade | It waits for the first real service, and none may be bound to a candidate |
| 7 | Should A of section 4, cases pinned in the published catalog, be required before receipt `@6` takes effect? | Yes | It is small and uses a review that exists. **Decided: yes,** by the compiler CTO under delegated authority (2027-01-02), and built | After an admission and with `@6` in effect, one untrue word can make a made-up service look like a product |
| 8 | May a builder open the pull request in `.github` once 1 to 6 are answered with yes? | Yes, and not before | Its merge is the admission, and nobody would ask again | The two stay candidates |

The two rulings of question 2, which ADR-005 lists under "Owner-confirmable":

- **the verification class:** C1 is decided by reading the source, and R1 to R5 by observing a run;
- **what is left out:** neither profile carries the other requirements of the kind, and each lists them.

Whoever wants only one of them says no, and names the other. ADR-005 also says that it becomes Accepted when the owner merges it. It is on
`main` and still says Proposed, so its text does not show which holds. An answer here settles that. It is no barrier in the Foundation's check:
`core@2` was admitted with the same words about ADR-003, which still says Proposed.

The three sentences of question 5:

- core profile, `draft.relation_to_runtime`: "No runtime profile exists";
- core profile, `kind_requirements_scope`: the runtime profile "does not exist yet";
- runtime profile, `draft.relation_to_receipts`: "No receipt takes the evidence of a service run yet". The code of receipt `@6` does, although it
  is not in effect.

Both files will go on saying `candidate` after an admission. `core@2` does too, because the ledger holds its bytes.

**The three questions of ADR-008:**

1. Whether receipt `@6` takes effect: it does not bear on this decision. Without `@6` an admission opens no birth.
2. Whether its rule asks for enough: only through question 7, which is decided.
3. Whether the two profiles go to the Foundation: this packet is that question.

**Asked separately, later:** the release of l9-conformance (step 9 of the plan) needs the owner's word of its own. No answer here gives it.

## 7. Not checked

- Whether anything but `ops/admit-profiles.py` refuses a profile with an open entry. That tool wrote the entries of `core@2` and `core@3`.
- Open pull requests in `.github` that could take the number v3.70.1 or change the same file.
- What the move to the new release changes in the compiler and in the tools that create a repository.
- Whether a new release of the Foundation is announced to others.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | the lines before section 1 |
| **AC-2** | section 1 and `tests/test_step9_admission_packet.py` |
| **AC-3** | section 2 |
| **AC-4** | section 3. The test compares each status with the report of step 8 |
| **AC-5** | section 4 |
| **AC-6** | section 5 |
| **AC-7** | section 6 |
| **AC-8** | each section names its file or its run. The test refuses a digest that is neither computed from a file nor in the report of step 8. Section 7 says what was not checked |

`tests/test_step9_admission_packet.py`: 7 tests, in `REPO_TEST_FAST_PATHS`. With `tests/test_repo_test_paths.py` 15 passed. `make check` and
`make validate` pass. The full suite was not run here. CI runs its own selection.
