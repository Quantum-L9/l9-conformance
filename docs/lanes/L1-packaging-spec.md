# Lane L1 — l9-conformance packaging (spec)

Campaign: l9c-packaging. Lane: L1-packaging. Base: b9d8153.

Owner decision (verbatim, relayed by master CTO session_01FYrDGZqNxLcMEnYvoD6VhW): "Fix packaging".

Problem (evidence at b9d8153):
- `pyproject.toml` has `[project]` but no `[build-system]` and no package discovery. `pip install git+https://github.com/Quantum-L9/l9-conformance@b9d8153` fails: "Multiple top-level packages discovered in a flat-layout: catalog, schemas, receipts, testdata, l9_conformance".
- `l9_conformance/runner.py:53-56` resolves `catalog/INDEX.yaml` and `schemas/conformance-receipt-1.schema.json` through `REPO_ROOT` (outside the package), so an installed wheel cannot find them.
- `scripts/run_conformance.py` exists only in a checkout; an installed package has no runnable closure entry point.

Required change (smallest packaging fix):
1. Declare a `[build-system]` and explicit package discovery: only `l9_conformance` is a package. `receipts/`, `testdata/`, `tests/`, `scripts/`, `docs/` are not shipped as packages.
2. Ship the catalog (`INDEX.yaml`, every profile, every fixture it references) and `schemas/conformance-receipt-1.schema.json` as package data inside the wheel, resolved through `importlib.resources` (or the package's own directory), never `REPO_ROOT`. Published profile, fixture and schema BYTES stay identical (AGENTS.md: published bytes are immutable). If files move, use `git mv` and update the `SHA256SUMS` path column and every in-repo reference (`scripts/check_catalog.py`, `scripts/check_core_profile.py`, docs, tests); no digest value in `SHA256SUMS` may change. Record the layout choice in the PR.
3. Receipt behaviour is unchanged: for the same inputs a receipt is byte-identical to one produced at b9d8153, including `_producer_digest` path labels (`l9_conformance/<x>.py`, `schemas/conformance-receipt-1.schema.json`) and any catalog/profile path strings a receipt records. Keep those labels as stable logical names, not filesystem-relative computations.
4. Installed entry point: add a `[project.scripts]` console entry that runs a `ClosureRunRequest` against an explicit work directory (same fixed layout: `<work>/closure/closure.json`, `<work>/product/`, writes `<work>/receipt.json`; same exit codes 0/1/2, same `--timeout`). `scripts/run_conformance.py` keeps its current behaviour and default (`<repo>/work`) and works when invoked by path from any cwd.
5. `uv.lock` regenerated if the build-system change requires it; `make validate`, `make check`, `make test` all green.

Acceptance criteria:
- [ ] A clean `pip install git+https://github.com/Quantum-L9/l9-conformance@<PR head>` (and a local `pip install <wheel>`) into a fresh venv succeeds.
- [ ] From an unrelated working directory, the installed entry point and `python <checkout>/scripts/run_conformance.py` each run a ClosureRunRequest against a work directory and write a receipt (demonstrated with the repo's existing closure test data).
- [ ] New tests build a wheel, install it into an isolated venv, and import the catalog index, every catalog profile/fixture, and the receipt schema from the installed package (not the checkout).
- [ ] A negative test proves a missing packaged resource fails loudly (a named error naming the missing resource), never a silent default or empty catalog.
- [ ] A golden/regression test proves a receipt produced after the change is byte- or digest-identical to the pre-change receipt for the same synthetic input.
- [ ] Existing tests unchanged and green; nothing skipped, xfailed or weakened.
- [ ] Required CI (`Analyze (central Core)`) green on the PR head; independent audit PASS at the same head.

Non-goals: any change to sce, l9-state, Gate_SDK or Quantum-L9/.github; no change to runner semantics, verdicts, isolation or receipt schema; no secrets and no secret-shaped test strings.
