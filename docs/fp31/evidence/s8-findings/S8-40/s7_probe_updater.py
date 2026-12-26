# SPDX-License-Identifier: MIT
"""S7's own reproduction of S8-40 and S8-41, on simulated radios. Prints, judges nothing. From a checkout:
    PYTHONPATH=updater:host/sdk/python:tests/fp31_updater python s7_probe_updater.py FLASHER_FOLDER
S8-41 also opens a pseudo-terminal through the pinned tool's opener and notes the lines. No real port."""
import os, sys, tempfile
from world import World
from m17link_updater import layout, texts_he, tool, view

rf = sys.argv[1]
advice = next(v for v in vars(texts_he).values() if isinstance(v, dict) and "untouched" in v)
for how in ("recovery cancelled at the power question", "recovery loses the cable before writing", "routine update refused"):
    w = World(tempfile.mkdtemp(), rf); dev = w.record["device_id"]
    w.radio.fault = (0x0E, 2, "power")                     # power lost in the middle of the write
    first = w.run(); half = bytes(w.app_region()); w.radio.fault = None
    assert half not in (layout.pad_app(w.v1), layout.pad_app(w.v2))
    if how.startswith("routine"):
        j = w.run()
    elif "cable" in how:
        w.radio.fault = (0x07, 1, "silent"); j = w.run("recover")
    else:
        emit = w.engine.emit_cb
        def stop(t, d):
            emit(t, d)
            if d["state"] == "WAIT_POWER": w.engine.jobs[d["job_id"]].cancel_flag.set()
        w.engine.emit_cb = stop; j = w.run("recover")
    print(f"S8-40 {how}: first job {first.state}, then {j.state}; radio still half written: {w.app_region() == half}; journal says unresolved: "
          f"{bool(w.journal.unresolved(dev))}; advice: {advice[view.recovery(j.data())]}")

w = World(tempfile.mkdtemp(), rf); order = []
real = w.engine.port_factory
class Seen:
    def __init__(self, p): self.__dict__["p"] = p
    def __getattr__(self, n): return getattr(self.p, n)
    def __setattr__(self, n, v): setattr(self.p, n, v)
    def write(self, b):
        if order[-1] != "first byte sent": order.append("first byte sent")
        self.__class__.write = lambda s, x: s.p.write(x)
        return self.p.write(b)
def opened(path): order.append("PORT OPENED"); return Seen(real(path))
w.engine.port_factory = opened
emit = w.engine.emit_cb
w.engine.emit_cb = lambda t, d: (order.append(d["state"] + (f" ({d['user_action']})" if d.get("user_action") else "")), emit(t, d))
w.run("identify"); print("S8-41 order of an 'identify':", " -> ".join(order))
import serial
m, s = os.openpty(); lines = []
base = serial.serialposix.Serial
for n in ("dtr", "rts"):
    setattr(base, f"_update_{n}_state", (lambda n: lambda self: lines.append(f"{n.upper()}={'raised' if getattr(self, '_' + n + '_state') else 'lowered'}"))(n))
tool.FlashTool(rf).serial_port(os.ttyname(s)); print("S8-41 lines at opening:", lines)
