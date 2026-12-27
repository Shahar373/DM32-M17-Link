# SPDX-License-Identifier: MIT
"""EXPERIMENTAL HD LIVE and HD DATA reception beside M17 (sdr/docs/HD_RECEPTION.md). Everything here is SYNTHETIC: generated IQ, no radio and no SDR.

The transmitters are other people's code to the receiver: hddata/m17link_hd/wire.py, the research's hdlab (needs scipy) and the committed vectors."""
import collections
import json
import pathlib
import random
import re
import sys
import zlib

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "sdr/benchmarks")]

from m17link_sdr import cli, config as CFG, diagexport, hd, hd_rx, replay, runner, telegram  # noqa: E402

import hd_air as A  # noqa: E402

O = pytest.importorskip("m17link_hd.objects")
W = pytest.importorskip("m17link_hd.wire")
VOICE = json.loads((ROOT / "research/m17link-hd-voice-data/vectors/hd_v1.json").read_text(encoding="utf-8"))
DATA = json.loads((ROOT / "hddata/vectors/hddata_v1.json").read_text(encoding="utf-8"))
SRC, DST = 0x112233, 0xAABBCC
HEBREW = "שלום, זו הודעת HD — ok ✓"


def listen(z, rate=48000, offset=0., chunk=4800, **kw):
    ev = []
    m = hd.HdMonitor(rate, offset, label="SYNTHETIC", on_event=ev.append, **kw)
    for i in range(0, z.size, chunk):
        m.feed(z[i:i + chunk])
    m.close()
    assert all(e["label"] == "SYNTHETIC" and e["mode"] == "HD" and e["experimental"] is True for e in ev)
    return ev


def of(ev, name, **want):
    return [e for e in ev if e["event"] == name and all(e.get(k) == v for k, v in want.items())]


def frames(z, **kw):
    rx = hd_rx.HdReceiver(48000, data=True, **kw)
    return rx.feed(z) + rx.close()


def vec(name):
    return next(f for f in VOICE["frames"] if f["name"].startswith(name))


# ---- the formats, against the committed vectors ---------------------------------------------------------------------------
def test_the_receiver_is_independent():
    for f in ("hd_rx.py", "hd.py"):
        t = (ROOT / "sdr/m17link_sdr" / f).read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import) .*\b(hdlab|wire|scipy|ctypes)\b", t, re.M), f


def test_constants():
    assert np.packbits(hd_rx._whitening()).tobytes().hex() == VOICE["whitening"]
    assert {**{k: f"{v:04X}" for k, v in hd_rx.WORDS.items()}, "data": f"{hd_rx.DATA_WORD:04X}"} == {
        "header": VOICE["sync"]["header"], "voice": VOICE["sync"]["voice"], "end": VOICE["sync"]["eot"], "data": VOICE["sync"]["data"]}


def test_vector_voice_call():
    h, v = A.dibits(bytes.fromhex(vec("voice header")["symbols"])), vec("voice frame, codec 1")
    b = np.unpackbits(np.frombuffer(bytes.fromhex(v["voice_bits"]), np.uint8))
    ev = frames(A.air([A.framed([h, h] + [A.dibits(bytes.fromhex(v["symbols"]))] * 5)]))
    assert ev[0] == {"event": "start", "dst": 0x1E8C2D1A, "src": 0x12F34AB, "late": False}
    assert [e["frames"] for e in ev[1:-1]] == [[np.packbits(b[:88]).tobytes(), np.packbits(b[88:]).tobytes()]] * 5 and ev[-1]["why"] == "end words"


def test_vector_headers():
    h = A.dibits(bytes.fromhex(vec("ack header")["symbols"]))
    a, = frames(A.air([A.framed([h, h])]))
    assert (a["event"], a["src"], a["dst"], a["session"], a["mcs"], a["block"], a["flags"]) == ("answer", 0x1E8C2D1A, 0x12F34AB, 0xBEEF, 2, 5, 0)
    assert a["got"] == [i for i in range(88) if i % 8 < 4]
    h = A.dibits(bytes.fromhex(vec("data header")["symbols"]))              # its block numbers do not follow from its size
    assert frames(A.air([A.framed([h, h])])) == [{"event": "refused", "why": "a data header that contradicts itself"}]


@pytest.mark.parametrize("mcs", [1, 2, 3])
def test_vector_data_frames(mcs):
    v = vec(f"data frame, MCS {mcs}")
    k = len(v["payload"]) // 2
    head = A.data(W.Data(SRC, DST, v["session"], mcs, 5, 88, 6 * 88 * k, 9, {17: b""}))[192:192 + 384]
    d, = frames(A.air([A.framed([head, A.dibits(bytes.fromhex(v["symbols"]))])]))
    assert d["frames"] == {17: bytes.fromhex(v["payload"])} and (d["block"], d["size"], d["sent"]) == (5, 6 * 88 * k, 1)
    head = A.data(W.Data(SRC, DST, v["session"] ^ 1, mcs, 5, 88, 6 * 88 * k, 9, {17: b""}))[192:192 + 384]
    d, = frames(A.air([A.framed([head, A.dibits(bytes.fromhex(v["symbols"]))])]))
    assert d["frames"] == {}                                               # another session's frame never fits


def test_vector_objects():
    bodies = {}
    for i, (name, h) in enumerate(DATA["objects"].items()):
        ev = listen(A.air(A.transfer(bytes.fromhex(h), 1 + i % 3, session=i)))
        o, = of(ev, "HD_OBJECT")
        assert o["state"] == "complete" and o["object_id"] == 0x01020304 and o["created"] == 1700000000 and o["delivery"] == "not known"
        bodies[name] = o["body"]
        json.dumps(o)
    assert bodies["text"] == {"text": "שלום, HD DATA ✓"} and bodies["file"]["name"] == "notes.txt" and "content" not in bodies["file"]
    assert bodies["telemetry"]["battery_pct"] == 77 and abs(bodies["position"]["latitude"] - 32.0853) < 1e-4
    assert (bodies["voice IMBE"]["codec"], bodies["voice Opus 8k"]["codec"]) == ("imbe_4400", "opus_8000")


@pytest.mark.parametrize("on", [False, True])
def test_a_position_object_is_in_the_session_log_only_after_an_opt_in(tmp_path, on):
    """S8-22, contract C13: an HD DATA position is a coordinate as much as an M17 location report is."""
    from m17link_sdr.session import SessionLog
    o, = of(listen(A.air(A.transfer(bytes.fromhex(DATA["objects"]["position"]), 2, session=9))), "HD_OBJECT")
    log = SessionLog(tmp_path, "SYNTHETIC", store_positions=on)
    log.event(o["event"], **{k: v for k, v in o.items() if k != "event"})
    log.close({})
    e, = [e for e in map(json.loads, (log.dir / "events.jsonl").read_text().splitlines()) if e["event"] == "HD_OBJECT"]
    assert e["kind"] == "position" and e["state"] == "complete"
    assert (e["body"]["latitude"], e["body"].get("position_withheld")) == ((o["body"]["latitude"], None) if on else (None, True))


def test_vector_transfer_with_losses():
    """The recorded transfer of hddata_v1.json, both sides overheard, with the same burst and frames lost. Its object is no valid one: only the transport is."""
    parts, steps, answered = [], DATA["transfer"]["steps"], 0
    for s in steps:
        for m, lost, holes in ((s["burst"], s["lost"], s["lost_frames"]), (s.get("answer"), False, [])):
            if m is None or lost:
                continue
            f = m["fields"]
            if m["type"] == "Data":
                x = W.encode(W.Data(**{**f, "frames": {int(i): bytes.fromhex(p) for i, p in f["frames"].items()}}))
                order = sorted(map(int, f["frames"]))
                x = [y if i < 2 or order[i - 2] not in holes else W.AirFrame(y.kind, bytes(46)) for i, y in enumerate(x)]
            else:
                x = [W.AirFrame(k, bytes.fromhex(c)) for k, c in m["frames"]]
                answered += m["type"] == "Ack"
            parts.append(W.symbols(x))
    ev = listen(A.air(parts))
    o, = of(ev, "HD_OBJECT")
    assert o["state"] == "damaged" and o["why"].startswith("the object's own rules") and o["size"] == DATA["transfer"]["bytes"]
    assert len(of(ev, "HD_ANSWER")) == answered and of(ev, "HD_CONTROL", op="query") and len(of(ev, "HD_DELIVERY_EVIDENCE")) == 1
    b = of(ev, "HD_BURST")
    assert b[0]["frames_sent"] - b[0]["frames_ok"] == 2 or b[0]["frames_ok"] == b[0]["frames_sent"]
    assert b[-1]["have"] == b[-1]["total"] == 130


# ---- IQ: rates, chunks, noise, offset -------------------------------------------------------------------------------------
@pytest.mark.parametrize("rate,offset", [(48000, 0), (62500, 12500), (96000, -20000), (250000, 50000), (250000, -37500.5), (2000000, 312500)])
def test_rates_and_offsets(rate, offset):
    o = O.text(HEBREW * 5)
    ev = listen(A.air(A.transfer(o.pack(), 2), rate, offset, cn0=60), rate, offset, rate // 20)
    assert of(ev, "HD_OBJECT", state="complete")[0]["body"] == {"text": HEBREW * 5}


@pytest.mark.parametrize("chunk", [1, 97, 1920, 10 ** 6])
def test_the_chunk_size_changes_nothing(chunk):
    z = A.air(A.transfer(O.text("a" * 60).pack(), 1, only={0, 1, 3}) + [A.data(W.Ack(DST, SRC, 0x1234, 1, 0, 0, frozenset({0, 1, 3})))], cn0=47, gap=.05)
    assert listen(z, chunk=chunk) == listen(z, chunk=4800)


@pytest.mark.parametrize("mcs,cn0,least", [(1, 47, .9), (2, 48, .9), (3, 49.5, .85)])
def test_noise(mcs, cn0, least):
    k, g, n = W.MCS[mcs], np.random.default_rng(1), 0
    for s in range(4):
        m = W.Data(SRC, DST, s, mcs, 0, 20, 20 * k, 7, {i: g.bytes(k) for i in range(20)})
        got = [e for e in frames(A.air([A.data(m)], cn0=cn0, seed=s)) if e["event"] == "data"]
        assert all(m.frames[i] == p for e in got for i, p in e["frames"].items())      # wrong bytes never pass
        n += sum(len(e["frames"]) for e in got)
    assert n >= least * 80


@pytest.mark.parametrize("cfo", [-600, 600])
@pytest.mark.parametrize("mcs", [1, 3])
def test_carrier_offset(cfo, mcs):
    ev = listen(A.air(A.transfer(O.text("offset").pack(), mcs), cn0=54, cfo=cfo))
    assert len(of(ev, "HD_OBJECT", state="complete")) == 1


def test_inverted_spectrum():
    z = np.conj(A.air(A.transfer(O.text("mirror").pack())))
    assert not listen(z) and len(of(listen(z, invert=True), "HD_OBJECT", state="complete")) == 1


def test_voice_call_beside_data():
    pytest.importorskip("scipy")
    sym, sent = A.voice(30)
    ev = listen(A.air([sym, *A.transfer(O.text("after").pack()), sym], cn0=55))
    assert [e["event"] for e in ev] == ["HD_CALL_START", "HD_CALL_END", "HD_BURST", "HD_OBJECT", "HD_CALL_START", "HD_CALL_END"]
    assert (ev[1]["frames"], ev[1]["lost"], ev[1]["frames_sent"], ev[1]["why"], ev[1]["codec"]) == (30, 0, 30, "last frame", "imbe_4400")
    assert [e["frames"] for e in frames(A.air([sym], cn0=55)) if e["event"] == "voice"] == sent


def test_a_gap_keeps_only_whole_frames():
    m = hd.HdMonitor(48000, 0, label="SYNTHETIC", on_event=(ev := []).append)
    o = O.text("g" * 700)
    z = A.air(A.transfer(o.pack(), 1))
    m.feed(z[:60000])
    m.discontinuity()
    m.feed(z[61000:])
    assert 0 < of(ev, "HD_BURST")[0]["frames_ok"] < 40 and not of(ev, "HD_OBJECT")
    m.retune(96000, 1000)
    m.feed(A.air(A.transfer(o.pack(), 1), 96000, 1000))
    m.close()
    assert of(ev, "HD_OBJECT", state="complete")[0]["body"]["text"] == "g" * 700


# ---- transfers ------------------------------------------------------------------------------------------------------------
def test_duplicates():
    o = O.text(HEBREW)
    a, b = A.transfer(o.pack()), A.transfer(o.pack(), session=77)
    ev = listen(A.air([*a, *a, *b]))
    assert [e["state"] for e in of(ev, "HD_OBJECT")] == ["complete", "duplicate"] and len(of(ev, "HD_BURST")) == 3
    d = of(ev, "HD_OBJECT", state="duplicate")[0]
    assert d["copies"] == 2 and "body" not in d and of(ev, "HD_BURST")[1]["frames_new"] == 0


def test_interruption_and_resume():
    o = O.file("notes.txt", bytes(range(256)) * 10)
    n = W.frame_count(len(o.pack()), 2)
    first, rest = A.transfer(o.pack(), only=set(range(37))), A.transfer(o.pack(), only=set(range(30, n)))
    ev = listen(A.air(first))
    assert [e["event"] for e in ev] == ["HD_BURST", "HD_INTERRUPTED"] and (ev[1]["have"], ev[1]["total"]) == (37, n) and ev[1]["delivery"] == "not known"
    ev = listen(A.air([*first, 31., *rest]))
    assert [e["event"] for e in ev] == ["HD_BURST", "HD_INTERRUPTED"] + ["HD_BURST"] * len(rest) + ["HD_OBJECT"]
    assert ev[-1]["state"] == "complete" and ev[-1]["body"]["size"] == 2560 and "nothing more for 30 s" in ev[1]["why"]


def test_only_the_addressee_shows_delivery():
    o = O.text("q" * 30).pack()
    burst, crc = A.transfer(o), zlib.crc32(o)
    yes = W.Ack(DST, SRC, 0x1234, 2, 0, W.COMPLETE, crc=crc)
    for a in (W.Ack(0x777, SRC, 0x1234, 2, 0, W.COMPLETE, crc=crc), W.Ack(DST, 0x777, 0x1234, 2, 0, W.COMPLETE, crc=crc), W.Ack(DST, SRC, 0x1235, 2, 0, W.COMPLETE, crc=crc),
              W.Ack(DST, SRC, 0x1234, 2, 0, W.COMPLETE, crc=crc ^ 1), W.Ack(DST, SRC, 0x1234, 2, 0, 0, frozenset(range(2))), W.Ack(DST, SRC, 0x1234, 2, 0, W.REFUSED, reason=3)):
        ev = listen(A.air([*burst, A.data(a)]))
        assert len(of(ev, "HD_ANSWER")) == 1 and not of(ev, "HD_DELIVERY_EVIDENCE"), a
    ev = listen(A.air([*burst, A.data(yes), A.data(yes)]))
    assert len(of(ev, "HD_DELIVERY_EVIDENCE")) == 1 and len(of(ev, "HD_ANSWER", transfer_heard=True)) == 2
    assert not of(listen(A.air([A.data(yes)])), "HD_DELIVERY_EVIDENCE")
    # heard in part here, whole there: evidence, and still not complete here
    ev = listen(A.air([*A.transfer(o, 1, only={0}), A.data(yes)]))
    assert of(ev, "HD_DELIVERY_EVIDENCE")[0]["have"] == 1 and of(ev, "HD_INTERRUPTED")[0]["delivery"] == "the addressee said COMPLETE" and not of(ev, "HD_OBJECT")


def test_damaged_objects():
    good = O.text("fine").pack()
    ev = listen(A.air([*A.transfer(good, crc=1), *A.transfer(b"\xd1\x01" + bytes(8) + b"\xff\xfe", session=2), *A.transfer(b"nonsense" * 5, session=3), *A.transfer(b"x", session=4)]))
    assert [e["state"] for e in of(ev, "HD_OBJECT")] == ["damaged"] * 4 and not any("body" in e for e in ev)
    assert "CRC-32" in of(ev, "HD_OBJECT")[0]["why"] and "UTF-8" in of(ev, "HD_OBJECT")[1]["why"]


def test_cancel():
    o = O.text("z" * 300).pack()
    ev = listen(A.air([*A.transfer(o, only={0, 1}), A.data(W.Control(SRC, DST, 0x1234, W.CANCEL, 0, zlib.crc32(o)))]))
    assert [e["event"] for e in ev] == ["HD_BURST", "HD_CONTROL", "HD_INTERRUPTED"] and "cancelled" in ev[-1]["why"]


def test_without_the_object_package(monkeypatch):
    monkeypatch.setattr(hd, "objects_module", lambda: (None, "no m17link_hd here"))
    ev = listen(A.air(A.transfer(O.text("t").pack())))
    assert ev[0]["event"] == "HD_ERROR" and ev[0]["receiving"] is True and of(ev, "HD_OBJECT")[0]["state"] == "unchecked" and "body" not in of(ev, "HD_OBJECT")[0]


def test_saved_files(tmp_path):
    v = O.voice.Recording(O.voice.OPUS_8, (bytes(20),) * 5, True)
    parts = [*A.transfer(O.file("a b.txt", b"content").pack()), *A.transfer(O.voice_message(v).pack(), session=5)]
    ev = listen(A.air(parts), save_dir=str(tmp_path / "in"))
    name, = of(ev, "HD_OBJECT", kind="file")[0]["body"]["saved"]
    assert (tmp_path / "in" / name).read_bytes() == b"content" and name.endswith("a b.txt")
    assert O.voice.Recording.unpack((tmp_path / "in" / of(ev, "HD_OBJECT", kind="voice")[0]["body"]["saved"][0]).read_bytes()) == v


# ---- nothing from nothing, and whatever comes in --------------------------------------------------------------------------
def test_m17_and_noise_give_no_hd_event():
    items = [{"text": "TEST"}, {"text": HEBREW}, {"kind": "vd_stream", "text": "stream " * 8}, {"kind": "vd_packet", "text": "p"}]
    for cn0 in (None, 50):
        assert listen(A.air(items * 2, 96000, 9000, cn0=cn0), 96000, 9000) == []
    g = np.random.default_rng(5)
    assert listen((g.normal(0, 1, 48000 * 20) + 1j * g.normal(0, 1, 48000 * 20)).astype(np.complex64)) == []


def test_malformed_headers():
    """Headers with a right CRC and wrong contents, straight to the parser: no exception, and nothing is kept for a contradiction."""
    g, rx, kept = random.Random(1), hd_rx.HdReceiver(48000, data=True), 0
    rx.track = 0
    for _ in range(20000):
        h = bytearray(g.randbytes(28))
        if g.random() < .8:
            h[12], h[13] = 0x10 | g.choice((1, 2, 3)), g.choice((0x10, 0x20, 0x30, 0x12, 0x22, 0x32, 0x01, 0x04))
            h[18:21] = bytes(3) if g.random() < .7 else h[18:21]
        b, ev = np.unpackbits(np.frombuffer(bytes(h), np.uint8)), []
        rx.burst = rx.call = None
        assert rx._begin(np.concatenate([b, np.zeros(16, np.uint8)]), ev) == (rx.burst is not None or rx.call is not None)
        if rx.burst:
            e = rx.burst["event"]
            kept += 1
            assert rx.burst["left"] <= 89 and (e["event"] != "data" or hd_rx.frame_count(e["size"], e["mcs"]) <= 88 * 256)
        else:
            assert [x["event"] for x in ev] in (["refused"], ["start"])
    assert kept > 1000


def test_floods_are_bounded():
    o, n = hd.Overheard(), collections.Counter()
    g = random.Random(2)

    def data(i, size, mcs, idx, session=None):
        total = hd_rx.frame_count(size, mcs)
        return {"src": i + 1, "dst": 2, "session": i & 65535 if session is None else session, "mcs": mcs, "block": 0, "block_frames": min(88, total), "size": size, "crc": i, "sent": 1,
                "frames": {idx: bytes(hd_rx.PAYLOAD[mcs])}}
    for i in range(3000):
        for e in o.data(data(i, g.choice((500, 5000, 65536, 65537, 700000)), 1 + i % 3, g.randrange(10)), i * .1) + o.tick(i * .1):
            n[e["event"], e.get("state")] += 1
    assert sum(r["frames"] is not None for r in o.known.values()) <= hd.MAX_PARTIAL and len(o.known) <= hd.MAX_KNOWN
    assert n["HD_OBJECT", "too_large"] > 500 and n["HD_INTERRUPTED", None] > 500 and n["HD_OBJECT", "complete"] == 0
    for i in range(1500):                                                 # and small whole objects
        b = O.text(str(i), object_id=i).pack()
        o.data({**data(i, len(b), 3, 0), "crc": zlib.crc32(b), "frames": {0: b}}, 400.)
    assert len(o.seen) == hd.MAX_SEEN and len(o.known) <= hd.MAX_KNOWN
    big = data(1, 65537, 1, 0)
    assert of(o.data(big, 401.), "HD_BURST")[0]["have"] == 0
    assert "not complete here" in of(o.answer({"src": 2, "dst": 2, "session": 1, "block": 0, "flags": 1, "crc": 1}, 401.), "HD_DELIVERY_EVIDENCE")[0]["note"]
    assert o.tick(1e5) == [] and not o.known


def test_random_object_bytes():
    o, g = hd.Overheard(), random.Random(3)
    for i in range(4000):
        b = bytes([0xD1, g.randrange(7)]) + g.randbytes(g.choice((0, 7, 8, 9, 19, 20, 24, 40, 60)))
        r = {"total": 1, "frames": {0: b}, "who": {}}
        assert o._finish({"src": 1, "size": len(b), "crc": zlib.crc32(b)}, r)["state"] in ("damaged", "complete", "duplicate")


def test_random_and_broken_signals():
    g = np.random.default_rng(4)
    sym = np.concatenate([A.transfer(O.text("x" * 900).pack(), 1)[0], g.choice([-3., -1., 1., 3.], 4000)])
    z = A.air([sym], cn0=60)
    for i in range(6):                                                    # cut and joined anywhere, with overloads and zeros
        j = g.integers(0, z.size, 6)
        x = np.concatenate([z[min(a, b):max(a, b)] * g.choice([0, 1, 1e-9, 50]) for a, b in zip(j[::2], j[1::2])] + [np.zeros(500)])
        for e in listen(x, chunk=int(g.integers(500, 9000))):
            assert e["event"].startswith("HD_") and (e.get("state") != "complete" or e["body"]["text"] == "x" * 900)
    listen(np.full(5000, 1 + 1j))
    z = A.air([*A.transfer(O.text("after").pack(), 1), *A.transfer(O.text("x").pack(), 1, session=2)]).astype(np.complex64)
    z[100:300:7], z[17000] = np.nan, np.inf
    assert of(listen(z), "HD_OBJECT", state="complete")


# ---- inside the receiver --------------------------------------------------------------------------------------------------
RATE, OFF, ME = 250000, 50000., "4Z5ABC"


def _run(tmp_path, z, name, enabled, api=None, **hdcfg):
    f = tmp_path / "mixed"
    if not f.with_name("mixed.sigmf-data").exists():
        replay.write_sigmf(f, z, RATE, 433_425_000.0, offset_hz=OFF)
    c = CFG.from_dict({"receiver": {"source": "file", "file": str(f) + ".sigmf-data", "channel_hz": 433_475_000.0, "sample_rate": RATE}, "filters": {"allowed_sources": [ME]},
                       "telegram": {"enabled": api is not None, "chat_id": 5, "token_file": "(mock)"}, **({"hd": {"enabled": True, **hdcfg}} if enabled else {})})
    r = runner.ReceiverRun(c, runner.make_source(c, realtime=False), api, log_root=tmp_path / name)
    r.open()
    while r.step(0):
        pass
    s = r.close()
    log = pathlib.Path(s["log_dir"])
    return r, s, [json.loads(x) for x in (log / "events.jsonl").read_text(encoding="utf-8").splitlines()], log


def _mixed():
    return A.air([{"text": "TEST 001", "src": ME}, *A.transfer(O.text(HEBREW).pack()), {"text": "בדיקת קשר", "src": ME}, *A.transfer(O.text("half" * 50).pack(), only={0, 1}, session=9),
                  {"text": "end", "src": ME}], RATE, OFF, cn0=65)


def _plain(events):
    """Without what differs between any two runs: clocks, ids and the paths."""
    drop = {"t", "session", "t_decoded", "decode_latency_s", "summary", "config", "receiver", "msg_id", "id"}
    return [{k: v for k, v in e.items() if k not in drop} for e in events]


def test_m17_is_the_same_with_and_without_hd(tmp_path):
    z = _mixed()
    off, soff, eoff, _ = _run(tmp_path, z, "off", False)
    on, son, eon, _ = _run(tmp_path, z, "on", True)
    assert [m.text for m in off.messages] == ["TEST 001", "בדיקת קשר", "end"]
    assert [(m.text, m.src, m.sample, m.level_dbfs, m.payload_hex) for m in on.messages] == [(m.text, m.src, m.sample, m.level_dbfs, m.payload_hex) for m in off.messages]
    mine = [e for e in eon if e["event"].startswith("HD_")]
    assert _plain(e for e in eon if e not in mine) == _plain(eoff) and not [e for e in eoff if "HD" in e["event"]]
    assert son["status"]["stages"] == soff["status"]["stages"] and "hd" not in soff["status"] and son["status"]["hd"]["counts"]["complete"] == 1
    assert [e["event"] for e in mine] == ["HD_BURST", "HD_OBJECT", "HD_BURST", "HD_INTERRUPTED"] and mine[1]["body"]["text"] == HEBREW
    assert all(e["label"] == "SYNTHETIC" and e["experimental"] and e["mode"] == "HD" for e in mine)
    assert set(son["status"]) - set(soff["status"]) == {"hd"} and "EXPERIMENTAL" in cli.render(son["status"]) and "HD" not in cli.render(soff["status"])


def test_hd_never_goes_to_telegram(tmp_path):
    """The HD text comes from an allowed callsign, and still only the M17 messages are forwarded."""
    from m17link import core
    api = telegram.MockBotApi(chat_ids=[5])
    z = A.air([{"text": "TEST 001", "src": ME}, *A.transfer(O.text("HD secret").pack(), src=core.addr_encode(ME))], RATE, OFF, cn0=65)
    r, s, ev, _ = _run(tmp_path, z, "tg", True, api)
    assert of(ev, "HD_OBJECT")[0]["src"] == ME and [m.text for m in r.messages] == ["TEST 001"] and s["status"]["telegram"]["accepted"] == 1
    assert "HD" not in json.dumps(api.sent)


def test_an_hd_failure_stops_only_hd(tmp_path, monkeypatch):
    monkeypatch.setattr(hd.HdMonitor, "feed", lambda self, z: 1 / 0)
    r, s, ev, _ = _run(tmp_path, _mixed(), "bad", True)
    assert len(r.messages) == 3 and len(of(ev, "HD_ERROR", receiving=False)) == 1 and "hd" not in s["status"]


def test_diagnostics_leave_the_contents_out(tmp_path):
    _, _, _, log = _run(tmp_path, _mixed(), "diag", True)
    z = diagexport.export(tmp_path / "d.zip", None, log.parent)["zip"]
    assert HEBREW in (log / "events.jsonl").read_text(encoding="utf-8") and diagexport.secrets_in_zip(z, [HEBREW]) == []


def test_configuration():
    c = CFG.Config()
    assert c.hd.enabled is False and "hd" not in CFG.dumps(c) and set(c.public()) == {"receiver", "filters", "telegram", "logs", "location"}
    c = CFG.from_dict({"hd": {"enabled": True, "save_dir": "x"}})
    assert "[hd]\nenabled = true\n" in CFG.dumps(c) and c.public()["hd"]["enabled"] is True
    for bad in ({"hd": {"nope": 1}}, {"hd": {"enabled": 1}}):
        with pytest.raises(CFG.ConfigError):
            CFG.from_dict(bad)


def test_command_line(tmp_path, capsys):
    replay.write_sigmf(tmp_path / "r", _mixed(), RATE, 433_425_000.0, offset_hz=OFF)
    assert cli.main(["hd-decode", str(tmp_path / "r"), "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["label"] == "SYNTHETIC" and rep["counts"]["complete"] == 1 and rep["experimental"] is True
    assert cli.main(["hd-decode", str(tmp_path / "r")]) == 0 and HEBREW in capsys.readouterr().out
    c = tmp_path / "c.toml"
    c.write_text(f'[receiver]\nsource = "file"\nfile = \'{tmp_path / "r.sigmf-data"}\'\nchannel_hz = 433475000.0\n[logs]\ndir = \'{tmp_path / "s"}\'\n', encoding="utf-8")
    for extra in ([], ["--hd"]):
        assert cli.main(["--config", str(c), "run", "--no-telegram", "--plain", *extra]) == 0
    logs = sorted("HD_OBJECT" in p.read_text(encoding="utf-8") for p in (tmp_path / "s").glob("*/events.jsonl"))
    assert logs == [False, True]
