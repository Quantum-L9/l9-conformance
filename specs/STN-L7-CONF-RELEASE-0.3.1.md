# Lane STN-L7 — cut l9-conformance 0.3.1 (RUNNER_VERSION fix released)

Campaign: state-first-node-12-11 · CTO session: session_017xwbxyyxdFBGRCfEpUi5q3 · Brief-Kind: builder

## OBJECTIVE
The released v0.3.0 tag stamps runner 0.2.0. Cut 0.3.1 through Core's release engine (l9.release/v1;
.l9/release.json uses adapter python-uv, version_authority pyproject.toml, changelog CHANGELOG.md).
The builder produces the release PR; the CTO dispatches the release after it merges.

## REPOSITORIES
- Write: Quantum-L9/l9-conformance.
- Read only: Quantum-L9/l9-ci-core (the engine) and .github.

## SCOPE
- Fresh worktree from main 2de4e42.
- Mirror release PR #29:
  - bump pyproject to 0.3.1;
  - turn the CHANGELOG Unreleased section into "0.3.1 - 2026-12-11";
  - regenerate uv.lock and every artifact that embeds the version (goldens, SHA256SUMS) with its own generator.
- Run `make -C "$HOME/.cursor-governance" release WS="$PWD"` and then the same command with DRY_RUN=1,
  both read-only, and quote both outputs.
- Never run DISPATCH=1.
- Non-goals: version bytes only; do not touch #25 or #26.

## ACCEPTANCE CRITERIA
- pyproject says 0.3.1.
- CHANGELOG has a 0.3.1 section that includes the RUNNER_VERSION fix.
- RUNNER_VERSION reports 0.3.1.
- The DRY_RUN=1 run exits 0, plans 0.3.1, and is quoted in the PR body.
- CI is green; no test skipped or weakened.

## PUBLISH
PR_REMEDIATE=0 make pr, base main. Commit this spec in the PR. Then report
"CTO-STATUS: ready-to-merge <repo>#<n> <head> spec <repo>:<path>@<40-hex commit>".
