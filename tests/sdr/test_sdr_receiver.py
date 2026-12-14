# SPDX-License-Identifier: MIT
"""Phase 12 Milestone A: the receive-only SDR receiver, end to end on SYNTHETIC IQ made by the real M17 encoder.

Every test here is SYNTHETIC: it proves the software chain (encoder -> FM IQ -> receiver -> message -> Telegram
mock), not the RF path, an SDRplay receiver (RSP1A, RSP1B) or SDRconnect itself."""
from __future__ import annotations

import ctypes as C
import json
import pathlib
import sys
import time

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sdr"))

from m17link_sdr import bridge, config as CFG, decoder, sources, synth, telegram, wsclient  # noqa: E402
from m17link_sdr.fake_sdrconnect import FakeSdrConnect  # noqa: E402
from m17link_sdr.runner import ReceiverRun  # noqa: E402
from m17link import core  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0


def decode(z, rate=RATE, off=OFF, block=None, seed=0):
    out = []
    d = decoder.Decoder(rate, off, label="SYNTHETIC", on_message=out.append)
    if block is None:
        d.feed(z)
    else:
        rng = np.random.default_rng(seed)
        i = 0
        while i < len(z):
            k = int(rng.integers(*block)) if isinstance(block, tuple) else block
            d.feed(z[i:i + k])
            i += k
    d.flush()
    return out, d


# ---- payload recovery ---------------------------------------------------------------------------------------------
def test_ten_field_messages_byte_for_byte():
    items = [{"kind": "sms", "text": t, "src": "4Z5ABC", "dst": "@ALL", "can": 0} for t in synth.FIELD_MESSAGES]
    out, d = decode(synth.scene(items, RATE, OFF))
    assert [m.text.encode("utf-8") for m in out] == [t.encode("utf-8") for t in synth.FIELD_MESSAGES]
    for m in out:
        assert (m.src, m.dst, m.can, m.kind, m.label, m.crc) == ("4Z5ABC", "@ALL", 0, "sms", "SYNTHETIC", "valid")
        assert bytes.fromhex(m.payload_hex) == b"\x05" + m.text.encode() + b"\x00"
    assert d.stages.c["crc_fail"] == 0 and d.stages.c["message_rejected"] == 0


def test_source_destination_and_can_recovered():
    items = [{"kind": "sms", "text": "to one", "src": "4X1AB", "dst": "4Z5ABC", "can": 5},
             {"kind": "vd_packet", "text": "שלום VD", "src": "4X1AB", "dst": "4Z5ABC", "can": 9, "msg_id": 300}]
    out, _ = decode(synth.scene(items, RATE, OFF))
    assert [(m.src, m.dst, m.can, m.kind) for m in out] == [("4X1AB", "4Z5ABC", 5, "sms"),
                                                           ("4X1AB", "4Z5ABC", 9, "vd_packet")]
    assert out[1].vd_id == 300 and out[1].vd_ack_requested


def test_vd_packet_matches_firmware_vector():
    """The VD bytes equal the firmware's own test vector (tests/vectors/m17l_vd_vectors.json)."""
    vec = {v["name"]: v for v in json.loads((ROOT / "tests/vectors/m17l_vd_vectors.json").read_text())["vectors"]}
    v = vec["text_utf8_dst_ackreq"]
    raw = bytes.fromhex(v["encoded"])
    bb = core.synth_packet_baseband(synth.lsf("4X1AB", "4Z5ABC"), b"\x00" + raw)
    out, _ = decode(synth.to_iq(np.frombuffer(bb, np.float32), RATE, OFF) * np.float32(0.3))
    assert len(out) == 1 and out[0].text == bytes.fromhex(v["body"]).decode() and out[0].vd_id == v["id"]


def test_vd_in_1600_stream_slots_once():
    items = [{"kind": "vd_stream", "text": "בדיקה ב-1600", "src": "4Z5ABC", "msg_id": 77}]
    out, d = decode(synth.scene(items, RATE, OFF))
    assert [m.text for m in out] == ["בדיקה ב-1600"] and out[0].kind == "vd_stream"
    assert d.stages.c["duplicates"] == 1          # the firmware sends it twice; one message


# ---- integrity --------------------------------------------------------------------------------------------------
def _spliced_bad_crc() -> np.ndarray:
    """Two 40-byte SMS packets that differ in one byte; frame 0 of B inside A: valid FEC, wrong packet CRC."""
    lsf = synth.lsf("4Z5ABC")
    a = synth.sms_payload("A" * 38)
    b = synth.sms_payload("B" + "A" * 37)
    n = ((len(a) + 2 + 24) // 25 + 3) * 192
    sa, sb = (C.c_int8 * n)(), (C.c_int8 * n)()
    ka = core.lib.m17_tx_packet_symbols(core.buf(lsf), core.buf(a), len(a), sa, n)
    core.lib.m17_tx_packet_symbols(core.buf(lsf), core.buf(b), len(b), sb, n)
    s = list(sa[:ka])
    s[384:576] = list(sb[384:576])               # preamble 0..191, LSF 192..383, packet frame 0 384..575
    syms = (C.c_int8 * ka)(*s)
    m = (ka + 8) * 10
    bb = (C.c_float * m)()
    core.lib.m17_modulate_baseband(syms, ka, 10, bb, m)
    z = synth.to_iq(np.frombuffer(bb, np.float32), RATE, OFF) * np.float32(0.3)
    pad = np.zeros(int(0.3 * RATE), np.complex64)
    return np.concatenate([pad, z, pad])


def test_invalid_packet_crc_never_becomes_a_message():
    out, d = decode(_spliced_bad_crc())
    assert out == []
    assert d.stages.c["lsf_valid"] == 1 and d.stages.c["crc_fail"] == 1 and d.stages.c["crc_valid"] == 0


def test_truncated_transmission_is_not_a_message():
    z = synth.scene([{"kind": "sms", "text": "a long enough message to need several frames " * 2}], RATE, OFF,
                    gap_s=0.3)
    cut = int(len(z) * 0.55)
    out, d = decode(z[:cut])
    assert out == [] and d.stages.c["crc_valid"] == 0


def test_noise_only_and_weak_signal_give_no_false_message():
    rng = np.random.default_rng(5)
    noise = (rng.normal(0, 0.05, 2_000_000) + 1j * rng.normal(0, 0.05, 2_000_000)).astype(np.complex64)
    out, d = decode(noise)
    assert out == []
    items = [{"kind": "sms", "text": t} for t in synth.FIELD_MESSAGES]
    for amp in (0.003, 0.006, 0.01, 0.02):          # from far below to around the sensitivity edge
        z = synth.scene(items, RATE, OFF, amplitude=amp, noise=0.01, seed=int(amp * 1000))
        out, _ = decode(z)
        assert all(m.text in synth.FIELD_MESSAGES for m in out)   # whatever decodes is right, nothing invented


def test_encrypted_lsf_is_rejected():
    lsf = core.lsf_bytes(synth.addr("@ALL"), synth.addr("4Z5ABC"), 0x08)      # encryption type bits set
    bb = core.synth_packet_baseband(lsf, synth.sms_payload("secret"))
    out, d = decode(synth.to_iq(np.frombuffer(bb, np.float32), RATE, OFF) * np.float32(0.3))
    assert out == [] and d.stages.c["lsf_valid"] == 1 and d.stages.c["message_decoded"] == 0
    # and if the core ever hands up packet data under such an LSF, the parser still refuses it
    d2 = decoder.Decoder(RATE, OFF, label="SYNTHETIC")
    d2._tx = decoder.lsf_fields(lsf)
    d2._tx["sample"] = 0
    d2._packet(synth.sms_payload("secret"), 100)
    assert d2.stages.c["message_decoded"] == 0 and any("encrypted" in k for k in d2.stages.reject_reasons)


def test_unsupported_and_malformed_packets():
    items = [{"kind": "raw", "text": "\x11binary"},                 # APL-style data: not text
             {"kind": "raw", "text": "\x05no terminator"},           # SMS without NUL
             {"kind": "raw", "text": "\x05two\x00nuls\x00"}]         # SMS with an inner NUL
    out, d = decode(synth.scene(items, RATE, OFF))
    assert out == [] and d.stages.c["unsupported"] == 1 and d.stages.c["message_rejected"] == 3
    bad_utf8 = core.synth_packet_baseband(synth.lsf("4Z5ABC"), b"\x05\xd7\x00")
    out, d = decode(synth.to_iq(np.frombuffer(bad_utf8, np.float32), RATE, OFF) * np.float32(0.3))
    assert out == [] and "SMS text is not valid UTF-8" in d.stages.reject_reasons


# ---- robustness -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("block", [1, 7, 1000, 4096, (1, 200_000), 1_000_000])
def test_any_block_size(block):
    items = [{"kind": "sms", "text": t} for t in synth.FIELD_MESSAGES[:4]]
    z = synth.scene(items, RATE, OFF)
    if block == 1:                                # 1-sample blocks: just the first message, to keep it quick
        out, _ = decode(synth.scene(items[:1], RATE, OFF, gap_s=0.2), block=1)
        assert [m.text for m in out] == synth.FIELD_MESSAGES[:1]
        return
    out, _ = decode(z, block=block, seed=3)
    assert [m.text for m in out] == synth.FIELD_MESSAGES[:4]


@pytest.mark.parametrize("rate", [62_500, 125_000, 250_000, 500_000, 1_000_000, 2_000_000])
def test_sdrconnect_rates(rate):
    off = min(50_000.0, rate / 2 - 15_000)
    items = [{"kind": "sms", "text": "בדיקת קשר"}, {"kind": "sms", "text": "TEST 002"}]
    out, _ = decode(synth.scene(items, rate, off, gap_s=0.2), rate=rate, off=off, block=(1000, 100_000))
    assert [m.text for m in out] == ["בדיקת קשר", "TEST 002"]


@pytest.mark.parametrize("cfo", [-3000.0, -1500.0, 1500.0, 3000.0])
def test_frequency_offsets(cfo):
    items = [{"kind": "sms", "text": "TEST 001"}, {"kind": "sms", "text": "אני מחוץ לבית"}]
    out, _ = decode(synth.scene(items, RATE, OFF, cfo_hz=cfo))
    assert [m.text for m in out] == ["TEST 001", "אני מחוץ לבית"]


def test_int16_quantisation_and_clipping():
    items = [{"kind": "sms", "text": "TEST 008 בדיקה בעברית"}]
    z = synth.scene(items, RATE, OFF, amplitude=2.5)                 # far over full scale: hard clipped
    out, _ = decode(synth.from_int16(synth.to_int16(z)))
    assert [m.text for m in out] == ["TEST 008 בדיקה בעברית"]
    z = synth.scene(items, RATE, OFF, amplitude=0.0004, noise=0.00003)   # a few LSBs
    out, _ = decode(synth.from_int16(synth.to_int16(z)))
    assert [m.text for m in out] == ["TEST 008 בדיקה בעברית"]


def test_same_text_twice_is_two_transmissions_but_one_event_is_one_message():
    items = [{"kind": "sms", "text": "TEST 001"}, {"kind": "sms", "text": "TEST 001"}]
    out, d = decode(synth.scene(items, RATE, OFF, gap_s=0.3))
    assert [m.text for m in out] == ["TEST 001", "TEST 001"] and d.stages.c["duplicates"] == 0
    # the same packet event reported twice (sample within the window) is one message
    d2 = decoder.Decoder(RATE, OFF, label="SYNTHETIC")
    got = []
    d2.on_message = got.append
    d2._tx = decoder.lsf_fields(synth.lsf("4Z5ABC"))
    d2._tx["sample"] = 1000
    body = synth.sms_payload("x")
    d2._packet(body, 5000)
    d2._packet(body, 5100)
    d2._packet(body, 5000 + 48000)
    assert len(got) == 2 and d2.stages.c["duplicates"] == 1


def test_discontinuity_drops_the_partial_message_only():
    items = [{"kind": "sms", "text": "first message here, long enough for three frames " * 2},
             {"kind": "sms", "text": "second"}]
    z = synth.scene(items, RATE, OFF, gap_s=0.5)
    tx = len(synth.scene(items[:1], RATE, OFF, gap_s=0.0, noise=0))      # the first transmission's length
    out = []
    d = decoder.Decoder(RATE, OFF, label="SYNTHETIC", on_message=out.append)
    # the first transmission starts at 0.5 s; cut 40 ms out of its middle and report the gap
    a = int(0.5 * RATE) + tx // 2
    b = a + int(0.04 * RATE)
    d.feed(z[:a])
    d.discontinuity("test gap")
    d.feed(z[b:])
    d.flush()
    assert [m.text for m in out] == ["second"] and d.stages.c["discontinuities"] == 1


def test_level_is_dbfs_of_the_transmission():
    out, _ = decode(synth.scene([{"kind": "sms", "text": "x"}], RATE, OFF, amplitude=0.1, gap_s=1.0))
    assert out and abs(out[0].level_dbfs - (-20.0)) < 0.6 and out[0].above_floor_db > 20


def test_decoder_refuses_channel_outside_band():
    with pytest.raises(ValueError):
        decoder.Decoder(250_000, 130_000)


# ---- WebSocket client and the SDRconnect source -----------------------------------------------------------------
def test_sdrconnect_source_through_stand_in_server():
    ch = 433_475_000.0
    items = [{"kind": "sms", "text": t} for t in synth.FIELD_MESSAGES[:3]]
    srv = FakeSdrConnect(items, channel_hz=ch, realtime=False)
    try:
        src = sources.SdrConnectSource("127.0.0.1", srv.port, rate=250_000, centre_hz=ch - 50_000)
        src.open()
        assert (src.rate, src.centre_hz) == (250_000.0, ch - 50_000)
        out, d = [], decoder.Decoder(src.rate, ch - src.centre_hz, on_message=lambda m: out.append(m))
        while (b := src.read(1.0)) is not None:
            d.feed(b.z, b.wall)
        d.flush()
        src.close()
    finally:
        srv.close()
    assert [m.text for m in out] == synth.FIELD_MESSAGES[:3]
    sent = [(m["event_type"], m["property"]) for m in srv.log]
    assert ("set_property", "device_sample_rate") in sent and ("iq_stream_enable", "") in sent
    assert all(m["event_type"] not in ("start_recording", "apply_device_profile") for m in srv.log)


def test_sdrconnect_refused_rate_and_busy_and_missing():
    srv = FakeSdrConnect([], realtime=False)
    try:
        with pytest.raises(sources.SourceError) as e:
            sources.SdrConnectSource("127.0.0.1", srv.port, rate=300_000, centre_hz=433e6).open()
        assert e.value.status == "CONFIG"
    finally:
        srv.close()
    srv = FakeSdrConnect([], realtime=False, can_control=False)
    try:
        with pytest.raises(sources.SourceError) as e:
            sources.SdrConnectSource("127.0.0.1", srv.port, rate=250_000, centre_hz=433e6).open()
        assert e.value.status == sources.DEVICE_BUSY
    finally:
        srv.close()
    srv = FakeSdrConnect([], realtime=False, devices="")
    try:
        with pytest.raises(sources.SourceError) as e:
            s = sources.SdrConnectSource("127.0.0.1", srv.port, rate=250_000, centre_hz=433e6)
            s.props["active_device"] = ""
            s.open()
        assert e.value.status == sources.NO_DEVICE
    finally:
        srv.close()
    with pytest.raises(sources.SourceError) as e:
        sources.SdrConnectSource("127.0.0.1", 1, rate=250_000).open()
    assert e.value.status == sources.NO_DEVICE


def test_server_side_drop_and_retune_are_detected():
    ch = 433_475_000.0
    # before at 0.4 s, then 3 s of silence: 0.8 s of it is dropped at 1.5 s, a 10 kHz retune happens at 3.0 s
    items = [{"kind": "sms", "text": "before"}, {"kind": "silence", "seconds": 3.0},
             {"kind": "sms", "text": "after the gap and retune"}]
    srv = FakeSdrConnect(items, channel_hz=ch, realtime=True, drop_after_s=1.5, retune_after_s=3.0)
    try:
        cfg = CFG.Config()
        cfg.receiver.channel_hz, cfg.receiver.lo_offset_hz = ch, 50_000
        src = sources.SdrConnectSource("127.0.0.1", srv.port, rate=250_000, centre_hz=ch - 50_000)
        src.label = "SYNTHETIC"
        run = ReceiverRun(cfg, src, None, log_root=pathlib.Path(__import__("tempfile").mkdtemp()))
        run.open()
        t0 = time.time()
        while time.time() - t0 < 15 and len(run.messages) < 2:
            run.step(0.5)
        summary = run.close()
        s = summary["status"]
    finally:
        srv.close()
    ev = [json.loads(ln)["event"] for ln in (pathlib.Path(summary["log_dir"]) / "events.jsonl").read_text(
        "utf-8").splitlines()]
    # a slow client can get the gap and the retune in one block: then one rebuild covers both (logged as both)
    assert s["gaps"] >= 1 and s["stages"]["discontinuities"] >= 1 and s["stages"]["decoder_rebuilds"] >= 1
    assert "RETUNED" in ev and "DISCONTINUITY" in ev
    assert [m.text for m in run.messages] == ["before", "after the gap and retune"]


def test_wsclient_fragmented_messages_and_ping():
    import socket
    import threading
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        c, _ = srv.accept()
        req = b""
        while b"\r\n\r\n" not in req:
            req += c.recv(4096)
        import base64
        import hashlib
        key = [ln.split(":", 1)[1].strip() for ln in req.decode().split("\r\n") if ln.lower().startswith(
            "sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1((key + wsclient.GUID).encode()).digest()).decode()
        c.sendall(f"HTTP/1.1 101 OK\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}"
                  "\r\n\r\n".encode())
        c.sendall(bytes([0x02, 3]) + b"abc" + bytes([0x89, 1]) + b"p")      # binary, not FIN; then a ping
        time.sleep(0.3)                                                   # the client times out mid-message
        c.sendall(bytes([0x80, 3]) + b"def")                              # continuation, FIN
        c.sendall(bytes([0x81, 126]) + (70000 % 65536).to_bytes(2, "big")[:0] + (300).to_bytes(2, "big")
                  + b"x" * 300)
        c.settimeout(1.0)
        try:                                                              # read the client's pong, then close
            c.recv(4096)
        except OSError:
            pass
        c.close()

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    ws = wsclient.WebSocket("127.0.0.1", port, timeout=0.1)
    got = None
    for _ in range(20):
        try:
            got = ws.recv()
            break
        except (TimeoutError, OSError) as e:
            if "timed out" not in str(e) and not isinstance(e, TimeoutError):
                raise
    assert got == ("binary", b"abcdef")
    ws.settimeout(2)
    assert ws.recv() == ("text", b"x" * 300)
    with pytest.raises(wsclient.WsClosed):
        ws.recv()
    srv.close()


# ---- the Telegram bridge ----------------------------------------------------------------------------------------
def _cfg(**tg):
    c = CFG.Config()
    c.filters.allowed_sources = ["4Z5ABC"]
    c.telegram.enabled, c.telegram.chat_id, c.telegram.token_file = True, 12345, "x"
    for k, v in tg.items():
        setattr(c.telegram, k, v)
    return c


def _msg(text="TEST 001", src="4Z5ABC", dst="@ALL", can=0, label="LIVE"):
    return decoder.Message(id=text[:8], kind="sms", src=src, dst=dst, can=can, text=text, payload_hex="",
                           label=label, t_wall=time.time(), block_wall=time.time(), sample=0, level_dbfs=-42.0,
                           above_floor_db=30.0, frequency_hz=433_475_000.0)


def test_policy_allow_list_destination_and_can():
    c = _cfg()
    c.filters.allowed_destinations = ["@ALL"]
    c.filters.allowed_can = [0]
    b = bridge.Bridge(c, telegram.MockBotApi(), start=False)
    assert b.check(_msg()) is None
    assert "not in allowed_sources" in b.check(_msg(src="N0OTHR"))
    assert "allowed_destinations" in b.check(_msg(dst="4X1AB"))
    assert "allowed_can" in b.check(_msg(can=3))
    c2 = _cfg()
    c2.filters.allowed_sources = []
    assert "no allowed source" in bridge.Bridge(c2, telegram.MockBotApi(), start=False).check(_msg())
    c3 = _cfg(enabled=False)
    assert "disabled" in bridge.Bridge(c3, telegram.MockBotApi(), start=False).check(_msg())


def test_synthetic_never_reaches_a_real_bot():
    real = telegram.BotApi("123:abc", base="http://127.0.0.1:9")       # never called
    b = bridge.Bridge(_cfg(), real, start=False)
    assert "never sent to a real Telegram chat" in b.check(_msg(label="SYNTHETIC"))
    assert "never sent to a real Telegram chat" in b.check(_msg(label="REPLAY"))


def test_notification_text():
    # the receiver that actually delivered the IQ is named, whatever the configured label says
    t = bridge.format_notification(_msg("בדיקת קשר"), "", "sdrconnect", "RSP1A")
    assert t.startswith("📻 M17LINK — New message") and t.endswith("\n\nבדיקת קשר")
    assert "From: 4Z5ABC" in t and "To: @ALL" in t and "Receiver: RSP1A via SDRconnect" in t
    t = bridge.format_notification(_msg(), "Home station", "sdrconnect", "RSP1B")
    assert "Receiver: Home station (RSP1B) via SDRconnect" in t
    assert "Frequency: 433.475000 MHz" in t and "dBFS" in t and "dBm" not in t and "CRC: Valid" in t
    s = bridge.format_notification(_msg(label="SYNTHETIC"), "RSP1B")
    assert s.startswith("🧪 M17LINK — SYNTHETIC message (not from the air)")


def test_rate_limit_network_errors_and_timeout_are_retried_never_lost():
    api = telegram.MockBotApi()
    api.fail = [telegram.TelegramError("rate_limited", "429", retry_after=7),
                telegram.TelegramError("network", "net"),
                telegram.TelegramError("timeout", "timeout")]
    b = bridge.Bridge(_cfg(), api, start=False)
    b.offer(_msg("one"))
    b.offer(_msg("two"))
    item = b.q[0]
    assert b.send_one(item) == pytest.approx(7.5)                     # honours retry_after
    assert b.send_one(item) == 4.0                                     # backoff
    assert b.send_one(item) > 0 and item["uncertain"]                  # outcome unknown
    assert b.send_one(item) == 0.0
    assert api.sent[-1]["text"].startswith("⚠️ Possible repeat")
    b.send_one(b.q[0])
    assert [s["text"].rsplit("\n", 1)[-1] for s in api.sent if not s.get("lost_reply")] == ["one", "two"]
    assert b.c["api_accepted"] == 2 and b.c["uncertain"] == 1 and b.pending() == 0


def test_queue_full_keeps_messages_and_stop_lists_unsent():
    b = bridge.Bridge(_cfg(queue_max=2), telegram.MockBotApi(), start=False)
    for i in range(5):
        b.offer(_msg(f"m{i}"))
    assert len(b.q) == 2 and len(b.overflow) == 3 and b.c["queue_full"] == 3
    while b.q:
        b.send_one(b.q[0])
    assert b.c["api_accepted"] == 5
    b2 = bridge.Bridge(_cfg(), telegram.MockBotApi(chat_ids=[999]), start=False)    # wrong chat: fails
    b2.offer(_msg("kept"))
    b2.send_one(b2.q[0])
    assert [m.text for m in b2.stop()] == ["kept"] and "chat not found" in b2.last_error


def test_receiver_keeps_decoding_while_telegram_is_down(tmp_path):
    api = telegram.MockBotApi()
    api.fail = [telegram.TelegramError("network", "down")] * 3
    cfg = _cfg()
    cfg.receiver.channel_hz, cfg.receiver.lo_offset_hz = 433_475_000.0, 50_000
    src = sources.SyntheticSource([{"kind": "sms", "text": t, "src": "4Z5ABC"} for t in synth.FIELD_MESSAGES[:5]],
                                  realtime=False, block=50_000, centre_hz=433_425_000.0)
    run = ReceiverRun(cfg, src, api, log_root=tmp_path)
    run.open()
    run.bridge.backoff_max = 0.05
    while run.step(0.1):
        pass
    s = run.close()
    assert [m.text for m in run.messages] == synth.FIELD_MESSAGES[:5]
    assert s["status"]["telegram"]["api_accepted"] == 5 and s["not_forwarded"] == []


# ---- configuration and secrets ----------------------------------------------------------------------------------
def test_config_validation_and_round_trip(tmp_path):
    c = CFG.EXAMPLE
    assert CFG.validate(c) == []
    p = CFG.save(c, tmp_path / "x.toml")
    c2 = CFG.load(p)
    assert CFG.dumps(c2) == CFG.dumps(c)
    bad = CFG.from_dict({"receiver": {"source": "sdrconnect", "channel_hz": 433.475, "sample_rate": 300000.0},
                         "telegram": {"enabled": True}})
    errs = " | ".join(CFG.validate(bad))
    assert "channel_hz" in errs and "SDRconnect accepts" in errs and "allowed_sources" in errs and "chat_id" in errs
    with pytest.raises(CFG.ConfigError):
        CFG.from_dict({"telegram": {"token": "123:abc"}})          # no place for a token in the config


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_token_file_is_private_and_never_logged(tmp_path, capsys):
    tok = "123456:SECRETSECRET"
    p, how = CFG.write_token(tok, tmp_path / "t.txt")
    assert how == "mode 0600" and CFG.read_token(p) == tok
    p.chmod(0o644)
    with pytest.raises(CFG.ConfigError):
        CFG.read_token(p)
    api = telegram.BotApi(tok, base="http://127.0.0.1:9", timeout=1)
    with pytest.raises(telegram.TelegramError) as e:
        api.get_me()
    assert "SECRET" not in str(e.value) and e.value.__cause__ is None and e.value.__suppress_context__
    c = _cfg()
    c.telegram.token_file = str(p)
    assert "SECRET" not in json.dumps(c.public())


def test_offline_test_command_passes_and_logs_no_secret(tmp_path, capsys):
    from m17link_sdr import cli
    assert cli.main(["offline-test", "--fast", "--log-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "RESULT: PASS" in out and "SYNTHETIC" in out
    logs = list(tmp_path.rglob("*"))
    assert any(f.name == "events.jsonl" for f in logs) and any(f.name == "summary.json" for f in logs)
    ev = [json.loads(ln)["event"] for f in logs if f.name == "events.jsonl" for ln in f.read_text("utf-8").splitlines()]
    for name in ("RF_DETECTED", "M17_SYNC", "LSF_VALID", "PACKET_RECEIVED", "CRC_VALID", "MESSAGE_DECODED",
                 "MESSAGE_ACCEPTED", "TELEGRAM_QUEUED", "TELEGRAM_API_ACCEPTED", "MESSAGE_FILTERED"):
        assert name in ev, name
    for f in logs:
        if f.is_file():
            assert "token" not in f.read_text(encoding="utf-8", errors="replace").lower().replace(
                '"token_file": "(set)"', "")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ACLs (icacls)")
def test_token_file_acl_on_windows(tmp_path):
    import subprocess
    p, how = CFG.write_token("123456:SECRETSECRET", tmp_path / "t.txt")
    assert "icacls" in how and "failed" not in how, how
    assert CFG.token_file_problems(p) == [] and CFG.read_token(p) == "123456:SECRETSECRET"
    subprocess.run(["icacls", str(p), "/grant", "*S-1-1-0:R"], check=True, capture_output=True)   # Everyone
    assert CFG.token_file_problems(p)


def test_checker_reports_core_and_sdrconnect(tmp_path, capsys):
    from m17link_sdr import checker
    cfgp = CFG.save(_cfg(), tmp_path / "sdr_rx.toml")
    srv = FakeSdrConnect([], realtime=False)
    try:
        c = CFG.load(cfgp)
        c.receiver.port = srv.port
        CFG.save(c, cfgp)
        rc = checker.run(str(cfgp), as_json=True)
    finally:
        srv.close()
    items = json.loads(capsys.readouterr().out)
    lv = {i["check"].split(" (")[0]: i["level"] for i in items}
    assert lv["M17 decoder self-test"] == "OK" and lv["M17Link native library"] == "OK"
    sdrc = [i for i in items if i["check"].startswith("SDRconnect WebSocket API")]
    assert sdrc and sdrc[0]["level"] == "OK", sdrc
    assert all("token" not in i["detail"].lower() or "file" in i["detail"].lower() for i in items)
    assert rc in (0, 1)


def test_bounded_recording_replays_with_its_label(tmp_path):
    from m17link_sdr.recorder import IqRecorder
    items = [{"kind": "sms", "text": t} for t in synth.FIELD_MESSAGES[:3]]
    z = synth.scene(items, RATE, OFF)
    r = IqRecorder(tmp_path / "cap", RATE, 433_425_000.0, label="SYNTHETIC", max_seconds=len(z) / RATE + 1)
    for i in range(0, len(z), 30_000):
        assert r.write(z[i:i + 30_000])
    meta = r.close()
    src = sources.FileSource(meta)
    src.open()
    assert (src.label, src.rate, src.centre_hz) == ("SYNTHETIC", RATE, 433_425_000.0)
    out, d = [], decoder.Decoder(src.rate, OFF, label=src.label)
    d.on_message = out.append
    try:
        while True:
            d.feed(src.read().z)
    except EOFError:
        pass
    d.flush()
    src.close()
    assert [m.text for m in out] == synth.FIELD_MESSAGES[:3] and all(m.label == "SYNTHETIC" for m in out)
    live = IqRecorder(tmp_path / "live", RATE, None, label="LIVE", max_seconds=0.1)
    assert not live.write(z[:100_000]) and live.samples == 25_000                  # stops at its limit
    s2 = sources.FileSource(live.meta_path)
    s2.open()
    assert s2.label == "REPLAY"                                                    # never LIVE again
    s2.close()
    with pytest.raises(FileExistsError):
        IqRecorder(tmp_path / "live", RATE, None, label="LIVE")                  # never overwrites
    with pytest.raises(ValueError):
        IqRecorder(tmp_path / "x", RATE, None, label="LIVE", max_seconds=601)


def test_windows_acl_parser_is_language_neutral(tmp_path, monkeypatch):
    """icacls /save writes the DACL as SDDL (UTF-16): trustees are SIDs and aliases in every Windows language."""
    import subprocess
    sddl = "D:PAI(A;;FA;;;S-1-5-21-1-2-3-1001)(A;;FA;;;SY)(A;;0x1200a9;;;WD)(D;;FA;;;S-1-5-7)"
    who = "S-1-5-21-1-2-3-1001"

    def fake_run(cmd, **kw):
        if cmd[0] == "icacls":
            pathlib.Path(cmd[3]).write_bytes(("t.txt\r\n" + sddl + "\r\n").encode("utf-16-le"))
        out = f'"PC\\\\shahar","{who}"\r\n' if cmd[0] == "whoami" else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(CFG.subprocess, "run", fake_run)
    p = tmp_path / "t.txt"
    p.write_text("x")
    assert CFG._acl_trustees(p) == ["S-1-5-21-1-2-3-1001", "SY", "WD"]     # deny ACEs are not grants
    assert CFG._user_sid() == "S-1-5-21-1-2-3-1001"
    probs = CFG._windows_acl_problems(p)
    assert len(probs) == 1 and "WD" in probs[0]
    # the built-in Administrator account (RID 500, as on CI runners) appears as the alias LA, not as its SID
    sddl = "D:PAI(A;;FA;;;LA)(A;;FA;;;SY)"
    assert ["LA" in x for x in CFG._windows_acl_problems(p)] == [True]     # not you: another account
    who = "S-1-5-21-1-2-3-500"
    assert CFG._windows_acl_problems(p) == []
    sddl = "D:PAI(A;;FA;;;LA)(A;;FA;;;SY)(A;;FA;;;LG)"
    assert ["LG" in x for x in CFG._windows_acl_problems(p)] == [True]


def test_campaign_report_needs_ground_truth_for_a_percentage(tmp_path, capsys):
    """A synthetic TEST 001..020 campaign with 3 numbers never sent on air and one sent twice."""
    from m17link_sdr import campaign, cli
    lost = {4, 11, 17}
    items = []
    for n in range(1, 21):
        if n not in lost:
            items.append({"kind": "sms", "text": f"TEST {n:03d}", "src": "4Z5ABC"})
    items.append({"kind": "sms", "text": "TEST 008", "src": "4Z5ABC"})
    items.append({"kind": "sms", "text": "TEST 099", "src": "N0OTHR"})
    cfg = _cfg()
    cfg.receiver.channel_hz, cfg.receiver.lo_offset_hz = 433_475_000.0, 50_000
    src = sources.SyntheticSource(items, realtime=False, block=50_000, centre_hz=433_425_000.0)
    run = ReceiverRun(cfg, src, telegram.MockBotApi(), log_root=tmp_path)
    run.open()
    while run.step(0.1):
        pass
    d = pathlib.Path(run.close()["log_dir"])
    r = campaign.analyse([d], None, "4Z5ABC")
    assert r["reception_percent"] is None and r["received_count"] == 17 and r["repeats"] == {8: 2}
    r = campaign.analyse([d], list(range(1, 21)), "4Z5ABC")
    assert r["missing"] == sorted(lost) and r["reception_percent"] == 85.0 and r["out_of_order"] == 1
    assert len(r["forwarded_to_telegram"]) == 17             # to the MOCK bot (SYNTHETIC never reaches a real one)
    assert cli.main(["campaign", str(d), "--sent", "20", "--source", "4Z5ABC"]) == 0
    out = capsys.readouterr().out
    assert "reception 85.0 %" in out and "Missing: 004, 011, 017" in out
    assert cli.main(["campaign", str(d)]) == 0
    assert "not computed" in capsys.readouterr().out


def test_regression_dataset_is_reproducible_and_passes(tmp_path):
    from m17link_sdr import dataset
    some = ["clean_10_250k", "vd_packet_and_1600", "unsupported_and_malformed", "noise_only"]
    a = dataset.make(tmp_path / "a", only=some)
    b = dataset.make(tmp_path / "b", only=some)
    for f in sorted(a.iterdir()):
        assert f.read_bytes() == (b / f.name).read_bytes(), f.name          # byte-for-byte reproducible
    r = dataset.check(a)
    assert r["pass"], dataset.text_report(r)
    (a / "noise_only.sigmf-data").write_bytes(b"\0" * 400)                  # a tampered file is reported
    r = dataset.check(a)
    assert not r["pass"] and not [c for c in r["cases"] if c["name"] == "noise_only"][0]["sha256_ok"]
