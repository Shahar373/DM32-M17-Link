# SPDX-License-Identifier: MIT
"""Gateway-side extensions of the SDK Messenger for the DM32 reliable path (G-5).

The SDK Messenger (host/sdk/python/m17link/messenger.py) is not changed here. This subclass adds exactly what the Gateway
needs and the SDK does not give it yet; each item is also a request to the SDK owner (docs/integration/DM32_HOST_PATH.md):

* **R-SDK-1 host-assigned wire id**: ``compose_host()`` composes with an id chosen by the Gateway, so a repeat keeps the
  original identity (the SDK's ``compose`` always draws its own id).
* **R-SDK-2 ACK result on send**: ``compose_ack()`` sends a VD type 6 receipt with result 0 / 1 / 2 (the SDK sends result 0 only).
* **R-SDK-3 ACK and VD observation**: ``vd_ack`` (every acknowledgement addressed to us, with its result, also one that matches
  no outgoing message in memory, i.e. a late receipt after a restart) and ``vd_in`` (every VD text addressed to us, with the
  ACKREQ flag, the sender's CRC and whether the SDK's own filter saw it before) events. The SDK keeps both private.

It relies on three private names of the SDK (``_handle_vd``, ``_transmit``, ``_new``); ``HostMessenger.check_sdk()`` fails loudly
when they are missing, so an SDK refactor cannot silently turn the reliable path into a no-op.
"""
from __future__ import annotations

import inspect
import time

from m17link import kiss as K
from m17link import vdata as V
from m17link.bearer import decode_callsign, encode_callsign, make_lsf, packet_air_time
from m17link.messenger import OUTBOX_MAX, VD_RAW, Messenger, MessengerError, State
from m17link.rx_assoc import RxAssociator, RxSignal, unknown


# Feature detection of the SDK host interfaces R-SDK-1..4 (PR #56). With them the Gateway uses the SDK's own implementation and the
# private-name workarounds below stay dormant; without them (the SDK of today's develop) the workarounds run unchanged.
_SIG = inspect.signature(Messenger.compose).parameters
NATIVE_WIRE = "wire_id" in _SIG                                                       # R-SDK-1
NATIVE_ACK = hasattr(Messenger, "compose_ack") and "wire_id" in inspect.signature(Messenger.compose_ack).parameters   # R-SDK-2
NATIVE_HOOKS = hasattr(Messenger, "on_ack") and hasattr(Messenger, "on_vd")           # R-SDK-3
_SUPER_COMPOSE_ACK = Messenger.compose_ack if NATIVE_ACK else None
try:                                                                                  # PR #59: read-only inbound position receiver
    from m17link.position_rx import PositionReceiver
    NATIVE_POSITION = True
except ImportError:                                                                   # the SDK of today's develop: the Gateway decodes VD v1 itself
    PositionReceiver = None
    NATIVE_POSITION = False


def sdk_interfaces() -> dict:
    """Which SDK interfaces the Gateway uses natively (shown in the DM32 management view)."""
    return {"wire_id": NATIVE_WIRE, "ack_result": NATIVE_ACK, "hooks": NATIVE_HOOKS, "position_rx": NATIVE_POSITION,
            "mode": "native SDK (R-SDK-1..4)" if (NATIVE_WIRE and NATIVE_ACK and NATIVE_HOOKS) else
                    "Gateway workaround (SDK without R-SDK interfaces)" if not (NATIVE_WIRE or NATIVE_ACK or NATIVE_HOOKS) else "mixed"}


class HostMessenger(Messenger):
    def __init__(self, *a, **k):  # noqa: ANN002, ANN003
        super().__init__(*a, **k)
        if NATIVE_HOOKS:
            self.on_ack(self._native_ack)
            self.on_vd(self._native_vd)
        # accept_v2 stays off: the firmware sends Location v1 only, and a format-B body is a host/simulation convention
        # pair_by_order off: a level reaches the Gateway only through the radio's receive event id (RC2.3 C5), never by order
        self.posrx = PositionReceiver(accept_v2=False, pair_by_order=False) if NATIVE_POSITION else None
        self.assoc = RxAssociator(self._deliver)

    # ---- R-SDK-3 through the SDK's own hooks (PR #56): the same two events as the workaround emits ------------------------
    def _native_ack(self, ev) -> None:  # noqa: ANN001
        self._emit("vd_ack", {"peer": ev.peer, "acked": ev.acked, "result": ev.result, "dup": bool(ev.dup), "for_us": True,
                              "matched": ev.local is not None, "via": ev.via, "id": None})

    def _native_vd(self, ev) -> None:  # noqa: ANN001
        msg = ev.msg
        if msg.type not in (V.TEXT, V.STATUS) and not (msg.type == V.LOCATION and self.posrx is None):
            return
        try:
            for_us = bool(ev.dst) and ev.dst.upper() == self.own
            enc = msg.encode()
            self._emit("vd_in", {"peer": ev.peer, "id": msg.id, "type": msg.type, "ackreq": bool(msg.flags & V.F_ACKREQ),
                                 "for_us": for_us, "broadcast": ev.dst in ("", "@ALL"), "dup": bool(ev.dup),
                                 "crc": int.from_bytes(enc[-2:], "big"),
                                 "text": (msg.as_text() or "") if msg.type != V.LOCATION else "",
                                 "body": bytes(msg.body).hex() if msg.type == V.LOCATION else "", "via": ev.via})
        except Exception as e:  # noqa: BLE001 - observation must never break reception
            self.last_error = f"vd observer: {type(e).__name__}: {e}"

    @staticmethod
    def check_sdk() -> bool:
        return all(hasattr(Messenger, n) for n in ("_handle_vd", "_transmit", "_new", "_changed", "_wire"))

    # ---- sending ---------------------------------------------------------------------------------------------------
    def compose_host(self, dst: str, text: str, receipt: bool, wire_id: int) -> int:
        """A text with a Gateway-chosen wire id (R-SDK-1). The id is never changed afterwards: a repeat composes again with
        the same id."""
        if not 1 <= int(wire_id) <= 0xFFFF:
            raise MessengerError("a wire id is 1..65535")
        if NATIVE_WIRE:
            return self.compose(dst, text, receipt=receipt, wire_id=int(wire_id))
        local = self.compose(dst, text, receipt=receipt)
        m = self.find(local)
        m.wire_id = int(wire_id)
        return local

    def compose_ack(self, dst: str, acked: int, result: int) -> int:
        """A VD type 6 receipt for ``acked`` with an explicit result (R-SDK-2). Its own id is derived from the acknowledged
        id, exactly as ``radio.modem.vd_raw`` does, so a repeat of the same receipt is idempotent."""
        if result not in (V.ACK_OK, 1, V.ACK_REJECT):
            raise MessengerError("an acknowledgement result is 0, 1 or 2")
        if NATIVE_ACK:
            return _SUPER_COMPOSE_ACK(self, dst, int(acked), int(result), wire_id=(int(acked) ^ 0x8000) or 1)
        if sum(x.state in (State.QUEUED, State.SUBMITTED) for x in self.messages) >= 32:
            raise MessengerError("the outbox is full")
        m = self._new("out", dst.strip().upper(), f"receipt for #{acked}", State.QUEUED, kind="receipt")
        m.acked = int(acked)
        m.wire_id = (int(acked) ^ 0x8000) or 1
        m.ack_result = int(result)                      # not a dataclass field: only this class reads it
        self._changed(m)
        return m.local

    def compose_vd(self, dst: str, raw: bytes) -> int:
        """RC2.3 C4B: queue one complete VD message (the caller built and checked it) for one station. It asks for no
        receipt and is never repeated; like every message it waits for submit()."""
        dst = dst.strip().upper()
        if encode_callsign(dst) == V.BROADCAST or dst.startswith("@"):
            raise MessengerError("a raw VD message goes to one station")
        if len(raw) < 8 or raw[0] != V.MAGIC or raw[2] & V.F_ACKREQ:
            raise MessengerError("not a VD message without an ACK request")
        if self._outbox_count() >= OUTBOX_MAX:
            raise MessengerError(f"the outbox is full ({OUTBOX_MAX})")
        m = self._new("out", dst, "", State.QUEUED, kind="vd_raw")
        m.wire_id = 0                                   # a receipt can never match it
        m.vd_raw = bytes(raw)                           # not a dataclass field: only this class reads it
        self._changed(m)
        return m.local

    def _transmit(self, m, now):                        # noqa: ANN001
        # ``handed``: the frame reached (or may have reached) the radio, so a failure from here on has an unknown outcome
        try:
            self._transmit_inner(m, now)
        except Exception:
            m.handed = True
            raise
        if m.state == State.SENDING:
            m.handed = True
        if m.kind == "vd_raw":
            if m.state == State.SENDING:
                self.last_host_vd = (m.vd_raw[1], int.from_bytes(m.vd_raw[3:5], "big"), time.time())
            return
        if m.state == State.SENDING and getattr(m, "wire_id", None):   # handed to the radio: remember it for the identity cross-check
            self.last_host_vd = (V.ACK if m.kind == "receipt" else V.TEXT, int(m.wire_id), time.time())

    def _transmit_inner(self, m, now):                  # noqa: ANN001
        res = getattr(m, "ack_result", None)
        if m.kind == "vd_raw":
            # the radio refuses an LSF whose CAN is not its channel's (m17link_port.c hal_tx_packet): use the one it reports
            can = self.radio.get("channel_can")
            return self._send_vd(m, now, m.vd_raw, int(can) & 15 if can is not None else 0)
        if NATIVE_ACK or m.kind != "receipt" or res is None or res == V.ACK_OK:
            return super()._transmit(m, now)
        # a receipt with a non-zero result: the SDK's own sequence (TX lease, baseline, send, in-flight bookkeeping)
        # with the result byte it would not send
        self._send_vd(m, now, V.Message.ack(m.acked, res, id=m.wire_id, dst=encode_callsign(m.peer)).encode(), 0)

    def _send_vd(self, m, now, payload: bytes, can: int) -> None:  # noqa: ANN001
        lsf = make_lsf(m.peer, self.own, stream=False, data_type=1, can=can)
        lease = getattr(self._client, "tx", None)
        owner = self._tx_owner()
        if lease is not None and not lease.acquire(owner, hold_s=packet_air_time(len(payload)) + 6.0):
            self.last_error = f"waiting: the radio is transmitting for {lease.holder()}"
            self._emit("error", self.last_error)
            return
        if lease is not None:
            self.radio = self._client.get_status()
        self._inflight_base = dict(self.radio)
        self._client.send_full_packet(lsf, bytes([VD_RAW]) + payload)
        self._inflight = m
        self._inflight_t0 = now
        self._inflight_air = packet_air_time(len(payload))
        self._next_status = now
        m.state = State.SENDING
        m.progress = 0.0
        self._changed(m)

    # ---- what became of a packet (INT-03) ----------------------------------------------------------------------------
    # The SDK takes a higher ``tx_bursts`` for "sent". The radio counts a packet there when it takes it over (packet_result 8, PACKET_QUEUED). It may
    # then wait up to 5 s for a clear channel and drop it, and says nothing about that. So: "the radio has it" is not "it was on air".
    # Host contract revision 4 counts at key-up instead and reports the end (1 sent, 3 aborted, 6 never on air, 7 ended on air) under the same packet_id.
    V_PACKET_END = 0x40          # GET_STATUS ``valid``: packet_result becomes the packet's END under the same packet_id (host contract revision 4)
    WAITS_S = 5.0                # M17_MSG_WAIT_MS
    NOT_AIRED = "the radio took it back; nothing of it was transmitted"
    HELD_BY_A_BUSY_CHANNEL = "the radio took it over while the channel was busy; this firmware does not report whether it went out or was dropped"
    TAKEN_BACK = "the radio took it back before it reported a transmission; at most a part of it was on air"
    handed_packet: dict | None = None        # the last packet the radio took over: its packet_id, our message, when

    def _pump(self, now: float) -> None:
        m, st, base = self._inflight, self.radio, self._inflight_base if self._inflight is not None else {}
        if m is None:
            return super()._pump(now)
        pid, code = st.get("packet_id"), st.get("packet_result_code")
        aired = st.get("tx_bursts", 0) > base.get("tx_bursts", 0)
        # ours only when the radio's packet number moved by exactly one: otherwise the result it shows is another packet's (S8-77)
        own = pid is not None and base.get("packet_id") is not None and K.seq_advanced(base["packet_id"], pid) == 1
        final = bool(int(st.get("valid") or 0) & self.V_PACKET_END)
        if own and code == 3 and final and not aired:
            m.never_aired = "taken_back"
            if self.handed_packet and self.handed_packet["t0"] == self._inflight_t0:
                self.handed_packet["ended"] = True
            return self._fail(m, self.NOT_AIRED)
        if st.get("tx_refused", 0) > base.get("tx_refused", 0):
            if own and code == 6 and st.get("packet_refusal_code") in (3, 12):      # it waited in vain, or our question before it got lost
                m.never_aired = "busy"
            if self.handed_packet and self.handed_packet["t0"] == self._inflight_t0:
                self.handed_packet["ended"] = True
            return super()._pump(now)
        if pid is not None and not own:
            # not taken yet, or not at all. A burst counted meanwhile is not this packet's: nothing of the status is believed
            if now - self._inflight_t0 > self._inflight_air + 5.0:
                return self._fail(m, "the radio did not report the transmission")
            return
        if not aired and not own:
            return super()._pump(now)                       # the radio has not looked at it yet
        if self.handed_packet is None or self.handed_packet["local"] != m.local or self.handed_packet["t0"] != self._inflight_t0:
            self.handed_packet = {"local": m.local, "t0": self._inflight_t0, "id": pid, "at": self.mono(), "air_s": self._inflight_air, "ended": False}
        if code is None:                                    # status before version 3: a counter is all there is
            m.evidence = "handed_over"
        elif code == 3:
            self.handed_packet["ended"] = True
            return self._fail(m, self.TAKEN_BACK)
        elif code == 7:
            self.handed_packet["ended"] = True
            return self._fail(m, "the radio ended it on air; a part of it was transmitted")
        elif not aired and code == 8:                       # revision 4: taken over, waiting for a clear channel, not on air
            m.progress = 0.0
            if now - self._inflight_t0 > self._inflight_air + self.WAITS_S + 3.0:
                self._fail(m, "the radio did not report the end of the packet")
            return
        elif final:
            if code == 8:                                   # it waits for the channel, or is on air
                m.progress = min(0.99, (now - self._inflight_t0) / max(self._inflight_air, 0.05))
                if now - self._inflight_t0 > self._inflight_air + self.WAITS_S + 3.0:
                    self._fail(m, "the radio did not report the end of the packet")
                return
            self.handed_packet["ended"] = True
            if code not in (1, 2):
                return self._fail(m, f"the radio ended it: {st.get('packet_result')}; a part of it may have been on air")
            m.evidence = "radio_reported"
        elif st.get("channel_busy"):
            return self._fail(m, self.HELD_BY_A_BUSY_CHANNEL)
        else:
            m.evidence = "handed_over"
        super()._pump(now)

    # ---- observation -----------------------------------------------------------------------------------------------
    rx_meta: dict | None = None
    last_host_vd: tuple | None = None
    rx_meta_count = 0

    def _on_event(self, ev) -> None:  # noqa: ANN001
        """RX_META (the radio sends it only to a host that declared the gateway role): remembered READ-ONLY as "the last
        reception the radio measured". It is not tied to a particular message (the radio's own reference is a wrapping u8)."""
        if type(ev).__name__ == "RxMeta":
            self.rx_meta = {"rssi_dbm": ev.rssi_dbm, "quality": ev.quality, "can": ev.can, "crc_ok": ev.crc_ok,
                            "location_vd": ev.location_vd, "kind": ev.kind, "ref": ev.ref, "at": time.time()}
            self.rx_meta_count += 1
            self.assoc.meta(ev)
        if self._is_report(ev):
            return self.assoc.packet(ev, ev)             # -> _deliver, at once or when its RX_META came (at most 0.5 s)
        self._deliver(ev, unknown("not_a_report"))

    @staticmethod
    def _is_report(ev) -> bool:  # noqa: ANN001
        """A VD packet whose level the Gateway keeps: Location v1, D1, DT1. Everything else is never held back."""
        from m17link.telemetry import rc23rx
        return type(ev).__name__ == "RxPacket" and ev.port == 1 and ev.crc_ok and ev.data[:1] == bytes([VD_RAW]) \
            and rc23rx.kind_of(bytes(ev.data[1:])) is not None

    def _deliver(self, ev, sig: RxSignal) -> None:  # noqa: ANN001
        """One received event with what is known of ITS level (unknown unless the radio named exactly this packet)."""
        if sig.reason == "duplicate":
            return                   # the same frame of the same reception again: passed on once, with its level
        level = {"rssi_dbm": sig.rssi_dbm, "rssi_basis": sig.basis, "rssi_at": sig.measured_at, "rssi_why": sig.reason,
                 "at": getattr(ev, "rx_at", None) or time.time()}
        if self.posrx is not None:
            try:
                for pos in self.posrx.feed(ev):
                    self._emit("position", pos.to_dict() | level | {"radio_meta": sig.known})
            except Exception as e:  # noqa: BLE001 - observation must never break reception
                self.last_error = f"position receiver: {type(e).__name__}: {e}"
        if self._rc23_packet(ev, level):
            return
        # whom a plain M17 text was sent to: the SDK's message object does not keep it, and it is announced during this call
        if type(ev).__name__ == "RxPacket":
            try:
                self.text_to_all = self._lsf_addrs(ev.lsf)[1] == V.BROADCAST
            except Exception:  # noqa: BLE001 - observation must never break reception
                self.text_to_all = False
        super()._on_event(ev)

    text_to_all = False
    rc23_count = 0

    def _rc23_packet(self, ev, level: dict) -> bool:  # noqa: ANN001
        """RC2.3 C3: a VD packet whose header announces Directed Location D1 or Directed Device Telemetry DT1 is handed to
        the Gateway RAW (``rc23_vd``) with the LSF source and destination, before the SDK's VD decoder, which rejects both
        (12-byte location body, VD type 9) and counts them as bad. Legacy Location v1 keeps its existing path (``vd_in``).
        Only when a listener is attached; nothing is acknowledged, nothing is sent. ``level`` is this packet's own
        measurement, or unknown with the reason."""
        if not self._listeners.get("rc23_vd") or type(ev).__name__ != "RxPacket":
            return False
        if ev.port != 1 or not ev.crc_ok or not ev.data or ev.data[0] != VD_RAW:
            return False
        from m17link.telemetry import rc23rx
        raw = bytes(ev.data[1:])
        if rc23rx.kind_of(raw) not in (rc23rx.D1, rc23rx.DT1):
            return False
        try:
            src, dst = self._lsf_addrs(ev.lsf)
            self.rc23_count += 1
            self._emit("rc23_vd", {"src": decode_callsign(src) if src else "",
                                   "dst": "@ALL" if dst == V.BROADCAST else (decode_callsign(dst) if dst else ""),
                                   "raw": raw.hex(), **level})
        except Exception as e:  # noqa: BLE001 - observation must never break reception
            self.last_error = f"rc23 observer: {type(e).__name__}: {e}"
        return True

    def flush_positions(self) -> None:
        """Release what still waits for its RX_META (called from the pump so a quiet link does not hold it back)."""
        self.assoc.expire()
        pend = getattr(self.posrx, "_pending", None) if self.posrx is not None else None
        if pend and self.posrx.clock() >= min(due for _, due in pend):
            for pos in self.posrx.flush():
                self._emit("position", pos.to_dict())

    def _handle_vd(self, src, lsf_dst, msg, dup, via):  # noqa: ANN001
        if NATIVE_HOOKS:
            return super()._handle_vd(src, lsf_dst, msg, dup, via)             # the SDK emits on_ack / on_vd itself
        try:
            target = msg.dst if msg.flags & V.F_DST else lsf_dst
            peer = decode_callsign(src)
            for_us = target == self.own_addr
            if msg.type == V.ACK:
                acked, result = msg.as_ack()
                matched = any(x.direction == "out" and x.wire_id == acked and x.peer in (peer, "@ALL") for x in self.messages)
                self._emit("vd_ack", {"peer": peer, "acked": acked, "result": result, "dup": bool(dup), "for_us": for_us,
                                      "matched": matched, "via": via, "id": msg.id})
            elif msg.type in (V.TEXT, V.STATUS) or (msg.type == V.LOCATION and self.posrx is None):
                enc = msg.encode()
                self._emit("vd_in", {"peer": peer, "id": msg.id, "type": msg.type, "ackreq": bool(msg.flags & V.F_ACKREQ),
                                     "for_us": for_us, "broadcast": target in (V.BROADCAST, 0), "dup": bool(dup),
                                     "crc": int.from_bytes(enc[-2:], "big"),
                                     "text": (msg.as_text() or "") if msg.type != V.LOCATION else "",
                                     "body": bytes(msg.body).hex() if msg.type == V.LOCATION else "", "via": via})
        except Exception as e:  # noqa: BLE001 - observation must never break reception
            self.last_error = f"vd observer: {type(e).__name__}: {e}"
        return super()._handle_vd(src, lsf_dst, msg, dup, via)
