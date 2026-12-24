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

## Suites

| Suite | What | Fails on |
|---|---|---|
| `gateway` | vehicle gateway in accelerated operation, and Phase 10 with faults | lost or doubled messages, stale transmission after a restart, RSS above 40 MB/h, more than 20 open files or 8 threads gained |
| `lease` | hand-over, restart and recovery in rounds | any failure or skip |
| `apps` | Station Map, Home Station, messenger | the same limits; heap above 20 KB a round |
| `storage` | campaigns of `long.yml` | any failure |
| `sdr` | 30-minute synthetic receive | lost text or voice, a false decode, memory growth |
| `firmware` | two clean builds on two runners, compared byte by byte; `expect` adds a known SHA-256 | any difference; a missing profile |

A verdict of "not checked" is not a pass. The images are deleted in the job; hashes and sizes stay.

## Time and cost

The repository is public, so standard runners are free of charge. The price is **queue time**, which the six sessions share.

| Run | Job minutes | By the clock, runners free |
|---|---|---|
| 30 minutes, everything, 3 profiles × 2 builds | about 138 (estimate) | about 34 min |
| 2 hours, `gateway` and `apps` | about 250 (estimate) | about 2 h 5 min |
| 12 hours, `gateway` alone | about 725 | **not possible in one job**: GitHub stops a job after 6 hours. Run it locally |

Longer than 30 minutes is started only after the coordinator agrees. Each of the two is one request with other minutes.
