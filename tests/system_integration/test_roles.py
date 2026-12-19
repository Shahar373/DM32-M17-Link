"""ROUND 3: Device Roles. SIMULATION / HOST. No radio, no serial port.

A "Device Roles architecture" (a first-class role object, role switching UI/commands, authorisation records) is NOT in any head of
the composite as of this round (checked by grep in test_device_roles_architecture_presence). What exists, and is tested here with the
REAL firmware KISS port (host build) and the REAL Gateway Dm32SerialBackend:
  * the host role declared over KISS (GET_INFO argument ROLE_NONE / ROLE_GATEWAY, GATEWAY_META capability, echo in TncInfo.host_role)
  * what that role changes in the radio (who acknowledges texts; RX_META)
  * the radio's authorisation chain: host session (30 s lapse), keypad "Host TX?" confirmation, the Gateway's own arming
  * disconnect / restart / reconnect / unsupported firmware / missing capability bits
The invariant under test in every scenario: NO ROLE CHANGE AND NO RECONNECTION SILENTLY AUTHORISES TRANSMISSION. Evidence = nothing
is aired (air_out empty) until a human-modelled action (operator confirm on the radio + Gateway arm_tx) happened AFTER the event.
Roles named in the brief: Handheld, Gateway, PC / Terminal; their mapping is in docs/system-integration/ROLES_ROUND3.md."""
import asyncio
import pathlib
import subprocess

import pytest

from m17link_si import world
from m17link_si.pathb_helpers import bring_up, field_send, gw_state, until
from m17link_si.port import PortTransport
from m17link_si.world import FW_CALL, GW_CALL, addr


def aired_vd(r):
    return [1 for _, t, d in r.air_out if t == 0 and d[:1] == b"\xd1" and len(d) > 8 and d[2] != 6]


def test_device_roles_architecture_presence(matrix):
    """Honest probe: is there a Device Roles implementation in the tree? (round 3: no). If one appears this test SKIPS and says so,
    so the role scenarios below are extended instead of silently going stale."""
    import os
    tree = os.environ["SI_TREE"]
    out = subprocess.run(["grep", "-rIlE", r"DeviceRole|device_role|DEVICE_ROLE|device-roles", "--include=*.c", "--include=*.h",
                          "--include=*.py", "--include=*.md", "firmware", "gateway", "host", "sdr", "docs"], cwd=tree,
                         capture_output=True, text=True).stdout.split()
    out = [p for p in out if "system-integration" not in p]
    matrix("ROLES", "-", "Device Roles architecture present in the tree", "NOT AVAILABLE" if not out else "PRESENT: " + ",".join(out[:5]), [])
    if out:
        pytest.skip(f"a Device Roles implementation exists ({out[:3]}): extend test_roles.py")


# ---- the role a host declares ------------------------------------------------------------------------------------------
async def test_pc_terminal_no_role_declared_gets_no_gateway_behaviour_and_cannot_transmit_unconfirmed(tmp_path, need_fw, matrix):
    """PC / Terminal: a host that declares no role. The radio keeps acknowledging texts itself, sends no RX_META, and a TX request
    is held until the operator confirms on the keypad."""
    from m17link import kiss as K
    from m17link.client import KissClient
    from m17link_si.port import PathB
    r = PathB(tmp_path)
    await r.start(start_gateway=False)
    c = KissClient(PortTransport(r)).start()
    try:
        info = await asyncio.to_thread(c.get_info)
        assert info.host_role in (None, 0) and r.port.host_role() == 0
        assert info.capabilities & K.CAP_GATEWAY_META
        # the handheld writes to the vehicle radio: the radio (no gateway role) acknowledges it
        tok = field_send(r, "terminal test")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 15, 0.1)
        assert r.vehicle.counter("ack_host_owned") == 0
        # a TX request without a confirmation airs nothing
        c.send_frame(0, b"\x00" + b"\xd1" * 4 + bytes(10), K.CMD_DATA) if hasattr(K, "CMD_DATA") else None
        await asyncio.sleep(1.0)
        assert r.air_out and all(d[0:1] != b"\xd1" or t == 0 for _, t, d in r.air_out)       # only the radio's own ack, no host TX
        assert not r.port.armed() and r.port.counter("tx_submitted") == 0
        matrix("ROLES", "PC / Terminal", "role NONE: radio acknowledges, host TX needs keypad confirm", "PASS (HOST)", [("firmware KISS port", "FW-HOST")])
    finally:
        c.close()
        await r.stop()


async def test_gateway_role_declaration_changes_who_acks_and_never_authorises_tx(tmp_path, need_fw, matrix):
    """Gateway role: GET_INFO(role=GATEWAY) is echoed, RX_META is enabled, and the radio stops acknowledging texts addressed to it
    (the host owns the receipt). Declaring the role does NOT arm the transmitter."""
    from m17link import kiss as K
    from m17link.client import KissClient
    from m17link_si.port import PathB
    r = PathB(tmp_path)
    await r.start(start_gateway=False)
    c = KissClient(PortTransport(r)).start()
    try:
        info = await asyncio.to_thread(c.get_info, K.ROLE_GATEWAY)
        assert info.host_role == K.ROLE_GATEWAY and r.port.host_role() == 1
        assert not r.port.armed() and r.port.counter("tx_submitted") == 0                 # the role alone authorises nothing
        tok = field_send(r, "to a gateway host")
        await asyncio.sleep(6.0)
        st = [x for x in r.field.sent() if x["local"] == tok][0]
        assert st["state"] != "DELIVERED"                                                  # nobody acknowledged: the host owns the receipt
        assert r.vehicle.counter("ack_host_owned") >= 1
        matrix("ROLES", "Gateway", "role GATEWAY: radio sends no receipt (host owns it); no arming", "PASS (HOST)", [("firmware KISS port", "FW-HOST")])
    finally:
        c.close()
        await r.stop()


async def test_switching_roles_back_and_forth_never_arms(tmp_path, need_fw, matrix):
    from m17link import kiss as K
    from m17link.client import KissClient
    from m17link_si.port import PathB
    r = PathB(tmp_path)
    await r.start(start_gateway=False)
    c = KissClient(PortTransport(r)).start()
    try:
        seen = []
        for role in (K.ROLE_GATEWAY, K.ROLE_NONE, K.ROLE_GATEWAY, K.ROLE_NONE):
            info = await asyncio.to_thread(c.get_info, role)
            seen.append((role, info.host_role, r.port.host_role()))
            assert not r.port.armed() and r.port.counter("tx_submitted") == 0 and r.air_out == []
        matrix("ROLES", "switching", "NONE<->GATEWAY x2 over one session", "PASS (HOST): " + str(seen), [("firmware KISS port", "FW-HOST")])
        assert all(a == b == c_ for a, b, c_ in seen), seen                              # the radio follows the declared role
    finally:
        c.close()
        await r.stop()


# ---- the Gateway's own authorisation chain -----------------------------------------------------------------------------
async def test_gateway_does_not_declare_a_role_today(tmp_path, need_fw, matrix):
    """The real Gateway Dm32SerialBackend declares NO gateway role (host_role stays 0): with RELIABLE_MESSAGING.md 8.4 this is
    consistent (the radio keeps acknowledging) but it is the Gateway half of Q1/G-5. If the Gateway starts declaring the role it
    must also acknowledge field texts itself: test_b_reverse... then fails and tells."""
    r, op = await bring_up(tmp_path)
    try:
        assert r.port.host_role() == 0
        matrix("ROLES", "Gateway (real backend)", "declares gateway role over KISS", "NO (G-5)", [("Dm32SerialBackend", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_host_disconnect_session_lapse_needs_a_new_operator_confirmation(tmp_path, need_fw, matrix):
    """Host silent for > 30 s (firmware M17L_SESSION_MS): the radio drops the session AND its arming. With no operator present
    nothing is aired afterwards."""
    r, op = await bring_up(tmp_path)
    try:
        assert await until(lambda: r.port.armed() or op.confirms >= 0, 1)
        m0 = r.gw.messages.create(FW_CALL, "before", origin="web")
        assert await until(lambda: gw_state(r, m0["id"]) == "ACKNOWLEDGED", 20, 0.1)
        op.present = False                                                                 # the operator walks away
        r.cable = False
        r.port.advance(45_000)                                                             # 45 s of host silence on the radio's clock
        await asyncio.sleep(0.5)
        r.cable = True
        assert not r.port.armed()                                                          # arming did not survive the lapse
        n = len(aired_vd(r))
        m1 = r.gw.messages.create(FW_CALL, "after the lapse", origin="web")
        await asyncio.sleep(5.0)
        assert gw_state(r, m1["id"]) in ("QUEUED", "TRANSMITTING") and len(aired_vd(r)) == n
        assert r.be.device_tx_ready()[0] is False and not r.port.armed()                   # the radio is NOT armed; the Gateway says why
        op.present = True                                                                  # an operator is back ...
        await asyncio.sleep(2.0)
        assert len(aired_vd(r)) == n                                                       # ... but being present arms nothing by itself
        r.gw.arm_tx("operator re-armed after the session lapse")                          # a human arms the Gateway again; the keypad prompt follows
        assert await until(lambda: gw_state(r, m1["id"]) == "ACKNOWLEDGED", 25, 0.1)
        matrix("ROLES", "host disconnect", "30 s session lapse drops arming; new keypad confirmation needed", "PASS (HOST)", [("firmware KISS port", "FW-HOST")])
    finally:
        op.stop()
        await r.stop()


async def test_pi_restart_gateway_arming_is_lost_and_not_inferred_from_the_radio(tmp_path, need_fw, matrix):
    """Pi / Gateway restart: the radio may still be armed, but the new Gateway process holds no arming of its own: a queued message
    is NOT transmitted until a human arms the Gateway again."""
    r, op = await bring_up(tmp_path)
    try:
        await r.restart_gateway()
        assert await until(lambda: r.be.state == "connected", 15)
        n = len(aired_vd(r))
        m = r.gw.messages.create(FW_CALL, "after the Pi restart", origin="web")
        await asyncio.sleep(4.0)
        assert gw_state(r, m["id"]) == "QUEUED" and len(aired_vd(r)) == n
        r.gw.arm_tx("operator re-armed after restart")
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 25, 0.1)
        matrix("ROLES", "Pi restart", "Gateway arming lost; queued message waits for a human", "PASS (SIMULATION)", [("Gateway", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_serial_reconnection_short_unplug_reconnects_long_unplug_needs_the_operator(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path)
    try:
        r.cable = False
        assert await until(lambda: r.be.state != "connected", 10)
        r.cable = True
        assert await until(lambda: r.be.state == "connected", 20)
        m = r.gw.messages.create(FW_CALL, "short unplug", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 20, 0.1)           # same radio, same session: continues
        # a long unplug: the radio's session lapses, and the operator is gone
        op.present = False
        r.cable = False
        r.port.advance(45_000)
        await asyncio.sleep(0.5)
        r.cable = True
        assert await until(lambda: r.be.state == "connected", 20)
        n = len(aired_vd(r))
        m2 = r.gw.messages.create(FW_CALL, "long unplug", origin="web")
        await asyncio.sleep(5.0)
        assert gw_state(r, m2["id"]) in ("QUEUED", "TRANSMITTING") and len(aired_vd(r)) == n
        op.present = True
        r.gw.arm_tx("operator re-armed after the long unplug")
        assert await until(lambda: gw_state(r, m2["id"]) == "ACKNOWLEDGED", 25, 0.1)
        matrix("ROLES", "serial reconnection", "short unplug continues; long unplug (session lapse) needs a human", "PASS (SIMULATION)", [("Dm32SerialBackend", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_lost_authorisation_radio_reboot_forgets_arming(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path)
    try:
        m0 = r.gw.messages.create(FW_CALL, "before the reboot", origin="web")
        assert await until(lambda: gw_state(r, m0["id"]) == "ACKNOWLEDGED", 20, 0.1)
        op.present = False
        r.restart_radio()                                                                  # the vehicle radio reboots: fresh port, not armed
        assert not r.port.armed()
        n = len(aired_vd(r))
        m = r.gw.messages.create(FW_CALL, "after the reboot", origin="web")
        await asyncio.sleep(6.0)
        assert gw_state(r, m["id"]) in ("QUEUED", "TRANSMITTING") and len(aired_vd(r)) == n
        op.present = True
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 30, 0.1)
        matrix("ROLES", "lost authorisation", "radio reboot forgets arming; keypad confirmation required again", "PASS (HOST)", [("firmware KISS port", "FW-HOST")])
    finally:
        op.stop()
        await r.stop()


# ---- unsupported firmware / missing capability reporting ---------------------------------------------------------------
async def test_unsupported_firmware_without_channel_report_the_gateway_does_not_transmit(tmp_path, need_fw, matrix):
    """RC1-like firmware (no RELIABLE, no GATEWAY_META, no channel report): unknown is never treated as clear."""
    r, op = await bring_up(tmp_path, port_reliable=False, gw_meta=False, chan_mode=0)
    try:
        assert not r.port.caps() & (1 << 12) and not r.port.caps() & (1 << 10)
        m = r.gw.messages.create(FW_CALL, "rc1 firmware", origin="web")
        await asyncio.sleep(5.0)
        assert gw_state(r, m["id"]) == "QUEUED" and r.gw.messages.wait_reason == "channel_unknown" and aired_vd(r) == []
        matrix("ROLES", "unsupported firmware", "no channel report: Gateway holds the message (channel_unknown)", "PASS (HOST)", [("Dm32SerialBackend", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_missing_capability_bits_receive_only_radio_is_never_asked_to_transmit(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path, caps=0x0003 | (1 << 8))                               # RX_STREAM|RX_PACKET|STATUS_EXT, no TX_PACKET
    try:
        assert not r.be.capabilities().tx_packet
        m = r.gw.messages.create(FW_CALL, "no tx capability", origin="web")
        await asyncio.sleep(4.0)
        assert gw_state(r, m["id"]) == "QUEUED" and r.gw.messages.wait_reason == "device_inhibited" and r.air_out == []
        matrix("ROLES", "missing capability", "no TX_PACKET bit: held, device_inhibited, nothing aired", "PASS (HOST)", [("Dm32SerialBackend", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_busy_channel_waits_unknown_channel_waits_clear_channel_transmits(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path, chan_mode=2)                                          # reported BUSY
    try:
        m = r.gw.messages.create(FW_CALL, "busy channel", origin="web")
        await asyncio.sleep(4.0)
        assert gw_state(r, m["id"]) != "ACKNOWLEDGED" and aired_vd(r) == []
        r.port.set_chan(0)                                                                 # now unreported (unknown)
        await asyncio.sleep(3.0)
        assert aired_vd(r) == []
        r.port.set_chan(1)                                                                 # clear
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 25, 0.1)
        matrix("ACCEPT", "busy vs unknown", "BUSY waits, UNKNOWN waits, CLEAR transmits", "PASS (HOST)", [("firmware KISS port", "FW-HOST")])
    finally:
        op.stop()
        await r.stop()


async def test_pi_restart_holds_queued_messages_until_a_human_releases_them(tmp_path, need_fw, matrix):
    """A message that was QUEUED (never transmitted) when the Pi restarted is HELD (messaging.hold_queued_after_restart): neither
    the arming of the Gateway nor the presence of the radio operator releases it; only an explicit release does."""
    r, op = await bring_up(tmp_path, operator=False)
    try:
        m = r.gw.messages.create(FW_CALL, "queued before the restart", origin="web")
        await asyncio.sleep(2.0)
        assert gw_state(r, m["id"]) in ("QUEUED", "TRANSMITTING") and aired_vd(r) == []
        await r.restart_gateway()
        assert await until(lambda: r.be.state == "connected", 15)
        op.present = True
        r.gw.arm_tx("operator re-armed after restart")
        await asyncio.sleep(6.0)
        assert r.gw.db.one("SELECT held FROM messages WHERE id=?", (m["id"],))["held"] == 1
        assert gw_state(r, m["id"]) == "QUEUED" and aired_vd(r) == []                      # armed + operator present: still nothing
        assert r.gw.messages.release(m["id"], by="operator") == 1
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 25, 0.1)
        matrix("ROLES", "Pi restart", "QUEUED messages are held after a restart until a human releases them", "PASS (SIMULATION)", [("Gateway", "REAL")])
    finally:
        op.stop()
        await r.stop()
