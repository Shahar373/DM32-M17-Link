<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 1 (FP3.1 firmware updater and recovery)

- Branch: `feature/fp31-quick-updater`; merged coordination revision `60333a17` (merge `8d856c0`). No PR (not asked for).
- Revision 2 commits: `9fe58cd` lease, `d2f28f4` facts and outcomes, `d074b78` router and page, `ff08645` tests,
  `c2df7ce` documents. Per finding: [REVIEW_RESPONSE.md](REVIEW_RESPONSE.md).
- Done (HOST / SIMULATION): engine, adapter, packages, version library, approvals, journal, facts and outcomes, check and
  recovery, lease client (contracts 2), Windows window, Pi agent, web API and page, service files, fault injection.
- Managed updates need a gateway with S4-1 (S4 `0c8fda0` has it; the integration branch does not yet). Standalone
  Windows updates do not depend on it. Nothing was verified on hardware.
- Tests (2026-12-24, cloud container): see [REVIEW_RESPONSE.md](REVIEW_RESPONSE.md) for the cross-session runs; also
  `tests/fp31_updater` on this branch 202 passed, 1 skipped (Windows window, run separately: passed); `tests/fp31` 39
  passed; `tests/fp3_kit` 168 passed; `npm run typecheck` clean; ownership 0 outside S1. CI was still queued.
- Not run: a real Pi, a real Windows PC, `install.sh` and the service unit on their target, S7's I-1..I-14.
- `windows/FP31_UPDATE.bat` is removed: it failed `tests/tools/test_apps_launcher.py` (the `ci` run on `ee2b40f`), which
  requires every launcher to go through `tools/apps/m17link_apps.py` (S2). Request 007.
- Hot files touched: none.
- Hardware checks needed: [ACCEPTANCE.md](ACCEPTANCE.md); interruption of a real write is deferred.
- Next step: S4 `0c8fda0` into integration, then S1; `test_updater_scenarios.py`; contracts revision 3 in S1; then
  read-only acceptance on radio B with the owner.
