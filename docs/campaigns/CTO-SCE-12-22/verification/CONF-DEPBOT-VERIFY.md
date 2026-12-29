# CONF-DEPBOT-VERIFY: local evidence for the dependabot PRs #46 and #47

Run on 2026-12-29 (UTC), on the master's order of 09:18Z, before the CTO merges either PR. This was
verification only. Nothing was fixed, waived or suppressed, and no test was skipped or weakened.
Nothing was pushed to either dependabot branch. Every clone, venv and build ran in a scratch
directory outside any repository tree. Nothing was written to l9-state or Quantum-L9/.github.

| PR | Change | Head | Verdict |
|---|---|---|---|
| #46 | `uv.lock`: pyyaml 6.0.4 → 6.0.5 | `f5cbfcab056c78217d57110b4bee63568e1f482d` | **PASS** |
| #47 | `uv.lock`: types-jsonschema 4.26.0.20261006 → 4.26.0.20261220 | `47357048a3f2b53b4263bd7eb8c48496c98e0d08` | **PASS** |

```
#46 PASS
#47 PASS
```

Both heads branch from main `aa5bcd9c56c6c5cee2c9466347e4f6222af4689d` (#45), which was also the
baseline. Each PR changes only `uv.lock` (#46: 58 lines in, 58 out; #47: 3 in, 3 out).

## Toolchain

| Item | Value |
|---|---|
| uv | 0.13.8. `Repo.mk` installs 0.12.1 only when no uv is present. |
| Python | 3.12 |
| pytest | the version each head's lock installs, run as `.venv/bin/pytest -p no:cacheprovider` |

## (1) Locked install and tests

Each head was cloned into its own scratch directory and installed from its own `uv.lock`.

uv 0.13.8 refuses `--locked` and `--frozen` together in one `uv sync` call. So the lock was checked
with `uv lock --check` and installed with `uv sync --frozen`, which is the `Repo.mk` `sync` target.

| Head | `uv lock --check` | `uv sync --frozen` | pyyaml | types-jsonschema |
|---|---|---|---|---|
| main `aa5bcd9c` | pass (21 packages) | pass | 6.0.4 | 4.26.0.20261006 |
| #46 `f5cbfcab` | pass (21 packages) | pass | **6.0.5** | 4.26.0.20261006 |
| #47 `47357048` | pass (21 packages) | pass | 6.0.4 | **4.26.0.20261220** |

**Full suite NOT RUN (gate).** The session's execution gate refused `make test` with: "`make test` runs
the whole test catalog, which belongs to CI, not to a chat turn". So the full suite was not run.

The targeted groups below were run at each head. They cover the catalog, the runner, the
qualifiers and the receipt:

```
tests/test_catalog.py tests/test_runner.py tests/test_harness.py
tests/test_qualifiers_static.py tests/test_qualifiers_runtime.py
tests/test_receipt_schema.py tests/test_receipt_golden.py
```

| Head | Passed | Failed | Skipped | Exit | Time |
|---|---|---|---|---|---|
| main `aa5bcd9c` (baseline) | 220 | 0 | 0 | 0 | 233.33 s |
| #46 `f5cbfcab` | 220 | 0 | 0 | 0 | 233.43 s |
| #47 `47357048` | 220 | 0 | 0 | 0 | 234.00 s |

None of the three logs has a skipped, xfail or failed entry. Neither PR has a failure, so neither
has a failure that main lacks.

The catalog checks are the `Repo.mk` `catalog-check` target. Both scripts exit 0 at all three heads:

| Head | `scripts/check_core_profile.py` | `scripts/check_catalog.py` |
|---|---|---|
| main | 0: `PASS: l9.fixture-profile/core@1 membership witnesses l9.dependency-archetype/semantic-subsystem@1 class core` | 0: `PASS: catalog integrity` |
| #46 | 0 (same line) | 0 (same line) |
| #47 | 0 (same line) | 0 (same line) |

## (2) #46: qualify path at `f5cbfcab`

pyyaml parses the catalog, so the qualify path was run with the same subject and closure inputs as
STATE-G5-CLOSE ([STATE-G5-CLOSE-RUN.md](../../CONV-STATE-12-10/STATE-G5-CLOSE-RUN.md), #41). The steps
follow `.github/workflows/qualify-state.yml`:

1. **Subject.** l9-state `884c0750abdf09f0cc01e886ca66ac94c28e41fd`, tag v0.1.3.
2. **Compiler.** v0.24.0 `289500ee`, installed by State's own
   `scripts/ci/install_pinned_compiler.sh`. The script exited 0, so the wheel, the release identity
   and the `package_digest` `sha256:35eba5e5…0ff1` all verified.
3. **Authority.** A git checkout of `Quantum-L9/.github` at
   `218057b03a76f7af51cf51f5cc647831b1de772e`, State's `authority.baseline_revision`.
4. **Closure.** `l9-semantic-compiler birth-closure --source-root . --source-revision 884c0750…`
   was run from the State checkout and printed `status: closure_compiled`. `closure.json` is
   `sha256:74c52f342bb089d79d3c4a636031034ef84953cf3795c3fa48eb7bf941c77586`, byte-identical to
   [STATE-G5-CLOSE/receipts/closure.json](../../CONV-STATE-12-10/STATE-G5-CLOSE/receipts/closure.json).
5. **Runtime evidence.**
   [runtime-evidence.fault-witness.json](../../CONV-STATE-12-10/STATE-G5-CLOSE/receipts/runtime-evidence.fault-witness.json)
   was copied byte for byte. It is
   `sha256:350ba94e98c267daa1547cdcb167cb0519d4f8cb536bd1bc8454b4a1a82922ce`, Fault Witness run
   51704898802.
6. **Work directory.** It holds `closure/` (the compiled `conformance/`), `product/` (a clean clone of
   State at `884c0750`, no build byproducts) and `runtime-evidence.json`.
7. **Venv, one per head.** It was built from the head's own lock with
   `uv export --frozen --no-dev --no-emit-project` and installed with `--require-hashes`. Then the
   head itself, `state[server]` and State's `pytest==9.1.1` were added, as the workflow adds them.
   The resolved versions were pyyaml 6.0.4 for main and 6.0.5 for #46, with jsonschema 4.26.0,
   pymongo 4.18.3 and l9-state 0.1.3 in both.
8. **Run.** The command was
   `l9-conformance-run --qualify --timeout 60 --runtime-evidence-digest sha256:350ba94e…22ce`.

The first attempt used a `git archive` export of the authority. The compiler refused it, with every
`product_gate` false and `UNSATISFIED_PRECONDITION`, so it needs a git checkout. The workflow uses a
git checkout too.

| | main `aa5bcd9c` | #46 `f5cbfcab` |
|---|---|---|
| Exit | 1 (a non-pass receipt, the normal outcome here) | 1 |
| `overall_verdict` | `unresolved` | `unresolved` |
| grade | `candidate_authority_rehearsal` | `candidate_authority_rehearsal` |
| `birth_passable` | True | True |
| **STATE-BUDGET-002** | **`qualified`** | **`qualified`** |
| STATE-DOMAIN-001, STATE-PROVIDER-001, STATE-BIRTH-001 | `qualified` | `qualified` |
| Receipt (raw bytes) | `sha256:9112ad50…fddc` (digest `3675fe0d…25d1`) | `sha256:94b2f47f…9384` (digest `b1b1d865…62c4`) |
| Receipt, normalized (below) | `sha256:87b744df256a280f28eef9694ba8cd496b53763c667cac6bd48350d9d544d447` | `sha256:87b744df256a280f28eef9694ba8cd496b53763c667cac6bd48350d9d544d447` |

**STATE-BUDGET-002 is still `qualified` at `f5cbfcab`.**

**Byte identity: no as raw bytes, yes once the per-run fields are removed.** The two receipts
differ only in these keys:

| Key | Lines that differ, each side |
|---|---|
| `junit_digest` | 158 |
| `record_digest` | 158 |
| `receipt_digest` | 1 |
| `receipt_identity` | 1 |

Both runs finished in the same second, so `emitted_at` is identical (`2026-12-29T09:31:08Z`).

That set of keys is the one any two runs of one code base produce. STATE-G5-CLOSE recorded it for
two runs at one revision: its `qualified-51705102499` and `repeat-51705208521` receipts differ in
exactly `junit_digest`, `record_digest`, `receipt_digest`, `receipt_identity` and `emitted_at`.

After those keys are removed (`del(.emitted_at, .receipt_digest, .receipt_identity)` plus every
`record_digest` and `junit_digest`, keys sorted), main and #46 are byte-identical. No verdict,
evidence digest, criterion, qualifier code digest or case outcome differs between pyyaml 6.0.4 and
6.0.5.

For the record, the normalized main receipt also differs from the STATE-G5-CLOSE receipt (built at
l9-conformance `2f51afc`), but only in producer identity:

- The runtime-evidence qualifier `code_digest` is `055102fc…ec56` at `2f51afc` and
  `53cb8da1…d401` at `aa5bcd9c`.
- The runner `code_digest` is `5d24ac06…3503` at `2f51afc` and `eeef18a1…7120` at `aa5bcd9c`.
- The runner `version` is 0.3.1 at `2f51afc` and 0.4.0 at `aa5bcd9c`.

That comes from code merged on main since then (0.4.0, #43, #45), not from either dependabot PR.

## (3) #47 against main + #46

To test "#46 merges first", I simulated main + #46. `git merge-tree --write-tree aa5bcd9c f5cbfcab`
gave tree `881c0537…`, and that tree went into a scratch commit, `0550c251…`, which no ref points to.

`git merge-tree --write-tree 0550c251 47357048` then exits 0 with tree
`1532291f1273e406af595c2fba4f8d98781940ad`. **There is no conflict.** Its `uv.lock` holds pyyaml 6.0.5
and types-jsonschema 4.26.0.20261220, and it differs from main + #46 only in #47's three lines.

#47 does not touch pyyaml and none of its changes reach runtime code: types-jsonschema is a
type-stub package in the dev group, absent from the runtime export. Its qualify path was therefore
not re-run (not required by the brief).

## Static checks (`make check`)

The types-jsonschema stubs in #47 matter only to pyright. So the `Repo.mk` `lint` and `typecheck`
leaves were run at every head, from each head's own `.venv`:

| Head | `ruff format --check` | `ruff check` | `pyright` (strict) |
|---|---|---|---|
| main | 63 files already formatted | All checks passed! | 0 errors, 0 warnings, exit 0 |
| #46 | 63 files already formatted | All checks passed! | 0 errors, 0 warnings, exit 0 |
| #47 | 63 files already formatted | All checks passed! | 0 errors, 0 warnings, exit 0 |

## Not covered

- The full suite (gate, above), and the `REPO_TEST_FAST_PATHS` and full-only modules outside the
  targeted groups.
