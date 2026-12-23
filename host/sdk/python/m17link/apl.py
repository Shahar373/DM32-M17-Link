# SPDX-License-Identifier: MIT
"""M17Link application layer (docs/protocol/APP_LAYER.md): messages and files over any bearer.

Text, binary datagrams and files are cut into fragments that fit the bearer's MTU and put back together at the far end.
Each message has a CRC-32 over the whole content on top of the bearer's own per-packet integrity. Two modes:

* confirmed: the receiver answers with a selective acknowledgement (a bitmap of the fragments it holds); the sender
  re-sends only what is missing, gives up after `max_retries` rounds, and can resume later from the last bitmap.
* unconfirmed: nothing is ever sent back. Used for broadcasts and for receivers that cannot transmit, such as a
  receive-only SDR or a radio running an RX-only image. Fragments may be repeated `repeats` times for robustness; the
  sender ends in SENT_UNCONFIRMED, never DELIVERED.

This layer runs on the host. It does not change the M17 air protocol: every fragment is an ordinary M17 packet
(type 0x00 RAW by default) or stream datagram, so other M17 equipment sees valid frames, but only M17Link peers can
read the messages. No encryption is added or bypassed.

Wire format (all integers big-endian), header byte 0 = version << 4 | type:

  DATA    v|1  flags  id:u16  idx:u16  count:u16  [idx 0: kind:u8 total:u32 crc32:u32 nlen:u8 name]  chunk
  ACK     v|2  flags  id:u16  count:u16  bitmap[ceil(count/8)]        flags: COMPLETE, REJECTED, UNKNOWN
  CANCEL  v|3  0      id:u16
  QUERY   v|4  0      id:u16                                          the receiver answers with an ACK
"""
from __future__ import annotations

import collections
import enum
import itertools
import random
import struct
import threading
import time
import zlib
from dataclasses import dataclass

from .bearer import Bearer, BearerError, packet_air_time

VERSION = 1
T_DATA, T_ACK, T_CANCEL, T_QUERY = 1, 2, 3, 4
F_ACK_MODE = 0x01        # DATA: the sender wants acknowledgements
F_ACK_REQ = 0x02         # DATA: answer now (last fragment of a round)
F_COMPLETE = 0x04        # ACK: whole message received and its CRC-32 is good
F_REJECTED = 0x08        # ACK: the receiver will not take this message (too large, bad CRC, out of storage)
F_UNKNOWN = 0x10         # ACK: no state for this id (answer to a QUERY)

KIND_TEXT, KIND_BINARY, KIND_FILE = 1, 2, 3
DATA_HDR = 8
FIRST_HDR = 18           # DATA_HDR + kind, total, crc32, name length; + name
MAX_NAME = 64


class MsgState(str, enum.Enum):
    QUEUED = "queued"
    SENDING = "sending"
    WAITING_ACK = "waiting-ack"
    DELIVERED = "delivered"                  # the receiver confirmed the whole message (CRC-32 good)
    SENT_UNCONFIRMED = "sent-unconfirmed"    # unconfirmed mode: sent, nobody can say whether it arrived
    FAILED = "failed"                        # retries used up; resume() may continue from the last bitmap
    REJECTED = "rejected"
    CANCELLED = "cancelled"


FINAL = {MsgState.DELIVERED, MsgState.SENT_UNCONFIRMED, MsgState.FAILED, MsgState.REJECTED, MsgState.CANCELLED}


@dataclass
class Message:
    """A message as delivered to the application."""
    src: str
    kind: int
    data: bytes
    name: str = ""
    msg_id: int = 0
    fragments: int = 0
    received_at: float = 0.0

    @property
    def text(self) -> str:
        return self.data.decode("utf-8", "replace")


@dataclass
class Stats:
    app_bytes_sent: int = 0          # content of messages that reached DELIVERED or SENT_UNCONFIRMED
    app_bytes_received: int = 0
    wire_bytes_sent: int = 0         # everything handed to the bearer: headers, retries, ACKs, queries
    wire_packets_sent: int = 0
    fragments_sent: int = 0
    fragments_resent: int = 0
    acks_sent: int = 0
    queries_sent: int = 0
    messages_delivered: int = 0
    messages_received: int = 0
    duplicates_dropped: int = 0
    crc_failures: int = 0
    malformed: int = 0
    evicted_partials: int = 0
    rejected_storage: int = 0
    acks_held: int = 0               # answers kept for the operator (ack_mode="manual")

    def overhead(self) -> float | None:
        """Wire bytes per application byte, minus 1 (0.10 = 10 % overhead). None before anything was sent."""
        return None if not self.app_bytes_sent else self.wire_bytes_sent / self.app_bytes_sent - 1.0


class OutMessage:
    def __init__(self, ep: "Endpoint", msg_id: int, dst: str, kind: int, data: bytes, name: str, confirmed: bool,
                 repeats: int):
        self.ep, self.id, self.dst, self.kind, self.data, self.name = ep, msg_id, dst, kind, data, name
        self.confirmed, self.repeats = confirmed, max(1, repeats)
        self.crc = zlib.crc32(data) & 0xFFFFFFFF
        self.chunks = ep._split(data, name)
        self.count = len(self.chunks)
        self.acked: set[int] = set()
        self.pending: collections.deque[int] = collections.deque(range(self.count))
        self.round_repeat = 1
        self.state = MsgState.QUEUED
        self.retries = 0
        self.deadline = 0.0
        self.error: str | None = None
        self.created = time.monotonic()
        self.finished: float | None = None
        self.wire_bytes = 0
        self.fragments_sent = 0          # every fragment handed to the bearer, repeats included
        self.fragments_resent = 0        # of those, fragments sent before (selective retransmission)
        self.sent_once: set[int] = set()
        self.ack_rounds = 0              # acknowledgements received for this message
        self._done = threading.Event()
        self._xfer = None

    @property
    def missing(self) -> list[int]:
        """Fragments the receiver has not confirmed (all of them until the first acknowledgement)."""
        return [i for i in range(self.count) if i not in self.acked]

    @property
    def progress(self) -> float:
        if self.state in (MsgState.DELIVERED, MsgState.SENT_UNCONFIRMED):
            return 1.0
        return len(self.acked) / self.count if self.confirmed else 1.0 - len(self.pending) / self.count

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    @property
    def done(self) -> bool:
        return self._done.is_set()

    def cancel(self) -> None:
        self.ep.cancel(self)

    def _finish(self, state: MsgState, error: str | None = None) -> None:
        self.state, self.error, self.finished = state, error, time.monotonic()
        self._done.set()

    def __repr__(self) -> str:
        return f"OutMessage({self.id:#06x} -> {self.dst}, {len(self.data)} B, {self.count} frags, {self.state.value})"


class _Partial:
    __slots__ = ("src", "id", "count", "frags", "kind", "total", "crc", "name", "confirmed", "last", "size")

    def __init__(self, src: str, msg_id: int, count: int):
        self.src, self.id, self.count = src, msg_id, count
        self.frags: dict[int, bytes] = {}
        self.kind = self.total = self.crc = None
        self.name = ""
        self.confirmed = False
        self.last = time.monotonic()
        self.size = 0

    def bitmap(self) -> bytes:
        b = bytearray((self.count + 7) // 8)
        for i in self.frags:
            b[i >> 3] |= 1 << (i & 7)
        return bytes(b)


def _bitmap_set(bm: bytes, count: int) -> set[int]:
    return {i for i in range(count) if i >> 3 < len(bm) and bm[i >> 3] >> (i & 7) & 1}


class Endpoint:
    """One station's application layer over one bearer.

    rx_only=True (or a bearer that cannot transmit) makes this a pure listener: it reassembles and delivers, and never
    sends an acknowledgement, whatever the sender asked for.
    """

    def __init__(self, bearer: Bearer, own: str, *, ack_timeout: float = 3.0, max_retries: int = 4,
                 max_message: int = 1 << 20, max_partials: int = 16, max_partial_bytes: int = 4 << 20,
                 partial_ttl: float = 600.0, dedup_window: int = 256, rx_only: bool = False, seed: int | None = None,
                 tick: float = 0.01, tx_gap: float = 0.0, ack_mode: str = "auto", fragment_mtu: int | None = None):
        """tx_gap: half-duplex guard in seconds. When > 0, nothing is submitted until tx_gap has passed since our
        previous transmission was handed over AND since the last datagram we received. A stream bearer reports a
        datagram sent when its last frame is written, while the radio still airs a few buffered frames, and the far
        radio needs time to switch from receive to transmit; without the guard the next fragment or the receiver's
        ACK collides with that tail (docs/architecture/FILE_TRANSFER.md). 0 keeps the original behaviour. With the
        stream bearer's CR-005 completion wait and its listen-before-talk (turnaround_s), 0 is the recommended value.

        ack_mode: who decides that this station transmits acknowledgements (Q-4).
          "auto"    answer at once (the original behaviour; simulations, unattended links the owner allowed)
          "manual"  keep each answer in pending_acks() until the operator calls send_pending_acks(): no automatic
                    transmission; the far end's ack_timeout must leave the operator time to press Send
          "never"   receive only: never answer (as rx_only, but the endpoint can still send its own messages)

        fragment_mtu: send fragments of at most this many bytes instead of the bearer's MTU (smaller fragments
        survive frame loss better; tools/benchmark/adaptive_transport.py). Receivers need no setting."""
        if ack_mode not in ("auto", "manual", "never"):
            raise ValueError("ack_mode is auto, manual or never")
        self.ack_mode = ack_mode
        self._held: collections.deque = collections.deque(maxlen=64)
        self.b, self.own = bearer, own.upper()
        self.ack_timeout, self.max_retries = ack_timeout, max_retries
        self.max_message, self.max_partials, self.max_partial_bytes = max_message, max_partials, max_partial_bytes
        self.partial_ttl, self.dedup_window = partial_ttl, dedup_window
        self.rx_only = rx_only or not bearer.capabilities.can_transmit
        self.stats = Stats()
        mtu = bearer.capabilities.mtu if fragment_mtu is None else min(fragment_mtu, bearer.capabilities.mtu)
        self.frag_payload = mtu - DATA_HDR
        if not self.rx_only and self.frag_payload < FIRST_HDR - DATA_HDR + MAX_NAME + 16:
            raise BearerError(f"fragment MTU {mtu} B is too small for this layer")
        # An ACK bitmap must fit one bearer payload: that bounds the fragments of one message.
        self.max_fragments = min(0xFFFF, (bearer.capabilities.mtu - 6) * 8) if bearer.capabilities.mtu > 6 else 0
        self._ids = itertools.count(random.Random(seed).randrange(1 << 16))
        self._lock = threading.RLock()
        self._out: dict[int, OutMessage] = {}
        self._order: collections.deque[int] = collections.deque()
        self._partials: collections.OrderedDict = collections.OrderedDict()
        self._partial_bytes = 0
        self._seen: collections.OrderedDict = collections.OrderedDict()   # (src, id) -> (crc, count, proved until, asked for its first fragment, completed at) of completed messages
        self.recent = 60.0                                  # seconds in which a question about a completed message is answered at once
        self._inbox: collections.deque[Message] = collections.deque(maxlen=1024)
        self._cv = threading.Condition(self._lock)
        self._listeners: list = []
        self._ctl: collections.deque[tuple[str, bytes]] = collections.deque(maxlen=64)
        self._stop = threading.Event()
        self._tick = tick
        self.tx_gap = tx_gap
        self._last_xfer = None
        self._last_tx_end = 0.0
        self._last_rx = 0.0
        bearer.on_receive(self._on_datagram)
        self._thread = threading.Thread(target=self._run, name="m17link-apl", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    # ---- sending --------------------------------------------------------------------------------------------------
    def _split(self, data: bytes, name: str) -> list[bytes]:
        first = self.frag_payload - (FIRST_HDR - DATA_HDR) - len(name.encode())
        out = [data[:first]]
        rest = data[first:]
        out += [rest[i:i + self.frag_payload] for i in range(0, len(rest), self.frag_payload)]
        if len(out) > self.max_fragments:
            raise ValueError(f"message needs {len(out)} fragments, more than {self.max_fragments} on this bearer")
        return out

    def send(self, dst: str, data: bytes, *, kind: int = KIND_BINARY, name: str = "", confirmed: bool = True,
             repeats: int = 1) -> OutMessage:
        if self.rx_only:
            raise BearerError("this endpoint cannot transmit (receive-only)")
        if len(data) > self.max_message:
            raise ValueError(f"message over {self.max_message} B")
        if len(name.encode()) > MAX_NAME:
            raise ValueError("name too long")
        if dst.upper() in ("@ALL", "ALL", "*") and confirmed:
            raise ValueError("a broadcast cannot be confirmed: use confirmed=False")
        with self._lock:
            mid = next(self._ids) & 0xFFFF
            while mid in self._out:
                mid = next(self._ids) & 0xFFFF
            m = OutMessage(self, mid, dst.upper(), kind, bytes(data), name, confirmed, repeats)
            self._out[mid] = m
            self._order.append(mid)
        return m

    def send_text(self, dst: str, text: str, **kw) -> OutMessage:
        return self.send(dst, text.encode("utf-8"), kind=KIND_TEXT, **kw)

    def send_file(self, dst: str, path: str, **kw) -> OutMessage:
        import os
        with open(path, "rb") as f:
            data = f.read()
        return self.send(dst, data, kind=KIND_FILE, name=os.path.basename(path)[:MAX_NAME], **kw)

    def cancel(self, m: OutMessage) -> None:
        with self._lock:
            if m.done:
                return
            if m._xfer is not None:
                m._xfer.cancel()
            if m.confirmed and m.state != MsgState.QUEUED:
                self._ctl.append((m.dst, struct.pack(">BBH", VERSION << 4 | T_CANCEL, 0, m.id)))
            m._finish(MsgState.CANCELLED)

    def resume(self, m: OutMessage) -> OutMessage:
        """Continue a FAILED confirmed message: ask the receiver what it holds, then send only what is missing."""
        with self._lock:
            if m.state != MsgState.FAILED or not m.confirmed:
                raise ValueError(f"only a failed confirmed message can be resumed (is {m.state.value})")
            m._done.clear()
            m.retries, m.error = 0, None
            m.pending.clear()
            m.state = MsgState.WAITING_ACK
            m.deadline = 0.0          # query at once
            if m.id not in self._order:
                self._order.append(m.id)
        return m

    def _hdr(self, m: OutMessage, idx: int, flags: int) -> bytes:
        h = struct.pack(">BBHHH", VERSION << 4 | T_DATA, flags, m.id, idx, m.count)
        if idx == 0:
            nm = m.name.encode()
            h += struct.pack(">BIIB", m.kind, len(m.data), m.crc, len(nm)) + nm
        return h

    def _submit(self, dst: str, payload: bytes, m: OutMessage | None = None):
        t = self.b.submit(dst, payload)
        self._last_xfer, self._last_tx_end = t, 0.0
        self.stats.wire_bytes_sent += len(payload)
        self.stats.wire_packets_sent += 1
        if m is not None:
            m.wire_bytes += len(payload)
            m._xfer = t
        return t

    def _busy(self) -> bool:
        return any(o._xfer is not None and not o._xfer.done for o in self._out.values())

    def _guard(self, now: float) -> bool:
        """True while the half-duplex guard (tx_gap) forbids a new transmission."""
        if self.tx_gap <= 0:
            return False
        t = self._last_xfer
        if t is not None:
            if not t.done:
                return True
            if not self._last_tx_end:
                self._last_tx_end = now
            if now < self._last_tx_end + self.tx_gap:
                return True
        return now < self._last_rx + self.tx_gap

    def _step_sender(self) -> None:
        now = time.monotonic()
        if self._guard(now):
            return
        if self._ctl and not self._busy():
            dst, p = self._ctl.popleft()
            try:
                self._submit(dst, p)
            except BearerError as e:
                if "queue full" in str(e):
                    self._ctl.appendleft((dst, p))     # try again next tick; anything else is dropped
            except ValueError:
                pass
            return
        for mid in list(self._order):
            m = self._out.get(mid)
            if m is None or m.done:
                self._order.remove(mid)
                continue
            if m._xfer is not None and not m._xfer.done:
                return                                  # one transmission at a time, in order
            if m.state in (MsgState.QUEUED, MsgState.SENDING):
                if not m.pending:
                    if not m.confirmed and m.round_repeat < m.repeats:
                        m.round_repeat += 1
                        m.pending.extend(range(m.count))
                    elif not m.confirmed:
                        self.stats.app_bytes_sent += len(m.data)
                        m._finish(MsgState.SENT_UNCONFIRMED)
                        continue
                    else:
                        m.state, m.deadline = MsgState.WAITING_ACK, now + self.ack_timeout
                        continue
                idx = m.pending[0]
                last = len(m.pending) == 1 and (m.confirmed or m.round_repeat == m.repeats)
                flags = (F_ACK_MODE if m.confirmed else 0) | (F_ACK_REQ if last and m.confirmed else 0)
                try:
                    self._submit(m.dst, self._hdr(m, idx, flags) + m.chunks[idx], m)
                except BearerError as e:
                    if "queue full" in str(e):
                        return
                    m._finish(MsgState.FAILED, str(e))
                    continue
                m.pending.popleft()
                m.state = MsgState.SENDING
                self.stats.fragments_sent += 1
                m.fragments_sent += 1
                if idx in m.sent_once:
                    m.fragments_resent += 1
                m.sent_once.add(idx)
                return
            if m.state == MsgState.WAITING_ACK and now >= m.deadline:
                if m.retries >= self.max_retries:
                    m._finish(MsgState.FAILED, f"no acknowledgement after {m.retries} retries")
                    continue
                m.retries += 1
                try:
                    self._submit(m.dst, struct.pack(">BBH", VERSION << 4 | T_QUERY, 0, m.id), m)
                except BearerError:
                    return
                self.stats.queries_sent += 1
                m.deadline = now + self.ack_timeout
                return

    def _on_ack(self, src: str, mid: int, flags: int, count: int, bm: bytes) -> None:
        m = self._out.get(mid)
        if m is None or m.done or not m.confirmed or src != m.dst:
            return
        # UNKNOWN ("I have nothing of this message") carries count 0: it must still trigger a full resend, or a
        # message whose every fragment was lost would wait for an ACK that never comes (found by the soak test).
        if count != m.count and not flags & F_UNKNOWN:
            return
        m.ack_rounds += 1
        if flags & F_COMPLETE:
            m.acked = set(range(m.count))
            self.stats.app_bytes_sent += len(m.data)
            self.stats.messages_delivered += 1
            m._finish(MsgState.DELIVERED)
            return
        if flags & F_REJECTED:
            m._finish(MsgState.REJECTED, "the receiver refused the message")
            return
        have = set() if flags & F_UNKNOWN else _bitmap_set(bm, m.count)
        m.acked = have
        missing = [i for i in range(m.count) if i not in have]
        self.stats.fragments_resent += len(missing)
        m.pending = collections.deque(missing)
        m.state = MsgState.SENDING

    # ---- receiving ------------------------------------------------------------------------------------------------
    def _answer(self, dst: str, payload: bytes) -> None:
        if self.rx_only or self.ack_mode == "never":
            return
        if self.ack_mode == "manual":
            # one pending answer per (peer, message): a newer bitmap replaces an older one
            for i, (d, p) in enumerate(self._held):
                if d == dst and p[2:4] == payload[2:4]:
                    del self._held[i]
                    break
            self._held.append((dst, payload))
            self.stats.acks_held += 1
            return
        self._ctl.append((dst, payload))
        self.stats.acks_sent += 1

    def pending_acks(self) -> list[dict]:
        """Answers waiting for the operator (ack_mode="manual")."""
        with self._lock:
            out = []
            for dst, p in self._held:
                flags, mid, count = p[1], *struct.unpack(">HH", p[2:6])
                have = len(_bitmap_set(p[6:], count)) if count else 0
                out.append({"to": dst, "id": mid, "complete": bool(flags & F_COMPLETE), "have": have,
                            "count": count, "unknown": bool(flags & F_UNKNOWN), "rejected": bool(flags & F_REJECTED)})
            return out

    def send_pending_acks(self) -> int:
        """The operator's go-ahead: transmit every waiting answer. Returns how many were queued."""
        with self._lock:
            n = len(self._held)
            while self._held:
                self._ctl.append(self._held.popleft())
                self.stats.acks_sent += 1
            return n

    def discard_pending_acks(self) -> int:
        with self._lock:
            n = len(self._held)
            self._held.clear()
            return n

    def _ack(self, p: _Partial | None, src: str, mid: int, count: int, flags: int, bm: bytes = b"") -> None:
        if p is not None:
            bm = p.bitmap()
        self._answer(src, struct.pack(">BBHH", VERSION << 4 | T_ACK, flags, mid, count) + bm)

    def _on_datagram(self, d) -> None:
        if d.dst not in (self.own, "@ALL", "local", "?") and not d.dst.startswith("#"):
            return
        self._last_rx = time.monotonic()
        p = d.payload
        try:
            if len(p) < 4 or p[0] >> 4 != VERSION:
                raise ValueError("not this layer")
            typ, flags, mid = p[0] & 15, p[1], struct.unpack(">H", p[2:4])[0]
            with self._lock:
                if typ == T_DATA:
                    self._on_data(d.src, flags, mid, p)
                elif typ == T_ACK:
                    count = struct.unpack(">H", p[4:6])[0]
                    self._on_ack(d.src, mid, flags, count, p[6:])
                elif typ == T_QUERY:
                    key = (d.src, mid)
                    part = self._partials.get(key)
                    if part is not None:
                        self._ack(part, d.src, mid, part.count, 0)
                    elif key in self._seen:
                        crc, count, until, asked, at = self._seen[key]
                        # just completed and nothing heard since: our confirmation was lost. (A sender that started again within this time, chose
                        # this number and was not heard at all looks the same. QUERY has no checksum; the wire format would have to change)
                        if time.monotonic() < max(until, at + self.recent):
                            self._ack(None, d.src, mid, count, F_COMPLETE)
                        else:
                            # is it that message, or a new one with its number of which nothing arrived? Its first fragment tells, so it is
                            # asked for alone; when that brings nothing (a message of another length), for all of it
                            self._seen[key] = (crc, count, until, not asked, at)
                            if count == 1 or asked:
                                self._ack(None, d.src, mid, 0, F_UNKNOWN)
                            else:
                                all_but_first = bytearray(b"\xff" * ((count + 7) // 8))
                                all_but_first[0] = 0xFE
                                if count % 8:
                                    all_but_first[-1] &= (1 << count % 8) - 1
                                self._ack(None, d.src, mid, count, 0, bytes(all_but_first))
                    else:
                        self._ack(None, d.src, mid, 0, F_UNKNOWN)
                elif typ == T_CANCEL:
                    self._drop_partial((d.src, mid))
                else:
                    raise ValueError("type")
        except (ValueError, struct.error, IndexError):
            self.stats.malformed += 1

    def _drop_partial(self, key) -> None:
        part = self._partials.pop(key, None)
        if part is not None:
            self._partial_bytes -= part.size

    def _on_data(self, src: str, flags: int, mid: int, p: bytes) -> None:
        idx, count = struct.unpack(">HH", p[4:8])
        if count == 0 or idx >= count or count > max(self.max_fragments, 1):
            raise ValueError("index")
        key = (src, mid)
        confirmed = bool(flags & F_ACK_MODE)
        seen = self._seen.get(key)
        if seen and (seen[1] != count or idx == 0 and struct.unpack(">I", p[13:17])[0] != seen[0]):
            del self._seen[key]                     # the number of an old message, but not that message: its sender started again
            seen = None
        if seen and (idx == 0 or time.monotonic() < seen[2]):      # already delivered: do not deliver twice, say so again
            self._seen[key] = (*seen[:2], time.monotonic() + 30, False, seen[4])    # proved by its first fragment: the rest of the burst belongs to it
            self.stats.duplicates_dropped += 1
            self._drop_partial(key)
            if confirmed and flags & F_ACK_REQ:
                self._ack(None, src, mid, count, F_COMPLETE)
            return
        # another fragment of a number that was seen: only the first one tells whether it is the same message. So it is kept like any other, and
        # a confirmation is given when the first fragment has proved it
        part = self._partials.get(key)
        if part is None:
            if len(self._partials) >= self.max_partials:
                self._evict()
            part = _Partial(src, mid, count)
            self._partials[key] = part
        elif part.count != count:              # stale or damaged state under the same id: start again
            self._drop_partial(key)
            self.stats.evicted_partials += 1
            part = _Partial(src, mid, count)
            self._partials[key] = part
        part.confirmed |= confirmed
        part.last = time.monotonic()
        off = 8
        if idx == 0:
            kind, total, crc, nlen = struct.unpack(">BIIB", p[8:18])
            name = p[18:18 + nlen]
            if len(name) != nlen:
                raise ValueError("name")
            part.kind, part.total, part.crc, part.name = kind, total, crc, name.decode("utf-8", "replace")
            off = 18 + nlen
            if total > self.max_message:
                self._drop_partial(key)
                self.stats.rejected_storage += 1
                if confirmed:
                    self._ack(None, src, mid, count, F_REJECTED)
                return
        chunk = p[off:]
        if idx in part.frags:
            self.stats.duplicates_dropped += 1
        else:
            if self._partial_bytes + len(chunk) > self.max_partial_bytes:
                self._evict(exclude=key)
                if self._partial_bytes + len(chunk) > self.max_partial_bytes:
                    self.stats.rejected_storage += 1
                    if confirmed:
                        self._ack(None, src, mid, count, F_REJECTED)
                    self._drop_partial(key)
                    return
            part.frags[idx] = chunk
            part.size += len(chunk)
            self._partial_bytes += len(chunk)
        if len(part.frags) == part.count and part.kind is not None:
            data = b"".join(part.frags[i] for i in range(part.count))
            self._drop_partial(key)
            if len(data) != part.total or zlib.crc32(data) & 0xFFFFFFFF != part.crc:
                self.stats.crc_failures += 1
                if part.confirmed:
                    self._ack(None, src, mid, count, 0, bytes((count + 7) // 8))   # nothing held: send it all again
                return
            self._seen.pop(key, None)
            self._seen[key] = (part.crc, count, 0.0, False, time.monotonic())
            while len(self._seen) > self.dedup_window:
                self._seen.popitem(last=False)
            msg = Message(src, part.kind, data, part.name, mid, count, time.time())
            self.stats.messages_received += 1
            self.stats.app_bytes_received += len(data)
            self._inbox.append(msg)
            self._cv.notify_all()
            if part.confirmed:
                self._ack(None, src, mid, count, F_COMPLETE)
            for cb in list(self._listeners):
                cb(msg)
        elif confirmed and flags & F_ACK_REQ:
            self._ack(part, src, mid, count, 0)

    def _evict(self, exclude=None) -> None:
        for k in list(self._partials):
            if k != exclude:
                self._drop_partial(k)
                self.stats.evicted_partials += 1
                return

    def _expire(self) -> None:
        now = time.monotonic()
        for k, part in list(self._partials.items()):
            if now - part.last > self.partial_ttl:
                self._drop_partial(k)
                self.stats.evicted_partials += 1

    def receive(self, timeout: float | None = None) -> Message | None:
        end = None if timeout is None else time.monotonic() + timeout
        with self._cv:
            while not self._inbox:
                left = None if end is None else end - time.monotonic()
                if left is not None and left <= 0:
                    return None
                self._cv.wait(left)
            return self._inbox.popleft()

    def on_message(self, cb) -> None:
        self._listeners.append(cb)

    def storage(self) -> dict:
        with self._lock:
            return {"partials": len(self._partials), "partial_bytes": self._partial_bytes,
                    "dedup_entries": len(self._seen), "outgoing": sum(not m.done for m in self._out.values())}

    # ---- loop -----------------------------------------------------------------------------------------------------
    def _run(self) -> None:
        n = 0
        while not self._stop.is_set():
            with self._lock:
                if not self.rx_only or self._ctl:
                    self._step_sender()
                n += 1
                if n % 100 == 0:
                    self._expire()
                    for mid, m in list(self._out.items()):
                        if m.done and m.finished and time.monotonic() - m.finished > 60:
                            del self._out[mid]
            time.sleep(self._tick)


# ---- overhead model ---------------------------------------------------------------------------------------------------
def m17_packet_goodput(message_bytes: int, mtu: int = 822, confirmed: bool = True, name: str = "") -> dict:
    """Air time and goodput of one message as M17 packets (model, not a measurement): every fragment is one packet
    (packet_air_time includes preamble, LSF and EOT); a confirmed message adds one ACK packet from the receiver and
    nothing else on a clean channel."""
    frag = mtu - DATA_HDR
    first = frag - (FIRST_HDR - DATA_HDR) - len(name.encode())
    sizes = [min(message_bytes, first) + FIRST_HDR + len(name.encode())]
    rest = max(0, message_bytes - first)
    while rest > 0:
        n = min(rest, frag)
        sizes.append(n + DATA_HDR)
        rest -= n
    air = sum(packet_air_time(s) for s in sizes)
    if confirmed:
        air += packet_air_time(6 + (len(sizes) + 7) // 8)
    return {"fragments": len(sizes), "wire_bytes": sum(sizes), "air_s": air,
            "app_bps": 8 * message_bytes / air if air else 0.0,
            "header_overhead": sum(sizes) / message_bytes - 1 if message_bytes else None}
