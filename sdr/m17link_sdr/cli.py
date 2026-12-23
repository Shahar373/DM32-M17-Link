# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""python -m m17link_sdr <command>

  check          dependencies, SDRconnect, device, configuration, Telegram readiness (read-only)
  setup          create the configuration, store the Telegram token (hidden input), find your chat id, send a
                 labelled Telegram-only test, enable forwarding
  telegram-test  send one clearly labelled test notification to your configured chat (no radio involved)
  telegram-preview  show the DETAILED and COMPACT notification formats with fixture messages (sends nothing)
  offline-test   the whole chain offline: SYNTHETIC IQ (real encoder) -> a stand-in SDRconnect -> receiver ->
                 mock Telegram. Never contacts Telegram.
  run            the live receiver with a status display (Ctrl+C stops)
  devices        what SDRconnect (or SoapySDR) can see

SDR modem lab commands (SYNTHETIC, file or read-only; labcli.py): doctor, hw-inspect, compat-check, loopback,
  impairment-test, voice-loopback, analyze, make-fixture, replay, calibration-report, modem-bench, endurance, hd-decode

RECEIVE ONLY: no command here transmits, keys a radio or sends an acknowledgement.
"""
from __future__ import annotations

import argparse
import datetime
import getpass
import json
import os
import pathlib
import sys
import tempfile
import time

from . import __version__, checker, config as C, sources
from .telegram import BotApi, MockBotApi, TelegramError


def _console() -> None:
    if os.name == "nt":
        os.system("")                     # turns on VT escape codes in the Windows console
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _ask(prompt: str, default: str = "") -> str:
    a = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return a or default


def _yes(prompt: str, default: bool = False) -> bool:
    a = _ask(prompt + (" (Y/n)" if default else " (y/N)")).lower()
    return default if not a else a.startswith("y")


# ---- status display ---------------------------------------------------------------------------------------------
def render(st: dict) -> str:
    s, t = st["stages"], st["telegram"]
    lm = st["last_message"]
    ch = f"{st['channel_hz'] / 1e6:.6f} MHz" if st.get("channel_hz") else "?"
    cen = f"{st['centre_hz'] / 1e6:.6f} MHz" if st.get("centre_hz") else "?"
    lines = [
        f"M17Link SDR receiver {__version__}   RECEIVE ONLY   [{st['label']}]   uptime {st['uptime_s']:.0f} s",
        "",
        f"  STATUS            {st['status']}" + (f"  ({st['error']})" if st["error"] else ""),
        f"  Receiver          {st['device'] or '(none)'} via {st['source']}"
        + (f"  serial {st['serial']}" if st["serial"] else "") + _caps_text(st.get("caps") or {}),
        f"  Target channel    {ch}      SDR centre {cen}",
        f"  IQ                {st['rate'] or 0:.0f} S/s set, {st['measured_rate'] or '-'} S/s measured, "
        f"{st['iq_samples']:,} samples",
        f"  Gaps / overflows  {st['gaps']} / {st['overflows']}   repeated buffers {st['duplicate_buffers']}   "
        f"overload reports {st['overload_reports']}",
        f"  Channel level     {st['level_dbfs'] if st['level_dbfs'] is not None else '-'} dBFS (uncalibrated), "
        f"{st['above_floor_db'] if st['above_floor_db'] is not None else '-'} dB above band median",
        "",
        f"  RF detected {s.get('rf_detected', 0)}   M17 sync {s.get('m17_sync', 0)}   LSF ok/fail "
        f"{s.get('lsf_valid', 0)}/{s.get('lsf_fail', 0)}   packets {s.get('packet_received', 0)}   CRC ok/fail "
        f"{s.get('crc_valid', 0)}/{s.get('crc_fail', 0)}",
        f"  Messages decoded {s.get('message_decoded', 0)}   rejected {s.get('message_rejected', 0)}   "
        f"duplicates {s.get('duplicates', 0)}   1600 frames {s.get('stream_frames', 0)}",
    ]
    if st["reject_reasons"]:
        lines.append("  Rejected because  " + "; ".join(f"{k} x{v}" for k, v in st["reject_reasons"].items()))
    if lm:
        when = datetime.datetime.fromtimestamp(lm["t"]).strftime("%H:%M:%S")
        lines += ["", f"  Last message      {when}  {lm['src']} -> {lm['dst']}:", f"                    {lm['text']}"]
    lines += ["", f"  TELEGRAM          {t['state']}   forwarded {t.get('api_accepted', 0)}   pending "
              f"{t.get('pending', 0)}   filtered {t.get('filtered', 0)}   uncertain {t.get('uncertain', 0)}"]
    if t.get("filter_reasons"):
        lines.append("  Not forwarded     " + "; ".join(f"{k} x{v}" for k, v in t["filter_reasons"].items()))
    if t.get("last_error"):
        lines.append(f"  Last error        {t['last_error']}")
    if st.get("hd"):
        c = st["hd"]["counts"]
        lines.append(f"  HD (EXPERIMENTAL) calls {c.get('HD_CALL_END', 0)}   objects complete {c.get('complete', 0)}   duplicate {c.get('duplicate', 0)}   "
                     f"damaged {c.get('damaged', 0)}   unfinished {st['hd']['unfinished']}   (session log only, never Telegram)")
    for n in st.get("notes", []):
        lines.append(f"  Note              {n}")
    lines += ["", "  Ctrl+C stops. Hebrew may show reversed in this console; Telegram shows it correctly."]
    return "\n".join(lines)


# ---- commands ---------------------------------------------------------------------------------------------------
def cmd_check(a) -> int:
    return checker.run(a.config, online=a.online, as_json=a.json)


def cmd_devices(a) -> int:
    cfg = None
    try:
        cfg = C.load(a.config)
    except C.ConfigError:
        pass
    src = a.source or (cfg.receiver.source if cfg else "sdrconnect")
    if src == "sdrconnect":
        rep = checker.Report()
        props = checker.check_sdrconnect(rep, "127.0.0.1", cfg.receiver.port if cfg else 5454, checker._tasklist())
        print(rep.text())
        if props:
            print(json.dumps(props, indent=1, ensure_ascii=False))
        return 0 if props else 1
    try:
        found = sources.SoapySource.enumerate(a.args or "")
    except ImportError:
        print("SoapySDR's Python module is not installed")
        return 1
    print(json.dumps(found, indent=1))
    return 0


def cmd_setup(a) -> int:
    path = pathlib.Path(a.config) if a.config else C.default_config_path()
    try:
        cfg = C.load(path)
        print(f"Editing {path}")
    except C.ConfigError:
        cfg = C.Config()
        cfg.telegram.token_file = str(C.default_token_path())
        print(f"Creating {path}")
    r = cfg.receiver
    print("\n1. Receiver (receive only)")
    while True:
        mhz = _ask("   M17 channel frequency the DM32 transmits on, in MHz (e.g. 433.475)",
                   f"{r.channel_hz / 1e6:.6f}" if r.channel_hz else "")
        try:
            r.channel_hz = round(float(mhz) * 1e6)
            if 1e6 <= r.channel_hz <= 6e9:
                break
        except ValueError:
            pass
        print("   That is not a frequency in MHz.")
    r.source = _ask("   SDR source: sdrconnect (SDRplay RSP1A / RSP1B through SDRconnect), soapy, pluto (SoapySDR), pluto_iio (pyadi-iio)", r.source)
    if r.source == "sdrconnect":
        print("   SDRconnect must be running with Preferences -> WebSocket Server enabled (port 5454).")
        rep = checker.Report()
        props = checker.check_sdrconnect(rep, r.host, r.port, checker._tasklist())
        for it in rep.items:
            print(f"   [{it['level']}] {it['check']}: {it['detail']}")
        devs = [d.strip() for d in props.get("valid_devices", "").split(",") if d.strip()]
        if devs:
            print(f"   Receivers in SDRconnect: {'; '.join(devs)} (active: {props.get('active_device') or 'none'})")
        print("   Leave the next two empty to use whichever receiver SDRconnect has active (recommended).")
        r.device_name = _ask("   Receiver display name to insist on (exactly as listed)", r.device_name)
        if r.device_name and devs and r.device_name not in devs:
            print(f"   Note: {r.device_name!r} is not connected now; the receiver will say so when it starts.")
        r.device_serial = _ask("   Or its serial number", r.device_serial)
        r.sample_rate = float(_ask("   IQ sample rate (250000 recommended)", f"{r.sample_rate:.0f}"))
    elif r.source in ("soapy", "pluto"):
        r.soapy_args = _ask("   SoapySDR device args", "driver=plutosdr" if r.source == "pluto" else r.soapy_args)
        r.sample_rate = float(_ask("   IQ sample rate", "2000000" if r.sample_rate < 1e6 else f"{r.sample_rate:.0f}"))
    elif r.source == "pluto_iio":
        r.pluto_uri = _ask("   libiio URI of the Pluto (ip:192.168.2.1 or usb:)", r.pluto_uri)
        r.sample_rate = float(_ask("   IQ sample rate (1000000 was used in the first reception)", "1000000" if r.sample_rate < 1e6 else f"{r.sample_rate:.0f}"))
        r.lo_offset_hz = float(_ask("   LO offset in Hz (the Pluto is tuned this far below the channel)", f"{r.lo_offset_hz:.0f}"))
    r.receiver_name = _ask("   Optional station label for notifications (the actual receiver is always shown)",
                           r.receiver_name)
    f = cfg.filters
    while True:
        cs = _ask("   Your own callsign(s) to forward (comma separated): only these are ever forwarded",
                  ",".join(f.allowed_sources))
        lst = [c.strip().upper() for c in cs.split(",") if c.strip()]
        if lst and all(C.callsign_ok(c) and c != "@ALL" for c in lst):
            f.allowed_sources = lst
            break
        print("   Give at least one valid M17 callsign (letters, digits, - / .; up to 9 characters).")

    print("\n2. Telegram (your own bot, created by you with @BotFather)")
    t = cfg.telegram
    t.token_file = t.token_file or str(C.default_token_path())
    have = pathlib.Path(t.token_file).exists()
    api = None
    if not have or _yes("   Replace the stored bot token?", False):
        tok = getpass.getpass("   Paste the bot token (hidden, not shown, not logged): ").strip()
        try:
            api = BotApi(tok)
            me = api.get_me()
        except (ValueError, TelegramError) as e:
            print(f"   Token not accepted: {e}")
            return 1
        p, how = C.write_token(tok, t.token_file)
        del tok
        print(f"   Bot @{me.get('username')} OK. Token stored in {p} ({how}).")
    else:
        try:
            api = BotApi(C.read_token(t.token_file))
            me = api.get_me()
            print(f"   Stored token OK: bot @{me.get('username')}")
        except (C.ConfigError, ValueError, TelegramError) as e:
            print(f"   Stored token problem: {e}")
            return 1
    if not t.chat_id or _yes(f"   Change the destination chat (now {t.chat_id})?", False):
        print("   In Telegram, open your bot and send it any message (for example /start). Then press Enter.")
        input()
        try:
            ups = api.get_updates()
        except TelegramError as e:
            print(f"   getUpdates failed: {e}")
            ups = []
        chats = {}
        for u in ups:
            ch = (u.get("message") or {}).get("chat") or {}
            if ch.get("type") == "private":
                chats[ch["id"]] = f"{ch.get('first_name', '')} {ch.get('last_name', '')} @{ch.get('username', '')}"
        if chats:
            for cid, who in chats.items():
                print(f"   Private chat {cid}: {who.strip()}")
        else:
            print("   No private message found. You can also type the chat id yourself.")
        cid = _ask("   Chat id to notify (your own private chat)", str(next(iter(chats), t.chat_id or "")))
        try:
            t.chat_id = int(cid)
        except ValueError:
            print("   Not a number.")
            return 1
    try:
        ch = api.get_chat(t.chat_id)
        print(f"   Destination chat: type {ch.get('type')}" + ("" if ch.get("type") == "private" else
                                                             "  (WARNING: not a private chat)"))
    except TelegramError as e:
        print(f"   The bot cannot reach chat {t.chat_id}: {e}")
        return 1
    if _yes("   Send a Telegram-only test message now?", True):
        try:
            api.send_message(t.chat_id, test_text(cfg))
            print("   Telegram accepted the test message. Check your phone.")
        except TelegramError as e:
            print(f"   Test failed: {e}")
    t.enabled = _yes(f"   Enable forwarding of LIVE messages from {', '.join(f.allowed_sources)}?", t.enabled)
    errs = C.validate(cfg)
    if errs:
        print("\nNot saved, the configuration has problems:\n  " + "\n  ".join(errs))
        return 1
    p = C.save(cfg, path)
    print(f"\nSaved {p}. Forwarding is {'ON' if t.enabled else 'OFF'}. Next: TEST_OFFLINE.bat, then START_SDRPLAY_RX.bat")
    return 0


def _caps_text(c: dict) -> str:
    out = ""
    if c.get("lna_state_min") is not None and c.get("lna_state_max") is not None:
        out += f"   LNA {c['lna_state_min']}..{c['lna_state_max']}"
    if c.get("antennas"):
        out += f"   antennas {', '.join(c['antennas'])}"
    return out


def test_text(cfg) -> str:
    now = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    return ("🧪 M17LINK — TELEGRAM TEST\n\nThis is a Telegram-only test from the M17Link SDR receiver setup. "
            f"It was NOT received over the air.\nReceiver: {cfg.receiver.receiver_name or 'not used in this test'}\n"
            f"Time: {now}\n\n"
            "בדיקת טלגרם בלבד: ההודעה לא התקבלה מהרדיו.")


def preview_messages():
    """Fixture messages for the format preview: SYNTHETIC, fixture callsigns, nothing personal."""
    import datetime as _dt
    from .decoder import Message
    t = _dt.datetime(2026, 1, 1, 18, 30, 5).timestamp()
    return [Message(id="preview-en", kind="sms", src="N0CALL-1", dst="@ALL", can=0, text="QSL, all good here",
                    payload_hex="", label="SYNTHETIC", t_wall=t, block_wall=t, sample=0, level_dbfs=-23.4,
                    above_floor_db=41.0, frequency_hz=433_475_000.0),
            Message(id="preview-he", kind="vd_packet", src="N1TEST", dst="N0CALL", can=0, text="הכול תקין, נתראה מחר",
                    payload_hex="", label="SYNTHETIC", t_wall=t, block_wall=t, sample=0, level_dbfs=None,
                    above_floor_db=None, frequency_hz=None)]


def cmd_telegram_preview(a) -> int:
    """Show what a notification looks like in each format. Offline: no token is read, nothing is sent."""
    from .bridge import format_notification
    fmts = ["detailed", "compact"] if a.format == "both" else [a.format]
    out = []
    for f in fmts:
        for m in preview_messages():
            out.append({"format": f, "message": m.id,
                        "text": format_notification(m, "Home station", "sdrconnect", "RSP1A", f)})
    if a.json:
        print(json.dumps(out, indent=1, ensure_ascii=False))
    else:
        for o in out:
            print(f"----- {o['format'].upper()} ({o['message']}, SYNTHETIC preview, not sent) -----")
            print(o["text"])
        print("-----\nPreview only: nothing was sent to Telegram. Set [telegram] format = \"compact\" or "
              "\"detailed\" in sdr_rx.toml.")
    return 0


def _cfg_or_none(path):
    try:
        return C.load(path)
    except Exception:          # a missing or broken configuration: export what can be exported
        return None


def cmd_logs_dir(a) -> int:
    """Print (and with --open, open in Explorer) the session log folder. Read only."""
    cfg = _cfg_or_none(a.config)
    d = cfg.log_dir() if cfg is not None else C.config_dir() / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    print(d)
    if a.open and sys.platform == "win32":
        os.startfile(str(d))      # noqa: S606 - Explorer on the operator's own folder
    return 0


def cmd_export_diagnostics(a) -> int:
    from . import diagexport
    cfg = _cfg_or_none(a.config)
    d = cfg.log_dir() if cfg is not None else C.config_dir() / "sessions"
    rep = None
    try:
        rep = checker.collect(a.config) if hasattr(checker, "collect") else None
    except Exception as e:     # the export never fails because a check fails
        rep = {"check_error": type(e).__name__}
    r = diagexport.export(a.output or C.config_dir() / "diagnostics", cfg, d, last=a.last,
                          include_messages=a.include_messages, include_iq=a.include_iq, check_report=rep)
    print(f"Wrote {r['zip']} ({r['files']} files).")
    print("Left out: " + "; ".join(r["left_out"]))
    print("Nothing was sent anywhere. Look inside before you share it.")
    return 0


def cmd_telegram_test(a) -> int:
    try:
        cfg = C.load(a.config)
        if not cfg.telegram.chat_id or not cfg.telegram.token_file:
            print("Telegram is not configured: run SETUP_TELEGRAM.bat")
            return 1
        api = BotApi(C.read_token(cfg.telegram.token_file))
        me = api.get_me()
        api.send_message(cfg.telegram.chat_id, test_text(cfg))
    except (C.ConfigError, ValueError, TelegramError) as e:
        print(f"Telegram test FAILED: {e}")
        return 1
    print(f"Telegram test sent by @{me.get('username')}: Telegram's API accepted it (that does not prove it was "
          "read). Check your phone.")
    return 0


def offline_items(src_call: str) -> list[dict]:
    from .synth import FIELD_MESSAGES
    its = [{"kind": "sms", "text": t, "src": src_call} for t in FIELD_MESSAGES]
    its += [{"kind": "vd_packet", "text": "הודעה ישירה VD", "src": src_call, "dst": "4X1ABC", "msg_id": 11},
            {"kind": "sms", "text": "NOT ALLOWED", "src": "N0OTHR"},
            {"kind": "raw", "text": "\x11binary data", "src": src_call}]
    return its


def cmd_offline_test(a) -> int:
    """The whole chain offline, through the WebSocket path the live receiver uses. Never contacts Telegram."""
    from .fake_sdrconnect import FakeSdrConnect
    from .runner import ReceiverRun
    me = "4Z5ABC"
    items = offline_items(me)
    ch = 433_475_000.0
    cfg = C.Config()
    cfg.receiver.channel_hz, cfg.receiver.sample_rate, cfg.receiver.lo_offset_hz = ch, a.rate, 50_000.0
    cfg.filters.allowed_sources = [me]
    cfg.telegram.enabled, cfg.telegram.chat_id, cfg.telegram.token_file = True, 12345, "(mock)"
    api = MockBotApi(chat_ids=[12345])
    print("OFFLINE TEST: SYNTHETIC IQ from the real M17 encoder -> stand-in SDRconnect (127.0.0.1) -> receiver -> "
          "MOCK Telegram. Nothing is transmitted; Telegram is not contacted.\n")
    srv = FakeSdrConnect(items, channel_hz=ch, realtime=not a.fast)
    src = sources.SdrConnectSource("127.0.0.1", srv.port, rate=a.rate, centre_hz=ch - 50_000)
    src.label = "SYNTHETIC"
    logroot = pathlib.Path(a.log_dir) if a.log_dir else pathlib.Path(tempfile.mkdtemp(prefix="m17link-offline-"))
    run = ReceiverRun(cfg, src, api, log_root=logroot)
    t0 = time.time()
    try:
        run.open()
        idle = 0
        while idle < 4 and time.time() - t0 < 120:
            before = run.src.stats["samples"]
            run.step(0.5)
            idle = idle + 1 if run.src.stats["samples"] == before else 0
        summary = run.close()
    finally:
        srv.close()
    want = [it["text"] for it in items if it["src"] == me and it["kind"] in ("sms", "vd_packet")]
    got_dec = [m.text for m in run.messages]
    sent = [s["text"].split("\n\n", 2)[-1] for s in api.sent]
    ok = True
    print(f"{'#':>2}  {'expected':<28} decoded  forwarded")
    for i, w in enumerate(want, 1):
        dec = w in got_dec
        fwd = w in sent
        ok &= dec and fwd
        print(f"{i:>2}  {w:<28} {'yes' if dec else 'NO':<8} {'yes' if fwd else 'NO'}")
    exact = all(any(m.text.encode() == w.encode() for m in run.messages) for w in want)
    blocked = "NOT ALLOWED" not in sent
    unsupported = run.decoder.stages.c.get("unsupported", 0) >= 1
    st = summary["status"]
    print(f"\nByte-for-byte UTF-8 match: {'yes' if exact else 'NO'}")
    print(f"Message from a source not on the allow-list decoded but not forwarded: {'yes' if blocked else 'NO'}")
    print(f"Non-text packet reported as unsupported, not forwarded: {'yes' if unsupported else 'NO'}")
    print(f"CRC ok/fail {st['stages']['crc_valid']}/{st['stages']['crc_fail']}, LSF ok {st['stages']['lsf_valid']}, "
          f"IQ {st['iq_samples']:,} samples at {st['rate']:.0f} S/s, {time.time() - t0:.1f} s")
    print(f"Session log: {summary.get('log_dir')}")
    ok &= exact and blocked and unsupported and len(api.sent) == len(want)
    print("\nRESULT: " + ("PASS" if ok else "FAIL") + " (SYNTHETIC; proves the software chain, not the RF path)")
    return 0 if ok else 1


def cmd_run(a) -> int:
    from .runner import ReceiverRun, make_source
    try:
        cfg = C.load(a.config)
    except C.ConfigError as e:
        print(e)
        return 2
    if a.source:
        cfg.receiver.source = a.source
    if getattr(a, "pluto_uri", None):
        cfg.receiver.pluto_uri = a.pluto_uri
    if getattr(a, "repeat", False):
        cfg.receiver.synthetic_repeat = True     # IR-7: a long synthetic run is one session
    if getattr(a, "hd", False):
        cfg.hd.enabled = True
    if a.device_name is not None:
        cfg.receiver.device_name = a.device_name
    if a.device_serial is not None:
        cfg.receiver.device_serial = a.device_serial
    errs = C.validate(cfg, for_live=cfg.receiver.source in ("sdrconnect", "soapy", "pluto", "pluto_iio"))
    if errs:
        print("Configuration problems:\n  " + "\n  ".join(errs))
        return 2
    api = None
    if cfg.telegram.enabled and not a.no_telegram:
        try:
            api = BotApi(C.read_token(cfg.telegram.token_file))
        except (C.ConfigError, ValueError) as e:
            print(f"Telegram token problem: {e}\nRunning WITHOUT Telegram forwarding.")
            cfg.telegram.enabled = False
    elif a.no_telegram:
        cfg.telegram.enabled = False
    lock = None
    if cfg.receiver.source in ("sdrconnect", "soapy", "pluto", "pluto_iio") and not a.no_lock:
        # Phase 16 IR-9: the shared device lock (m17link/devlock.py), as the Home Station worker and the gateway
        from m17link.devlock import DeviceBusy, DeviceLock, default_run_dir, key_for
        r = cfg.receiver
        key = key_for(r.source, host=r.host, port=r.port, args=r.soapy_args, serial=r.device_serial,
                      name=r.device_name)
        try:
            lock = DeviceLock(a.lock_dir or default_run_dir(), key, "m17link_sdr run").acquire()
        except (DeviceBusy, OSError) as e:
            print(f"DEVICE_BUSY: {e}")
            return 3
    try:
        return _run_locked(a, cfg, api)
    finally:
        if lock is not None:
            lock.release()


def _run_locked(a, cfg, api) -> int:
    from .runner import ReceiverRun, make_source
    src = make_source(cfg)
    rec = {}

    def record(z):
        r = rec.get("r")
        if r is not None and not r.write(z):
            print(f"IQ recording finished: {r.close()} ({r.seconds:.1f} s)", flush=True)
            rec["r"] = None

    run = ReceiverRun(cfg, src, api, on_block=record if a.record else None,
                      status_file=getattr(a, "status_file", None), receiver=getattr(a, "receiver", "baseline"))
    try:
        run.open()
    except sources.SourceError as e:
        print(f"{e.status}: {e}")
        return 3
    if a.record:
        from .recorder import IqRecorder
        stamp = time.strftime("%Y%m%d-%H%M%S")
        rdir = pathlib.Path(a.record_dir) if a.record_dir else cfg.log_dir().parent / "recordings"
        rec["r"] = IqRecorder(rdir / f"{stamp}-{src.label.lower()}", src.rate, src.centre_hz, label=src.label,
                              max_seconds=a.record, channel_hz=run.channel_hz)
        run.log.event("IQ_RECORDING", path=str(rec["r"].meta_path), max_seconds=a.record)
    clear = "\x1b[H\x1b[2J" if not a.plain else ""

    def tick(st):
        print(clear + render(st) if clear else json.dumps({k: st[k] for k in ("status", "iq_samples", "stages",
                                                                             "telegram")}, default=str), flush=True)
    try:
        summary = run.run(a.seconds or None, on_tick=tick, tick_s=1.0)
    except KeyboardInterrupt:
        summary = run.close()
    if rec.get("r") is not None:
        print(f"IQ recording: {rec['r'].close()} ({rec['r'].seconds:.1f} s)")
    st = summary["status"]
    print(f"\nStopped. Messages decoded {st['stages'].get('message_decoded', 0)}, forwarded "
          f"{st['telegram'].get('api_accepted', 0)}. Log: {summary.get('log_dir')}")
    if summary["not_forwarded"]:
        print(f"{len(summary['not_forwarded'])} accepted message(s) were NOT handed to Telegram (listed in the log).")
    return 0


def cmd_campaign(a) -> int:
    if a.offline:
        return cmd_campaign_offline(a)
    if not a.sessions:
        print("give session folder(s), or --offline for the SYNTHETIC regression campaign")
        return 2
    from . import campaign
    dirs = [pathlib.Path(d) for d in a.sessions]
    for d in dirs:
        if not (d / "messages.csv").exists():
            print(f"not a session folder (no messages.csv): {d}")
            return 2
    sent = None
    if a.sent_list:
        sent = [int(x) for x in a.sent_list.replace(" ", "").split(",") if x]
    elif a.sent:
        sent = list(range(1, a.sent + 1))
    r = campaign.analyse(dirs, sent, a.source)
    print(json.dumps(r, indent=1, ensure_ascii=False) if a.json else campaign.text_report(r))
    return 0


def cmd_campaign_offline(a) -> int:
    """SYNTHETIC offline campaigns (Phase 12.4). Never transmits, never talks to Telegram or a radio."""
    from . import offline_campaign as oc
    if a.endurance_minutes:
        r = oc.endurance(a.endurance_minutes, seed=a.seed or 3)
        ok = r["accepted"]
    elif a.impairment:
        r = oc.impairment(a.impairment, a.count if a.count != 100 else 20, seed=a.seed or 2)
        ok = r["levels"] and all(row["unexpected"] == 0 for row in r["levels"])
    else:
        r = oc.clean(a.count, seed=a.seed or 1)
        ok = r["accepted"]
        if not a.no_mock_chat:            # the same set through the whole chain into the offline mock chat
            r["mock_chat"] = oc.mock_chat(a.count)
            ok = ok and r["mock_chat"]["accepted"]
    if a.output:
        out = pathlib.Path(a.output)
        out.mkdir(parents=True, exist_ok=True)
        (out / "campaign.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str) + "\n",
                                           encoding="utf-8")
        txt = oc.text_report(r) + ("\n\n" + oc.text_report(r["mock_chat"]) if "mock_chat" in r else "")
        (out / "campaign.txt").write_text(txt + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
    else:
        print(oc.text_report(r))
        if "mock_chat" in r:
            print("\n" + oc.text_report(r["mock_chat"]))
        print("\nOVERALL: " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def cmd_dataset(a) -> int:
    from . import dataset
    if a.action == "make":
        d = dataset.make(a.folder)
        print(f"Wrote the SYNTHETIC regression dataset to {d} ({len(dataset.CASES)} cases + manifest.json)")
        return 0
    r = dataset.check(a.folder)
    print(json.dumps(r, indent=1, ensure_ascii=False) if a.json else dataset.text_report(r))
    return 0 if r["pass"] else 1


def cmd_bench(a) -> int:
    import platform
    from . import dataset
    rows = dataset.bench(a.seconds)
    info = {"machine": platform.platform(), "python": platform.python_version(), "cpu": platform.processor(),
            "results": rows, "label": "SYNTHETIC IQ, real decoder; this machine only"}
    if a.json:
        print(json.dumps(info, indent=1))
    else:
        print(f"{info['machine']}  Python {info['python']}  ({info['label']})")
        for r in rows:
            print(f"  {r['rate']:>9} S/s: {r['x_realtime']:>6}x real time ({r['cpu_share_of_one_core_percent']}% of "
                  f"one core), {r['block_ms']} ms blocks p50 {r['block_p50_ms']} ms p99 {r['block_p99_ms']} ms, "
                  f"messages {r['messages']}")
    return 0


def main(argv=None) -> int:
    _console()
    ap = argparse.ArgumentParser(prog="m17link_sdr", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="configuration file (default: %%APPDATA%%\\M17Link\\sdr_rx.toml)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("--online", action="store_true", help="also call Telegram getMe/getChat")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_check)
    p = sub.add_parser("devices")
    p.add_argument("--source", choices=["sdrconnect", "soapy"])
    p.add_argument("--args", help="SoapySDR filter, e.g. driver=sdrplay")
    p.set_defaults(f=cmd_devices)
    sub.add_parser("setup").set_defaults(f=cmd_setup)
    sub.add_parser("telegram-test").set_defaults(f=cmd_telegram_test)
    p = sub.add_parser("logs-dir", help="print (--open: open) the session log folder")
    p.add_argument("--config")
    p.add_argument("--open", action="store_true")
    p.set_defaults(f=cmd_logs_dir)
    p = sub.add_parser("export-diagnostics", help="a ZIP for a support request, without secrets (sends nothing)")
    p.add_argument("--config")
    p.add_argument("--output", help="a folder or a .zip path (default: <config dir>/diagnostics)")
    p.add_argument("--last", type=int, default=5, help="the newest N sessions (default 5)")
    p.add_argument("--include-messages", action="store_true", help="also the text of received messages")
    p.add_argument("--include-iq", action="store_true", help="also raw IQ recordings found in the sessions")
    p.set_defaults(f=cmd_export_diagnostics)
    p = sub.add_parser("telegram-preview", help="show the notification formats with fixture messages (sends nothing)")
    p.add_argument("--format", choices=["detailed", "compact", "both"], default="both")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_telegram_preview)
    p = sub.add_parser("offline-test")
    p.add_argument("--fast", action="store_true", help="do not pace the IQ in real time")
    p.add_argument("--rate", type=float, default=250000.0)
    p.add_argument("--log-dir")
    p.set_defaults(f=cmd_offline_test)
    p = sub.add_parser("run")
    p.add_argument("--status-file", help="write a JSON status snapshot here every second (IR-5; atomic replace)")
    p.add_argument("--lock-dir", help="device lock directory (IR-9; default $M17LINK_RUN_DIR, /run/m17link or the "
                                      "temp directory)")
    p.add_argument("--no-lock", action="store_true", help="do not take the device lock (the caller holds it)")
    p.add_argument("--source", choices=["sdrconnect", "soapy", "pluto", "pluto_iio", "file", "synthetic"])
    p.add_argument("--seconds", type=float, default=0)
    p.add_argument("--repeat", action="store_true",
                   help="synthetic source: start the generated scene again at its end (one long session; IR-7)")
    p.add_argument("--no-telegram", action="store_true")
    p.add_argument("--device-name", help="SDRconnect receiver display name (default: the active one)")
    p.add_argument("--device-serial", help="SDRconnect receiver serial number (default: the active one)")
    p.add_argument("--plain", action="store_true", help="one JSON status line per second instead of the screen")
    p.add_argument("--pluto-uri", help="libiio URI of the Pluto for --source pluto_iio (overrides [receiver] pluto_uri)")
    p.add_argument("--receiver", choices=["baseline", "modem"], default="baseline",
                   help="baseline: the existing decoder (default); modem: AFC + 6 kHz channel filter (receive only)")
    p.add_argument("--hd", action="store_true",
                   help="also receive HD LIVE voice and HD DATA (EXPERIMENTAL, research only; session log only; as [hd] enabled)")
    p.add_argument("--record", type=float, metavar="SECONDS", default=0,
                   help="also record the first SECONDS of IQ to SigMF ci16 (at most 600; off by default)")
    p.add_argument("--record-dir", help="where to put the recording (default: <config dir>/recordings)")
    p.set_defaults(f=cmd_run)
    p = sub.add_parser("campaign", help="analyse a TEST 001..N field campaign from session logs")
    p.add_argument("sessions", nargs="*", help="session folder(s) (%%APPDATA%%\\M17Link\\sessions\\...)")
    p.add_argument("--offline", action="store_true",
                   help="instead: the SYNTHETIC offline regression campaign (nothing is transmitted)")
    p.add_argument("--count", type=int, default=100, help="--offline: messages (default 100; 20 per impairment level)")
    p.add_argument("--impairment", choices=["noise", "weak", "cfo", "clip", "gaps", "bursts"],
                   help="--offline: one impairment at several levels")
    p.add_argument("--endurance-minutes", type=float, help="--offline: noise only for this many simulated minutes")
    p.add_argument("--no-mock-chat", action="store_true", help="--offline clean set: skip the pass through the receive chain into the offline mock Telegram chat")
    p.add_argument("--seed", type=int, help="--offline: override the fixed seed")
    p.add_argument("--output", help="--offline: also write campaign.json and campaign.txt here")
    p.add_argument("--sent", type=int, help="ground truth: TEST 001..N were sent")
    p.add_argument("--sent-list", help="ground truth: the numbers sent, comma separated")
    p.add_argument("--source", help="only messages from this callsign")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_campaign)
    p = sub.add_parser("dataset", help="make or check the SYNTHETIC IQ regression dataset")
    p.add_argument("action", choices=["make", "check"])
    p.add_argument("folder")
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_dataset)
    p = sub.add_parser("bench", help="decoder speed on this machine (SYNTHETIC IQ)")
    p.add_argument("--seconds", type=float, default=20.0)
    p.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_bench)
    from . import record_voice
    p = sub.add_parser("record-voice", help="record received voice calls of named callsigns to WAV (receive only)")
    record_voice.add_arguments(p)
    p.set_defaults(f=record_voice.run)
    from . import labcli
    labcli.register(sub)
    a = ap.parse_args(argv)
    return a.f(a)
