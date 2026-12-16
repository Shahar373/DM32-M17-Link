# SPDX-License-Identifier: MIT
"""Phase 22B: local self-listen diagnostic (record-then-play), the C candidate and its Python model. HOST only.

No microphone, speaker, radio, serial port or network: microphone blocks are synthetic arrays."""
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from audiolab import adiag, corpus, rfdsp

LAB = Path(__file__).resolve().parents[2] / "tools" / "audio-lab"
ADIAG_SRC = LAB / "native" / "adiag"
HAVE_NATIVE = adiag.native_path() is not None
needs_native = pytest.mark.skipif(not HAVE_NATIVE, reason="native backend not built")
ENGINES = (["native"] if HAVE_NATIVE else []) + ["python"]


def mic(level_db=-58.0, seconds=3.0, seed=5, dc=2750):
    """A synthetic raw microphone (DM-32UV-like standing offset) and the encoder input the radio's chain makes of it."""
    s = corpus.synth_speech(seconds, level_db=level_db, seed=seed)
    raw = np.clip(np.round(s * 32768) + dc, -32768, 32767).astype(np.int16)
    pcm, _ = rfdsp.m17_tx_chain(raw, rfdsp.m17_gain_q8())
    return raw[:pcm.size], pcm


# ------------------------------------------------------------------------------------------------ helpers, exact
def test_db10_matches_float_within_a_tenth():
    for e in [1, 2, 3, 17, 255, 256, 1000, 12345, 2 ** 20, 2 ** 22 - 1, 2 ** 22]:
        exact = 10 * np.log10(e / 2 ** 22) * 10
        assert abs(adiag.db10(e) - exact) <= 1.0, e
    assert adiag.db10(0) == adiag.DB10_NONE
    assert adiag.db10(2 ** 30) == 0


def test_alaw_known_values_and_round_trip():
    assert adiag.alaw_enc1(0) == 0xD5 and adiag.alaw_enc1(-1) == 0x55
    assert adiag.alaw_dec1(0xD5) == 8 and adiag.alaw_dec1(0x55) == -8
    x = np.arange(-32768, 32768, dtype=np.int32)
    y = adiag.alaw_decode(adiag.alaw_encode(x)).astype(np.int32)
    big = np.abs(x) > 256
    rel = np.abs(y[big] - x[big]) / np.abs(x[big])
    assert rel.max() < 0.032                      # A-law: at most half a 16-level segment step (~3.1 %)
    assert np.all(np.diff(y) >= 0)                # monotonic
    # idempotent: decoding then encoding a code gives the same code
    codes = np.arange(256)
    assert np.array_equal(adiag.alaw_encode(adiag.alaw_decode(codes)), codes)


@needs_native
def test_c_helpers_equal_python_exhaustively():
    L = adiag._lib()
    for x in range(-32768, 32768, 3):
        assert L.ah_alaw_enc(x) == adiag.ALAW_ENC[x + 32768]
    for a in range(256):
        assert L.ah_alaw_dec(a) == adiag.ALAW_DEC[a]
    for e in list(range(0, 4096)) + [int(v) for v in np.random.default_rng(1).integers(0, 2 ** 23, 3000)]:
        assert L.ah_db10(e) == adiag.db10(e), e


def test_pool_arithmetic():
    assert adiag.pool_for_ms(1000) == 50 * 172 + 16
    for ms in (1000, 2000, 3000, 5000, 10000):
        assert adiag.capacity_ms(adiag.pool_for_ms(ms)) == ms
        assert adiag.capacity_ms(adiag.pool_for_ms(ms) - 1) < ms
    assert adiag.capacity_ms(adiag.pool_for_ms(30000)) == adiag.MAX_MS
    assert adiag.capacity_ms(adiag.pool_for_ms(1000) - 1) == 0           # under 1 s: memory unavailable
    # direct kinds: 3200 keeps 400 B/s, 1600 200 B/s, original 8,000 B/s
    assert adiag.pool_for_ms(10000, "3200") == 500 * 8 + 8
    assert adiag.pool_for_ms(10000, "1600") == 500 * 4 + 8
    assert adiag.pool_for_ms(1000, "original") == 8000
    assert adiag.capacity_ms(6144, "3200") == 10000 and adiag.capacity_ms(6144, "original") == 0
    assert adiag.capacity_ms(8192, "original") == 1000 and adiag.capacity_ms(8192, "compare") == 0
    if HAVE_NATIVE:
        L = adiag._lib()
        for n in list(range(0, 30000, 97)) + [8615, 8616, 17216, 86016, 200000]:
            for k, v in adiag.KINDS.items():
                assert L.ah_capacity_ms(n, v) == adiag.capacity_ms(n, k), (n, k)


# ------------------------------------------------------------------------------------------------ the flow
@pytest.mark.parametrize("engine", ENGINES)
def test_record_process_play(engine):
    raw, pcm = mic()
    t = adiag.run_take(adiag.make_engine(engine), raw, pcm, pool_len=adiag.pool_for_ms(5000))
    st = t.final
    assert st.state == "OFF" or st.state == "READY"
    assert st.rec_samples == 24000 and st.cap_samples == 40000 and st.err == "NONE"
    assert set(t.outputs) == {"original", "3200", "1600"}
    assert t.outputs["original"].size == 24000
    assert t.outputs["3200"].size == (150 + 2) * 160
    assert t.outputs["1600"].size == (150 + 3) * 160
    # original = A-law of the encoder input: within A-law's error of it
    o = t.outputs["original"].astype(np.int32)
    assert np.max(np.abs(o - pcm[:24000].astype(np.int32))) <= max(64, int(0.032 * np.abs(pcm).max()))
    # the codec outputs carry speech at about the input level (Codec 2 decodes near its input level)
    for m in ("3200", "1600"):
        y = t.outputs[m].astype(np.float64)
        lvl = 20 * np.log10(np.sqrt(np.mean(y ** 2)) / np.sqrt(np.mean(o.astype(float) ** 2)))
        assert -6 < lvl < 6, (m, lvl)
    # status went through the expected states, and progress was reported
    seen = [s.state for _, s in t.statuses]
    for want in ("RECORDING", "PROCESSING", "READY", "PLAYING"):
        assert want in seen
    rec = [s for k, s in t.statuses if k == "recording"]
    assert all(a.rec_samples <= b.rec_samples for a, b in zip(rec, rec[1:]))
    assert rec[-1].remaining_ms == (40000 - rec[-1].rec_samples) // 8


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("kind,blocks", [("3200", 150), ("1600", 150), ("1600", 151), ("original", 151)])
def test_direct_kinds(engine, kind, blocks):
    """Direct takes: one kind recorded (codec frames encoded live, or A-law), only its playback allowed."""
    raw, pcm = mic(seconds=3.2)
    n = blocks * 160
    t = adiag.run_take(adiag.make_engine(engine), raw[:n], pcm[:n], pool_len=adiag.pool_for_ms(10000, kind), kind=kind,
                       keep_every=1)
    st = t.final
    assert st.err == "NONE" and st.kind == kind and set(t.outputs) == {kind}
    rec = blocks + (blocks & 1) if kind == "1600" else (blocks & ~1 if kind == "original" else blocks)
    assert st.rec_samples == rec * 160
    want = {"original": rec * 160, "3200": (rec + 2) * 160, "1600": (rec + 3) * 160}[kind]
    assert t.outputs[kind].size == want
    # direct codec takes need no PROCESSING pass over the take: only the flush blocks
    procs = [s for k, s in t.statuses if k == "stopped"]
    assert procs[0].total in (0, 1, 2, 3)
    e = adiag.make_engine(engine)
    adiag.run_take(e, raw[:n], pcm[:n], pool_len=adiag.pool_for_ms(10000, kind), kind=kind, plays=(), exit_after=False)
    for other in {"original", "3200", "1600"} - {kind}:
        assert e.play_start(other) == -adiag.E_ARG
    e.exit()


@needs_native
@pytest.mark.parametrize("mode", [3200, 1600])
def test_native_direct_equals_lab_radio_fx(mode):
    """Live-encoded frames decode to exactly the lab's radio-fx run on the same PCM (no A-law in direct takes)."""
    from audiolab import codecs
    raw, pcm = mic()
    t = adiag.run_take(adiag.make_engine("native"), raw, pcm, pool_len=adiag.pool_for_ms(10000, str(mode)),
                       kind=str(mode))
    r = codecs.run_codec(pcm.astype(np.float64) / 32768, mode, "radio-fx", align=False).raw_decoded
    o = t.outputs[str(mode)]
    assert np.array_equal(o[:o.size - 160], r[:o.size - 160])


@pytest.mark.parametrize("engine", ENGINES)
def test_original_needs_no_codec(engine):
    raw, pcm = mic(seconds=1.2)
    t = adiag.run_take(adiag.make_engine(engine), raw, pcm, pool_len=adiag.pool_for_ms(2000, "original"),
                       kind="original", codec_ok=False)
    assert t.final.err == "NONE" and t.outputs["original"].size == 9600
    t = adiag.run_take(adiag.make_engine(engine), raw, pcm, pool_len=adiag.pool_for_ms(2000, "3200"),
                       kind="3200", codec_ok=False)
    assert t.final.err == "CODEC"


@needs_native
def test_native_matches_lab_radio_fx_path():
    """The candidate's 3200 and 1600 outputs equal the lab's radio-fx codec run on the same (A-law) input, except
    the last block (the candidate flushes the decoder one frame earlier)."""
    from audiolab import codecs
    raw, pcm = mic()
    t = adiag.run_take(adiag.make_engine("native"), raw, pcm)
    x = adiag.alaw_decode(adiag.alaw_encode(pcm)).astype(np.float64) / 32768
    for m in (3200, 1600):
        r = codecs.run_codec(x, m, "radio-fx", align=False).raw_decoded
        o = t.outputs[str(m)]
        n = o.size - 160
        assert np.array_equal(o[:n], r[:n]), m


@needs_native
def test_native_and_python_models_agree_on_everything_but_codec_audio():
    raw, pcm = mic(level_db=-46, seconds=2.5)
    pcm = pcm.copy()
    pcm[4000:4040] = 32767                                   # a clipped burst
    tn = adiag.run_take(adiag.make_engine("native"), raw, pcm, exit_after=False, keep_every=1)
    tp = adiag.run_take(adiag.make_engine("python"), raw, pcm, exit_after=False, keep_every=1)
    assert np.array_equal(tn.outputs["original"], tp.outputs["original"])
    assert [k for k, _ in tn.statuses] == [k for k, _ in tp.statuses]
    for (k, a), (_, b) in zip(tn.statuses, tp.statuses):
        da, dbb = a.as_dict(), b.as_dict()
        for f in ("state", "err", "rec_samples", "cap_samples", "pos", "total", "clip_samples", "raw_clip_samples",
                  "take_rms_db10", "take_peak_db10", "hold_db10"):
            assert da[f] == dbb[f], (k, f, da[f], dbb[f])
        if k in ("recording", "record_start", "stopped"):
            for f in ("peak_db10", "rms_db10", "raw_peak_db10", "warnings"):
                assert da[f] == dbb[f], (k, f)


@pytest.mark.parametrize("engine", ENGINES)
def test_monitor_levels_only_and_nothing_stored(engine):
    e = adiag.make_engine(engine)
    e.init(adiag.pool_for_ms(2000))
    assert e.monitor_start() == 0
    raw, pcm = mic(seconds=1)
    for i in range(0, pcm.size, 160):
        assert e.mic_block(raw[i:i + 160], pcm[i:i + 160]) == 1
    st = e.status()
    assert st.state == "MONITOR" and st.rec_samples == 0 and st.peak_db10 > -400
    assert not any(e.pool_bytes())                           # monitoring stores nothing
    assert e.play_start("original") < 0                      # and there is nothing to play
    assert e.record_stop() == 0 and e.status().state == "IDLE"
    e.exit()


# ------------------------------------------------------------------------------------------------ failure states
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("pool", [None, 0, 100, adiag.pool_for_ms(1000) - 1])
def test_memory_unavailable(engine, pool):
    e = adiag.make_engine(engine)
    e.init(pool)
    assert e.record_start(0) == -adiag.E_NO_MEMORY
    st = e.status()
    assert st.state == "ERROR" and st.err == "NO_MEMORY"
    assert e.mic_block(None, np.zeros(160, np.int16)) < 0
    e.cancel()
    assert e.status().state == "IDLE"
    assert e.monitor_start() == 0                            # monitoring needs no pool
    e.exit()


@pytest.mark.parametrize("engine", ENGINES)
def test_codec_unavailable(engine):
    e = adiag.make_engine(engine)
    e.init(adiag.pool_for_ms(3000), codec_ok=False)
    assert e.record_start(0) == -adiag.E_CODEC
    assert e.status().err == "CODEC"
    e.exit()


def test_codec_failure_at_processing_python(monkeypatch):
    from audiolab import codecs
    e = adiag.PyAdiag()
    e.init(adiag.pool_for_ms(2000))
    e.record_start(0)
    raw, pcm = mic(seconds=1)
    for i in range(0, pcm.size, 160):
        e.mic_block(raw[i:i + 160], pcm[i:i + 160])

    def boom(*a, **k):
        raise codecs.CodecError("simulated init failure")
    monkeypatch.setattr(codecs, "open_session", boom)
    assert e.record_stop() == -adiag.E_CODEC
    assert e.status().state == "ERROR" and not any(e.pool_bytes())
    e.exit()


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("blocks", [0, 1, 14])                 # 14 x 20 ms = 280 ms < 300 ms
def test_empty_recording(engine, blocks):
    e = adiag.make_engine(engine)
    e.init(adiag.pool_for_ms(3000))
    e.record_start(0)
    for _ in range(blocks):
        e.mic_block(None, np.full(160, 1000, np.int16))
    assert e.record_stop() == -adiag.E_EMPTY
    st = e.status()
    assert st.state == "ERROR" and st.err == "EMPTY"
    assert not any(e.pool_bytes())
    e.exit()


@pytest.mark.parametrize("engine", ENGINES)
def test_silence_and_clipping_warnings(engine):
    e = adiag.make_engine(engine)
    t = adiag.run_take(e, np.zeros(16000, np.int16), np.zeros(16000, np.int16), plays=())
    assert "silence" in t.final.warnings and "clipping" not in t.final.warnings
    raw, pcm = mic(seconds=2)
    pcm = pcm.copy()
    pcm[3000:3010] = -32768
    t = adiag.run_take(adiag.make_engine(engine), raw, pcm, plays=())
    assert "clipping" in t.final.warnings and t.final.clip_samples >= 10
    assert "silence" not in t.final.warnings


@pytest.mark.parametrize("engine", ENGINES)
def test_full_pool_stops_recording(engine):
    raw, pcm = mic(seconds=3)
    t = adiag.run_take(adiag.make_engine(engine), raw, pcm, pool_len=adiag.pool_for_ms(1000), plays=("original",))
    assert t.final.rec_samples == 8000 and "full" in t.final.warnings
    assert t.outputs["original"].size == 8000
    t = adiag.run_take(adiag.make_engine(engine), raw, pcm, pool_len=adiag.pool_for_ms(10000), max_ms=1500,
                       plays=())
    assert t.final.rec_samples == 1520 * 8                       # rounded up to whole 40 ms frames


@pytest.mark.parametrize("engine", ENGINES)
def test_invalid_calls_change_nothing(engine):
    e = adiag.make_engine(engine)
    e.init(adiag.pool_for_ms(2000))
    assert e.play_start("original") == -adiag.E_STATE
    assert e.play_start("9600") == -adiag.E_ARG
    assert e.process_step() == -adiag.E_STATE
    assert e.record_stop() == -adiag.E_STATE
    assert e.mic_block(None, np.zeros(160, np.int16)) == -adiag.E_STATE
    r, b = e.play_block()
    assert r < 0 and not b.any()                                 # no output outside PLAYING
    assert e.status().state == "IDLE"
    if engine == "native":
        assert e.mic_block(None, np.zeros(100, np.int16)) == -adiag.E_ARG
    e.exit()


# ------------------------------------------------------------------------------------------------ cancel, cleanup
@pytest.mark.parametrize("engine", ENGINES)
def test_cancel_in_every_state_and_wipe(engine):
    raw, pcm = mic(seconds=2)
    e = adiag.make_engine(engine)
    e.init(adiag.pool_for_ms(3000))
    # cancel while recording: the take is wiped
    e.record_start(0)
    for i in range(0, 8000, 160):
        e.mic_block(raw[i:i + 160], pcm[i:i + 160])
    assert any(e.pool_bytes())
    e.cancel()
    assert e.status().state == "IDLE" and not any(e.pool_bytes())
    # cancel while processing
    e.record_start(0)
    for i in range(0, 8000, 160):
        e.mic_block(raw[i:i + 160], pcm[i:i + 160])
    e.record_stop()
    e.process_step()
    e.cancel()
    assert e.status().state == "IDLE" and not any(e.pool_bytes())
    # cancel while playing keeps the take
    e.record_start(0)
    for i in range(0, 8000, 160):
        e.mic_block(raw[i:i + 160], pcm[i:i + 160])
    e.record_stop()
    while e.process_step() > 0:
        pass
    e.play_start("3200")
    e.play_block()
    e.cancel()
    assert e.status().state == "READY" and any(e.pool_bytes())
    assert e.play_start("1600") == 0
    e.exit()
    assert e.status().state == "OFF" and not any(e.pool_bytes())


@pytest.mark.parametrize("engine", ENGINES)
def test_repeated_cycles_no_growth(engine):
    """Repeated mode entry, recording, cancellation and playback: the state returns to the same place every time and
    the process does not grow (tracemalloc for the Python side; the C side has no heap by construction)."""
    import tracemalloc
    raw, pcm = mic(seconds=1.2, level_db=-52)
    e = adiag.make_engine(engine)
    tracemalloc.start()
    snap = None
    for cycle in range(40):
        e.init(adiag.pool_for_ms(2000))
        e.record_start(0)
        for i in range(0, pcm.size, 160):
            e.mic_block(raw[i:i + 160], pcm[i:i + 160])
        if cycle % 3 == 0:
            e.cancel()                                           # cancelled take
        else:
            e.record_stop()
            while e.process_step() > 0:
                pass
            e.play_start(["original", "3200", "1600"][cycle % 3])
            if cycle % 5 == 0:
                e.play_block()
                e.cancel()
            else:
                while e.play_block()[0] > 0:
                    pass
        e.exit()
        assert e.status().state == "OFF" and not any(e.pool_bytes())
        if cycle == 10:
            snap = tracemalloc.take_snapshot()
    end = tracemalloc.take_snapshot()
    tracemalloc.stop()
    grown = sum(s.size_diff for s in end.compare_to(snap, "filename") if s.size_diff > 0)
    assert grown < 64 * 1024, grown


@needs_native
def test_native_no_rss_growth():
    import resource
    raw, pcm = mic(seconds=1.0)
    e = adiag.NativeAdiag()
    for _ in range(30):
        adiag.run_take(e, raw, pcm, pool_len=adiag.pool_for_ms(1500))
    r0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    for _ in range(300):
        adiag.run_take(e, raw, pcm, pool_len=adiag.pool_for_ms(1500), keep_every=1000)
    r1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    assert r1 - r0 < 4096, (r0, r1)                              # KiB


# ------------------------------------------------------------------------------------------------ isolation
CC = shutil.which("cc") or shutil.which("gcc")
C2FX_INC = LAB.parents[1] / "research" / "codec2" / "_work" / "c2fx" / "include"
X1600 = LAB.parents[1] / "research" / "codec2" / "c2x1600"


def _compile(tmp_path, defs):
    obj = tmp_path / "adiag.o"
    cmd = [CC, "-c", "-O2", "-Wall", "-Wextra", "-Werror", *defs, f"-I{ADIAG_SRC}", f"-I{C2FX_INC}", f"-I{X1600}",
           str(ADIAG_SRC / "m17l_adiag.c"), "-o", str(obj)]
    subprocess.run(cmd, check=True, capture_output=True)
    nm = subprocess.run(["nm", str(obj)], check=True, capture_output=True, text=True).stdout
    return nm


@pytest.mark.skipif(not (CC and shutil.which("nm") and C2FX_INC.exists()), reason="needs cc, nm and fetched c2fx")
def test_switch_off_compiles_to_nothing(tmp_path):
    nm = _compile(tmp_path, [])
    assert [l for l in nm.splitlines() if l.strip()] == []
    nm = _compile(tmp_path, ["-DM17L_AUDIO_DIAG=0"])
    assert [l for l in nm.splitlines() if l.strip()] == []


@pytest.mark.skipif(not (CC and shutil.which("nm") and C2FX_INC.exists()), reason="needs cc, nm and fetched c2fx")
def test_no_transmit_path_and_no_heap(tmp_path):
    """The only external symbols of the candidate are the codec and memset/memcpy: no radio, PTT, modem, transmitter,
    channel, file, device, network or heap function can be called from it."""
    nm = _compile(tmp_path, ["-DM17L_AUDIO_DIAG=1"])
    undefined = sorted({l.split()[-1] for l in nm.splitlines() if l.strip().startswith("U ")})
    allowed = {"memset", "memcpy", "c2fx_encode", "c2fx_decode", "c2fx_dec_init", "c2fx_enc_init", "c2fx_dec_flush",
               "c2x1600_encode_half", "c2x1600_decode_half", "c2x1600_dec_init", "c2x1600_enc_init",
               "c2x1600_dec_flush", "__stack_chk_fail"}
    assert set(undefined) <= allowed, set(undefined) - allowed
    src = (ADIAG_SRC / "m17l_adiag.c").read_text()
    for word in ("ptt", "tx(", "transmit", "modem", "radio_", "malloc", "free(", "fopen", "serial", "socket"):
        assert word not in src.lower().replace("no transmission", ""), word


def test_python_model_has_no_device_access():
    """The simulator's code (not its comments) imports no device, network or process module and opens no file."""
    import ast
    for name in ("adiag.py", "rfdsp.py"):
        tree = ast.parse((LAB / "audiolab" / name).read_text())
        mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not mods & {"sounddevice", "serial", "socket", "urllib", "http", "subprocess", "requests", "pyaudio"}
        calls = {n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
                 for n in ast.walk(tree) if isinstance(n, ast.Call)}
        assert not calls & {"open", "urlopen", "connect", "Popen", "system"}, (name, calls & {"open"})


def test_no_firmware_profile_enables_the_switch():
    root = LAB.parents[1]
    for p in [root / "firmware" / "profiles.md", root / "firmware" / "scripts" / "build_profiles.sh",
              root / "firmware" / "lean" / "build_lean.sh"]:
        assert "M17L_AUDIO_DIAG" not in p.read_text() and "AUDIO_DIAG" not in p.read_text()
    assert not list((root / "firmware" / "overlays").glob("10[0-9][0-9]-*"))   # 1000-1009 reserved, none applied
