# SPDX-License-Identifier: MIT
"""One list of transmissions out of several logs of the same experiment (FP3.1 S6).

Logs: what each sender or the operator says was sent (``attempt``), what radio A, radio B, the gateway and an optional
SDR heard, and acknowledgements. A transmission heard by several receivers is ONE transmission.

For the intended receiver (the other radio) each transmission ends as:

* ``received``      it logged it, or its acknowledgement reached the sender
* ``not_received``  it was listening (declared log coverage) or the operator says nothing was heard
* ``unknown``       anything else: no log, a gap in the log, or a match that is not certain

Nothing is matched by guessing. Matching is by id, else by sequence number and time, else by time alone, and only when
exactly one candidate fits both ways. A sequence number alone never matches: it wraps and restarts with the radio.
The SDR says a signal was on the air; it never counts as delivery. Standard library only.
"""
from __future__ import annotations

import csv
import io
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timezone
from statistics import median
from typing import Iterable, Optional

from . import measure as M

RECEIVED, NOT_RECEIVED, UNKNOWN = "received", "not_received", "unknown"
SENDER = {M.A_TO_B: "A", M.B_TO_A: "B"}
PEER = {M.A_TO_B: "B", M.B_TO_A: "A"}
LOG_START, LOG_STOP = "log start", "log stop"       # marker notes of one observer: its log is complete in between


@dataclass
class Settings:
    window_s: float = 3.0              # how far apart two logs of one transmission may be, after clock correction
    id_window_s: float = 600.0         # an id match may be this late (a delayed acknowledgement or delivery)
    # {"B|vgw-events": {"offset_s": 4.0, "uncertainty_s": 1.0}}: declared, overrides the estimate
    clocks: dict = field(default_factory=dict)


@dataclass
class Transmission:
    link: str
    traffic: str
    t: float
    declared: bool
    tx_id: Optional[str] = None
    tx_seq: Optional[int] = None
    tx_boot: Optional[str] = None
    attempt_ids: list = field(default_factory=list)
    observations: dict = field(default_factory=dict)       # "observer|source" -> first Record
    duplicates: int = 0
    acked: bool = False
    ack_delay_s: Optional[float] = None
    declared_not_heard: bool = False
    ambiguous_for: set = field(default_factory=set)        # observers with a log entry that might be this one
    outcome: str = UNKNOWN
    basis: str = ""
    conflict: bool = False

    def to_dict(self) -> dict:
        return {"link": self.link, "traffic": self.traffic, "utc": self.t, "declared": self.declared,
                "tx_id": self.tx_id, "tx_seq": self.tx_seq, "outcome": self.outcome, "basis": self.basis,
                "acked": self.acked, "ack_delay_s": self.ack_delay_s, "observers": self.observers(),
                "duplicates": self.duplicates, "conflict": self.conflict}

    def observers(self) -> list:
        return sorted({k.split("|")[0] for k in self.observations})


def clock_key(r: M.Record) -> str:
    return f"{r.observer}|{r.source}"


class _ByTime:
    """Transmissions of one (link, traffic) in time order, so that a lookup reads only the neighbourhood."""

    def __init__(self, txs: Iterable = ()):
        self.d: dict = {}
        for x in txs:
            self.add(x)

    def add(self, x) -> None:
        times, items = self.d.setdefault((x.link, x.traffic), ([], []))
        i = bisect_right(times, x.t)
        times.insert(i, x.t)
        items.insert(i, x)

    def near(self, link: str, traffic: str, t: float, span: float) -> list:
        times, items = self.d.get((link, traffic), ((), ()))
        return list(items[bisect_left(times, t - span):bisect_right(times, t + span)])


def _traffic(r: M.Record) -> Optional[str]:
    return r.traffic if r.type == "attempt" else r.type if r.type in M.TRAFFIC else None


def _tid(r: M.Record) -> Optional[str]:
    return r.tx_id or (r.delivery.message_key if r.delivery else None)


def _is_sender_side(r: M.Record) -> bool:
    return r.type != "attempt" and r.observer == SENDER.get(r.link)


MIN_ANCHORS = 3                    # agreeing messages before an offset is stated
MIN_UNCERTAINTY_S = 1.0            # a constant delay of one path looks exactly like a clock offset


def estimate_clocks(attempts: list, observations: list, window_s: float = 3.0) -> dict:
    """What is known about each other log's clock against the sender's log, from pairs that share an id.

    A pair shows offset + delivery delay, and the delay is never negative. So an offset is stated only when most pairs,
    and at least ``MIN_ANCHORS``, agree within ``window_s``; late ones are left out of it. Otherwise the basis is
    ``insufficient`` and no offset is given; ``unverified`` when there is no pair at all. ``suspect`` says the pairs
    show that the clocks differ (or one stepped) without saying by how much: times of that log are then not used."""
    by_id: dict = {}
    tries: dict = {}
    for a in attempts:
        if _tid(a):
            by_id[(a.link, _tid(a))] = a
            tries.setdefault((a.link, _tid(a)), []).append(a.utc)
    # sent more than once under one id: which try was heard is not known, so the pair says nothing about the clock (S8-70)
    by_id = {k: a for k, a in by_id.items() if max(tries[k]) - min(tries[k]) <= MIN_UNCERTAINTY_S}
    anchors: dict = {}
    sender_keys = {clock_key(a) for a in attempts}
    seen: dict = {}
    for o in observations:
        key = clock_key(o)
        if key not in sender_keys and not _is_sender_side(o):
            seen.setdefault(key, [])
        a = by_id.get((o.link, _tid(o)))
        if a is not None and not _is_sender_side(o) and key != clock_key(a):
            first = anchors.setdefault(key, {})
            pair = (a.utc, o.utc - a.utc)
            if (o.link, _tid(o)) not in first or pair[1] < first[(o.link, _tid(o))][1]:
                first[(o.link, _tid(o))] = pair              # one message is one piece of evidence
    out = {key: {"basis": "unverified", "offset_s": None, "uncertainty_s": None, "anchors": 0} for key in seen}
    for key, by_message in anchors.items():
        pts = sorted(by_message.values())
        slope = 0.0
        if len(pts) >= 5 and pts[-1][0] - pts[0][0] >= 600:
            step = max(1, len(pts) // 100)
            s = pts[::step]
            slopes = [(b[1] - a[1]) / (b[0] - a[0]) for i, a in enumerate(s) for b in s[i + 1:] if b[0] - a[0] > 60]
            slope = median(slopes) if slopes else 0.0
        t0 = pts[0][0]
        flat = sorted(d - slope * (t - t0) for t, d in pts)
        centre = median(flat)
        agree = [d for d in flat if abs(d - centre) <= window_s]
        early = flat[0] < -window_s                          # heard before it was sent
        if len(agree) >= MIN_ANCHORS and 2 * len(agree) > len(flat):
            offset = median(agree)
            if flat[0] < offset - window_s:                  # earlier than the agreed offset allows: a clock stepped
                out[key] = {"basis": "insufficient", "offset_s": None, "uncertainty_s": None, "anchors": len(pts),
                            "suspect": True}
                continue
            unc = max(MIN_UNCERTAINTY_S, max(abs(d - offset) for d in agree))
            out[key] = {"offset_s": round(offset, 3), "drift_ppm": round(slope * 1e6, 2), "t0": t0,
                        "anchors": len(pts), "agreeing": len(agree), "uncertainty_s": round(unc, 3),
                        "basis": "estimated"}
            continue
        far = [d for d in flat if abs(d) > window_s]
        together = len(far) == len(flat) and len(far) >= 2 and any(b - a <= window_s for a, b in zip(far, far[1:]))
        out[key] = {"basis": "insufficient", "offset_s": None, "uncertainty_s": None, "anchors": len(pts),
                    "suspect": early or together}
    return out


def _corrected(o: M.Record, clocks: dict) -> tuple[float, float]:
    c = clocks.get(clock_key(o))
    if not c or c.get("offset_s") is None:
        return o.utc, 0.0
    drift = c.get("drift_ppm", 0.0) * 1e-6 * (o.utc - c.get("t0", o.utc))
    return o.utc - c["offset_s"] - drift, c.get("uncertainty_s", 0.0)


def _coverage(records: list) -> dict:
    """observer -> [(from, to)] from "log start" / "log stop" markers. A new start without a stop (a reboot) closes
    nothing: the interrupted interval is not covered."""
    out: dict = {}
    open_at: dict = {}
    for r in sorted(records, key=M.sort_key):
        if r.type != "marker":
            continue
        if r.note == LOG_START:
            open_at[r.observer] = r.utc
        elif r.note == LOG_STOP and r.observer in open_at:
            out.setdefault(r.observer, []).append((open_at.pop(r.observer), r.utc))
    return out


def reconcile(records: Iterable[M.Record], settings: Optional[Settings] = None) -> dict:
    st = settings or Settings()
    tl = M.Timeline()
    tl.extend(records)
    rs = tl.sorted()
    attempts = [r for r in rs if r.type == "attempt" and r.heard is None]
    statements = [r for r in rs if r.type == "attempt" and r.heard is not None]
    obs = [r for r in rs if r.type in M.TRAFFIC and r.link in SENDER]
    clocks = {**estimate_clocks(attempts, obs, st.window_s), **{k: {**v, "basis": "declared"} for k, v in st.clocks.items()}}

    txs: list[Transmission] = []
    by_id: dict = {}
    dup_attempts = 0
    for a in attempts:
        key = (a.link, a.traffic, _tid(a))
        if _tid(a) and key in by_id:
            by_id[key].attempt_ids.append(a.event_id)
            dup_attempts += 1
            continue
        x = Transmission(a.link, a.traffic, a.utc, True, _tid(a), a.tx_seq, a.tx_boot, [a.event_id])
        txs.append(x)
        if _tid(a):
            by_id[key] = x

    def put(x: Transmission, o: M.Record, t: float) -> None:
        if _is_sender_side(o):                            # the sender's own record: only an acknowledgement says more
            if o.delivery and o.delivery.state == "ACKNOWLEDGED":
                x.acked = True
                x.ack_delay_s = o.delivery.latency_s if o.delivery.latency_s is not None else round(max(0.0, t - x.t), 3)
        elif clock_key(o) in x.observations:            # the same log twice
            x.duplicates += 1
        else:
            x.observations[clock_key(o)] = o

    # 1. by id
    rest = []
    for o in obs:
        t, _ = _corrected(o, clocks)
        x = by_id.get((o.link, _traffic(o), _tid(o))) if _tid(o) else None
        if x is not None and abs(t - x.t) <= st.id_window_s:
            put(x, o, t)
        else:
            rest.append((o, t))

    # a clock shown to be off, by an unknown amount: its times pair nothing and its log covers nothing
    suspect = {k for k, c in clocks.items() if c.get("suspect")}
    unplaced = [(o, t) for o, t in rest if clock_key(o) in suspect and not _is_sender_side(o)]
    rest = [(o, t) for o, t in rest if not (clock_key(o) in suspect and not _is_sender_side(o))]
    for o, _t in unplaced:
        for x in txs:
            if x.link == o.link and x.traffic == _traffic(o):
                x.ambiguous_for.add(o.observer)

    # 2. by sequence number with time, then by time alone: only a unique match in both directions
    ambiguous = len(unplaced)
    for use_seq in (True, False):
        pending, keep = [], []
        for o, t in rest:
            (pending if (o.tx_seq is not None) == use_seq and not _is_sender_side(o) else keep).append((o, t))
        cand: list = []
        index = _ByTime(txs)
        for o, t in pending:
            _, unc = _corrected(o, clocks)
            c = [x for x in index.near(o.link, _traffic(o), t, st.window_s + unc) if not (_tid(o) and x.tx_id and x.tx_id != _tid(o))]
            if use_seq:
                c = [x for x in c if x.tx_seq == o.tx_seq and not (o.tx_boot and x.tx_boot and o.tx_boot != x.tx_boot)]
            cand.append(c)
        claims: dict = {}
        for (o, _t), c in zip(pending, cand):
            for x in c:
                claims.setdefault((id(x), clock_key(o)), []).append(o)
        for (o, t), c in zip(pending, cand):
            if not c:
                keep.append((o, t))
                continue
            if len(c) == 1:
                rivals = claims[(id(c[0]), clock_key(o))]
                # an identical second entry of one observer is a duplicate, not a rival
                if len({(r.utc, r.tx_seq) for r in rivals}) == 1:
                    put(c[0], o, t)
                    continue
            ambiguous += 1
            for x in c:
                x.ambiguous_for.add(o.observer)
        rest = keep

    # 3. heard but never declared: it was sent. Group receivers of one moment; never mix with a declared one.
    undeclared: list[Transmission] = []
    unmatched_sender = 0
    heard_index, heard_ids = _ByTime(), {}
    for o, t in sorted(rest, key=lambda p: p[1]):
        if _is_sender_side(o):
            unmatched_sender += 1
            if not (o.delivery and o.delivery.state == "ACKNOWLEDGED"):
                continue
        tid = _tid(o)
        same = heard_ids.get((o.link, _traffic(o), tid), []) if tid else []
        near = same + [x for x in heard_index.near(o.link, _traffic(o), t, st.window_s)
                       if not (tid and x.tx_id) and clock_key(o) not in x.observations]
        near = [x for x in near if not (o.tx_seq is not None and x.tx_seq is not None and o.tx_seq != x.tx_seq)]
        if len(near) == 1:
            x = near[0]
        else:
            x = Transmission(o.link, _traffic(o), t, False, tid, o.tx_seq, o.tx_boot)
            undeclared.append(x)
            heard_index.add(x)
            if tid:
                heard_ids.setdefault((x.link, x.traffic, tid), []).append(x)
        put(x, o, t)
    txs += undeclared

    # operator statements ("nothing heard") about a declared transmission
    declared = _ByTime(x for x in txs if x.declared)
    for s in statements:
        near = [by_id[(s.link, s.traffic, s.tx_id)]] if (s.link, s.traffic, s.tx_id) in by_id else \
            declared.near(s.link, s.traffic, s.utc, st.id_window_s)
        c = [x for x in near
             if ((s.tx_id and x.tx_id == s.tx_id) or (not s.tx_id and s.tx_seq is not None and x.tx_seq == s.tx_seq
                                                      and abs(x.t - s.utc) <= st.id_window_s)
                  or (not s.tx_id and s.tx_seq is None and abs(x.t - s.utc) <= st.window_s))]
        if len(c) != 1:
            ambiguous += 1
        elif s.heard is False:
            c[0].declared_not_heard = True
        else:
            c[0].observations.setdefault(clock_key(s), s)

    cover = _coverage(rs)
    for key in suspect:
        cover.pop(key.split("|")[0], None)
    for x in txs:
        peer = PEER[x.link]
        heard = peer in x.observers()
        if heard or x.acked:
            x.outcome, x.basis = RECEIVED, "peer_log" if heard else "acknowledgement"
            x.conflict = x.declared_not_heard
        elif x.declared_not_heard:
            x.outcome, x.basis = NOT_RECEIVED, "operator"
        elif peer in x.ambiguous_for:
            x.outcome, x.basis = UNKNOWN, "ambiguous_match"
        elif any(a + st.window_s <= x.t <= b - st.window_s for a, b in cover.get(peer, ())):
            x.outcome, x.basis = NOT_RECEIVED, "log_coverage"
        else:
            x.outcome, x.basis = UNKNOWN, "no_log"

    counts: dict = {}
    for x in txs:
        c = counts.setdefault(x.link, {}).setdefault(x.traffic, {
            "sent_declared": 0, "undeclared": 0, RECEIVED: 0, NOT_RECEIVED: 0, UNKNOWN: 0, "acknowledged": 0,
            "duplicate_observations": 0, "conflicts": 0, "sdr_only": 0,
            "declared_received": 0, "declared_not_received": 0})
        c["sent_declared" if x.declared else "undeclared"] += 1
        c[x.outcome] += 1
        if x.declared and x.outcome != UNKNOWN:           # unknown ones are counted apart: a report gives no rate while any remain
            c["declared_" + x.outcome] += 1
        c["acknowledged"] += x.acked
        c["duplicate_observations"] += x.duplicates
        c["conflicts"] += x.conflict
        c["sdr_only"] += "SDR" in x.observers() and PEER[x.link] not in x.observers()
    return {"transmissions": sorted(txs, key=lambda x: (x.t, x.link)), "counts": counts, "clocks": clocks,
            "ambiguous_entries": ambiguous, "duplicate_attempts": dup_attempts,
            "duplicate_events": tl.counters["duplicate"], "conflicting_events": tl.counters["conflict"],
            "sender_entries_unmatched": unmatched_sender, "coverage": cover, "clock_unplaced": len(unplaced)}


# ---- the hand-written fallback: a field sheet ---------------------------------------------------------------------------
SHEET_COLUMNS = ("utc", "observer", "direction", "traffic", "event", "seq", "id", "mode", "words_correct",
                 "words_total", "note")
SHEET_EVENTS = ("sent", "heard", "not_heard", "acked", "log_start", "log_stop")
SHEET_CODEC = {"imbe": "imbe_4400", "imbe_4400": "imbe_4400", "c2_3200": "codec2_3200", "codec2_3200": "codec2_3200",
               "c2_1600": "codec2_1600", "codec2_1600": "codec2_1600", "": None}
CODEC_MODE = {"imbe_4400": "hd_live", "codec2_3200": "m17_3200", "codec2_1600": "m17_1600"}
MAX_SHEET_ROWS = 5000


def parse_sheet(text: str, experiment_id: str, *, category: str = "HARDWARE") -> tuple[list, list]:
    """A hand-filled CSV -> (records, errors). The handheld keeps no log we can rely on, so this is enough on its own.
    ``utc`` is ISO 8601 with Z or an offset (a time without a zone is refused)."""
    try:
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        rows = list(reader) if reader.fieldnames else []
    except csv.Error as e:
        return [], [{"line": 1, "error": str(e)[:200], "message": "הקובץ אינו CSV תקין"}]
    if not reader.fieldnames or not {"utc", "event"} <= set(reader.fieldnames):
        return [], [{"line": 1, "error": f"columns: {', '.join(SHEET_COLUMNS)}"}]
    records, errors = [], []
    for n, row in enumerate(rows, start=2):
        if n > MAX_SHEET_ROWS + 1:
            errors.append({"line": n, "error": "too many rows"})
            break
        g = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(g.values()):
            continue
        try:
            when = datetime.fromisoformat(g.get("utc", "").replace("Z", "+00:00"))
            if when.tzinfo is None:
                raise ValueError("utc needs a time zone (end it with Z)")
            utc, event = when.astimezone(timezone.utc).timestamp(), g.get("event", "")
            if event not in SHEET_EVENTS:
                raise ValueError(f"event: one of {', '.join(SHEET_EVENTS)}")
            eid = f"sheet:{int(utc * 1000)}:{g.get('observer')}:{event}:{g.get('direction')}:{g.get('traffic')}:" \
                  f"{g.get('seq') or g.get('id') or ''}"
            base = dict(event_id=eid, experiment_id=experiment_id, utc=utc, source="field-sheet", category=category,
                        note=g.get("note")[:200] if g.get("note") else None)
            if event in ("log_start", "log_stop"):
                base["note"] = LOG_START if event == "log_start" else LOG_STOP
                records.append(M.Record(type="marker", observer=g["observer"], **base))
                continue
            link = g.get("direction", "")
            if link not in SENDER:
                raise ValueError("direction: a_to_b or b_to_a")
            codec = SHEET_CODEC[g.get("mode", "").lower()]
            base.update(link=link, codec=codec, mode_requested=CODEC_MODE.get(codec),
                        tx_seq=int(g["seq"]) if g.get("seq") else None, tx_id=g.get("id") or None)
            traffic = g.get("traffic", "")
            sender, peer = SENDER[link], PEER[link]
            metrics = []
            for name in ("words_correct", "words_total"):
                if g.get(name):
                    metrics.append(M.metric(name, int(g[name]), source="listener"))
            if len(metrics) == 2 and metrics[0].value > metrics[1].value:
                raise ValueError("words_correct is larger than words_total")
            if event == "sent":
                records.append(M.Record(type="attempt", observer=g.get("observer") or sender, traffic=traffic, **base))
            elif event in ("heard", "not_heard"):
                records.append(M.Record(type="attempt", observer=g.get("observer") or peer, traffic=traffic,
                                        heard=event == "heard", metrics=tuple(metrics), **base))
            else:                                         # acked: seen on the sender's screen
                records.append(M.Record(type="message", observer=sender, delivery=M.Delivery(
                    g.get("id") or f"{link}:{g.get('seq')}", "ACKNOWLEDGED"), **base))
        except (ValueError, KeyError, TypeError, OverflowError) as e:
            if len(errors) < 50:
                errors.append({"line": n, "field": getattr(e, "field", None), "error": str(e)[:200],
                               "message": M.hebrew_error(f"שורה {n}", e)})
    return records, errors
