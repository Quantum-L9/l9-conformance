# CONF-CORE: the core profile of a service

Brief-SHA256: c4a9dc9dd005ec6e3123104e0dfe0760b96563631c987879e9f921763f46ee50

Ordered by SCEF-M292, lane 2. These are steps 1 and 3 of `lanes/SERVICE-CONFORMANCE-SPEC.md` in
`Quantum-L9/l9-semantic-compiler-engine`, and the candidate of step 8 for the class `core`. The decisions are in
[ADR-005](../../../adr/ADR-005-service-core-profile.md).

## Before

A closure of kind `service` ran, but the law that a service does not register with the Gate stayed `unqualified`: no
criteria existed for the kind, and no profile had its scope.

## What is added

| File | What |
| --- | --- |
| `l9_conformance/qualifiers/criteria/static-inspection-service-1.yaml` | the criteria for the kind, with the statement of the law |
| `l9_conformance/qualifiers/static_inspection.py` | one entry that pins them, and the rule kind `forbidden_references` |
| `l9_conformance/catalog/fixture-profile-standalone-service-core-1.yaml` | the profile, a candidate with one obligation |
| `l9_conformance/catalog/fixtures/standalone-service-requires-core.yaml` | its fixture |
| `l9_conformance/catalog/INDEX.yaml`, `SHA256SUMS` | one entry, two digests |
| `tests/test_service_core_profile.py`, `tests/service_law_trace.py` | the synthetic service and the trace to the law |
| `tests/composed_closure_golden.py` | the synthetic products can carry the laws of another profile; the default is unchanged |

`receipt.py`, `closure.py`, the schemas and the gate needed no change.

## Acceptance

| | Met by |
| --- | --- |
| **AC-1** | `test_a_conforming_service_is_qualified_and_not_passed`; `test_each_broken_version_fails_with_its_finding`, one for each of the six rules; `test_a_file_that_cannot_be_parsed_…`, `test_a_file_that_is_not_the_bound_one_…` and `test_the_qualifier_itself_…` |
| **AC-2** | no existing profile, fixture, criteria file or schema is in the diff. `tests/test_receipt_golden.py`, `test_dependency_closure.py`, `test_composed_closure.py` and `test_site.py` pass unedited |
| **AC-3** | `test_the_gate_stays_closed_for_every_other_reason_it_had` compares both lists. The missing profile was two reasons: no bound profile declared an obligation, and the class `core` had none |
| **AC-4** | `tests/service_law_trace.py --law-root <checkout of d0078430>`: PASS. It runs the trace of `scripts/check_catalog.py` for this profile and adds the cited rules and the full list of requirements. CI has no checkout of the law, so this is run by hand; its logic is tested on a synthetic one |
| **AC-5** | each rule, module and term has its own line that only it finds, and each check of the trace has a document that only it refuses. `tests/test_service_core_profile.py` stands in `REPO_TEST_FAST_PATHS` |

## What the specification had wrong

It took over the rules of a dependency and reported no finding on the compiler's synthetic service. It did not say that
one of them fails a legitimate service: `register handler` is a name any service has for its own signals, errors or
events. That term is left out here, with its reason in the file.

It also took over two gaps, found by the audit of this lane (F59-1, F59-2). An import without an import statement was no
finding, and neither was the Gate's own registration request. Both are rules now. The criteria of a dependency have the same
two gaps and keep their bytes.

## Not covered

- The laws of R1 to R5, and the profile of class `runtime`.
- A closure from the compiler itself with this profile. None was built: the compiler takes profiles from the release it
  pins, and this one is in none. Its code copies the obligations of a bound profile without knowing any by name.
- `README.md` lists the profiles and does not name this one; it is outside the paths of this lane.
