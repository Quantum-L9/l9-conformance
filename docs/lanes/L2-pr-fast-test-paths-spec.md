# Lane L2 — PR fast test paths (spec)

Repo: Quantum-L9/l9-conformance. Base: fresh branch from current origin/main (b9d8153), not from #8. One PR for this lane.

## SPEC
- Lane spec: `docs/lanes/L2-pr-fast-test-paths-spec.md` — commit this section verbatim there as the first commit.
- Master CTO ruling A′ (precedent: Cursor-Governance P-CI #1490, sce #81): the Core PR expense guard (l9-ci-core e59d14c `tools/pr_expense_guard.py`) rejects `Repo.mk` `pytest: uv run python -m pytest tests` as REPO_TEST_FULL. Make `repo-test` / the pytest phase a literal BOUNDED_FAST selection that enumerates every test module/directory that exists under tests/ today (e.g. `tests/test_catalog.py tests/test_closure.py … tests/test_runner.py`, via a REPO_TEST_FAST_PATHS variable if that is the guard's recognised form — read the guard's accepted shapes from the job log/contract, do not guess). Zero tests dropped.
- [ ] `Analyze (central Core)` green on the L2 PR head (the guard reports BOUNDED_FAST, not REPO_TEST_FULL).
- [ ] New guard test `tests/test_repo_test_paths.py` fails when any `tests/**/test_*.py` or `tests/**/*_test.py` is not covered by the literal list in Repo.mk (and when the list names a path that does not exist).
- [ ] The collected test count of `make test` equals that of `uv run python -m pytest tests` at the same head (state both numbers in the PR); runtime measured and stated (well under Analyze's 30-min timeout).
- [ ] No test-deep split, no skip/xfail, no test removed; `make validate check test` green.
- [ ] If the guard rejects a literal enumeration that is effectively the full set, STOP and write CTO-BLOCKER with the guard's exact message — do not edit l9-ci-core, do not weaken the list.

## WRITE PATHS
- `Repo.mk`, `tests/test_repo_test_paths.py`, `docs/lanes/L2-pr-fast-test-paths-spec.md`. Never the generated root `Makefile`, never `.l9/repo-workflow.json` without a CTO-QUESTION.
