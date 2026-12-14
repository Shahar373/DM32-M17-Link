# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Offline regression campaigns (Phase 12.4, docs/phase12/REGRESSION_CAMPAIGN.md): SYNTHETIC transmissions in the
DM32's message formats, decoded by the real receiver, compared byte for byte with what was "sent".

  clean       N messages (default 100: 25 English, 25 Hebrew, 20 mixed, 10 numeric, 10 punctuation, 10 at the
              length boundaries), clean channel. Acceptance: every message once, byte-exact, in order, nothing else.
  impairment  the same kind of messages under one impairment at several levels (noise, weak, cfo, clip, gaps,
              bursts): measured, no acceptance line. A level where messages are lost is a finding, not a failure.
  endurance   noise only for N simulated minutes: no message may come out. Candidate counts are reported.

Everything is generated from fixed seeds, so a run repeats exactly. Nothing is transmitted, and nothing here talks
to Telegram or to a radio. Noise-only and synthetic impairments do not stand for every real-world interference."""
from __future__ import annotations

import hashlib
import os
import statistics
import sys
import time

import numpy as np

from . import synth
from .decoder import Decoder

LABEL = "SYNTHETIC"
RATE, OFFSET = 250_000.0, 50_000.0
BLOCK_S = 0.05                     # IQ arrives in 50 ms blocks, as from SDRconnect
SRC = ["N0CALL", "N0CALL-1", "N1TEST", "N2TEST-5"]     # fixture callsigns only

EN = ["QSL", "Copy that", "Meet at the repeater", "Battery is fine", "On my way home", "Testing one two",
      "Radio check please", "All good here", "Back in ten minutes", "Signal is weak", "Over and out",
      "Lunch at noon", "Heading north now", "Weather is clear", "Antenna works", "Thanks for the report",
      "See you tomorrow", "Packet test OK", "Channel is quiet", "Reading you fine", "Going QRT",
      "Standing by", "Message received", "Check your inbox", "Last test today"]
HE = ["הכול תקין", "שלום עולם", "התקבל", "בדרך", "מה המצב?", "אני מגיע בקרוב", "בדיקת קשר", "נפגש בממסר",
      "הסוללה בסדר", "חוזר הביתה", "האות חלש", "הכול שקט", "תודה על הדיווח", "נתראה מחר", "האנטנה עובדת",
      "יוצא עכשיו", "ממתין לתשובה", "קיבלתי", "מזג האוויר נאה", "שידור אחרון", "בודק שוב", "מוכן",
      "תשובה בקרוב", "ההודעה הגיעה", "סיום בדיקה"]
MIXED = ["QSL מ-N0CALL", "בדיקה TEST", "Hello שלום", "M17 עובד", "ממסר 438.500", "DM32 תקין", "SMS בעברית",
         "שלום from N1TEST", "PTT עכשיו", "GPS כבוי", "Packet מספר 3", "RSSI טוב", "בדיקת M17 OK",
         "קשר via M17", "Telegram מחובר", "VHF ו-UHF", "CAN 0 בסדר", "הודעה A1", "Test בבוקר", "סוף test"]
NUMERIC = ["0", "1", "42", "123456", "3.14159", "-17", "438500000", "2026", "0000", "99999999"]
PUNCT = ["!", "?!", "...", "(ok)", "[1/2]", "a,b;c:d", "#73", "@ALL?", "50%", "\"quoted\""]


def boundary_set(limit: int = 80) -> list[str]:
    """Texts at the firmware's message size limits (M17L_MSGR_TEXT = 80 bytes of UTF-8 by default)."""
    he = "אבגדהוזחטיכלמנסעפצקרשת"
    out = ["A", "א", "x" * (limit - 1), "x" * limit, (he * 4)[:limit // 2], (he * 4)[:limit // 2 - 1] + "z",
           "Z" + (he * 4)[:(limit - 1) // 2], "9" * limit, ("ab " * 30)[:limit - 1].rstrip() + "!", " lead and trail "]
    for t in out:
        assert 0 < len(t.encode("utf-8")) <= limit, t
    return out


def clean_set(count: int = 100) -> list[dict]:
    base = EN + HE + MIXED + NUMERIC + PUNCT + boundary_set()
    texts = (base * ((count + len(base) - 1) // len(base)))[:count]
    if count > len(base):        # longer runs: number the repeats so every text stays unique
        texts = [t if i < len(base) else f"{t} #{i // len(base)}" for i, t in enumerate(texts)]
    kinds = ["sms", "vd_packet"]
    return [{"kind": kinds[i % 2], "text": t, "src": SRC[i % len(SRC)], "dst": "@ALL" if i % 2 == 0 else "N0PEER",
             "msg_id": 1 + i} for i, t in enumerate(texts)]


def _rss_mb() -> float | None:
    try:
        import resource
        r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(r / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)
    except ImportError:      # Windows: no resource module; psutil if present
        try:
            import psutil
            return round(psutil.Process(os.getpid()).memory_info().peak_wset / 1e6, 1)
        except Exception:
            return None


def _pct(v: list[float], p: float) -> float | None:
    return round(float(np.percentile(v, p)), 2) if v else None


def run_items(items: list[dict], *, seed: int = 1, chunk: int = 10, rate: float = RATE, offset: float = OFFSET,
              amplitude: float = 0.3, noise: float = 0.003, cfo_hz: float = 0.0, gap_s: float = 0.4,
              transform=None) -> dict:
    """Decode the items as one continuous receive session (one decoder, IQ in 50 ms blocks), in chunks of `chunk`
    transmissions so memory stays bounded. transform(z, rng) may impair each chunk's IQ."""
    got: list = []
    t_cb: list[float] = []
    d = Decoder(rate, offset, label=LABEL, on_message=lambda m: (got.append(m), t_cb.append(time.perf_counter())))
    blk = int(rate * BLOCK_S)
    lat_ms: list[float] = []
    rng = np.random.default_rng(seed)
    cpu0, wall0 = time.process_time(), time.perf_counter()
    iq_s = dec_s = dec_cpu = 0.0
    for c in range(0, len(items), chunk):
        z = synth.scene(items[c:c + chunk], rate, offset, amplitude=amplitude, noise=noise, gap_s=gap_s,
                        seed=seed * 1000 + c, cfo_hz=cfo_hz)
        if transform is not None:
            z = transform(z, rng)
        iq_s += len(z) / rate
        for i in range(0, len(z), blk):
            n0 = len(got)
            c0 = time.process_time()
            t = time.perf_counter()
            d.feed(z[i:i + blk])
            dec_s += time.perf_counter() - t
            dec_cpu += time.process_time() - c0
            # a message is out at the end of the block that completed it: the wait for that block (half a block on
            # average, BLOCK_S at most) plus the time the decoder took
            for k in range(n0, len(got)):
                lat_ms.append((t_cb[k] - t) * 1000 + BLOCK_S * 1000)
    d.flush()
    wall, cpu = time.perf_counter() - wall0, time.process_time() - cpu0
    # wall_s and cpu_s: the decoder alone (feed calls); total_*: with the synthesis of the IQ
    return {"messages": got, "stages": dict(d.stages.c), "summary": d.stages.summary(), "iq_seconds": iq_s,
            "wall_s": dec_s, "cpu_s": dec_cpu, "total_wall_s": wall, "total_cpu_s": cpu, "latency_ms": lat_ms}


def compare(items: list[dict], got: list) -> dict:
    want = [it["text"].encode("utf-8") for it in items]
    have = [m.text.encode("utf-8") for m in got]
    seen: dict[bytes, int] = {}
    for h in have:
        seen[h] = seen.get(h, 0) + 1
    dups = sorted(k.decode("utf-8") for k, n in seen.items() if n > 1)
    wset = set(want)
    return {"expected": len(want), "received": len(have),
            "correct": sum(1 for w in want if w in seen),
            "byte_exact_in_order": have == want,
            "missing": [w.decode("utf-8") for w in want if w not in seen],
            "unexpected": [h.decode("utf-8") for h in have if h not in wset],
            "duplicates": dups,
            "source_ok": all(m.src == it["src"] for m, it in zip(got, items)) if have == want else None}


def metrics(r: dict) -> dict:
    lat = r["latency_ms"]
    return {"iq_seconds": round(r["iq_seconds"], 1), "wall_seconds": round(r["wall_s"], 2),
            "decoder_seconds": round(r["wall_s"], 2),
            "x_realtime": round(r["iq_seconds"] / r["wall_s"], 1) if r["wall_s"] else None,
            "cpu_percent_of_one_core": round(100 * r["cpu_s"] / r["iq_seconds"], 1) if r["iq_seconds"] else None,
            "peak_rss_mb": _rss_mb(),
            "messages_per_minute_of_iq": round(len(r["messages"]) * 60 / r["iq_seconds"], 1) if r["iq_seconds"] else 0,
            "latency_ms": {"p50": _pct(lat, 50), "p95": _pct(lat, 95), "p99": _pct(lat, 99),
                           "note": "end of the completing 50 ms block to the message callback, plus one block"}}


def clean(count: int = 100, seed: int = 1) -> dict:
    items = clean_set(count)
    r = run_items(items, seed=seed)
    cmp_ = compare(items, r["messages"])
    accept = cmp_["byte_exact_in_order"] and not cmp_["duplicates"] and not cmp_["unexpected"] and \
        cmp_["correct"] == count
    h = hashlib.sha256("\n".join(it["text"] for it in items).encode("utf-8")).hexdigest()[:16]
    return {"campaign": "clean", "label": LABEL, "seed": seed, "count": count, "set_sha256_16": h,
            "composition": {"english": 25, "hebrew": 25, "mixed": 20, "numeric": 10, "punctuation": 10,
                            "boundary_length": 10} if count == 100 else None,
            "result": cmp_, "accepted": accept, "metrics": metrics(r), "counters": r["summary"]}


# impairment name -> list of (level label, run_items keyword arguments)
def _gaps(frac):
    def f(z, rng):
        z = z.copy()
        n = int(len(z) * frac / 100 / 200)    # frac % of the samples dropped, in 200-sample holes, zero-filled
        for s in rng.integers(0, len(z) - 200, n):
            z[s:s + 200] = 0
        return z
    return f


def _bursts(rate_per_s, amp):
    def f(z, rng):
        z = z.copy()
        n = int(len(z) / RATE * rate_per_s)
        for s in rng.integers(0, len(z) - 2500, n):      # 10 ms bursts of strong wideband noise
            z[s:s + 2500] += (rng.normal(0, amp, 2500) + 1j * rng.normal(0, amp, 2500)).astype(np.complex64)
        return z
    return f


IMPAIRMENTS = {
    "noise": [(f"noise {n}", {"noise": n}) for n in (0.003, 0.01, 0.03, 0.06, 0.1)],
    "weak": [(f"amplitude {a}", {"amplitude": a, "noise": 0.006}) for a in (0.1, 0.03, 0.015, 0.008, 0.004)],
    "cfo": [(f"cfo {c:+.0f} Hz", {"cfo_hz": c}) for c in (-6000, -3000, -1000, 1000, 3000, 6000)],
    "clip": [(f"amplitude {a} (clipped at int16)", {"amplitude": a, "transform": lambda z, rng: synth.from_int16(
        synth.to_int16(z))}) for a in (1.0, 2.5, 5.0)],
    "gaps": [(f"{p} % samples lost", {"transform": _gaps(p)}) for p in (0.1, 0.5, 2.0)],
    "bursts": [(f"{r}/s bursts", {"transform": _bursts(r, 0.5)}) for r in (0.5, 2.0, 5.0)],
}


def impairment(name: str, count: int = 20, seed: int = 2) -> dict:
    items = clean_set(count)
    rows = []
    for label, kw in IMPAIRMENTS[name]:
        r = run_items(items, seed=seed, **kw)
        c = compare(items, r["messages"])
        rows.append({"level": label, "correct": c["correct"], "of": count, "unexpected": len(c["unexpected"]),
                     "duplicates": len(c["duplicates"]), "candidates": r["summary"]["candidates"],
                     "crc_fail": r["stages"]["crc_fail"], "metrics": metrics(r)})
    return {"campaign": f"impairment:{name}", "label": LABEL, "seed": seed, "count": count, "levels": rows,
            "note": "Synthetic impairment. Losses at a level are findings, not test failures. A wrong or invented "
                    "message (unexpected) would be a defect."}


def endurance(minutes: float = 60.0, seed: int = 3, noise: float = 0.05, rate: float = RATE) -> dict:
    """Noise only, generated block by block (bounded memory). No message may come out."""
    got: list = []
    d = Decoder(rate, OFFSET, label=LABEL, on_message=got.append)
    rng = np.random.default_rng(seed)
    blk = int(rate * 1.0)
    total = int(minutes * 60)
    cpu0, wall0 = time.process_time(), time.perf_counter()
    for _ in range(total):
        z = (rng.normal(0, noise, blk) + 1j * rng.normal(0, noise, blk)).astype(np.complex64)
        for i in range(0, blk, int(rate * BLOCK_S)):
            d.feed(z[i:i + int(rate * BLOCK_S)])
    d.flush()
    wall, cpu = time.perf_counter() - wall0, time.process_time() - cpu0
    s = d.stages.summary()
    return {"campaign": "endurance:noise_only", "label": LABEL, "seed": seed, "simulated_minutes": minutes,
            "noise_sigma": noise, "messages": len(got), "accepted": len(got) == 0,
            "candidates": s["candidates"], "rejected": {k: v for k, v in s["rejected"].items() if k != "reasons"},
            "x_realtime": round(total / wall, 1), "cpu_percent_of_one_core": round(100 * cpu / total, 1),
            "peak_rss_mb": _rss_mb(),
            "note": "Gaussian noise only. This does not represent every real interference condition."}



def mock_chat(count: int = 100) -> dict:
    """The clean set through the whole receive chain the live receiver uses (ReceiverRun: decoder, filters, the
    Telegram bridge) into the offline MockBotApi. Never contacts Telegram. Checks what reached the mock chat: every
    text once, byte-exact, in order."""
    from . import config as C
    from .runner import ReceiverRun
    from .sources import SyntheticSource
    from .telegram import MockBotApi
    items = clean_set(count)
    cfg = C.Config()
    cfg.receiver.channel_hz, cfg.receiver.sample_rate, cfg.receiver.lo_offset_hz = 433_475_000.0, RATE, OFFSET
    cfg.filters.allowed_sources = list(SRC)
    cfg.telegram.enabled, cfg.telegram.chat_id, cfg.telegram.token_file = True, 12345, "(mock)"
    api = MockBotApi(chat_ids=[12345])
    src = SyntheticSource(items, rate=RATE, offset_hz=OFFSET, centre_hz=433_475_000.0 - OFFSET, realtime=False)
    src.label = LABEL
    run = ReceiverRun(cfg, src, api)
    t0 = time.perf_counter()
    run.open()
    while run.step(0.5):
        pass
    summary = run.close()
    # the notification's last paragraph is the message text (DETAILED, the default format)
    chat = [s["text"].split("\n\n", 2)[-1] for s in api.sent]
    want = [it["text"] for it in items]
    seen: dict[str, int] = {}
    for t in chat:
        seen[t] = seen.get(t, 0) + 1
    res = {"expected": len(want), "in_chat": len(chat), "correct": sum(1 for w in want if w in seen),
           "byte_exact_in_order": [t.encode("utf-8") for t in chat] == [w.encode("utf-8") for w in want],
           "missing": [w for w in want if w not in seen], "unexpected": [t for t in chat if t not in set(want)],
           "duplicates": sorted(t for t, n in seen.items() if n > 1),
           "not_forwarded": len(summary.get("not_forwarded", []))}
    ok = res["byte_exact_in_order"] and not res["duplicates"] and not res["unexpected"] and res["correct"] == count
    return {"campaign": "mock_chat", "label": LABEL, "seed": "fixed (SyntheticSource)", "count": count, "result": res, "accepted": ok,
            "seconds": round(time.perf_counter() - t0, 1),
            "note": "SYNTHETIC IQ -> ReceiverRun -> Telegram bridge -> MockBotApi (offline). Not the real Telegram."}


def text_report(r: dict) -> str:
    L = [f"Campaign {r['campaign']} ({r['label']}, seed {r['seed']})"]
    if r["campaign"] == "clean":
        c, m = r["result"], r["metrics"]
        L += [f"Sent {c['expected']}, received {c['received']}, correct {c['correct']}, byte-exact in order: "
              f"{c['byte_exact_in_order']}, duplicates {len(c['duplicates'])}, unexpected {len(c['unexpected'])}",
              f"Latency ms p50 {m['latency_ms']['p50']}  p95 {m['latency_ms']['p95']}  p99 {m['latency_ms']['p99']}",
              f"Speed {m['x_realtime']}x real time, CPU {m['cpu_percent_of_one_core']} % of one core, "
              f"peak RSS {m['peak_rss_mb']} MB",
              f"Candidates {r['counters']['candidates']}",
              "RESULT: " + ("PASS" if r["accepted"] else "FAIL")]
        if c["missing"]:
            L.append("Missing: " + "; ".join(c["missing"][:20]))
    elif r["campaign"] == "mock_chat":
        c = r["result"]
        L += [f"Sent {c['expected']}, in the mock chat {c['in_chat']}, correct {c['correct']}, byte-exact in order: "
              f"{c['byte_exact_in_order']}, duplicates {len(c['duplicates'])}, unexpected {len(c['unexpected'])}",
              r["note"], "RESULT: " + ("PASS" if r["accepted"] else "FAIL")]
        if c["missing"]:
            L.append("Missing: " + "; ".join(c["missing"][:20]))
    elif r["campaign"].startswith("impairment"):
        L.append(f"{'level':<34} {'correct':>9} {'unexpected':>11} {'CRC fail':>9}")
        for row in r["levels"]:
            L.append(f"{row['level']:<34} {row['correct']:>4}/{row['of']:<4} {row['unexpected']:>11} "
                     f"{row['crc_fail']:>9}")
        L.append(r["note"])
    else:
        L += [f"{r['simulated_minutes']} simulated minutes of noise: {r['messages']} messages, candidates "
              f"{r['candidates']}, {r['x_realtime']}x real time",
              "RESULT: " + ("PASS" if r["accepted"] else "FAIL"), r["note"]]
    return "\n".join(L)
