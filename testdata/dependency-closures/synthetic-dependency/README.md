# Synthetic Dependency golden closure

SYNTHETIC test data. Nothing here is compiler output, a product, or L9 law.

No compiler emits `l9.conformance-closure/v2` yet (ADR-002, issue #13). This tree is written by
`tests/dependency_closure_golden.py` and `tests/test_dependency_closure.py` requires a rebuild to
be byte-identical:

```bash
uv run python tests/dependency_closure_golden.py --write
```

| Path | What it is |
|---|---|
| `closure/closure.json` | the `l9.conformance-closure/v2` closure (subject kind `dependency`, suite binding `local-call/v2`) |
| `closure/subject/` + `closure/subject-manifest.yaml` | the subject: a tiny pure package, bound by `l9-conformance/source-subject-manifest@0` |
| `closure/suite/l9_local_call_cases.json` | the `local-call/v2` case table: a single-call case, a multi-step case (`$from`, `$observed`) and a negative-outcome case |
| `closure/conformance-ir.json`, `closure/fixture-ir.json` | the IRs the closure binds. The fixture IR carries only what the runner reads; how a fixture IR names a non-Gate surface is an open Quantum-L9/.github decision and nothing here settles it |
| `product/fixtures/SYNTHETIC_FIXTURE_CASES.yaml` | stands in for the product-authored fixture document the profile pins by digest |
| `catalog/` | a test-only catalog with one obligation-bearing profile. It is never shipped and is not in `l9_conformance/catalog/` |
