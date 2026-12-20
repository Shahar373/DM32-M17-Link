# SPDX-License-Identifier: MIT
"""Host simulation of one RFKV settings write against the tasks that share the flash/storage lock. SIMULATION only.

It models what the source shows (docs/post-rc1/PERSISTENT_SETTINGS_PROTOTYPE.md, "Cost"): one write is 3 erases + 34 page programs
under one lock (planning maxima 400 ms and 3 ms, so 1302 ms), radio and dmrrf read the codeplug through that lock, and the audio task
has no storage call in its static call graph. Reader periods and hold times are ASSUMPTIONS (parameters), not measurements: the
output says how the stall depends on the write policy, not what a radio will do. Nothing here touches a device or a flash.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ERASE_MS, PAGE_MS, PAGES, ERASES = 400, 3, 34, 3
WRITE_MS = ERASES * ERASE_MS + PAGES * PAGE_MS          # 1302


@dataclass
class Reader:
    name: str
    period_ms: int          # how often it needs the lock (ASSUMPTION)
    hold_ms: int = 1        # how long a read holds it
    uses_storage: bool = True


@dataclass
class Result:
    policy: str
    write_started: int
    write_done: int
    max_stall: dict = field(default_factory=dict)
    stalled_reads: dict = field(default_factory=dict)
    deferred_ms: int = 0


READERS = (Reader("radio", 20), Reader("dmrrf", 40), Reader("ui", 50), Reader("position", 1000), Reader("audio", 5, uses_storage=False))


def lock_windows(policy: str, start: int):
    """The intervals during which the lock is held by the write: one 1302 ms hold, or one per phase with the lock released between."""
    if policy in ("blocking", "idle_deferred"):
        return [(start, start + WRITE_MS)]
    out, t = [], start
    for _ in range(ERASES):                         # phase-split: J1 / journal header / target, each erase then its programs
        d = ERASE_MS + (PAGES // ERASES) * PAGE_MS
        out.append((t, t + d))
        t += d + 1                                  # one tick of the lock free between phases
    return out


def simulate(policy: str, change_at: int = 0, call_busy: tuple = (), horizon: int = 4000, readers=READERS) -> Result:
    """policy: blocking (written at the debounce), idle_deferred (also waits until no call is active), phase_split (needs a driver change)."""
    start = change_at + 2000 if policy != "x" else change_at          # the prototype's 2 s debounce
    deferred = 0
    if policy == "idle_deferred":
        moved = True
        while moved:
            moved = False
            for a, b in call_busy:
                if a <= start < b:
                    deferred += b - start
                    start, moved = b, True
    windows = lock_windows(policy, start)
    res = Result(policy, start, windows[-1][1], deferred_ms=deferred)
    for r in readers:
        worst, stalled = 0, 0
        if r.uses_storage:
            t = 0
            while t < horizon:
                for a, b in windows:
                    if a <= t < b:
                        worst = max(worst, b - t)
                        stalled += 1
                        break
                t += r.period_ms
        res.max_stall[r.name], res.stalled_reads[r.name] = worst, stalled
    return res


def report() -> str:
    lines = ["| policy | write start (ms) | done (ms) | radio max stall | dmrrf | ui | position | audio | deferred for a call |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for pol, busy in (("blocking", ()), ("idle_deferred", ((1500, 6000),)), ("phase_split", ())):
        r = simulate(pol, call_busy=busy, horizon=8000)
        m = r.max_stall
        lines.append(f"| {pol} | {r.write_started} | {r.write_done} | {m['radio']} | {m['dmrrf']} | {m['ui']} | {m['position']} | "
                     f"{m['audio']} | {r.deferred_ms} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(f"write = {ERASES} x {ERASE_MS} + {PAGES} x {PAGE_MS} = {WRITE_MS} ms under one lock (planning maxima)")
    print(report())
    print("\nsensitivity of the blocking stall to the erase time (3 erases + 34 pages):")
    for e in (50, 100, 200, 400, 1000):
        print(f"  erase {e:4d} ms -> {ERASES * e + PAGES * PAGE_MS} ms")
