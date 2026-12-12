#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link host self-test: the Windows validation kit's step 8, and what CI runs on a Windows runner.

No radio, no SDR, no network, no transmission: every signal is SYNTHETIC, generated here by M17Link's own encoder or
read from the synthetic recordings. Each check prints PASS, FAIL or SKIP with what was expected; the last line is the
verdict. Works from the Windows package (bin\\m17link.exe) and from a source checkout (build/tools/cli/m17link).

    python m17link_selftest.py [--recordings DIR] [--onair PKG] [--out DIR] [--json report.json] [--no-studio]

Exit 0: every check PASS (SKIPs are listed). Exit 1: at least one FAIL.
"""
import argparse
import csv
import glob
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))


def find_root() -> tuple[str, str]:
    """(root, layout): 'package' when bin/ holds the CLI next to tools/, else 'repo'."""
    for up in (os.path.join(HERE, ".."), os.path.join(HERE, "..", "..")):
        r = os.path.abspath(up)
        if os.path.isfile(os.path.join(r, "bin", "m17link.exe")) or os.path.isfile(os.path.join(r, "bin", "m17link")):
            return r, "package"
        if os.path.isfile(os.path.join(r, "CMakeLists.txt")):
            return r, "repo"
    return os.path.abspath(os.path.join(HERE, "..")), "package"


ROOT, LAYOUT = find_root()


def first(*cands):
    return next((c for c in cands if c and os.path.exists(c)), None)


EXE = ".exe" if os.name == "nt" else ""
CLI = first(os.path.join(ROOT, "bin", "m17link" + EXE),
            os.path.join(ROOT, "build", "tools", "cli", "m17link" + EXE),
            os.path.join(ROOT, "build", "tools", "cli", "Release", "m17link" + EXE))
ANALYZER = first(os.path.join(ROOT, "tools", "analyzer", "m17analyze.py"))
KISS = first(os.path.join(ROOT, "tools", "m17kiss.py"), os.path.join(ROOT, "tools", "diagnostics", "m17kiss.py"))
ONAIR_CHECK = first(os.path.join(ROOT, "tools", "onair", "check_onairplugin.py"))
SDK = first(os.path.join(ROOT, "sdk", "python"), os.path.join(ROOT, "host", "sdk", "python"))
STUDIO = first(os.path.join(ROOT, "studio"))

results: list[dict] = []


def report(name: str, status: str, expected: str, got: str = "") -> None:
    results.append({"check": name, "status": status, "expected": expected, "got": got})
    print(f"{status:<5} {name}\n      expected: {expected}" + (f"\n      got:      {got}" if got else ""), flush=True)


def run(cmd: list, timeout=300) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (SDK, STUDIO, env.get("PYTHONPATH")) if p)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def tone_wav(path: str, seconds=2.0) -> None:
    """8 kHz mono 16-bit: a vowel-like sound with a slowly moving pitch, so Codec 2 has something voiced to code."""
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        fr = bytearray()
        for i in range(int(8000 * seconds)):
            t = i / 8000
            f0 = 120 + 30 * math.sin(2 * math.pi * 0.5 * t)
            s = sum(math.sin(2 * math.pi * k * f0 * t) / k for k in (1, 2, 3, 5)) * 6000 * (0.6 + 0.4 * math.sin(2 * math.pi * 3 * t))
            fr += struct.pack("<h", max(-32767, min(32767, int(s))))
        w.writeframes(bytes(fr))


def wav_stats(path: str) -> tuple[float, float]:
    """(seconds, RMS) of a 16-bit mono WAV; (0, 0) if unreadable."""
    try:
        with wave.open(path) as w:
            n, rate = w.getnframes(), w.getframerate()
            data = w.readframes(n)
        s = struct.unpack(f"<{len(data) // 2}h", data)
        return n / rate, math.sqrt(sum(x * x for x in s) / max(1, len(s)))
    except (OSError, wave.Error, struct.error):
        return 0.0, 0.0


def analyze(path: str, out: str, extra=()) -> tuple[dict | None, str]:
    """The analyzer as an operator runs it (m17analyze.bat): JSONL, CSV and payloads; returns (result, error)."""
    os.makedirs(out, exist_ok=True)
    p = run([sys.executable, ANALYZER, path, "--jsonl", os.path.join(out, "events.jsonl"),
             "--csv", os.path.join(out, "transmissions.csv"), "--payload-dir", os.path.join(out, "payloads"), *extra])
    if p.returncode != 0:
        return None, (p.stderr or p.stdout).strip()[-400:]
    try:
        rows = list(csv.DictReader(open(os.path.join(out, "transmissions.csv"), newline="")))
        events = [json.loads(line) for line in open(os.path.join(out, "events.jsonl")) if line.strip()]
    except (OSError, ValueError) as e:
        return None, f"exports unreadable: {e}"
    return {"rows": rows, "events": events, "payloads": sorted(os.listdir(os.path.join(out, "payloads")))
            if os.path.isdir(os.path.join(out, "payloads")) else []}, ""


# expected content of the synthetic recordings (captures/synthetic/MANIFEST.md)
RECORDINGS = {
    "m17_packet_sms_48k": ("packet", 1), "m17_packet_sms_240k": ("packet", 1),
    "m17_voice_3200_48k": ("voice 3200", 150), "m17_voice_3200_240k": ("voice 3200", 150),
    "m17_voice_3200_cnr8_48k": ("voice 3200", 150), "m17_voice_data_1600_48k": ("voice+data 1600", 150),
    "m17_stream_data_48k": ("data stream", 100), "m17_bert_48k": ("BERT", 0), "m17_bert_240k": ("BERT", 0),
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--recordings", help="folder with the synthetic SigMF recordings (default: recordings/ or "
                                         "build/recordings when present)")
    ap.add_argument("--onair", help="the .onairplugin package (default: onair/*.onairplugin or build/packages)")
    ap.add_argument("--onair-installed", action="store_true",
                    help="also compare the package with OnAir's installed copy for this user")
    ap.add_argument("--out", help="folder for the exports (default: a new temporary folder)")
    ap.add_argument("--json", help="write the results here as JSON")
    ap.add_argument("--no-studio", action="store_true", help="skip the Studio check (no PySide6)")
    a = ap.parse_args(argv)
    out = a.out or tempfile.mkdtemp(prefix="m17link-selftest-")
    os.makedirs(out, exist_ok=True)
    print(f"M17Link host self-test ({LAYOUT} layout, {ROOT}); exports in {out}\nSYNTHETIC signals only: no radio, "
          f"no SDR, nothing is transmitted.\n", flush=True)

    # 1. the CLI and Codec 2
    if not CLI:
        report("CLI present", "FAIL", "bin\\m17link.exe (package) or build/tools/cli/m17link (source)", "not found")
        info = {}
    else:
        p = run([CLI, "info"])
        try:
            info = json.loads(p.stdout)
        except ValueError:
            info = {}
        report("CLI runs (m17link info)", "PASS" if info.get("m17link") else "FAIL",
               '{"m17link": "<version>", "spec": "2.2.0", ...}', p.stdout.strip() or p.stderr.strip())
        report("Codec 2 runtime loaded by the CLI", "PASS" if info.get("codec2") else "FAIL",
               '"codec2": true (libcodec2.dll next to m17link.exe in the package)', str(info.get("codec2")))

    # 2. voice 3200: synthetic speech-like WAV -> M17 IQ -> decode -> WAV
    if CLI:
        src, iq, back = (os.path.join(out, n) for n in ("voice_in.wav", "voice_3200.cf32", "voice_3200_decoded.wav"))
        tone_wav(src)
        g = run([CLI, "gen", "--mode", "voice", "--codec", "3200", "--voice-wav", src, "--format", "cf32",
                 "--rate", "48000", "--out", iq])
        d = run([CLI, "decode", "--in", iq, "--format", "cf32", "--rate", "48000", "--wav", back, "--json", "none"])
        secs, rms = wav_stats(back)
        ok = g.returncode == 0 and d.returncode == 0 and secs > 1.5 and rms > 100
        report("Voice 3200: generate, decode and write audio", "PASS" if ok else "FAIL",
               "a WAV of about 2 s of audible (non-silent) speech-like sound",
               f"{secs:.2f} s, RMS {rms:.0f}" + ("" if ok else f"; {(g.stderr + d.stderr).strip()[-300:]}"))

    # 3. packet: text in, text out
    if CLI and ANALYZER:
        iq = os.path.join(out, "packet.cf32")
        text = "M17Link self-test packet"
        g = run([CLI, "gen", "--mode", "packet", "--text", text, "--format", "cf32", "--rate", "48000", "--out", iq])
        r, err = analyze(iq, os.path.join(out, "packet"), ("--datatype", "cf32_le", "--rate", "48000"))
        rows = (r or {}).get("rows", [])
        ok = g.returncode == 0 and r is not None and len(rows) == 1 and rows[0]["mode"] == "packet" and \
            rows[0]["text"] == text and rows[0]["packet_crc_fail"] == "0"
        report("Packet payload decoded and inspected", "PASS" if ok else "FAIL",
               f'one packet transmission, CRC OK, text "{text}", payload file written',
               err or (f'{len(rows)} transmission(s): ' + "; ".join(f'{x["mode"]} "{x["text"]}" crc_fail {x["packet_crc_fail"]}' for x in rows)))

    # 4. voice + data 1600 at the same time
    if CLI and ANALYZER:
        src, iq = os.path.join(out, "voice_in.wav"), os.path.join(out, "voice_data_1600.cf32")
        g = run([CLI, "gen", "--mode", "voice-data", "--codec", "1600", "--voice-wav", src, "--format", "cf32",
                 "--rate", "48000", "--out", iq])
        r, err = analyze(iq, os.path.join(out, "voice_data"), ("--datatype", "cf32_le", "--rate", "48000"))
        rows, pl = (r or {}).get("rows", []), (r or {}).get("payloads", [])
        wavs = [x for x in pl if x.endswith(".wav")]
        secs, rms = wav_stats(os.path.join(out, "voice_data", "payloads", wavs[0])) if wavs else (0, 0)
        ok = g.returncode == 0 and len(rows) == 1 and rows[0]["mode"] == "voice+data 1600" and \
            any(x.endswith("_data.bin") for x in pl) and secs > 1.5 and rms > 100
        report("Voice + data (1600) at the same time", "PASS" if ok else "FAIL",
               "one voice+data 1600 transmission: a data .bin and an audible WAV from the same frames",
               err or f'{[x["mode"] for x in rows]}, payload files {pl}, audio {secs:.2f} s RMS {rms:.0f}')

    # 5. the exports
    if ANALYZER:
        jl, cv = os.path.join(out, "packet", "events.jsonl"), os.path.join(out, "packet", "transmissions.csv")
        ok = os.path.isfile(jl) and os.path.isfile(cv)
        try:
            ok = ok and all(isinstance(json.loads(x), dict) for x in open(jl) if x.strip()) and \
                list(csv.reader(open(cv)))[0][:3] == ["n", "source", "start_s"]
        except (OSError, ValueError, IndexError):
            ok = False
        report("JSONL and CSV export", "PASS" if ok else "FAIL",
               "events.jsonl: one JSON object per line; transmissions.csv: header n,source,start_s,...", f"{jl}, {cv}")

    # 6. the synthetic recordings
    rec = a.recordings or first(os.path.join(ROOT, "recordings"), os.path.join(ROOT, "build", "recordings"),
                                os.path.join(ROOT, "..", "recordings"))
    metas = sorted(glob.glob(os.path.join(rec, "*.sigmf-meta"))) if rec else []
    if not metas:
        report("Synthetic recordings decode as listed", "SKIP", "the recordings/ folder of the release",
               "no recordings found (pass --recordings DIR)")
    for m in metas:
        name = os.path.basename(m)[: -len(".sigmf-meta")]
        if name not in RECORDINGS:
            continue
        mode, frames = RECORDINGS[name]
        r, err = analyze(m, os.path.join(out, "rec", name))
        rows = (r or {}).get("rows", [])
        if mode == "BERT":
            ok = len(rows) == 1 and rows[0]["mode"] == "BERT" and int(rows[0]["frames"]) >= 99 and \
                int(rows[0]["bert_bits"]) > 0 and rows[0]["bert_errors"] == "0"
            got = err or "; ".join(f'{x["mode"]} frames {x["frames"]} bits {x["bert_bits"]} errors {x["bert_errors"]}' for x in rows)
        else:
            ok = len(rows) == 1 and rows[0]["mode"] == mode and rows[0]["source"] == "SYNTHETIC" and \
                (mode == "packet" or int(rows[0]["frames"]) == frames)
            got = err or "; ".join(f'{x["source"]} {x["mode"]} frames {x["frames"]}' for x in rows) or "nothing decoded"
        report(f"Recording {name}", "PASS" if ok else "FAIL",
               f"SYNTHETIC, {mode}" + ("" if mode == "packet" else ", 100 frames, 0 bit errors" if mode == "BERT" else f", {frames} frames"), got)

    # 7. the OnAir plugin package (and, optionally, OnAir's installed copy)
    pkg = a.onair or first(*sorted(glob.glob(os.path.join(ROOT, "onair", "*.onairplugin"))),
                           *sorted(glob.glob(os.path.join(ROOT, "build", "packages", "*.onairplugin"))),
                           *sorted(glob.glob(os.path.join(ROOT, "..", "onair", "*.onairplugin"))))
    if not (pkg and ONAIR_CHECK):
        report("OnAir plugin package", "SKIP", "onair\\m17link-m17-<ver>.onairplugin", "package or checker not found")
    else:
        cmd = [sys.executable, ONAIR_CHECK, pkg] + (["--find-installed"] if a.onair_installed else [])
        p = run(cmd)
        report("OnAir plugin package" + (" and its installed copy" if a.onair_installed else ""),
               "PASS" if p.returncode == 0 else "FAIL",
               "valid by OnAir 4.3.0's install rules; Windows DLL exports only onair_plugin_entry; Codec 2 with its "
               "licence" + ("; installed copy identical" if a.onair_installed else ""), p.stdout.strip().replace("\n", "; "))

    # 8. KISS client against the simulated TNC
    if KISS:
        p = run([sys.executable, KISS, "--sim", "selftest"])
        report("KISS client against the simulated TNC", "PASS" if p.returncode == 0 and "PASS" in p.stdout else "FAIL",
               "SIMULATION selftest: PASS", (p.stdout + p.stderr).strip().splitlines()[-1] if (p.stdout + p.stderr).strip() else "")

    # 9. Studio, headless
    if a.no_studio:
        report("Studio (SDR research tab)", "SKIP", "--no-studio given")
    else:
        try:
            import PySide6  # noqa: F401
            have_qt = True
        except ImportError:
            have_qt = False
        voice = first(os.path.join(out, "voice_data_1600.cf32"))
        target = first(*(m for m in metas if "voice_data_1600" in m)) or voice
        if not have_qt:
            report("Studio (SDR research tab)", "SKIP", "PySide6 installed (py -3 -m pip install PySide6)", "PySide6 missing")
        elif not target:
            report("Studio (SDR research tab)", "SKIP", "a voice+data recording to open", "none")
        else:
            extra = [] if target.endswith(".sigmf-meta") else []
            p = run([sys.executable, "-m", "m17link_studio", "--selftest", target, "--out", os.path.join(out, "studio"),
                     *extra], timeout=180)
            lines = [x for x in p.stdout.splitlines() if x.startswith(("PASS", "FAIL"))]
            report("Studio opens, analyzes, decodes voice and exports (offscreen)",
                   "PASS" if p.returncode == 0 and lines and all(x.startswith("PASS") for x in lines) else "FAIL",
                   "three PASS lines from m17link_studio --selftest", "; ".join(lines) or (p.stderr.strip()[-300:]))

    fails = [r for r in results if r["status"] == "FAIL"]
    skips = [r for r in results if r["status"] == "SKIP"]
    verdict = "PASS" if not fails else "FAIL"
    print(f"\nRESULT: {verdict}: {sum(r['status'] == 'PASS' for r in results)} passed, {len(fails)} failed, "
          f"{len(skips)} skipped (SYNTHETIC host test, not a hardware result)")
    if a.json:
        json.dump({"label": "SYNTHETIC host self-test, not a hardware result", "layout": LAYOUT, "verdict": verdict,
                   "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "results": results}, open(a.json, "w"), indent=1)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
