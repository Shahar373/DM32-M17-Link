<!-- SPDX-License-Identifier: MIT -->
# Endurance and reproducible builds for a named candidate

Owner: S7. HOST, SIMULATION, SYNTHETIC and BUILD VERIFIED only. No radio, no RF, no Telegram, no firmware image is uploaded.

`long.yml` and the weekly part of `sdr-modem-ci.yml` cannot start, because they are not on the default branch. Instead,
[`fp31-validation.yml`](../../.github/workflows/fp31-validation.yml) runs on a push to `validation/fp31-*` and on nothing else. No other workflow with a push trigger runs there.

## Run it

Commit the harness first. The request names one full commit and prints the push command:

```bash
tools/fp31/request_validation.sh FULL_SHA gateway,lease,apps,storage,sdr 30
```

```bash
tools/fp31/request_validation.sh FULL_SHA firmware 30 m17link-fp3-full,m17link-dedicated,m17link-engineering
```

The same without GitHub, in a checkout of the candidate:

```bash
python tools/fp31/validate.py verify --candidate FULL_SHA
```

```bash
python tools/fp31/validate.py run lease --out results
```

`validate.py --help` lists the rest. The branch is temporary: it is never merged. The coordinator may delete it when its results are recorded.

**The candidate is checked twice:** it must be on an FP3.1 branch, and in every job the checked-out commit must be the named one with a clean tree.

## Unmerged commits together

`tools/fp31/composite.py request BASE SHA [SHA…]` prints the push command for a branch `validation/composite-*`. There, [`fp31-composite.yml`](../../.github/workflows/fp31-composite.yml)
merges the named commits in the runner and runs the S1/S4 scenarios, S1's own suite and the port ownership tests. The merge is thrown away. Locally: `composite.py make`, with
`M17LINK_RF_TOOL` set to the pinned flasher.

## Suites

| Suite | What | Fails on |
|---|---|---|
| `gateway` | vehicle gateway: the story of a long drive, and load with a SIGKILL halfway | lost or doubled messages, stale transmission after a restart, RSS above 40 MB/h, more than 20 open files or 8 threads gained |
| `lease` | hand-over, restart and recovery in rounds | any failure or skip |
| `apps` | Station Map, Home Station, messenger | the same limits; heap above 20 KB a round |
| `storage` | campaigns of `long.yml` | any failure |
| `sdr` | 30-minute synthetic receive | lost text or voice, a false decode, memory growth |
| `firmware` | two clean builds on two runners, compared byte by byte; `expect` adds a known SHA-256 | any difference; a missing profile |

A verdict of "not checked" is not a pass. The images are deleted in the job; hashes and sizes stay.

The gateway ends with -15 after SIGTERM: uvicorn shuts down and then raises the signal again. That counts as a clean end; -9 (it hung) and any other number do not.

## Calibration

`60333a17`, 30 minutes each, all three at once on a development machine with 4 cores. **SIMULATION; not Raspberry Pi numbers.**

| Run | Result | Measured |
|---|---|---|
| vehicle gateway, the story of a long drive | pass | 27 expectations pass; one (heartbeat to Telegram, mocked) needs two hours and was not checked |
| vehicle gateway under load, killed halfway | pass | killed and healthy after 0.6 s; **nothing sent by itself afterwards**; at most 108 transmissions in an hour (limit 120); 3.5 MB/h |
| gateway, map, home station | pass | 0.2, 4.7 and 0.8 MB/h; at most 3 more open files and 1 more thread; no failed request |
| storage, short form | pass | all campaigns |
| lease, 3 rounds | pass | 16 tests, none skipped |
| SDR, 30 minutes of signal | pass | 839 of 839 texts, 154 of 154 voice, no false decode |

The same three suites in CI, `60333a17`, 30 minutes, run [51683802685](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51683802685), GitHub runners:

| Suite | Result | Measured |
|---|---|---|
| gateway | the job is **red**; judged again with today's harness: pass | see below the table; 1,803 s, killed and healthy after 0.72 s, nothing sent by itself, no gap in the events, 5.3 MB/h |
| apps | pass | gateway 332, map 4,484, home 855 KB/h; no failed request |
| lease | pass | 42 rounds, none skipped |
| storage | pass | all campaigns, also with the address sanitizer |
| SDR | pass | 839 of 839 texts, 154 of 154 voice, no false decode |

The red job failed one check alone, "clean end", because that branch had the older harness, which took -15 for an error (above). Its raw results were judged again with the current
`validate.py`; it was not run again.

**The clean run.** `1c8de324348cfca8ef98d4425190a84a61651487`, 30 minutes, today's harness, run
[51773064329](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51773064329), 2026-12-25: **all five suites green**. It replaces the judgement of the red job above.
SIMULATION, GitHub runners; not Raspberry Pi numbers. The candidate has none of the later merges, so it says nothing about them.

| Suite | Result | Measured |
|---|---|---|
| gateway | pass | 1,803 s; killed and healthy after 0.72 s; nothing sent by itself afterwards; at most 108 transmissions in an hour (limit 120); no gap in the events; 3.5 MB/h. 27 of 28 expectations; the heartbeat to Telegram (mock) needs two hours and is **not checked** |
| apps | pass | gateway 0.3, map 4.2, home 0.8 MB/h; at most 3 more open files and 1 more thread; no failed request |
| lease | pass | 18 rounds, none skipped |
| storage | pass | all campaigns, also with the address sanitizer |
| SDR | pass | 839 of 839 texts, 154 of 154 voice, no false decode |

**The candidate `4f96ed84003a51c745efa3fafa8491527d93a10c`**, 30 minutes, 2026-12-25, a new and clean run in S7's container (4 cores, all suites at once). SIMULATION; not Raspberry Pi numbers.

| Suite | Result | Measured |
|---|---|---|
| gateway | pass | 1,803 s; killed and healthy after 0.83 s; nothing sent by itself afterwards; at most 108 transmissions in an hour (limit 120); no gap in the events; 7.1 MB/h. 27 of 28 expectations; the heartbeat needs two hours and is **not checked** here |
| apps | pass | gateway 0.2, map 4.2, home 0.7 MB/h; at most 3 more open files and 1 more thread; no failed probe |
| lease | pass | 3 rounds, none skipped. The first start was stopped after a round: the harness did not know `updater/` and one test was skipped. It was run again with the harness corrected |
| storage | pass | all campaigns, also with the address sanitizer |
| SDR | pass | 839 of 839 texts, 154 of 154 voice, no false decode |

The same in CI, 30 minutes, run [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200): **all five suites and the firmware builds green**. Two earlier CI runs of the day
([51787729104](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51787729104), [51790232312](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51790232312)) are red in `lease` alone, for the harness error in the table.

### Two hours, candidate `4f96ed84003a51c745efa3fafa8491527d93a10c`

Approved by the coordinator, 2026-12-25. SIMULATION and SYNTHETIC; not Raspberry Pi numbers. **Three suites passed; `gateway` did not**, in both runs, for one reason. It is not a pass, and it is not read as one.

**Complete run 1: CI** [51812876332](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51812876332), 16:14 to 18:16 UTC. Harness: branch commit `4123f92b`. The jobs `firmware` and `independent-builds` were skipped by plan: the builds of this
source had passed in [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200). `storage` was not asked for (it has no length; it passed there too).

| Job | Conclusion | Artifact | Measured |
|---|---|---|---|
| `gateway` 160181817058 | **failure** | `fp31-gateway` 17864488105, `sha256:7a0ec250…3cae8` | vehicle half: 28 of 28 expectations in 7,201 s, now with the heartbeats; three kills and restarts, nothing sent by itself. Load half: 7,203 s, healthy 1.02 s after the kill, 3.3 MB/h, no event gap, 108 transmissions in an hour (limit 120). **Failed:** its own kill check did not run (below) |
| `lease` 160181817091 | success | `fp31-lease` 17860122232, `sha256:9cb44575…4c69` | 8 rounds, none skipped |
| `apps` 160181817118 | success | `fp31-apps` 17864214338, `sha256:720c4844…9337` | 120.01 min; gateway 0.3, map 0.0, home 0.0 MB/h; at most 3 more open files; no failed request |
| `sdr` 160181817151 | success | `fp31-sdr` 17858774812, `sha256:c99c97cf…4158` | 7,200 s of signal; 3,411 of 3,411 texts, 593 of 593 voice, no false decode |

GitHub keeps the artifacts until 2027-01-24.

**Complete run 2: S7's container**, 16:14 to 18:14 UTC, `gateway` and `apps` only. `apps` **pass** (0.3, 0.5 and 0.2 MB/h). `gateway` **not passed**: the same kill check, and one jump in the event numbers.

**Interrupted run: S7's container**, from 14:07 UTC. S7's own two-hour limit for a background job ended `gateway` and `apps` just before their reports: **no result**, neither pass nor failure.
`sdr` and `lease` had finished and passed.

| What was red | Cause | Class |
|---|---|---|
| "no error in the harness", and "nothing sent by itself after the kill" not checked | the harness sends 12 texts a minute, and the budget lets 108 out in an hour. After 60 minutes, when it kills the gateway, the queue has its 200 texts and the gateway refuses five more (429, as it should). The watched set was empty, so the check had nothing to look at. At 30 minutes the queue is not full and the check runs | harness, S4-19 |
| one jump in 58,540 event numbers, run 2 only | an event published from another thread gets its number before it is delivered, and another can overtake it. S7 showed that order on purpose; which event it was here was not recorded, so this is the likely cause, not a proven one. A page that loses its line at that moment would miss one event | product, minor, old: S4-18 |

## Firmware builds

BUILD VERIFIED. Each line: two CI runners, two fresh trees on each, so four equal images. Nothing was flashed and no image left the runner.

| Source | Profile | Bytes | SHA-256 | Run |
|---|---|---|---|---|
| `5ea1b0df`, installed | `m17link-fp3-full` | 764,152 | `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`, **equal to the recorded installed image** | [51682509151](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51682509151) |
| **candidate `4f96ed84`** | `m17link-fp3-full` | 764,152 | `bcaa3297d708da344687f635c8017142a08282dd1a7bd8963e3b35f9aafac4c1`, equal to S7's own two builds | [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| **candidate `4f96ed84`** | `m17link-dedicated` | 688,756 | `9fd097ec53233dbd3ad5599597e2f7c7162408e5acdaf9653a30733c5dda2daa`, equal to S7's own two builds | [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| **candidate `4f96ed84`** | `m17link-engineering` | 713,796 | `a40c70589982f2a85753407ba23916f9d9660a6cfa64c13edf9897123262d075`, equal to S7's own two builds | [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| S3 `e700aa73` | `m17link-fp3-full` | 764,152 | `625cb36bf18f70cc8143ccabd5c66f25b0764f489a9440a290e87e8497050bee` | [51682516740](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51682516740) |
| S3 `e700aa73` | `m17link-dedicated` | 688,536 | `909e1558d873f626d4809261a760dd5439aa01c23ac05c0630dcece09d26ee78` | same |
| S3 `e700aa73` | `m17link-engineering` | 713,576 | `a6a6896a800c93ba4f6c501a9216a35abcb8fd47dd4d8c29a114c7a3f45c41fb` | same |

That a build is reproducible says nothing about how it behaves on a radio.

## Time and cost

The repository is public, so standard runners are free of charge. The price is **queue time**, which the six sessions share.

| Run | Job minutes | By the clock, runners free |
|---|---|---|
| 30 minutes, everything, 3 profiles × 2 builds | about 138 (estimate; the firmware jobs took 2 to 3.5 min each) | about 34 min |
| 2 hours, `gateway` and `apps` | about 250 (estimate) | about 2 h 5 min |
| 12 hours, `gateway` alone | about 725 | **not possible in one job**: GitHub stops a job after 6 hours. Run it locally |

Longer than 30 minutes is started only after the coordinator agrees. Each of the two is one request with other minutes.
