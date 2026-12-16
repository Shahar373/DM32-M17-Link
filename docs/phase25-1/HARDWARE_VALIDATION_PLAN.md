# Phase 25.1: hardware validation plan

**Nothing in this plan has been done.** Every row is HARDWARE NOT VERIFIED. No hardware operation is authorised by
this document: each group needs the owner's explicit go-ahead, is run by the owner (or supervised by the owner), and
follows the safety rules in [AGENTS.md](../../AGENTS.md) and the earlier phase plans. Do not transmit unless a step
says so and a licensed operator runs it on a permitted frequency into a dummy load or with an antenna as the step
says. Do not write the radio's external flash.

Owner equipment: one Baofeng DM-32UV, a Windows laptop with Python 3.12 x64, an SDRplay RSP1B, a Raspberry Pi 5.

Before any flash: keep a full backup of the stock firmware and codeplug (CPS read only), note the radio's current
firmware, and have the recovery procedure of [RXTX_OPERATOR_TEST_PLAN.md](../release/RXTX_OPERATOR_TEST_PLAN.md) at
hand. Images are built locally by the owner from a tagged commit (`firmware/scripts/build_profiles.sh`); no image
is published.

## Group A: one radio (no second radio, no SDR)

| # | Check | Image | Pass criterion | Records |
|---|---|---|---|---|
| A-1 | Boot of config D (Lean + E.3 + V2), receive only | eval image D | boots to E.3 home, menus reachable, no reset in 30 min idle | photo of the screen, `m17_stack` view |
| A-2 | Stack margins at runtime | D | `m17_stack` after boot and after 10 min of menus: UI free ≥ 384 B, every task above its floor | screenshot of the stack view |
| A-3 | E.3 receive on FM / AM air band (RX only) and an M17 signal if one is on the air | D | mode chip, meter and "-- dBm" behave as in the gallery | photos |
| A-4 | E.3 readability: daylight, sunlight, night; dark and light | D | owner judgement, notes | photos + notes |
| A-5 | Typed frequency stays visible while a stream is received (Phase 25.1 fix) | D | digits stay on screen | photo |
| A-6 | Messenger V2 menus, chats, search in Hebrew and English, quick replies, without sending | D | screens as in the gallery; nothing transmits | photos |
| A-7 | Hebrew keypad and search on the real keypad | D | final letters and search as in SIMULATION | notes |
| A-8 | Lean profile regression (D vs lean): battery, display, buttons, stock functions | lean, D | no stock function lost | checklist |

## Group B: Windows laptop only

| # | Check | Pass criterion |
|---|---|---|
| B-1 | `tools\storage-analysis\RUN_ENDURANCE.bat` (short run first: `--ops 4000`), then the full campaign overnight | summary PASS, or an honest INCOMPLETE/FAIL with the log kept |
| B-2 | `ANALYZE_BACKUP.bat` on the SYNTHETIC backup, then on the owner's own CPS backup file (read-only) | report written; the backup file unchanged (compare SHA-256 before and after) |
| B-3 | Audio lab on Windows (offline, no microphone first; `selftest`) | 13/13 |
| B-4 | Studio and Home Station launchers from a path with spaces and Hebrew letters | starts, no error |

## Group C: SDR (SDRplay RSP1B, receive only)

| # | Check | Pass criterion |
|---|---|---|
| C-1 | SDR decoder receives a known M17 test signal (from a public source or the owner's radio in a supervised TX session) | frames decoded, CRC ok |
| C-2 | Messenger V2 broadcast vs direct destination as seen on the air | destination field matches what the radio shows |
| C-3 | Does the radio's 1600 TX send the all-zero first frame (KI-25.1-10)? Supervised TX into a dummy load, SDR nearby | first frame bytes recorded; answer yes/no |
| C-4 | Telegram notifier with `MockBotApi` only | no real message sent |

## Group D: a second radio (when available)

| # | Check | Pass criterion |
|---|---|---|
| D-1 | Text message both ways, receipt, "awaiting receipt" → delivered | states as in SIMULATION |
| D-2 | Broadcast to Everyone; unknown sender | grouped as in the gallery |
| D-3 | Voice 3200 and 1600, listening for the start-up click | notes, recording kept locally |
| D-4 | "Last heard" behaviour (KI-25.1-1) | documented |

## Group E: Raspberry Pi 5

| # | Check | Pass criterion |
|---|---|---|
| E-1 | Gateway and Home Station on the Pi with the simulator world | dashboards load, tests of `tests/gateway` pass on the Pi |
| E-2 | Performance numbers (CPU, memory) during the simulated day | recorded |
| E-3 | SDR on the Pi (receive only) | decoder runs, CPU recorded |

## Group F: storage on the radio (needs an owner decision first)

| # | Step | Gate |
|---|---|---|
| F-0 | Owner and RadioFoundry agree an application flash area (IR-18B-2, register S01) | **blocking**; until then no storage code may run on a radio |
| F-1 | Datasheet answer on partial programs per page for the fitted part (S03 stage 0) | no hardware |
| F-2 | Read-only CRC of the approved area and a backup | read only |
| F-3 | Bench test of the store on the approved area with power cuts | only after F-0…F-2, with consent |

Results go to `docs/release/HARDWARE_VALIDATION_MATRIX.md` with the date, the image's commit and SHA-256, and the
evidence (photos, logs). Until then, every row there stays NOT VERIFIED.
