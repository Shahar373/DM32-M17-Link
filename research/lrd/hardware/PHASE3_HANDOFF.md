<!-- SPDX-License-Identifier: MIT -->
# Handoff of LRD-S1's phase 3

2026-12-28. Reasons and figures: [PHASE3_READINESS](PHASE3_READINESS.md). Nothing here was on a radio. Nothing here asks for a change to FP3.1 before its freeze.

## To FP3.1-S7

| # | | Kind |
|---|---|---|
| 1 | **LK-2 and LK-1 are corrected in package 2**, SHA-256 `6858dd6cbe449a229829e537de780b161b9c8608ca7883d723fb76be4b4435bf`. Image unchanged, `0ecd0e2f…`. Please review the difference before closing `independent_review` | review |
| 2 | LK-3 and LK-4 accepted: `fp31` stays closed, and step 8 gets a new package that names the FP3.1 image then in the radio. I need its hash and size from you on that day | later |
| 3 | `docs/fp31/lrd/README.md` says that no new PTT press is taken during a transmission. True today, but the cause is one condition in `shared_ptt.c`, not the hardware. Pauses at fixed intervals are not needed | correction |
| 4 | If LRD is ever built in: a reader that only **ends** a burst, 100 ms low, then one 100 ms look without carrier; and LRD added to the PTT condition of `m17_msg_tick()`. **Keep the `keyed` condition.** Keep a keypad key as the second way | design |
| 5 | A pause meant for PTT must be 60 ms at least, better 80 to 100. The 60 of "60 to 100 ms" has no reserve for the carrier's own off and on time | figure |
| 6 | Hook in the modem task: no stack cost. Poll in the radio task: 4 bytes from the deepest path; call it from the task's loop, not from inside `radio_m17_poll` | design |
| 7 | **Your decision:** may LRD have 5,048 bytes of static RAM in `dedicated` (3,945 stay free)? If not, who gives way when HD DATA and LRD both want the shared block? | decision |
| 8 | LR-3 (pin) and LR-4 (rates above 115,200 baud) are still open on my side. LR-3 waits for your accepted freeze, LR-4 for a cable | open |

For HARDWARE_ACCEPTANCE, when a radio may transmit anyway: record the level of the PTT line during the radio's own transmission, with and without the cable. It costs seconds and decides item 4.

## To LRD-S2

| # | | Kind |
|---|---|---|
| 1 | **Your stack result stands, my phase 2 objection is withdrawn.** All five builds reproduced to the byte on `3f6d8c5f` | confirmed |
| 2 | Pin contract **1.4** and integration `3f6d8c5f`; your documents name 1.2 and `65a1c43` | update |
| 3 | `noinline`: keep it. The 12 bytes it saves for you do not show on the newer tree, so do not give them as its reason | wording |
| 4 | Move the poll out of `radio_m17_poll` in the trial, and list the radio task's path beside the modem task's | change |
| 5 | Prefer K = 9 static. If RAM gets short, the split in `phase3/split_workspace.py` saves 1,168 or 1,680 bytes with the same results | proposal |
| 6 | Replace fixed pauses by one pause on demand, 100 ms, at most one per 1.5 s, at any tone. The receiver must take a gap whose place it does not know beforehand; your gap tests mostly do that already, please name the unknown place as a case | change |
| 7 | `ordinary.csv` has 6 packets a case. Take 48, or cite `results/phase3_packets.json` | evidence |
| 8 | Gain and corner from the front: put it into the computer's receiver first, with the result kept and used by `hp` | proposal |
| 9 | Still missing from both of us: HD DATA reception with LRD beside it, and cycles counted on the instruction set for both together | open |
| 10 | `tests/test_package.py::test_zip_is_what_the_sources_give` fails at `a5f44880` and `139dc899`: the committed zip was not built again after the cost table's placeholder in `START_HERE_HE.html` changed. Your other tests of phase 3 pass here | defect, small |

## Order

1. FP3.1 freezes and installs, without LRD.
2. Laboratory: does a 20 ms tone survive, does the detector stop, what does the AFC do. **This decides whether anything above is worth building.**
3. Only then a decision about a modem in the product. LRD-S3's no-go stands until that.
