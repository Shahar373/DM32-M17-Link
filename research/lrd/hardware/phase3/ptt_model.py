# SPDX-License-Identifier: MIT
"""HOST (the firmware's own drivers/input/sharedptt, compiled for this computer) on a made-up line: SIMULATION. When does the radio notice its PTT during and after a carrier?

  M17LINK_FW_TREE=<prepared tree> python ptt_model.py     -> ../results/phase3_ptt.json

Three rules are compared, all with the firmware's scan every 10 ms and its "two equal scans":
  as_is       the driver unchanged. The burst pauses for P ms: how long must P be until every press is noticed inside the pause?
  watch       a second, harmless reader of the same pin while the radio transmits: low for HOLD ms without a character from the serial port. It may only END a burst, never key
  on_demand   `watch` only raises a suspicion; then the carrier drops once and the unchanged driver decides. No suspicion, no pause"""
import ctypes as C
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TREE = Path(os.environ.get("M17LINK_FW_TREE", "."))
SCAN = 10

SHIM = """
#include "input/sharedptt/shared_ptt.h"
#include <string.h>
static shared_ptt_t s;
void h_reset(void) { memset(&s, 0, sizeof s); }
int h_scan(int low, int rx_seen, uint32_t rx_ms, uint32_t flagged, int keyed, int tx_seen, uint32_t tx_ms, uint32_t now)
{
	shared_ptt_line_t l = { rx_seen, rx_ms, flagged, keyed, tx_seen, tx_ms };
	return shared_ptt_pressed(&s, low, &l, now);
}
"""


def driver():
    d = Path(tempfile.mkdtemp())
    (d / "shim.c").write_text(SHIM)
    subprocess.run(["cc", "-O2", "-shared", "-fPIC", f"-I{TREE}/drivers", "-o", str(d / "p.so"), str(d / "shim.c"),
                    f"{TREE}/drivers/input/sharedptt/shared_ptt.c", f"{TREE}/drivers/input/plugptt/plug_ptt.c"], check=True)
    x = C.CDLL(str(d / "p.so"))
    x.h_scan.argtypes = [C.c_int, C.c_int, C.c_uint32, C.c_uint32, C.c_int, C.c_int, C.c_uint32, C.c_uint32]
    return x


class Radio:
    """Key scan, debounce, shared-line driver. The line is a function of the time: low?, flagged characters so far, last good byte (None: never)"""
    def __init__(self, lib, phase, late, r):
        self.l, self.t, self.late, self.r = lib, phase, late, r
        self.last = self.stable = 0
        lib.h_reset()

    def scans(self, until):
        while self.t < until:
            # the task may run late and then catch up: vTaskDelayUntil keeps the grid
            yield self.t + (int(self.r.integers(0, self.late + 1)) if self.late else 0)
            self.t += SCAN

    def step(self, now, low, flagged=0, good=None, keyed=0):
        raw = self.l.h_scan(int(low), good is not None, good or 0, flagged, int(keyed), 0, 0, now)
        if raw == self.last:
            self.stable = raw
        self.last = raw
        return self.stable


def pause_needed(lib, late, n=4000):
    """Shortest pause in which a key held before it began is reported while the carrier is still off: 50 %, every one"""
    r, need = np.random.default_rng(late + 1), []
    for _ in range(n):
        off = 5000 + int(r.integers(0, 10))
        k = Radio(lib, int(r.integers(0, 10)), late, r)
        for now in k.scans(6000):
            if k.step(now, now >= 3000, 1 if now >= 3000 else 0, None, 1000 <= now < off):
                need.append(now - off)
                break
    v = np.array(need)
    assert v.size == n
    return dict(scan_late_ms=late, median_ms=float(np.median(v)), worst_ms=int(v.max()))


def never_while_keyed(lib):
    r = np.random.default_rng(5)
    k = Radio(lib, 0, 0, r)
    return any(k.step(now, now >= 3000, 1 if now >= 3000 else 0, None, now >= 1000) for now in k.scans(30000))


def held_from_before(lib):
    """A key down before the carrier stays trusted, and its release is seen while the carrier is on"""
    r = np.random.default_rng(6)
    k, seen = Radio(lib, 0, 0, r), {}
    for now in k.scans(9000):
        v = k.step(now, 1000 <= now < 5003, 1 if now >= 1000 else 0, None, now >= 1100)
        seen.setdefault(v if now > 1000 else -1, now)
        if now > 5003 and not v:
            return dict(pressed_after_ms=seen[1] - 1000, released_after_ms=now - 5003)


def watch(hold, press, burst_s, r, rate, low_share, stretch_ms=0):
    """One burst. rate: flagged characters a second that the radio's own signal makes in the cable; low_share: how often the released line reads low then.
    -> (ms until noticed or None, false alarms before the press)"""
    end = int(1000 * burst_s)
    chars = np.sort(r.uniform(0, end, r.poisson(rate * burst_s))) if rate else np.zeros(0)
    t, since, last, false, at = int(r.integers(0, 10)), None, 0, [], None
    while t < end:
        held = press is not None and t >= press
        low = held or r.random() < low_share
        f = int(np.searchsorted(chars, min(t, press) if held else t)) + (1 if held else 0)     # a held key grounds the line: its own break, then nothing
        if not low or f != last:
            since = None
        if low and since is None:
            since = t
        last = f
        if low and t - since >= hold:
            if held:
                at = t + SCAN - press                                                          # and two equal scans
                break
            if not false or t - false[-1] >= 1500:                                            # not more than one look every 1.5 s
                false.append(t)
            since = None
        t += SCAN
    return at, len(false)


def main():
    lib, r = driver(), np.random.default_rng(1)
    out = {"label": "HOST code of the firmware's PTT driver on a SIMULATED line", "scan_ms": SCAN,
           "as_is": {"new_press_seen_while_keyed_30s": never_while_keyed(lib), "held_from_before": held_from_before(lib), "pause": [pause_needed(lib, x) for x in (0, 5, 10, 20, 40)]}, "watch": []}
    # incident of docs/spec/hardware-dm32.md 6.2: 350 flagged characters in a minute, cable coiled near the antenna. How often the line read low then was not recorded: all shares are tried
    for name, rate, share in (("no cable, quiet line", 0, 0.), ("cable, 350 characters a minute, low half the time", 350 / 60, .5), ("the same, low 9 of 10 scans", 350 / 60, .9), ("the same, low all the time", 350 / 60, 1.)):
        for hold in (30, 50, 100, 200, 400):
            a = [watch(hold, int(r.integers(1000, 20000)), 25, r, rate, share) for _ in range(400)]
            b = [watch(hold, None, 25, r, rate, share)[1] for _ in range(400)]
            t = np.array([q for q, _ in a if q is not None])
            out["watch"].append(dict(line=name, hold_ms=hold, noticed=len(t) / len(a), median_ms=float(np.median(t)) if t.size else None, worst_ms=int(t.max()) if t.size else None, false_alarms_per_25s_burst=round(float(np.mean(b)), 2)))
    for q in out["as_is"]["pause"] + out["watch"]:
        print(q)
    print({k: v for k, v in out["as_is"].items() if k != "pause"})
    (HERE.parent / "results/phase3_ptt.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
