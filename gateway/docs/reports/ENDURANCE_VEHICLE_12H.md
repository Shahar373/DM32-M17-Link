# 12-hour simulated vehicle endurance: status report

**Label: SIMULATION (HOST).** No radio, SDR, RF or real Telegram was involved. Runner: `tests/endurance/run_vehicle12h.py`
(simulated radio with outages, channel faults, SIGKILL restarts, congestion, G16 sessions).

## Result: the 12-hour run has NOT completed. No full-duration result exists.

| Run | Started (UTC) | Completed duration | Outcome | Evidence |
|---|---|---|---|---|
| Dry run, 0.3 h | 2026-12-17 20:00 | 1081 s (full 0.3 h run) | finished, result file written; 25 checks passed, 1 `not_checked` (heartbeats need >= 2 h); the file records 1 error, which I did not investigate | `evidence/v12_dry_0.3h.json` |
| Run 1, 12 h | 2026-12-17 ~20:20 | **18 027 s (5.0 h) of 43 200 s** | **Interrupted by a container restart.** No result file written. Last progress snapshot: `checks_failed []`, `errors 0`, 425 messages sent, RSS 84 MB | `evidence/v12_run1_interrupted_progress.json` |
| Run 2, 12 h | 2026-12-18 01:22 | **240 s (4 min) of 43 200 s** | **Interrupted again** (the process was gone when checked at 15:43 UTC; no result file). Last snapshot: `checks_failed []`, `errors 0`, 4 messages sent | `evidence/v12_run2_interrupted_progress.json` |

## What can and cannot be concluded
- Run 1 progress snapshots (every minute) showed no failed checks and no errors for the first 5.0 h, including a SIGKILL
  restart with 0.83 s to healthy, a 4 h G16 session with expected `tx_failures`, and a congestion window. This is a snapshot,
  **not** a final verdict: the end-of-run checks (queue drain, DB integrity, clean shutdown, heartbeats, memory trend) never ran.
- Run 2 provides no meaningful evidence (4 minutes).
- The interruptions came from the container being restarted, not from a gateway failure that I can see. I have no log of
  the gateway process itself for those moments (the run's log file was empty), so this is an inference, not a verified cause.
- The 12 h endurance requirement is therefore **not verified**. Per the operator's decision, the long campaign will be run
  on the physical Raspberry Pi (`oldsdr`) using the same runner (simulated radio, so it measures the gateway software on that
  host, not RF). No further container-based 12 h run is started automatically.

## How to run it on the Pi
```bash
cd /opt/m17link-gateway && . .venv/bin/activate
setsid nohup python tests/endurance/run_vehicle12h.py --hours 12 --out /var/lib/m17link/evidence/v12.json \
  --progress /var/lib/m17link/evidence/v12_progress.json > /var/lib/m17link/evidence/v12.log 2>&1 &
```
Keep the progress file, the log and the result file together with `collect-evidence.sh` output.
