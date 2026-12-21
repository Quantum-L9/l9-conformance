# CONV-STATE-12-10 — STATE-G5-BIND (G5 run over the deployed fault-witness evidence)

Outcome: **STATE-BUDGET-002 does not qualify.** The documented runner path refuses before any
qualifier runs, so it writes no `conformance-receipt@2`. The B7 Run B driver does run the unchanged
G5 qualifier. It returns `error: runtime evidence is about a different subject
(node_artifact_manifest_digest)`. The evidence is about the node-image that was deployed. The
compiler at the evidence's own `source_revision` builds a different node artifact.

Repo: Quantum-L9/l9-conformance. Base: `main` @ `7115e2e` (includes #36). One PR. Shaped like
[`B7-G5-RUN.md`](B7-G5-RUN.md). Configuration and records only: this PR adds no qualifier code,
criterion or schema.

## Subject and inputs

| Input | Coordinate | Digest |
|---|---|---|
| l9-state | `main` @ `90dfe8d9c0103acb89e7ce66c373be65be7ce136` (#121; the v0.1.0 release subject the deploy names) | `git archive` (Run A) and a clean `git clone` (Run B probes); never written |
| Runtime evidence | l9-deploy Fault Witness run [50810424377](https://github.com/Quantum-L9/l9-deploy/actions/runs/50810424377) (l9-deploy `0e8ed26`, `success`), artifact `fault-witness-50810424377` (zip `sha256:f41f2853…e3a3`), file `evidence/runtime-evidence.fault-witness.json`, copied byte for byte into [`STATE-G5-BIND/receipts/`](STATE-G5-BIND/receipts/) | `sha256:770d5b82a6544fb5eb90a893daa897f3fa7154aff83b27af7cbae46419cd1ec0` |
| Evidence's declared subject | `product_ref: l9.state`, `source_revision: 90dfe8d9…`, `node_artifact_manifest_digest: sha256:25a661e3…0298`. The producer is `other_external_runtime`: deploy run 50793791905, image `ghcr.io/quantum-l9/l9-state@sha256:f18540a8…a390a13`, deploy receipt `sha256:6c4a4b5f…5451` | `25a661e3…` is the canonical-JSON sha256 of State's `node-image/evidence/artifact-manifest.yaml` @ `90dfe8d9`. Recomputed here: equal |
| State fixture IR (law_index) | `fixtures/conformance/STATE_FIXTURE_CASES.yaml` @ `90dfe8d9` (`l9.fixture-ir/v2`) | `sha256:c15f7c65…29a5` (= `product-topology.yaml` `fixture_case_refs[0].digest`) |
| Qualifier | l9-conformance `7115e2e743843178f2960d9e819123d96ed16fde`, installed into a Python 3.13 runner venv with State's runtime dependencies, pymongo 4.18.3 and pytest 9.1.1 | qualifier `code_digest` `sha256:055102fc…ec56` (unchanged since B7); runtime-evidence@1 schema `sha256:96d327a2…08e2` |
| Compiler | State's pin @ `90dfe8d9` (`config/semantic-compiler.json`): v0.23.0, `d3b87e5dc3159f83d8d020faba82e8a8220f739e`. Also the compiler's `main`, `bcc4686` | — |

## Run A: the documented runner path

l9-semantic-compiler-engine `tools/g1d_state_witness.sh` was run with State `90dfe8d9` and each
compiler. Then, in a copy of each work directory, the evidence was laid down as `runtime-evidence.json`
and `l9-conformance-run --qualify --timeout 60 --runtime-evidence-digest sha256:770d5b82…1cd1ec0`
was run.

| Compiler | birth-closure | Closure `artifact_manifest_digest` | `--qualify` run | Record |
|---|---|---|---|---|
| v0.23.0 `d3b87e5` (State pin) | exit 0 | `sha256:b874cbba…9266` | exit 2, `REFUSED: conformance closure: fixture IR schema l9.fixture-ir/v2 is not the closure schema binding's l9.fixture-ir/v1`; no receipt | [`run-a-pin-0.23.0.refusal.txt`](STATE-G5-BIND/receipts/run-a-pin-0.23.0.refusal.txt) |
| `main` `bcc4686` | exit 0 | `sha256:b874cbba…9266` | same refusal; no receipt | [`run-a-main.refusal.txt`](STATE-G5-BIND/receipts/run-a-main.refusal.txt) |

Both compilers write a `l9.fixture-ir/v2` fixture IR. Their closure binds v2 under a separate
`schema_binding.schemas.fixture_ir_v2` key, while `schemas.fixture_ir.ref` stays `l9.fixture-ir/v1`.
l9-conformance requires the fixture IR's schema to equal `schemas.fixture_ir.ref` (`closure.py`
`_fixture_ir_schema`; K2 CONF-FIXIR2). The only v2 closure the runner accepts is the hand-derived golden
closure (`testdata/compiled-closures/l9-state-711da68-fixture-ir-v2/PROVENANCE.md`: "No compiler emits
`l9.fixture-ir/v2` yet").

This is a gap between the runner and the compiler. The refusal is correct: the runner refuses an input
it cannot verify, and it never assumes success. Closing the gap is compiler work (bind
`fixture_ir.ref` = v2) or a reviewed runner change. Either is outside this lane.

`l9_conformance.receipt.verify_qualifications`: **NOT RUN**. No `conformance-receipt@2` exists to verify.

## Run B: the unchanged qualifiers through the B7 driver

[`B7/run_qualifiers.py`](B7/run_qualifiers.py) was used unchanged. It loaded the v0.23.0 birth-closure
node with `node_artifact.load` (40 files, manifest `sha256:b874cbba…9266`) and read the law statements
from State's own fixture IR. It then called `qualifiers.qualify` the way `runner.qualify` does. Output:
[`run-b-closure-node.qualification-run.json`](STATE-G5-BIND/receipts/run-b-closure-node.qualification-run.json),
identity `sha256:d4cc0e4a3898398218881d211e8e117085cae43ebb5fc2826a8e3a77de42a74a`.

### G4 static inspection

| Obligation | Status | Detail | evidence_digest |
|---|---|---|---|
| obl.STATE-DOMAIN-001 | qualified | 1 rule(s) executed over 18 bound file(s); no finding | `sha256:c9567608…c838` (= B7) |
| obl.STATE-PROVIDER-001 | qualified | 2 rule(s) executed over 18 bound file(s); no finding | `sha256:bb59ef34…c557` (= B7) |
| obl.STATE-BIRTH-001 | qualified | 3 rule(s) executed over 22 bound file(s); no finding | `sha256:39b8b35a…2df` (B7: `9b2b14bd…40b1`; the bound files changed since `af7e1bd`) |

### G5 runtime evidence, STATE-BUDGET-002 (verbatim)

| Binding | Status | Detail | evidence_digest |
|---|---|---|---|
| none | unqualified | no runtime evidence input is bound to the run | `sha256:7c4b60b3…3a16` (= B7) |
| fault-witness 50810424377, bound `sha256:770d5b82…1cd1ec0` | **error** | runtime evidence is about a different subject (node_artifact_manifest_digest) | `sha256:4554974f…662b` |

Only the manifest digest differs. `product_ref` and `source_revision` match. The document loads and
validates against runtime-evidence@1: the qualifier checks load errors before it checks the subject, and
it reported none. Its `statement_digest` (`sha256:c9d8b173…3539`) equals the canonical digest of
STATE-BUDGET-002's statement in the fixture IR. That is a separate check, not a qualification: G5 never
judged the observations.

A qualification never changes an obligation's verdict. Run A produced no receipt, so there is no
`overall_verdict` or `birth_gate` for `90dfe8d9`.

## Why the subjects differ (observations, not verdicts)

| Node artifact | Built by | Canonical manifest digest |
|---|---|---|
| Deployed node-image: `node-image/evidence/artifact-manifest.yaml` @ `90dfe8d9`, the image's Docker context | committed by l9-state #106. STATE-QUAL records a v0.22.1 `node-build` reproduction at `8ba85c7e` with an explicit `.github` authority root @ `56e0bb2` | `sha256:25a661e3…0298` (the evidence subject) |
| birth-closure node, via `g1d_state_witness.sh` (`git archive`; authority pinned to the compiler's admitted catalogs) | v0.23.0 and `main` | `sha256:b874cbba…9266` |
| `node-build` in a clean clone @ `90dfe8d9`, default authority | v0.23.0 | `sha256:edca37b3…4c1d` |
| `node-build` in a clean clone @ `90dfe8d9` and @ `8ba85c7e`, default authority | v0.22.1 `2b50c31` | `sha256:4196e72e…3f23` (both) |

- The birth-closure node and the deployed node-image have the same file set. Two generated files
  differ, `src/l9_state_node/asgi.py` and `src/l9_state_node/composition.py`, and only in the
  ImplementationIR digest they record: `f48e8dcf…5291` deployed, `75655f4f…f7dc` in the closure.
- `node-image/` and `Dockerfile` are unchanged between `8ba85c7e` and `90dfe8d9`. The deployed image
  carries the RC-era compile, and today's compiler at `90dfe8d9` does not reproduce it.
- None of the four builds above can stand in for the deployed artifact. `node-image/evidence/` has no
  `compilation-receipt.yaml`, so `node_artifact.load` cannot load the node-image as a compiler artifact.
  Following the B7 decision record, I did not judge the evidence against the subject it names (no
  self-subject probe).

## What STATE-BUDGET-002 needs to qualify (each is outside this lane)

1. A closure the runner accepts. That needs either a compiler whose closure binds
   `schemas.fixture_ir.ref` = `l9.fixture-ir/v2`, or a reviewed runner change.
2. One subject for the deploy and the conformance run, either way:
   - the deploy ships the node artifact that the conformance closure is built from, with its
     compilation receipt; or
   - the fault witness is re-run against a deploy of the node artifact that the runner can load and
     reproduce at the release subject.

## Non-goals

This lane changes no G4/G5 code, criteria or schema. It changes nothing in l9-state, l9-deploy or
Quantum-L9/.github. It does not edit the evidence. It does not adopt the evidence's subject.

## Receipt files

Every file digest is in [`STATE-G5-BIND/receipts/SHA256SUMS`](STATE-G5-BIND/receipts/SHA256SUMS).
`runtime-evidence.fault-witness.json` and `fault-witness-50810424377.result.json` are byte-identical
copies of the Actions artifact. They are committed because Actions artifacts expire.
