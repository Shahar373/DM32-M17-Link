# SPDX-License-Identifier: MIT
"""Analysis of lab records: frame loss from sequence numbers, proportions with confidence intervals, delivery,
recovery, mode comparison and the four separate ranges (S6). Standard library only.

Rules: a ratio with no samples is None, never 0. Every ratio carries its sample count and a 95 % Wilson interval.
A comparison or a range is reported as "insufficient" / "not established" unless there are enough samples.
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

from . import measure as M

Z95 = 1.959963984540054


def wilson(successes: int, n: int, z: float = Z95) -> Optional[dict]:
    """95 % Wilson score interval of a proportion, or None with no samples."""
    if n <= 0 or not 0 <= successes <= n:
        return None
    p = successes / n
    z2 = z * z
    d = 1 + z2 / n
    c = (p + z2 / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / d
    return {"p": round(p, 6), "lo": round(max(0.0, c - h), 6), "hi": round(min(1.0, c + h), 6), "n": n, "k": successes}


def percentile(values: list, q: float) -> Optional[float]:
    if not values:
        return None
    v = sorted(values)
    i = (len(v) - 1) * q / 100.0
    lo = math.floor(i)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def summarize(values: list) -> Optional[dict]:
    if not values:
        return None
    return {"n": len(values), "min": min(values), "median": percentile(values, 50), "p95": percentile(values, 95),
            "max": max(values), "mean": sum(values) / len(values)}


def sequence_losses(received: Iterable[int], *, first: Optional[int] = None, last: Optional[int] = None,
                    modulus: int = 0x8000) -> Optional[dict]:
    """Frame loss of one stream from the frame numbers that arrived. ``first``/``last`` bound the stream when known
    (without them, loss before the first or after the last frame is invisible and the result says so). Frame numbers
    wrap at ``modulus`` (M17: 15 bit); duplicates and reordering are counted, not treated as new frames."""
    seq = [n % modulus for n in received]
    if not seq:
        return None
    base = seq[0] if first is None else first % modulus
    rel, prev = [], 0
    for n in seq:
        d = (n - base) % modulus
        # unwrap around the previous position: a late frame goes back, a wrap goes forward
        step = (d - prev % modulus) % modulus
        if step > modulus // 2:
            step -= modulus
        prev = prev + step
        rel.append(prev)
    got = set(rel)
    lo = 0 if first is not None else min(got)
    hi = (last - base) % modulus if last is not None else max(got)
    while last is not None and hi + modulus // 2 < max(got):
        hi += modulus
    expected = hi - lo + 1
    inside = {x for x in got if lo <= x <= hi}
    longest = run = 0
    missing = 0
    cursor = lo
    for x in sorted(inside) + [hi + 1]:
        gap = x - cursor
        if gap > 0:
            missing += gap
            longest = max(longest, gap)
        cursor = x + 1
    return {"expected": expected, "received": len(inside), "lost": missing,
            "loss": round(missing / expected, 6) if expected else None, "max_consecutive": longest,
            "duplicates": len(seq) - len(set(rel)),
            "out_of_order": sum(1 for a, b in zip(rel, rel[1:]) if b < a),
            "bounds_known": first is not None and last is not None}


def stream_metrics(seq: dict, *, source: str, at: float) -> list:
    """Metrics of a ``sequence_losses`` result. Without both bounds the loss is a lower bound and says so."""
    if seq is None:
        why = "no frame of this stream arrived (a fully missed call is invisible to the receiver)"
        return [M.unavailable(n, source=source, why=why)
                for n in ("frames_expected", "frames_received", "frame_loss", "max_consecutive_loss")]
    basis = "sequence" if seq["bounds_known"] else "sequence, loss at the ends not visible"
    return [M.metric("frames_expected", seq["expected"], source=source, kind=M.DERIVED, basis=basis, measured_at=at),
            M.metric("frames_received", seq["received"], source=source, measured_at=at),
            M.metric("frame_loss", seq["loss"], source=source, kind=M.DERIVED, basis=basis, measured_at=at),
            M.metric("max_consecutive_loss", seq["max_consecutive"], source=source, kind=M.DERIVED, basis=basis,
                     measured_at=at)]


# Student's t, 97.5 %, for 1..30 degrees of freedom; above that a series expansion is close enough
_T975 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131,
         2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042)


def t975(df: int) -> float:
    return _T975[df - 1] if df <= len(_T975) else Z95 + (Z95 ** 3 + Z95) / (4 * df)


def clustered(pairs: list) -> Optional[dict]:
    """Proportion over clusters ``[(successes, trials), ...]`` (one per transmission), with a 95 % interval that does
    not count frames as independent: frames of one transmission fade together.

    Assumption: transmissions are independent draws of one service probability. Each counts as at most one
    observation (the variance of a share in [0, 1] with mean p is at most p(1-p), its value for one yes/no trial), with
    unequal lengths reducing the number (Kish), and Student's t for the small count. It is wide on purpose. It does not
    cover what all transmissions share: one place, one day, one antenna. With one transmission it says nothing."""
    pairs = [(k, n) for k, n in pairs if n > 0]
    total, ok = sum(n for _, n in pairs), sum(k for k, _ in pairs)
    if not total:
        return None
    p, m = ok / total, len(pairs)
    n_eff = total * total / sum(n * n for _, n in pairs)
    lo, hi = 0.0, 1.0
    if m > 1:
        z2 = t975(m - 1) ** 2
        d = 1 + z2 / n_eff
        c = (p + z2 / (2 * n_eff)) / d
        h = math.sqrt(z2 * (p * (1 - p) / n_eff + z2 / (4 * n_eff * n_eff))) / d
        lo, hi = max(0.0, c - h), min(1.0, c + h)
    return {"p": round(p, 6), "lo": round(lo, 6), "hi": round(hi, 6), "n": total, "k": ok,
            "n_effective": round(n_eff, 1), "transmissions": m}


RECEIVER = {M.A_TO_B: "B", M.B_TO_A: "A"}


def received_calls(records: Iterable[M.Record]) -> list:
    """The voice records of the intended receiver of each call. An SDR beside it, or the sender's own log, says nothing
    about delivery. Two logs of the receiver with one ``tx_id`` are one call: the one that counted frames, and of several such the
    first by source name. Neither the order of the files nor the better result decides."""
    out, seen = [], {}
    for r in records:
        if r.type != "voice" or (r.observer != RECEIVER[r.link] if r.link in RECEIVER else r.observer == "SDR"):
            continue
        if r.tx_id:
            at, rank = seen.get((r.link, r.tx_id), (None, None))
            mine = (r.value("frames_expected") is None or r.value("frames_received") is None, str(r.source), str(r.event_id))
            if at is not None:
                if mine < rank:
                    out[at], seen[(r.link, r.tx_id)] = r, (at, mine)
                continue
            seen[(r.link, r.tx_id)] = (len(out), mine)
        out.append(r)
    return out


def frame_delivery(records: Iterable[M.Record]) -> Optional[dict]:
    """Frames received / expected over voice records that report both (others are left out and counted), with the
    interval of ``clustered``."""
    pairs, longest, skipped = [], 0, 0
    for r in received_calls(records):
        e, g = r.value("frames_expected"), r.value("frames_received")
        if e is None or g is None or e <= 0:
            skipped += 1
            continue
        pairs.append((int(min(g, e)), int(e)))
        longest = max(longest, int(r.value("max_consecutive_loss") or 0))
    w = clustered(pairs)
    if w is None:
        return None
    return {**w, "without_count": skipped, "max_consecutive_loss": longest}


def unique_messages(records: Iterable[M.Record]) -> dict:
    """One entry per unique message: ACKNOWLEDGED wins over anything, else the newest state."""
    out: dict = {}
    for r in sorted(records, key=M.sort_key):
        d = r.delivery
        if r.type != "message" or d is None:
            continue
        cur = out.get((r.link, d.message_key))
        if cur and cur[0].delivery.state == "ACKNOWLEDGED":
            continue
        out[(r.link, d.message_key)] = (r, d.latency_s)
    return out


def delivery_summary(records: Iterable[M.Record]) -> dict:
    """Unique messages only. Delivered = ACKNOWLEDGED. DELIVERY_UNKNOWN and still-pending are not counted as failures;
    they are reported apart and are outside the ratio."""
    states: dict = {}
    lat = []
    for r, _l in unique_messages(records).values():
        st = r.delivery.state
        states[st] = states.get(st, 0) + 1
        if st == "ACKNOWLEDGED" and r.delivery.latency_s is not None:
            lat.append(r.delivery.latency_s)
    ok = states.get("ACKNOWLEDGED", 0)
    bad = states.get("FAILED", 0) + states.get("EXPIRED", 0)
    return {"delivered": wilson(ok, ok + bad), "unknown": states.get("DELIVERY_UNKNOWN", 0),
            "pending": sum(states.get(s, 0) for s in ("CREATED", "QUEUED", "TRANSMITTING", "TRANSMITTED")),
            "states": states, "ack_latency_s": summarize(lat)}


def position_delivery(records: Iterable[M.Record], *, sent: Optional[int] = None) -> Optional[dict]:
    """Position reports: how many carried a fix that may be used (valid or unknown age), of all that were ``sent``, or,
    without that count, of all that arrived."""
    rs = [r for r in records if r.type == "position" and r.position is not None]
    ok = sum((M.not_stored(r.position) or r.position.validity) in (M.GPS_VALID, M.GPS_UNKNOWN_AGE) for r in rs)
    return wilson(ok, max(len(rs), sent or 0))


def _outcome(r: M.Record) -> Optional[bool]:
    """Did this record show an attempt that worked (True) or failed (False)? None: it shows neither. Silence alone is
    never a failure."""
    if r.type == "message" and r.delivery:
        if r.delivery.state in ("ACKNOWLEDGED", "RECEIVED"):
            return True
        return False if r.delivery.state in ("FAILED", "EXPIRED") else None
    if r.type == "voice":
        got = r.value("frames_received")
        return None if got is None else got > 0
    return None


def recovery_events(records: Iterable[M.Record]) -> list:
    """Per link: an outage starts at the first FAILED attempt after anything, and ends at the first attempt that works;
    the duration is between those two (monotonic when both come from one boot). DELIVERY_UNKNOWN and silence decide
    nothing. An explicit ``recovery`` record with ``recovery_time`` is taken as measured."""
    down: dict = {}
    out = []
    for r in sorted(records, key=M.sort_key):
        if r.link == M.UNKNOWN_LINK or r.observer == "SDR":
            continue
        if r.type == "recovery" and r.value("recovery_time") is not None:
            out.append({"link": r.link, "lost_at": r.utc - r.value("recovery_time"), "recovered_at": r.utc,
                        "duration_s": r.value("recovery_time"), "basis": "recorded"})
            down.pop(r.link, None)
            continue
        ok = _outcome(r)
        if ok is False:
            down.setdefault(r.link, r)
        elif ok and r.link in down:
            first = down.pop(r.link)
            gap, basis = M.elapsed_s(first, r)
            out.append({"link": r.link, "lost_at": first.utc, "recovered_at": r.utc,
                        "duration_s": round(max(0.0, gap), 3), "basis": basis})
    return out


def mode_key(r: M.Record) -> str:
    """"fixed:<mode>", "adaptive" or "unknown" from the requested mode of a record."""
    if r.mode_requested is None:
        return "unknown"
    return "adaptive" if r.mode_requested == "auto" else f"fixed:{r.mode_requested}"


def compare(records: Iterable[M.Record], *, min_n: int = 30) -> dict:
    """Frame and message delivery per mode policy and link direction. A verdict only between two policies with at
    least ``min_n`` samples each (transmissions for frames, unique messages for text) and non-overlapping 95 %
    intervals; otherwise "no difference shown". It pools every distance: compare runs that followed the same plan."""
    groups: dict = {}
    for r in records:
        groups.setdefault((r.link, mode_key(r)), []).append(r)
    rows = []
    for (link, key), rs in sorted(groups.items()):
        rows.append({"link": link, "policy": key, "frames": frame_delivery(rs),
                     "messages": delivery_summary(rs)["delivered"]})
    verdicts = []
    for link in sorted({r["link"] for r in rows}):
        mine = [r for r in rows if r["link"] == link and r["policy"] != "unknown"]
        for metric in ("frames", "messages"):
            size = "transmissions" if metric == "frames" else "n"
            have = [r for r in mine if r[metric] and r[metric][size] >= min_n]
            if len(have) < 2:
                verdicts.append({"link": link, "metric": metric, "verdict": "insufficient"})
                continue
            best = max(have, key=lambda r: r[metric]["p"])
            others = [r for r in have if r is not best]
            clear = all(best[metric]["lo"] > o[metric]["hi"] for o in others)
            verdicts.append({"link": link, "metric": metric, "verdict": "better" if clear else "no_difference_shown",
                             "policy": best["policy"] if clear else None})
    return {"rows": rows, "verdicts": verdicts, "min_n": min_n}


RANGE_METRICS = ("voice", "text", "position", "recovery")
# voice "met" needs 20 transmissions; "not met" may be said from MIN_FAIL_CALLS when even the upper bound is below
MIN_FAIL_CALLS = 5
DEFAULT_CRITERIA = {"voice": {"min_lo": 0.80, "min_n": 20},       # transmissions
                    "text": {"min_lo": 0.80, "min_n": 20},        # unique messages
                    "position": {"min_lo": 0.80, "min_n": 20},    # position reports
                    "recovery": {"max_p95_s": 30.0, "min_n": 5}}  # loss -> recovery, seconds


def ranges(by_checkpoint: dict, criteria: Optional[dict] = None, sent: Optional[dict] = None) -> dict:
    """``by_checkpoint``: {nominal_km: [records]}. For each of voice, text, position and recovery separately: the
    farthest checkpoint, reached with every one before it also met, where the criterion holds (lower bound of the 95 %
    interval). ``not_established`` where the samples are too few. These are results AT THE CHECKPOINTS MEASURED, never
    a range claim beyond them; records of a simulated or synthetic category make the whole result non-field.

    A receiver does not know about a transmission or position report it missed entirely. ``sent`` declares how many
    were sent, ``{nominal_km: {"voice": n, "position": n}}``: the missing ones count as lost. Without it, records that
    are not synthetic or simulated can show voice or position as failing, never as met. ``"partial": [name]`` in a
    declaration says that a leg to that checkpoint declared nothing for that metric: it cannot be met there."""
    crit = {k: {**DEFAULT_CRITERIA[k], **(criteria or {}).get(k, {})} for k in RANGE_METRICS}
    kms = sorted(by_checkpoint)
    out: dict = {"checkpoints_km": kms, "criteria": crit, "metrics": {}}
    cats = {r.category for rs in by_checkpoint.values() for r in rs if r.type != "marker"}
    out["field_evidence"] = bool(cats) and cats <= {"HARDWARE"}
    for name in RANGE_METRICS:
        c = crit[name]
        points, best, broken = [], None, False
        for km in kms:
            rs = by_checkpoint[km]
            decl = (sent or {}).get(km, {})
            declared = decl.get(name)
            complete = (declared is not None and name not in decl.get("partial", ())) or (
                declared is None and bool(rs) and {r.category for r in rs} <= {"SYNTHETIC", "SIMULATION"})
            worst = None                                    # the same, with everything of unknown outcome as lost
            if name == "voice":
                calls = received_calls(rs)
                stat = frame_delivery(calls)
                pairs = [(int(min(r.value("frames_received"), r.value("frames_expected"))),
                          int(r.value("frames_expected"))) for r in calls
                         if r.value("frames_received") is not None and (r.value("frames_expected") or 0) > 0]
                uncounted = len(calls) - len(pairs)         # arrived, but nobody counted the frames
                if declared:
                    # a missed one is taken as a typical one; two logs of one call must not hide a missed one
                    size = sorted(n for _, n in pairs)[len(pairs) // 2] if pairs else 1
                    missing = max(0, declared - max(len(pairs), uncounted))
                    if pairs or not uncounted:
                        stat = clustered(pairs + [(0, size)] * missing) if missing or pairs else None
                    extra = max(0, min(uncounted, declared) - len(pairs))
                    if extra:
                        worst = clustered(pairs + [(0, size)] * (missing + extra))
            elif name == "text":
                summary = delivery_summary(rs)
                stat = summary["delivered"]
                open_ = summary["unknown"] + summary["pending"]
                if stat and open_:
                    worst = wilson(stat["k"] if "k" in stat else round(stat["p"] * stat["n"]), stat["n"] + open_)
            elif name == "position":
                stat = position_delivery(rs, sent=declared)
            else:
                d = [e["duration_s"] for e in recovery_events(rs)]
                stat = None if not d else {"n": len(d), "p95_s": percentile(d, 95)}
            if (name == "voice" and stat and MIN_FAIL_CALLS <= stat["transmissions"] < c["min_n"]
                    and stat["hi"] < c["min_lo"]):
                state = "not_met"                           # clearly failing needs fewer calls than clearly working
            elif stat is None or stat["transmissions" if name == "voice" else "n"] < c["min_n"]:
                state = "insufficient"
            elif name == "recovery":
                state = "met" if stat["p95_s"] <= c["max_p95_s"] else "not_met"
            else:
                # a good result with too few independent samples decides nothing; it is not a failure
                state = ("met" if stat["lo"] >= c["min_lo"] else
                         "not_met" if stat["p"] < c["min_lo"] else "insufficient")
            if state == "met" and ((name in ("voice", "position") and not complete)
                                   or (worst is not None and worst["lo"] < c["min_lo"])):
                state = "insufficient"                      # how many were sent, or what became of them, is unknown
            points.append({"km": km, "state": state, "stat": stat})
            if state != "met":
                broken = True                               # nothing beyond an unmet or undecided one is established
            elif not broken:
                best = km
        out["metrics"][name] = {"farthest_met_km": best, "established": best is not None, "points": points}
    return out


def bucket_series(points: list, buckets: int = 300) -> list:
    """Downsample ``[(t, value|None)]`` for a chart: per time bucket the min, mean and max. A bucket without a value
    is kept with None, so a gap is drawn as a gap and never bridged."""
    if not points:
        return []
    points = sorted(points, key=lambda p: p[0])
    if len(points) <= buckets:
        return [{"t": t, "min": v, "mean": v, "max": v, "n": 0 if v is None else 1} for t, v in points]
    t0, t1 = points[0][0], points[-1][0]
    width = (t1 - t0) / buckets or 1.0
    out, cur, vals = [], None, []

    def flush():
        if cur is None:
            return
        out.append({"t": t0 + (cur + 0.5) * width, "min": min(vals) if vals else None,
                    "mean": sum(vals) / len(vals) if vals else None, "max": max(vals) if vals else None,
                    "n": len(vals)})
    for t, v in points:
        b = min(int((t - t0) / width), buckets - 1)
        if b != cur:
            flush()
            if cur is not None and b > cur + 1:
                out.append({"t": t0 + (cur + 1.5) * width, "min": None, "mean": None, "max": None, "n": 0})
            cur, vals = b, []
        if v is not None:
            vals.append(v)
    flush()
    return out
