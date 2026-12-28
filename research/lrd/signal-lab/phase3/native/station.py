# SPDX-License-Identifier: MIT
"""A station as the firmware would have it: integration/lrd_svc.c with everything below it, on this computer. Each has its own memory and its own clock."""
import ctypes as C
import functools
import hashlib
import os
import shutil
import subprocess
import tempfile

import numpy as np

import build as B

SVC = B.HERE.parent / "integration"
DELIVERED, CONFIRMED, UNKNOWN, NOT_SENT = 1, 2, 3, 4


class Note(C.Structure):
    _fields_ = [("pair", C.c_uint32), ("nbits", C.c_uint16), ("msg", C.c_uint8), ("kind", C.c_uint8), ("result", C.c_uint8), ("bits", C.c_uint8 * 53)]


FORMATS = ((440, 96), (690, 176), (0, 0), (1040, 448))        # what lrd_svc.c has by default


@functools.cache
def library(formats=FORMATS, variant="k9"):
    B.tables()
    d = [*B.defs(variant, 1), "-DLRD_HOST", f"-DLRD_TURN={B.par([(0, 0)]).turn}u", "-DLRD_FORMATS=" + ",".join(f"{{{n},{k}}}" for n, k in formats)]
    src = b"".join((B.HERE / f).read_bytes() for f in (*B.SRC, "lrd50.h", "lrd_tables.h", "lrd_text_tables.h")) + (SVC / "lrd_svc.c").read_bytes() + (SVC / "lrd_svc.h").read_bytes() + repr(d).encode()
    B.WORK.mkdir(parents=True, exist_ok=True)
    so = B.WORK / f"svc-{hashlib.sha256(src).hexdigest()[:12]}.so"
    if not so.exists():
        t = so.with_suffix(f".{os.getpid()}")
        subprocess.run(["cc", "-O2", "-std=gnu11", "-Wall", "-Wextra", "-Wshadow", "-shared", "-fPIC", *d, f"-I{B.HERE}", "-o", str(t), *(str(B.HERE / f) for f in B.SRC), str(SVC / "lrd_svc.c")], check=True)
        t.replace(so)
    return so


class Station:
    def __init__(self, peers, formats=FORMATS, ms=0, variant="k9"):
        with tempfile.NamedTemporaryFile(suffix=".so", delete=False) as t:
            shutil.copy(library(formats, variant), t.name)
        self.l = C.CDLL(t.name)
        os.unlink(t.name)
        for f in ("lrd_svc_on", "lrd_svc_send", "lrd_svc_take", "lrd_svc_heard_normally"):
            getattr(self.l, f).restype = C.c_bool
        assert self.on(True, ms)
        self.l.lrd_svc_peers((C.c_uint32 * len(peers))(*peers), len(peers))
        self.ms, self.notes = ms, []                             # its own clock

    def on(self, on, ms=None):
        return self.l.lrd_svc_on(on, C.c_uint32(int(self.ms if ms is None else ms)))

    @property
    def busy(self):
        return self.l.lrd_svc_busy()

    def poll(self):
        self.l.lrd_svc_poll(C.c_uint32(int(self.ms)))
        n = Note()
        while self.l.lrd_svc_take(C.byref(n)):
            self.notes.append((self.ms, n.kind, n.msg, n.result, bytes(n.bits)))

    def hear(self, x, gap=False):
        """One block of 256 samples, the poll after it"""
        x = np.ascontiguousarray(x, np.int16)
        self.l.lrd_svc_samples(x.ctypes.data_as(C.c_void_p), 256, bool(gap), C.c_uint32(int(self.ms * 1000) & 0xffffffff))
        self.ms += 32
        self.poll()

    def send(self, pair, msg, info, deadline=30., normal=True):
        b = np.packbits(info).tobytes()
        return self.l.lrd_svc_send(C.c_uint32(int(self.ms)), C.c_uint32(pair), msg, b, len(info), int(deadline * 1000), normal)

    def heard(self, pair, msg, info):
        """The ordinary receiver got this message. -> new"""
        return self.l.lrd_svc_heard_normally(C.c_uint32(pair), msg, np.packbits(info).tobytes(), len(info))

    def normal_over(self, msg, confirmed, on_air=True):
        self.l.lrd_svc_normal_over(C.c_uint32(int(self.ms)), msg, bool(confirmed), bool(on_air))

    def symbols(self, until=1e9):
        """What the transmitter takes, in chunks of 132 symbols (27.5 ms), until the burst is over or `until` seconds have gone, when the operator interrupts. -> levels -3..3"""
        out, t = [], 0.
        b = (C.c_uint8 * 33)()
        while self.busy == 2:
            if t >= until:
                self.l.lrd_svc_cancel(C.c_uint32(int(self.ms)))
            n = self.l.lrd_svc_tx(b, 132)
            out.append(np.unpackbits(np.frombuffer(bytes(b), np.uint8)).reshape(-1, 2)[:n])
            if n < 132:
                break
            t += .0275
            self.ms += 27.5
        self.poll()
        if not out:
            return np.zeros(0)
        d = np.concatenate(out)
        return (1 - 2. * d[:, 0]) * (1 + 2 * d[:, 1])            # 01 +3, 00 +1, 10 -1, 11 -3
