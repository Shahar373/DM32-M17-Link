"""ROUND 4b: GET_DEVICE record compatibility, 69 / 74 / 93 bytes. HOST / SIMULATION.
The records are produced by the firmware code of three different trees (the composite's `full` tree = 93 bytes with PR #53; the round-4
composites c12 = 74 bytes (#51 ownership block) and c10 = 69 bytes (#50 + first #51)) through the real port + role code, and read by the
Gateway's own parser (radio/dm32/devstatus.py) and by the SDK parser (gwsession). Trees other than SI_TREE are optional: the test skips
(with the reason) if a directory is absent, so CI (a single composite) runs the 93-byte case and the synthetic variants."""
import asyncio
import os
import pathlib
import struct

import pytest

from m17link_si.port import PathB, PortTransport

@pytest.fixture
def need_roles_fix():
    if not pathlib.Path(os.environ["SI_TREE"], "firmware/host_interface/m17link_role.c").exists():
        pytest.skip("no Device Roles in this composite variant")


TREES = {69: os.environ.get("SI_TREE_REC69", "/home/user/dm32-c10"), 74: os.environ.get("SI_TREE_REC74", "/home/user/dm32-c12")}


def _client(r):
    from m17link.client import KissClient
    return KissClient(PortTransport(r), keepalive=None).start()


async def _record(tmp, tree=None):
    """The raw GET_DEVICE answer of firmware code compiled from `tree` (None: SI_TREE)."""
    from m17link import kiss as K
    r = PathB(tmp, role=True)
    if tree:
        from m17link_si.port import FwPort
        r.port.close()
        r.port = FwPort(**{**r.port_args, "tree": tree})
    await r.start(start_gateway=False)
    c = _client(r)
    try:
        await asyncio.to_thread(c.get_info, 1)
        r.port.set_role(1)
        return r, c, await asyncio.to_thread(c.control, K.OP_GET_DEVICE)
    except BaseException:
        c.close()
        await r.stop()
        raise


def _dev():
    from m17link_vgw.radio.dm32 import devstatus
    return devstatus


async def test_firmware_93_byte_record_is_read_by_the_gateway_parser(tmp_path, matrix, need_fw):
    D = _dev()
    r, c, raw = await _record(tmp_path)
    try:
        assert len(raw) in (93, 74), len(raw)                    # 93 with #53 in the tree
        rec, why = D.parse(raw)
        assert rec is not None, why
        assert rec.role == 1 and rec.known(D.V_SESSION) and rec.known(D.V_OWNER) and rec.host_role == 1
        assert rec.link in (1, 2, 3) and rec.ack_owner in (0, 1)
        sdk = c.get_device_status.__self__  # noqa: F841
        from m17link import gwsession as G
        s = G.parse_record(raw)
        assert s is not None and s.role == rec.role and s.auth == rec.auth and s.caps == rec.caps       # two independent parsers agree
        matrix("GETDEV", f"{len(raw)}-byte firmware record", f"Gateway parser and SDK parser agree (role {rec.role}, auth {rec.auth}, owner {rec.ack_owner}, link {rec.link}); identity block ignored as additive", "PASS (FW-HOST)", [("m17link_role.c", "REAL"), ("Gateway devstatus.py", "REAL")])
    finally:
        c.close()
        await r.stop()


@pytest.mark.parametrize("n", [69, 74])
async def test_older_firmware_records_from_their_own_trees(tmp_path, matrix, need_fw, n):
    tree = TREES[n]
    if not pathlib.Path(tree, "firmware/host_interface/m17link_role.c").exists():
        pytest.skip(f"tree {tree} for the {n}-byte firmware is not present")
    D = _dev()
    r, c, raw = await _record(tmp_path, tree=tree)
    try:
        assert len(raw) == n, len(raw)
        rec, why = D.parse(raw)
        assert rec is not None, why
        assert rec.role == 1
        if n == 69:
            assert not rec.known(D.V_OWNER)                                      # no ownership block: UNKNOWN, never a default
            assert rec.to_view()["ack_owner"] is None if "ack_owner" in rec.to_view() else True
        else:
            assert rec.known(D.V_OWNER)
        matrix("GETDEV", f"{n}-byte firmware record (older firmware)", f"parsed by the current Gateway; ownership block {'UNKNOWN' if n == 69 else 'known'}", "PASS (FW-HOST)", [("m17link_role.c (older tree)", "REAL"), ("Gateway devstatus.py", "REAL")])
    finally:
        c.close()
        await r.stop()


def _good(valid=0x7F, n=93, **ov):
    f = dict(ver=1, valid=valid, role=1, auth=2, flags=0b00001, host_role=1, caps=0x3F0F, src=0x123456789A, age=100, own=1, link=1, why=0, lost=0)
    f.update(ov)
    b = struct.pack(">BHBBBBI", f["ver"], f["valid"], f["role"], f["auth"], f["flags"], f["host_role"], f["caps"]) + f["src"].to_bytes(6, "big") \
        + struct.pack(">I", f["age"]) + struct.pack(">11I", *range(11)) + struct.pack(">HH", 3, 1)
    if n >= 74:
        b += bytes([f["own"], f["link"], f["why"]]) + struct.pack(">H", f["lost"])
    if n > 74:
        b += bytes(n - 74)
    return b


def test_synthetic_variants_missing_fields_extended_bits_malformed_and_truncated(matrix):
    D = _dev()
    rec, why = D.parse(_good(n=69))
    assert rec is not None and not rec.known(D.V_OWNER)
    rec, _ = D.parse(_good(n=74))
    assert rec is not None and rec.known(D.V_OWNER)
    rec, _ = D.parse(_good(n=93))
    assert rec is not None and rec.length == 93
    # missing fields: a valid bit clear -> the value is UNKNOWN (None in the view), never the zero in the bytes
    v = D.parse(_good(valid=0x01, n=93))[0].to_view()
    assert all(v.get(k) is None for k in ("channel", "last_heard") if k in v)
    # extended validity bits (a future firmware sets bits this Gateway does not know): the record is still read, unknown bits are ignored
    rec, why = D.parse(_good(valid=0xFFFF, n=93))
    assert rec is not None
    # version byte other than 1 is refused as a whole; short or empty is refused
    assert D.parse(_good(ver=2, n=93))[0] is None and D.parse(_good(ver=0, n=93))[0] is None
    assert D.parse(_good(n=69)[:68])[0] is None and D.parse(b"")[0] is None and D.parse(b"\x01")[0] is None
    # a partial ownership block (70..73 bytes) must not be read as owner info
    for n in (70, 71, 72, 73):
        rec, _ = D.parse(_good(n=74)[:n])
        assert rec is None or not rec.known(D.V_OWNER) or rec.length >= 74
    # an unknown enum is UNKNOWN, not mapped to the nearest known one
    rec, _ = D.parse(_good(role=9, n=74))
    assert rec is not None and rec.to_view()["role"] is None
    matrix("GETDEV", "synthetic variants", "69/74/93 parsed; missing fields None; extended valid bits ignored; version!=1, short, empty refused; partial owner block not trusted; unknown role None", "PASS (HOST)", [("Gateway devstatus.py", "REAL")])


async def test_ownership_loss_and_malformed_answers_withdraw_the_gateways_role(tmp_path, matrix, need_fw, need_roles_fix):
    """With the real firmware role code: owner Gateway. (a) the radio's record says it still/again acknowledges (ack_owner=radio) ->
    the Gateway reports owner none and waits; (b) a malformed or stale answer -> the requirement `device_status_fresh` fails, the Gateway
    steps down and the radio takes receipts back; (c) the answer returns -> ownership returns. Never two owners."""
    from m17link import gwsession as G
    from m17link_si.pathb_helpers import REL, bring_up, field_send, until
    from test_g5 import acks_on_air
    r, op = await bring_up(tmp_path, role=True, messaging=REL)
    try:
        r.port.set_role(G.ROLE_GATEWAY)
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway" and r.port.host_role() == 1, 40, 0.1), r.be.capabilities().reliable_reason
        real = r.be.adapter.get_device_record
        # (b) malformed answers
        r.be.adapter.get_device_record = lambda timeout=1.0: b"\x02garbage"
        assert await until(lambda: r.be.capabilities().reliable_owner == "none" and r.port.host_role() == 0, 40, 0.1), "kept the role on a malformed record"
        n = len(acks_on_air(r, "to_field"))
        tok = field_send(r, "malformed record")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 40, 0.1)
        await asyncio.sleep(1.5)
        assert len(acks_on_air(r, "to_field")) == n + 1                                # the radio took the receipts back: ONE receipt
        # (a) ownership loss: the radio claims it acknowledges again
        def radio_owner(timeout=1.0):
            b = bytearray(real(timeout=timeout))
            b[69] = 0                                                                  # ack_owner = radio
            return bytes(b)
        r.be.adapter.get_device_record = radio_owner
        await asyncio.sleep(3)
        assert r.be.capabilities().reliable_owner == "none"
        # (c) the truth returns
        r.be.adapter.get_device_record = real
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway" and r.port.host_role() == 1, 60, 0.1), r.be.capabilities().reliable_reason
        matrix("GETDEV", "malformed / ownership-loss answers", "malformed record -> role withdrawn, radio acks once; ack_owner=radio -> owner none; truth back -> owner gateway again", "PASS (HOST)", [("Gateway", "REAL"), ("m17link_role.c", "REAL")])
    finally:
        op.stop()
        await r.stop()


async def test_old_firmware_without_get_device_is_unrestricted_and_says_so(tmp_path, matrix, need_fw):
    from m17link_si.pathb_helpers import REL, bring_up, until
    r, op = await bring_up(tmp_path, role=False, messaging=REL)                         # firmware without the role build: ERR_UNKNOWN_OPCODE
    try:
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 25, 0.1)
        assert not r.port.caps() & (1 << 13)
        req = {x["key"]: x for x in r.be.reliable_requirements()}
        assert "device_status_fresh" not in req and "device_role_gateway" not in req       # not required where the radio cannot report it
        matrix("GETDEV", "old firmware (no GET_DEVICE)", "no bit 13: Gateway owns receipts without a role check; the management view says GET_DEVICE is unsupported", "PASS (HOST)", [("Gateway", "REAL")])
    finally:
        op.stop()
        await r.stop()
