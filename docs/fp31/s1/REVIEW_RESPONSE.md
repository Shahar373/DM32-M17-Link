<!-- SPDX-License-Identifier: MIT -->
# S1's answer to UPDATER_REVIEW (contracts revision 2)

2026-12-24. HOST / SIMULATION only; no radio, no Pi, no RF. Base: coordination revision `60333a17`, merged.

**Cross-session results** (S4 `0c8fda0`, which has S4-1 to S4-4; no stand-in there):

- `test_s4_integration.py`: 21 passed, 1 skipped (the "old gateway is refused" test, which needs one that reports 1).
- Throwaway local merge of `integration/field-preview-3.1` @ `92c007d`, S4 `0c8fda0` and this branch (merged cleanly,
  not pushed): `tests/fp31_updater` 201 passed, 2 skipped; `tests/fp31_integration` 22 passed, 1 failed:
  `test_updater_gate` wants `test_updater_scenarios.py` (I-1 to I-14), which is not written.
- This branch alone still holds the old S4 code (contracts 1): there the managed tests use a labelled stand-in, and one
  test shows that gateway refused.

GET_INFO is answered by a test function: the flasher's simulated radio has no host interface.

| Finding | Status | What, and the evidence |
|---|---|---|
| S1-1 owner, the gateway's error code | FIXED AND TESTED | full body; `stop_unconfirmed`, `tx_active`, `port_busy`, `lease_busy`… reach the operator. Real S4, `test_lease.py` |
| S1-2 returned `lock_dir`, `port`, `key`, `generation` | FIXED AND TESTED | `m17link.lease.hold_port` only; confirmed `held` by this pid, again before the first write; `resume` during the write is `port_busy`. Real S4 |
| S1-2 `extra_lock_dirs` | FIXED AND TESTED | the listed directory is locked while writing. Real S4 `0c8fda0` |
| S1-3 no fallback | FIXED AND TESTED | mode chosen at start; unreachable, 401/403/404/409/422/429/5xx, bad JSON, incomplete grant: no port opened. Real S4 stopped before the job and before the first write |
| S1-4 unconfirmed boot | FIXED AND TESTED | UNKNOWN `boot_unconfirmed`, not recorded as working, no resume, `check` settles it |
| S1-5 GET_INFO for recovery | FIXED AND TESTED | `recover` asks too; the operator's word is enough only for stock or a manifest with `get_info: false` |
| S1-6 missing callsign | FIXED AND TESTED | identity `unknown` |
| S1-7 gateway result | FIXED AND TESTED | `restored` only after `resume`, then `gateway` with that generation, radio connected, TX not armed; else `not_restored`/`unknown`; `update.gateway` event. Real S4 |
| S1-8 `build(ctx)`, `NAME` | FIXED AND TESTED | mounted by S4's loader without the stand-in's help; 401, 403, CSRF |
| S1-9 unresolved blocks | FIXED AND TESTED | until a DONE `check` or recovery, also for an identity mismatch |
| S1-10 U-8 | FIXED BUT NOT INTEGRATION TESTED | document only: marked deferred, simulation only |

Also done: the `check` job; `data.facts`, `next`, `success`; all 16 rows of `update_outcomes.json` produced by the
updater (`test_outcomes.py`); the confirmation of UPDATE_ARCHITECTURE (digits at approval, a summary screen and a button
naming the radio at start, both server checks kept).

Two judgements to check: a job stopped before the lease reports `gateway: unknown` (request 006); and an operator may
still hand a kept cable back explicitly ("give back") when the flash is verified. It confirms nothing about the radio.

**Contracts revision 3** (`0e1c000`, on the integration branch) is **not** merged: S1 was told to merge revision 2.
It adds `firmware_installed`, `gateway_next` and five status lines in each UI; the updater does not produce them yet.
