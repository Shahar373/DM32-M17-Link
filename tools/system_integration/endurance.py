#!/usr/bin/env python3
"""Offline endurance run for the single-handheld deployment (ONE field handheld, ONE vehicle Gateway).

SIMULATION / SYNTHETIC / HOST. Nothing is transmitted, no radio, no SDR, no Telegram (Telegram = OGG/text bytes).

REAL here: the Gateway (Gateway, MessageService, reliability engine, TX budget, scheduler, gate), its Dm32SerialBackend, the SDK
KISS framing, the firmware KISS host port (m17link_port.c + m17_tnc.c + kiss.c, host build) and the firmware messenger (host build,
field handheld). SIMULATED: the air between the vehicle radio and the field handheld (a 20 ms scripted ticker), the operator who
confirms "Host TX?" on the keypad, GPS (injected as decoded location frames). The voice loop is PATH A (Gateway VoiceService +
Gateway modulator -> synthetic IQ + channel -> SDR modem receiver -> VoiceService), because the DM32 KISS cable has no voice.

Modes
  normal  real time (firmware clock x1), EVERY safety limit unchanged (hourly TX budget, airtime budget, min TX gap, retries,
          operator confirmation, session lapse). One handheld. Text each way, GPS, voice, periodic Gateway restart, cable
          unplug, radio reboot, a lost air packet now and then.
  stress  SIMULATION-ONLY settings, printed in the report: firmware clock x20, retry back-off 0.1 s, hourly TX/airtime budget
          lifted, texts every 2 s each way, 5 % random air loss. Safety gates (operator confirm, arming, session) stay ON.

Usage: endurance.py --tree /path/to/composite --mode normal --duration 1860 --out report.json
"""
from __future__ import annotations

import argparse
import asyncio
import gc
import json
import os
import random
import statistics
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def pct(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(round(p / 100.0 * (len(xs) - 1)))))
    return round(xs[k], 3)


def rss_mb():
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6


def cpu_s():
    t = os.times()
    return t.user + t.system


class Voice:
    """PATH A voice, one call every `every` seconds alternating direction. Runs in a worker thread (CPU heavy)."""

    def __init__(self, tmp, every, clean=False):
        self.every, self.tmp, self.clean = every, tmp, clean
        self.rows = []
        self.err = None
        self.stop_evt = threading.Event()
        self.th = threading.Thread(target=self.run, daemon=True)

    def run(self):
        try:
            import numpy as np
            from m17link_sdr import channel
            from m17link_vgw.audio import speech_like_pcm, wav_bytes
            from m17link_vgw.config import load
            from m17link_vgw.core.gateway import Gateway
            from m17link_vgw.radio.modem import M17Demodulator, M17Modulator
            from m17link_si.world import OFF, RATE
            from m17link_dv.e2e import SimDM32
            from m17link_dv.harness import fixture_pcm
            cfg = load(None, {"gateway": {"data_dir": os.path.join(self.tmp, "voice"), "callsign": "GW1TST", "latitude": 31.9,
                                          "longitude": 35.0}, "radio": {"min_tx_gap_s": 0.1}, "simulation": {"time_scale": 100.0},
                              "telegram": {"enabled": False}, "voice": {"engine": "dv", "codec_mode": 3200}})
            g = Gateway(cfg)
            g.backend.auto_traffic = False
            rnd = random.Random(11)
            i = 0
            while not self.stop_evt.wait(self.every if i else 5):
                i += 1
                sec = 1.5 + rnd.random() * 2.0
                drop = [(0.5 + rnd.random(), 0.06)] if (rnd.random() < 0.3 and not self.clean) else []
                z = channel.Impairments(cnr_db=22.0, cfo_hz=rnd.uniform(-3000, 3000), dropouts=drop)
                if i % 2:                                       # Telegram OGG -> Gateway -> IQ -> receiver
                    v = g.voice.create("4X5DEF", wav_bytes(speech_like_pcm(sec, seed=i)), origin="telegram")
                    sent = open(g.db.one("SELECT c2_path FROM voice WHERE id=?", (v["id"],))["c2_path"], "rb").read()
                    d, a, b = "gw->field", "GW1TST", "4X5DEF"
                else:                                           # simulated DM32 PTT -> IQ -> Gateway -> OGG
                    dm = SimDM32(3200)
                    dm.key_up()
                    dm.mic(fixture_pcm(sec, i))
                    sent = b"".join(dm.key_down())
                    d, a, b = "field->gw", "4X5DEF", "GW1TST"
                iq = M17Modulator(RATE, OFF).voice_iq(a, b, sent, 3200)
                pad = np.zeros(int(0.2 * RATE), np.complex64)
                iq = channel.apply(np.concatenate([pad, iq, pad]), RATE, z, seed=i, signal_power=0.09)
                got = []
                dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
                for c in channel.chunks(iq, "variable", seed=i):
                    dem.feed(c)
                dem.flush()
                n_sent = len(sent) // 16
                n_got = len(got[0].voice_frames) // 16 if got else 0
                same = 0
                if got:
                    r, s = got[0].voice_frames, sent
                    same = sum(1 for k in range(min(len(r), len(s)) // 16) if r[16 * k:16 * k + 16] == s[16 * k:16 * k + 16])
                st = dem.voice_stats[-1] if dem.voice_stats else {}
                self.rows.append({"t": round(time.time()), "dir": d, "frames_sent": n_sent, "frames_heard": n_got,
                                  "frames_intact": same, "frames_missing_reported": st.get("frames_missing"),
                                  "corrupted_trusted": max(0, n_got - same), "dropout_injected": bool(drop),
                                  "delivered": bool(got), "ogg": bool(got and g.voice.audio(g.voice.inbound(got[0])["id"])[0][:4] == b"OggS")
                                  if d == "field->gw" else None})
        except Exception as e:  # noqa: BLE001 - reported
            self.err = repr(e)


class MemDetail:
    """Memory attribution, sampled with the run. Separates (a) the HARNESS's own growing lists, (b) the Gateway's tables and queues,
    (c) Python object growth by type (gc), (d) tracemalloc growth by source line against a baseline taken after warm-up."""

    def __init__(self, r):
        import tracemalloc
        self.r, self.base_tm, self.base_types, self.n = r, None, None, 0
        tracemalloc.start(8)

    def types(self):
        import collections
        c = collections.Counter(type(o).__name__ for o in gc.get_objects())
        return c

    def sample(self, now, gw_msgs, fw_msgs, samples, events):
        import tracemalloc
        r = self.r
        gc.collect()
        self.n += 1
        db = r.gw.db
        tables = {}
        for t in ("messages", "positions", "events", "voice", "log"):
            try:
                tables[t] = db.one(f"SELECT COUNT(*) AS n FROM {t}")["n"]
            except Exception:  # noqa: BLE001
                pass
        if self.base_tm is None and now > 120:                     # baseline after warm-up (2 min)
            self.base_tm = tracemalloc.take_snapshot()
            self.base_types = self.types()
        out = {"harness": {"air_out": len(r.air_out), "air_in": len(r.air_in), "host_tx_log": len(r.host_tx_log), "gw_msgs": len(gw_msgs),
                           "fw_msgs": len(fw_msgs), "samples": len(samples), "events": len(events)},
               "gateway": {"db_rows": tables, "responder_pending": r.gw.reliable.responder.info()["pending"],
                           "threads": threading.active_count(), "tasks": len(asyncio.all_tasks())},
               "py": {"gc_objects": len(gc.get_objects()), "tracemalloc_mb": round(tracemalloc.get_traced_memory()[0] / 1e6, 2)}}
        if self.base_tm is not None and self.n % 10 == 0:
            top = tracemalloc.take_snapshot().compare_to(self.base_tm, "lineno")[:6]
            out["tracemalloc_top_growth"] = [{"where": str(t.traceback[0]).replace(os.path.dirname(os.path.dirname(__file__)), ""), "kb": round(t.size_diff / 1024, 1), "count": t.count_diff} for t in top]
            cur = self.types()
            out["type_growth"] = [[k, v - self.base_types.get(k, 0)] for k, v in sorted(cur.items(), key=lambda kv: kv[1] - self.base_types.get(kv[0], 0), reverse=True)[:8]]
        return out


async def main_async(a):
    from m17link_si import world
    world.setup_paths(a.tree)
    from m17link_si.port import GW_CALL, FW_CALL, PathB, addr
    from m17link_vgw.radio.base import RxFrame
    stress = a.mode == "stress"
    tmp = tempfile.mkdtemp(prefix="si-endurance-")
    rnd = random.Random(5)
    radio = {"max_tx_per_hour": 3600, "max_airtime_s_per_hour": 3600, "min_tx_gap_s": 0.1} if stress else {}
    from m17link_si.pathb_helpers import REL
    messaging = {} if a.default_config else dict(REL)   # the SUPPORTED reliable DM32 configuration (G-5), unless --default-config
    K = 20.0 if stress else 1.0
    if a.idle_status is not None:
        radio = dict(radio) | {"dm32": {"idle_status_interval_s": a.idle_status}}           # WORKAROUND measurement only
    r = PathB(tmp, K=K, radio=radio, messaging=messaging)
    r.loss = {"to_field": a.loss, "to_gw": a.loss}                 # random loss per aired packet, each direction
    await r.start()
    t0 = time.monotonic()
    # the simulated operator: confirms the keypad prompt only while present and the session is armed
    op = {"present": True, "confirms": 0, "prompts_unanswered": 0}

    async def operator():
        while True:
            await asyncio.sleep(0.2)
            if r.port.confirm_pending():
                if op["present"]:
                    r.port.operator_confirm(True)
                    op["confirms"] += 1
    optask = asyncio.create_task(operator())
    while r.be.state != "connected" and time.monotonic() - t0 < 15:
        await asyncio.sleep(0.1)
    r.gw.arm_tx("endurance")
    voice = None
    if not stress and a.voice_every > 0:
        voice = Voice(tmp, a.voice_every, clean=a.profile == "clean")
        voice.th.start()

    out = {"mode": a.mode, "duration_s_requested": a.duration, "firmware_clock_x": K,
           "limits": ("ALL UNCHANGED (hourly TX budget, airtime budget, min TX gap, retry back-off, arming, operator confirm)"
                      if not stress else
                      "SIMULATION-ONLY: firmware clock x20, hourly TX and airtime budgets at the configuration maximum (3600), min TX gap 0.1 s, "
                      "texts every 3 s, 5 % random air loss per packet; retry back-off unchanged (1 s is the config minimum); arming, operator confirm and session gates stay on"),
           "tree": a.tree}
    gw_msgs, fw_msgs = [], []      # (created_t, gateway message id) / (created_t, wire token)
    lat_gw, lat_fw = [], []
    samples, gate = [], {"queued_without_arm": 0, "wait_reasons": {}}
    q_max = 0
    events = []
    n_gps = 0
    seen_in = []
    next_gw_text = next_fw_text = next_gps = 3.0
    next_sample = 0.0
    next_restart = a.restart_every
    next_cable = a.cable_every
    next_radio = a.radio_every
    last_rank, regressions, f_last = {}, [], {}
    memdetail = MemDetail(r) if a.memory_detail else None
    why_hist = {}
    refusals, acc = {}, {"scheduled": 0, "sent": 0, "refused": 0, "gave_up": 0, "coalesced": 0}

    def observe():                                   # passive pass-through: same call, same answer, logged
        sch = r.gw.scheduler
        orig = sch.check

        def logged(channel=False):
            d = orig(channel)
            if channel and not d.allowed:
                refusals[d.reason or "?"] = refusals.get(d.reason or "?", 0) + 1
            return d
        sch.check = logged
    observe()
    cpu0, cpu_last, t_last = cpu_s(), cpu_s(), time.monotonic()
    gc.collect()
    rss0 = rss_mb()
    gw_period = 3.0 if stress else a.text_every
    pending_after_restart = []
    cable_down_until = 0.0
    try:
        while True:
            now = time.monotonic() - t0
            if now >= a.duration:
                break
            # --- Gateway -> handheld text (Hebrew and Latin alternating)
            if now >= next_gw_text:
                next_gw_text += gw_period
                txt = ("שלום מהרכב %d" if len(gw_msgs) % 2 == 0 else "vehicle msg %d") % len(gw_msgs)
                m = r.gw.messages.create(FW_CALL, txt, origin="web")
                gw_msgs.append([now, m["id"], None, txt])
            # --- handheld -> Gateway text
            if now >= next_fw_text:
                next_fw_text += gw_period
                r.field.set_now(r.vnow())
                txt = ("שלום מהשטח %d" if len(fw_msgs) % 2 == 0 else "field msg %d") % len(fw_msgs)
                tok = r.field.send_text(addr(GW_CALL), txt)
                fw_msgs.append([now, tok, None, txt])
            # --- GPS from the handheld while messages are pending
            if now >= next_gps:
                next_gps += 5.0 if stress else a.gps_every
                await r.gw._dispatch(RxFrame("location", FW_CALL, location={"lat": 31.9 + n_gps * 1e-5, "lon": 35.0, "fix_valid": True,
                                                                           "fix_time": time.time(), "protocol": "test"},
                                             rx_time=time.time(), simulated=True, raw_id=f"gps{n_gps}"))
                n_gps += 1
            # --- disturbances (normal mode)
            if next_restart and now >= next_restart:
                next_restart += a.restart_every
                m = r.gw.messages.create(FW_CALL, "pending over restart", origin="web")
                gw_msgs.append([now, m["id"], None, "pending over restart"])
                t_r = time.monotonic()
                for k_ in acc:
                    acc[k_] += r.gw.reliable.responder.counters.get(k_, 0)
                await r.restart_gateway()
                observe()
                r.gw.arm_tx("after restart")
                held = r.gw.db.one("SELECT COUNT(*) AS n FROM messages WHERE held=1")["n"]
                gate["held_after_restart"] = gate.get("held_after_restart", 0) + held
                await asyncio.sleep(3.0)
                still = r.gw.db.one("SELECT COUNT(*) AS n FROM messages WHERE held=1 AND state='QUEUED'")["n"]
                gate["held_not_sent_before_operator_release"] = gate.get("held_not_sent_before_operator_release", 0) + still
                r.gw.messages.release(by="operator (endurance)")                # the operator releases what the restart held
                events.append({"t": round(now, 1), "event": "gateway_restart", "restart_s": round(time.monotonic() - t_r, 2)})
                pending_after_restart.append((now, m["id"]))
            if next_cable and now >= next_cable:
                next_cable += a.cable_every
                r.cable = False
                cable_down_until = now + 20.0
                events.append({"t": round(now, 1), "event": "cable_unplugged"})
            if cable_down_until and now >= cable_down_until:
                cable_down_until = 0.0
                r.cable = True
                events.append({"t": round(now, 1), "event": "cable_replugged (no automatic re-arm)"})
                await asyncio.sleep(2.0)
                gate["after_replug_armed_without_operator"] = bool(r.gw.tx_armed()) if hasattr(r.gw, "tx_armed") else None
                r.gw.arm_tx("after replug")
            if next_radio and now >= next_radio:
                next_radio += a.radio_every
                r.restart_radio()
                events.append({"t": round(now, 1), "event": "radio_rebooted"})
                await asyncio.sleep(2.0)
                r.gw.arm_tx("after radio reboot")
            # --- resolution tracking
            for lst, lat, getter in ((gw_msgs, lat_gw, lambda mid: r.gw.messages.get(mid)["state"]),):
                for row in lst:
                    if row[2] is None:
                        s = getter(row[1])
                        if s in ("ACKNOWLEDGED", "FAILED", "EXPIRED", "CANCELLED", "DELIVERY_UNKNOWN"):
                            row[2] = (s, now - row[0])
                        elif s == "TRANSMITTED" and r.gw.messages.get(row[1])["evidence"].get("delivery") in ("receipt_missing", "receipt_unknown"):
                            row[2] = ("TRANSMITTED/" + r.gw.messages.get(row[1])["evidence"]["delivery"], now - row[0])
            ls = r.field.sent()
            for row in gw_msgs:                                          # delivery-state regression: a success state must never be lost
                st_ = r.gw.messages.get(row[1])["state"]
                if last_rank.get(row[1]) == "ACKNOWLEDGED" and st_ != "ACKNOWLEDGED":
                    regressions.append(("gateway", row[1], st_))
                if st_ == "ACKNOWLEDGED":
                    last_rank[row[1]] = st_
            for x in ls:
                if f_last.get(x["local"]) == "DELIVERED" and x["state"] != "DELIVERED":
                    regressions.append(("handheld", x["local"], x["state"]))
                if x["state"] == "DELIVERED":
                    f_last[x["local"]] = "DELIVERED"
            for row in fw_msgs:
                if row[2] is None:
                    for x in ls:
                        if x["local"] == row[1] and x["state"] in ("DELIVERED", "UNKNOWN", "FAILED"):
                            row[2] = (x["state"], now - row[0])
            ow = r.be.capabilities().reliable_owner                      # why the Gateway did / did not own receipts, per 0.25 s tick
            k_ = f"{ow}: {(getattr(r.be, '_role_why', '') or '')[:80]}"
            why_hist[k_] = why_hist.get(k_, 0) + 1
            # --- sampling
            if now >= next_sample:
                next_sample += a.sample_every
                qd = r.gw.db.one("SELECT COUNT(*) AS n FROM messages WHERE state IN ('QUEUED','TRANSMITTING')")["n"]
                q_max = max(q_max, qd)
                wr = str(r.gw.messages.wait_reason or "")
                gate["wait_reasons"][wr] = gate["wait_reasons"].get(wr, 0) + 1
                tn, cn = time.monotonic(), cpu_s()
                samples.append({"t": round(now), "rss_mb": round(rss_mb(), 1), "cpu_pct": round(100 * (cn - cpu_last) / max(1e-6, tn - t_last), 1),
                                "queued": qd, "fw_sent_table": len(ls), "fw_inbox": len(r.field.inbox()),
                                "owner": r.be.capabilities().reliable_owner, "host_role": r.port.host_role()})
                cpu_last, t_last = cn, tn
                if memdetail:
                    samples[-1]["mem"] = memdetail.sample(now, gw_msgs, fw_msgs, samples, events)
            await asyncio.sleep(0.25)
        # drain: let the last messages finish (up to 70 s real time; stress 10 s)
        end = time.monotonic() + (10 if stress else 70)
        while time.monotonic() < end:
            await asyncio.sleep(0.5)
        for row in gw_msgs:
            if row[2] is None:
                m = r.gw.messages.get(row[1])
                row[2] = (m["state"] + ("/" + str(m["evidence"].get("delivery")) if m["evidence"].get("delivery") else ""), None)
        ls = r.field.sent()
        for row in fw_msgs:
            if row[2] is None:
                for x in ls:
                    if x["local"] == row[1]:
                        row[2] = (x["state"] + "/unresolved_at_end", None)
    finally:
        optask.cancel()
        if voice:
            voice.stop_evt.set()
            voice.th.join(timeout=30)
    # ---- report
    def summarize(rows):
        ok = [x for x in rows if x[2] and x[2][0] in ("ACKNOWLEDGED", "DELIVERED")]
        lat = [x[2][1] for x in ok if x[2][1] is not None]
        states = {}
        for x in rows:
            k = x[2][0] if x[2] else "UNRESOLVED"
            states[k] = states.get(k, 0) + 1
        return {"messages": len(rows), "delivered": len(ok), "delivery_ratio": round(len(ok) / max(1, len(rows)), 4), "states": states,
                "ack_latency_s": {"p50": pct(lat, 50), "p95": pct(lat, 95), "p99": pct(lat, 99), "max": pct(lat, 100)}}
    out["gateway_to_handheld"] = summarize(gw_msgs)
    out["handheld_to_gateway"] = summarize(fw_msgs)
    # retries: copies per wire id on air
    def copies(air):
        c = {}
        for dst, typ, data in air:
            if typ == 0 and data and data[:1] == b"\xd1" and len(data) > 5 and data[1] != 6:      # VD texts only, not acks (type 6)
                key = (dst, data[3:5])
                c[key] = c.get(key, 0) + 1
        return c
    cg = copies(r.air_out)
    out["retries"] = {"gateway_text_copies_histogram": {str(k): list(cg.values()).count(k) for k in sorted(set(cg.values()))},
                      "max_copies_of_one_wire_id": max(cg.values()) if cg else 0,
                      "firmware_retries": r.field.counter("retries"), "firmware_late_acks": r.field.counter("late_acks"),
                      "firmware_dup_reacked": r.field.counter("dup_reacked"), "firmware_ack_host_owned": r.field.counter("ack_host_owned")}
    ins = [m["text"] for m in r.gw.messages.list(direction="in")]
    inbox = [t for t, _ in r.field.inbox()]
    out["duplicate_presentations"] = {"gateway_inbound_texts": len(ins), "gateway_inbound_duplicates": len(ins) - len(set(ins)),
                                      "handheld_inbox_len": len(inbox), "handheld_inbox_duplicates": len(inbox) - len(set(inbox)),
                                      "note": "the handheld inbox ring holds at most 12; the Gateway list is unbounded"}
    out["queue_depth"] = {"max_queued_or_transmitting": q_max,
                          "firmware_sent_table_max": max((s["fw_sent_table"] for s in samples), default=0)}
    out["air_loss_injected"] = {"probability_per_packet_each_direction": a.loss, "packets_lost_to_field": r.lost["to_field"],
                                "packets_lost_to_gateway": r.lost["to_gw"]}
    resp_now = r.gw.reliable.responder.counters
    out["receipts_by_gateway"] = {k_: acc[k_] + resp_now.get(k_, 0) for k_ in acc} | {"gate_refusals_by_reason": refusals}
    out["owner_reason_ticks_0_25s"] = dict(sorted(why_hist.items(), key=lambda kv: -kv[1]))
    out["delivery_state_regressions"] = {"count": len(regressions), "examples": regressions[:5]}
    ht = r.host_tx_log
    out["unauthorized_tx"] = {"host_tx_packets": len(ht), "while_not_armed": sum(1 for _, ar in ht if not ar)}
    out["gps_updates_injected"] = n_gps
    out["gps_positions_stored"] = r.gw.db.one("SELECT COUNT(*) AS n FROM positions WHERE station_id=?", (FW_CALL,))["n"]
    out["resources"] = {"rss_mb_start": round(rss0, 1), "rss_mb_end": round(rss_mb(), 1),
                        "rss_mb_max": max((s["rss_mb"] for s in samples), default=None),
                        "rss_growth_second_half_mb": round((samples[-1]["rss_mb"] - samples[len(samples) // 2]["rss_mb"]) if len(samples) > 4 else 0, 1),
                        "cpu_pct_mean": round(statistics.mean(s["cpu_pct"] for s in samples), 1) if samples else None,
                        "cpu_pct_max": max((s["cpu_pct"] for s in samples), default=None),
                        "cpu_s_total": round(cpu_s() - cpu0, 1)}
    def tgt(name, ok, value, want):
        return {"target": name, "met": bool(ok), "value": value, "want": want}
    g2h, h2g = out["gateway_to_handheld"], out["handheld_to_gateway"]
    rg = out["receipts_by_gateway"]
    stale = sum(v for k_, v in refusals.items() if "stale" in k_)
    out["targets_clean_channel"] = {"applies_to_profile": "clean", "profile": a.profile, "results": [
        tgt("100% Gateway->handheld delivery", g2h["delivery_ratio"] == 1.0, g2h["delivery_ratio"], 1.0),
        tgt("100% handheld->Gateway delivery", h2g["delivery_ratio"] == 1.0, h2g["delivery_ratio"], 1.0),
        tgt("0 duplicate presentations", out["duplicate_presentations"]["gateway_inbound_duplicates"] == 0 and out["duplicate_presentations"]["handheld_inbox_duplicates"] == 0,
            [out["duplicate_presentations"]["gateway_inbound_duplicates"], out["duplicate_presentations"]["handheld_inbox_duplicates"]], 0),
        tgt("0 delivery-state regressions", not regressions, len(regressions), 0),
        tgt("0 receipts lost to stale status handling", stale == 0 and rg["refused"] == 0 and rg["gave_up"] == 0, {"channel_stale_refusals": stale, "refused": rg["refused"], "gave_up": rg["gave_up"]}, 0),
        tgt("ACK latency p50 <= 2 s (both directions)", all((x["ack_latency_s"]["p50"] or 1e9) <= 2 for x in (g2h, h2g)), [g2h["ack_latency_s"]["p50"], h2g["ack_latency_s"]["p50"]], 2),
        tgt("ACK latency p95 <= 5 s", all((x["ack_latency_s"]["p95"] or 1e9) <= 5 for x in (g2h, h2g)), [g2h["ack_latency_s"]["p95"], h2g["ack_latency_s"]["p95"]], 5),
        tgt("ACK latency p99 <= 10 s", all((x["ack_latency_s"]["p99"] or 1e9) <= 10 for x in (g2h, h2g)), [g2h["ack_latency_s"]["p99"], h2g["ack_latency_s"]["p99"]], 10),
        tgt("0 unauthorized transmissions", sum(1 for _, ar in r.host_tx_log if not ar) == 0, sum(1 for _, ar in r.host_tx_log if not ar), 0)]}
    out["samples_every_s"] = a.sample_every
    out["samples"] = samples
    out["events"] = events
    out["restart_recovery"] = [{"restart_at_s": t, "message": mid, "final": (r.gw.messages.get(mid)["state"], r.gw.messages.get(mid)["evidence"].get("delivery"))}
                               for t, mid in pending_after_restart]
    out["safety_gate"] = {"wait_reasons_sampled": gate["wait_reasons"], "operator_confirmations_given": op["confirms"],
                          "firmware_tx_refused_radio": r.port.counter("tx_refused_radio"), "firmware_protocol_violations": r.port.counter("protocol_violations"),
                          "firmware_no_session_drops": r.port.counter("no_session_drops"),
                          "tx_submitted_to_radio_by_gateway": r.port.counter("tx_submitted"),
                          "tx_without_arming_or_confirmation": sum(1 for _, ar in r.host_tx_log if not ar),
                          "hourly_budget": r.gw.messages.wait_reason if hasattr(r.gw.messages, "wait_reason") else None}
    if voice:
        rows = voice.rows
        infl = [x for x in rows if x["frames_heard"] > x["frames_sent"] + 10]
        rows_ok = [x for x in rows if x not in infl]
        out["voice"] = {"path": "A (Telegram OGG/PTT -> Gateway -> IQ -> SDR modem -> VoiceService), 3200 mode, 22 dB, random CFO, 30 % with a 60 ms dropout",
                        "calls": len(rows), "delivered": sum(1 for x in rows if x["delivered"]), "error": voice.err,
                        "calls_with_inflated_duration_G6": len(infl), "inflated_calls": [{k: x[k] for k in ("dir", "frames_sent", "frames_heard")} for x in infl],
                        "frames_sent_excluding_inflated": sum(x["frames_sent"] for x in rows_ok), "frames_heard_excluding_inflated": sum(x["frames_heard"] for x in rows_ok),
                        "frames_lost_excluding_inflated": sum(max(0, x["frames_sent"] - x["frames_heard"]) for x in rows_ok),
                        "frames_missing_reported_excluding_inflated": sum((x["frames_missing_reported"] or 0) for x in rows_ok),
                        "corrupted_but_trusted_frames_excluding_inflated": sum(x["corrupted_trusted"] for x in rows_ok),
                        "rows": rows}
    await r.stop()
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tree", required=True)
    p.add_argument("--mode", choices=["normal", "stress"], default="normal")
    p.add_argument("--duration", type=float, default=1860.0)
    p.add_argument("--text-every", type=float, default=60.0)
    p.add_argument("--gps-every", type=float, default=30.0)
    p.add_argument("--voice-every", type=float, default=150.0)
    p.add_argument("--restart-every", type=float, default=420.0)
    p.add_argument("--cable-every", type=float, default=700.0)
    p.add_argument("--radio-every", type=float, default=1000.0)
    p.add_argument("--sample-every", type=float, default=30.0)
    p.add_argument("--loss", type=float, default=-1.0, help="random air loss per packet and direction (default 2 %% normal, 5 %% stress)")
    p.add_argument("--default-config", action="store_true", help="run with the default (reliable messaging OFF) configuration")
    p.add_argument("--profile", choices=["impaired", "clean"], default="impaired", help="clean: no air loss, no restarts/cable/radio faults, no voice dropouts")
    p.add_argument("--memory-detail", action="store_true", help="tracemalloc + object-type counts + table/queue sizes at every sample")
    p.add_argument("--idle-status", type=float, default=None, help="WORKAROUND measurement: radio.dm32.idle_status_interval_s (default: the product default)")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    if a.loss < 0:
        a.loss = 0.05 if a.mode == "stress" else 0.02
    if a.profile == "clean":
        a.loss, a.restart_every, a.cable_every, a.radio_every = 0.0, 0, 0, 0
    if a.mode == "stress":
        a.restart_every, a.cable_every, a.radio_every, a.sample_every = 60.0, 0, 0, 10.0
    os.environ["SI_TREE"] = a.tree
    res = asyncio.run(main_async(a))
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in res.items() if k not in ("samples", "voice")}, indent=1, ensure_ascii=False)[:4000])


if __name__ == "__main__":
    main()
