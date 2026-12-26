<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 2

- Branch: `feature/fp31-studio-cps`, base `d3c3c176`, integration `60333a17` (contracts revision 2) merged; enabling
  commit `87011072`. No PR.
- Done, not done: [README.md](README.md).
- Tests: `python -m pytest -q tests/fp31_studio`; with `gateway/vgw` installed, from `gateway/`:
  `python -m pytest -q tests/integration/test_fp31_s2_lease.py tests/integration/test_fp31_s2_cps_api.py`;
  `node tools/apps/studio_demo.mjs`; `python tools/fp31/check_ownership.py --session S2 --base 60333a17`;
  workflow `fp31-s2-studio`.
- Contracts changed: none. Added: channel `ext.alias`, `ext.power_level`; CPS API `/api/v1/cps`. Older files load unchanged.
- Requests: [001](requests/001-package-domain.md) (package), [002](requests/002-gateway-limits.md) (limits),
  [003](requests/003-s3-cps-questions.md) (S3), [004](requests/004-s1-s6-integration.md) (S1, S6),
  [005](requests/005-s4-lease-revision2.md) (lease revision 2).
- Serial ports: [SERIAL_ACCESS.md](SERIAL_ACCESS.md). Hardware checks: [HARDWARE_PLAN.md](HARDWARE_PLAN.md).

## Phase 3: reading the stored configuration (2026-12-25)

[CODEPLUG_READ](CODEPLUG_READ.md). Read only, on synthetic memory; a real radio is refused (`read_not_validated`).
Open: requests [006](requests/006-s3-radio-config-wire.md) (S3) and [007](requests/007-s7-read-reservations.md) (S7).
Not merged: the integration branch after `60333a17` (contracts revision 3 concerns the updater).
S1's request 007: `m17link_apps.py update`; it does nothing until the `updater/` folder is in the tree, and the
packaged Windows program does not contain the updater.
