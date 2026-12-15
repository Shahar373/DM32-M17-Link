#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 18A.5 capacity model. CALCULATION from the M17P container layout (research/storage/lib/m17s.h) and the
m17m record encodings (m17s_model.c); cross-checked against the C fills in results/capacity_measured.json when that
file exists. Every allocation size is HYPOTHETICAL: no range of the DM-32UV data flash is free today (FLASH_OWNERSHIP.md).

    capacity_model.py [--json OUT] [--measured research/storage/results/capacity_measured.json]
"""
import argparse
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

SIZES_KIB = [16, 32, 64, 128, 256, 512, 1024, 2048, 4096]
VOICE_SECONDS = [5, 10, 15, 30, 60]
CODEC2_1600_BPS = 200          # 1600 bit/s = 200 bytes per second of speech (8 bytes per 40 ms frame)

# --- container constants (m17s.h / m17s.c) ---
SECTOR = 4096
UNIT = 4                       # program unit assumed (the DM-32's driver accepts byte writes; 4 keeps alignment)
SEC_HDR = 24
REC_HDR = 24
BLOB_HDR = 10                  # chunks u16, total u32, crc u32
GC_SECTORS = 2                 # limit = (good sectors - 2) x (sector - data0): one free sector + one of slack
RAM_PER_SECTOR = 12            # m17s_t: 12 B of state per sector
RAM_BASE = 300                 # m17s_t without the sector table (embedded_size.json: 684 B at 32 sectors)

# --- model encodings (m17s_model.c) ---
CALL_TYPICAL = 6               # "4X1ABC"
MSG_FIXED = 7 + 1 + 1          # flags, state, time u32, time_q | peer length | text length
TLV = 6                        # tag, length, u32 (conversation, reply-to, voice id)
SETTINGS_GROUPS = 8            # groups 0..7, each a TLV record of at most 128 B (M17M_SET_MAX)
SETTINGS_TYPICAL = 48          # bytes of one group record in practice
QUICK_REPLIES, QUICK_TYPICAL = 16, 24 * 2       # 16 replies, 24 Hebrew letters each
ALIASES, ALIAS_TYPICAL = 32, CALL_TYPICAL + 1 + 12 * 2   # callsign, length, 12 Hebrew letters
DRAFTS, DRAFT_TYPICAL = 8, MSG_FIXED + CALL_TYPICAL + 80
CONVERSATIONS, CONV_TYPICAL = 32, 4 + 1 + CALL_TYPICAL + 8
META = 4

HEADROOM = 0.10                # keep 10% of the limit unused so the collector never runs at 100% (write amplification)


def up(n, a=UNIT):
    return (n + a - 1) // a * a


def data0():
    return up(REC_HDR)


def rec_size(payload):
    cu = max(4, UNIT)
    return up(REC_HDR) + up(payload) + 2 * cu


def per_sector_room():
    return SECTOR - data0()


def max_payload():
    return (per_sector_room() - rec_size(0)) & ~(UNIT - 1)


def msg_payload(text_bytes, call=CALL_TYPICAL, conv=True, reply=False, voice=False):
    return MSG_FIXED + call + text_bytes + TLV * (conv + reply + voice)


def fit(nbytes_limit, sectors, rsize):
    """How many records of one size fit: by the live-byte limit and by whole records per sector."""
    per = per_sector_room() // rsize
    return max(0, min(nbytes_limit // rsize, (sectors - 1) * per))   # one sector is always kept erased


def voice_bytes(seconds):
    return seconds * CODEC2_1600_BPS


def voice_rec_bytes(seconds):
    b = voice_bytes(seconds)
    mp = max_payload()
    chunks = math.ceil(b / mp)
    last = b - (chunks - 1) * mp
    meta = rec_size(BLOB_HDR + 16 + CALL_TYPICAL)
    return (chunks - 1) * rec_size(mp) + rec_size(last) + meta, chunks


def voice_fit(limit, sectors, seconds):
    """Recordings that fit, appended in order (chunks, then the meta record) like the log does: a record that does
    not fit in the current sector starts the next one; one sector stays erased; live bytes stay under the limit."""
    b = voice_bytes(seconds)
    mp = max_payload()
    chunks = math.ceil(b / mp)
    recs = [rec_size(mp)] * (chunks - 1) + [rec_size(b - (chunks - 1) * mp), rec_size(BLOB_HDR + 16 + CALL_TYPICAL)]
    used_sectors, fill, live, n = 1, 0, 0, 0
    while True:
        us, f = used_sectors, fill
        for r in recs:
            if f + r > per_sector_room():
                us, f = us + 1, 0
            f += r
        if us > sectors - 1 or live + sum(recs) > limit:
            return n
        used_sectors, fill, live, n = us, f, live + sum(recs), n + 1


def fixed_categories(kib=1024):
    """Quotas for the small categories. Below 64 KiB they shrink so messages keep most of the room."""
    small = kib < 64
    rows = [
        ("settings", SETTINGS_GROUPS, rec_size(SETTINGS_TYPICAL)),
        ("quick replies", 8 if small else QUICK_REPLIES, rec_size(QUICK_TYPICAL)),
        ("aliases / favorites", 8 if small else ALIASES, rec_size(ALIAS_TYPICAL)),
        ("drafts", 2 if small else DRAFTS, rec_size(DRAFT_TYPICAL)),
        ("conversations", 8 if small else CONVERSATIONS, rec_size(CONV_TYPICAL)),
        ("meta (id floor)", 1, rec_size(META)),
    ]
    return [{"category": n, "count": c, "record_bytes": r, "bytes": c * r} for n, c, r in rows]


TEXT_CASES = [
    ("short_16B", 16, "16 ASCII characters ('73, see you')"),
    ("typical_48B", 48, "48 ASCII characters"),
    ("hebrew_48ch", 96, "48 Hebrew letters (2 bytes each in UTF-8)"),
    ("phase16_80B", 80, "80 bytes: the Phase 16 limit (M17L_VD_TEXT_MAX)"),
    ("long_160B", 160, "160 bytes: MSG_LONG"),
    ("max_255B", 255, "255 bytes: the model's maximum (M17M_TEXT_MAX)"),
]


def plan(kib, voice_share=None):
    raw = kib * 1024
    sectors = raw // SECTOR
    if sectors < 4:
        return None
    limit = (sectors - GC_SECTORS) * per_sector_room()
    hdrs = sectors * data0()
    gc = GC_SECTORS * per_sector_room()
    fixed = fixed_categories(kib)
    fixed_b = sum(r["bytes"] for r in fixed)
    headroom = int(limit * HEADROOM)
    if voice_share is None:
        voice_share = 0.0 if kib < 128 else 0.25
    rest = max(limit - fixed_b - headroom, 0)
    voice_b = int(rest * voice_share)
    msg_b = rest - voice_b
    msg_sectors = max(int(sectors * msg_b / limit) + GC_SECTORS, GC_SECTORS)  # sector share for packing limits
    voice_sectors = max(int(sectors * voice_b / limit) + GC_SECTORS, GC_SECTORS)
    out = {
        "kib": kib, "raw_bytes": raw, "sectors": sectors,
        "overhead": {"sector_headers": hdrs, "gc_reserve": gc, "fixed_categories": fixed_b, "headroom": headroom,
                     "record_headers_note": "each record costs %d B of header, commit and obsolete units" %
                                            rec_size(0)},
        "limit_bytes": limit, "message_budget": msg_b, "voice_budget": voice_b, "voice_share": voice_share,
        "fixed_categories": fixed, "efficiency_typical": None,
        "messages_if_all_space": {}, "messages_planned": {}, "voice_if_all_space": {}, "voice_planned": {},
        "ram_bytes": RAM_BASE + RAM_PER_SECTOR * sectors,
    }
    for key, tb, _ in TEXT_CASES:
        r = rec_size(msg_payload(tb))
        out["messages_if_all_space"][key] = fit(limit, sectors, r)
        out["messages_planned"][key] = fit(msg_b, msg_sectors, r) if msg_b else 0
    out["efficiency_typical"] = round(48 * out["messages_if_all_space"]["typical_48B"] / raw, 3)
    for s in VOICE_SECONDS:
        out["voice_if_all_space"][str(s)] = voice_fit(limit, sectors, s)
        out["voice_planned"][str(s)] = voice_fit(voice_b, voice_sectors, s) if voice_b else 0
    return out


def record_table():
    rows = []
    for key, tb, desc in TEXT_CASES:
        p = msg_payload(tb)
        rows.append({"case": key, "description": desc, "text_bytes": tb, "payload": p, "record": rec_size(p),
                     "overhead_percent": round(100.0 * (rec_size(p) - tb) / rec_size(p), 1)})
    return rows


def compare_measured(model, measured):
    """Model (all space, no quotas) against the C fill of the same geometry."""
    keymap = {"msg_typical_48B": "typical_48B", "msg_hebrew_48ch": "hebrew_48ch", "msg_80B": "phase16_80B",
              "msg_160B": "long_160B", "msg_255B": "max_255B"}
    rows = []
    for m in measured.get("rows", []):
        p = next((x for x in model if x and x["kib"] == m["kib"]), None)
        if not p:
            continue
        for mk, k in keymap.items():
            rows.append({"kib": m["kib"], "case": k, "model": p["messages_if_all_space"][k], "measured": m[mk]})
        for s, v in m.get("voice_1600", {}).items():
            rows.append({"kib": m["kib"], "case": "voice_%ss" % s, "model": p["voice_if_all_space"][s],
                         "measured": v})
    worst = max((abs(r["model"] - r["measured"]) / max(r["measured"], 1) for r in rows), default=None)
    return {"rows": rows, "worst_relative_difference": worst}


def build(measured_path=None):
    model = [plan(k) for k in SIZES_KIB]
    j = {"schema": "m17link-capacity-model/1",
         "label": "CALCULATION (layout constants) cross-checked by SIMULATION fills; sizes are HYPOTHETICAL",
         "warning": "No range of the DM-32UV data flash is free today; these sizes assume a future allocation",
         "assumptions": {"sector": SECTOR, "program_unit": UNIT, "gc_sectors": GC_SECTORS, "headroom": HEADROOM,
                         "codec2_1600_bytes_per_second": CODEC2_1600_BPS, "typical_callsign": CALL_TYPICAL,
                         "message_tlvs": "conversation id only", "voice_share": "0 below 128 KiB, else 25%",
                         "max_payload": max_payload(), "record_overhead": rec_size(0)},
         "records": record_table(), "plans": model}
    if measured_path and os.path.exists(measured_path) and os.path.getsize(measured_path):
        with open(measured_path, encoding="utf-8") as fh:
            j["cross_check"] = compare_measured(model, json.load(fh))
    return j


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=os.path.join(ROOT, "research", "storage", "results", "capacity_model.json"))
    ap.add_argument("--measured", default=os.path.join(ROOT, "research", "storage", "results",
                                                       "capacity_measured.json"))
    a = ap.parse_args()
    j = build(a.measured)
    with open(a.json, "w", encoding="utf-8") as fh:
        json.dump(j, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print("record sizes: " + ", ".join("%s %d B" % (r["case"], r["record"]) for r in j["records"]))
    for p in j["plans"]:
        print("%5d KiB: limit %7d, typical %6d (planned %6d), Hebrew %6d, 255 B %5d, voice 60 s %3d (planned %3d), "
              "RAM %d B" % (p["kib"], p["limit_bytes"], p["messages_if_all_space"]["typical_48B"],
                            p["messages_planned"]["typical_48B"], p["messages_if_all_space"]["hebrew_48ch"],
                            p["messages_if_all_space"]["max_255B"], p["voice_if_all_space"]["60"],
                            p["voice_planned"]["60"], p["ram_bytes"]))
    if "cross_check" in j:
        print("cross-check worst relative difference: %.3f" % j["cross_check"]["worst_relative_difference"])


if __name__ == "__main__":
    main()
