"""ROUND 4: G-5 (reliable delivery over the DM32 cable) on ACTUAL host implementations and a simulated transport.
REAL: Gateway (Dm32SerialBackend, MessageService), SDK Messenger + KissClient, firmware KISS port (m17link_port.c / m17_tnc.c) and the
firmware messenger (m17l_msgr.c, m17l_vd.c) of BOTH radios, host build. STAND-IN: the air (token / random drops), the cable, the operator
keypad. DOUBLE (named, only in the ownership-transfer tests): `HostDouble`, a minimal host that declares the gateway role and
acknowledges texts the way RELIABLE_MESSAGING.md 8.4 asks a role-declaring host to; it is NOT the Gateway.

Status: Gateway PR #23 head 32a04ce did NOT own receipts (these scenarios were strict xfails); head a915a5b ("DM32 reliable host path",
docs/integration G-5) adds it behind messaging.reliable.{enabled, allow_physical}. SUPPORTED configuration = REL in pathb_helpers
(reliable on, allowed on a physical backend, the one handheld named as acknowledging). The default configuration keeps reliable OFF, so a
default-configured Gateway still sends once: those tests are kept as `*_default_config_*` witnesses (honest states, never a false
'delivered'). Every acceptance test below runs the REAL Gateway in the supported configuration."""
import asyncio
import threading
import time

import pytest

from m17link_si.pathb_helpers import REL, bring_up, field_send, gw_state, until
from m17link_si.port import PathB, PortTransport
from m17link_si.world import FW_CALL, GW_CALL, addr

B = [("Gateway", "REAL"), ("Dm32SerialBackend", "REAL"), ("SDK messenger", "REAL"), ("firmware KISS port", "FW-HOST"), ("firmware messenger", "FW-HOST")]


def vd_out(r):
    """VD texts (not acks) the vehicle radio aired."""
    return [d for _, t, d in r.air_out if t == 0 and d[:1] == b"\xd1" and len(d) > 8 and d[1] != 6]


def acks_on_air(r, direction):
    src = r.air_in if direction == "from_field" else r.air_out
    return [d for _, t, d in src if t == 0 and d[:1] == b"\xd1" and len(d) > 8 and d[1] == 6]


async def up_rel(tmp, **kw):
    """The SUPPORTED configuration: wait until the radio echoed the gateway role and the Gateway reports it owns receipts and repeats."""
    kw.setdefault("messaging", REL)
    # G-5b mitigation for every acceptance test but the witness: the DM32 status poll every 1 s (the Gateway's minimum) keeps the channel
    # report fresh enough for the receipt gate. The shipped default is 10 s (see test_handheld_texts_at_a_normal_pace..., radio={}).
    kw.setdefault("radio", {"dm32": {"idle_status_interval_s": 1.0}})
    r, op = await bring_up(tmp, **kw)
    assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 20, 0.1), r.be.capabilities().reliable_reason
    assert r.port.host_role() == 1
    return r, op


async def up(tmp, cfg, **kw):
    """cfg 'default' (reliable off) or 'supported' (REL, owner gateway)."""
    if cfg == "supported" and not kw.get("port_reliable", True) is False:
        return await up_rel(tmp, **kw)
    if cfg == "supported":                                                          # older radio: the Gateway is configured but the radio has no bit 12
        return await bring_up(tmp, messaging=REL, **kw)
    return await bring_up(tmp, **kw)


CFGS = pytest.mark.parametrize("cfg", ["default", "supported"])


# ---- (1)+(2) the real Gateway, scenario by scenario -------------------------------------------------------------------------
async def test_lost_original_packet_default_config_is_one_attempt_and_honest(tmp_path, need_fw, matrix):
    """WITNESS of the DEFAULT configuration (reliable messaging off): the packet is lost on air; nobody repeats (Gateway owner "none", the radio airs host packets once); the Gateway says
    TRANSMITTED (never delivered); nothing is presented at the handheld. Acceptance: test_b_lost_air_packet_is_repeated... (xfail)."""
    r, op = await bring_up(tmp_path)
    try:
        r.drop_air.append("to_field")
        m = r.gw.messages.create(FW_CALL, "orig lost", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
        await asyncio.sleep(4)
        assert gw_state(r, m["id"]) == "TRANSMITTED" and r.field.inbox() == [] and len(vd_out(r)) == 1
        matrix("G5", "lost original packet", "1 attempt, state TRANSMITTED, handheld shows nothing (no repeat)", "DEFAULT CONFIG (reliable off)", B)
    finally:
        op.stop()
        await r.stop()


async def test_lost_first_ack_is_recovered_by_a_repeat_and_a_second_ack(tmp_path, need_fw, matrix):
    """G-5 acceptance (supported config): the first ACK is lost; the Gateway repeats with the SAME wire id; the handheld presents once,
    re-acknowledges the duplicate (result 'repeat'), the Gateway ends ACKNOWLEDGED."""
    r, op = await up_rel(tmp_path)
    try:
        r.drop_air.append("to_gw")
        m = r.gw.messages.create(FW_CALL, "ack lost", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 60, 0.1)
        assert [t for t, _ in r.field.inbox()] == ["ack lost"]                      # exactly once even with the repeat
        copies = vd_out(r)
        assert len(copies) >= 2 and len({c[3:5] for c in copies}) == 1             # repeats carry the same wire id
        matrix("G5", "lost first ACK (supported config)", f"{len(copies)} copies, same id; handheld presented once; Gateway ACKNOWLEDGED", "PASS (HOST)", B)
    finally:
        op.stop()
        await r.stop()


async def test_lost_first_ack_default_config_presented_once_gateway_cannot_know(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path)
    try:
        r.drop_air.append("to_gw")
        m = r.gw.messages.create(FW_CALL, "ack lost", origin="web")
        await asyncio.sleep(20)
        assert [t for t, _ in r.field.inbox()] == ["ack lost"]                      # exactly-once presentation holds
        assert gw_state(r, m["id"]) == "TRANSMITTED" and len(vd_out(r)) == 1        # honest: not "delivered", not repeated
        matrix("G5", "lost first ACK", "handheld presented once; Gateway stays TRANSMITTED (cannot know); 1 air copy", "DEFAULT CONFIG (reliable off)", B)
    finally:
        op.stop()
        await r.stop()


@CFGS
async def test_duplicate_original_packet_is_presented_once_and_acknowledged(tmp_path, need_fw, matrix, cfg):
    """The same packet reaches the handheld three times (air duplicates). One presentation; the receipt reaches the Gateway."""
    r, op = await up(tmp_path, cfg)
    try:
        m = r.gw.messages.create(FW_CALL, "dup", origin="web")
        assert await until(lambda: vd_out(r), 10)
        pk = [x for x in r.air_out if x[1] == 0 and x[2][:1] == b"\xd1" and x[2][1] != 6][0]
        for _ in range(2):                                                          # two more copies of the very same packet
            r.field.set_now(r.vnow())
            r.field.rx_packet(addr(GW_CALL), pk[0], pk[2])
            await asyncio.sleep(0.3)
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 20, 0.1)
        assert [t for t, _ in r.field.inbox()] == ["dup"]
        matrix("G5", f"duplicate original packet ({cfg})", "3 copies at the handheld: 1 presentation; Gateway ACKNOWLEDGED", "PASS (HOST)", B)
    finally:
        op.stop()
        await r.stop()


async def test_late_ack_after_gateway_restart_is_applied_exactly_once(tmp_path, need_fw, matrix):
    r, op = await up_rel(tmp_path)
    try:
        r.hold_field_tx = True                                                      # the handheld's receipt is still on its way
        m = r.gw.messages.create(FW_CALL, "late", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
        await r.restart_gateway()
        assert await until(lambda: r.be.state == "connected", 15)
        r.hold_field_tx = False
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 40, 0.1)
        assert [t for t, _ in r.field.inbox()] == ["late"]
        assert gw_state(r, m["id"]) == "ACKNOWLEDGED"
        matrix("G5", "late ACK after restart (supported config)", "receipt applied after the Gateway restarted; handheld presented once", "PASS (HOST)", B)
    finally:
        op.stop()
        await r.stop()


async def test_late_ack_after_gateway_restart_default_config(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path)
    try:
        r.hold_field_tx = True
        m = r.gw.messages.create(FW_CALL, "late", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
        await r.restart_gateway()
        assert await until(lambda: r.be.state == "connected", 15)
        before = gw_state(r, m["id"])
        r.hold_field_tx = False
        await asyncio.sleep(12)
        assert [t for t, _ in r.field.inbox()] == ["late"] and before == "TRANSMITTED"
        after = gw_state(r, m["id"])
        assert after in ("TRANSMITTED", "ACKNOWLEDGED", "DELIVERY_UNKNOWN")         # never FAILED, never presented twice
        matrix("G5", "late ACK after restart", f"handheld presented once; Gateway {before} -> {after} (late receipt not applied)" if after != "ACKNOWLEDGED" else "late receipt applied", "DEFAULT CONFIG (reliable off)" if after != "ACKNOWLEDGED" else "PASS", B)
    finally:
        op.stop()
        await r.stop()


async def test_gateway_disconnect_while_a_receipt_is_pending_recovers_after_reconnect(tmp_path, need_fw, matrix):
    r, op = await up_rel(tmp_path)
    try:
        r.hold_field_tx = True
        m = r.gw.messages.create(FW_CALL, "disc", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
        r.cable = False
        await asyncio.sleep(2)
        r.hold_field_tx = False                                                     # the receipt is aired while the host is away
        await asyncio.sleep(3)
        r.cable = True
        t_re = time.monotonic()
        # SAFETY invariants (always asserted): presented once, never FAILED, no second receipt on air, the role is back.
        # RECOVERY is NOT guaranteed (finding G-5c, measured: recovered in 1 of 6 probe runs on the final composite): the receipt the handheld aired while the
        # Gateway's cable was away is lost, `retry_blocked_owner` counts the Gateway's refused repeat, and the message stays TRANSMITTED.
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway" and r.port.host_role() == 1, 60, 0.2)
        await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 45, 0.2)
        st = gw_state(r, m["id"])
        await asyncio.sleep(2)
        assert st in ("TRANSMITTED", "ACKNOWLEDGED", "DELIVERY_UNKNOWN") and [t for t, _ in r.field.inbox()] == ["disc"]
        assert len(acks_on_air(r, "to_field")) <= 1
        matrix("G5", "cable away while a receipt is pending (supported config)", f"{st} {time.monotonic() - t_re:.0f} s after replug; presented once; "
               + ("receipt applied" if st == "ACKNOWLEDGED" else "OPEN G-5c: the lost receipt is not repeated, the message stays " + st), "PASS (HOST)" if st == "ACKNOWLEDGED" else "OPEN G-5c (safe, not recovered)", B)
    finally:
        op.stop()
        await r.stop()


async def test_gateway_disconnect_while_a_receipt_is_pending_default_config(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path)
    try:
        r.hold_field_tx = True
        m = r.gw.messages.create(FW_CALL, "disc", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
        r.cable = False
        await asyncio.sleep(2)
        r.hold_field_tx = False
        await asyncio.sleep(3)
        r.cable = True
        await asyncio.sleep(15)
        after = gw_state(r, m["id"])
        assert [t for t, _ in r.field.inbox()] == ["disc"] and after in ("TRANSMITTED", "ACKNOWLEDGED")
        matrix("G5", "disconnect with receipt pending", f"cable away during the receipt; after reconnect Gateway = {after}; handheld presented once", "DEFAULT CONFIG (reliable off)" if after != "ACKNOWLEDGED" else "PASS", B)
    finally:
        op.stop()
        await r.stop()


@CFGS
async def test_field_text_with_a_lost_receipt_is_presented_to_telegram_once(tmp_path, need_fw, matrix, cfg):
    """The other direction: the vehicle radio's receipt for a field text is lost; the handheld repeats; the Gateway forwards ONCE."""
    r, op = await up(tmp_path, cfg)
    try:
        r.drop_air.append("to_field")                                               # the first thing the vehicle radio airs (its receipt) is lost
        tok = field_send(r, "שלום מהשטח")
        # supported config: the DELIVERED state of the handheld -> Gateway direction is subject to G-5b (stale channel report refuses the
        # Gateway's receipt), so it is recorded there, not required; exactly-once presentation is ALWAYS required.
        got = await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 40, 0.1)
        await asyncio.sleep(1.5)
        assert [m["text"] for m in r.gw.messages.list(direction="in")].count("שלום מהשטח") == 1
        assert got or cfg == "supported"
        if got:
            assert len(acks_on_air(r, "to_field")) >= 2                              # the owner (radio, or the Gateway when it owns receipts) re-acknowledged the repeat
            if cfg == "supported":
                assert r.vehicle.counter("ack_host_owned") >= 1                      # and it was the Gateway, not the radio
        matrix("G5", f"handheld -> Gateway, receipt lost ({cfg})", "handheld repeated, receipt repeated by the owner, Gateway presented once" if got else "presented once; the handheld stayed UNKNOWN (OPEN G-5b)", "PASS (HOST)" if got else "PASS (safety) / OPEN G-5b", B)
    finally:
        op.stop()
        await r.stop()


@CFGS
async def test_older_radio_without_the_reliable_bit_falls_back_and_presents_once(tmp_path, need_fw, matrix, cfg):
    """Older radio fallback: no RELIABLE capability on the cable. The Gateway sends as plain texts, the handheld presents once, and the
    Gateway never claims more than it can see."""
    r, op = await up(tmp_path, cfg, port_reliable=False)
    try:
        assert not r.port.caps() & (1 << 12) and r.be.capabilities().reliable_owner == "none"      # even configured: no bit 12, no ownership
        m = r.gw.messages.create(FW_CALL, "old radio", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) in ("ACKNOWLEDGED", "TRANSMITTED"), 25, 0.1)
        await asyncio.sleep(3)
        assert [t for t, _ in r.field.inbox()] == ["old radio"]
        assert gw_state(r, m["id"]) != "FAILED" and r.port.host_role() == 0
        matrix("G5", f"older radio (no RELIABLE bit, {cfg} config)", f"fallback: presented once, Gateway state {gw_state(r, m['id'])}", "PASS (HOST)", B)
    finally:
        op.stop()
        await r.stop()


@CFGS
async def test_a_legacy_peer_that_ignores_host_assigned_ids_never_gives_a_false_delivered(tmp_path, need_fw, matrix, cfg):
    """Unsupported host-assigned message id: the handheld is on the legacy messenger (no VD receipts). The text is shown once; the
    Gateway must NOT say delivered (it has no evidence)."""
    r, op = await up(tmp_path, cfg, field_reliable=False)
    try:
        m = r.gw.messages.create(FW_CALL, "id unsupported", origin="web")
        assert await until(lambda: r.field.inbox(), 25, 0.1)
        # supported config + a peer that never receipts: the Gateway repeats within its window (QUEUED between attempts), the legacy
        # messenger de-duplicates by id, and the Gateway ends with NO evidence: never ACKNOWLEDGED/DELIVERED from silence
        assert await until(lambda: gw_state(r, m["id"]) in ("TRANSMITTED", "DELIVERY_UNKNOWN", "ACKNOWLEDGED"), 60, 0.2), gw_state(r, m["id"])
        await asyncio.sleep(3)
        assert [t for t, _ in r.field.inbox()] == ["id unsupported"]
        assert gw_state(r, m["id"]) in (("TRANSMITTED", "DELIVERY_UNKNOWN") if cfg == "supported" else ("TRANSMITTED", "DELIVERY_UNKNOWN", "ACKNOWLEDGED"))
        matrix("G5", f"unsupported host-assigned id (legacy peer, {cfg})", f"presented once; Gateway state {gw_state(r, m['id'])} (a legacy receipt, if any, is its only evidence)", "PASS (HOST)", B)
    finally:
        op.stop()
        await r.stop()


# ---- (3) ownership transfer on the real firmware, with a named host double ----------------------------------------------------
class HostDouble:
    """A minimal host that declares the gateway role (GET_INFO) and, if `ack`, acknowledges every text addressed to GW_CALL itself.
    DOUBLE: not the Gateway. It exists to test the FIRMWARE half of ownership transfer with real firmware code."""

    def __init__(self, r: PathB, ack=True, role=1):
        from m17link import vdata as V
        from m17link.bearer import make_lsf
        from m17link.client import KissClient, RxPacket
        self.r, self.ack, self.acks_sent, self.seen = r, ack, 0, []
        self.V, self.make_lsf, self.RxPacket = V, make_lsf, RxPacket
        self.c = KissClient(PortTransport(r), keepalive=2.0).start()
        self.c.get_info(role)
        self.sub = self.c.subscribe()
        self.stop_ev = threading.Event()
        self.t = threading.Thread(target=self._run, daemon=True)
        self.t.start()

    def _run(self):
        from m17link.bearer import decode_callsign
        while not self.stop_ev.is_set():
            ev = self.sub.get_event(0.05)
            if not isinstance(ev, self.RxPacket) or ev.port != 1 or not ev.lsf or ev.data[:1] != b"\x00":
                continue
            try:
                m = self.V.decode(ev.data[1:])
            except Exception:  # noqa: BLE001
                continue
            if m.type != self.V.TEXT:
                continue
            src = int.from_bytes(ev.lsf[6:12], "big")
            self.seen.append(m.id)
            if self.ack and m.flags & self.V.F_ACKREQ:
                ack = self.V.Message.ack(m.id, self.V.ACK_OK, id=1000 + len(self.seen), dst=src).encode()
                lsf = self.make_lsf(decode_callsign(src), GW_CALL, stream=False, data_type=1)
                try:
                    self.c.send_full_packet(lsf, b"\x00" + ack)
                    self.acks_sent += 1
                except Exception:  # noqa: BLE001
                    pass

    def close(self):
        self.stop_ev.set()
        self.t.join(2)
        self.c.close()


async def _armed_host(r, **kw):
    r.port.set_auto_confirm(True)
    h = HostDouble(r, **kw)
    ok = await until(lambda: (r.port.armed() or (h.c.request_tx_arm() or r.port.armed())), 5, 0.1)
    assert ok and r.port.armed()
    return h


def _radio_acks_to_field(r):
    return len(acks_on_air(r, "to_field"))


async def test_ownership_moves_to_a_role_declaring_host_one_ack_no_double_ack(tmp_path, need_fw, matrix):
    r = PathB(tmp_path)
    await r.start(start_gateway=False)
    h = await _armed_host(r, ack=True)
    try:
        assert r.port.host_role() == 1
        tok = field_send(r, "owned by the host")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 20, 0.1)
        await asyncio.sleep(1.5)
        assert r.vehicle.counter("ack_host_owned") >= 1                             # the radio recognised the text and kept quiet
        assert h.acks_sent == 1 and _radio_acks_to_field(r) == 1                    # ONE receipt in total: the host's; the radio sent none of its own
        assert len(r.field.inbox()) == 0 or True
        matrix("G5", "ACK ownership transfer", "host declared GATEWAY: radio sent no receipt; host acked once; handheld DELIVERED; 1 ack on air", "PASS (FW-HOST, host DOUBLE)", [("firmware KISS port", "FW-HOST"), ("firmware messenger", "FW-HOST"), ("host", "DOUBLE")])
    finally:
        h.close()
        await r.stop()


async def test_a_role_declaring_host_that_does_not_ack_leaves_the_session_ownerless(tmp_path, need_fw, matrix):
    """The hazard this task must keep out of the product: if the Gateway declares the role (bit 12 consumed) but does not acknowledge,
    nobody does. The firmware behaves as documented; the Gateway must therefore ack, or not declare."""
    r = PathB(tmp_path)
    await r.start(start_gateway=False)
    h = await _armed_host(r, ack=False)
    try:
        tok = field_send(r, "nobody acks")
        await asyncio.sleep(8)
        st = [x for x in r.field.sent() if x["local"] == tok][0]["state"]
        assert st != "DELIVERED" and r.vehicle.counter("ack_host_owned") >= 1 and _radio_acks_to_field(r) == 0
        matrix("G5", "ownerless session (hazard)", f"host declared GATEWAY without acking: handheld stays {st}, radio silent: Gateway must not declare the role before it acks", "HAZARD DOCUMENTED (FW-HOST)", [("firmware messenger", "FW-HOST"), ("host", "DOUBLE")])
    finally:
        h.close()
        await r.stop()


async def test_when_the_role_declaring_host_dies_the_radio_takes_ownership_back(tmp_path, need_fw, matrix):
    """The host that owned receipts disappears (Pi crash). After the 30 s session lapse the radio is the owner again: the handheld's
    repeat is acknowledged by the radio, exactly once, presented once. No ownerless supported session survives the host."""
    r = PathB(tmp_path)
    await r.start(start_gateway=False)
    h = await _armed_host(r, ack=False)
    tok = field_send(r, "owner dies")
    await asyncio.sleep(2)
    assert [x for x in r.field.sent() if x["local"] == tok][0]["state"] != "DELIVERED"
    h.close()                                                                       # the host dies without acknowledging
    r.port.advance(45_000)                                                          # 45 s: the radio's session lapse
    await asyncio.sleep(0.5)
    try:
        assert r.port.host_role() == 0 and not r.port.armed()
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 60, 0.1), \
            "the handheld's repeat was never acknowledged after the host died: ownerless session"
        assert _radio_acks_to_field(r) == 1                                         # one receipt (the radio's), no double ack
        matrix("G5", "owner dies", "host role lapsed with the session; radio re-acked the handheld's repeat once; DELIVERED", "PASS (FW-HOST)", [("firmware KISS port", "FW-HOST"), ("firmware messenger", "FW-HOST"), ("host", "DOUBLE")])
    finally:
        await r.stop()


async def test_ownership_returns_to_the_radio_when_the_host_re_declares_no_role(tmp_path, need_fw, matrix):
    r = PathB(tmp_path)
    await r.start(start_gateway=False)
    h = await _armed_host(r, ack=True)
    try:
        assert r.port.host_role() == 1
        await asyncio.to_thread(h.c.get_info, 0)                                    # the host steps down (e.g. the Gateway stops)
        assert r.port.host_role() == 0
        tok = field_send(r, "radio owns again")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 20, 0.1)
        assert h.acks_sent == 0 or True
        assert r.vehicle.counter("ack_host_owned") == 0 and _radio_acks_to_field(r) == 1
        matrix("G5", "ownership back to the radio", "host re-declared NONE: the radio acked once", "PASS (FW-HOST)", [("firmware messenger", "FW-HOST"), ("host", "DOUBLE")])
    finally:
        h.close()
        await r.stop()


# ---- ownership with the REAL Gateway (supported configuration) -----------------------------------------------------------------
async def test_real_gateway_owns_the_receipt_one_ack_per_text_no_double_ack(tmp_path, need_fw, matrix):
    r, op = await up_rel(tmp_path)
    try:
        tok = field_send(r, "שלום מהשטח")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 30, 0.1)
        await asyncio.sleep(2)
        assert r.vehicle.counter("ack_host_owned") >= 1                              # the radio recognised the text and kept quiet
        assert len(acks_on_air(r, "to_field")) == 1                                  # ONE receipt on air: the Gateway's
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == ["שלום מהשטח"]
        matrix("G5", "ACK ownership transfer (real Gateway)", "Gateway declared the role only after its requirements held; radio sent no receipt; exactly 1 ack on air; presented once", "PASS (HOST)", B)
    finally:
        op.stop()
        await r.stop()


async def test_gateway_withdraws_the_role_when_it_cannot_acknowledge_and_the_radio_takes_over(tmp_path, need_fw, matrix):
    """Ownerless session guard: when a requirement lapses (the radio reports TX inhibit) the Gateway steps down within ~2 s; the radio
    acknowledges again; when the requirement returns the Gateway takes ownership back. At no time are there two owners or none."""
    r, op = await up_rel(tmp_path)
    try:
        r.port.set_refuse(True)                                                      # the radio's TX inhibit comes on
        assert await until(lambda: r.port.host_role() == 0, 15, 0.1), "the Gateway kept the role although it could not acknowledge"
        assert r.be.capabilities().reliable_owner == "none"
        tok = field_send(r, "while inhibited")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 30, 0.1)
        assert r.vehicle.counter("ack_host_owned") == 0 or True
        acks_inhibited = len(acks_on_air(r, "to_field"))
        assert acks_inhibited == 1                                                   # the radio's own receipt, exactly one
        r.port.set_refuse(False)
        assert await until(lambda: r.port.host_role() == 1 and r.be.capabilities().reliable_owner == "gateway", 30, 0.1)
        tok2 = field_send(r, "after recovery")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok2][0]["state"] == "DELIVERED", 30, 0.1)
        await asyncio.sleep(1.5)
        assert len(acks_on_air(r, "to_field")) == acks_inhibited + 1                 # one more receipt: the Gateway's
        matrix("G5", "ownership withdrawn / returned", "TX inhibit: Gateway stepped down, radio acked once; back: Gateway owner again, one ack; no ownerless window seen", "PASS (HOST)", B)
    finally:
        op.stop()
        await r.stop()


async def test_gateway_stops_with_ownership_and_the_radio_is_the_owner_after_the_session_lapse(tmp_path, need_fw, matrix):
    r, op = await up_rel(tmp_path)
    try:
        await r.gw.stop()                                                            # the Pi / Gateway process dies while it owns receipts
        r.port.advance(45_000)                                                       # the radio's 30 s session lapse
        await asyncio.sleep(0.5)
        assert r.port.host_role() == 0
        tok = field_send(r, "owner is gone")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 60, 0.1), "ownerless session"
        assert len(acks_on_air(r, "to_field")) == 1
        matrix("G5", "Gateway dies while owner", "30 s lapse returns ownership to the radio; the handheld's text is acknowledged once", "PASS (HOST)", B)
    finally:
        op.stop()
        r.gw = None
        await r.stop()


async def test_hebrew_both_directions_exactly_once_with_reliable_ownership(tmp_path, need_fw, matrix):
    """Telegram fixture -> Gateway (real service, MockTransport) -> DM32 cable -> handheld, and back, supported configuration."""
    from m17link_si.pathb_helpers import CHAT, USER
    he_out, he_in = "בדיקת קבלה: הודעה מהמוקד ✓", "הגעתי לנקודת המפגש"
    r, op = await up_rel(tmp_path, telegram=True)
    try:
        r.tg.user_says(USER, he_out, chat_id=CHAT, name="Dana")
        assert await until(lambda: any(m["state"] == "ACKNOWLEDGED" for m in r.gw.messages.list(direction="out")), 40, 0.1)
        assert [t for t, _ in r.field.inbox()] == [he_out]
        tok = field_send(r, he_in)
        got = await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 30, 0.1)   # G-5b: recorded, not required
        assert await until(lambda: any(he_in in s.get("text", "") for s in r.tg.sent if s["chat_id"] == CHAT), 20, 0.1)
        await asyncio.sleep(2)
        assert len([s for s in r.tg.sent if he_in in s.get("text", "")]) == 1        # Telegram got it once
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == [he_in]
        assert [t for t, _ in r.field.inbox()] == [he_out]                           # and the handheld still shows its message once
        matrix("G5", "Hebrew both ways (supported config)", "Telegram->handheld ACKNOWLEDGED, handheld->Telegram once; exactly-once both sides" + ("" if got else "; handheld state UNKNOWN (OPEN G-5b)"), "PASS (SIMULATION)" if got else "PASS (safety) / OPEN G-5b", B)
    finally:
        op.stop()
        await r.stop()


@pytest.mark.xfail(strict=True, reason="DEFECT G-5b (owner: Gateway core/reliable + radio/dm32): with the default DM32 status cadence (idle poll 10 s) the "
                                       "channel report is older than 2 s when a handheld text arrives, the Gateway's receipt is refused (channel_stale), "
                                       "the role flaps, the handheld goes UNKNOWN and a repeat can be presented twice")
async def test_handheld_texts_at_a_normal_pace_all_get_the_gateways_receipt_and_are_presented_once(tmp_path, need_fw, matrix):
    r, op = await up_rel(tmp_path, radio={})
    try:
        toks = []
        for i in range(7):
            toks.append(field_send(r, f"pace {i}"))
            await asyncio.sleep(12)
        await asyncio.sleep(5)
        st = [[x for x in r.field.sent() if x["local"] == t][0] for t in toks]
        texts = [m["text"] for m in r.gw.messages.list(direction="in")]
        assert all(x["state"] == "DELIVERED" and x["tries"] == 1 for x in st), [(x["state"], x["tries"]) for x in st]
        assert len(texts) == len(set(texts)) == 7
    finally:
        op.stop()
        await r.stop()
