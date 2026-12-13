# SPDX-License-Identifier: MIT
"""Transport model for choosing a bearer and fragment size (MODEL, not a measurement).

Closed-form expected delivery time of one confirmed APL message over the DATA ONLY stream or M17 packets, with
independent per-frame loss, and an EXPERIMENTAL policy that proposes the fastest configuration. Manual selection
stays the default everywhere: nothing here switches a bearer on its own.

The assumptions, the Monte Carlo that validates this closed form and the measured crossover points are in
tools/benchmark/adaptive_transport.py and docs/development/ADAPTIVE_TRANSPORT.md. The one input the model cannot
know is the radio's per-transmission overhead (key-up, RX->TX switch, listen-before-talk, completion wait): it
decides packet vs stream and has to be measured on the DM32 (docs/coordination/SESSION1_REQUESTS.md).
"""
from __future__ import annotations

import math
import statistics

from . import apl as A
from .bearer import STREAM_MTU, K

FRAME_S = 0.040
STREAM_LEADIN_S = 0.080
PACKET_OVERHEAD_S = 0.120
ACK_BYTES = 12                      # header + id + a small bitmap
QUERY_BYTES = 4


# ---- air time and frame counts --------------------------------------------------------------------------------------
def frames(bearer: str, nbytes: int) -> int:
    """Frames carrying one fragment (not counting the LSF)."""
    if bearer == "stream":
        return -(-(nbytes + 4) // 16)
    return (1 + nbytes + 2 + 24) // 25


def air(bearer: str, nbytes: int) -> float:
    return (STREAM_LEADIN_S if bearer == "stream" else PACKET_OVERHEAD_S) + frames(bearer, nbytes) * FRAME_S


def fragment_sizes(size: int, bearer: str, mtu: int, name: str = "f.bin") -> list[int]:
    """Wire bytes of every APL fragment (as m17link.file_session.fragment_plan)."""
    frag = mtu - A.DATA_HDR
    first = frag - (A.FIRST_HDR - A.DATA_HDR) - len(name.encode())
    sizes = [min(size, first) + A.FIRST_HDR + len(name.encode())]
    rest = max(0, size - first)
    while rest > 0:
        n = min(rest, frag)
        sizes.append(n + A.DATA_HDR)
        rest -= n
    return sizes


def max_mtu(bearer: str) -> int:
    return STREAM_MTU if bearer == "stream" else K.BASIC_MAX


# ---- closed form (independent loss) ---------------------------------------------------------------------------------
def expected_time(size: int, bearer: str, mtu: int, p: float, overhead_s: float = 0.15, ack_delay: float = 0.0,
                  ack_timeout: float | None = None) -> float:
    """Expected seconds to deliver one confirmed message with independent per-frame loss p (no retry limit).

    Each fragment i arrives whole with q_i = (1-p)^(frames_i + 1) and is sent 1/q_i times on average. The number of
    rounds is the maximum of n geometric variables: E[R] = sum_k (1 - prod_i (1 - (1-q_i)^k)). Every round ends with
    one ACK exchange; it costs a timeout plus a query whenever the ACK request (on the round's last fragment) or the
    ACK itself is lost."""
    sizes = fragment_sizes(size, bearer, mtu)
    if ack_timeout is None:
        ack_timeout = max(air(bearer, s) for s in sizes) + 2 * overhead_s + 1.0
    if p >= 1:
        return math.inf
    q = [(1 - p) ** (frames(bearer, s) + 1) for s in sizes]
    if min(q) < 1e-9:
        return math.inf
    data = sum((overhead_s + air(bearer, s)) / qi for s, qi in zip(sizes, q))
    rounds = 0.0
    k = 0
    while True:
        term = 1 - math.prod(1 - (1 - qi) ** k for qi in q)
        rounds += term
        k += 1
        if term < 1e-6 or k > 10000:
            break
    qa = (1 - p) ** (frames(bearer, ACK_BYTES) + 1)
    qq = (1 - p) ** (frames(bearer, QUERY_BYTES) + 1)
    q_last = statistics.fmean(q)
    ack = ack_delay + overhead_s + air(bearer, ACK_BYTES)
    # A round's ACK exchange: asked with q_last, then each try succeeds with qa; every failure costs
    # timeout + query, and the query itself gets through with qq
    p_first = q_last * qa
    per_fail = ack_timeout + overhead_s + air(bearer, QUERY_BYTES)
    p_retry = qq * qa
    exp_fails = (1 - p_first) / p_retry if p_retry > 0 else math.inf
    exchange = q_last * ack + exp_fails * (per_fail + qq * ack)
    return data + rounds * exchange


# ---- the experimental policy ----------------------------------------------------------------------------------------
STREAM_MTUS = (256, 512, 1024, 1536, 2048, 3072, STREAM_MTU)
PACKET_MTUS = (128, 256, 512, K.BASIC_MAX)


def choose(size: int, frame_loss: float, overhead_s: float = 0.15, ack_delay: float = 0.0,
           bearers=("stream", "packet")) -> dict:
    """EXPERIMENTAL: the bearer and fragment MTU with the lowest expected_time() for this file and loss estimate.
    Manual selection stays the default everywhere; this only proposes."""
    best = None
    for b in bearers:
        for mtu in (STREAM_MTUS if b == "stream" else PACKET_MTUS):
            if mtu - A.DATA_HDR < A.FIRST_HDR - A.DATA_HDR + A.MAX_NAME + 16:
                continue
            t = expected_time(size, b, mtu, frame_loss, overhead_s, ack_delay)
            if best is None or t < best["expected_s"]:
                best = {"bearer": b, "mtu": mtu, "expected_s": t}
    best["expected_bps"] = 8 * size / best["expected_s"] if math.isfinite(best["expected_s"]) else 0.0
    best["frame_loss"] = frame_loss
    return best


class LossEstimator:
    """EXPERIMENTAL: per-frame loss estimated from what APL reports (fragments sent, and how many the far end did
    not get), with a prior so one bad round does not swing the policy. A fragment of f frames arrives with
    (1-p)^f, so p = 1 - q^(1/f)."""

    def __init__(self, prior_loss: float = 0.001, prior_weight: float = 20.0):
        self.ok = prior_weight * (1 - prior_loss)
        self.n = prior_weight
        self.frames = 0.0

    def update(self, fragments_sent: int, fragments_lost: int, frames_per_fragment: float) -> None:
        q_obs = (fragments_sent - fragments_lost) / fragments_sent if fragments_sent else 1.0
        p_obs = 1 - max(q_obs, 1e-6) ** (1 / max(frames_per_fragment, 1.0))
        self.ok += fragments_sent * (1 - p_obs)
        self.n += fragments_sent

    @property
    def frame_loss(self) -> float:
        return max(0.0, 1 - self.ok / self.n)
