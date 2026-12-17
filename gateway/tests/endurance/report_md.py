# SPDX-License-Identifier: MIT
"""Render an endurance JSON (run_endurance.py --out) as Markdown, so that no number is copied by hand.

    python gateway/tests/endurance/report_md.py report.json > ENDURANCE_HOST.md
"""
from __future__ import annotations

import json
import sys


def main(path: str) -> None:
    d = json.load(open(path, encoding="utf-8"))
    m, p = d["machine"], d["params"]
    cr = d.get("crash_recovery") or {}
    ws = d["ws"]
    lat = ws["latency_ms"]
    out = []
    w = out.append
    w("# Endurance run of the vehicle gateway (HOST measurement)")
    w("")
    w(f"**Label: {d['label']}.** These numbers come from a development container, **not** from a Raspberry Pi.")
    w("A Pi 5 has a different CPU, memory and storage. PI-5 in the hardware validation matrix is the Pi run.")
    w("")
    w("**Generated** from `" + path.split("/")[-1] + "` by `gateway/tests/endurance/report_md.py`. Nothing in")
    w("this page was typed by hand. The raw samples are in the JSON file.")
    w("")
    w("| Item | Value |")
    w("|---|---|")
    w(f"| Machine | {m['platform']}, {m['cpus']} CPUs, Python {m['python']} |")
    w(f"| Started | {d['started_at']} UTC |")
    w(f"| Wall time | {d['duration_s']} s ({p['minutes']} min requested) |")
    w(f"| Simulation time scale | {p['time_scale']}× (simulated stations talk and move {p['time_scale']}× faster) |")
    w(f"| Outgoing text rate | one message every {p['send_every']} s through the REST API |")
    w(f"| Gateway start to healthy | {d['startup_s']} s |")
    w("")
    w("## Resources")
    w("")
    w("| Metric | Value |")
    w("|---|---|")
    r = d["rss_mb"]
    w(f"| Process RSS (MB): first sample / max / last | {r['first']} / {r['max']} / {r['last']} |")
    cbc = d.get("cpu_before_crash") or {}
    if cbc.get("wall_s"):
        w(f"| CPU time before the crash | {cbc['cpu_s']} s over {cbc['wall_s']} s wall "
          f"({round(100 * cbc['cpu_s'] / cbc['wall_s'], 1)} % of one core) |")
    w(f"| CPU after the restart (% of one core) | {d['cpu_percent_of_one_core_after_restart']} |")
    w(f"| Database incl. WAL (MB): first sample / last | {d['db_mb']['first']} / {d['db_mb']['last']} |")
    w(f"| Incoming messages stored / positions stored | {d['incoming_messages_stored']} / {d['positions_stored']} |")
    w("")
    w("## Latency and throughput")
    w("")
    w("| Metric | Value |")
    w("|---|---|")
    w(f"| WebSocket events received | {ws['events']} |")
    w(f"| Event latency, publish to client (ms): median / p95 / p99 / max | {lat['median']} / {lat['p95']} / "
      f"{lat['p99']} / {lat['max']} |")
    w(f"| WebSocket sequence gaps (missed events) | {ws['seq_gaps']} |")
    w(f"| WebSocket reconnects (includes the planned crash) | {ws['reconnects']} |")
    t = d["post_to_transmitted_s"]
    w(f"| Messages sent through the API | {d['messages_sent_via_api']} |")
    w(f"| POST → TRANSMITTED (s): n / median / p95 / max | {t['n']} / {t['median']} / {t['p95']} / {t['max']} |")
    a = d["post_to_acknowledged_s"]
    w(f"| POST → ACKNOWLEDGED (s): n / median / p95 | {a['n']} / {a['median']} / {a['p95']} |")
    w(f"| Outgoing states at the end | {', '.join(f'{k} {v}' for k, v in sorted(d['outgoing_states_at_end'].items()))} |")
    w(f"| Events by type | {', '.join(f'{k} {v}' for k, v in sorted(ws['by_type'].items()))} |")
    w("")
    if cr:
        w("## Crash recovery (SIGKILL halfway, with messages queued)")
        w("")
        w("| Check | Result |")
        w("|---|---|")
        w(f"| Restart to healthy | {cr['restart_to_healthy_s']} s |")
        w(f"| Messages queued just before the kill | {cr['queued_before_kill']} |")
        w(f"| Their states after the restart | "
          f"{', '.join(f'{k} {v}' for k, v in sorted(cr['states_after_restart'].items()))} |")
        w(f"| Sent automatically after the restart | **{cr['sent_automatically_after_restart']}** (must be 0) |")
        w(f"| Alerts after the restart | {', '.join(cr['alerts'])} |")
        w("")
    w("## How to read these numbers")
    w("")
    rate = 3600 / p["send_every"]
    w(f"- **The queue grows by design.** The runner posts {rate:.0f} messages per hour (one every "
      f"{p['send_every']:g} s), and the simulated stations add their own traffic. The TX budget "
      "(`radio.max_tx_per_hour`, default 120, counted in real time and not scaled) stops the scheduler once 120 "
      "transmissions were made in the last hour. Messages then wait in QUEUED (the head of the queue shows "
      "`waiting: budget`) instead of being sent. This is what drives the high p95/max of POST → TRANSMITTED and "
      "the QUEUED count at the end. The median shows the latency while the budget had room.")
    w("- **TRANSMITTED without ACKNOWLEDGED** are transmissions whose simulated ACK did not arrive "
      "(`simulation.ack_probability`, default 0.85) or had not yet arrived when the run ended.")
    w("- **WebSocket reconnects** counts every failed connection attempt, including the attempts made every 0.5 s "
      "while the gateway was down during the planned crash.")
    w("- **Alerts after the restart** include `battery`, raised by simulated stations whose simulated battery is "
      "low. They are not about the gateway host.")
    w("")
    w("## Errors")
    w("")
    w(f"{d['error_count']} client-side errors." + ("" if not d["errors"] else " First ones: " + "; ".join(d["errors"][:5])))
    w(f"The final stop exit code was {d['clean_exit_code']}: a negative value is the signal that ended the process.")
    w("uvicorn re-raises SIGTERM after its graceful shutdown, so −15 follows a clean stop.")
    w("")
    w("## How to reproduce")
    w("")
    w("```bash")
    w(f"python gateway/tests/endurance/run_endurance.py --minutes {p['minutes']:g} --time-scale {p['time_scale']:g} "
      f"--send-every {p['send_every']:g} --out report.json")
    w("```")
    print("\n".join(out))


if __name__ == "__main__":
    main(sys.argv[1])
