# SPDX-License-Identifier: MIT
"""SIMULATION fixture: make a Phase 10 ``VirtualRadio`` answer like the firmware of PR #45 / the role work.

The SDK's virtual radio has no GATEWAY_META (bit 10), no RELIABLE (bit 12) and no host-role echo. This fixture adds exactly
those, on one radio object and for tests / ``sim --dm32 --reliable`` only. It models the documented behaviour
(docs/protocol/KISS_INTERFACE.md 2.4 and 2.6): GET_INFO with a role byte echoes ``host_role`` and ``gw_ext_version``; the role
lasts until the session ends (the transport closes). It never models hardware timing; label every result SIMULATION."""
from __future__ import annotations

from m17link import kiss as K


def install(radio, *, reliable: bool = True, gateway_meta: bool = True, role_echo: bool = True, gw_ext: int = 1,
            device_status: bool = False, device_role: int = 1) -> None:
    """``reliable=False, gateway_meta=False`` is an older firmware (bits absent); ``role_echo=False`` is a radio that has the bits
    but never echoes the role (a broken build): the Gateway must not claim ownership then."""
    radio.host_role = 0
    radio.device_role = device_role                    # what the OPERATOR selected on the radio (0 handheld, 1 gateway, 2 PC)
    radio.dev_mode = "ok"                              # ok | short | incomplete | badversion | busy | unknown_opcode | silent
    radio.dev_polls = 0
    radio.role_log = []                                # every role byte the host sent (tests assert on it)
    base_caps, base_ctl = radio._caps, radio._on_control

    def caps() -> int:
        c = base_caps()
        if gateway_meta:
            c |= K.CAP_GATEWAY_META
        if reliable:
            c |= K.CAP_RELIABLE
        if device_status:
            c |= 1 << 13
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
        rec = D.pack(valid=0x7F, role=radio.device_role, auth=2 if radio.armed else 0, flags=1 | (16 if radio.inhibit else 0),
                     host_role=radio.host_role, caps=caps(), ack_owner=int(radio.host_role == 1), link=2 if mism else 1,
                     link_why=mism, counters={"tx_packets": radio.c.tx_bursts}, short=(m == "short"))
        if m == "incomplete":
            rec = rec[:30]
        elif m == "badversion":
            rec = b"\x02" + rec[1:]
        return radio._reply(req, rec)
    radio._caps, radio._on_control = caps, control
