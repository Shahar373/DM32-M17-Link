# SPDX-License-Identifier: MIT
"""The receiver worker as a real process (the way systemd runs it), fed by the SDR receiver's SYNTHETIC IQ source and
the offline MockBotApi: heartbeat, session logs, the device lock (no duplicate access), SIGTERM and SIGKILL,
configuration errors, and the station ingesting what the worker wrote."""
import glob
import json
import os
import signal
import subprocess
import sys
import time

import pytest

from m17link_home import config as C
from m17link_home.station import HomeStation

HOME = os.path.join(os.path.dirname(__file__), "..", "..", "home_station")
pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux only (flock, /proc)")


def native_ok():
    from m17link_home.discovery import native_decoder
    return native_decoder()[0]


def write_conf(tmp, *, telegram=True, profile="receive-only", sdr=True):
    tmp = str(tmp)
    os.makedirs(tmp, exist_ok=True)
    tok = os.path.join(tmp, "placeholder.token")
    with open(tok, "w") as f:
        f.write("0:PLACEHOLDER-mock-only\n")
    os.chmod(tok, 0o600)
    sp = os.path.join(tmp, "sdr_rx.toml")
    with open(sp, "w") as f:
        f.write(f'[receiver]\nsource = "synthetic"\nchannel_hz = 433475000.0\nsample_rate = 250000.0\n'
                f'lo_offset_hz = 50000.0\n[filters]\nallowed_sources = ["N0CALL"]\n[telegram]\n'
                f'enabled = {"true" if telegram else "false"}\ntoken_file = "{tok}"\nchat_id = 1\n')
    hp = os.path.join(tmp, "home.toml")
    with open(hp, "w") as f:
        f.write(f'[station]\nname = "W"\nprofile = "{profile}"\ndata_dir = "{tmp}/data"\nrun_dir = "{tmp}/run"\n'
                f'[receiver]\nadapter = "{"sdr-worker" if profile == "receive-only" else "none"}"\n'
                + (f'sdr_config = "{sp}"\n' if sdr else "") +
                f'sessions_dir = "{tmp}/data/sessions"\nstatus_file = "{tmp}/run/hb.json"\n'
                '[gateway]\nurl = "http://127.0.0.1:1"\n[services]\nwatch = []\n')
    return hp


def worker(conf, *args, **kw):
    env = {**os.environ, "PYTHONPATH": os.path.abspath(HOME)}
    return subprocess.Popen([sys.executable, "-m", "m17link_home", "--config", conf, "receiver", "--mock-telegram",
                             *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, **kw)


def events(tmp):
    out = []
    for p in sorted(glob.glob(os.path.join(str(tmp), "data", "sessions", "*", "events.jsonl"))):
        out.append([json.loads(x) for x in open(p) if x.endswith("\n")])
    return out


def wait(fn, t=30):
    end = time.time() + t
    while time.time() < end:
        try:
            if fn():
                return True
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.1)
    return False


def hb(tmp):
    return json.load(open(os.path.join(str(tmp), "run", "hb.json")))


@pytest.fixture(scope="module", autouse=True)
def _need_native():
    if not native_ok():
        pytest.skip("libm17link (the native core) is not built: cmake --build build")


def test_worker_decodes_forwards_to_mock_and_stops_cleanly(tmp_path):
    conf = write_conf(tmp_path)
    p = worker(conf, "--seconds", "8")
    out, _ = p.communicate(timeout=60)
    assert p.returncode == 0, out
    ev = events(tmp_path)
    assert ev, out
    names = [e["event"] for e in ev[0]]
    assert names[0] == "SESSION_START" and names[-1] == "SESSION_END"
    dec = [e for e in ev[0] if e["event"] == "MESSAGE_DECODED"]
    assert dec and all(e["label"] == "SYNTHETIC" for e in dec)
    assert "TELEGRAM_API_ACCEPTED" in names                     # to the offline MockBotApi only
    h = hb(tmp_path)
    assert h["worker"]["state"] == "stopped" and h["worker"]["simulated"] is True
    assert h["worker"]["telegram_config"]["mode"] == "mock"
    assert "PLACEHOLDER" not in json.dumps(h)                     # the token is never in the heartbeat
    # the station ingests exactly what the worker wrote
    hs = HomeStation(C.load(conf), start=False)
    for _ in range(3):
        hs.ingest_once()
    ms = hs.list_messages(limit=500)["items"]
    assert len(ms) == len(dec) and all(m["label"] == "SYNTHETIC" for m in ms)
    assert all(m["fwd_state"] == "forwarded" for m in ms)
    hs.db.close()


def test_second_worker_refused_by_device_lock(tmp_path):
    conf = write_conf(tmp_path)
    p1 = worker(conf, "--seconds", "20")
    try:
        assert wait(lambda: hb(tmp_path)["worker"]["state"] == "receiving")
        p2 = worker(conf, "--seconds", "5")
        out, _ = p2.communicate(timeout=30)
        assert p2.returncode == 75 and "DEVICE_BUSY" in out
    finally:
        p1.send_signal(signal.SIGTERM)
        p1.communicate(timeout=30)


def test_sigterm_ends_the_session_cleanly(tmp_path):
    conf = write_conf(tmp_path)
    p = worker(conf)
    assert wait(lambda: hb(tmp_path)["worker"]["state"] == "receiving")
    time.sleep(1)
    p.send_signal(signal.SIGTERM)
    p.communicate(timeout=30)
    assert p.returncode == 0
    assert events(tmp_path)[-1][-1]["event"] == "SESSION_END"
    assert hb(tmp_path)["worker"]["state"] == "stopped"


def test_sigkill_then_restart_marks_the_session_interrupted(tmp_path):
    conf = write_conf(tmp_path)
    p = worker(conf)
    assert wait(lambda: any(e["event"] == "MESSAGE_DECODED" for s in events(tmp_path) for e in s))
    p.kill()
    p.wait()
    assert events(tmp_path)[-1][-1]["event"] != "SESSION_END"
    # the lock is free again: the restarted worker (systemd Restart=) starts a new session
    p2 = worker(conf, "--seconds", "4")
    p2.communicate(timeout=60)
    assert p2.returncode == 0
    hs = HomeStation(C.load(conf), start=False)
    for _ in range(3):
        hs.ingest_once()
    ev = hs.db.query("SELECT level, text FROM events WHERE kind = 'session_interrupted'")
    assert len(ev) == 1
    assert hs.db.scalar("SELECT COUNT(*) FROM (SELECT ext_id FROM messages GROUP BY source, ext_id "
                        "HAVING COUNT(*) > 1)") == 0
    hs.db.close()


def test_configuration_errors_exit_78(tmp_path):
    p = worker(write_conf(tmp_path / "a", sdr=False))
    out, _ = p.communicate(timeout=30)
    assert p.returncode == 78 and "sdr_config" in out
    p = worker(write_conf(tmp_path / "b", profile="gateway"))
    out, _ = p.communicate(timeout=30)
    assert p.returncode == 78 and "receive-only" in out


def test_no_telegram_when_disabled(tmp_path):
    conf = write_conf(tmp_path, telegram=False)
    p = worker(conf, "--seconds", "5")
    p.communicate(timeout=60)
    names = {e["event"] for s in events(tmp_path) for e in s}
    assert "MESSAGE_DECODED" in names
    assert not names & {"TELEGRAM_QUEUED", "TELEGRAM_API_ACCEPTED"}


def test_watchdog_needs_a_progressing_loop_and_memory_is_trimmed(tmp_path, monkeypatch):
    """WATCHDOG=1 is sent only while the receive loop keeps moving alive_until forward; a hung loop stops the feed
    (systemd restarts the worker). The periodic malloc_trim runs from the heartbeat thread."""
    from m17link_home import receiver_worker as RW
    home = C.load(write_conf(tmp_path))
    cfg, api, mode = RW.build(home, mock_telegram=True)
    w = RW.Worker(home, cfg, api, mode=mode, status_interval=0.05)
    sent, trims = [], []
    monkeypatch.setattr(RW, "sd_notify", lambda s: sent.append(s))
    w._trim = lambda pad: trims.append(pad) or 1
    w._next_trim = 0.0
    import threading as th
    t = th.Thread(target=w._beat, daemon=True)
    w._alive()                                   # a loop that just came round
    t.start()
    time.sleep(0.3)
    assert "WATCHDOG=1" in sent and trims == [0]
    w.alive_until = time.monotonic() - 1         # the loop stopped coming round (hung in a read)
    time.sleep(0.15)
    n = len(sent)
    time.sleep(0.3)
    assert sent.count("WATCHDOG=1") == sent[:n].count("WATCHDOG=1")   # no more feeding
    w.stop_event.set()
    t.join(2)
    assert RW._malloc_trim() is not None         # glibc in this environment
