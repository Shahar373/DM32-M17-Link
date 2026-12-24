<!-- SPDX-License-Identifier: MIT -->
# S1's answer to UPDATER_REVIEW (contracts revision 2)

2026-12-24. HOST / SIMULATION only; no radio, no Pi, no RF. Base: coordination revision `60333a17`, merged.

**Read this first.** Under C3 rule 2 a managed update is refused below `contracts.fp31 = 2`, and no S4 revision reports
2 yet (head `f124ec9`: 1, and no `extra_lock_dirs`). So **no gateway-managed update can run against today's gateway**
(tested with no stand-in: `gateway_too_old`). The other cross-session tests add those two things inside the test process
(`stand_in`). That is not S4's implementation; repeat them when S4-1 lands. GET_INFO is answered by a test function: the
flasher's simulated radio has no host interface.

| Finding | Status | What, and the evidence |
|---|---|---|
| S1-1 owner, the gateway's error code | FIXED AND TESTED | full body; `stop_unconfirmed`, `tx_active`, `port_busy`, `lease_busy`… reach the operator. Real S4 (with stand-in), `test_lease.py` |
| S1-2 returned `lock_dir`, `port`, `key`, `generation` | FIXED AND TESTED | `m17link.lease.hold_port` only; confirmed `held` by this pid, again before the first write; `resume` during the write is `port_busy`. Real S4 (with stand-in) |
| S1-2 `extra_lock_dirs` | FIXED BUT NOT INTEGRATION TESTED | every listed and configured directory is locked; S4 does not list them yet (request 005) |
| S1-3 no fallback | FIXED AND TESTED | mode chosen at start; unreachable, 401/403/404/409/422/429/5xx, bad JSON, incomplete grant: no port opened. Real S4 stopped before the job and before the first write |
| S1-4 unconfirmed boot | FIXED AND TESTED | UNKNOWN `boot_unconfirmed`, not recorded as working, no resume, `check` settles it |
| S1-5 GET_INFO for recovery | FIXED AND TESTED | `recover` asks too; the operator's word is enough only for stock or a manifest with `get_info: false` |
| S1-6 missing callsign | FIXED AND TESTED | identity `unknown` |
| S1-7 gateway result | FIXED AND TESTED | `restored` only after `resume`, then `gateway` with that generation, radio connected, TX not armed; else `not_restored`/`unknown`; `update.gateway` event. Real S4 (with stand-in) |
| S1-8 `build(ctx)`, `NAME` | FIXED AND TESTED | mounted by S4's loader without the stand-in's help; 401, 403, CSRF |
| S1-9 unresolved blocks | FIXED AND TESTED | until a DONE `check` or recovery, also for an identity mismatch |
| S1-10 U-8 | FIXED BUT NOT INTEGRATION TESTED | document only: marked deferred, simulation only |

Also done: the `check` job; `data.facts`, `next`, `success`; all 16 rows of `update_outcomes.json` produced by the
updater (`test_outcomes.py`); the confirmation of UPDATE_ARCHITECTURE (digits at approval, a summary screen and a button
naming the radio at start, both server checks kept).

Two judgements to check: a job stopped before the lease reports `gateway: unknown` (request 006); and an operator may
still hand a kept cable back explicitly ("give back") when the flash is verified. It confirms nothing about the radio.
