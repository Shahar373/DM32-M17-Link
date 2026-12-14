#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Memory probe for the receive path (docs/home-station/PERFORMANCE.md): the SDR receiver's make_source +
ReceiverRun on the SYNTHETIC source, unpaced, with tracemalloc; prints RSS and the traced Python heap after warm-up
and at the end, the largest heap differences, and RSS before/after glibc's malloc_trim(0). Offline: no hardware.

    python3 tools/home_station/mem_probe.py many 90      # sessions back to back for 90 s
"""
import gc
import os
import sys
import tempfile
import time
import tracemalloc

R = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in ("home_station", "gateway", "sdr", "host/sdk/python", "tools"):
    sys.path.insert(0, os.path.join(R, p))
from m17link_sdr import config as SC
from m17link_sdr.runner import make_source, ReceiverRun
from m17link_sdr.telegram import MockBotApi

def rss():
    for l in open("/proc/self/status"):
        if l.startswith("VmRSS"): return int(l.split()[1]) / 1024

cfg = SC.Config(); cfg.receiver.source = "synthetic"; cfg.receiver.sample_rate = 250000.0
cfg.receiver.channel_hz = 433475000.0; cfg.receiver.lo_offset_hz = 50000.0
cfg.filters.allowed_sources = ["N0CALL"]
root = tempfile.mkdtemp(prefix="m17link-memprobe-")
tracemalloc.start(25)
mode = sys.argv[1] if len(sys.argv) > 1 else "one"
snap0 = None
t0 = time.time(); blocks = 0; sessions = 0
run = None
while time.time() - t0 < float(sys.argv[2] if len(sys.argv) > 2 else 60):
    if run is None:
        src = make_source(cfg, realtime=False)
        run = ReceiverRun(cfg, src, MockBotApi(chat_ids=(1,)), log_root=root, quiet_decoder=True)
        run.open(); sessions += 1
    ok = run.step(0.5); blocks += 1
    if not ok:
        run.close(); run = None
        if mode == "one": break
    if blocks == 400:
        gc.collect(); snap0 = tracemalloc.take_snapshot(); r0 = rss()
        print(f"warm: blocks {blocks} sessions {sessions} rss {r0:.1f} MB traced {tracemalloc.get_traced_memory()[0]/1e6:.1f} MB", flush=True)
gc.collect()
snap1 = tracemalloc.take_snapshot()
print(f"end: blocks {blocks} sessions {sessions} rss {rss():.1f} MB traced {tracemalloc.get_traced_memory()[0]/1e6:.1f} MB peak {tracemalloc.get_traced_memory()[1]/1e6:.1f}")
if snap0:
    for st in snap1.compare_to(snap0, "traceback")[:6]:
        print(f"\n+{st.size_diff/1e6:.2f} MB ({st.count_diff:+d} blocks)")
        for line in st.traceback.format()[-12:]: print("   ", line)
import ctypes
libc = ctypes.CDLL("libc.so.6")
before = rss(); libc.malloc_trim(0); time.sleep(0.2)
print(f"malloc_trim: rss {before:.1f} -> {rss():.1f} MB")

import shutil
shutil.rmtree(root, ignore_errors=True)
