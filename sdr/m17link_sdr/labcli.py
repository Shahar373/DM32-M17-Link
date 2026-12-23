# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SDR modem lab commands for ``python -m m17link_sdr``. RECEIVE ONLY: none of them transmits, keys a radio or opens
a transmit buffer; hw-inspect reads a device and never calls its TX path.

  doctor              dependencies, native library, Codec 2, package copies, optional hardware modules (read-only)
  hw-inspect          read-only Pluto inspection (identity, capabilities, configuration problems); --fake for none
  compat-check        independent M17 reference encoder vs the C core, bit for bit (CRC vectors, LSF, packet, stream)
  loopback            one text through encoder -> IQ -> channel -> receiver; exact payload check
  impairment-test     a sweep (SNR, CFO, ...) for baseline and/or modem receivers -> CSV, JSON, plots
  voice-loopback      Codec 2 -> M17 stream -> IQ -> receiver -> Codec 2 (golden vectors or synthetic speech)
  analyze             offline TX waveform analysis (generated, or a SigMF/raw file)
  make-fixture        write a SYNTHETIC SigMF IQ fixture for offline lab analysis
  replay              decode a SigMF/raw recording deterministically (realtime / accelerated / fast)
  hd-decode           HD LIVE voice and HD DATA in a recording (EXPERIMENTAL, research only)
  calibration-report  frequency offset from a recording (M17 sync residual or a CW tone) -> profile JSON
  calibration-aggregate  several recordings of one device -> robust median, spread, outliers -> optional profile
  calibration-sign-check  before/after measurements around a temporary correction -> SIGN_OK / SIGN_INVERTED
  calibration-show    a stored profile and the session settings it suggests (printed, never applied)
  modem-bench         receiver throughput / real-time backlog on this machine
  endurance           long continuous synthetic run with interval reports

Exit codes: 0 success; 1 the check ran and failed (a mismatch, a missed payload); 2 usage or input error;
3 a dependency is missing.
"""
from __future__ import annotations

import json
import pathlib
import sys

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_DEP = 0, 1, 2, 3


def _out(a, doc, human) -> None:
    if getattr(a, "json", False):
        print(json.dumps(doc, indent=1, ensure_ascii=False, default=str))
    else:
        human(doc)


def _rate(s: str) -> float:
    s = s.lower().replace("_", "")
    m = 1.0
    if s.endswith("m"):
        s, m = s[:-1], 1e6
    elif s.endswith("k"):
        s, m = s[:-1], 1e3
    return float(s) * m


# ---- doctor ------------------------------------------------------------------------------------------------------------
def cmd_doctor(a) -> int:
    import importlib.util
    import platform

    from . import provenance
    d = {"python": platform.python_version(), "platform": platform.platform(), "package": provenance(), "checks": []}

    def chk(name, ok, detail="", required=True):
        d["checks"].append({"name": name, "ok": bool(ok), "required": required, "detail": detail})

    try:
        import numpy as np
        chk("numpy", True, np.__version__)
    except ImportError as e:
        chk("numpy", False, str(e))
    try:
        from m17link import core
        chk("m17link SDK + libm17link", True, str(core._find_lib()))
    except Exception as e:  # noqa: BLE001
        chk("m17link SDK + libm17link", False, f"{e} (build: cmake -S . -B build && cmake --build build "
                                               f"--target m17link_core, or set M17LINK_LIB)")
    try:
        from m17link import voice_msg
        c = voice_msg.Codec2()
        chk("libcodec2 (voice)", c.available, c.path or c.problem, required=False)
    except Exception as e:  # noqa: BLE001
        chk("libcodec2 (voice)", False, str(e), required=False)
    for mod, why in (("adi", "pyadi-iio: Pluto RX/TX"), ("iio", "pylibiio: Pluto discovery"),
                     ("SoapySDR", "SoapySDR: --source soapy"), ("matplotlib", "plots"), ("psutil", "benchmarks")):
        ok = importlib.util.find_spec(mod) is not None
        chk(mod, ok, why if ok else f"not installed ({why})", required=False)
    others = d["package"]["other_copies_on_sys_path"]
    chk("single m17link_sdr copy", not others, "; ".join(others) or d["package"]["path"], required=False)
    bad = [c for c in d["checks"] if c["required"] and not c["ok"]]

    def human(doc):
        print(f"m17link_sdr {doc['package']['version']} at {doc['package']['path']}  (Python {doc['python']})")
        for c in doc["checks"]:
            mark = "OK " if c["ok"] else ("ERR" if c["required"] else "-- ")
            print(f"  [{mark}] {c['name']}: {c['detail']}")
        print("Nothing was transmitted; no device was configured.")
    _out(a, d, human)
    return EXIT_DEP if bad else EXIT_OK


# ---- hw-inspect -----------------------------------------------------------------------------------------------------------
def cmd_hw_inspect(a) -> int:
    from .hw import pluto
    try:
        rep = pluto.inspect_report(a.uri, fake=a.fake, rx_seconds=a.rx_seconds)
    except pluto.HwUnavailable as e:
        rep = {"ok": False, "error": str(e), "hint": "pip install pyadi-iio pylibiio (and libiio), or use --fake"}
        _out(a, rep, lambda d: print(f"{d['error']}\n  {d['hint']}"))
        return EXIT_DEP
    except Exception as e:  # noqa: BLE001
        rep = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        _out(a, rep, lambda d: print(d["error"]))
        return EXIT_FAIL

    def human(d):
        print(json.dumps(d, indent=1, ensure_ascii=False, default=str))
    _out(a, rep, human)
    return EXIT_OK


# ---- compat-check -------------------------------------------------------------------------------------------------------
def compat_check() -> dict:
    import ctypes as C

    import numpy as np
    from m17link import core

    from . import m17ref as R
    res = []

    def add(name, ok, detail=""):
        res.append({"check": name, "ok": bool(ok), "detail": detail})

    for data, want in R.CRC_VECTORS:
        add(f"CRC-16 {data[:12]!r}", R.crc16(data) == want == core.crc16(data), hex(want))
    for d12 in (0, 1, 0x800, 0xABC, 0xFFF):
        add(f"Golay(24,12) {d12:#05x}", R.golay24(d12) == core.lib.m17_golay24_encode(d12))
    for cs in ("4Z5ABC", "N0CALL", "4X1-2/A.", "M17LINK"):
        add(f"callsign {cs}", R.callsign_encode(cs) == core.addr_encode(cs))
    src = R.callsign_encode("4Z5ABC")
    for type_ in (0x0000, 0x0005, 0x0007 | (3 << 7)):
        lsf = R.lsf(0xFFFFFFFFFFFF, src, type_)
        fr, _ = core.encode_lsf(lsf)
        add(f"LSF frame TYPE={type_:#06x}", np.array_equal(np.array(core.bits_to_symbols(fr), np.int8),
                                                          R.lsf_frame(lsf)))
    lsf = R.lsf(0xFFFFFFFFFFFF, src, 0)
    for text in ("הכול תקין", "HELLO FROM PLUTO", "X" * 21, "X" * 22, "ש" * 410):
        data = b"\x05" + text.encode() + b"\x00"
        n = (len(data) // 25 + 6) * 192
        syms = (C.c_int8 * n)()
        k = core.lib.m17_tx_packet_symbols(core.buf(lsf), core.buf(data), len(data), syms, n)
        ref = R.packet_transmission(lsf, data)
        add(f"packet transmission ({len(data)} B)", k == len(ref) and np.array_equal(np.array(syms[:k]), ref),
            f"{k} symbols")
    lsfv = R.lsf(0xFFFFFFFFFFFF, src, 0x0005)
    for nf in (1, 6, 7, 50):
        pay = bytes((i * 7 + 3) & 0xFF for i in range(16 * nf))
        st = (C.c_int8 * ((nf + 3) * 192))()
        k = core.lib.m17_tx_stream_symbols(core.buf(lsfv), core.buf(pay), nf, st, (nf + 3) * 192)
        ref = R.stream_transmission(lsfv, pay, nf)
        add(f"stream transmission ({nf} frames)", k == len(ref) and np.array_equal(np.array(st[:k]), ref))
    return {"label": "HOST", "reference": "sdr/m17link_sdr/m17ref.py (written from the M17 specification)",
            "implementation": "M17Link Core (core/src)", "checks": res, "passed": sum(r["ok"] for r in res),
            "failed": sum(not r["ok"] for r in res)}


def cmd_compat_check(a) -> int:
    rep = compat_check()

    def human(d):
        for r in d["checks"]:
            print(f"  [{'OK ' if r['ok'] else 'ERR'}] {r['check']} {r['detail']}")
        print(f"{d['passed']} passed, {d['failed']} failed ({d['label']}: reference encoder vs C core)")
    _out(a, rep, human)
    return EXIT_FAIL if rep["failed"] else EXIT_OK


# ---- loopback / impairment-test -------------------------------------------------------------------------------------------
def _imp(a):
    from . import channel
    return channel.Impairments(cnr_db=a.cnr_db, cfo_hz=a.cfo_hz, sro_ppm=a.sro_ppm,
                               dc=complex(a.dc) if a.dc else 0j, fading_hz=a.fading_hz)


def cmd_loopback(a) -> int:
    from . import sweep, testsig
    texts = [testsig.CORPUS.get(t, t) for t in (a.text or ["he_short", "en_short", "mixed"])]
    tr = testsig.build(texts, rate=_rate(a.rate), offset_hz=a.offset, seed=a.seed)
    rows = []
    for r in a.receiver:
        res, proc = sweep.run_trial(r, tr, _imp(a), a.seed, a.chunking if a.chunking == "variable" else int(a.chunking))
        rows.append({"receiver": r} | res | {"proc_s": round(proc, 3)})
    doc = {"label": "SYNTHETIC", "texts": texts, "impairments": _imp(a).to_dict(), "results": rows}
    ok = all(r["decoded_ok"] == r["expected"] and r["wrong_payload"] == 0 for r in rows)

    def human(d):
        for r in d["results"]:
            print(f"  {r['receiver']:9s} exact {r['decoded_ok']}/{r['expected']}  wrong {r['wrong_payload']}  "
                  f"crc_fail {r['crc_fail']}  sync {r['sync_time_ms']} ms  ({r['proc_s']} s)")
        print("SYNTHETIC: nothing transmitted.")
    _out(a, doc, human)
    return EXIT_OK if ok else EXIT_FAIL


PRESETS = {
    "quick": [("cnr", "cnr_db", [5, 6, 7, 8, 10, 15], {}), ("cfo_cnr8", "cfo_hz", [0, 2000, 3600, 5000, 7000],
                                                                {"cnr_db": 8})],
    "standard": [
        ("cnr", "cnr_db", [4, 5, 6, 7, 8, 9, 10, 12, 15, 20], {}),
        ("cfo_cnr8", "cfo_hz", [-7000, -5000, -3600, -2000, 0, 2000, 3600, 5000, 7000], {"cnr_db": 8}),
        ("cfo_cnr20", "cfo_hz", [0, 3600, 6000, 7500], {"cnr_db": 20}),
        ("sro_ppm", "sro_ppm", [-1000, -200, 0, 200, 1000], {"cnr_db": 10}),
        ("fading_hz", "fading_hz", [1, 5, 20, 50], {"cnr_db": 15}),
        ("dc", "dc", [0j, 0.05 + 0.05j, 0.3 + 0j], {"cnr_db": 10}),
        ("iq_amp_db", "iq_amp_db", [0, 1, 3], {"cnr_db": 10, "iq_phase_deg": 5}),
        ("clip", "clip", [1.0, 0.1, 0.03], {"cnr_db": 20, "gain_db": 10}),
    ],
}


def cmd_impairment_test(a) -> int:
    from . import sweep
    out = pathlib.Path(a.output)
    sws = []
    for name, param, values, base in PRESETS[a.preset]:
        sw = sweep.Sweep(name, param, values, base=base, trials=a.trials, rate=_rate(a.rate), offset_hz=a.offset,
                         texts=a.text or ["mixed"])
        sws.append(sw)

    def prog(s):
        if not a.json:
            print(f"  {s['sweep']:10s} {str(s['value']):>12s} {s['receiver']:9s} {s['success_rate']:.3f} "
                  f"[{s['ci95'][0]:.3f},{s['ci95'][1]:.3f}] n={s['transmissions']} wrong={s['wrong_payload']}",
                  flush=True)
    rows, summary = sweep.run(sws, a.receiver, base_seed=a.seed, progress=prog)
    meta = {"preset": a.preset, "trials": a.trials, "seed": a.seed, "rate": _rate(a.rate), "offset_hz": a.offset,
            "receivers": a.receiver, "command": " ".join(sys.argv)}
    sweep.write(out, rows, summary, meta)
    plots = sweep.plot(out, summary) if not a.no_plots else []
    wrong = sum(s["wrong_payload"] for s in summary)
    doc = {"output": str(out), "plots": plots, "wrong_payloads": wrong, "points": len(summary)}
    _out(a, doc, lambda d: print(f"wrote {d['output']} ({d['points']} points, plots: {', '.join(d['plots']) or '-'}); "
                                 f"wrong payloads accepted: {d['wrong_payloads']}"))
    return EXIT_FAIL if wrong else EXIT_OK


# ---- voice ----------------------------------------------------------------------------------------------------------------
def cmd_voice_loopback(a) -> int:
    from . import voice
    rows = []
    if a.golden:
        for mode in a.mode:
            bits = voice.golden_codec_bits(mode)
            if bits is None:
                rows.append({"mode": mode, "skipped": "no golden vector file"})
                continue
            r = voice.loopback(bits, mode, imp=_imp(a), seed=a.seed, rate=_rate(a.rate), offset_hz=a.offset)
            rows.append({k: v for k, v in r.items() if k not in ("codec_out", "codec_in")} | {"source": "golden"})
    else:
        for mode in a.mode:
            for s in a.seconds:
                rows.append({"mode": mode} | voice.pcm_loopback(s, mode, imp=_imp(a), seed=a.seed, rate=_rate(a.rate),
                                                                 offset_hz=a.offset) | {"source": "synthetic speech"})
    doc = {"label": "SYNTHETIC", "impairments": _imp(a).to_dict(), "results": rows}
    if any("skipped" in r for r in rows) and all("skipped" in r for r in rows):
        _out(a, doc, lambda d: print(d))
        return EXIT_DEP
    ok = all(r.get("frames_bit_exact") == r.get("frames_sent") for r in rows if "skipped" not in r)

    def human(d):
        for r in d["results"]:
            if "skipped" in r:
                print(f"  {r.get('mode')}: skipped ({r['skipped']})")
                continue
            print(f"  {r['mode']} {r.get('pcm_seconds', '')}{'s ' if r.get('pcm_seconds') else ''}{r['source']}: "
                  f"frames {r.get('frames_bit_exact')}/{r['frames_sent']} bit-exact, missing "
                  f"{r.get('frames_missing')}, untrusted {r.get('frames_untrusted')}, concealed {r.get('concealed')}")
        print("SYNTHETIC: Codec 2 framing + M17 + IQ loopback; not physical radio interoperability.")
    _out(a, doc, human)
    return EXIT_OK if ok else EXIT_FAIL


# ---- waveform -------------------------------------------------------------------------------------------------------------
def cmd_analyze(a) -> int:
    from . import modem_tx, waveform
    if a.file:
        try:
            z, meta = waveform.read_fixture(a.file)
        except Exception as e:  # noqa: BLE001
            print(f"cannot read {a.file}: {e}", file=sys.stderr)
            return EXIT_USAGE
        rate = float(meta.get("global", {}).get("core:sample_rate") or _rate(a.rate))
        label = "SYNTHETIC" if meta.get("global", {}).get("m17link:synthetic") else "FILE_REPLAY"
        syms = None
    else:
        tx = modem_tx.M17Transmitter(_rate(a.rate), 0.0, ramp_ms=a.ramp_ms)
        b = tx.sms("4Z5ABC", "@ALL", a.text)
        z, rate, label = b.iq, b.rate, "SYNTHETIC"
        syms = waveform.sms_symbols(a.text)
    if a.psd:
        if not a.file:
            print("--psd needs --file (a recording)", file=sys.stderr)
            return EXIT_USAGE
        rep = psd_report(z, rate, a.offset, label)
        _out(a, rep, lambda d: print(json.dumps(d, indent=1, ensure_ascii=False, default=str)))
        return EXIT_OK
    rep = waveform.analyze_iq(z, rate, a.offset if a.file else 0.0, syms, label=label)
    if a.plot:
        waveform.plot(z, rate, a.plot, a.offset if a.file else 0.0, syms)
        rep["plot"] = a.plot
    _out(a, rep, lambda d: print(json.dumps(d, indent=1, ensure_ascii=False, default=str)))
    return EXIT_OK


def psd_report(z, rate: float, offset_hz: float, label: str) -> dict:
    """Receiver-chain check on a recording (SDR-PL-04): is the floor flat across the channel, how does it compare
    with its surroundings, and where is the DC spike. Relative dB only."""
    import numpy as np

    from . import waveform
    f, p = waveform.welch_psd(z, rate, res_hz=100.0)
    db = 10 * np.log10(p + 1e-30)
    rel = f - offset_hz
    k = max(1, int(round(1000.0 / (f[1] - f[0]))))           # 1 kHz smoothing
    sm = np.convolve(db, np.ones(k) / k, mode="same")
    ch = np.abs(rel) <= 6_000
    near = (np.abs(rel) > 8_000) & (np.abs(rel) <= 30_000)
    floor_all = float(np.median(db))
    dc = np.abs(f) <= 2 * (f[1] - f[0])
    return {"label": label, "rate_hz": rate, "offset_hz": offset_hz, "resolution_hz": round(float(f[1] - f[0]), 1),
            "channel_flatness_db": round(float(sm[ch].max() - sm[ch].min()), 2) if ch.any() else None,
            "channel_minus_surroundings_db": round(float(np.median(db[ch]) - np.median(db[near])), 2)
            if ch.any() and near.any() else None,
            "channel_minus_band_median_db": round(float(np.median(db[ch]) - floor_all), 2) if ch.any() else None,
            "dc_spike_above_floor_db": round(float(db[dc].max() - floor_all), 2) if dc.any() else None,
            "dc_distance_from_channel_hz": abs(offset_hz),
            "note": "relative dB of the recording (no absolute power). On a terminated input the channel should match "
                    "its surroundings within about 1 dB; a slope means the analog filter edge is near the channel"}


def cmd_make_fixture(a) -> int:
    from . import waveform
    p = waveform.make_fixture(a.path, a.text, a.kind, _rate(a.rate), a.offset)
    print(f"wrote {p['meta']} + {p['data']}, {p['samples']} samples (SYNTHETIC; offline analysis / authorised lab use only; nothing transmitted)")
    return EXIT_OK


# ---- replay / calibration ---------------------------------------------------------------------------------------------------
def _recording(path: str) -> str:
    """Accept a SigMF stem (``capture`` for ``capture.sigmf-meta``) as well as a full path."""
    p = pathlib.Path(path)
    if not p.exists():
        for ext in (".sigmf-meta", ".sigmf-data"):
            if p.with_name(p.name + ext).exists():
                return str(p.with_name(p.name + ext))
    return path


def _missing(e) -> int:
    print(f"cannot read recording: {e}", file=sys.stderr)
    return EXIT_USAGE


def cmd_replay(a) -> int:
    from . import replay
    from .sources import SourceError
    try:
        rep = replay.replay_decode(_recording(a.path), a.receiver, mode=a.mode, factor=a.factor,
                                   chunk=a.chunk if a.chunk == "variable" else int(a.chunk), seed=a.seed)
    except (FileNotFoundError, SourceError) as e:
        return _missing(e)

    def human(d):
        for m in d.get("messages", []):
            print(f"  {m.get('src')} -> {m.get('dst')}: {m.get('text')}")
        print(f"{len(d.get('messages', []))} message(s), label {d.get('label')}")
    _out(a, rep, human)
    return EXIT_OK


def cmd_hd_decode(a) -> int:
    from . import hd
    from .sources import SourceError
    try:
        rep = hd.decode_recording(_recording(a.path), a.offset, save_dir=a.save_dir or "",
                                  on_event=None if a.json else lambda e: print(json.dumps(e, ensure_ascii=False, default=str), flush=True))
    except (FileNotFoundError, SourceError, ValueError) as e:
        return _missing(e)
    _out(a, rep, lambda d: print(f"{sum(v for k, v in d['counts'].items() if k.startswith('HD_'))} HD event(s), label {d['label']}, EXPERIMENTAL"))
    return EXIT_OK


def cmd_calibration_report(a) -> int:
    from . import calibration
    from .sources import SourceError
    try:
        rep = calibration.analyze_recording(_recording(a.path), method=a.method, offset_hz=a.offset,
                                            expected_hz=a.expected_hz)
    except (FileNotFoundError, SourceError) as e:
        return _missing(e)
    if a.save_profile:
        prof = calibration.profile_from_report(rep, device_model=a.model, serial=a.serial, direction=a.direction)
        path = calibration.CalibrationStore(a.save_profile).save(prof)
        rep["profile_saved"] = str(path)
    _out(a, rep, lambda d: print(json.dumps(d, indent=1, ensure_ascii=False, default=str)))
    return EXIT_OK


def cmd_calibration_aggregate(a) -> int:
    from . import calibration
    from .sources import SourceError
    reports, meas = [], []
    for path in a.paths:
        try:
            rep = calibration.analyze_recording(_recording(path), method=a.method, offset_hz=a.offset,
                                                expected_hz=a.expected_hz)
        except (FileNotFoundError, SourceError) as e:
            return _missing(e)
        est = rep["estimate"]
        reports.append({"recording": path, "label": rep["label"], "error_hz": est.get("error_hz"),
                        "uncertainty_hz": est.get("uncertainty_hz"), "centre_hz": rep.get("centre_hz")})
        if est.get("error_hz") is not None:
            meas.append(calibration.Measurement(est["error_hz"], est.get("uncertainty_hz") or 0.0,
                                                int(est.get("n", 1) or 1), est.get("method", a.method)))
    agg = calibration.aggregate(meas, max_spread_hz=a.max_spread_hz)
    labels = {r["label"] for r in reports}
    doc = {"label": "FILE_REPLAY" if labels - {"SYNTHETIC"} else "SYNTHETIC", "serial": a.serial,
           "direction": a.direction, "recordings": reports, "aggregate": agg}
    if a.save:
        if not agg["consistent"]:
            doc["profile_saved"] = None
            doc["not_saved_because"] = agg["reason"]
        else:
            centres = [r["centre_hz"] for r in reports if r["centre_hz"]]
            prof = calibration.CalibrationProfile(
                device_model=a.model, serial=a.serial, reference_frequency_hz=float(sorted(centres)[len(centres) // 2]) if centres else None,
                method=a.method, n_measurements=agg["n_used"], label=doc["label"],
                notes=f"aggregate of {agg['n_used']} recordings, spread {agg['spread_hz']} Hz",
                **{f"{a.direction}_error_hz": agg["error_hz"], f"{a.direction}_uncertainty_hz": agg["uncertainty_hz"]})
            store = calibration.CalibrationStore(a.dir or calibration.default_store_dir())
            doc["profile_saved"] = str(store.save(prof))
            doc["suggested"] = calibration.suggested_settings(prof)
    _out(a, doc, lambda d: print(json.dumps(d, indent=1, ensure_ascii=False, default=str)))
    return EXIT_OK if agg["consistent"] else EXIT_FAIL


def cmd_calibration_sign_check(a) -> int:
    from . import calibration
    r = calibration.verify_sign(a.before, a.after, a.correction, tolerance_hz=a.tolerance)
    _out(a, r, lambda d: print(f"{d['verdict']}: {d['reason']}"))
    return EXIT_OK if r["verdict"] == "SIGN_OK" else EXIT_FAIL


def cmd_calibration_show(a) -> int:
    from . import calibration
    store = calibration.CalibrationStore(a.dir or calibration.default_store_dir())
    if not a.serial:
        doc = {"dir": str(store.dir), "serials": store.list()}
        _out(a, doc, lambda d: print(f"{d['dir']}: {', '.join(d['serials']) or '(no profiles)'}"))
        return EXIT_OK
    prof = store.load(a.serial)
    if prof is None:
        print(f"no profile for {a.serial!r} in {store.dir}", file=sys.stderr)
        return EXIT_USAGE
    doc = {"profile": prof.to_dict(), "suggested": calibration.suggested_settings(prof)}
    _out(a, doc, lambda d: print(json.dumps(d, indent=1, ensure_ascii=False, default=str)))
    return EXIT_OK


# ---- performance ----------------------------------------------------------------------------------------------------------
def cmd_modem_bench(a) -> int:
    from . import bench
    doc = bench.run([_rate(r) for r in a.rate], a.seconds, a.receiver, a.mode)

    def human(d):
        print(d["label"])
        for r in d["results"]:
            if r["mode"] == "throughput":
                print(f"  {r['rate']:>10.0f} S/s {r['receiver']:9s} {r['x_realtime']:>6}x real time, "
                      f"{r['cpu_share_at_realtime_percent']}% of one core at real time, block p95 "
                      f"{r['latency_ms_p95']} ms p99 {r['latency_ms_p99']} ms, peak RSS {r['peak_rss_mb']} MB")
            else:
                print(f"  {r['rate']:>10.0f} S/s {r['receiver']:9s} backlog max {r['max_backlog_blocks']} blocks, "
                      f"dropped {r['dropped_samples']} samples, arrival->done p99 {r['arrival_to_done_ms_p99']} ms")
    _out(a, doc, human)
    if a.output:
        pathlib.Path(a.output).write_text(json.dumps(doc, indent=1, default=str), encoding="utf-8")
    return EXIT_OK


def cmd_endurance(a) -> int:
    from . import endurance

    def prog(iv):
        if not a.json:
            print(json.dumps(iv), flush=True)
    rep = endurance.run(a.seconds, _rate(a.rate), a.offset, seed=a.seed, report_every_s=a.report_every,
                        realtime=a.realtime, progress=prog)
    if a.output:
        endurance.save(a.output, rep)
    _out(a, rep, lambda d: print(json.dumps({k: v for k, v in d.items() if k != "intervals"}, indent=1,
                                            ensure_ascii=False, default=str)))
    # a miss can be the channel (low-CNR segments are part of the mix); a false or damaged acceptance never is
    bad = rep["false_detections"] or rep["accepted_damaged_count"]
    return EXIT_FAIL if bad else EXIT_OK


# ---- registration -----------------------------------------------------------------------------------------------------------
def _common_channel(p) -> None:
    p.add_argument("--rate", default="250k", help="IQ sample rate (e.g. 250k, 1M)")
    p.add_argument("--offset", type=float, default=50_000.0, help="channel offset from the IQ centre, Hz")
    p.add_argument("--cnr-db", type=float, default=30.0, help="carrier-to-noise in 12.5 kHz (channel.py)")
    p.add_argument("--cfo-hz", type=float, default=0.0)
    p.add_argument("--sro-ppm", type=float, default=0.0)
    p.add_argument("--dc", default="", help="complex DC, e.g. 0.05+0.02j")
    p.add_argument("--fading-hz", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=1)


def register(sub) -> None:
    p = sub.add_parser("doctor", help="dependency and installation diagnostics (read-only)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_doctor)

    p = sub.add_parser("hw-inspect", help="read-only Pluto inspection (never transmits)")
    p.add_argument("--uri", default=None, help="IIO URI (usb:, ip:192.168.2.1); default: discover")
    p.add_argument("--fake", action="store_true", help="the fake IIO device (no hardware)")
    p.add_argument("--rx-seconds", type=float, default=0.0, help="also read RX for this long (configures RX)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_hw_inspect)

    p = sub.add_parser("compat-check", help="reference M17 encoder vs the C core, bit for bit")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_compat_check)

    p = sub.add_parser("loopback", help="SYNTHETIC text loopback through a channel")
    _common_channel(p)
    p.add_argument("--text", action="append", help="text or a corpus key (repeatable)")
    p.add_argument("--receiver", nargs="+", default=["baseline", "modem"], choices=["baseline", "modem"])
    p.add_argument("--chunking", default="variable", help="'variable' or a fixed block size in samples")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_loopback)

    p = sub.add_parser("impairment-test", help="SYNTHETIC channel sweeps -> CSV/JSON/plots")
    p.add_argument("--preset", choices=sorted(PRESETS), default="quick")
    p.add_argument("--trials", type=int, default=30)
    p.add_argument("--rate", default="250k")
    p.add_argument("--offset", type=float, default=50_000.0)
    p.add_argument("--text", action="append")
    p.add_argument("--receiver", nargs="+", default=["baseline", "modem"], choices=["baseline", "modem"])
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--output", default="sdr-impairment-results")
    p.add_argument("--no-plots", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_impairment_test)

    p = sub.add_parser("voice-loopback", help="SYNTHETIC Codec 2 / M17 voice loopback")
    _common_channel(p)
    p.add_argument("--mode", type=int, nargs="+", default=[3200, 1600], choices=[3200, 1600])
    p.add_argument("--seconds", type=float, nargs="+", default=[1, 5, 10, 30])
    p.add_argument("--golden", action="store_true", help="the audio lab's Codec 2 golden bit streams")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_voice_loopback)

    p = sub.add_parser("analyze", help="offline TX waveform analysis (not a compliance measurement)")
    p.add_argument("--file", help="SigMF (.sigmf-meta/.sigmf-data) or raw cf32; default: generate one SMS")
    p.add_argument("--text", default="שלום מהטלגרם")
    p.add_argument("--rate", default="1M")
    p.add_argument("--offset", type=float, default=0.0)
    p.add_argument("--ramp-ms", type=float, default=2.0)
    p.add_argument("--plot", help="write a PNG")
    p.add_argument("--psd", action="store_true",
                   help="receiver-chain check of a recording (channel flatness, DC spike), not a TX analysis")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_analyze)

    p = sub.add_parser("make-fixture", help="write a SYNTHETIC SigMF IQ fixture")
    p.add_argument("path")
    p.add_argument("--text", default="שלום מהטלגרם")
    p.add_argument("--kind", default="sms")
    p.add_argument("--rate", default="1M")
    p.add_argument("--offset", type=float, default=0.0)
    p.set_defaults(f=cmd_make_fixture)

    p = sub.add_parser("replay", help="decode a recording deterministically")
    p.add_argument("path")
    p.add_argument("--receiver", default="modem", choices=["baseline", "modem"])
    p.add_argument("--mode", default="fast", choices=["fast", "realtime", "accelerated"])
    p.add_argument("--factor", type=float, default=4.0)
    p.add_argument("--chunk", default="50000")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_replay)

    p = sub.add_parser("hd-decode", help="HD LIVE voice and HD DATA in a recording (EXPERIMENTAL, research only)")
    p.add_argument("path")
    p.add_argument("--offset", type=float, help="Hz of the channel in the recording (default: from its metadata, or 0)")
    p.add_argument("--save-dir", help="write received files and voice recordings here")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_hd_decode)

    p = sub.add_parser("calibration-report", help="frequency offset from a recording -> report / profile")
    p.add_argument("path")
    p.add_argument("--method", default="m17-sync-residual", choices=["m17-sync-residual", "cw-tone-fft"])
    p.add_argument("--offset", type=float, default=None, help="expected channel offset in the recording, Hz")
    p.add_argument("--expected-hz", type=float, default=0.0, help="cw-tone-fft: expected tone offset")
    p.add_argument("--save-profile", help="directory of calibration profiles (never written to the device)")
    p.add_argument("--model", default="ADALM-PLUTO")
    p.add_argument("--serial", default="unknown")
    p.add_argument("--direction", default="rx", choices=["rx", "tx"])
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_calibration_report)

    p = sub.add_parser("calibration-aggregate", help="several recordings of one device -> robust estimate")
    p.add_argument("paths", nargs="+")
    p.add_argument("--method", default="m17-sync-residual", choices=["m17-sync-residual", "cw-tone-fft"])
    p.add_argument("--offset", type=float, default=None)
    p.add_argument("--expected-hz", type=float, default=0.0)
    p.add_argument("--max-spread-hz", type=float, default=100.0)
    p.add_argument("--serial", default="unknown")
    p.add_argument("--model", default="ADALM-PLUTO")
    p.add_argument("--direction", default="rx", choices=["rx", "tx"])
    p.add_argument("--save", action="store_true", help="store a profile (host file only) when the set is consistent")
    p.add_argument("--dir", help="profile directory (default $M17LINK_CALIBRATION_DIR or ~/.config/m17link/calibration)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_calibration_aggregate)

    p = sub.add_parser("calibration-sign-check", help="did a temporary correction move the error the right way?")
    p.add_argument("--before", type=float, required=True, help="measured error without correction, Hz")
    p.add_argument("--after", type=float, required=True, help="measured error with the temporary correction, Hz")
    p.add_argument("--correction", type=float, required=True, help="the correction that was applied, Hz")
    p.add_argument("--tolerance", type=float, default=50.0)
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_calibration_sign_check)

    p = sub.add_parser("calibration-show", help="list profiles, or show one and its suggested session settings")
    p.add_argument("--serial")
    p.add_argument("--dir")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_calibration_show)

    p = sub.add_parser("modem-bench", help="receiver performance on this machine (SYNTHETIC)")
    p.add_argument("--rate", nargs="+", default=["250k", "1M"])
    p.add_argument("--seconds", type=float, default=20.0)
    p.add_argument("--receiver", nargs="+", default=["baseline", "modem"],
                   choices=["baseline", "modem", "modem-noafc"])
    p.add_argument("--mode", default="throughput", choices=["throughput", "realtime"])
    p.add_argument("--output")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_modem_bench)

    p = sub.add_parser("endurance", help="long continuous SYNTHETIC run")
    p.add_argument("--seconds", type=float, default=600.0, help="signal seconds")
    p.add_argument("--rate", default="1M")
    p.add_argument("--offset", type=float, default=100_000.0)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--report-every", type=float, default=60.0)
    p.add_argument("--realtime", action="store_true", help="pace the input at the real sample rate")
    p.add_argument("--output")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_endurance)
