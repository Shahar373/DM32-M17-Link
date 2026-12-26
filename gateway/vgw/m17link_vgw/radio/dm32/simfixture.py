# SPDX-License-Identifier: MIT
"""SIMULATION fixture: make a Phase 10 ``VirtualRadio`` answer like the firmware of PR #45 / the role work.

The SDK's virtual radio has no GATEWAY_META (bit 10), no RELIABLE (bit 12) and no host-role echo. This fixture adds exactly
those, on one radio object and for tests / ``sim --dm32 --reliable`` only. It models the documented behaviour
(docs/protocol/KISS_INTERFACE.md 2.4 and 2.6): GET_INFO with a role byte echoes ``host_role`` and ``gw_ext_version``; the role
lasts until the session ends (the transport closes). It never models hardware timing; label every result SIMULATION."""
from __future__ import annotations

from m17link import kiss as K


def install(radio, *, reliable: bool = True, gateway_meta: bool = True, role_echo: bool = True, gw_ext: int = 1,
            device_status: bool = False, device_role: int = 1, identity: bool = False,
            role_policy: int | None = None) -> None:
    """``reliable=False, gateway_meta=False`` is an older firmware (bits absent); ``role_echo=False`` is a radio that has the bits
    but never echoes the role (a broken build): the Gateway must not claim ownership then."""
    radio.host_role = 0
    radio.device_role = device_role                    # what the OPERATOR selected on the radio (0 handheld, 1 gateway, 2 PC)
    radio.dev_mode = "ok"                              # ok | short | incomplete | badversion | busy | unknown_opcode | silent
    radio.dev_polls = 0
    radio.role_log = []                                # every role byte the host sent (tests assert on it)
    base_caps, base_ctl = radio._caps, radio._on_control
    radio.last_host_pkt = (0, 0, 0, 0, 0)               # packet_id, result, refusal, vd_type, vd_id (what PR #53 reports)
    radio.last_rxack = None                              # (result, acked id, src, heard at)
    if identity:
        from m17link import vdata as V
        base_hp, base_rx = radio._host_packet, radio._rx

        def host_packet(p, now):  # noqa: ANN001
            before = (radio.c.packet_id, radio.c.packet_result, radio.c.packet_refusal)
            base_hp(p, now)
            after = (radio.c.packet_id, radio.c.packet_result, radio.c.packet_refusal)
            if after != before or radio.c.packet_id != before[0]:
                body = p[K.LSF_LEN:-2]
                vt = vid = 0
                try:
                    if body[:1] == b"\x00":
                        m = V.decode(body[1:])
                        vt, vid = m.type, m.id
                except Exception:  # noqa: BLE001
                    pass
                radio.last_host_pkt = (radio.c.packet_id, radio.c.packet_result, radio.c.packet_refusal, vt, vid)

        def rx(kind, kw, t):  # noqa: ANN001
            base_rx(kind, kw, t)
            if kind == "packet" and not kw.get("corrupt"):
                try:
                    body = kw["body"]
                    if body[:1] == b"\x00":
                        m = V.decode(body[1:])
                        if m.type == V.ACK:
                            radio.last_rxack = (m.body[2], int.from_bytes(m.body[0:2], "big"), int.from_bytes(kw["lsf"][6:12], "big"), t)
                except Exception:  # noqa: BLE001
                    pass
        radio._host_packet, radio._rx = host_packet, rx

    def caps() -> int:
        c = base_caps()
        if gateway_meta:
            c |= K.CAP_GATEWAY_META
        if reliable:
            c |= K.CAP_RELIABLE
        if device_status:
            c |= 1 << 13
        if role_policy is not None:
            c |= K.CAP_ROLE_AUTO
        return c

    def control(req, now):  # noqa: ANN001
        if req.opcode == K.OP_GET_INFO and gateway_meta and req.args:
            radio.role_log.append(req.args[0])
            if role_echo:
                radio.host_role = req.args[0]
        if req.opcode == K.OP_GET_INFO and gateway_meta and role_echo:
            info = K.TncInfo(K.CTL_VERSION, radio.cfg.firmware, caps(), radio.cfg.profile, int(radio.cfg.max_tx_seconds))
            info.capabilities |= K.CAP_STATUS_EXT
            info.channel_can, info.own_src = radio.cfg.can, radio.own_addr
            info.gw_ext_version, info.host_role = gw_ext, radio.host_role
            return radio._reply(req, info.pack())
        if req.opcode == K.OP_ROLE_GET and role_policy is not None:      # the role record only; no attach is simulated
            effective = {1: 0, 2: 1, 3: 2}.get(role_policy, 0)
            source = 0 if role_policy == 0 else 1
            return radio._reply(req, bytes([1, role_policy, effective, source, 1, 0, 0, 0, 0, 0, 0xFF, 0xFF]) + bytes(8))
        if req.opcode == 0x0A and device_status:
            return device(req)
        return base_ctl(req, now)

    def device(req):  # noqa: ANN001
        from . import devstatus as D
        radio.dev_polls += 1
        m = radio.dev_mode
        if m == "silent":
            return None                                # no answer: the host times out
        if m == "unknown_opcode":
            return radio._reply(req, error=K.ERR_UNKNOWN_OPCODE)
        if m == "busy":
            return radio._reply(req, error=K.ERR_BUSY)
        if req.args:
            return radio._reply(req, error=K.ERR_BAD_LENGTH)
        mism = int((radio.device_role == 1) != (radio.host_role == 1))
        extra = {}
        if identity and m != "short":
            ra = radio.last_rxack
            age = 0xFFFFFFFF if ra is None else int(max(0.0, radio.medium.clock() - ra[3]) * 1000)
            extra = dict(host_pkt=radio.last_host_pkt, rxack=(0xFF, 0, 0, 0xFFFFFFFF) if ra is None else (ra[0], ra[1], ra[2], age))
        rec = D.pack(**extra, valid=0x1FF if extra else 0x7F, role=radio.device_role, auth=2 if radio.armed else 0, flags=1 | (16 if radio.inhibit else 0),
                     host_role=radio.host_role, caps=caps(), ack_owner=int(radio.host_role == 1), link=2 if mism else 1,
                     link_why=mism, counters={"tx_packets": radio.c.tx_bursts}, short=(m == "short"))
        if m == "incomplete":
            rec = rec[:30]
        elif m == "badversion":
            rec = b"\x02" + rec[1:]
        return radio._reply(req, rec)
    radio._caps, radio._on_control = caps, control


ASKED_S = 0.8                   # M17L_ASKED_MS: how long a control request with the next number allows a packet, stream, burst or call


def asks(radio) -> None:
    """Host contract revision 4: whatever is sent needs a control request with the very next number at most 0.8 s before it, else refusal 12 (bursts and calls:
    reason 16, hdsim.py). Always on in the simulated DM32: older firmware does not ask for it and loses nothing by it."""
    radio.asked_at, radio.asked_seq, radio.not_asked = -1e9, None, 0
    base_ctl, base_allowed = radio._on_control, radio._tx_allowed

    def control(req, now):  # noqa: ANN001
        if radio.asked_seq is None or req.seq == (radio.asked_seq + 1) & 0xFF:
            radio.asked_at = now
        radio.asked_seq = req.seq
        return base_ctl(req, now)

    def fresh() -> bool:
        ok = radio.medium.clock() - radio.asked_at <= ASKED_S
        radio.not_asked += not ok
        return ok

    def allowed(lsf, kind=""):  # noqa: ANN001
        if not base_allowed(lsf, kind):
            return False
        if not fresh():
            radio._refuse(12, kind)
            return False
        return True
    radio._on_control, radio._tx_allowed, radio.status_asked = control, allowed, fresh


WAIT_S = 5.0                    # M17_MSG_WAIT_MS of the radio core: how long a packet waits for a clear channel


def queue(radio, *, withdraw: bool = True, final: bool = False, session_s: float = 30.0) -> None:
    """The part of the firmware's transmit path that the virtual radio leaves out: a packet from the computer waits INSIDE the radio for a clear
    channel, up to 5 s, and is then dropped. ``packet_result`` says "queued" (8) at once.

    * ``withdraw``: TX_DISARM, ABORT and a lapsed session take the waiting packet back, result 3 (m17link-fp3-full, host contract revision 3, announced
      by capability bits 18 and 19). False is every older image: TX_DISARM is answered and the packet still goes out;
    * ``final``: host contract revision 4 (INT-03) ``tx_bursts`` counts at key-up, a packet that never got a clear
      channel counts in ``tx_refused`` (result 6, refusal 3), the end is reported under the same packet_id. Bit 0x40 of GET_STATUS's ``valid`` byte says
      so;
    * ``session_s``: the permission lapses after this much silence of the computer.

    ``radio.waiting`` is the packet in the slot, ``radio.keyed`` every packet that went on air (time, body), ``radio.dropped`` those that did not."""
    radio.waiting, radio.keyed, radio.dropped, radio.host_at = None, [], [], radio.medium.clock()
    base_ctl, base_frame, base_adv, base_caps, base_reply = radio._on_control, radio._on_frame, radio._advance, radio._caps, radio._reply

    def host_packet(p, now):  # noqa: ANN001
        lsf, body = p[:K.LSF_LEN], p[K.LSF_LEN:]
        if len(p) < K.LSF_LEN + 3 or not K.lsf_valid(lsf) or K.lsf_is_stream(lsf) or K.crc16(body) != 0:
            radio.c.protocol_violations += 1
            return
        if radio.waiting is not None:
            return radio._refuse(7, "packet")
        busy, radio.refuse_when_busy = radio.refuse_when_busy, False      # the slot takes it; the channel is looked at while it waits
        try:
            if not radio._tx_allowed(lsf, "packet"):
                return
        finally:
            radio.refuse_when_busy = busy
        radio.c.tx_bursts += not final
        radio._packet_result(8)
        radio.waiting = {"lsf": radio._air_lsf(lsf), "body": body[:-2], "until": now + WAIT_S}
        slot(now)

    def end(code: int, refusal: int = 0) -> None:
        radio.c.packet_result, radio.c.packet_refusal = code, refusal
        radio._result(code, refusal)

    def slot(now) -> None:  # noqa: ANN001
        w = radio.waiting
        if w is None:
            return
        if radio.inhibit or now >= w["until"]:
            radio.waiting = None
            radio.dropped.append((now, w["body"]))
            if final:
                radio.c.tx_refused += 1
                end(6, 2 if radio.inhibit else 3)
        elif not radio.medium.busy(exclude=radio):
            radio.waiting = None
            radio.keyed.append((now, w["body"]))
            radio.c.packets_aired += 1
            radio.medium._air(radio, "packet", now, lsf=w["lsf"], body=w["body"])
            if final:
                radio.c.tx_bursts += 1
                end(1)

    def take_back() -> None:
        w = radio.waiting
        if withdraw and w is not None:
            radio.waiting = None
            radio.dropped.append((radio.medium.clock(), w["body"]))
            end(3)

    def control(req, now):  # noqa: ANN001
        if req.opcode in (K.OP_TX_DISARM, K.OP_ABORT):
            take_back()
        return base_ctl(req, now)

    def frame(f, now):  # noqa: ANN001
        radio.host_at = now
        return base_frame(f, now)

    def advance(now):  # noqa: ANN001
        base_adv(now)
        if radio.armed and now - radio.host_at > session_s:
            radio.armed = False
            take_back()
        slot(now)

    def reply(req, args=b"", error=None):  # noqa: ANN001
        if final and error is None and req.opcode == K.OP_GET_STATUS and len(args) > K.STATUS_V1_LEN + 16:
            args = bytearray(args)
            args[K.STATUS_V1_LEN + 16] |= 0x40
            args = bytes(args)
        return base_reply(req, args, error)
    radio._host_packet, radio._on_control, radio._on_frame, radio._advance, radio._reply = host_packet, control, frame, advance, reply
    if withdraw:
        radio._caps = lambda: base_caps() | 1 << 18 | 1 << 19
