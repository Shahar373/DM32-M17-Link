<!-- SPDX-License-Identifier: MIT -->
# Endurance and reproducible builds for a named candidate

Owner: S7. HOST, SIMULATION, SYNTHETIC and BUILD VERIFIED only. No radio, no RF, no Telegram, no firmware image is uploaded.

`long.yml` and the weekly part of `sdr-modem-ci.yml` cannot start, because they are not on the default branch. Instead,
[`fp31-validation.yml`](../../.github/workflows/fp31-validation.yml) runs on a push to `validation/fp31-*` and on nothing else. No other workflow with a push trigger runs there.

**The suite `lease` is short in every plan.** It stops after 15 minutes, also in a two-hour run: 8 rounds at candidate 2. Two hours were run by `gateway` and `apps` only (S8-06).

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

Locally: `tools/fp31/composite.py make REQUEST.json DIR`, with `M17LINK_RF_TOOL` set to the pinned flasher. The workflow that did this in CI was never green in its two runs (S8-07) and is
removed: the owners' corrections were merged one by one, and every suite ran on the merged tree.

## Suites

| Suite | What | Fails on |
|---|---|---|
| `gateway` | vehicle gateway: the story of a long drive, and load with a SIGKILL halfway | lost or doubled messages, stale transmission after a restart, RSS above 40 MB/h, more than 20 open files or 8 threads gained |
| `gateway`, since candidate 3 | also `tools/fp31/location_run.py`: one gateway with old points through all 16 combinations of the location switches, killed every 12 phases | a coordinate in a view, a file, the event stream or the database where a switch forbids it; none where it is allowed; an old point changed or gone; a choice lost by a kill |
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
| `gateway` 160181817058 | **failure** | `fp31-gateway` 17864488105, `sha256:7a0ec250…3cae8` | vehicle half: 28 of 28 expectations in 7,201 s; **one of them, the heartbeats, was a false pass** (S4-20, below), so 27 are shown; three kills and restarts, nothing sent by itself. Load half: 7,203 s, healthy 1.02 s after the kill, 3.3 MB/h, no event gap, 108 transmissions in an hour (limit 120). **Failed:** its own kill check did not run (below) |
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

### Two hours, after the first candidate

Two complete runs, on rejected tries. Neither `gateway` run is a pass:

| Run | Source | Job, conclusion | Artifact |
|---|---|---|---|
| [51832001067](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51832001067), 18:54 UTC | `df859f2b`, a rejected try | `gateway` 160243366555 **failure** | `fp31-gateway` 17871637732, `sha256:2bf67ef5ac0c40d3da83e158eaa4e7de0e9f9bf14fccbda63b371c77d777f015` |
| same | same | `apps` 160243366656 success | `fp31-apps` 17872920148, `sha256:8a5aea16c78d479116da578e26aaf93f8cd3f03e428d5473f94f0820eb204b85` |
| [51836079532](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836079532), 19:29 UTC | `f3a4cf64`, a rejected try | `gateway` 160256204250 **failure** | `fp31-gateway` 17874325151, `sha256:8d2fc814f28994db0e82e6ec8d9f507166493dafa56e9f7bbd42595572a02443` |

`firmware` and `independent-builds` were skipped by plan (not asked for). In both `gateway` runs the load half passed: 200 texts waited at the kill, all held after it, **none sent by itself**; no harness error; no gap in 58,000 event numbers; so S4-18
and S4-19 are shown fixed. The vehicle half met 27 of 28 expectations. The one that failed:

**S4-20, the heartbeat to the Telegram admins: 0 seen.** Harness, and older than FP3.1's candidates. The gateway sends it every 60 minutes, and no session of the two-hour story lives that long, so none was due. Until the Telegram texts became
Hebrew, the check counted "Gateway restarted during an autonomous session: …", the notice of a restart, and passed for that. S7 found it in the database of an earlier local run: 4 counted, 2 restarts for 2 admins, no heartbeat.
**So no endurance run before `08b38923` has shown a heartbeat.** That it is sent after its interval and reaches the admins is shown by a unit test with a stepped clock only (`test_heartbeat_reaches_the_admins`).

30 minutes, all five suites and four firmware profiles, **all green**: [51831993756](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51831993756) on `df859f2b` and [51836072462](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836072462) on
**`f3a4cf64`**. On the latter: `gateway` 160257282244, `lease` 160257282198, `apps` 160257282168, `storage` 160257282226, `sdr` 160257282197, `independent-builds` 160270931165.

### The second candidate `08b38923`

`08b389239e9d8e097c8372f0bfbeaf17540edb17`, 2026-12-25, 22:52 UTC. New runs; every verdict was read in its artifact, not only in the job's colour. No check was left out.
The original artifacts are kept in [evidence/08b38923](evidence/README.md); GitHub deletes its copies on 2027-01-25.

| Run | Job, conclusion | Artifact | Measured |
|---|---|---|---|
| **2 h** [51859747816](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859747816) | `gateway` 160332241487 **success** | `fp31-gateway` 17882459094, `sha256:541ef5c43112c50837821cce6afb9dab9dca0cfec1dce2bcca046c3c3e1e6104` | vehicle half 7,201 s, 28 of 28: 102 heartbeats at an interval of 2 min, 9 sessions longer than it, none missing, none outside a session; two kills and one stop, nothing sent by itself. Load half 7,204 s: healthy 0.71 s after the kill, 200 waiting texts all held, 0 sent, 58,845 events without a gap, at most 108 transmissions in an hour (limit 120), +2.1 MB/h |
| same | `apps` 160332241442 **success** | `fp31-apps` 17882172461, `sha256:d23021a7b61bfda5877da3b3c5933760def63e9bd7a70d0df3904c619f22390e` | 120.01 min; gateway 0.3, map 0.3, home 0.1 MB/h; at most 3 more open files; no failed probe |
| **30 min** [51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487) | `gateway` 160332142681 success | `fp31-gateway` 17877494938, `sha256:b02a777fb2e1394815420b21ac8345b90d4c7a97fc97693463e6467c5e7be532` | 28 of 28, 44 heartbeats; 78 waiting at the kill, 0 sent |
| same | `apps` 160332142692 success | `fp31-apps` 17879051234, `sha256:60cb562f87559e382a442f934befff5ac6bd7de4d6ffc3f0b201bad3432b488b` | 0.5, 4.3 and 1.1 MB/h |
| same | `lease` 160332142776 success | `fp31-lease` 17878500823, `sha256:d47a9d6c9668520ccdb90686a2e58c08270dc79c579f83b9ca19fa699ac3a65f` | 8 rounds, none skipped |
| same | `sdr` 160332142713 success | `fp31-sdr` 17878005398, `sha256:6f1b111da20505840d3635db86d8b8a390d742c59bc5a4c427fc5f5292e32b20` | 1,800 s of signal; 839 of 839 texts, 154 of 154 voice, no false decode |
| same | `storage` 160332142734 success | `fp31-storage` 17877329162, `sha256:41906fab330702346175c98c7c7f42e4fc0bb7c04cb23b33442a90c818547b7a` | all campaigns |
| same | 8 firmware jobs and `independent-builds` 160334934912 success | `fp31-firmware-…`, reports only | below |

`firmware` and `independent-builds` were skipped by plan in the two-hour run: they are in the other one.

### The fourth candidate `83e6afc9`

`83e6afc93886c21ca086c97ae0d1b973089e3027`, 2026-12-28 and 29, the second freeze. New runs; every verdict was read in its artifact, whose digest was compared with GitHub's: 82 of 82 and 48 of 48 checks. The original artifacts: [evidence/83e6afc9](evidence/README.md).

| Run | Job, conclusion | Artifact | Measured |
|---|---|---|---|
| **2 h** [52402911549](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52402911549) | `gateway` 162095743596 success | `fp31-gateway` 18103140976, `sha256:5678e42fc89ecb44a39d414549f7ba43ed3f31f2f44f8da89adda02fea3c8840` | vehicle 7,201 s, 28 of 28, none unchecked: 102 heartbeats at an interval of 2 min, 9 sessions longer than it, none missing, none outside a session; two kills and one stop, nothing sent by itself; 156 transmissions, 3 failed because the test injects 3. Load 7,203 s: healthy 0.72 s after the kill, 200 waiting texts all held, 0 sent, 59,136 events without a gap, at most 108 transmissions in an hour (limit 120), +1.2 MB/h. **Locations** 7,203 s: 1,072 phases, all 16 combinations, 2,264 changes of a switch, 89 kills, 12,864 answers, **0 wrong**; the 10 old points unchanged |
| same | `apps` 162095743618 success | `fp31-apps` 18102786558, `sha256:278fe06c3bc7e47b12a04d0d0d31f80ff6191f2e92ee862f3b9ff873b94c88b9` | 120.01 min; gateway 0.3, map 0.0, home 0.3 MB/h; no more open files at the end; no failed probe |
| same | `sdr` 162095743691 success | `fp31-sdr` 18096290915, `sha256:77588fa89614339f416097bf7d15c47a2dac01b04b9bdc104932a99805cb0236` | 7,200 s of **signal**, not in real time; 3,411 of 3,411 texts, 593 of 593 voice, no false decode, no damaged text accepted |
| **30 min** [52393921865](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393921865) | `gateway` 162065642846 success | `fp31-gateway` 18094426559, `sha256:ee4f2c43ac14e39be13b8d3b42855b2b2fc79cb13ae884fe2bc83510cfcc8107` | vehicle 1,801 s, 28 of 28: 44 heartbeats, none missing; two kills and one stop, nothing sent by itself. Load 1,803 s: healthy 0.82 s after the kill, 78 waiting texts all held, 0 sent, 15,612 events without a gap, +3.5 MB/h. **Locations** 1,801 s: 272 phases, all 16 combinations, 22 kills, 3,264 answers, **0 wrong** |
| same | `apps` 162065642799 success | `fp31-apps` 18093816883, `sha256:a769a9326ed04939f66591976009051979788c8e5657e08e158f1c2d28cbc3ad` | 30.01 min; gateway 0.4, map 4.4, home 1.1 MB/h; at most 3 more open files; no failed probe |
| same | `lease` 162065642757 success | `fp31-lease` 18091378705, `sha256:401d43b5f9d674f69b675e93c1ccbcd3f8c8ec700c53d4e1718c114cc1b8cdf1` | 6 rounds, none skipped |
| same | `sdr` 162065642786 success | `fp31-sdr` 18090224035, `sha256:9693ec76a06d5414f4ecd38caa66bd792ae5e4d477e146f519c663349a184d8d` | 1,800 s of signal; 839 of 839 texts, 154 of 154 voice, no false decode, no damaged text accepted |
| same | `storage` 162065642806 success | `fp31-storage` 18092860362, `sha256:87d4b3fa49ff57c8821f1ab704daa2dc275a6c9cdcc14a69fa18ee3d22ed3c50` | all campaigns, seeds 18 and 28, and the tests under ASan |
| same | 8 firmware jobs and `independent-builds` 162078265224 success | `fp31-firmware-…`, reports only | below |

`firmware` and `independent-builds` were skipped by plan in the two-hour run: they are in the other one. The two-hour run was started while one CI job, `sdr-modem`, still had to be repeated ([CANDIDATE_4](CANDIDATE_4.md#runs-of-the-frozen-source)); it does not depend on it.

### The third candidate `bc210b37`

`bc210b37b2465fcbeb29774a0993a89e472ce5f1`, 2026-12-28, the sixth freeze. New runs; every verdict was read in its artifact, whose digest was compared with GitHub's. The original artifacts: [evidence/bc210b37](evidence/README.md).

| Run | Job, conclusion | Artifact | Measured |
|---|---|---|---|
| **2 h** [52211576340](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52211576340) | `gateway` 161456566985 success | `fp31-gateway` 18022831084, `sha256:6cc8f1f41dfe87eda7efa0d8bfe3f4bb763ca1983972c82b55d3f90b4aa24899` | vehicle 7,201 s, 28 of 28, none unchecked: 102 heartbeats at an interval of 2 min, 9 sessions longer than it, none missing, none outside a session; two kills and one stop, nothing sent by itself; 156 transmissions, 3 failed because the test injects 3. Load 7,204 s: healthy 0.71 s after the kill, 200 waiting texts all held, 0 sent, 59,274 events without a gap, at most 108 transmissions in an hour (limit 120), +2.1 MB/h. **Locations** 7,202 s: 1,072 phases, all 16 combinations, 2,264 changes of a switch, 89 kills, 12,864 answers, **0 wrong**; 6,888 points stored; the 10 old points unchanged |
| same | `apps` 161456566987 success | `fp31-apps` 18021183817, `sha256:d170174e1ca614f1a96992b0741b2b831976baa06e89e9e6d13a17d667605180` | 120.01 min; gateway 0.3, map 0.0, home 0.1 MB/h; at most 3 more open files; no failed probe |
| same | `sdr` 161456566931 success | `fp31-sdr` 18016138601, `sha256:fc2295e5d7dcde405f70fd6862dcb842ea53119da2d717ef2e8964fa4240d1ef` | 7,200 s of **signal**, not in real time; 3,411 of 3,411 texts, 593 of 593 voice, no false decode, no damaged text accepted |
| **30 min** [52205670357](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205670357) | `gateway` 161438204380 success | `fp31-gateway` 18015534638, `sha256:20ccb74e309053f9d606810073d545a051db0938c50a8965586ab13fb2ab659e` | vehicle 1,801 s, 28 of 28: 44 heartbeats, none missing; two kills and one stop, nothing sent by itself. Load 1,803 s: healthy 0.81 s after the kill, 78 waiting texts all held, 0 sent, 15,614 events without a gap, +3.5 MB/h. **Locations** 1,804 s: 272 phases, all 16 combinations, 561 changes of a switch, 22 kills, 3,264 answers, **0 wrong** |
| same | `apps` 161438204419 success | `fp31-apps` 18015369849, `sha256:8b8f2e9beb24d86ebbfc7482631eb8a8939d592d543b2662f0cc2fed16663489` | 30.01 min; gateway 0.4, map 4.6, home 0.8 MB/h; at most 3 more open files; no failed probe |
| same | `lease` 161438204412 success | `fp31-lease` 18015746125, `sha256:248a16d7d1d5230f0fb456fb09595c3067ca7750803578cdb5f28516f98e3569` | 6 rounds, none skipped |
| same | `sdr` 161438204354 success | `fp31-sdr` 18014262706, `sha256:963102d38d6ffa9b0a29bd13ed6edda176e83e0b84ce1f87e7f6f98a362b7805` | 1,800 s of signal; 839 of 839 texts, 154 of 154 voice, no false decode, no damaged text accepted |
| same | `storage` 161438204374 success | `fp31-storage` 18013909503, `sha256:2c4b187895dc4a1312c7e351ac9bf1a4b647397598928aaabbdaacb83c9b423e` | all campaigns, seeds 18 and 25, and the tests under ASan |
| same | 8 firmware jobs and `independent-builds` 161443527447 success | `fp31-firmware-…`, reports only | below |

`firmware` and `independent-builds` were skipped by plan in the two-hour run: they are in the other one.

### Candidate 3 before the review, `66282144`

`66282144106323de48a1e575117f48908619d67c`, 2026-12-27. New runs; every verdict was read in its artifact. The original artifacts: [evidence/66282144](evidence/README.md).

| Run | Job, conclusion | Artifact | Measured |
|---|---|---|---|
| **2 h** [52167652358](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52167652358) | `gateway` 161315150643 success | `fp31-gateway` 18004323514, `sha256:d7e36919223c209b0831e46c1a0c9f22744f1e248e9d47a9562c40c9dbd4cac9` | vehicle 7,202 s, 28 of 28, none unchecked: 102 heartbeats at an interval of 2 min, 9 sessions longer than it, none missing, none outside a session; two kills and one stop, nothing sent by itself; 156 transmissions, 3 failed because the test injects 3 (as in candidate 2's run). Load 7,203 s: healthy 0.82 s after the kill, 200 waiting texts all held, 0 sent, 59,073 events without a gap, at most 108 transmissions in an hour (limit 120), +0.9 MB/h. **Locations** 7,204 s: 1,067 phases, all 16 combinations, 2,252 changes of a switch, 88 kills, 12,804 answers, **0 wrong**; the 10 old points unchanged |
| same | `apps` 161315150638 success | `fp31-apps` 18003653246, `sha256:1dce1e502183227afadd1fc4e30df22623146031f62b8064649466ee0f84a632` | 120.01 min; gateway 0.3, map 0.0, home 0.2 MB/h; at most 3 more open files; no failed probe |
| same | `sdr` 161315150705 success | `fp31-sdr` 18000255152, `sha256:5fb22975e863198ff1d2dd73038132cb29d6136a6b587be19e65ae7861d13a6d` | 7,200 s of **signal**, decoded in 759 s, not in real time; 3,411 of 3,411 texts, 593 of 593 voice, no false decode, no damaged text accepted |
| **30 min** [52162511192](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162511192) | `gateway` 161299875318 success | `fp31-gateway` 17998547194, `sha256:eacc4c9eee3be3c480ca2fbd3b2407107949b6ecf21abaea8a44bc6deaeff13b` | vehicle 1,801 s, 28 of 28: 44 heartbeats at an interval of 1 min, 8 sessions longer than it, none missing, none outside a session; two kills and one stop, nothing sent by itself. Load 1,804 s: healthy 0.81 s after the kill, 78 waiting texts all held, 0 sent, 15,716 events without a gap, at most 108 transmissions in an hour (limit 120), +3.5 MB/h. **Locations** 1,804 s: 272 phases, all 16 combinations, 561 changes of a switch, 22 kills, 3,264 answers, **0 wrong**; 1,759 points stored while allowed, 136 kept back while not; the 10 old points unchanged |
| same | `apps` 161299875379 success | `fp31-apps` 17998836843, `sha256:bb18e1a6477c055bcbabf60a70eeb03fabdbeccacedd9de81d06858ac39172c2` | 30.01 min; gateway 0.4, map 4.2, home 0.9 MB/h; at most 3 more open files; no failed probe |
| same | `lease` 161299875406 success | `fp31-lease` 17998715554, `sha256:14332738ecaf488083a5e7f815cbc19d4633ae176717709ca0aaf5ecad48a2a2` | 6 rounds, none skipped |
| same | `sdr` 161299875476 success | `fp31-sdr` 17996719382, `sha256:33deab7020ca73934bff70b4c7d30d8b069b3d4d998745e173da7ae3ee86cbf1` | 1,800 s of signal; 839 of 839 texts, 154 of 154 voice, no false decode, no damaged text accepted |
| same | `storage` 161299875538 success | `fp31-storage` 17997188068, `sha256:f5a7b2e5c8aaaa39cf701f7d4135273e53211ebf118af3353c2406745e0e84fa` | all campaigns, seeds 18 and 23, and the tests under ASan |
| same | 8 firmware jobs and `independent-builds` 161305114646 success | `fp31-firmware-…`, reports only | below |

30-minute runs of the same day on earlier freezes are **not** this candidate's: `d2cd2c28` ([52146485162](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52146485162)) **failed** in `storage` (S7-7), its other suites passed; `7bc02edc` ([52150795469](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52150795469)), `ff78f93d` ([52151762849](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52151762849))
and `8ca22736` ([52157554923](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52157554923)) passed whole. The product files of the last three are those of the candidate.

## Firmware builds

BUILD VERIFIED. Each line: two CI runners, two fresh trees on each, so four equal images. Nothing was flashed and no image left the runner.

| Source | Profile | Bytes | SHA-256 | Run |
|---|---|---|---|---|
| `5ea1b0df`, installed | `m17link-fp3-full` | 764,152 | `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`, **equal to the recorded installed image** | [51682509151](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51682509151) |
| **candidate `4f96ed84`** | `m17link-fp3-full` | 764,152 | `bcaa3297d708da344687f635c8017142a08282dd1a7bd8963e3b35f9aafac4c1`, equal to S7's own two builds | [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| **candidate `4f96ed84`** | `m17link-dedicated` | 688,756 | `9fd097ec53233dbd3ad5599597e2f7c7162408e5acdaf9653a30733c5dda2daa`, equal to S7's own two builds | [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| **candidate `4f96ed84`** | `m17link-engineering` | 713,796 | `a40c70589982f2a85753407ba23916f9d9660a6cfa64c13edf9897123262d075`, equal to S7's own two builds | [51793380200](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51793380200) |
| **candidate 4 `83e6afc9`** | `m17link-fp3-full` | 764,240 | `612b76f27b3d307e0c0e3950698e150b2ce665079c62b28f4b1eacdfa7ce11cf`, equal to S7's own two builds and to Session 8's | [52393921865](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393921865) |
| **candidate 4 `83e6afc9`** | `m17link-dedicated` | 689,124 | `210b4403eeaf18e6514046808ddf3e8acd092a4f3704e7c7093a8c6adfc9e0fe`, equal to S7's own two builds and to Session 8's | [52393921865](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393921865) |
| **candidate 4 `83e6afc9`** | `m17link-engineering` | 714,160 | `94be9319e5532a4fb8fbaf59fac1957b36eb023aeea3e217d8b1ac54268041b2`, equal to S7's own two builds and to Session 8's | [52393921865](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393921865) |
| **candidate 4 `83e6afc9`** | `m17link-fp3-base` | 710,828 | `6f9357a06268cdd244db37ecf6f6394e9643d5529e4fcbc246d0033e286d3d37`, equal to S7's own two builds and to Session 8's | [52393921865](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393921865) |
| **candidate 3 `bc210b37`** | `m17link-fp3-full` | 764,152 | `398d376096c71bad08fa127fb6df3d52d19c026500582e1163283bdba66a6404`, equal to S7's own two builds | [52205670357](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205670357) |
| **candidate 3 `bc210b37`** | `m17link-dedicated` | 689,036 | `24274f23459ea25f6639780d9f1ef156e0e757c4468dfec7ef5935c9d6a60a3b`, equal to S7's own two builds | [52205670357](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205670357) |
| **candidate 3 `bc210b37`** | `m17link-engineering` | 714,072 | `7d69a4fb47d4dd01c232825d9f27431c47cdbda1363d5d408a267ade3d3c4064`, equal to S7's own two builds | [52205670357](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205670357) |
| **candidate 3 `bc210b37`** | `m17link-fp3-base` | 710,828 | `71f031eab8c41c2caf628b2202dfe16bc407de6f80d538d1fb5dd8f3acdea81b`, equal to S7's own two builds | [52205670357](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205670357) |
| `66282144`, before the review | `m17link-fp3-full` | 764,152 | `3fcdfd5453da406bd2b0539162fcedc387c197d981772bf14354b44bcdcd5eee`, equal to S7's own two builds | [52162511192](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162511192) |
| `66282144`, before the review | `m17link-dedicated` | 689,036 | `ae20002982203d6f067cbdced4254c83acd8bfaa5c0a1c144133d059b83065e8`, equal to S7's own two builds | [52162511192](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162511192) |
| `66282144`, before the review | `m17link-engineering` | 714,072 | `77b17341f725449195b378f4458d2833827bcc4f64c30d7bb600715b878e1acf`, equal to S7's own two builds | [52162511192](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162511192) |
| `66282144`, before the review | `m17link-fp3-base` | 710,828 | `4b14b8a26ba4d5679b5889c01d94d00af7771bf85089861c8c2ff002cd73b7df`, equal to S7's own two builds | [52162511192](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162511192) |
| **candidate 2 `08b38923`** | `m17link-fp3-full` | 764,152 | `2fd1f116dd0fb9130ee0465a056937162d4ddfeb21905e4eff33dfdbb45b2bce`, equal to S7's own two builds | [51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487) |
| **candidate 2 `08b38923`** | `m17link-dedicated` | 688,940 | `455085ed453713be2c25518b231dfce5a17a30d5ccdc12f84ba404999ea5a2d5`, equal to S7's own two builds | [51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487) |
| **candidate 2 `08b38923`** | `m17link-engineering` | 713,976 | `1e2df7acd818107e48b5e8a32ebdccabcc025a38bd754b2580193af257b1e8de`, equal to S7's own two builds | [51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487) |
| **candidate 2 `08b38923`** | `m17link-fp3-base` | 710,828 | `0601f3c01b9f9fed998b8983dc4fc2da52a55185d4c0369cba114687c44c10b4`, equal to S7's own two builds | [51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487) |
| `f3a4cf64` | `m17link-fp3-full` | 764,152 | `6268fa69d61cbcdafacd64abc7a93e30ae38faff2ef825c7de3dd02556b147c7`, equal to S7's own two builds | [51836072462](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836072462) |
| `f3a4cf64` | `m17link-dedicated` | 688,940 | `cded3bcf59dfbb03d7dc231ec9a0c9c55482d9c2a69c26f3a5f97fa2d2d8a984`, equal to S7's own two builds | [51836072462](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836072462) |
| `f3a4cf64` | `m17link-engineering` | 713,976 | `b3b5e6cd4fa85e3cee71a73bde69a99c90aeee59d37416ddf9f391644891bfe4`, equal to S7's own two builds | [51836072462](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836072462) |
| `f3a4cf64` | `m17link-fp3-base` | 710,828 | `0c9c1fc37583cc71ee4e1681b201ab122a228aa6ce87d6a447f061cd25bd364b`, equal to S7's own two builds | [51836072462](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51836072462) |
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
