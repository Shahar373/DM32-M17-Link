<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 1 (FP3.1 firmware updater and recovery)

- Branch and code commit: `feature/fp31-quick-updater` @ `ee2b40f16de46175750f9d39ab4db3eb4ca7a316`, from
  `d3c3c1765c9409cd538b83d01c34d2c4c1d8a334`. No PR (not asked for).
- Done (HOST / SIMULATION): engine, tool adapter, local packages, approvals, journal and recovery, serial lease client,
  post-restart check, Windows window, Pi agent, web API and page, Pi service files, `build REF`, fault injection,
  timing estimates, these documents.
- Not done / blocked: nothing on hardware. Web path unusable end to end until requests 001–003. Data-flash restore does
  not exist. First install stays with the FP3 kit. GitHub Release publication disabled. Pi installer, service unit,
  Windows `.bat` and `build REF` with a real toolchain were not run on their targets.
- Tests (2026-12-24, cloud container):
  `M17LINK_RF_TOOL=… python -m pytest -q tests/fp31_updater` → 94 passed (also green in workflow `fp31-s1-updater`);
  `python -m pytest -q tests/fp31` → 30 passed; `M17LINK_FW_TREE=… python -m pytest -q tests/fp3_kit` → 156 passed;
  `gateway/tests/unit` → 567 passed, 1 failed, the same as at the baseline commit in this environment
  (`test_the_library_that_is_imported_is_this_checkouts`: an installed `m17link`);
  `npm run typecheck` in `gateway/frontend` → clean; `check_ownership.py --session S1` → 0 outside S1.
- Contracts: implements C7 and the client side of C3. One deviation in state order (request 004).
- Integration requests: `requests/001`–`004`.
- Hot files touched: none.
- Hardware checks needed: [ACCEPTANCE.md](ACCEPTANCE.md).
- Next step: S4 lease API and router mounting; then acceptance stage U-1 on radio B with the owner.
