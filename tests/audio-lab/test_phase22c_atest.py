# SPDX-License-Identifier: MIT
"""Phase 22C: the on-device Audio Test (firmware/apps/m17l_atest.c, overlay 1300) and the engine additions it uses
(PCM16 kind, 1600 play options). HOST, SYNTHETIC.

No microphone, speaker, radio, serial port or network. The C tests run the glue with a fake integrator that behaves
as the firmware overlay does; the "microphone" is generated in the test."""
import os
import re
import shutil
import sys
import subprocess
from pathlib import Path

import numpy as np
import pytest

from audiolab import adiag, corpus, rfdsp

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "tools" / "audio-lab"
SELFTEST = ROOT / "tests" / "audio-selftest"
APPS = ROOT / "firmware" / "apps"
ADIAG_SRC = LAB / "native" / "adiag"
C2 = Path(os.environ.get("C2R_WORK", ROOT / "research" / "codec2" / "_work")) / "c2fx"
X1600 = ROOT / "research" / "codec2" / "c2x1600"
CC = shutil.which(os.environ.get("CC", "cc")) or shutil.which("gcc")
HAVE_NATIVE = adiag.native_path() is not None
ENGINES = (["native"] if HAVE_NATIVE else []) + ["python"]
HAVE_C = bool(CC and shutil.which("nm") and (C2 / "include" / "c2fx.h").exists())
needs_c = pytest.mark.skipif(not HAVE_C, reason="needs cc, nm and fetched c2fx (research/codec2/fetch.sh)")
needs_native = pytest.mark.skipif(not HAVE_NATIVE, reason="native backend not built")


def mic(level_db=-30.0, seconds=2.0, seed=11):
    s = corpus.synth_speech(seconds, level_db=level_db, seed=seed)
    raw = np.clip(np.round(s * 32768) + 2750, -32768, 32767).astype(np.int16)
    pcm, _ = rfdsp.m17_tx_chain(raw, rfdsp.m17_gain_q8())
    return raw[:pcm.size], pcm


def play(eng, what, flags=0):
    assert eng.play_start(what, flags) == 0
    out = []
    while True:
        r, b = eng.play_block()
        if r <= 0:
            break
        out.append(b)
    return np.concatenate(out) if out else np.zeros(0, np.int16)


# ------------------------------------------------------------------------------------------------ engine additions
@pytest.mark.parametrize("engine", ENGINES)
def test_pcm16_is_bit_exact_and_twice_the_size_of_alaw(engine):
    raw, pcm = mic(seconds=1.6)
    t = adiag.run_take(adiag.make_engine(engine), raw, pcm, pool_len=adiag.pool_for_ms(4000, "pcm16"), kind="pcm16",
                       keep_every=1)
    assert t.final.err == "NONE" and set(t.outputs) == {"original"}
    o = t.outputs["original"]
    assert np.array_equal(o, pcm[:o.size])                      # no companding: the encoder input itself
    # in the same pool, PCM16 holds half the A-law duration (2 bytes a sample against 1)
    pool = 8192
    assert adiag.capacity_ms(pool, "pcm16") * 2 <= adiag.capacity_ms(pool, "original") + 40
    assert adiag.capacity_ms(pool, "pcm16") < 1000 <= adiag.capacity_ms(pool, "original")


@pytest.mark.parametrize("engine", ENGINES)
def test_play_options_are_1600_only_and_exclusive(engine):
    raw, pcm = mic(seconds=1.2)
    e = adiag.make_engine(engine)
    adiag.run_take(e, raw, pcm, pool_len=adiag.pool_for_ms(4000, "1600"), kind="1600", plays=(), exit_after=False)
    assert e.play_start("1600", adiag.PF_SKIP_FIRST | adiag.PF_NEUTRAL_FIRST) == -adiag.E_ARG
    assert e.play_start("1600", 0x04) == -adiag.E_ARG
    plain = play(e, "1600")
    skip = play(e, "1600", adiag.PF_SKIP_FIRST)
    neutral = play(e, "1600", adiag.PF_NEUTRAL_FIRST)
    assert plain.size == skip.size == neutral.size
    assert not np.any(skip[:320])                               # the first 40 ms frame plays as silence
    if engine == "native":
        # the radio's fixed-point decoder is deterministic: both options change the first 40 ms, and after it only
        # leave small residuals of the decoder's memory (the Python model's codec audio is not repeatable, so its
        # samples are not compared)
        assert np.array_equal(play(e, "1600"), plain)
        for alt in (skip, neutral):
            assert np.max(np.abs(plain[640:].astype(int) - alt[640:])) < 500
    e.exit()


@needs_native
def test_play_options_native_and_python_agree_on_skip():
    """Frame 0 silent in both engines; the length and the state sequence agree (codec audio itself may differ)."""
    raw, pcm = mic(seconds=1.2)
    outs = {}
    for name in ("native", "python"):
        e = adiag.make_engine(name)
        adiag.run_take(e, raw, pcm, pool_len=adiag.pool_for_ms(4000, "1600"), kind="1600", plays=(), exit_after=False)
        outs[name] = play(e, "1600", adiag.PF_SKIP_FIRST)
        assert e.status().state == "READY"
        e.exit()
    assert outs["native"].size == outs["python"].size
    assert not np.any(outs["native"][:320]) and not np.any(outs["python"][:320])


def test_neutral_frame_is_the_encoders_silence_frame():
    assert adiag.NEUTRAL_1600 == bytes([0, 0, 0, 0, 0x25, 0x75, 0xDD, 0xF2])
    src = (ADIAG_SRC / "m17l_adiag.c").read_text()
    assert re.search(r"0x25,\s*0x75,\s*0xdd,\s*0xf2", src, re.I)


# ------------------------------------------------------------------------------------------------ the glue in C
def _build(tmp_path, level, *extra):
    out = tmp_path / f"l{level}"
    r = subprocess.run(["sh", str(SELFTEST / "build.sh"), str(out), str(level), *extra], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    return Path(r.stdout.strip().splitlines()[-1])


def _run(exe, *args, timeout=600):
    r = subprocess.run([str(exe), *map(str, args)], capture_output=True, text=True, timeout=timeout)
    assert r.returncode == 0, (r.stdout[-3000:], r.stderr[-3000:])
    m = re.search(r"(\d+) checks, 0 failed", r.stdout)
    assert m and int(m.group(1)) > 0, r.stdout[-2000:]
    return r.stdout


@needs_c
@pytest.mark.parametrize("level", [1, 2, 3])
def test_glue_host_tests_every_level(tmp_path, level):
    out = _run(_build(tmp_path, level), 1000 if level == 3 else 100)
    if level >= 2:
        assert "cycles" in out


@needs_c
@pytest.mark.parametrize("level", [1, 3])
def test_glue_fuzz(tmp_path, level):
    out = _run(_build(tmp_path, level), "fuzz", 22, 120)
    seen = dict(re.findall(r"(\w+)=(\d+)", out.split("steps per state:")[1].splitlines()[0]))
    for s in ("idle", "acquiring", "meter", "error"):
        assert int(seen[s]) > 0, s
    if level == 3:
        for s in ("recording", "recorded", "playing", "stopping"):
            assert int(seen[s]) > 0, s


@needs_c
def test_glue_under_asan_and_ubsan(tmp_path):
    exe = _build(tmp_path, 3, "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                 "-fno-omit-frame-pointer")
    assert "__asan" in subprocess.run(["nm", str(exe)], capture_output=True, text=True).stdout
    _run(exe, 1000, timeout=1200)
    _run(exe, "fuzz", 5, 60, timeout=1200)


@needs_c
def test_glue_in_the_shared_block(tmp_path):
    """FP3 (CONFIG_M17LINK_SHARED_POOL): the recording pool is a block that one owner at a time holds"""
    exe = _build(tmp_path, 3, "-DM17L_SHARED_POOL=8192u")
    _run(exe, 300)
    _run(exe, "fuzz", 31, 60)
    r = subprocess.run([str(exe.parent / "pool_test")], capture_output=True, text=True)
    assert r.returncode == 0 and "m17l_pool: ok" in r.stdout, r.stdout


def _compile(tmp_path, src, defs):
    obj = tmp_path / (Path(src).stem + "".join(d.replace("=", "_").strip("-") for d in defs) + ".o")
    inc = [f"-I{ADIAG_SRC}", f"-I{APPS}", f"-I{C2 / 'include'}", f"-I{X1600}"]
    subprocess.run([CC, "-std=c11", "-c", "-O2", "-Wall", "-Wextra", "-Werror", *defs, *inc, str(src), "-o", str(obj)],
                   check=True, capture_output=True)
    nm = subprocess.run(["nm", str(obj)], check=True, capture_output=True, text=True).stdout
    return [ln.split() for ln in nm.splitlines() if ln.strip()]


@needs_c
def test_level_0_compiles_to_nothing(tmp_path):
    assert _compile(tmp_path, APPS / "m17l_atest.c", []) == []
    assert _compile(tmp_path, APPS / "m17l_atest.c", ["-DM17L_ATEST_LEVEL=0"]) == []


@needs_c
@pytest.mark.parametrize("level", [1, 2, 3])
def test_glue_reaches_no_radio_heap_file_or_network(tmp_path, level):
    """The glue calls only the engine and memset/memcpy. The audio path, the codec and the microphone route reach
    it through the integrator's ops table, which the overlay fills with the local diagnostic route only."""
    defs = [f"-DM17L_ATEST_LEVEL={level}"] + (["-DM17L_AUDIO_DIAG=1"] if level >= 2 else [])
    syms = _compile(tmp_path, APPS / "m17l_atest.c", defs)
    undefined = {s[-1] for s in syms if s[0] == "U"}
    bad = {u for u in undefined if not (u.startswith("m17l_adiag_") or u in ("memset", "memcpy", "__stack_chk_fail"))}
    assert not bad, bad
    if level == 1:
        assert not any(u.startswith("m17l_adiag_") for u in undefined)
    # code only: the comments name PTT and calls as what preempts the test
    src = re.sub(r"/\*.*?\*/|//[^\n]*", "", (APPS / "m17l_atest.c").read_text(), flags=re.S).lower()
    for word in ("ptt", "transmit(", "malloc", "fopen", "socket", "serial", "flash_write", "settings_save"):
        assert word not in src, word


# ------------------------------------------------------------------------------------------------ build integration
def test_overlay_defaults_off_and_no_profile_turns_it_on():
    ov = (ROOT / "firmware" / "overlays" / "1300-m17link-audio-test.patch").read_text()
    assert "+CONFIG_M17LINK_AUDIO_TEST ?= 0" in ov
    assert re.search(r"^\+#define CONFIG_M17LINK_AUDIO_TEST\s+0\b", ov, re.M)
    assert "upstream.lock" not in ov
    for p in (ROOT / "firmware" / "profiles.md", ROOT / "firmware" / "lean" / "build_lean.sh"):
        assert "AUDIO_TEST" not in p.read_text(), p
    # Phase 27A (Preview 1 RC1, owner-specified): m17link-preview (and the post-RC1 m17link-preview-next derived from
    # it), and only it, turns the Audio Test on (level 3,
    # 8192 B pool). Every other profile stays without it: one line of build_profiles.sh names it, inside the
    # m17link-preview case, and every profile's --vars but m17link-preview's is free of it
    bp = (ROOT / "firmware" / "scripts" / "build_profiles.sh").read_text()
    hits = [ln for ln in bp.splitlines() if "AUDIO_TEST" in ln and not ln.lstrip().startswith("#")]
    # FP3.1: m17link-dedicated is m17link-engineering with the Audio Test turned off again: the one other line, and it only removes
    assert len(hits) == 2 and "M17LINK_PREVIEW_RC1" in hits[0] and "s/CONFIG_M17LINK_AUDIO_TEST=3/CONFIG_M17LINK_AUDIO_TEST=0/" in hits[1], hits
    names = set(re.findall(r"^\t([a-z0-9][a-z0-9-]*)\)", bp, re.M))
    assert "m17link-preview" in names and len(names) > 10
    for name in sorted(names):
        v = subprocess.run(["sh", str(ROOT / "firmware" / "scripts" / "build_profiles.sh"), "--vars", name],
                           capture_output=True, text=True).stdout
        # m17link-preview-next is the RC1 Preview plus post-RC1 fixes (tests/preview checks it adds only those)
        # m17link-preview-rc21 is m17link-preview-reliable-roles plus RC2.1 (tests/preview checks it adds only that)
        assert ("CONFIG_M17LINK_AUDIO_TEST=3" in v) == (name in ("m17link-preview", "m17link-preview-next", "m17link-preview-reliable", "m17link-preview-reliable-dataonly", "m17link-preview-reliable-roles", "m17link-preview-rc21", "m17link-rc23-telemetry", "m17link-rc23-field", "m17link-rc23-c2",
                                                  "m17link-rc23-c4", "m17link-preview-rc2-fp2", "m17link-preview-rc2-fp21", "m17link-fp3-base", "m17link-fp3-hd-lab-ref", "m17link-fp3-hd-lab", "m17link-fp3-full", "m17link-engineering")), name
    files = set(re.findall(r"^diff --git a/(\S+)", ov, re.M))
    # the overlay touches only what the Audio Test needs: no profile, no codec or limiter default, no upstream pin
    assert not {f for f in files if "miclimit" in f or "c2fx" in f or f.startswith("config/profiles")}
    # production codec and limiter defaults stay as they are: the overlay defines neither
    assert not re.search(r"^\+#define (M17_VOICE_CODEC_DB|MICLIMIT_\w+|M17_TX_HPF_\w+)", ov, re.M)


def test_overlay_never_encodes_for_the_air_in_the_diagnostic_route():
    """The diagnostic branch of the voice block feeds the speaker only: no tx_block, no encoder, no frame queue."""
    ov = (ROOT / "firmware" / "overlays" / "1300-m17link-audio-test.patch").read_text()
    m = re.search(r"\+static bool diag_block\(.*?\n\+}\n", ov, re.S)
    assert m, "diag_block not found in the overlay"
    body = m.group(0)
    for word in ("tx_block", "c2fx_encode", "tx_enc", "m17_engine", "queue", "ptt"):
        assert word not in body, word


# ------------------------------------------------------------------------------------------------ offline reproduction
@pytest.mark.parametrize("engine", ENGINES)
def test_offline_reproduction_follows_the_radio_pool(tmp_path, engine):
    from audiolab import atest_offline as ao
    raw, pcm = ao.source_synthetic("male", 2.0)
    rep = ao.reproduce(raw, pcm, tmp_path, pool=ao.RADIO_POOL, engine=engine, name="t")
    m = {r["mode"]: r for r in rep["modes"]}
    assert rep["label"] == "HOST/SIMULATION"
    assert m["original_pcm16"]["capacity_ms"] == 0 and m["original_pcm16"]["err"] == "NO_MEMORY"
    assert m["original_alaw"]["recorded_ms"] == 1000 and m["original_alaw"]["truncated"]
    for k in ("c3200", "c1600", "c1600_fix"):
        assert m[k]["capacity_ms"] == 10000 and m[k]["recorded_ms"] == 2000 and not m[k]["truncated"]
        assert (tmp_path / m[k]["wav"]).exists()
    assert (tmp_path / "t_report.json").exists()


@needs_native
def test_offline_silence_shows_the_1600_click_and_its_fix():
    from audiolab import atest_offline as ao
    raw = np.full(16000, 2750, dtype=np.int16)
    pcm, _ = rfdsp.m17_tx_chain(raw, rfdsp.m17_gain_q8())
    rep = ao.reproduce(raw[:pcm.size], pcm, None, pool=65536, engine="native", modes=("c1600", "c1600_fix"))
    m = {r["mode"]: r for r in rep["modes"]}
    assert m["c1600"]["out_peak_dbfs"] > -36                 # the start-up click (about -30.7 dBFS)
    assert m["c1600_fix"]["out_peak_dbfs"] < -45             # gone with the neutral frame


def test_cli_atest_writes_wavs_and_a_report(tmp_path):
    from audiolab import cli
    assert cli.main(["atest", "--seconds", "1.5", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "synthetic_male_report.json").exists()
    assert len(list(tmp_path.glob("synthetic_male_*.wav"))) >= 3
    assert cli.main(["atest", "--pool", "1000", "--out", str(tmp_path)]) == 2


def test_committed_comparison_matches_the_generator():
    r = subprocess.run([sys.executable, str(LAB / "scripts" / "make_phase22c_audio.py"), "--check"],
                       capture_output=True, text=True)
    if not HAVE_NATIVE:
        pytest.skip("the committed results come from the native engine")
    assert r.returncode == 0, r.stderr


def test_committed_dashboard_matches_the_generator():
    r = subprocess.run([sys.executable, str(LAB / "scripts" / "make_phase22c_dashboard.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
