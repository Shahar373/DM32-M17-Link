<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 1 (FP3.1 firmware updater and recovery)

- Branch: `feature/fp31-quick-updater`; merged coordination revision 3 `1c8de324` (merge `a249044`). No PR (not asked for).
- Revision 3 commits: `6502ee5` lock folders (S1-11), `f12df7a` five lines and `firmware_installed` (S1-12), then
  documents, screenshots and the workflow. Per finding, and the test runs: [REVIEW_RESPONSE.md](REVIEW_RESPONSE.md).
- Done (HOST / SIMULATION): engine, adapter, packages, version library, approvals, journal, facts and outcomes, check and
  recovery, lease client (contracts 2, answers of revision 3), Windows window, Pi agent, web API and page, service files.
- **On a Pi:** the updater's user must be able to lock `/var/lib/m17link-gateway/run` if it exists, or every update is
  refused (on purpose). Not checked on a real installation; request 008.
- Tests of this branch alone (cloud container): `tests/fp31_updater` 231 passed, 1 skipped (the Qt window, run with the
  system Python: passed); `tests/tools` and `tests/fp3_kit` 228 passed, 95 skipped (no RadioFoundry firmware trees, no
  `openpyxl`); gateway unit 568 passed; `npm run typecheck` clean; ownership 0 outside S1.
- Not run: a real Pi, a real Windows PC, `install.sh` and the service unit on their target.
- `windows/FP31_UPDATE.bat` waits for request 007.
- Hot files touched: none.
- Hardware checks needed: [ACCEPTANCE.md](ACCEPTANCE.md); interruption of a real write is deferred.
- Next step: request 008 (S4); S7's independent run of the lock-folder gate; integration of S4, then S1; then read-only
  acceptance on radio B with the owner.

## Hand-off 2026-12-26: Session 8's findings

Every finding assigned to S1 is corrected on `feature/fp31-quick-updater` ([table](REVIEW_RESPONSE.md)). Open for others:
S7 adds the "radio_off" step to C7 in `SHARED_CONTRACTS.md`; S8 reviews the final commit; the whole-local backup of the
location policy (S8-22, `--whole-local`) is not wired into the updater and was not part of this batch.
