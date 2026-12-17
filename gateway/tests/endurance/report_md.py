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
    prof = d.get("profile")
    w("# Endurance run of the vehicle gateway (HOST measurement" + (f", profile `{prof}`)" if prof else ")"))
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
    pp = d.get("profile_params") or {}
    if pp:
        w(f"| Urgent text | one every {pp['urgent_every']:g} s |")
        w(f"| Voice upload | one {pp['voice_seconds']:g} s message every {pp['voice_every']:g} s |")
        w(f"| Out-of-order position injected | every {pp['ooo_every']:g} s (an older fix after a newer one) |")
        io, lo = pp.get("internet_outage"), pp.get("link_outage")
        if io:
            w(f"| Internet outage (simulated) | at {io[0]:.0%} of the run, {io[1]:g} s |")
        if lo:
            w(f"| Radio link outage (simulated) | at {lo[0]:.0%} of the run, {lo[1]:g} s |")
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
    g = _growth(d)
    if g:
        w(f"| RSS growth after the restart, from +10 min to the end | {g['rss']} |")
        w(f"| Database growth over the whole run | {g['db']} |")
    w("")
    _queue_sections(d, w)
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
    qdepths = [q.get("depth") for q in (d.get("queue_samples") or []) if q.get("depth") is not None]
    if qdepths and max(qdepths) <= 5:
        w(f"- **The queue stayed short.** The runner posts {rate:.0f} messages per hour (one every "
          f"{p['send_every']:g} s) and the TX budget had room, so messages left the queue right away (deepest "
          f"queue seen: {max(qdepths)}).")
    else:
        w(f"- **The queue grows by design.** The runner posts {rate:.0f} messages per hour (one every "
          f"{p['send_every']:g} s), and the simulated stations add their own traffic. The TX budgets "
          "(`radio.max_tx_per_hour` and `radio.max_airtime_s_per_hour`, counted in real time and not scaled, with "
          "a reserve kept for urgent messages) stop the scheduler. Messages then wait in QUEUED (the head of the "
          "queue shows the reason, e.g. `budget_reserved`) until they are sent, expire at their TTL, or the API "
          "refuses new ones with 429 `queue_full` at the queue limit. This is what drives the high p95/max of "
          "POST → TRANSMITTED and the QUEUED count at the end. The median shows the latency while the budget had "
          "room.")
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
    pr = f"--profile {p['profile']} " if p.get("profile") else ""
    w(f"python gateway/tests/endurance/run_endurance.py --minutes {p['minutes']:g} {pr}--time-scale {p['time_scale']:g} "
      f"--send-every {p['send_every']:g} --out report.json")
    w("```")
    print("\n".join(out))


def _growth(d: dict) -> dict:
    """Memory slope after warm-up (second process, from 10 min after the restart) and database growth per hour."""
    smp = d.get("samples") or []
    if len(smp) < 4:
        return {}
    cr = d.get("crash_recovery") or {}
    # the restart shows as a drop in cpu_s (a new process); take the samples after it
    cut = next((i for i in range(1, len(smp)) if smp[i]["cpu_s"] < smp[i - 1]["cpu_s"]), 0) if cr else 0
    tail = smp[cut:]
    t0 = tail[0]["t_s"] + 600
    tail = [x for x in tail if x["t_s"] >= t0] or tail
    out = {}
    if len(tail) >= 2 and tail[-1]["t_s"] > tail[0]["t_s"]:
        h = (tail[-1]["t_s"] - tail[0]["t_s"]) / 3600
        dr = tail[-1]["rss_mb"] - tail[0]["rss_mb"]
        out["rss"] = (f"{tail[0]['rss_mb']} → {tail[-1]['rss_mb']} MB over {h * 60:.0f} min "
                      f"({dr / h:+.1f} MB/h)")
    h = (smp[-1]["t_s"] - smp[0]["t_s"]) / 3600
    if h > 0:
        dd = smp[-1]["db_mb"] - smp[0]["db_mb"]
        out["db"] = f"{smp[0]['db_mb']} → {smp[-1]['db_mb']} MB ({dd / h:+.2f} MB/h, including WAL)"
    return out


def _states(x: dict) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(x.items())) or "none"


def _queue_sections(d: dict, w) -> None:
    q = d.get("queue")
    if not q:
        return
    w("## Queue behaviour")
    w("")
    w("| Metric | Value |")
    w("|---|---|")
    w(f"| Queue depth: max / at the end | {q['max_depth']} / {q['last_depth']} |")
    w(f"| Longest wait of the oldest queued message | {q['max_oldest_wait_s']} s |")
    tb = d.get("tx_budget_check") or {}
    if tb:
        w(f"| Transmissions (from tx_log) / most in any 60 min | {tb['transmissions']} / {tb['max_in_any_hour']} "
          "(limit 120) |")
        w(f"| Most airtime in any 60 min | {tb['max_airtime_s_in_any_hour']} s (limit 360 s) |")
    u = d.get("urgent") or {}
    if u:
        t = u.get("post_to_transmitted_s") or {}
        w(f"| Urgent messages: sent / states at the end | {u['sent']} / {_states(u.get('states_at_end') or {})} |")
        w(f"| Urgent POST → TRANSMITTED (s): n / median / max | {t.get('n')} / {t.get('median')} / {t.get('max')} |")
    v = d.get("voice") or {}
    if v:
        w(f"| Voice messages: posted / states at the end | {v['posted']} / {_states(v.get('states_at_end') or {})} |")
    w(f"| Refused by the API (code: count) | {_states(d.get('refused') or {})} |")
    o = d.get("out_of_order_positions") or {}
    if o:
        if "not_received" in o:
            w(f"| Out-of-order positions: injected / newer fix stayed current / not received (receiver blanked) / "
              f"older fix shown as current | {o['injected']} / {o['newer_fix_stayed_current']} / {o['not_received']} / "
              f"**{o['older_fix_shown_current']}** (must be 0) |")
        else:
            w(f"| Out-of-order positions: injected / newer fix stayed current / older fix shown as current | "
              f"{o['injected']} / {o['newer_fix_stayed_current']} / **{o['older_fix_shown_current']}** (must be 0; "
              f"this run used the older age-based check, see ENDURANCE_HOST_2H_NOTES.md) |")
    w(f"| Telegram outbox states at the end | {_states(d.get('telegram_outbox_states_at_end') or {})} |")
    outs = d.get("outages") or []
    if outs:
        names = ", ".join(f"{x['what']} at {x['down_at_s']:g} s" for x in outs)
        w(f"| Outages injected | {names} |")
    w("")
    qs = d.get("queue_samples") or []
    if qs:
        step = max(1, len(qs) // 13)
        w("Queue over time (every ~" + f"{(qs[min(step, len(qs) - 1)]['t_s'] - qs[0]['t_s']) / 60:.0f}" + " min):")
        w("")
        w("| t (min) | depth | oldest wait (s) | held | waiting (reason: count) | voice queued | TX last hour | "
          "airtime last hour (s) | internet | radio |")
        w("|---|---|---|---|---|---|---|---|---|---|")
        for x in qs[::step] + ([qs[-1]] if (len(qs) - 1) % step else []):
            w(f"| {x['t_s'] / 60:.0f} | {x['depth']} | {x['oldest_wait_s']} | {x['held']} | {x['waiting'] or '-'} | "
              f"{x['voice']} | {x['tx_last_hour']} | {x['airtime_last_hour_s']} | {x['internet']} | {x['radio']} |")
        w("")


if __name__ == "__main__":
    main(sys.argv[1])
