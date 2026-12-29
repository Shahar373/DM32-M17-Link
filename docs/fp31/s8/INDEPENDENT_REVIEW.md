<!-- SPDX-License-Identifier: MIT -->
# Independent technical review of M17Link FP3.1

Session 8, 2026-12-26. Branch `review/fp31-independent-s8`, from `3ce8886b`. **Reviewed revision: `08b389239e9d8e097c8372f0bfbeaf17540edb17`.** I took no part in the development.
Labels: HOST, SIMULATION, SYNTHETIC, BUILD, SOURCE. **HARDWARE: none.** No radio, port, Pi, Telegram or transmission was used, and no product code was changed.

## Is the candidate suitable for controlled hardware acceptance?

**For the steps that write no flash and transmit nothing: yes, under written conditions. For installing it: not yet.**

The candidate is honest and well built: every image hash and test count that I repeated was right. Some statements about behaviour were not; they are in the table below. No P0 was found. Five P1 were; each has a small repair, and none is in the firmware image.

## Nine verdicts

They are separate. None of them approves another.

| # | Subject | Verdict | Why, and what would change it |
|---|---|---|---|
| 1 | Further development on a computer | **GO** | tests and builds are reproducible and trustworthy enough to build on |
| 2 | Demonstration on Windows | **GO since 2026-12-29, now for the ZIP `055f4c21…`** ([why](BENCH_DRAFTS_REVIEW.md#the-corrected-windows-package-055f4c21)); before: CONDITIONAL GO | simulated devices, no cable; everything called simulated; do not show the CPS "write done" as proof (S8-11). The windows were not looked at by hand here |
| 3 | Read-only inspection of the radios | **CONDITIONAL GO** | gateway stopped, cable on a PC, dummy load, TX inhibit; the kit's tools only, **not the updater** (S8-31, S8-41) |
| 4 | ST-02 | **Radio A: the package `875b5e56…` is NO-GO until [S8-88](BENCH_PACKAGES_REVIEW.md#s8-88) is corrected; then CONDITIONAL GO for the parts without a signal, with `st02_read.py`** ([conditions](BENCH_DRAFTS_REVIEW.md#second-look-bbb01bf0)). Radio B and `st02.py`: NO-GO (S8-81); before: CONDITIONAL GO for radio B, NO-GO for radio A | after fresh, checked backups; the owner's approval exists for B only. It has to come before an install (S8-05) |
| 5 | First controlled install | **NO-GO** | S8-40 to 43, 46, 48, 50; ST-02; backups; the way back was never run |
| 6 | Gateway on the Raspberry Pi | **NO-GO** | S8-20, S8-30; the lines are raised at each opening and unmeasured (S8-33); it is not known which deployment runs there |
| 7 | Production CPS writing | **NO-GO** | no atomic write, a mixture stays unnoticed, a lost timeslot, a backup without keys (S8-10, 12 to 14). It is switched off today, and rightly |
| 8 | RF experiments in the field | **NO-GO** | nothing has transmitted with this firmware; the statistics overstate (S8-25 to 27). Raw logs are fine to collect once transmitting is approved |
| 9 | D-1, receipts follow the permission | **CONDITIONAL GO as a design, NO-GO for a build** | right direction, but three reproduced orders lose or double a receipt. Ten conditions in [D1_DECISION](D1_DECISION.md) |

## P1

| ID | In one line | Session |
|---|---|---|
| [S8-20](FINDINGS.md#s8-20) | Internet gap: messages to Telegram become "uncertain" at once and are never sent again. **The gateway installed today has the same source** | S4 |
| [S8-30](FINDINGS.md#s8-30) | The direct updater and a program of the gateway's user can both hold the port on a Pi | S1 |
| [S8-31](FINDINGS.md#s8-31) | "Read-only" tools write to a port that another program holds | S7 |
| [S8-40](FINDINGS.md#s8-40) | "The radio will start as usual", over a half-written radio | S1 |
| [S8-41](FINDINGS.md#s8-41) | The updater opens the port and starts sending before the radio is known to be off | S1 |

All five were reproduced and sent to Session 7 for the coordinator during the review. All 47 findings: [FINDINGS](FINDINGS.md).

## Documents against code

| Document says | Code or experiment | |
|---|---|---|
| Four image hashes; test counts; CI on the candidate | equal | **true** |
| Modem memory: same layout as the installed image | equal in all four images | **true** |
| Held key while a computer sends: may stay unseen | figures of PTT_TIMING repeated to the digit | **true**, a model |
| ROLE: a press ends the attach and the permission | not for the press that breaks into a call | **incomplete**, S8-01 |
| RISKS K14: permission can be inherited within 4 s | up to 30 s with the exact next number | **wrong**, S8-09 |
| OWNERSHIP_REVIEW: the direct updater locks "the gateways' known ones" | `/run/m17link` is missing | **wrong**, S8-30 |
| OW-6 and SAFETY: raised lines concern Phase 10 only, or never | the vehicle gateway too | **wrong**, S8-33 |
| STAGING: five gaps | seven | **incomplete**, S8-12, 13 |
| CPS documents: a written backup is the way back | the backup has no keys | **wrong**, S8-14 |
| HARDWARE_ACCEPTANCE stage 3 on the accepted image | impossible on `dedicated` | **incomplete**, S8-05 |
| Telegram service: network errors are tried again | not with the live class | **wrong**, S8-20 |
| Updater: no "done" without a full read-back | true in 76 cut-off cases | **true** |

## What is good

- One receipt per copy, never a false "delivered", in every order tried with today's rules.
- The updater never called an uncertain write "done" in a normal order, and writes only where it says.
- The managed hand-over of the port survived every `kill -9`, and never turns into working alone.
- Nothing that is enabled can write a codeplug.
- The project lists its own open points; most of what I found in the RF lab was on its list already.

## Reports

[FINDINGS](FINDINGS.md) · [FIRMWARE](FIRMWARE_REVIEW.md) · [UPDATER](UPDATER_REVIEW.md) · [SERIAL OWNERSHIP](SERIAL_OWNERSHIP_REVIEW.md) · [D-1](D1_DECISION.md) · [CPS](CPS_REVIEW.md) · [GATEWAY AND MAPS](GATEWAY_MAPS_REVIEW.md) ·
[VALIDATION](VALIDATION_REVIEW.md) · [HARDWARE READINESS](HARDWARE_READINESS.md) · [evidence](evidence/README.md)

**Newest: [BENCH_PACKAGES_REVIEW](BENCH_PACKAGES_REVIEW.md), 2026-12-29: the two bench packages. Demonstration GO; the real HW-G2 run on A CONDITIONAL GO; the real ST-02 run waits for S8-88.**

**Before it: [BENCH_DRAFTS_REVIEW](BENCH_DRAFTS_REVIEW.md), 2026-12-29: two bench programs, both fit for their purpose, neither run on a port; the Windows package, accepted (verdict 2 is GO for that ZIP).**

**Before it: [GATES_RADIO_A_REVIEW](GATES_RADIO_A_REVIEW.md), 2026-12-29: ST-02 cannot run as written (verdict 4 is NO-GO for both radios), and the gates for radio A.**

**Latest: [CANDIDATE_4_REVIEW](CANDIDATE_4_REVIEW.md) of `83e6afc9`, accepted as the host candidate on 2026-12-29, with the nine verdicts as they stand.** Before it: [CANDIDATE_3_REVIEW_2](CANDIDATE_3_REVIEW_2.md) of `bc210b37` and [CANDIDATE_3_REVIEW](CANDIDATE_3_REVIEW.md) of `66282144`.
After this report: [CORRECTIONS_REVIEW](CORRECTIONS_REVIEW.md) of `545f104f` and [part 2](CORRECTIONS_REVIEW_2.md), the updater at `9b35bd87`. This page and FINDINGS stay as they were for `08b38923`.

## How it was done

First the code, then the documents. The lead reviewed firmware, role, receipts, timing, D-1, builds and CI. Four assistants of this session each took one area (updater, port, gateway and maps, CPS); the lead ran every P1 and most P2
again. Findings seen by the area reviewer only are marked so.

Two suspicions of mine were wrong and were dropped: that CI skips the automatic-role suite, and that `continue-on-error` hides a mandatory job.
**Correction, 2026-12-28:** the second suspicion was right. The job `composite` of `system-integration` was red and hidden that way, for seven runs by Session 7's count.

## Not checked

- Anything on hardware: keying by the lines, stack, timing, heat, audio, range, USB numbers.
- Voice through the private codec, by ear or by test.
- The bytes on the two radios, and what really runs on the Pi. All of that is the owner's report.
- Windows by hand; a Pi for longer than a CI job on ARM; the live Telegram service.
- Licences and export rules.

## Hand-off

- **Done:** ten areas, nine verdicts, 66 passing evidence tests (SIMULATION), 89 mutations by this session and 17 of the project repeated.
- **Not done:** no repair, no D-1, no merge, no pull request.
- **Contracts changed:** none. **Hot files:** none; only `docs/fp31/s8/`.
- **For the owners:** S1: S8-30, 40 to 52. S2: S8-10, 11, 14 to 16. S3: S8-01 to 05, 09, 12, 13. S4: S8-20 to 24, 32 to 38. S6: S8-25 to 29. S7: S8-05 to 07, 31, 44.
- **Next step:** the five P1 with their tests, then a review of those changes only, then the read-only inspection.
