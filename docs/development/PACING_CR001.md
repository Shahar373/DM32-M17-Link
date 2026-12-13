# CR-001: host stream pacing (implemented)

Status: **IMPLEMENTED, SIMULATION_VERIFIED.** Not hardware verified (Shahar H-3).
Code: `host/sdk/python/m17link/pacing.py` (`StreamPacer`), used by `M17StreamBearer` (and so `DataOnly`, Studio) and
`KissClient.send_stream`. Tests: `tests/sdk/test_pacing_cr001.py`. Sweep: `tools/benchmark/pacing_sweep.py`.

## 1. Problem (before)

`M17StreamBearer._transmit` wrote a frame and then `time.sleep(0.040)`. Every sleep overshoots (scheduler
granularity, load, the write itself) and the overshoot accumulates. The firmware's ring is 8 frames, the modem pulls
one frame per 40 ms; once the host is behind by the ring's depth, the radio airs **zero frames** (`hs_underruns`,
not reported over KISS) and the receiver's CRC rejects the datagram. 1 ms of overshoot per sleep = 240 ms over a
3836 B datagram. Nothing on the host side noticed.

## 2. Fix (after)

- Absolute deadlines on `time.monotonic()`: frame *i* is due at `t0 + max(0, i − lead) × 40 ms`. Lateness of one
  frame does not move the next deadline.
- Bounded lead: `lead` frames go out right after the LSF (default **3**). Valid range 0–5; ≥ 6 is rejected, because it
  fills the ring before the modem starts and the host then has to be silent longer than the firmware's watchdog.
- Bounded catch-up: after a stall, due frames are written back-to-back but never beyond an estimated ring depth of
  `ring − 1`; a stall longer than the buffer re-bases the schedule instead of bursting (`stalls_beyond_buffer`).
- Sleep in ≤ 10 ms slices so cancellation is checked often.
- Metrics per transfer (`Transfer.info["pacing"]`, `KissClient.last_pacing`, Studio's export log): write timestamps,
  lateness, final drift, estimated ring depth min/max, largest catch-up, estimated air end.

## 3. The firmware's 80 ms watchdog bounds what any pacer can do

`m17_tnc.c` stops a stream after `M17_TNC_UNDERRUN_MS` (80 ms) without a host frame (`underruns`, KISS-visible).
So a host stall longer than ~80 ms minus the time since the last write kills the burst whatever the lead. A lead
protects against *accumulated* lateness and jitter; with lead ≥ 2 a long stall ends in a visible watchdog stop rather
than silent zero-fill. Mitigation for long stalls is on the host side (priority of the pacing thread, no GC-heavy work
during a burst); it cannot be solved by buffering on the host.

## 4. Before/after (PROTOCOL SIMULATION, deterministic)

Model: `m17link.peer_sim` (ring 8, start at 2, preamble + LSF lead-in 2 slots, 80 ms watchdog, zero-fill). Host
scheduler model per `sleep()` call: requested time rounded up to the timer granularity, plus fixed overshoot, plus
uniform jitter, plus one-off stalls. The pacer code is the SDK's own, on a manual clock. Reproduce:

```bash
PYTHONPATH=host/sdk/python python3 tools/benchmark/pacing_sweep.py --seeds 10 --out sweep.md
```

### All scenarios, sizes 100/1000/3836 B, seeds 1–10

| Pacer | Delivered | Zero-filled frames (silent) | Watchdog stops (visible) | Dropped (overflow) | Max ring depth |
|---|---|---|---|---|---|
| relative (before) | 119/300 | 3505 | 60 | 0 | 4 |
| absolute lead 0 | 256/300 | 0 | 44 | 0 | 4 |
| absolute lead 1 | 271/300 | 0 | 29 | 0 | 4 |
| absolute lead 2 | 275/300 | 0 | 25 | 0 | 5 |
| absolute lead 3 | 276/300 | 0 | 24 | 0 | 6 |
| absolute lead 4 | 277/300 | 0 | 23 | 0 | 7 |
| absolute lead 5 | 280/300 | 0 | 20 | 0 | 8 |

Failures of the absolute pacer are watchdog stops in the stall scenarios (100 ms stall: all leads; 50 ms stall and
0–30 ms jitter: lead 0 and occasionally 1). Lead 5 reaches ring depth 8 (full) with 5 ms serial latency: no margin
left. **Lead 3 is kept as the default**: same delivery as 4–5 within one run, two frames of ring margin, one frame
of margin over lead 2 against jitter. This is a model result; H-3 must confirm it on a DM32 with real USB CDC timing.

### Maximum datagram, before vs after

| Scenario (3836 B, 10 seeds) | Before: ok | zero-fill | drift ms | After (lead 3): ok | zero-fill | watchdog | drift ms | ring min–max | radio done s | goodput bit/s |
|---|---|---|---|---|---|---|---|---|---|---|
| ideal | 10/10 | 0 | 0.0 | 10/10 | 0 | 0 | 5.0 | 1–5 | 9.685 | 3168.6 |
| overshoot 1 ms/sleep | 0/10 | 250 | 1195.0 | 10/10 | 0 | 0 | 5.0 | 1–5 | 9.685 | 3168.6 |
| jitter 0-10 ms | 0/10 | 375 | 1875.0 | 10/10 | 0 | 0 | 15.0 | 1–5 | 9.685 | 3168.6 |
| jitter 0-30 ms | 0/10 | 746 | 4420.0 | 10/10 | 0 | 0 | 25.0 | 1–5 | 9.685 | 3168.6 |
| Windows 15.6 ms timer | 0/10 | 480 | 2390.0 | 10/10 | 0 | 0 | 20.0 | 1–5 | 9.685 | 3168.6 |
| Windows timer + 0-10 ms load | 0/10 | 640 | 3525.0 | 10/10 | 0 | 0 | 25.0 | 1–5 | 9.685 | 3168.6 |
| serial latency 5 ms | 0/10 | 250 | 1195.0 | 10/10 | 0 | 0 | 5.0 | 1–6 | 9.69 | 3167.0 |
| one 30 ms stall | 10/10 | 0 | 35.0 | 10/10 | 0 | 0 | 5.0 | 1–5 | 9.685 | 3168.6 |
| one 50 ms stall | 0/10 | 0 | 55.0 | 10/10 | 0 | 0 | 5.0 | 1–5 | 9.685 | 3168.6 |
| one 100 ms stall | 0/10 | 0 | 105.0 | 0/10 | 0 | 10 | 5.0 | 4–5 | 9.445 | 0.0 |

Goodput = payload bits / (LSF write → end of the radio's transmission), simulated time.

## 5. Limits

The ring/slot model follows the firmware source, not measurements; real USB CDC scheduling on Windows can batch
writes (serial latency) — covered here only as fixed latency + jitter. Zero-fill cannot be observed on today's
firmware: CR-003 (Session 2) is needed to see it on hardware.

## Appendix: full sweep table

Seeds 1..10; sizes [100, 1000, 3836]; wall time 58.0 s. PROTOCOL SIMULATION.

ok = byte-exact delivery; zero_fill/dropped/watchdog = radio model counters (firmware hs_underruns, dropped_host_frames, underruns); ring_min/max = true ring depth seen by the modelled modem; max_late/drift = host write lateness against the pacer's own schedule (relative pacer: against i x 40 ms); done_s = LSF write to end of the radio's transmission (simulated time); goodput = payload bits / done_s.

| scenario | pacer | size | ok | zero_fill | dropped | watchdog | ring_min | ring_max | max_late_ms | drift_ms | catchup | done_s | goodput |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ideal | relative (before) | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 0.0 | 0.0 | 0 | 0.405 | 1975.3 |
| ideal | relative (before) | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 0.0 | 0.0 | 0 | 2.645 | 3024.6 |
| ideal | relative (before) | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 0.0 | 0.0 | 0 | 9.725 | 3155.6 |
| ideal | absolute lead 0 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 5.0 | 1 | 0.405 | 1975.3 |
| ideal | absolute lead 0 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 5.0 | 1 | 2.645 | 3024.6 |
| ideal | absolute lead 0 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 5.0 | 1 | 9.725 | 3155.6 |
| ideal | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 0.365 | 2191.8 |
| ideal | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 2.605 | 3071.0 |
| ideal | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 9.685 | 3168.6 |
| ideal | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 0.365 | 2191.8 |
| ideal | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 2.605 | 3071.0 |
| ideal | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 9.685 | 3168.6 |
| ideal | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 0.365 | 2191.8 |
| ideal | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 2.605 | 3071.0 |
| ideal | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 9.685 | 3168.6 |
| ideal | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 0.365 | 2191.8 |
| ideal | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 2.605 | 3071.0 |
| ideal | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 9.685 | 3168.6 |
| ideal | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 0.0 | 0.0 | 6 | 0.365 | 2191.8 |
| ideal | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 2.605 | 3071.0 |
| ideal | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 9.685 | 3168.6 |
| overshoot 1 ms/sleep | relative (before) | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 30.0 | 30.0 | 0 | 0.41 | 1951.2 |
| overshoot 1 ms/sleep | relative (before) | 1000 | 0/10 | 50 | 0 | 0 | 0 | 3 | 310.0 | 310.0 | 0 | 2.85 | 0.0 |
| overshoot 1 ms/sleep | relative (before) | 3836 | 0/10 | 250 | 0 | 0 | 0 | 3 | 1195.0 | 1195.0 | 0 | 10.8 | 0.0 |
| overshoot 1 ms/sleep | absolute lead 0 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 1 | 0.41 | 1951.2 |
| overshoot 1 ms/sleep | absolute lead 0 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 1 | 2.65 | 3018.9 |
| overshoot 1 ms/sleep | absolute lead 0 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 1 | 9.73 | 3154.0 |
| overshoot 1 ms/sleep | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 0.365 | 2191.8 |
| overshoot 1 ms/sleep | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 2.605 | 3071.0 |
| overshoot 1 ms/sleep | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 9.685 | 3168.6 |
| overshoot 1 ms/sleep | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 0.365 | 2191.8 |
| overshoot 1 ms/sleep | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 2.605 | 3071.0 |
| overshoot 1 ms/sleep | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 9.685 | 3168.6 |
| overshoot 1 ms/sleep | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 0.365 | 2191.8 |
| overshoot 1 ms/sleep | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 2.605 | 3071.0 |
| overshoot 1 ms/sleep | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 9.685 | 3168.6 |
| overshoot 1 ms/sleep | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 0.365 | 2191.8 |
| overshoot 1 ms/sleep | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 2.605 | 3071.0 |
| overshoot 1 ms/sleep | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 9.685 | 3168.6 |
| overshoot 1 ms/sleep | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 0.365 | 2191.8 |
| overshoot 1 ms/sleep | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 2.605 | 3071.0 |
| overshoot 1 ms/sleep | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 9.685 | 3168.6 |
| jitter 0-10 ms | relative (before) | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 50.0 | 50.0 | 0 | 0.412 | 1939.5 |
| jitter 0-10 ms | relative (before) | 1000 | 0/10 | 90 | 0 | 0 | 0 | 3 | 510.0 | 510.0 | 0 | 3.013 | 0.0 |
| jitter 0-10 ms | relative (before) | 3836 | 0/10 | 375 | 0 | 0 | 0 | 3 | 1875.0 | 1875.0 | 0 | 11.419 | 0.0 |
| jitter 0-10 ms | absolute lead 0 | 100 | 8/10 | 0 | 0 | 2 | 1 | 4 | 60.0 | 10.0 | 2 | 0.379 | 1948.5 |
| jitter 0-10 ms | absolute lead 0 | 1000 | 8/10 | 0 | 0 | 2 | 1 | 4 | 60.0 | 20.0 | 2 | 2.618 | 3018.2 |
| jitter 0-10 ms | absolute lead 0 | 3836 | 8/10 | 0 | 0 | 2 | 1 | 4 | 60.0 | 15.0 | 2 | 9.699 | 3153.8 |
| jitter 0-10 ms | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 15.0 | 10.0 | 2 | 0.365 | 2191.8 |
| jitter 0-10 ms | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 15.0 | 10.0 | 2 | 2.605 | 3071.0 |
| jitter 0-10 ms | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 15.0 | 10.0 | 2 | 9.685 | 3168.6 |
| jitter 0-10 ms | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 15.0 | 15.0 | 3 | 0.365 | 2191.8 |
| jitter 0-10 ms | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 15.0 | 10.0 | 3 | 2.605 | 3071.0 |
| jitter 0-10 ms | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 15.0 | 10.0 | 3 | 9.685 | 3168.6 |
| jitter 0-10 ms | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 10.0 | 10.0 | 4 | 0.365 | 2191.8 |
| jitter 0-10 ms | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 15.0 | 10.0 | 4 | 2.605 | 3071.0 |
| jitter 0-10 ms | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 15.0 | 15.0 | 4 | 9.685 | 3168.6 |
| jitter 0-10 ms | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 10.0 | 10.0 | 5 | 0.365 | 2191.8 |
| jitter 0-10 ms | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 15.0 | 10.0 | 5 | 2.605 | 3071.0 |
| jitter 0-10 ms | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 15.0 | 10.0 | 5 | 9.685 | 3168.6 |
| jitter 0-10 ms | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 10.0 | 10.0 | 6 | 0.365 | 2191.8 |
| jitter 0-10 ms | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 15.0 | 10.0 | 6 | 2.605 | 3071.0 |
| jitter 0-10 ms | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 15.0 | 15.0 | 6 | 9.685 | 3168.6 |
| jitter 0-30 ms | relative (before) | 100 | 9/10 | 1 | 0 | 0 | 0 | 3 | 135.0 | 135.0 | 0 | 0.427 | 1885.8 |
| jitter 0-30 ms | relative (before) | 1000 | 0/10 | 248 | 0 | 0 | 0 | 3 | 1255.0 | 1255.0 | 0 | 3.659 | 0.0 |
| jitter 0-30 ms | relative (before) | 3836 | 0/10 | 746 | 0 | 0 | 0 | 3 | 4420.0 | 4420.0 | 0 | 13.851 | 0.0 |
| jitter 0-30 ms | absolute lead 0 | 100 | 8/10 | 0 | 0 | 2 | 1 | 4 | 85.0 | 40.0 | 3 | 0.385 | 1943.4 |
| jitter 0-30 ms | absolute lead 0 | 1000 | 7/10 | 0 | 0 | 3 | 1 | 4 | 85.0 | 25.0 | 3 | 2.602 | 3020.5 |
| jitter 0-30 ms | absolute lead 0 | 3836 | 7/10 | 0 | 0 | 3 | 1 | 4 | 85.0 | 30.0 | 3 | 9.681 | 3154.4 |
| jitter 0-30 ms | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 30.0 | 25.0 | 2 | 0.365 | 2191.8 |
| jitter 0-30 ms | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 35.0 | 20.0 | 2 | 2.605 | 3071.0 |
| jitter 0-30 ms | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 35.0 | 25.0 | 2 | 9.685 | 3168.6 |
| jitter 0-30 ms | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 30.0 | 30.0 | 3 | 0.365 | 2191.8 |
| jitter 0-30 ms | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 35.0 | 30.0 | 3 | 2.605 | 3071.0 |
| jitter 0-30 ms | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 35.0 | 25.0 | 3 | 9.685 | 3168.6 |
| jitter 0-30 ms | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 30.0 | 30.0 | 4 | 0.365 | 2191.8 |
| jitter 0-30 ms | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 35.0 | 30.0 | 4 | 2.605 | 3071.0 |
| jitter 0-30 ms | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 35.0 | 25.0 | 4 | 9.685 | 3168.6 |
| jitter 0-30 ms | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 30.0 | 20.0 | 5 | 0.365 | 2191.8 |
| jitter 0-30 ms | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 35.0 | 25.0 | 5 | 2.605 | 3071.0 |
| jitter 0-30 ms | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 35.0 | 25.0 | 5 | 9.685 | 3168.6 |
| jitter 0-30 ms | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 30.0 | 30.0 | 6 | 0.365 | 2191.8 |
| jitter 0-30 ms | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 35.0 | 25.0 | 6 | 2.605 | 3071.0 |
| jitter 0-30 ms | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 35.0 | 25.0 | 6 | 9.685 | 3168.6 |
| Windows 15.6 ms timer | relative (before) | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 60.0 | 60.0 | 0 | 0.415 | 1927.7 |
| Windows 15.6 ms timer | relative (before) | 1000 | 0/10 | 130 | 0 | 0 | 0 | 3 | 620.0 | 620.0 | 0 | 3.175 | 0.0 |
| Windows 15.6 ms timer | relative (before) | 3836 | 0/10 | 480 | 0 | 0 | 0 | 3 | 2390.0 | 2390.0 | 0 | 12.0 | 0.0 |
| Windows 15.6 ms timer | absolute lead 0 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 20.0 | 1 | 0.405 | 1975.3 |
| Windows 15.6 ms timer | absolute lead 0 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 20.0 | 1 | 2.645 | 3024.6 |
| Windows 15.6 ms timer | absolute lead 0 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 20.0 | 1 | 9.725 | 3155.6 |
| Windows 15.6 ms timer | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 20.0 | 20.0 | 2 | 0.365 | 2191.8 |
| Windows 15.6 ms timer | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 20.0 | 20.0 | 2 | 2.605 | 3071.0 |
| Windows 15.6 ms timer | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 20.0 | 20.0 | 2 | 9.685 | 3168.6 |
| Windows 15.6 ms timer | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 20.0 | 20.0 | 3 | 0.365 | 2191.8 |
| Windows 15.6 ms timer | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 20.0 | 20.0 | 3 | 2.605 | 3071.0 |
| Windows 15.6 ms timer | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 20.0 | 20.0 | 3 | 9.685 | 3168.6 |
| Windows 15.6 ms timer | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 20.0 | 20.0 | 4 | 0.365 | 2191.8 |
| Windows 15.6 ms timer | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 20.0 | 20.0 | 4 | 2.605 | 3071.0 |
| Windows 15.6 ms timer | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 20.0 | 20.0 | 4 | 9.685 | 3168.6 |
| Windows 15.6 ms timer | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 20.0 | 20.0 | 5 | 0.365 | 2191.8 |
| Windows 15.6 ms timer | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 20.0 | 20.0 | 5 | 2.605 | 3071.0 |
| Windows 15.6 ms timer | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 20.0 | 20.0 | 5 | 9.685 | 3168.6 |
| Windows 15.6 ms timer | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 0.0 | 0.0 | 6 | 0.365 | 2191.8 |
| Windows 15.6 ms timer | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 20.0 | 20.0 | 6 | 2.605 | 3071.0 |
| Windows 15.6 ms timer | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 20.0 | 20.0 | 6 | 9.685 | 3168.6 |
| Windows timer + 0-10 ms load | relative (before) | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 95.0 | 95.0 | 0 | 0.419 | 1907.2 |
| Windows timer + 0-10 ms load | relative (before) | 1000 | 0/10 | 195 | 0 | 0 | 0 | 3 | 960.0 | 960.0 | 0 | 3.44 | 0.0 |
| Windows timer + 0-10 ms load | relative (before) | 3836 | 0/10 | 640 | 0 | 0 | 0 | 3 | 3525.0 | 3525.0 | 0 | 13.066 | 0.0 |
| Windows timer + 0-10 ms load | absolute lead 0 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 30.0 | 30.0 | 1 | 0.412 | 1939.6 |
| Windows timer + 0-10 ms load | absolute lead 0 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 30.0 | 25.0 | 1 | 2.652 | 3016.1 |
| Windows timer + 0-10 ms load | absolute lead 0 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 30.0 | 25.0 | 1 | 9.732 | 3153.2 |
| Windows timer + 0-10 ms load | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 25.0 | 20.0 | 2 | 0.365 | 2191.8 |
| Windows timer + 0-10 ms load | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 30.0 | 25.0 | 2 | 2.605 | 3071.0 |
| Windows timer + 0-10 ms load | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 30.0 | 25.0 | 2 | 9.685 | 3168.6 |
| Windows timer + 0-10 ms load | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 25.0 | 25.0 | 3 | 0.365 | 2191.8 |
| Windows timer + 0-10 ms load | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 30.0 | 25.0 | 3 | 2.605 | 3071.0 |
| Windows timer + 0-10 ms load | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 30.0 | 25.0 | 3 | 9.685 | 3168.6 |
| Windows timer + 0-10 ms load | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 25.0 | 25.0 | 4 | 0.365 | 2191.8 |
| Windows timer + 0-10 ms load | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 30.0 | 20.0 | 4 | 2.605 | 3071.0 |
| Windows timer + 0-10 ms load | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 30.0 | 25.0 | 4 | 9.685 | 3168.6 |
| Windows timer + 0-10 ms load | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 20.0 | 20.0 | 5 | 0.365 | 2191.8 |
| Windows timer + 0-10 ms load | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 30.0 | 25.0 | 5 | 2.605 | 3071.0 |
| Windows timer + 0-10 ms load | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 30.0 | 25.0 | 5 | 9.685 | 3168.6 |
| Windows timer + 0-10 ms load | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 15.0 | 15.0 | 6 | 0.365 | 2191.8 |
| Windows timer + 0-10 ms load | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 30.0 | 25.0 | 6 | 2.605 | 3071.0 |
| Windows timer + 0-10 ms load | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 30.0 | 25.0 | 6 | 9.685 | 3168.6 |
| serial latency 5 ms | relative (before) | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 30.0 | 30.0 | 0 | 0.415 | 1927.7 |
| serial latency 5 ms | relative (before) | 1000 | 0/10 | 50 | 0 | 0 | 0 | 3 | 310.0 | 310.0 | 0 | 2.855 | 0.0 |
| serial latency 5 ms | relative (before) | 3836 | 0/10 | 250 | 0 | 0 | 0 | 3 | 1195.0 | 1195.0 | 0 | 10.8 | 0.0 |
| serial latency 5 ms | absolute lead 0 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 1 | 0.415 | 1927.7 |
| serial latency 5 ms | absolute lead 0 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 1 | 2.655 | 3013.2 |
| serial latency 5 ms | absolute lead 0 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 1 | 9.735 | 3152.3 |
| serial latency 5 ms | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 2 | 0.37 | 2162.2 |
| serial latency 5 ms | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 2 | 2.61 | 3065.1 |
| serial latency 5 ms | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 2 | 9.69 | 3167.0 |
| serial latency 5 ms | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 3 | 0.37 | 2162.2 |
| serial latency 5 ms | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 3 | 2.61 | 3065.1 |
| serial latency 5 ms | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 3 | 9.69 | 3167.0 |
| serial latency 5 ms | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 4 | 0.37 | 2162.2 |
| serial latency 5 ms | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 4 | 2.61 | 3065.1 |
| serial latency 5 ms | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 4 | 9.69 | 3167.0 |
| serial latency 5 ms | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 5 | 0.37 | 2162.2 |
| serial latency 5 ms | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 5 | 2.61 | 3065.1 |
| serial latency 5 ms | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 5 | 9.69 | 3167.0 |
| serial latency 5 ms | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 0.37 | 2162.2 |
| serial latency 5 ms | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 8 | 5.0 | 5.0 | 6 | 2.61 | 3065.1 |
| serial latency 5 ms | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 8 | 5.0 | 5.0 | 6 | 9.69 | 3167.0 |
| one 30 ms stall | relative (before) | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 35.0 | 35.0 | 0 | 0.409 | 1959.6 |
| one 30 ms stall | relative (before) | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 35.0 | 35.0 | 0 | 2.645 | 3024.6 |
| one 30 ms stall | relative (before) | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 35.0 | 35.0 | 0 | 9.725 | 3155.6 |
| one 30 ms stall | absolute lead 0 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 5.0 | 1 | 0.405 | 1975.3 |
| one 30 ms stall | absolute lead 0 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 5.0 | 1 | 2.645 | 3024.6 |
| one 30 ms stall | absolute lead 0 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 5.0 | 1 | 9.725 | 3155.6 |
| one 30 ms stall | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 0.365 | 2191.8 |
| one 30 ms stall | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 2.605 | 3071.0 |
| one 30 ms stall | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 5.0 | 5.0 | 2 | 9.685 | 3168.6 |
| one 30 ms stall | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 0.365 | 2191.8 |
| one 30 ms stall | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 2.605 | 3071.0 |
| one 30 ms stall | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 5.0 | 5.0 | 3 | 9.685 | 3168.6 |
| one 30 ms stall | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 0.365 | 2191.8 |
| one 30 ms stall | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 2.605 | 3071.0 |
| one 30 ms stall | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 5.0 | 5.0 | 4 | 9.685 | 3168.6 |
| one 30 ms stall | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 0.365 | 2191.8 |
| one 30 ms stall | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 2.605 | 3071.0 |
| one 30 ms stall | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 5.0 | 5.0 | 5 | 9.685 | 3168.6 |
| one 30 ms stall | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 0.0 | 0.0 | 6 | 0.365 | 2191.8 |
| one 30 ms stall | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 2.605 | 3071.0 |
| one 30 ms stall | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 5.0 | 5.0 | 6 | 9.685 | 3168.6 |
| one 50 ms stall | relative (before) | 100 | 0/10 | 0 | 0 | 10 | 1 | 4 | 55.0 | 55.0 | 0 | 0.335 | 0.0 |
| one 50 ms stall | relative (before) | 1000 | 0/10 | 0 | 0 | 10 | 3 | 4 | 55.0 | 55.0 | 0 | 2.575 | 0.0 |
| one 50 ms stall | relative (before) | 3836 | 0/10 | 0 | 0 | 10 | 3 | 4 | 55.0 | 55.0 | 0 | 9.655 | 0.0 |
| one 50 ms stall | absolute lead 0 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 60.0 | 20.0 | 2 | 0.407 | 1966.0 |
| one 50 ms stall | absolute lead 0 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 25.0 | 1 | 2.645 | 3024.6 |
| one 50 ms stall | absolute lead 0 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 40.0 | 5.0 | 1 | 9.725 | 3155.6 |
| one 50 ms stall | absolute lead 1 | 100 | 10/10 | 0 | 0 | 0 | 1 | 3 | 25.0 | 5.0 | 2 | 0.365 | 2191.8 |
| one 50 ms stall | absolute lead 1 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 3 | 25.0 | 25.0 | 2 | 2.605 | 3071.0 |
| one 50 ms stall | absolute lead 1 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 3 | 25.0 | 5.0 | 2 | 9.685 | 3168.6 |
| one 50 ms stall | absolute lead 2 | 100 | 10/10 | 0 | 0 | 0 | 1 | 4 | 25.0 | 5.0 | 3 | 0.365 | 2191.8 |
| one 50 ms stall | absolute lead 2 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 4 | 25.0 | 25.0 | 3 | 2.605 | 3071.0 |
| one 50 ms stall | absolute lead 2 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 4 | 25.0 | 5.0 | 3 | 9.685 | 3168.6 |
| one 50 ms stall | absolute lead 3 | 100 | 10/10 | 0 | 0 | 0 | 1 | 5 | 20.0 | 5.0 | 4 | 0.365 | 2191.8 |
| one 50 ms stall | absolute lead 3 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 5 | 25.0 | 25.0 | 4 | 2.605 | 3071.0 |
| one 50 ms stall | absolute lead 3 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 5 | 25.0 | 5.0 | 4 | 9.685 | 3168.6 |
| one 50 ms stall | absolute lead 4 | 100 | 10/10 | 0 | 0 | 0 | 1 | 6 | 20.0 | 5.0 | 5 | 0.365 | 2191.8 |
| one 50 ms stall | absolute lead 4 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 6 | 25.0 | 25.0 | 5 | 2.605 | 3071.0 |
| one 50 ms stall | absolute lead 4 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 6 | 25.0 | 5.0 | 5 | 9.685 | 3168.6 |
| one 50 ms stall | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 0.0 | 0.0 | 6 | 0.365 | 2191.8 |
| one 50 ms stall | absolute lead 5 | 1000 | 10/10 | 0 | 0 | 0 | 1 | 7 | 25.0 | 25.0 | 6 | 2.605 | 3071.0 |
| one 50 ms stall | absolute lead 5 | 3836 | 10/10 | 0 | 0 | 0 | 1 | 7 | 25.0 | 5.0 | 6 | 9.685 | 3168.6 |
| one 100 ms stall | relative (before) | 100 | 0/10 | 0 | 0 | 10 | 1 | 4 | 105.0 | 105.0 | 0 | 0.385 | 0.0 |
| one 100 ms stall | relative (before) | 1000 | 0/10 | 0 | 0 | 10 | 3 | 4 | 105.0 | 105.0 | 0 | 2.625 | 0.0 |
| one 100 ms stall | relative (before) | 3836 | 0/10 | 0 | 0 | 10 | 3 | 4 | 105.0 | 105.0 | 0 | 9.705 | 0.0 |
| one 100 ms stall | absolute lead 0 | 100 | 0/10 | 0 | 0 | 10 | 1 | 3 | 105.0 | 40.0 | 3 | 0.256 | 0.0 |
| one 100 ms stall | absolute lead 0 | 1000 | 0/10 | 0 | 0 | 10 | 2 | 3 | 80.0 | 80.0 | 2 | 2.492 | 0.0 |
| one 100 ms stall | absolute lead 0 | 3836 | 0/10 | 0 | 0 | 10 | 2 | 3 | 80.0 | 5.0 | 2 | 9.565 | 0.0 |
| one 100 ms stall | absolute lead 1 | 100 | 1/10 | 0 | 0 | 9 | 1 | 3 | 80.0 | 40.0 | 2 | 0.231 | 2191.8 |
| one 100 ms stall | absolute lead 1 | 1000 | 0/10 | 0 | 0 | 10 | 2 | 3 | 80.0 | 80.0 | 2 | 2.452 | 0.0 |
| one 100 ms stall | absolute lead 1 | 3836 | 0/10 | 0 | 0 | 10 | 2 | 3 | 80.0 | 5.0 | 2 | 9.525 | 0.0 |
| one 100 ms stall | absolute lead 2 | 100 | 5/10 | 0 | 0 | 5 | 1 | 4 | 80.0 | 40.0 | 3 | 0.276 | 2191.8 |
| one 100 ms stall | absolute lead 2 | 1000 | 0/10 | 0 | 0 | 10 | 3 | 4 | 80.0 | 80.0 | 3 | 2.412 | 0.0 |
| one 100 ms stall | absolute lead 2 | 3836 | 0/10 | 0 | 0 | 10 | 3 | 4 | 80.0 | 5.0 | 3 | 9.485 | 0.0 |
| one 100 ms stall | absolute lead 3 | 100 | 6/10 | 0 | 0 | 4 | 1 | 5 | 75.0 | 35.0 | 4 | 0.278 | 2191.8 |
| one 100 ms stall | absolute lead 3 | 1000 | 0/10 | 0 | 0 | 10 | 4 | 5 | 80.0 | 80.0 | 4 | 2.373 | 0.0 |
| one 100 ms stall | absolute lead 3 | 3836 | 0/10 | 0 | 0 | 10 | 4 | 5 | 80.0 | 5.0 | 4 | 9.445 | 0.0 |
| one 100 ms stall | absolute lead 4 | 100 | 7/10 | 0 | 0 | 3 | 1 | 6 | 75.0 | 35.0 | 5 | 0.29 | 2191.8 |
| one 100 ms stall | absolute lead 4 | 1000 | 0/10 | 0 | 0 | 10 | 5 | 6 | 80.0 | 80.0 | 5 | 2.333 | 0.0 |
| one 100 ms stall | absolute lead 4 | 3836 | 0/10 | 0 | 0 | 10 | 5 | 6 | 80.0 | 5.0 | 5 | 9.405 | 0.0 |
| one 100 ms stall | absolute lead 5 | 100 | 10/10 | 0 | 0 | 0 | 1 | 7 | 0.0 | 0.0 | 6 | 0.365 | 2191.8 |
| one 100 ms stall | absolute lead 5 | 1000 | 0/10 | 0 | 0 | 10 | 6 | 7 | 80.0 | 80.0 | 6 | 2.292 | 0.0 |
| one 100 ms stall | absolute lead 5 | 3836 | 0/10 | 0 | 0 | 10 | 6 | 7 | 80.0 | 5.0 | 6 | 9.365 | 0.0 |

