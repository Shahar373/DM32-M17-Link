<!-- SPDX-License-Identifier: MIT -->
# ST-02: current state

2026-12-24. **Status: NOT TESTED on hardware.** Nothing in this document was executed against a radio.

**2026-12-29: the program below cannot run.** The firmware refuses every memory write from the cable ([S8-81](s8/GATES_RADIO_A_REVIEW.md#s8-81)). Its replacement only reads: [draft](bench-drafts/README.md). What follows is kept as it was.

## Question

Eleven buffers of the image, among them the sector buffer of every settings and codeplug write, live in modem SRAM
`0x18004F90`–`0x18007B50`. Upstream measured that range with codec 047; both radios have 049. Only sector writes are read back.
Procedure: [TWO_RADIO_PLAN step 1.5](../fp3/TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone).

## What changed since the procedure was written

| Procedure assumes | Now |
|---|---|
| No setting or CPS write since installing | Radios are reported in daily use (messages, Gateway, Telegram, GPS configured). The radio also saves channel, zone and VFO by itself. **The precondition can no longer be claimed.** |
| Radio B freshly installed, factory-state dumps current | Dumps predate FP3 writes. A new backup of each radio is needed. |
| Radio A still on FP2 | Reported flashed with FP3. No installation record for A in the repository. |
| Approval for transmission absent | Radio-to-radio audio is reported; no TX-stage approval is recorded in the repository. |

A later PASS says the RAM is left alone **from then on, in the parts that ran**. It does not show that earlier writes were
intact. Channels and settings must be compared with a saved CPS file by eye or tool.

## The program

`tools/fp3-kit/st02/st02.py` with `tests/fp3_kit/test_st02.py` is on the integration branch since Phase 1, taken unchanged from
`release/fp3-rc1-preparation` @ `1d71e79` (`st02.py` SHA-256 `fd7b9eda…08aa`, the file the review approved). It writes a pattern into unused RAM, restarts once, writes no flash or setting and requests no
transmission. It accepts only application `b880de69…` and compares the whole program flash first. It has run only in SIMULATION.
It does **not** check which radio is connected or that TX inhibit is on. The review branch records its image check as verified.

Checked when it was integrated (reading, HOST and SIMULATION; nothing was run on a radio):

- The kit's pins do not cover `st02/`; the kit's release tests pass and its files did not change. No evidence file or backup was touched.
- Contracts: it adds no interface. It opens the port **without** the `DeviceLock` that C3 asks of FP3.1 programs (X-23). It is a one-time
  bench program of FP3, so it was not changed: its reviewed hash is worth more.
- It needs `tools/rfoundry_debug.py` of RadioFoundry `56417e3e` on the PC and checks its SHA-256. 10 of its 12 tests skip without
  RadioFoundry. They were skipped in CI as well until Phase 1 repaired it ([G-8](CI_COVERAGE.md#gaps)); the review ran all 12 itself.
  Only the test's search path was changed, not the program.
- It accepts only the installed application. **A later firmware needs new ranges and a new review**, not a changed hash.

## Parts and what each needs

| Part | Hardware | Needs beyond radio B | Counts |
|---|---|---|---|
| idle, hd_selftest, soft_reset | yes | nothing | yes |
| fm_rx, dmr_rx | yes | a signal already on air | yes |
| m17_3200_rx, m17_1600_rx | yes | radio A transmitting: **owner's TX approval**, dummy loads | yes |
| hd_live_rx, hd_data_rx | yes | radio A sending HD (now possible if A runs FP3): **owner's TX approval** | yes |
| after_tx (step h) | yes | TX stage approval | later |

Verdict is `PARTIAL` until every counting part passes. The order problem the review raised (HD reception parts need HD
transmission, which was to come after ST-02) is for the owner to decide.

## Updated procedure for used radios

1. Owner states what was changed or written since FP3 was installed, on each radio.
2. Backup first: CPS channel file, then program-flash and data-flash reads (about 25 minutes per radio at 115200, computed).
3. Compare channels and settings with the earlier CPS file; note differences. Keep both.
4. Dummy load, full battery, TX inhibit ON and seen; Gateway stopped and its cable lease released.
5. Run the radio-only parts. Touch no knob or key except as told: an automatic settings save changes the sector buffer.
6. **Any change in the free ranges or the sector buffer is a FAIL** and stops settings and CPS writes on both radios. If a save
   may explain a sector-buffer change, record it and repeat the session; the FAIL stands until a repeat explains it.
7. Signal parts only after the owner's approval for the transmitter used.
8. Switch off and on after every session.

Radio B has the recorded approval (without transmission). **Radio A needs its own approval**; the program's `-MERGED-RADIO-`
check would accept it, so the operator must not rely on the program for this.
