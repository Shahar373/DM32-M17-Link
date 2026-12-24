<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 1 (FP3.1 firmware updater and recovery)

- Branch: `feature/fp31-quick-updater`; merged coordination revision `60333a17` (merge `8d856c0`). No PR (not asked for).
- Revision 2 commits: `9fe58cd` lease, `d2f28f4` facts and outcomes, `d074b78` router and page, `ff08645` tests,
  `c2df7ce` documents. Per finding: [REVIEW_RESPONSE.md](REVIEW_RESPONSE.md).
- Done (HOST / SIMULATION): engine, adapter, packages, version library, approvals, journal, facts and outcomes, check and
  recovery, lease client (contracts 2), Windows window, Pi agent, web API and page, service files, fault injection.
- **Blocked:** no gateway-managed update can run until S4 delivers S4-1 (request 005). Standalone Windows updates do not
  depend on it. Nothing was verified on hardware.
- Tests (2026-12-24, cloud container): `tests/fp31_updater` 201 passed, 1 skipped (Windows window, no PySide6 in that
  environment; run separately: passed) on this branch and over S4 `f124ec9`; `tests/fp31` 39 passed; S4's
  `gateway/tests/integration/test_fp31_*` over `f124ec9` with these files 37 passed, 3 skipped; `npm run typecheck`
  clean; ownership: 0 outside S1.
- Not run: a real Pi, a real Windows PC, `install.sh` and the service unit on their target, S7's I-1..I-14.
- `windows/FP31_UPDATE.bat` is removed: it failed `tests/tools/test_apps_launcher.py` (the `ci` run on `ee2b40f`), which
  requires every launcher to go through `tools/apps/m17link_apps.py` (S2). Request 007.
- Hot files touched: none.
- Hardware checks needed: [ACCEPTANCE.md](ACCEPTANCE.md); interruption of a real write is deferred.
- Next step: S4-1, then S7's integration acceptance, then read-only acceptance on radio B with the owner.
