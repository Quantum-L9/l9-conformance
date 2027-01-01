# CONF-GRANTS: the auditor record of this campaign in this repository

Brief-SHA256: 7b10bf8c02e950030830eb7373ad0332e193e8880be3bca5c0bfa812bba516ed

Ordered by SCEF-M292, lane 1.

## Why

An auditor hands a failing test to the builder of a pull request with `audit_patch.py` of Cursor-Governance. Its
`receive` command reads which sessions are auditors from `docs/campaigns/<campaign>/cto-grants.json` on `main` of the
repository the pull request is in. This repository had no such file for the campaign, so no such test could be received here.

## What is added

1. `docs/campaigns/SCE-FULL-PRODUCT-REALIZATION-01/cto-grants.json`, with the bytes of the same file on `main` of
   `Quantum-L9/l9-semantic-compiler-engine` (`0baa4bb904d9aca939c3a7e90d388f0e51631ab3`, last changed by #282 there). It names
   two auditors and grants no path (`grants: []`).
2. This document.

## Acceptance

- **AC-1.** The bytes are those of the source, and `ops/scripts/validate_cto_grants.py` of Cursor-Governance accepts the file.
- **AC-2.** Two documents are added and nothing else changes. Neither is in the wheel, which holds `l9_conformance/` only.

## Evidence

- Both files are the git blob `c2b97f4657b8932ce3bd384ff9c409ee680b25b0` (sha256
  `b145492bd3f08a9a275b3391c2a017afe1c84a607fb7e9e1e6aa8a45cfa8932c`).
- `validate_cto_grants.py --root .`: `PASS: every campaign cto-grants.json is valid (schema and binding-gate shape)`.
- `uv build --wheel`: the wheel holds neither document.
