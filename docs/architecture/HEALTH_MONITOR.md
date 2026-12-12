# Radio Health Monitor

One place for the figures that tell whether the radio is coping: on the radio (*Tools > M17 host link > Radio health*),
over the Debug Link and the radio's HTTP server (the `m17link` view), and on the PC (`m17link.health`, Studio's
*Radio health* tab). **A value the radio does not measure is shown as unavailable ("-" on the radio, `null` in JSONL,
empty in CSV), never as 0.**

## 1. Values (`health.*`, from `m17link_apps/m17l_rf_glue.c`)

| Key | Meaning | Source on the radio |
|---|---|---|
| `firmware` | RadioFoundry git id of the build | build |
| `uptime_s` | seconds since boot | `hal_millis` |
| `battery_v` | battery voltage | radio view (unavailable if 0) |
| `mode`, `state` | channel mode; idle / rx / tx / tx_denied | radio view |
| `rssi_dbm` | receiver RSSI | radio view (unavailable if unknown) |
| `hostlink`, `host_session`, `rx_packets`, `ring_drops` | host link personality and counters | M17Link host status |
| `codec_dec/enc_us_avg/peak` | Codec 2 1600 time per 20 ms half | `m17VoiceGet1600Counts` (`hal_micros`) |
| `deadline_misses` | halves that took 20 ms or more | same |
| `audio_underruns`, `audio_overruns` | voice queue under/overruns (RX + TX), drops | `m17VoiceGetCounts` |
| `stack_min_free` | least free stack of any task | `task_stack_snapshot` (when built with task stacks) |
| `heap_min_free` | least free heap ever | `task_stack_heap` |
| `watchdog_max_gap_ms` | longest gap between watchdog feeds | `watchdog_state()` (when built with the watchdog) |
| `tx_elapsed_ms`, `tot_s`, `tot_warning` | current TX time, the TX timeout, its warning | radio view |
| `host_tx_armed`, `remote_tx` | host TX armed; the local Remote TX permission | M17Link TX guard |

Plus the applications' counters (`apps.*`), the link tester (`lt.*`) and the band scope (`scope.*`).

The values are read from the UI task's copy of the radio view; when the Debug Link asks from the host task the
snapshot can be one UI tick old. Nothing here can change a setting.

## 2. On the PC

```bash
python -m m17link.health --radio http://12.0.0.1 --interval 5 --csv health.csv --jsonl health.jsonl
```

Read only (`GET /api/view?section=m17link`, no proxy). Each sample is a row: time, source, every key. `--sim` gives
labelled SIMULATION values for trying the tools; `--replay` and `--report` build link-test reports offline
([LINK_TESTER.md](LINK_TESTER.md)). Studio's *Radio health* tab shows the same table, marks simulation, and logs CSV
or JSONL.

## 3. What has been verified

Host only: the firmware formatting compiles in both RX+TX images; uiSim shows the screen with simulated values
(`docs/ui-ux/firmware/m17a_health.png`, which marks the unmeasured ones); `tests/sdk/test_health.py` covers parsing,
unavailable handling, logging and reports. **No value has been read from a radio yet.** The codec timing in particular
is the on-radio C1a benchmark's job (operator plan), not something derived from ARM proxy counts.
