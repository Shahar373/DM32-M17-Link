# SPDX-License-Identifier: MIT
"""Command line: python -m audiolab <command>.

  serve      start the local UI (http://127.0.0.1:8765) and open the browser
             (--page selflisten opens the Phase 22B Audio Test simulator)
  process    analyse one WAV file headless and export WAVs + report
  demo       process the built-in demonstration recording and export it
  corpus     write the synthetic corpus as WAV files
  selftest   offline self-test (never touches audio devices)
  doctor     dependency diagnostics
  bench      repeated codec timing (HOST figures)
  play       play a WAV on this computer's speakers/headphones
  record     record from the microphone (needs --i-consent)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

from . import __version__


def _utf8_console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


def cmd_serve(a) -> int:
    from .server import make_server
    try:
        srv = make_server(a.port, Path(a.results) if a.results else None, quiet=not a.verbose)
    except OSError as e:
        print(f"ERROR: cannot listen on 127.0.0.1:{a.port} ({e}). Is the lab already running? Try --port 8766")
        return 2
    url = f"http://127.0.0.1:{srv.server_address[1]}/{getattr(a, 'page', '') or ''}"
    print(f"M17Link audio lab {__version__} on {url}  (local only; Ctrl+C to stop)")
    print(f"Results folder: {srv.lab_state.results_dir}")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("stopping")
    finally:
        srv.lab_state.close_all()
        srv.server_close()
    return 0


def cmd_process(a) -> int:
    from .pipeline import analyze, export
    from .wavio import WavError, read_wav
    try:
        src = read_wav(a.wav)
    except WavError as e:
        print(f"ERROR: {e}")
        return 2
    an = analyze(src, modes=a.modes, backend=a.backend, stages=a.stages.split(",") if a.stages else [], ui=False)
    out = export(an, Path(a.out) if a.out else None)
    print((out / "report.md").read_text(encoding="utf-8"))
    print(f"exported to {out}")
    return 0


def cmd_demo(a) -> int:
    from . import corpus
    from .pipeline import analyze, export
    from .wavio import Audio
    src = Audio(samples=corpus.generate(a.item), rate=8000, name=f"{a.item}.wav", source_format="synthetic")
    an = analyze(src, backend=a.backend, ui=False)
    out = export(an, Path(a.out) if a.out else None)
    print(f"demo exported to {out}")
    return 0


def cmd_corpus(a) -> int:
    from .corpus import write_corpus
    paths = write_corpus(Path(a.out))
    print(f"wrote {len(paths)} files to {a.out}")
    return 0


def cmd_bench(a) -> int:
    from .bench import run_bench
    res = run_bench(repeats=a.repeats, seconds=a.seconds, backends=a.backends.split(","))
    text = json.dumps(res, indent=2)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


def cmd_play(a) -> int:
    from .audio_io import AudioDeviceError, Player
    from .wavio import read_wav
    x = read_wav(a.wav)
    p = Player()
    try:
        p.play(x.samples, x.rate, a.volume)
        time.sleep(x.duration + 0.2)
    except AudioDeviceError as e:
        print(f"ERROR: {e}")
        return 2
    except KeyboardInterrupt:
        p.stop()
    return 0


def cmd_record(a) -> int:
    from .audio_io import AudioDeviceError, record
    from .wavio import write_wav
    if not a.i_consent:
        print("Recording needs --i-consent (you are choosing to record your own microphone, locally).")
        return 2
    print(f"Recording {a.seconds} s from the default microphone...")
    try:
        y = record(a.seconds, 8000, consent=True)
    except AudioDeviceError as e:
        print(f"ERROR: {e}")
        return 2
    out = write_wav(a.out, y, 8000)
    print(f"saved {out} (local only)")
    return 0


# ------------------------------------------------------------------------------------------------ doctor / selftest
def doctor() -> list[tuple[str, bool, str]]:
    import platform
    rows = []
    v = sys.version_info
    rows.append(("Python >= 3.10", v >= (3, 10), f"{platform.python_version()} {platform.architecture()[0]} "
                                                 f"({platform.machine()})"))
    try:
        import numpy as np
        rows.append(("numpy", True, np.__version__))
    except Exception as e:  # noqa: BLE001
        rows.append(("numpy", False, f"missing: {e} -> run INSTALL_AUDIO_LAB"))
    from .codecs import available_backends, native_library_path
    try:
        bk = available_backends()
        for k, b in bk.items():
            optional = k not in ("reference",)
            rows.append((f"codec backend '{k}'" + (" (optional)" if optional else ""), b["available"] or optional,
                         b["detail"]))
        rows.append(("at least one Codec 2 backend", any(b["available"] for b in bk.values()), ""))
    except Exception as e:  # noqa: BLE001
        rows.append(("codec backends", False, str(e)))
    rows.append(("native library path (optional)", True, str(native_library_path() or "not built")))
    from .audio_io import device_status
    ds = device_status()
    rows.append(("desktop audio for CLI play/record (optional)", True,
                 "available" if ds.get("available") else ds.get("reason", "unavailable")))
    from .pipeline import DEFAULT_RESULTS
    try:
        DEFAULT_RESULTS.mkdir(parents=True, exist_ok=True)
        probe = DEFAULT_RESULTS / ".write_probe"
        probe.write_text("ok")
        probe.unlink()
        rows.append(("results folder writable", True, str(DEFAULT_RESULTS)))
    except Exception as e:  # noqa: BLE001
        rows.append(("results folder writable", False, f"{DEFAULT_RESULTS}: {e}"))
    import socket
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 8765))
        rows.append(("port 8765 free", True, "127.0.0.1:8765"))
    except OSError:
        rows.append(("port 8765 free (optional)", True, "in use: the lab may already run, or use --port"))
    finally:
        s.close()
    return rows


def cmd_doctor(a) -> int:
    rows = doctor()
    for name, ok, detail in rows:
        print(f"[{'OK ' if ok else 'ERR'}] {name}: {detail}")
    bad = [r for r in rows if not r[1]]
    print("doctor: " + ("all required checks passed" if not bad else f"{len(bad)} problem(s)"))
    return 0 if not bad else 1


def selftest(verbose: bool = True) -> list[tuple[str, bool, str]]:
    """Offline self-test. Never opens a microphone or speaker (AUDIOLAB_NO_DEVICES is forced on)."""
    os.environ["AUDIOLAB_NO_DEVICES"] = "1"
    import urllib.request
    import threading
    import numpy as np
    from . import corpus
    from .codecs import available_backends, run_codec
    from .pipeline import analyze, export
    from .wavio import Audio, read_wav, write_wav
    res = []

    def check(name, fn):
        try:
            detail = fn() or ""
            res.append((name, True, detail))
        except Exception as e:  # noqa: BLE001
            res.append((name, False, f"{type(e).__name__}: {e}"))
        if verbose:
            n, ok, d = res[-1]
            print(f"[{'PASS' if ok else 'FAIL'}] {n} {('- ' + d) if d else ''}", flush=True)

    x = corpus.generate("demo_male")
    bk = available_backends()
    for b in [k for k, v in bk.items() if v["available"]]:
        for m in (3200, 1600):
            def f(b=b, m=m):
                r = run_codec(x, m, b)
                assert r.frames == int(np.ceil(x.size / (160 if m == 3200 else 320))), "frame count"
                assert len(r.bits) >= r.frames * 8 and r.decode_failures == 0
                assert np.max(np.abs(r.decoded)) > 0.01, "decoded audio is silent"
                return f"{r.frames} frames, delay {r.delay_samples / 8:.0f} ms"
            check(f"codec {b} {m}", f)
    check("at least one backend", lambda: "" if any(v["available"] for v in bk.values()) else (_ for _ in ()).throw(
        RuntimeError("no Codec 2 backend; run INSTALL_AUDIO_LAB")))

    with tempfile.TemporaryDirectory(prefix="audiolab-selftest-") as td:
        d = Path(td) / "תיקייה עם רווח"

        def wav_rt():
            p = write_wav(d / "בדיקה 1.wav", x, 8000)
            y = read_wav(p)
            assert y.rate == 8000 and abs(y.samples.size - x.size) == 0
            assert np.max(np.abs(y.samples - np.round(x * 32768) / 32768)) < 1e-9
            return str(p.name)
        check("WAV round trip in a Hebrew path with spaces", wav_rt)

        def pipe():
            an = analyze(Audio(samples=x, rate=8000, name="selftest.wav"), stages=["dc", "hpf"])
            out = export(an, d / "results")
            names = sorted(p.name for p in out.iterdir())
            assert {"codec2_3200.wav", "codec2_1600.wav", "original.wav", "report.json"} <= set(names), names
            assert not list(out.glob("*.part"))
            return f"{len(names)} files"
        check("analysis and export", pipe)

        def srv():
            from .server import make_server
            s = make_server(0, d / "srv-results")
            th = threading.Thread(target=s.serve_forever, daemon=True)
            th.start()
            try:
                port = s.server_address[1]
                st = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=10).read())
                html = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10).read()
                assert b"M17Link Audio Lab" in html and st["offline"]
                return f"port {port}"
            finally:
                s.shutdown()
                s.server_close()
        check("local server answers on 127.0.0.1", srv)

    def golden():
        from .golden import check_golden
        return check_golden()
    check("golden regression vectors", golden)
    return res


def selftest_mode(backends: dict[str, dict]) -> tuple[str, list[str]]:
    """'full' when every Codec 2 backend of the lab is available, else 'reduced' and the missing ones. The number of
    checks depends on the backends (two per backend), so a 9/9 run is not the 13/13 one: the mode says which ran."""
    missing = [k for k, v in backends.items() if not v["available"]]
    return ("reduced" if missing else "full"), missing


def cmd_selftest(a) -> int:
    t0 = time.time()
    res = selftest()
    bad = [r for r in res if not r[1]]
    from .codecs import available_backends
    bk = available_backends()
    mode, missing = selftest_mode(bk)
    have = [k for k, v in bk.items() if v["available"]]
    print(f"selftest mode: {mode.upper()} - backends: {', '.join(have) or 'none'}"
          + (f"; missing: {', '.join(missing)}" if missing else ""))
    print(f"selftest: {len(res) - len(bad)}/{len(res)} passed in {time.time() - t0:.1f} s (offline, no audio devices; "
          f"{mode} mode)")
    if bad:
        return 1
    if getattr(a, "require_full", False) and missing:
        print(f"selftest: --require-full, but {len(missing)} backend(s) are missing: {', '.join(missing)}")
        return 2
    return 0


def cmd_atest(a) -> int:
    from . import atest_offline as ao
    if not 1024 <= a.pool <= 65536 or a.pool % 8:
        print("ERROR: --pool must be 1024 .. 65536 bytes, a multiple of 8 (as CONFIG_M17LINK_AUDIO_TEST_POOL)")
        return 2
    if a.wav:
        raw, pcm = ao.source_from_wav(a.wav, a.chain)
        name = Path(a.wav).stem
    else:
        raw, pcm = ao.source_synthetic(a.voice, a.seconds)
        name = f"synthetic_{a.voice}"
    rep = ao.reproduce(raw, pcm, a.out, pool=a.pool, engine=a.engine, name=name)
    print(ao.summary(rep))
    print(f"WAV files and {name}_report.json in {a.out}")
    return 0


def main(argv=None) -> int:
    _utf8_console()
    p = argparse.ArgumentParser(prog="audiolab", description="M17Link offline audio lab (host only)")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--results")
    s.add_argument("--verbose", action="store_true")
    s.add_argument("--page", default="", choices=["", "selflisten"],
                   help="open this page instead of the lab (selflisten = the Phase 22B Audio Test simulator)")
    s = sub.add_parser("process")
    s.add_argument("wav")
    s.add_argument("--modes", type=int, nargs="+", default=[3200, 1600], choices=[3200, 1600])
    s.add_argument("--backend", default="auto")
    s.add_argument("--stages", default="")
    s.add_argument("--out")
    s = sub.add_parser("demo")
    s.add_argument("--item", default="demo_male")
    s.add_argument("--backend", default="auto")
    s.add_argument("--out")
    s = sub.add_parser("corpus")
    s.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "corpus-local"))
    s = sub.add_parser("selftest")
    s.add_argument("--require-full", action="store_true",
                   help="fail (exit 2) unless every Codec 2 backend is available (CI's full mode)")
    sub.add_parser("doctor")
    s = sub.add_parser("bench")
    s.add_argument("--repeats", type=int, default=30)
    s.add_argument("--seconds", type=float, default=10.0)
    s.add_argument("--backends", default="reference,radio-fx,ref-pinned")
    s.add_argument("--out")
    s = sub.add_parser("play")
    s.add_argument("wav")
    s.add_argument("--volume", type=float, default=0.5)
    s = sub.add_parser("record")
    s.add_argument("--seconds", type=float, default=10.0)
    s.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "recordings" /
                                        time.strftime("cli-%Y%m%d-%H%M%S.wav")))
    s.add_argument("--i-consent", action="store_true")
    s = sub.add_parser("atest", help="Phase 22C: what the radio's Audio Test would play, for each mode (offline)")
    s.add_argument("wav", nargs="?", help="a WAV used as the microphone; default: a synthetic voice")
    s.add_argument("--voice", default="male", choices=["male", "female"])
    s.add_argument("--seconds", type=float, default=3.0)
    s.add_argument("--pool", type=int, default=8192, help="recording pool in bytes (the radio's default: 8192)")
    s.add_argument("--chain", default="radio", choices=["radio", "none"],
                   help="radio: through the radio's microphone chain first (gain, HPF, limiter); none: as it is")
    s.add_argument("--engine", default="auto", choices=["auto", "native", "python"])
    s.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "results" / "atest"))
    a = p.parse_args(argv)
    fn = {"atest": cmd_atest, "serve": cmd_serve, "process": cmd_process, "demo": cmd_demo, "corpus": cmd_corpus,
          "selftest": cmd_selftest, "doctor": cmd_doctor, "bench": cmd_bench, "play": cmd_play,
          "record": cmd_record}.get(a.cmd)
    if fn is None:
        p.print_help()
        return 0
    return fn(a)
