#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Software-only validation of the voice bridge and DATA ONLY on a Raspberry Pi (or any Linux PC).

No radio, no SDR, no Telegram, no network access, nothing transmitted. Writes a diagnostic zip that can be sent back.
Exit code 0 = every required check passed; 1 = something failed; 2 = a dependency is missing.

  python3 datavoice/pi/pi_check.py [--out DIR] [--quick] [--long]
"""
import argparse
import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import time
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (ROOT / "host/sdk/python", ROOT / "sdr", ROOT / "datavoice"):
    sys.path.insert(0, str(p))
os.environ.setdefault("M17LINK_LIB", str(ROOT / "build/core/libm17link.so"))

OK, FAIL, WARN, SKIP = "PASS", "FAIL", "WARN", "SKIP"


def read(path, default=""):
    try:
        return pathlib.Path(path).read_text().strip()
    except OSError:
        return default


def inspect() -> dict:
    mem = {l.split(":")[0]: l.split(":")[1].strip() for l in read("/proc/meminfo").splitlines() if ":" in l}
    temp = read("/sys/class/thermal/thermal_zone0/temp")
    return {"machine": platform.machine(), "system": platform.platform(), "python": platform.python_version(),
            "cpus": os.cpu_count(), "mem_total": mem.get("MemTotal"), "mem_available": mem.get("MemAvailable"),
            "cpu_model": next((l.split(":")[1].strip() for l in read("/proc/cpuinfo").splitlines()
                               if l.startswith(("Model name", "model name", "Model"))), ""),
            "temp_c": round(int(temp) / 1000, 1) if temp.isdigit() else None,
            "throttled": read("/sys/devices/platform/soc/soc:firmware/get_throttled") or None,
            "is_pi": "raspberry" in read("/proc/device-tree/model").lower()}


def check_deps() -> list[dict]:
    rows = []

    def add(name, status, detail, hint=""):
        rows.append({"check": name, "status": status, "detail": detail, "hint": hint})

    add("python >= 3.10", OK if sys.version_info >= (3, 10) else FAIL, platform.python_version(), "sudo apt install python3")
    tgt = platform.python_version().startswith("3.13") and platform.machine() in ("aarch64", "arm64")
    add("target platform: Debian 13 ARM64, Python 3.13.x", OK if tgt else WARN,
        f"{platform.machine()} python {platform.python_version()}",
        "validated target is Debian 13 (trixie) aarch64 with Python 3.13.5; other platforms are HOST_VERIFIED only")
    try:
        import numpy
        add("numpy", OK, numpy.__version__)
    except ImportError:
        add("numpy", FAIL, "missing", "sudo apt install python3-numpy")
    ff = shutil.which("ffmpeg")
    if ff:
        enc = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
        dec = subprocess.run([ff, "-hide_banner", "-decoders"], capture_output=True, text=True).stdout
        add("ffmpeg", OK, subprocess.run([ff, "-version"], capture_output=True, text=True).stdout.splitlines()[0])
        add("ffmpeg: Opus encoder", OK if " opus" in enc or "libopus" in enc else FAIL,
            "libopus" if "libopus" in enc else ("native opus (experimental)" if " opus" in enc else "none"),
            "sudo apt install ffmpeg libopus0")
        add("ffmpeg: Opus decoder", OK if "opus" in dec else FAIL, "ok" if "opus" in dec else "none")
    else:
        add("ffmpeg", FAIL, "missing", "sudo apt install ffmpeg")
    try:
        from m17link.voice_msg import Codec2
        c = Codec2()
        add("libcodec2", OK if c.available else FAIL, c.path or c.problem, "sudo apt install libcodec2-1.2")
        if c.available:
            add("codec2 frame geometry", OK if c.geometry(3200) == (160, 8) and c.geometry(1600) == (320, 8) else FAIL,
                f"3200={c.geometry(3200)} 1600={c.geometry(1600)} (samples, bytes)")
    except Exception as e:  # noqa: BLE001
        add("libcodec2", FAIL, str(e))
    add("m17link core library", OK if pathlib.Path(os.environ["M17LINK_LIB"]).exists() else FAIL,
        os.environ["M17LINK_LIB"], "cmake -S . -B build && cmake --build build -j4")
    add("C compiler (for the DATA ONLY C layer)", OK if shutil.which("gcc") else WARN, shutil.which("gcc") or "missing",
        "sudo apt install build-essential")
    return rows


def step(report, name, fn):
    t0 = time.perf_counter()
    try:
        r = fn()
        status = r.pop("_status", OK) if isinstance(r, dict) else OK
        report[name] = {"status": status, "seconds": round(time.perf_counter() - t0, 1), "result": r}
    except Exception as e:  # noqa: BLE001
        report[name] = {"status": FAIL, "seconds": round(time.perf_counter() - t0, 1), "error": f"{type(e).__name__}: {e}"}
    print(f"  [{report[name]['status']:4}] {name} ({report[name]['seconds']} s)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="dv_pi_report")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--long", action="store_true", help="also run the 30 s clip and a 60 s soak")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    env = inspect()
    print(f"M17Link voice + DATA ONLY validation (software only)  {env['machine']}  {env['cpu_model']}")
    deps = check_deps()
    for d in deps:
        print(f"  [{d['status']:4}] {d['check']}: {d['detail']}" + (f"   -> {d['hint']}" if d["status"] == FAIL and d["hint"] else ""))
    if any(d["status"] == FAIL for d in deps):
        (out / "env.json").write_text(json.dumps({"env": env, "deps": deps}, indent=1))
        print("\nA required dependency is missing. Fix the lines marked FAIL and run again.")
        return 2
    from m17link_dv import audio, harness
    from m17link_dv.dataonly import throughput
    rep: dict = {}
    print("\nChecks:")
    step(rep, "audio conversion (WAV/OGG <-> PCM)", lambda: _audio())
    step(rep, "A  PCM -> Codec 2 -> PCM", lambda: harness.path_a(3))
    step(rep, "B  M17 payload framing + loss handling", lambda: _b(harness))
    step(rep, "C  synthetic M17 voice IQ -> receiver", lambda: _c(harness, a.quick))
    step(rep, "D  OGG -> M17 -> IQ -> OGG (gateway path)", lambda: harness.path_d(3 if a.quick else 5))
    step(rep, "E  golden vectors bit-exact over IQ", lambda: _e(harness))
    step(rep, "F  radio fixed-point decoder", lambda: _f(harness))
    step(rep, "recording lengths 1/5/10/15 s", lambda: {str(d): harness.duration_case(d) for d in (1, 5, 10, 15)})
    if a.long:
        step(rep, "recording length 30 s", lambda: {"30": harness.duration_case(30)})
        step(rep, "60 s soak (repeated 5 s conversions)", lambda: _soak(harness, 60))
    step(rep, "end-to-end chains + impairments (synthetic IQ)", _e2e)
    step(rep, "DATA ONLY loopback (C layer, lossy sim channel)", _dataonly)
    step(rep, "DATA ONLY simulated throughput", lambda: {"rows": throughput.campaign(losses=(0.0, 0.02), sizes=(20, 400, 1000), runs=10)})
    summary = {"env": env, "deps": deps, "checks": rep, "when": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    bad = [k for k, v in rep.items() if v["status"] == FAIL]
    summary["verdict"] = "PASS" if not bad else "FAIL"
    summary["label"] = ("PI_VERIFIED (software only, synthetic data)" if env["is_pi"] and not bad
                        else "HOST_VERIFIED (not a Raspberry Pi)" if not bad else "FAILED")
    (out / "report.json").write_text(json.dumps(summary, indent=1, default=str))
    zpath = out.with_suffix(".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in out.iterdir():
            z.write(f, f.name)
    print(f"\nResult: {summary['verdict']}  [{summary['label']}]\nDiagnostic file: {zpath}")
    return 0 if not bad else 1


def _audio():
    import numpy as np
    from m17link_dv import audio, harness
    pcm = harness.fixture_pcm(2)
    ogg = audio.pcm_to_ogg_opus(pcm)
    back = audio.decode_to_pcm(ogg)
    wav = audio.decode_to_pcm(audio.pcm_to_wav(pcm))
    ok = abs(len(back) - len(pcm)) < 800 and np.array_equal(wav, pcm)
    return {"_status": OK if ok else FAIL, "ogg_bytes": len(ogg), "samples_in": len(pcm), "samples_back": len(back)}


def _b(h):
    r = h.path_b(3)
    ok = r["bits_equal_one_shot_encoder"] and r["scenarios"]["two_missing"]["stats"]["lost"] == 2
    r["_status"] = OK if ok else FAIL
    return r


def _c(h, quick):
    r = h.path_c(2, cnrs=(None, 14) if quick else (None, 20, 14, 10))
    r["_status"] = OK if r["rows"]["clean"]["frames"]["bit_exact"] == r["rows"]["clean"]["frames"]["sent"] else FAIL
    return r


def _e(h):
    r = h.path_e()
    r["_status"] = OK if all(v.get("bit_exact_all") for v in r["rows"].values() if "skipped" not in v) else FAIL
    return r


def _e2e(h=None):
    from m17link_dv import e2e
    rows = {"telegram_to_decoded_3200": e2e.telegram_to_decoded(2.0, 3200, 25.0),
            "ptt_to_telegram_3200": e2e.ptt_to_telegram(2.0, 3200, 25.0),
            "turnaround_100ms": e2e.turnaround(0.1, 1.0),
            "cfo_3000Hz": e2e.impaired(e2e.clip_payloads(2.0), 3200, _imp(cfo_hz=3000.0))}
    ok = (rows["telegram_to_decoded_3200"]["exact"] == rows["telegram_to_decoded_3200"]["sent"]
          and rows["ptt_to_telegram_3200"]["exact"] == rows["ptt_to_telegram_3200"]["sent"]
          and rows["turnaround_100ms"]["streams"] == 2 and rows["cfo_3000Hz"]["wrong"] == 0)
    return {**rows, "_status": OK if ok else FAIL}


def _imp(**kw):
    from m17link_sdr import channel
    return channel.Impairments(cnr_db=25.0, **kw)


def _f(h):
    r = h.path_f(3)
    if "blocked" in r:
        r["_status"] = SKIP          # optional: needs tools/audio-lab/build_native.sh (downloads pinned sources)
    return r


def _soak(h, seconds):
    t0, n = time.time(), 0
    rss0 = h._rss_mb()
    while time.time() - t0 < seconds:
        h.duration_case(5)
        n += 1
    return {"iterations": n, "rss_start_mb": rss0, "rss_end_mb": h._rss_mb(), "_status": OK if h._rss_mb() < rss0 + 60 else WARN}


def _dataonly():
    import random
    import threading
    from m17link import apl as A, bearer as B
    from m17link_dv import cnode
    x, y = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(loss=0.15, duplicate=0.05, seed=2), mtu=200)
    x.open(), y.open()
    ea = A.Endpoint(x, "N0CALL", seed=1, ack_timeout=0.2, max_retries=40)
    rx, got, stop = cnode.CRx(), [], threading.Event()

    def pump():
        while not stop.is_set():
            d = y.receive(0.05)
            if d:
                r, ack, msg = rx.packet(1, int(time.monotonic() * 1000) & 0xFFFFFFFF, d.payload)
                if msg is not None:
                    got.append(msg)
                if ack:
                    y.submit("N0CALL", ack)
    th = threading.Thread(target=pump, daemon=True)
    th.start()
    data = random.Random(7).randbytes(1000)
    t0 = time.time()
    m = ea.send("AB1CD", data)
    done = m.wait(60)
    stop.set(), th.join(1), ea.close(), x.close(), y.close()
    frames_ok = cnode.do_frames(data) == B.stream_frame_payloads(data)
    ok = done and got == [data] and frames_ok
    return {"_status": OK if ok else FAIL, "delivered_exactly_once": got == [data], "seconds": round(time.time() - t0, 2),
            "datagram_framing_equals_python": frames_ok, "state": str(m.state)}


if __name__ == "__main__":
    sys.exit(main())
