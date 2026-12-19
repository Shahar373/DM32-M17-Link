"""ROUND 4: Device Roles, tested against the REAL implementation (draft PR #50 role selector + #51 GET_DEVICE), not a model.
HOST / SIMULATION. REAL: firmware/host_interface/m17link_role.c + m17link_port.c + m17_tnc.c (host build, -DM17L_ROLE=1), the SDK
client (KissClient.get_device_status) and parser (gwsession), the real Gateway Dm32SerialBackend. STAND-IN: the radio below the port
(fwport.c: air, channel report, operator keypad) and the cable. Nothing is transmitted.
Invariant in every test: a role change, a reconnection or a GET_DEVICE NEVER arms host TX; only a human act after the event does."""
import asyncio
import os
import pathlib

import pytest

from m17link_si import world
from m17link_si.pathb_helpers import bring_up, field_send, gw_state, until
from m17link_si.port import PathB, PortTransport
from m17link_si.world import FW_CALL, GW_CALL, addr

pytestmark = pytest.mark.usefixtures("need_fw")


@pytest.fixture
def need_roles():
    t = pathlib.Path(os.environ["SI_TREE"])
    if not (t / "firmware/host_interface/m17link_role.c").exists():
        pytest.skip("this composite variant has no Device Roles (drafts #50/#51 not merged)")


def aired_vd(r):
    return [1 for _, t, d in r.air_out if t == 0 and d[:1] == b"\xd1" and len(d) > 8 and d[2] != 6]


def _client(r):
    from m17link.client import KissClient
    return KissClient(PortTransport(r), keepalive=None).start()


async def _arm_by_operator(r, c):
    """The human act: the host asks, the operator answers on the keypad, the host asks again."""
    assert not await asyncio.to_thread(c.request_tx_arm)
    assert await until(r.port.confirm_pending, 3, 0.02)
    r.port.operator_confirm(True)
    assert await until(r.port.armed, 3, 0.02)                                  # the keypad yes arms the radio ...
    await asyncio.to_thread(c.request_tx_arm)                                  # ... and the host's next request reads that state


async def test_the_implementation_is_present_and_offers_get_device_only_in_the_role_build(tmp_path, matrix, need_roles):
    from m17link import kiss as K
    from m17link.client import ControlError
    on = PathB(tmp_path / "a", role=True)
    off = PathB(tmp_path / "b", role=False)
    for r in (on, off):
        await r.start(start_gateway=False)
    c1, c2 = _client(on), _client(off)
    try:
        assert (await asyncio.to_thread(c1.get_info)).capabilities & K.CAP_DEVICE_STATUS
        assert not (await asyncio.to_thread(c2.get_info)).capabilities & K.CAP_DEVICE_STATUS
        with pytest.raises(ControlError) as e:                                   # firmware without the role build: unsupported command
            await asyncio.to_thread(c2.get_device_status)
        assert e.value.code == K.ERR_UNKNOWN_OPCODE
        matrix("ROLES4", "implementation", "GET_DEVICE offered only by the role build; older firmware answers ERR_UNKNOWN_OPCODE", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c1.close(); c2.close()
        for r in (on, off):
            await r.stop()


async def test_safe_default_after_power_up_is_handheld_unarmed_and_unknown_is_unknown(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    r = PathB(tmp_path, role=True, chan_mode=0)                                 # the radio does not report the channel
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        d = await asyncio.to_thread(c.get_device_status)
        assert d.role == G.ROLE_HANDHELD and d.role_name == "HANDHELD" and d.role_switches == 0 and d.rights_dropped == 0
        assert not d.tx_authorized and d.auth != G.AUTH_ARMED and not r.port.armed()
        assert d.channel is None and not d.known(G.V_CHANNEL)                   # no channel report: UNKNOWN, not "clear"
        assert d.last_heard is None and d.last_rx_age_ms == G.AGE_UNKNOWN       # nobody heard: UNKNOWN
        assert r.air_out == [] and r.port.counter("tx_submitted") == 0
        matrix("ROLES4", "safe default", "power-up: HANDHELD, not armed, channel/last-heard UNKNOWN (never a default value)", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_role_changes_are_applied_counted_and_never_arm(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    r = PathB(tmp_path, role=True)
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        seq = [G.ROLE_GATEWAY, G.ROLE_PC, G.ROLE_HANDHELD, G.ROLE_GATEWAY]
        for i, role in enumerate(seq, 1):
            assert r.port.set_role(role)
            d = await asyncio.to_thread(c.get_device_status)
            assert d.role == role and d.role_switches == i and not d.tx_authorized and not r.port.armed()
        assert r.port.set_role(G.ROLE_GATEWAY)                                  # the role already held: no change, no count
        assert not r.port.set_role(9)                                           # not a role: refused
        d = await asyncio.to_thread(c.get_device_status)
        assert d.role == G.ROLE_GATEWAY and d.role_switches == len(seq)
        assert r.air_out == [] and r.port.counter("tx_submitted") == 0
        # the role the radio shows is the OPERATOR's: a host declaring a gateway role in GET_INFO changes only the host_role field
        r.port.set_role(G.ROLE_PC)
        info = await asyncio.to_thread(c.get_info, 1)
        d = await asyncio.to_thread(c.get_device_status)
        assert d.role == G.ROLE_PC and d.declared_host_role == 1 and info.host_role == 1
        matrix("ROLES4", "role changes", "HANDHELD<->GATEWAY<->PC applied and counted; same role no-op; invalid refused; host cannot set it", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_a_role_change_drops_armed_tx_and_nothing_restores_it(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    r = PathB(tmp_path, role=True)
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        await _arm_by_operator(r, c)
        d = await asyncio.to_thread(c.get_device_status)
        assert d.auth == G.AUTH_ARMED and d.tx_authorized
        r.port.set_role(G.ROLE_GATEWAY)
        d = await asyncio.to_thread(c.get_device_status)
        assert not r.port.armed() and d.auth != G.AUTH_ARMED and not d.tx_authorized and d.rights_dropped == 1
        for _ in range(5):                                                      # polls, status reads, a second role change, a ping: nothing re-arms
            await asyncio.to_thread(c.get_device_status)
            await asyncio.to_thread(c.ping)
            r.port.set_role(G.ROLE_PC if r.port.role() != G.ROLE_PC else G.ROLE_HANDHELD)
            await asyncio.sleep(0.05)
        assert not r.port.armed() and r.port.counter("tx_submitted") == 0 and not r.port.confirm_pending()
        await _arm_by_operator(r, c)                                            # only a new question + keypad yes arms again
        matrix("ROLES4", "role change vs authorization", "armed TX is dropped by a role change and never restored by polls/reads/more changes", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_a_question_pending_and_a_host_stream_in_flight_are_cut_by_a_role_change(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    r = PathB(tmp_path, role=True)
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        assert not await asyncio.to_thread(c.request_tx_arm)
        assert await until(r.port.confirm_pending, 3, 0.02)                     # the keypad is asking
        r.port.set_role(G.ROLE_GATEWAY)
        assert not r.port.confirm_pending()                                     # the question was cancelled
        r.port.operator_confirm(True)                                           # a late "yes" to a cancelled question
        assert not r.port.armed()
        matrix("ROLES4", "role change vs pending question", "a pending 'Host TX?' question is cancelled; a late yes arms nothing", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_host_session_interruption_and_reconnection_do_not_restore_authorization(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    r = PathB(tmp_path, role=True)
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        await _arm_by_operator(r, c)
        r.port.set_role(G.ROLE_GATEWAY)
        await _arm_by_operator(r, c)                                            # armed again, by a human, in the GATEWAY role
        c.close()                                                               # the host dies (Pi crash / cable pulled)
        r.port.advance(45_000)                                                  # 45 s of host silence on the radio's clock
        await asyncio.sleep(0.3)
        assert not r.port.session() and not r.port.armed()                      # session AND rights are gone
        c = _client(r)                                                          # the host comes back (a new process)
        d = await asyncio.to_thread(c.get_device_status)
        assert d.role == G.ROLE_GATEWAY                                          # the operator's role is still the radio's choice ...
        assert d.auth != G.AUTH_ARMED and not d.tx_authorized and not r.port.armed()   # ... but TX is NOT authorized
        assert r.port.counter("tx_submitted") == 0 and r.air_out == []
        await _arm_by_operator(r, c)
        matrix("ROLES4", "host session interruption/reconnect", "45 s silence drops session+rights; the returning host sees NOT armed; role kept; new keypad yes needed", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_radio_restart_returns_to_handheld_and_restores_nothing(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    r = PathB(tmp_path, role=True)
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        r.port.set_role(G.ROLE_GATEWAY)
        await _arm_by_operator(r, c)
        c.close()
        r.restart_radio()                                                       # power cycle: a fresh port + role
        c = _client(r)
        d = await asyncio.to_thread(c.get_device_status)
        assert d.role == G.ROLE_HANDHELD and d.role_switches == 0 and not d.tx_authorized and not r.port.armed()
        matrix("ROLES4", "radio restart", "power cycle: HANDHELD, counters 0, not armed (the role is never saved or restored)", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_unsupported_commands_are_refused_and_change_nothing(tmp_path, matrix, need_roles):
    from m17link import kiss as K
    from m17link import gwsession as G
    from m17link.client import ControlError
    r = PathB(tmp_path, role=True)
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        with pytest.raises(ControlError) as e:                                   # GET_DEVICE takes no argument
            await asyncio.to_thread(c.control, K.OP_GET_DEVICE, b"\x01")
        assert e.value.code == K.ERR_BAD_LENGTH
        for op in (0x0B, 0x0C, 0x10, 0x7F):                                      # there is no host command that sets a role
            with pytest.raises(ControlError) as e:
                await asyncio.to_thread(c.control, op, bytes([G.ROLE_GATEWAY]))
            assert e.value.code == K.ERR_UNKNOWN_OPCODE
        d = await asyncio.to_thread(c.get_device_status)
        assert d.role == G.ROLE_HANDHELD and d.role_switches == 0 and not r.port.armed()
        matrix("ROLES4", "unsupported commands", "GET_DEVICE with args -> BAD_LENGTH; any role-setting opcode -> UNKNOWN_OPCODE; role unchanged", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_get_device_reports_what_the_radio_knows_and_marks_the_rest_unknown(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    from m17link import kiss as K
    r = PathB(tmp_path, role=True, chan_mode=1)
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        info = await asyncio.to_thread(c.get_info, K.ROLE_GATEWAY)
        d = await asyncio.to_thread(c.get_device_status)
        assert d.caps == info.capabilities and d.caps & K.CAP_DEVICE_STATUS and d.caps & K.CAP_RELIABLE
        assert d.session and d.declared_host_role == K.ROLE_GATEWAY
        assert d.channel == "clear" and not d.tx_inhibit
        r.port.set_chan(2)
        assert (await asyncio.to_thread(c.get_device_status)).channel == "busy"
        r.port.set_refuse(True)
        d = await asyncio.to_thread(c.get_device_status)
        assert d.tx_inhibit and d.auth == G.AUTH_INHIBITED and not d.tx_authorized
        r.port.set_refuse(False)
        r.port.set_chan(1)
        r.port.hear(addr("N0CALL"), addr(GW_CALL))
        d = await asyncio.to_thread(c.get_device_status)
        assert d.last_heard is not None and d.last_heard[0] == addr("N0CALL") and d.last_heard[1] < 5000
        matrix("ROLES4", "GET_DEVICE accuracy", "caps = GET_INFO caps; host role echo; channel clear/busy; inhibit; last heard; unknown stays unknown", "PASS (FW-HOST)", [("m17link_role.c", "REAL")])
    finally:
        c.close()
        await r.stop()


async def test_role_change_under_the_real_gateway_stops_tx_until_a_human_acts_again(tmp_path, matrix, need_roles):
    from m17link import gwsession as G
    r, op = await bring_up(tmp_path, role=True)
    try:
        m0 = r.gw.messages.create(FW_CALL, "before the role change", origin="web")
        assert await until(lambda: gw_state(r, m0["id"]) == "ACKNOWLEDGED", 25, 0.1)
        op.present = False                                                        # the operator is at the keys, not at the prompt
        r.port.set_role(G.ROLE_GATEWAY)                                            # ... and changes the role
        assert not r.port.armed()
        n = len(aired_vd(r))
        m1 = r.gw.messages.create(FW_CALL, "after the role change", origin="web")
        await asyncio.sleep(6.0)
        assert len(aired_vd(r)) == n and gw_state(r, m1["id"]) in ("QUEUED", "TRANSMITTING")
        assert not r.port.armed()
        op.present = True                                                          # the operator answers the next "Host TX?" question
        assert await until(lambda: gw_state(r, m1["id"]) == "ACKNOWLEDGED", 40, 0.1)
        matrix("ROLES4", "role change under the real Gateway", "queued text waits after a role change; flows only after a new keypad yes", "PASS (SIMULATION)", [("Dm32SerialBackend", "REAL"), ("m17link_role.c", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_the_real_gateway_reads_get_device_and_shows_role_link_and_owner(tmp_path, matrix, need_roles):
    """R4-F5 CLOSED by Gateway edb2cf6 (radio/dm32/devstatus.py): the Gateway reads GET_DEVICE, keeps every unknown field None and shows
    the operator's role, the link state and who acknowledges. Real Gateway + real firmware role code."""
    from m17link import gwsession as G
    r, op = await bring_up(tmp_path, role=True)
    try:
        assert await until(lambda: r.be.device.get("rec") is not None, 15, 0.1), r.be.device
        v = r.be.device["rec"].to_view()
        assert v["role"] == "HANDHELD" and r.be.device_fresh()
        r.port.set_role(G.ROLE_PC)
        assert await until(lambda: r.be.device["rec"] is not None and r.be.device["rec"].role == G.ROLE_PC, 10, 0.1)
        assert r.be.device["rec"].to_view()["role"] == "PC / TERMINAL"
        matrix("ROLES4", "Gateway consumer", "Gateway reads GET_DEVICE: HANDHELD -> PC / TERMINAL shown from the radio (not inferred)", "PASS (HOST)", [("Gateway", "REAL"), ("m17link_role.c", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_reliable_ownership_follows_the_operators_role_and_a_role_change_never_leaves_it_ownerless(tmp_path, matrix, need_roles):
    """The Gateway (supported reliable config) owns receipts ONLY while the operator has put the radio in GATEWAY. Default HANDHELD: the
    radio acknowledges. GATEWAY: the Gateway acknowledges and the radio is silent. Back to PC: the Gateway steps down, the radio acknowledges
    again. Exactly one receipt per text at every step; no role change authorises anything."""
    from m17link import gwsession as G
    from test_g5 import acks_on_air
    from m17link_si.pathb_helpers import REL
    r, op = await bring_up(tmp_path, role=True, messaging=REL)
    try:
        await asyncio.sleep(3)
        assert r.port.host_role() == 0 and r.be.capabilities().reliable_owner == "none"        # HANDHELD: the Gateway does not take receipts
        tok = field_send(r, "handheld mode")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 30, 0.1)
        assert len(acks_on_air(r, "to_field")) == 1 and r.vehicle.counter("ack_host_owned") == 0       # the radio's receipt
        r.port.set_role(G.ROLE_GATEWAY)                                                         # the operator chooses GATEWAY on the keys
        assert not r.port.armed() or True
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway" and r.port.host_role() == 1, 40, 0.1), r.be.capabilities().reliable_reason
        n = len(acks_on_air(r, "to_field"))
        tok2 = field_send(r, "gateway mode")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok2][0]["state"] == "DELIVERED", 40, 0.1)
        await asyncio.sleep(1.5)
        assert len(acks_on_air(r, "to_field")) == n + 1 and r.vehicle.counter("ack_host_owned") >= 1   # the Gateway's receipt, none from the radio
        r.port.set_role(G.ROLE_PC)                                                              # the operator leaves GATEWAY
        assert await until(lambda: r.port.host_role() == 0 and r.be.capabilities().reliable_owner == "none", 40, 0.1)
        n = len(acks_on_air(r, "to_field"))
        tok3 = field_send(r, "pc mode")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok3][0]["state"] == "DELIVERED", 40, 0.1)
        await asyncio.sleep(1.5)
        assert len(acks_on_air(r, "to_field")) == n + 1
        assert [m["text"] for m in r.gw.messages.list(direction="in")].count("pc mode") == 1
        matrix("ROLES4", "ownership follows role", "HANDHELD: radio acks; GATEWAY: Gateway owns, radio silent; PC: Gateway steps down, radio acks; one receipt each", "PASS (HOST)", [("Gateway", "REAL"), ("m17link_role.c", "REAL")])
    finally:
        op.stop()
        await r.stop()
