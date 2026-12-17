"""Offline coherent receiver (EXPERIMENTAL). 48 kS/s baseband -> acquisition from preamble+sync -> CPM trellis with
known-symbol start state -> max-log soft bits -> the core's own FEC/packet decoder. Research only."""
from __future__ import annotations

import ctypes as C

import numpy as np

from . import acquire as A
from . import frames as F
from .trellis import Trellis

SPS, FS = F.SPS, F.FS
HEAD = 200                       # known symbols: 192 preamble + 8 LSF sync
FRAME = 192
_lib = None


def _core():
    global _lib
    from m17link import core
    lib = core.lib
    u16p = C.POINTER(C.c_uint16)
    u8p = C.POINTER(C.c_uint8)
    lib.m17_payload_soft_prepare.restype = None
    lib.m17_payload_soft_prepare.argtypes = [u16p, u16p]
    return core


def head_phase_index(sym_known: np.ndarray, upto: int) -> int:
    return int(sum(int(v) % 6 for v in sym_known[:upto])) % 6


def decode_symbols(tr: Trellis, r: np.ndarray, c0: int, nframes: int, *, scale: float, head=None, soft=True):
    """r: carrier-corrected samples (phase 0 at the head). c0 = sample index of the centre of symbol 0.
    Decides the payload symbols of ``nframes`` frames starting right after the 200 known symbols. Returns the soft
    LLRs (nframes*192 - 8 .. see below) or hard symbols."""
    head = F.known_head() if head is None else head
    k0 = HEAD - tr.L // 2                       # first interval: decides a_HEAD
    known = head[k0 - 1:k0 + tr.L - 2]           # state symbols a_{k0-1}..a_{k0+L-3}
    p0 = head_phase_index(head, k0 - 1)
    st = tr.start_state(known, p0)
    nsteps = nframes * FRAME - 8 + 0             # payload of frame 0 is 184 symbols; later frames carry 8 sync + 184
    cf = c0 + k0 * SPS
    if soft:
        return tr.bcjr(r, cf, nsteps, st, scale)
    return tr.viterbi(r, cf, nsteps, st)[0]


def llr_to_soft(llr_bits: np.ndarray, kappa: float = 1.0) -> np.ndarray:
    """LLR (positive favours 0) -> core soft value (0 = bit 0 certain, 65535 = bit 1 certain)."""
    p1 = 1.0 / (1.0 + np.exp(np.clip(kappa * llr_bits, -30, 30)))
    return np.clip(np.round(p1 * 65535), 0, 65535).astype(np.uint16)


def frames_to_text(llr: np.ndarray, nframes: int, kappa: float = 1.0):
    """llr: (nsteps, 2) per decided payload symbol, starting at symbol HEAD. Frame f payload = t in [192 f, 192 f + 184).
    Returns (text or None, info)."""
    core = _core()
    lib = core.lib
    u16 = C.c_uint16 * 368
    lsf = (C.c_uint8 * 30)()
    fec = core.FecStats()
    info = {"lsf_ok": False, "crc_fail": 0, "frames": 0}
    prx = core.PacketRx()
    lib.m17_packet_rx_reset(C.byref(prx))
    for f in range(nframes):
        a = f * FRAME
        seg = llr[a:a + 184]
        if len(seg) < 184:
            break
        bits = llr_to_soft(seg.reshape(-1), kappa)            # 368 (MSB, LSB per symbol)
        onair = u16(*[int(v) for v in bits])
        soft = u16()
        lib.m17_payload_soft_prepare(onair, soft)
        if f == 0:
            info["lsf_ok"] = bool(lib.m17_decode_lsf(soft, lsf, C.byref(fec)))
            if not info["lsf_ok"]:
                return None, info
            continue
        pf = core.PacketFrame()
        lib.m17_decode_packet_frame(soft, C.byref(pf))
        info["frames"] += 1
        done = lib.m17_packet_rx_push(C.byref(prx), C.byref(pf))
        if prx.complete:
            break
    if not (prx.complete and prx.crc_ok):
        info["crc_fail"] = int(prx.complete and not prx.crc_ok)
        return None, info
    body = bytes(prx.buf[:prx.len])[:-2] if prx.len > 2 else b""
    return body, info


def hard_from_llr(llr: np.ndarray) -> np.ndarray:
    inv = {v: k for k, v in F.GRAY.items()}
    b = (llr < 0).astype(int)
    return np.array([inv[(int(b[i, 0]), int(b[i, 1]))] for i in range(len(b))])


def track_phase(r: np.ndarray, tau: int, sym_all: np.ndarray, block_syms: int = 24) -> np.ndarray:
    """Data-aided carrier tracking: re-modulate the current decisions (head + decided symbols), measure the complex
    gain of r against that reference in blocks, unwrap, smooth, and return r with the phase wander removed."""
    ref, _ = F.tx_baseband(sym_all)
    n = min(len(ref), len(r) - tau)
    B = block_syms * SPS
    nb = n // B
    if nb < 2:
        return r
    seg = r[tau:tau + nb * B] * np.conj(ref[:nb * B])
    g = seg.reshape(nb, B).sum(axis=1)
    ph = np.unwrap(np.angle(g))
    if nb >= 3:
        ph = np.convolve(np.pad(ph, 1, mode="edge"), np.ones(3) / 3, mode="valid")
    centres = (np.arange(nb) + 0.5) * B
    idx = np.arange(len(r)) - tau
    corr = np.interp(idx, centres, ph)
    return r * np.exp(-1j * corr)


def receive(x48: np.ndarray, tr: Trellis | None = None, *, kappa: float = 0.3, snr_scale=None, psp: bool = False, track_iters: int = 2, psp_fallback: bool = True):
    """Decode every burst found in a 48 kS/s baseband stream. Returns a list of dicts (text, info, detection)."""
    tr = tr or Trellis(4)
    out = []
    for det, y, cfo0 in A.acquire(x48):
        regs_len = len(y)
        for d in [det] + list(getattr(det, "alts", [])):
            # carrier-correct the narrow-band segment (coarse CFO was already removed from y: undo only the residual)
            df_res = d.df_hz - cfo0
            i1 = d.region[1]
            nfr = int(np.clip(np.ceil((i1 - (d.tau + d.seg0)) / (FRAME * SPS)) + 1, 2, 40))
            n = np.arange(len(y))
            r = y * np.exp(-1j * (2 * np.pi * df_res / FS * (n - d.tau) + d.phase))
            r = r / max(d.amp, 1e-6)
            if abs(d.dtau) > 1e-3:
                X = np.fft.fft(r)
                f = np.fft.fftfreq(len(r), 1 / FS)
                r = np.fft.ifft(X * np.exp(2j * np.pi * f * d.dtau / FS))
            nv = max(d.noise_var, 1e-6) / max(d.amp, 1e-6) ** 2
            llr = decode_symbols(tr, r, d.tau + 4 * SPS, nfr, scale=2.0 / nv)
            body, info = frames_to_text(llr, nfr, kappa)
            for _ in range(track_iters if info["lsf_ok"] or True else 0):
                sym_all = np.concatenate([F.known_head(), hard_from_llr(llr)])
                r2 = track_phase(r, d.tau, sym_all)
                llr = decode_symbols(tr, r2, d.tau + 4 * SPS, nfr, scale=2.0 / nv)
                body2, info2 = frames_to_text(llr, nfr, kappa)
                if info2["lsf_ok"] and (body2 is not None or not info["lsf_ok"]):
                    body, info = body2, info2
                    r = r2
                    if body is not None:
                        break
            if body is None and psp_fallback:
                k0 = HEAD - tr.L // 2
                st = tr.start_state(F.known_head()[k0 - 1:k0 + tr.L - 2], head_phase_index(F.known_head(), k0 - 1))
                dec, _ = tr.viterbi(r, d.tau + 4 * SPS + k0 * SPS, nfr * FRAME - 8, st, psp=True)
                hl = np.zeros((len(dec), 2))
                for i, sy in enumerate(dec):
                    bb = F.GRAY[int(sy)]
                    hl[i] = [1.0 - 2.0 * bb[0], 1.0 - 2.0 * bb[1]]
                b2, i2 = frames_to_text(hl, nfr, 3.0)
                if i2["lsf_ok"]:
                    body, info = b2, i2
            if info["lsf_ok"]:
                out.append({"body": body, "info": info, "det": d})
                break
        else:
            out.append({"body": None, "info": {"lsf_ok": False}, "det": det})
    return out


def body_to_text(body: bytes | None) -> str | None:
    """The DM32 SMS rule used by the production decoder: 0x05, one trailing NUL, valid UTF-8."""
    if not body or body[0] != 0x05 or len(body) < 2 or body[-1] != 0 or 0 in body[1:-1]:
        return None
    try:
        t = body[1:-1].decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None
    return t or None
