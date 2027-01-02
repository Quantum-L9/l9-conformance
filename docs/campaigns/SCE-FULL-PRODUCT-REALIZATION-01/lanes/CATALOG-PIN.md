# CATALOG-PIN: a service is born only with cases the published catalog pins
Brief-SHA256: b4d5c7442c8ebe6edf1a68cca2d8322b63272fae670077561b6bce35e7cf6023

After an admission only the mark "synthetic" would separate a made-up service from a product, and that mark is the word of whoever starts the
run. This is option A of [STEP9-ADMISSION-PACKET](STEP9-ADMISSION-PACKET.md), section 4: the gate of receipt `@6` also asks that the published
catalog pins the cases of the run. That was decided by the compiler CTO under delegated authority (2027-01-02). Receipt `@6` stays Proposed and
not in effect.

## What the gate asks now

For every bound profile, the cases of the run are the one set that the catalog inside this package pins for exactly this product. Otherwise the
gate has one more reason, with the profiles it holds for in brackets:

| What is there | The reason |
| --- | --- |
| no pin | "the published catalog pins no cases of B" |
| another digest, or another name of the cases | "the published catalog pins other cases for B" |
| the same cases, pinned for another product | "the published catalog pins these cases for 'A', and not for 'B'" |
| two entries for the product, also two equal ones | "the published catalog pins 2 sets of cases for B, and not one" |
| a name that differs in case, in spaces, in the Unicode form of a letter or in one nobody sees | "the published catalog pins cases for 'b', and the product is 'B'" |
| a name given twice anywhere in the catalog, or no readable list | "the published catalog cannot be read, or gives a name twice, so it pins nothing" |
| a receipt that says of no pinned cases | "the run had no pinned cases of B" |
| the right cases, from a catalog nobody published | "… and the run took them from a catalog that was never published" |
| the package's own catalog is not the newest published one | "the catalog inside the package that reads this is not the newest one this repository published, so nobody can say who let in what it pins" |

The code is `l9_conformance/service_receipt/pins.py`. The last reason but one is given only when none above it is. The last one stands beside
whatever else there is. Two names that look the same on a screen are written so that the difference is seen, as in `'\uff45xample'`.

## Which catalog counts

- **The one inside the package that makes or verifies the receipt.** It is found by the place of the package's own files. The catalog a caller
  hands to the runner is recorded by its digest, `governing_coordinates.catalog_index_digest`, which is new in the schema of `@6`. Its pins count
  for nothing, and a true digest written over it changes nothing about the pins.
- **It has to be the published one.** The code names the digest of the newest published index, as it names that of the release record. When the
  package's own index has another, the gate says so and stays closed. That holds for a changed file, for an editable install of a branch
  that adds a pin before its review, and for a changed copy that is found first, by `PYTHONPATH` or by the working directory.
- **An older receipt read by a newer package: the newer catalog.** The release record is read in the same way. A pin that was taken out has to
  stop counting, also for receipts that exist. So such a receipt is refused. A receipt made before its pin was added is refused as well,
  because it holds a reason that no longer follows. Both have to be made again.
- **A change that does not touch the product's pins changes nothing for its receipts.** For that the package holds the digest of every index
  published since this rule, `pins.PUBLISHED`. They answer whether a catalog was ever published, and the last of them is the one the package
  has to hold. A test fails when the index changes and its new digest is not added, and also when a digest is replaced or taken out.

## What this does not show

- **That the code of the package is the published code.** Somebody who changes the catalog can change the digest in `pins.py` too, and then that
  package says that a service passes. Nothing inside a package can prevent that. `producer_identity.service_code_digest` of the receipt is then
  another one, which shows it to whoever compares it with the published code. And an unchanged package refuses the receipt, because its own
  catalog has no such pin. So a gate counts only where an unchanged package has verified the receipt.
- **Who ran the cases.** A pin says who let a product in. Somebody can run the pinned cases of a product against something else of the same name.
- **From the receipt alone, that the recorded cases are those of the closure.** `verify_with_closure` compares them, as it does the other facts.

## The run of step 8, once more

`tests/full_service_run.py run` on this code at `0035a93e`, with the compiler at the same commit as in [STEP8-FULL-RUN](STEP8-FULL-RUN.md).

- Every status and every case is the same. The gate has nine reasons and not eight. The new one is "the published catalog pins no cases of
  `example.order-service`", for both profiles.
- The rest of the two reports differs in the commit, in six digests that follow from the folder and the code, and in the rule: `service@2`,
  `sha256:9cc87b2fd85cecee65f861d6e4f6f794693fb91046bbf54b769abd6e99b4b07b`.
- The script now ends with an error when that reason is missing.
- As if both profiles were admitted, in memory only: six reasons with the mark and five without it. The pin is among them both times.

The report in STEP8-FULL-RUN stays as it is, with a note. It is the record of that run, and the packet takes its statuses from it.

## Tests

| File | Passed | New |
| --- | --- | --- |
| `tests/test_service_receipt.py` | 196 | 30 |
| `tests/test_full_service_run.py` | 28 | 1 |
| `tests/test_step9_admission_packet.py`, `tests/test_repo_test_paths.py` | 15 | |
| `tests/test_receipt_golden.py`, `tests/test_receipt_schema.py`, `tests/test_dependency_closure.py`, `tests/test_audit_l1_producer_labels.py`, `tests/test_packaging.py` | 146 | |
| `tests/test_composed_ports.py`, `tests/test_composed_ports_audit.py` | 208 | |
| `tests/test_composed_closure.py`, `tests/test_composed_review.py`, `tests/test_composed_tools.py`, `tests/test_service_core_profile.py`, `tests/test_service_runtime_profile.py` | 352 | |
| `tests/test_runner.py`, `tests/test_closure.py`, `tests/test_closure_data_files.py`, `tests/test_catalog.py`, `tests/test_site.py` | 293 | |

Seventeen checks were taken out or turned, one at a time, in a throwaway clone. A test failed for sixteen. The last one, a list that is not one,
has its test now. Eleven more were made for the package's own catalog and the names, and all were noticed. `make check` and `make validate`
pass. The full suite was not run here. CI runs its own selection.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | the table above; `test_cases_the_published_catalog_does_not_pin_keep_the_gate_closed` and `test_another_catalog_than_a_published_one_is_named` |
| **AC-2** | "Which catalog counts"; `test_nothing_the_caller_gives_names_the_published_catalog`, `test_a_catalog_changed_inside_the_package_is_not_the_published_one`, `test_a_changed_copy_of_the_package_found_first_is_seen` |
| **AC-3** | the first of the tests above verifies each receipt again, alone and with its closure, and takes the reason out. `test_the_pinned_cases_of_a_receipt_are_those_of_its_closure` |
| **AC-4** | "The run of step 8, once more". `test_no_real_service_passes_until_a_release_admits_both_profiles` still opens the gate where a catalog of the test pins the cases |
| **AC-5** | the same tests, and `test_a_catalog_that_gives_a_name_twice_pins_nothing` |
| **AC-6** | ADR-008, sections 6 and 7. `tests/test_receipt_golden.py` for the other receipts |
| **AC-7** | `service@2` with its digest; the packet, sections 3 to 6 |

No pin was added. `test_the_published_catalog_pins_no_service` says so.
