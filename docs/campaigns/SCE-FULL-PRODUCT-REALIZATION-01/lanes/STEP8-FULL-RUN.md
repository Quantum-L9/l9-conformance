# STEP8-FULL-RUN: a synthetic service, from its compilation to a receipt that refuses it
Brief-SHA256: 6fdd850ca063e06eb09063ce00ed0e5a2e2313c1ccf4b54d8434df1ba51ea3e3

This is the full run of step 8 in section 5.3 of `lanes/SERVICE-CONFORMANCE-SPEC.md` in `Quantum-L9/l9-semantic-compiler-engine`. The
service is the order service of the compiler's own tests. **It is synthetic.** The run shows that the parts fit together, and nothing about
any product. Receipt `@6` is proposed and not in effect ([ADR-008](../../../adr/ADR-008-receipt-6-and-the-birth-gate-of-a-service.md)).

The run is the final one. The commit of l9-conformance in the report is `main` at `b92f998a67cff92ce3666ae540cffad6c2649113`, which holds
receipt `@6` and the repairs before it, with the files of this lane merged in. They change nothing in `l9_conformance/`.

## How to run it

    uv run python tests/full_service_run.py run --compiler <checkout of the compiler> --out <new folder>
    uv run python tests/full_service_run.py compare --out <that folder> --document <this file>

It takes about half a minute and no step by hand. Both checkouts have to be at a commit without changes. Nothing is written into either: the
compiler runs from a clone in the new folder, and the script compares what git sees in both repositories before and after. Only the
environment of the interpreter that runs it is left out, because Python keeps compiled modules there. It needs `uv`, and a package index for
the distributions the two locks name.

| Step | By |
| --- | --- |
| compile the pricing package, and the service that consumes it | the compiler, in an environment from its own lock |
| bind both profiles, see below | `product-lock` of the compiler |
| lock the service | `uv lock`, on the `pyproject.toml` the compiler generated |
| close it | `birth-closure` of the compiler |
| install from the lock, start, ask, stop | the service run, by its own command, with uvicorn |
| run the cases, judge both profiles, seal receipt `@6` | the runner of l9-conformance |
| verify the receipt, from its body alone and with its closure | l9-conformance, on the file that was written |
| try to take out the mark "synthetic" | the script |
| all of it again, and compare | the script |

The folder then holds `first/` and `second/`, each with `closure/`, `service-run.json` and `receipt.json`, and `report.md`. None of them is
committed.

## The report

The script writes everything between the two markers. Each status and each reason is read from the receipt, which is verified first.
`compare` writes it again from the folder and compares it with this file.

<!-- full-service-run:begin -->
**SYNTHETIC.** The service is a made-up one. Nothing here says anything about a product.

**What ran**

|  |  |
| --- | --- |
| l9-conformance | `ba5356e02cb6f240646e407a4973e83818db79ea` |
| l9-semantic-compiler-engine | `1f5bac5731c885d7893be9fde34783715dad2834` (0.27.0) |
| Foundation | `d00784301547a2e3fd97ff2fbb36b22093d7deff` |
| Python, uv | 3.12.16, 0.13.8 |
| `l9.fixture-profile/standalone-service-core@1` | candidate_not_admitted, `sha256:ce7f3252fad7fb9b06b32795a59cb543f83fe5994edd10836fe5a8e3d475d616`, read at `00e020463950f23ab24a5c2baf572c941d61b006` |
| `l9.fixture-profile/standalone-service-runtime@1` | candidate_not_admitted, `sha256:6ed1f6869b9cdc6c1ebbd0d005b9da0f69ae4ad126c5f1668fa6c16139a2eebc`, read at `00e020463950f23ab24a5c2baf572c941d61b006` |

**Digests**

|  |  |
| --- | --- |
| `closure/closure.json` | `sha256:6e4a1974c3f083bfadd181ff1221e5e53bfab0c3d5bbcbded0aa3a45ccb5eb62` |
| the package manifest | `sha256:240c97454eb10f82e102cfec68e059b72f7605cf33cfee940d377d7bc74b142a` |
| the subject manifest | `sha256:552718499623f798f10a8b92d52fc4235f2d4e900e52d78afd4ca932005f0176` |
| the lock | `sha256:a55ae0f192ddc310ce1e22add25e87cb80fb6ce0ef4e58e4ee929dd9929e5ea2` |
| the evidence, `service-run.json` | `sha256:a0750f80ac8985b21ba1e94027dbbae479daef059f57dbf17cb12a9edb69605f` |
| receipt `@6`, `receipt_digest` | `sha256:78a44fb6a8ee7c343fc86efcd6f65d2f0d77fc94a22bf38b2bcfaa4fa1c14eda` |
| `l9-conformance/service-run-criteria/service@1` | `sha256:d9cc3d28cc1cd642a58878c13129c4ae429dc9ceea5ed851072b156d868e5aff` |
| `l9-conformance/static-inspection-criteria/service@1` | `sha256:06475440e125153333eff41b8ab9a4de79d83b0b074425e1b7234ccc96835fbe` |

The receipt was verified from its body alone, and then with its closure.

**The profiles**

| Rule | Law | Status | Detail |
| --- | --- | --- | --- |
| C1 | `l9.product-kinds/global@1#kinds.service.forbidden.implicit_gate_registration` | qualified | 6 rule(s) executed over 8 bound file(s); no finding |
| R1 | `l9.architecture-rules/global@1#rules.product-kind-service@1.derive.architecture_obligations.independent_runtime` | qualified | 1 rule(s) judged; no finding(s) |
| R2 | `l9.product-kinds/global@1#kinds.service.requires.independent_runtime_identity` | qualified | 1 rule(s) judged; no finding(s) |
| R3 | `l9.product-kinds/global@1#kinds.service.requires.independent_health_and_readiness` | qualified | 1 rule(s) judged; no finding(s) |
| R4 | `l9.product-kinds/global@1#kinds.service.requires.declared_operated_endpoint` | qualified | 1 rule(s) judged; no finding(s) |
| R5 | `l9.binding-catalog/global@1#bindings.python-http-service@1.rules.a_surface_whose_behavior_does_not_meet_the_authentication_boundary_is_refused` | qualified | 1 rule(s) judged; no finding(s) |

**The ports**

| Port | Behind it | Proof it needs | Status of the proof | Status of the port | Reasons |
| --- | --- | --- | --- | --- | --- |
| `example.port/access` | not_stated | not_stated | unqualified | unqualified | the manifest does not say what stands behind it |
| `example.port/access` | not_stated | sign_in | unqualified | unqualified | the sign-in is realized by product_source, and nothing readable says what is valid for it |
| `example.port/pricing` | consumed_package | consumed_package | unqualified | unqualified | no receipt of example/pricing was supplied |

**The cases**

| Case | Verdict |
| --- | --- |
| `order.refuses_a_stranger` | pass |
| `order.costs_the_quoted_price` | pass |

**The gate**

|  |  |
| --- | --- |
| `birth_passable` | false |
| rule | `l9-conformance/birth-gate/service@1`, `sha256:47562b1b1384294f605cec8626fc2ac215ba362976d83ab172bfaad86cb3cdd8` |
| overall verdict | unresolved |
| evidence grade | candidate_authority_rehearsal |
| synthetic | `service_run`: True, `sign_in`: None |

1. evidence grade is candidate_authority_rehearsal, not canonical
2. consumed package example/pricing: no receipt of its own is bound
3. port example.port/access: the manifest does not say what stands behind it
4. port example.port/access: the sign-in is realized by product_source, and nothing readable says what is valid for it
5. port example.port/pricing: no receipt of example/pricing was supplied
6. profile l9.fixture-profile/standalone-service-core@1 is in the ledger of no recorded Foundation release
7. profile l9.fixture-profile/standalone-service-runtime@1 is in the ledger of no recorded Foundation release
8. the evidence says that the service is synthetic, so it says nothing of a product

**Taking out the mark**

| Attempt | End | Because |
| --- | --- | --- |
| the plan of the service run without the mark | refused | REFUSED: the plan is not valid at $ (required) |
| evidence that denies it, under the digest of the true one | refused | receipt @6: service_run: the file is not the bound one |
| the reason taken out of the gate, and every digest made again | refused | birth_gate is not derived from the recorded obligations |
| the mark denied in the outcome and the gate, and every digest made again | refused | synthetic: not what follows from the embedded evidence |
| the mark denied in the embedded evidence, under its old digest | refused | evidence service_run: the text is not the one its digest names |
| a whole new receipt over evidence that denies it and is bound as it is | sealed, and its gate refuses | 7 other reasons are left |

**The repetition**

Equal in both: all 34 files of the closure.
Equal in both: `service-run.json`.
Equal in both: every other value of every document, so each status and each reason.

| Differs in | At | Why |
| --- | --- | --- |
| `receipt.json` | `emitted_at` | when the receipt was sealed |
| `receipt.json` | `observation_or_outcome.obligations[].cases[].record_digest` | covers what pytest wrote |
| `receipt.json` | `receipt_digest` | covers all of the above |
| `receipt.json` | `receipt_identity` | covers all of the above |
| `receipt.json` | `verification_basis.case_records[].junit_digest` | pytest writes how long a case took |

<!-- full-service-run:end -->

Three things to read in it:

- **The closure has the same digest again only in a folder of the same name.** The lock names the address of every registry, and the one of the
  consumed package is a folder of the run.
- **`unqualified` is no failure.** Nobody showed it. The overall verdict is `unresolved` for the same reason: what reading or a running
  process shows is never a `pass`.
- **The mark is a statement of whoever starts the run, and evidence is not signed.** It cannot be taken out of a receipt or changed in one. Who
  writes other evidence gets another receipt, without that one reason. The gate refuses it for the others.

## How the run binds the two profiles

Both are candidates, and no Foundation release holds them. Two small steps bind them. The script does both, and neither changes a record, a pin
or a published file.

1. **The compiler reads them from l9-conformance.** The topology names both in `conformance.profile_refs`. `product-lock` gets
   `--conformance-root` with this checkout and `--conformance-revision` with the commit that last changed the catalog. It reads the profiles from
   that commit, and the lock says `candidate_not_admitted` for each.
2. **The cases are pinned in a copy of the catalog.** Both profiles ask that the catalog pins the case document of the product. The published
   catalog pins none for a service. The run adds the pin to a copy in its own folder and gives the runner that copy.

The lane documents CONF-CORE, CONF-RUNTIME-PROFILE and CONF-RECEIPT-6 say that the compiler takes profiles only from the release it pins. That
is not so. It also takes a candidate, and says that it is one (ADR-0035 of the compiler).

**No real product may be bound this way.** The compiler does not prevent it. What does is here: the published catalog pins no cases for a
service, so the runner refuses one. And with a pin the gate stays closed, because the profiles are in no ledger and the grade is not canonical.
A real product waits for the admission of both profiles (step 9) and for a release of l9-conformance (step 10).

**Since this run the gate asks for the pin itself** ([CATALOG-PIN](CATALOG-PIN.md)). A pin in a copy counts for nothing. The same run now has nine
reasons under the rule `service@2`, and the new one is that the published catalog pins no cases of `example.order-service`. The report above is
of the run before that, under `service@1`.

## Found

**A registry that only a consumed package needs can stop the service run.** The run installs a consumed package from the closure and takes it
out of the list it installs from the lock. But it still gives uv every registry the lock names (`declared.registries`, used in
`service/run_probe.py`, `Installer._locked`). Without access to that one, uv installs nothing.

- Witness: the same service, locked with the index of the pricing package under a relative path, `../index`. In the joined tree no such folder
  exists. The run stops at "locked distributions", and R1 to R5 are not decidable. With a registry that is there, all five are met.
- It is never held against the service, so no wrong status follows. A service whose consumed package lies in a private registry cannot be
  judged where that registry cannot be reached.
- Not repaired here, because nothing in `l9_conformance/` belongs to this lane. The run uses a registry that stays where it is, as a real one
  does.
- **Repaired after this run.** uv gets only the registries that the lock names for the packages it installs from it. So the registry of a consumed
  package is not asked, and neither is one that only a package for development needs. A package also cannot be taken from a registry that the
  lock names only for another one; until then it could be, with the right hash. The report above is of the run before the repair.

## What step 9 needs from this run

An admission packet can quote, each from the report above:

- the commits of l9-conformance and of the compiler, and the Foundation revision;
- both profiles by name and digest: `l9_conformance/catalog/fixture-profile-standalone-service-core-1.yaml` and
  `l9_conformance/catalog/fixture-profile-standalone-service-runtime-1.yaml`;
- their fixtures, `l9_conformance/catalog/fixtures/standalone-service-requires-core.yaml` and `…/standalone-service-requires-runtime.yaml`, by
  the digests in `SHA256SUMS`;
- both criteria by name and digest: `static-inspection-service-1.yaml` and `service-run-service-1.yaml` in `l9_conformance/qualifiers/criteria/`;
- the digests of the closure, of the evidence and of the receipt, and the name and digest of the gate's rule;
- "On a synthetic service compiled by the compiler itself, each obligation of both profiles was judged on bound evidence, with the status in the
  report";
- "The gate refused it, and being synthetic is one of the reasons";
- the trace of both profiles to the law, which is no part of this run: `tests/service_law_trace.py --law-root <checkout of the Foundation>`.

**What this run does not show:**

- anything about a real product, or that a service can pass: none did;
- that the rules find a broken service. That is in `tests/test_service_run.py`, `tests/test_service_core_profile.py` and
  `tests/test_service_runtime_profile.py`, on a service written for this repository;
- the proof of a sign-in. The product wrote this one itself, and nothing readable says what is valid for it. The sign-in run was not asked, so
  the receipt holds no such evidence;
- a port with every proof. The pricing port was called and reached its package, but that package has no receipt of its own;
- a store, a provider that is only read, or an effect outside. This service has none, so neither of the two parked proofs was needed;
- an admitted profile, or a grade of `canonical`;
- a service whose consumed package lies in a registry the run cannot reach. At the time of this run R1 to R5 stayed undecided for it. The defect is
  repaired since (see "Found"), and `tests/test_service_run_audit.py` shows it on the service written for this repository;
- another machine, another Python or another uv than those in the report.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | `tests/full_service_run.py run`. It refuses a folder inside a repository, and ends with an error when git sees another file there afterwards |
| **AC-2** | the report. `compare`; `test_each_status_of_the_report_is_the_one_of_the_receipt`, `test_the_report_follows_another_receipt`, `test_a_document_has_to_hold_exactly_the_report` |
| **AC-3** | "Taking out the mark" in the report; `test_every_way_to_take_out_the_mark_is_refused`, `test_an_attempt_that_is_let_through_ends_the_run`, `test_a_run_that_is_no_refusal_is_an_error` |
| **AC-4** | `verified` in the script; `test_the_receipt_is_verified_alone_and_with_its_closure` |
| **AC-5** | "How the run binds the two profiles" |
| **AC-6** | "The repetition" in the report. A difference the script cannot explain ends the run: `test_a_difference_nobody_explained_is_an_error` |
| **AC-7** | the section above |

`tests/test_full_service_run.py` needs no compiler. It uses this repository's own synthetic service, takes 13 seconds and stands in
`REPO_TEST_FAST_PATHS`. Each of 20 checks of the script was taken out or turned once, and a test failed each time. CI does not do the full
run, because it has no checkout of the compiler.
