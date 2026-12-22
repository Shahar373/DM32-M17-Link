# SPDX-License-Identifier: MIT
"""The receive-only RSP1B backend end to end. SYNTHETIC: IQ from the real M17 encoder in a SigMF recording, read by the
production FileSource, decoded by the production receiver, into the Gateway's storage, API and mock Telegram. No SDR,
no RF, no real Telegram."""
from __future__ import annotations

import asyncio
import io
import json
import os
import struct
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from m17link import vdata
from m17link.telemetry import locv2d
from m17link_vgw.api import create_app
from m17link_vgw.config import load
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.messages import MessageError
from m17link_vgw.radio import devlocks
from m17link_vgw.radio.base import TxFrame
from m17link_vgw.radio.modem import M17Modulator
from m17link_vgw.radio.rsp1b import Rsp1bRxBackend
from m17link_vgw.telegram.transport import MockTransport

RATE, OFFSET = 250_000, 50_000
FIELD = "N0FLD"
HEBREW = "שלום מהשטח 73"
CHAT, GROUP = 5001, -100777


def vd(body: bytes, vd_id: int) -> bytes:
    """A D1 position in its VD envelope (the LSF destination says which gateway it is for)."""
    b = bytes([vdata.MAGIC, vdata.LOCATION, 0]) + struct.pack(">H", vd_id) + bytes([len(body)]) + body
    return b + struct.pack(">H", vdata.crc16(b))


def recording(tmp_path, bursts) -> str:
    """``bursts``: complex64 IQ arrays; written with silence and noise around them as <name>.sigmf-data + -meta."""
    gap = np.zeros(int(0.4 * RATE), np.complex64)
    z = np.concatenate([gap] + [x for b in bursts for x in (b, gap, gap)])
    rng = np.random.default_rng(7)
    z = (z + (rng.standard_normal(len(z)) + 1j * rng.standard_normal(len(z))) * 0.003).astype(np.complex64)
    data = tmp_path / "rx.sigmf-data"
    z.tofile(data)
    (tmp_path / "rx.sigmf-meta").write_text(json.dumps({"global": {
        "core:datatype": "cf32_le", "core:sample_rate": RATE, "m17link:synthetic": True}, "captures": [{}]}))
    return str(data)


def cfg_for(tmp_path, rx_file: str, **rsp1b):
    chat_file = tmp_path / "chat_id"
    chat_file.write_text(f"{CHAT}\n")
    return load(None, {
        "gateway": {"callsign": "GW1TST", "data_dir": str(tmp_path / "data")},
        "field": {"station": FIELD},
        "radio": {"backend": "rsp1b", "receiver": "modem", "frequency_hz": 431_850_000,
                  "rsp1b": {"rx_source": "file", "rx_file": rx_file, "allowed_sources": [FIELD]} | rsp1b},
        "telegram": {"routes": [{"chat_id_file": str(chat_file)}, {"chat_id": GROUP}]},
        "location": {"sharing_enabled": True, "telegram_sources": [FIELD]},
        "security": {"auth_required": False}})


async def replay(gw: Gateway, seconds: float = 40.0) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while not gw.backend.finished:
        assert loop.time() < end, gw.backend.health()
        await asyncio.sleep(0.1)
    await asyncio.sleep(1.0)            # deliveries, voice conversion, telegram outbox


@pytest.fixture(autouse=True)
def _locks(tmp_path, monkeypatch):
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path / "run"))


def test_sms_voice_and_position_end_to_end(tmp_path):
    mod = M17Modulator(RATE, OFFSET)
    bits3200, bits1600 = bytes(range(16)) * 25, bytes(range(8)) * 25       # 1 s each
    pos = vd(locv2d.encode(fix=locv2d.FIX_3D, lat=32.0853, lon=34.7818, age_s=3, alt_m=30), 7)
    bursts = [mod.text_iq(FIELD, "GW1TST", HEBREW, 0.3),
              mod.text_iq("N0OTHER", "@ALL", "not from the allowed station", 0.3),
              mod.voice_iq(FIELD, "@ALL", bits3200, 3200, 0.3),
              mod.voice_iq(FIELD, "@ALL", bits1600, 1600, 0.3),
              mod.voice_iq("N0OTHER", "@ALL", bits3200, 3200, 0.3),
              mod.iq(mod.vd_baseband(FIELD, "GW1TST", pos), 0.3)]
    cfg = cfg_for(tmp_path, recording(tmp_path, bursts), voice_record=True, voice_telegram=True)
    tg = MockTransport()

    async def main():
        gw = Gateway(cfg, telegram_transport=tg)
        await gw.start()
        try:
            await replay(gw)
            texts = {m["station_id"]: m for m in gw.messages.list(direction="in")}
            voice = gw.voice.list(direction="in")
            position = gw.location.current(FIELD)
            sent = gw.db.all("SELECT kind, chat_id, body FROM tg_outbox")
            health = gw.backend.health()
            caps = gw.backend.capabilities()
            wav = gw.voice.wav(voice[0]["id"]) if voice and gw.voice.codec.available else None
            with pytest.raises(MessageError) as refused:
                gw.messages.create(FIELD, "never", origin="web")
            tx = await gw.backend.transmit(TxFrame("text", "GW1TST", FIELD, text="never"))
            return texts, voice, position, sent, health, caps, wav, refused.value, tx, gw.status()
        finally:
            await gw.stop()

    texts, voice, position, sent, health, caps, wav, refused, tx, status = asyncio.run(main())
    assert texts[FIELD]["text"] == HEBREW and "N0OTHER" in texts        # everything heard is stored and shown
    assert sorted(v["codec_mode"] for v in voice) == [1600, 3200], health["modem"]
    assert {v["station_id"] for v in voice} == {FIELD}                  # the other call was filtered
    assert health["errors"] == [] and health["modem"]["voice"]["streams"] == 3
    assert position, health["modem"]
    assert position["lat"] == pytest.approx(32.0853, abs=1e-4) and position["age_s"] >= 3
    kinds = [(r["kind"], r["chat_id"]) for r in sent]
    assert not any("not from the allowed" in r["body"] for r in sent)
    assert any(r["kind"] == "text" and HEBREW in r["body"] and r["chat_id"] == CHAT for r in sent), kinds
    assert sum(1 for r in sent if r["kind"] == "voice" and r["chat_id"] == CHAT) == 2, kinds
    assert caps.rx_only and not (caps.tx_packet or caps.tx_voice or caps.tx_telemetry)
    assert refused.code == "rx_only" and not tx.ok
    assert status["radio"]["rx_only"] is True and status["radio"]["tx"]["tx_enabled"] is False
    assert health["level"]["rssi_dbm"] is None and health["sample_rate"] == RATE
    if wav is not None:
        with wave.open(io.BytesIO(wav)) as w:
            assert w.getframerate() == 8000 and w.getnframes() == pytest.approx(8000, rel=0.1)


def test_voice_is_opt_in_and_group_chats_get_no_position(tmp_path):
    mod = M17Modulator(RATE, OFFSET)
    cfg = cfg_for(tmp_path, recording(tmp_path, [mod.voice_iq(FIELD, "@ALL", bytes(16 * 25), 3200, 0.3)]))

    async def main():
        gw = Gateway(cfg, telegram_transport=MockTransport())
        await gw.start()
        try:
            await replay(gw)
            return (gw.voice.list(), gw.backend.counters["voice_not_recorded"],
                    gw.telegram.chats_for_station(FIELD, "location"),
                    gw.telegram.chats_for_station("N0OTHER", "location"))
        finally:
            await gw.stop()

    voice, skipped, chats, other = asyncio.run(main())
    assert voice == [] and skipped == 1
    assert chats == [CHAT] and other == []


def test_forwarding_rules_and_real_bot_never_gets_synthetic(tmp_path):
    cfg = cfg_for(tmp_path, "unused", allowed_can=[3])
    gw = Gateway(cfg, telegram_transport=MockTransport())
    row = {"station_id": FIELD, "simulated": False, "evidence": {"dst": "@ALL", "can": 3}}
    assert gw.telegram._rx_blocked(row) == ""
    assert gw.telegram._rx_blocked(row | {"evidence": {"can": 0}}) == "can_not_allowed"
    assert gw.telegram._rx_blocked(row | {"station_id": "N0OTHER"}) == "source_not_allowed"
    gw.telegram.api.simulated = False
    assert gw.telegram._rx_blocked(row | {"simulated": True}) == "not_from_the_air"
    gw.db.close()


def test_api_serves_wav_and_refuses_transmitting(tmp_path):
    cfg = cfg_for(tmp_path, recording(tmp_path, []))
    gw = Gateway(cfg, telegram_transport=MockTransport())
    with TestClient(create_app(gw)) as c:
        r = c.get("/api/v1/radio").json()
        assert r["configured_backend"] == "rsp1b" and r["capabilities"]["rx_only"] is True
        r = c.post("/api/v1/messages", json={"station": FIELD, "text": "x"})
        assert r.status_code == 409 and r.json()["error"] == "rx_only"
        assert c.post("/api/v1/radio/arm").status_code == 409
        assert c.post("/api/v1/radio/config", json={"values": {"tx_attenuation_db": 0}}).status_code == 422


@pytest.mark.parametrize("over", [{"radio": {"tx_enabled": True}}, {"autonomy": {"enabled": True}},
                                  {"radio": {"rsp1b": {"voice_telegram": True}}}])
def test_unsafe_configurations_are_refused(over):
    base = {"radio": {"backend": "rsp1b"}}
    for k, v in over.items():
        base[k] = base.get(k, {}) | v
    with pytest.raises(ValueError):
        load(None, base)


def test_it_shares_the_standalone_receivers_device_lock(tmp_path):
    from m17link.devlock import DeviceLock, key_for
    cfg = load(None, {"gateway": {"data_dir": str(tmp_path)}, "radio": {"backend": "rsp1b", "extra_lock_dirs": []}})
    standalone = DeviceLock(str(tmp_path / "run"), key_for("soapy", args="driver=sdrplay"), "m17link_sdr run").acquire()
    try:
        claim = devlocks.Claim(cfg)
        assert "m17link_sdr run" in claim.take()
    finally:
        standalone.release()
    assert devlocks.Claim(cfg).take() == ""


def test_profile_loads_receive_only():
    p = os.path.join(os.path.dirname(__file__), "..", "..", "deployment", "raspberry-pi", "profiles",
                     "oldsdr-rsp1b.toml")
    c = load(p)
    assert c.radio.backend == "rsp1b" and c.radio.receiver == "modem" and c.radio.tx_enabled is False
    assert c.radio.rsp1b.voice_record is False and c.location.sharing_enabled is False
    assert c.telegram.mode == "mock" and isinstance(Rsp1bRxBackend(c).capabilities().rx_only, bool)
