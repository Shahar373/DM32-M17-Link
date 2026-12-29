"""Defects of integration/lrd_svc.c and lrd_link.c, each shown on the unchanged code (S2's host build, k9-tight). usage: service_defects.py"""
import sys, ctypes as C
from review3 import *
import station as ST, build as B
def feed(c, x):
    for i in range(0, x.size-255, 256): c.hear(x[i:i+256])
def exchange(c, x):
    """one burst into a station; -> (shown, answered)"""
    n = len(c.notes); feed(c, x); keyed = 0
    for _ in range(60):
        c.ms += 10; c.poll()
        if c.busy == 2: keyed = 1; c.symbols()
    return len(c.notes)-n, keyed
new = lambda peers=(PAIR,): ST.Station(list(peers), variant=V)
def repeat():
    """F-23: the sender was restarted, or its counter came round; the same words under the same number, hours later"""
    out = []
    for f, bits in ((0, 96), (1, 176), (3, 448)):
        r = rng(1, bits); i = info_of(r, bits); m = number(i); c = new(); a = exchange(c, burst(f, i, PAIR, m, r)); c.ms += 6*3600*1000; b = exchange(c, burst(f, i, PAIR, m, r))
        out.append(dict(bits=bits, first=dict(shown=a[0], answered=a[1]), six_hours_later=dict(shown=b[0], answered=b[1])))
    return out
def stale():
    """F-24: the transmitter is not free when the answer is due"""
    r = rng(2); i = info_of(r, 96); m = number(i); c = new(); feed(c, burst(0, i, PAIR, m, r, tail=.7))
    while c.busy != 2: c.ms += 10; c.poll()
    due, refused = c.ms, 0
    while c.busy == 2:
        refused += not c.send(PAIR, 5, info_of(r, 96), 30., False); c.ms += 1000; c.poll()
    held = c.ms-due; c = new(); feed(c, burst(0, i, PAIR, m, r, tail=.7))
    while c.busy != 2: c.ms += 10; c.poll()
    c.ms += 10000; c.poll()
    return dict(answer_waits_s=held/1000, own_messages_refused=refused, tones_sent_10_s_late=round(c.symbols().size/96), window_ms=[-70, 90])
def deadline():
    """F-25: a burst that cannot end before the deadline is begun"""
    r = rng(3); i = info_of(r, 448); a = new(); ok = a.send(PAIR, number(i), i, 10., False); b = (C.c_uint8*33)(); n = 0
    while a.busy == 2:
        k = a.l.lrd_svc_tx(b, 132); n += k; a.ms += 27.5; a.poll()
        if k < 132: break
    return dict(deadline_s=10, burst_s=(1040+96+32)*.02, accepted=bool(ok), on_air_s=round(n/4800, 1), result=a.notes[-1][3], unknown=ST.UNKNOWN)
def jitter():
    """F-26: a gap flag whose time stamp lies a hair before the expected one (interrupt latency)"""
    out = []
    for us in (-20, -1, 0, 1, 20):
        r = rng(4); i = info_of(r, 448); x = burst(3, i, PAIR, number(i), r); c = new()
        for j, k in enumerate(range(0, x.size-255, 256)):
            y = np.ascontiguousarray(x[k:k+256], np.int16); g = j == 150
            c.l.lrd_svc_samples(y.ctypes.data_as(C.c_void_p), 256, g, C.c_uint32(int(c.ms*1000)+(us if g else 0))); c.ms += 32; c.poll()
        out.append(dict(stamp_off_us=us, shown=len(c.notes)))
    return out
if __name__ == "__main__":
    o = {f.__name__: dict(what=f.__doc__, result=f()) for f in (repeat, stale, deadline, jitter)}
    for k, v in o.items(): print(k, v["result"])
    save("service", o, "HOST")
