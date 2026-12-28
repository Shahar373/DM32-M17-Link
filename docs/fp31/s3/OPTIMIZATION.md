# FP3.1 firmware: resource optimization (Session 3, Phase B)

Evidence: **BUILD** (linker figures and static stack analysis) and **HOST** (tests). Nothing here ran on a radio.
Overlay `3100-m17link-fp31-dedicated.patch`; every switch is off by default.

## Profiles

| Profile | Flash | RAM | UI stack free (floor) | For |
|---|---|---|---|---|
| `m17link-fp3-full` (installed, rollback) | 764,152 (84.80 %) | 177,280 (83.84 %) | 636 (608) | the installed image, the way back |
| `m17link-engineering` | 708,304 (78.60 %) | 172,088 (81.38 %) | 1,148 (1,116) | bench: Audio Test, HD self-test, satellite page, debug memory writes |
| `m17link-dedicated` | 683,288 (75.83 %) | 170,592 (80.67 %) | 1,148 (1,116) | daily use |

These are the figures of this phase alone. The Hebrew navigation and the automatic role come on top (their own documents).

## Steps, each on top of the one before

| # | Step | Flash | Δ flash | RAM | Δ RAM |
|---|---|---|---|---|---|
| 0 | `m17link-fp3-full` | 764,152 | | 177,280 | |
| 1 | Hebrew only: one text table | 729,428 | −34,724 | 177,280 | 0 |
| 2 | Crash report sent over DMR | 727,440 | −1,988 | 176,968 | −312 |
| 3 | DMR data service: emergency alarm only | 717,908 | −9,532 | 172,376 | −4,592 |
| 4 | Signalling tones (`SIG_TONES`) | 712,028 | −5,880 | 171,624 | −752 |
| 5 | Broadcast FM | 708,304 | −3,724 | 171,576 | −48 |
| 6 | UI task stack +512 B (the heap grows with it, so the free heap stays) | 708,304 | 0 | 172,088 | +512 |
| | **= `m17link-engineering`** | | | | |
| 7 | Satellite page | 702,212 | −6,092 | 171,928 | −160 |
| 8 | Debug link memory writes | 701,060 | −1,152 | 171,920 | −8 |
| 9 | HD self-test | 698,360 | −2,700 | 171,832 | −88 |
| 10 | Audio Test; shared block 8,192 → 7,912 | 683,288 | −15,072 | 170,592 | −1,240 |
| | **= `m17link-dedicated`** | | **−80,864** | | **−6,688** |

Against the exploratory targets: flash 20–40 KB **exceeded** (79.0 KB). RAM 8–16 KB **not reached**: 6.5 KB net, 7.0 KB before the
512 B given to the UI stack. UI margin 636 → 1,148 B. No task has less free stack than in FP3 full.

## What stays

TX guard and inhibit, immediate stop, time-out timer, battery and band refusals, **the airband refusal** (airband reception stays because of
it: it costs 1.3 KB and is a second layer beside the band table), watchdog, crash record and screen, calibration, storage repairs, Fast CPS,
DMR emergency (sent and heard), read-only debug view, device diagnostics, link statistics, IMBE both ways, HD DATA, Codec 2, DTMF, CTCSS / DCS,
DMR voice, VFO, scan. `build_profiles.sh` stops the build when one of the protections is not linked, when a removed part is, or above 85 %.

With broadcast FM out, 65–108 MHz has no entry in the board's band table, and `tx_check` refuses it (`TXDENY_BAND`).

## What is lost, for the owner to weigh

| Removed | Seen by the user as |
|---|---|
| English | the menus are Hebrew only; names and acronyms without a Hebrew form stay as they are |
| Crash report over DMR | a crash is still recorded and shown, and read over the cable |
| DMR text, IP and presence buffers | the texts were already off in FP3 full. New: a DMR data packet sent to the radio is not acknowledged, and a position sent by DMR data does not reach the station list |
| Signalling tones, broadcast FM, satellite page | gone; each is one switch in `build_profiles.sh`, at the cost in the table |

## Emergency alarm

The DMR data service kept 64-burst and packet buffers for functions no M17Link profile has. With `CONFIG_DMR_DATA_ALARM_ONLY` the list
holds two bursts and data packets are not collected. `tests/fp31_firmware/native/dmr_alarm_trace.c` builds the firmware's own sources both ways and
compares every transmission, its time, and every event, over a busy channel, refused and failed starts, a cancel and a lost permission:
identical (HOST). On the air: **not verified**.

## Looked at and not done

| Idea | Finding |
|---|---|
| Link-time optimization | 644,180 B / 162,192 B, but **rejected by the build's own HI/LO check**: it moves multiply instructions into functions that interrupts do not protect. Not worked around |
| The 16×32 font | −15,440 B. It draws the channel name on the home screen, whose structure is to be kept |
| Smaller shared block | an HD DATA session needs 7,908 B (`docs/fp3/RESOURCE_STUDY.md` says 5.4 KB, from before FP3 full). A build assertion now holds it |
| Smaller RTOS heap | radio B showed 6,776 B free after start (owner-reported). 2–4 KB may be free, which would reach the 8 KB target, but it needs the least-free figure after an hour of real use. **Hardware first** |
| Smaller task stacks | the analysis is an upper bound through function pointers; reducing needs measured low-water marks. **Hardware first** |
| More buffers in the modem SRAM | ST-02 is open (`docs/field-preview-3/README.md`): nobody has measured who else writes there |
| Frame buffer (34,100 B), serial port (5,376 B), messenger (8,100 B) | in use in full; no duplicate found |

## Reproduce

```bash
firmware/scripts/build_profiles.sh m17link-dedicated m17link-engineering
```

A tree that carries the older overlays has to be reset first; the script says so.

## Rollback and the preflight rule

`m17link-fp3-full` built from the sources of `5ea1b0d` and from `a414c5fe` with the same time stamp is byte-identical. The way back is the
installed image itself, **not a new build**: since S8-74 the profile has 88 bytes more ([STREAM_END](STREAM_END.md)).

`clean_build.sh` runs RadioFoundry's preflight, which stops when features are missing. For the two FP3.1 profiles the missing set must be
**exactly** Lean's network services and FM broadcast (`tools/fp3/check_fp31_preflight.py`). Anything more or less stops the build. The
other images keep the old check.
