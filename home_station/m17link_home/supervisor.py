# SPDX-License-Identifier: MIT
"""In-process component supervision for the station controller.

systemd supervises processes (the controller, the receiver worker, the gateway). Inside the controller, each
component (ingest, health sampler, retention, backups, disk guard) runs in its own thread under a Component:

* a failure is caught, counted, logged once per streak and never escapes: the dashboard keeps running when an
  optional component fails;
* retries back off exponentially (base * 2^n, capped, with jitter): a component that fails every time costs a few
  wake-ups a minute, never a busy loop;
* every pass has a minimum interval, so even a step that "succeeds" instantly cannot spin;
* `restart()` is a controlled restart from the dashboard (admin): the failure streak is cleared and the next pass is
  run at once. It restarts the component's loop, never a radio or a transmission.
"""
from __future__ import annotations

import random
import threading
import time
import traceback
from typing import Callable

from . import redact


class Component:
    def __init__(self, name: str, step: Callable[[], None], *, interval: float, optional: bool = True,
                 backoff_base: float = 1.0, backoff_max: float = 60.0, on_error: Callable[[str, str, str], None]
                 | None = None, min_interval: float = 0.05):
        self.name, self.step, self.interval, self.optional = name, step, interval, optional
        self.backoff_base, self.backoff_max = backoff_base, backoff_max
        self.min_interval = min_interval
        self.on_error = on_error
        self.state = "stopped"
        self.failures = 0               # current streak
        self.total_failures = 0
        self.runs = 0
        self.last_error = ""
        self.last_ok: float | None = None
        self.last_run_ms = 0.0
        self.next_delay = 0.0
        self.restarts = 0
        self._stop = threading.Event()
        self._kick = threading.Event()
        self._t: threading.Thread | None = None
        self._rng = random.Random(hash(name) & 0xFFFF)

    def start(self) -> None:
        if self._t and self._t.is_alive():
            return
        self._stop.clear()
        self.state = "running"
        self._t = threading.Thread(target=self._loop, name=f"hs-{self.name}", daemon=True)
        self._t.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._kick.set()
        if self._t:
            self._t.join(timeout)
        self.state = "stopped"

    def restart(self) -> None:
        self.restarts += 1
        self.failures = 0
        self.next_delay = 0
        if not (self._t and self._t.is_alive()):
            self.start()
        self._kick.set()

    def run_once(self) -> bool:
        t0 = time.monotonic()
        try:
            self.step()
        except Exception as e:  # noqa: BLE001 - a component's failure is contained here, by design
            self.failures += 1
            self.total_failures += 1
            self.last_error = redact.text(f"{type(e).__name__}: {e}")[:500]
            self.state = "backing_off"
            self.next_delay = min(self.backoff_max, self.backoff_base * (2 ** min(self.failures - 1, 16)))
            self.next_delay *= 1 + 0.2 * self._rng.random()
            if self.on_error and (self.failures == 1 or self.failures % 20 == 0):
                self.on_error(self.name, self.last_error, redact.text(traceback.format_exc()[-1500:]))
            return False
        finally:
            self.runs += 1
            self.last_run_ms = (time.monotonic() - t0) * 1000
        if self.failures and self.on_error:
            self.on_error(self.name, f"recovered after {self.failures} failure(s)", "")
        self.failures = 0
        self.state = "running"
        self.last_ok = time.time()
        self.next_delay = self.interval
        return True

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            self._kick.wait(max(self.min_interval, self.next_delay))
            self._kick.clear()

    def snapshot(self) -> dict:
        alive = bool(self._t and self._t.is_alive())
        return {"name": self.name, "state": self.state if alive or self.state == "stopped" else "dead",
                "optional": self.optional, "failures": self.failures, "total_failures": self.total_failures,
                "runs": self.runs, "last_error": self.last_error, "last_ok": self.last_ok,
                "last_run_ms": round(self.last_run_ms, 1), "next_in_s": round(self.next_delay, 1),
                "restarts": self.restarts}


class Supervisor:
    def __init__(self):
        self.components: dict[str, Component] = {}

    def add(self, c: Component) -> Component:
        self.components[c.name] = c
        return c

    def start(self) -> None:
        for c in self.components.values():
            c.start()

    def stop(self) -> None:
        for c in reversed(list(self.components.values())):
            c.stop()

    def snapshot(self) -> list[dict]:
        return [c.snapshot() for c in self.components.values()]
