# SPDX-License-Identifier: MIT
"""Quick reply sync, QR_GET / QR_SET (Phase 9.5): the SDK's record codec against the C firmware's and tools/, the
simulator's exchange, and KissClient.quick_replies_set's validate -> set -> read back. PROTOCOL SIMULATION for the
radio side; the firmware's own exchange is tested in tests/unit (test_m17l_apps.c test_qsync, test_tnc.c)."""
import importlib.util
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
from m17link import kiss as K, peer_sim as S, quick_replies as QR  # noqa: E402
from m17link.client import ControlError, KissClient  # noqa: E402

HE = ["התקבל", "בדרך", "OK 73"]


def _tools():
    spec = importlib.util.spec_from_file_location("tools_quick_replies", ROOT / "tools/quick_replies.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_protocol_ids_match_the_firmware_header():
    h = (ROOT / "host/kiss/include/m17link/kiss.h").read_text()
    assert f"M17L_OP_QR_GET = 0x{K.OP_QR_GET:02X}" in h and f"M17L_OP_QR_SET = 0x{K.OP_QR_SET:02X}" in h
    assert "M17L_CAP_QUICK_REPLIES (1u << 9)" in h and K.CAP_QUICK_REPLIES == 1 << 9
    q = (ROOT / "firmware/apps/m17l_qsync.h").read_text()
    assert f"#define M17L_QSYNC_VERSION {QR.QSYNC_VERSION}u" in q and f"#define M17L_QSYNC_HDR {QR.QSYNC_HDR}u" in q
    assert "#define M17L_QSYNC_F_PERSISTENT 0x01u" in q and "#define M17L_QSYNC_F_PENDING 0x02u" in q
    names = (ROOT / "firmware/apps/m17l_quick.h").read_text()
    for n in ("FORMAT", "CRC", "VERSION", "COUNT", "LONG", "TEXT", "ID", "DUP_ID"):
        assert f"M17L_QUICK_E_{n}" in names
    assert QR.STATUS_NAMES == ("ok", "format", "crc", "version", "count", "long", "text", "id", "dup_id")


def test_record_is_byte_identical_to_tools_and_firmware_vector():
    doc = QR.build(HE, QR.PROPOSED, ids=[5, 3, 99])
    rec = QR.to_record(doc, QR.PROPOSED)
    t = _tools()
    assert rec == t.encode(t.check_doc(doc, 12, 48), 48)
    # the bytes test_m17l_apps.c test_quick checks the C encoder against
    py = bytes([0x51, 0x52, 0x01, 0x03, 0x30, 0x00, 0x05, 0x0a, 0xd7, 0x94, 0xd7, 0xaa, 0xd7, 0xa7, 0xd7, 0x91, 0xd7,
                0x9c, 0x03, 0x08, 0xd7, 0x91, 0xd7, 0x93, 0xd7, 0xa8, 0xd7, 0x9a, 0x63, 0x05, 0x4f, 0x4b, 0x20, 0x37,
                0x33, 0xc6, 0x03])
    assert rec == py
    back = QR.from_record(rec)
    assert QR.same_list(doc, back) and "radio" not in back


@pytest.mark.parametrize("mutate,code", [
    (lambda r: r[:-1] + bytes([r[-1] ^ 1]), "crc"),
    (lambda r: b"XR" + r[2:], "format"),
])
def test_check_record_mirrors_the_firmware(mutate, code):
    rec = QR.to_record(QR.build(["OK"]))
    assert QR.check_record(rec, 8, 24) == 0
    assert QR.STATUS_NAMES[QR.check_record(mutate(rec), 8, 24)] == code


def test_check_record_limits_and_text_rules():
    def raw(items, max_bytes=48):
        body = bytearray(b"QR" + bytes([1, len(items), max_bytes, 0]))
        for rid, t in items:
            body += bytes([rid, len(t)]) + t
        return bytes(body) + QR.crc16(bytes(body)).to_bytes(2, "big")
    assert QR.check_record(raw([(1, "א".encode() * 12)]), 8, 24) == 0          # 24 bytes fits
    assert QR.STATUS_NAMES[QR.check_record(raw([(1, "א".encode() * 12 + b"b")]), 8, 24)] == "long"
    assert QR.STATUS_NAMES[QR.check_record(raw([(i + 1, b"x") for i in range(9)]), 8, 24)] == "count"
    assert QR.STATUS_NAMES[QR.check_record(raw([(0, b"x")]), 8, 24)] == "id"
    assert QR.STATUS_NAMES[QR.check_record(raw([(100, b"x")]), 8, 24)] == "id"
    assert QR.STATUS_NAMES[QR.check_record(raw([(4, b"x"), (4, b"y")]), 8, 24)] == "dup_id"
    for bad in (b"a\x07", "a‏b".encode(), b"\xc3", b"\xc2\x85", b""):
        assert QR.STATUS_NAMES[QR.check_record(raw([(1, bad)]), 8, 24)] == "text"
    assert QR.STATUS_NAMES[QR.check_record(raw([(1, b"x")])[:-2] + b"\x00" + b"zz", 8, 24)] in ("crc", "format")


def test_parse_qr_get():
    st = QR.parse_qr_get(bytes([1, QR.F_PENDING, 7, 0xFF]))
    assert st.pending and not st.persistent and st.set_seq == 7 and st.set_status_name == "none" and st.document is None
    with pytest.raises(QR.RecordError):
        QR.parse_qr_get(bytes([2, 0, 0, 0]))
    with pytest.raises(QR.RecordError):
        QR.parse_qr_get(b"\x01\x00")


class Rig:
    def __init__(self, **kw):
        self.medium, self.radio, _ = S.pair("N0AAA", "N0BBB", **kw)
        self.cl = KissClient(S.PeerTransport(self.radio), reconnect_attempts=1, reconnect_backoff=0.01).start()

    def close(self):
        self.cl.close()


@pytest.fixture
def rig():
    r = Rig(quick_replies=True)
    yield r
    r.close()


def test_legacy_firmware_answers_unknown_opcode():
    r = Rig()
    try:
        assert not r.cl.get_info().capabilities & K.CAP_QUICK_REPLIES
        with pytest.raises(ControlError) as e:
            r.cl.quick_replies_get()
        assert e.value.code == K.ERR_UNKNOWN_OPCODE
    finally:
        r.close()


def test_capability_and_defaults(rig):
    assert rig.cl.get_info().capabilities & K.CAP_QUICK_REPLIES
    st = rig.cl.quick_replies_get()
    doc = st.document
    assert not st.persistent and not st.pending and st.set_status_name == "none"
    assert [r["text"] for r in doc["replies"]][:2] == ["QSL", "On my way"]
    assert QR.radio_limits(doc).max_bytes == 24 and QR.radio_limits(doc).max_replies == 8


def test_set_applies_and_reads_back(rig):
    doc = QR.build(["התקבל", "בדרך"], ids=[7, 2])
    res = rig.cl.quick_replies_set(doc)
    assert res["seq"] == 1 and res["persistent"] is False and QR.same_list(doc, res["readback"])
    assert rig.radio.quick == [(7, "התקבל".encode()), (2, "בדרך".encode())]
    # volatile: a power cycle brings the defaults back
    rig.radio.restart()
    assert [r["id"] for r in rig.cl.quick_replies_get().document["replies"]] == list(range(1, 9))


def test_too_long_for_this_radio_is_refused_before_sending(rig):
    doc = QR.build(["אצור קשר בהמשך"])                 # 26 bytes: fits a 48-byte radio, not this 24-byte one
    with pytest.raises(QR.RecordError):
        rig.cl.quick_replies_set(doc)
    assert rig.radio.qr_seq == 0                       # nothing sent
    # forced past the host check, the radio refuses it whole by its own rules, and keeps its list
    rec = QR.to_record(QR.build(["אצור קשר בהמשך"], QR.PROPOSED), QR.PROPOSED)
    ans = rig.cl.control(K.OP_QR_SET, rec)
    assert QR.STATUS_NAMES[ans[0]] == "long" and ans[1] == 0
    assert rig.radio.quick[0] == (1, b"QSL")


def test_long_store_radio_takes_12_by_48():
    r = Rig(quick_replies=True, quick_slots=12, quick_max_bytes=48)
    try:
        texts = ["א" * 24] + [f"תשובה {i}" for i in range(11)]       # 48 bytes: the long store's limit
        res = r.cl.quick_replies_set(QR.build(texts, QR.PROPOSED))
        assert QR.radio_limits(res["readback"]) == QR.Limits(48, 12, "reported by the radio (QR_GET)")
        assert len(res["readback"]["replies"]) == 12
    finally:
        r.close()


def test_second_set_while_pending_is_busy(rig):
    rig.radio.cfg.quick_apply_s = 5.0
    rec = QR.to_record(QR.build(["a"]))
    assert rig.cl.control(K.OP_QR_SET, rec) == bytes([0, 1])
    st = rig.cl.quick_replies_get()
    assert st.pending and st.document is None and st.set_seq == 1
    with pytest.raises(ControlError) as e:
        rig.cl.control(K.OP_QR_SET, rec)
    assert e.value.code == K.ERR_BUSY
    with pytest.raises(ControlError):                  # the client's own set is refused busy, never queued
        rig.cl.quick_replies_set(QR.build(["b"]), limits=QR.FIRMWARE, timeout=0.3)


def test_set_not_applied_in_time_is_reported(rig):
    rig.radio.cfg.quick_apply_s = 5.0
    with pytest.raises(RuntimeError, match="did not apply"):
        rig.cl.quick_replies_set(QR.build(["b"]), limits=QR.FIRMWARE, timeout=0.3)


def test_empty_list_is_allowed(rig):
    res = rig.cl.quick_replies_set(QR.build([]))
    assert res["readback"]["replies"] == [] and rig.radio.quick == []
