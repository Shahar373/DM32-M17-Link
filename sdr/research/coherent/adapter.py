"""Sweep adapter: registers the experimental coherent receiver under the name "coherent" in the existing sweep framework
at run time, so baseline / modem / coherent see identical IQ (paired). Nothing in m17link_sdr is edited."""
from __future__ import annotations

import numpy as np

from m17link_sdr import sweep

from . import acquire as A
from . import rx as R


class CoherentRx(sweep.RxUnderTest):
    name = "coherent"

    def __init__(self, rate, offset_hz, **kw):
        super().__init__(rate, offset_hz)
        self.buf: list[np.ndarray] = []
        self.kappa = kw.get("kappa", 0.3)
        self.L = kw.get("L", 4)
        self.psp = kw.get("psp", False)

    def feed(self, z):
        self.pos += len(z)
        self.buf.append(np.asarray(z, np.complex64))

    def finish(self):
        if not self.buf:
            return
        from .trellis import Trellis
        x = np.concatenate(self.buf)
        x48 = A.to_48k(x, self.rate, self.offset)
        tr = Trellis(self.L)
        for q in R.receive(x48, tr, kappa=self.kappa):
            if not q["info"].get("lsf_ok"):
                self.lsf_fail += 1
                continue
            t = R.body_to_text(q["body"])
            if t is None:
                self.crc_fail += 1
                continue
            d = q["det"]
            end = int((d.tau + d.seg0 + 6000) * self.rate / 48000)
            self.got.append((t, end))
            if self.first_sync is None:
                self.first_sync = int((d.tau + d.seg0) * self.rate / 48000)


def register() -> None:
    sweep.RECEIVERS["coherent"] = CoherentRx
