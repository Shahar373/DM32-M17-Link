# SPDX-License-Identifier: MIT
"""Phase 26A host collector tests (HOST, SYNTHETIC). No radio, no serial port, no network: `collect` runs against a
mock of RadioFoundry's debug client that logs every request it gets.

    python -m pytest -q tests/device_diagnostics
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "device-diagnostics"
sys.path.insert(0, str(TOOL))
import devdiag  # noqa: E402
import make_dashboard  # noqa: E402

FIX = TOOL / "fixtures"

# The mock client: answers from a fixture by section, in the mode MOCK_MODE names, and appends its argv to MOCK_LOG
MOCK = r'''
import json, os, sys, time
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
mode = os.environ.get("MOCK_MODE", "ok")
port = args[1]
req = args[2:]
text = open(os.environ["MOCK_FIXTURE"]).read()
secs, cur = {}, None
for line in text.splitlines():
    if line.startswith("## view "):
        cur = line[8:].strip(); secs[cur] = []
    elif cur and not line.startswith("#"):
        secs[cur].append(line)
if req == ["version"]:
    print("RadioFoundry 606f3fe-dirty dm32 (mock)"); sys.exit(0)
sec = req[2]
if mode == "timeout":
    time.sleep(5); sys.exit(0)
if mode == "disconnect":
    print("error: serial port closed", file=sys.stderr); sys.exit(3)
if mode == "garbage":
    sys.stdout.write("\x00\xff garbage =\n" * 50 + "dd.schema=1\nnot a line\n"); sys.exit(0)
if mode == "old_firmware" and sec.startswith("m17_diag"):
    print(f"error: no view section {sec}", file=sys.stderr); sys.exit(2)
if mode == "hostile" and sec == "m17_diag":
    print("dd.lat=32.0853\ndd.lon=34.7818\nmem.0x20000000=deadbeef\nr0=12345678\nmsg.text=secret\ndd.callsign=4X1ABC")
if mode == "huge":
    print("x" * 300000)
if mode == "late_section" and sec == "m17_diag_err":
    print("\n".join(secs.get(sec, [])).replace("de.seq=2", "de.seq=3")); sys.exit(0)
print("section=" + sec)
print("ms=123456")
print("\n".join(secs.get(sec, [])))
'''


@pytest.fixture
def mock_client(tmp_path, monkeypatch):
    d = tmp_path / "client"
    d.mkdir()
    c = d / "rfoundry_debug.py"
    c.write_text(MOCK)
    log = tmp_path / "requests.log"
    monkeypatch.setenv("MOCK_LOG", str(log))
    monkeypatch.setenv("MOCK_FIXTURE", str(FIX / "stressed.txt"))
    monkeypatch.setenv("MOCK_MODE", "ok")

    def requests():
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    return c, requests


def snap(name: str, **kw) -> dict:
    return devdiag.parse_text((FIX / f"{name}.txt").read_text(), kind="SYNTHETIC", source="test", **kw)


# ---- parsing --------------------------------------------------------------------------------------------------------

def test_fixtures_parse_to_known_values():
    s = snap("stressed")
    assert s["schema"] == "m17link.devdiag.v1" and s["compat"]["state"] == "OK"
    assert s["identity"]["firmware"] == "606f3fe-dirty" and s["identity"]["commit"] == "0606f3fe"
    assert s["identity"]["build_time_utc"] == "2025-12-16T00:00:00Z"
    assert s["uptime"]["seconds"] == 7300 and s["uptime"]["text"] == "0d 02:01:40"
    assert s["reset"]["cause"] == "watchdog" and s["reset"]["crash_kind"] == "CPU fault"
    assert s["memory"]["heap_min_free_b"] == 700 and s["memory"]["state"] == "WARN"
    assert s["stacks"]["source"] == "m17_stack" and s["stacks"]["min_task"] == "dmrrf"
    assert s["stacks"]["min_free_b"] == 96 and s["stacks"]["state"] == "WARN"
    assert s["battery"]["level"] == "critical" and s["battery"]["voltage_mv"] == 6650
    assert s["errors"]["used"] == 16 and s["errors"]["dropped"] == 4 and len(s["errors"]["entries"]) == 16
    assert s["errors"]["entries"][0]["meaning"] == "battery low"
    assert s["overall"] == "WARN"


def test_units_are_bytes_for_stacks():
    s = snap("healthy_before")
    assert s["stacks"]["units"] == "bytes"
    assert {t["task"] for t in s["stacks"]["tasks"]} >= {"ui", "host", "audio", "dmrrf", "IDLE", "Tmr_Svc"}
    # m17_stack in another unit is refused, never converted by guess
    t = (FIX / "healthy_before.txt").read_text().replace("m17_stack.units=bytes", "m17_stack.units=words")
    s2 = devdiag.parse_text(t, kind="SYNTHETIC", source="t")
    assert s2["stacks"]["source"] is None or s2["stacks"]["source"] == "tasks"
    assert any("units words" in n for n in s2["compat"]["notes"])


def test_minimal_level_keeps_unknowns_unknown():
    s = snap("minimal")
    assert s["identity"]["level_name"] == "minimal"
    assert s["audio"]["available"] is False and s["audio_test"]["available"] is False
    for f in ("battery.voltage_mv", "battery.percent", "gps.satellites", "messages.inbox"):
        assert f in s["unknown_fields"]
    assert s["battery"]["voltage_mv"] is None and s["gps"]["present"] == 0


def test_dash_means_unknown_not_zero():
    t = (FIX / "healthy_before.txt").read_text().replace("dd.heap_free=4300", "dd.heap_free=-")
    s = devdiag.parse_text(t, kind="SYNTHETIC", source="t")
    assert s["memory"]["heap_free_b"] is None


def test_audio_mask_hides_undeclared_fields():
    s = snap("stressed")
    a = s["audio"]
    assert a["available"] and a["present_mask"] == "0x0587"
    assert a["underruns"] == 41 and a["enc_us_avg"] == 6100
    assert a["saturations"] is None and a["buffer_used"] is None   # not declared present


@pytest.mark.parametrize("schema,state", [("2", "PARTIAL"), ("9", "PARTIAL"), ("0", "UNSUPPORTED")])
def test_version_mismatch(schema, state):
    t = (FIX / "healthy_before.txt").read_text().replace("dd.schema=1", f"dd.schema={schema}")
    s = devdiag.parse_text(t, kind="SYNTHETIC", source="t")
    assert s["compat"]["state"] == state
    if state == "UNSUPPORTED":
        assert s["overall"] == "UNKNOWN" and s["identity"]["firmware"] is None


def test_no_section_is_no_data():
    s = devdiag.parse_text("hello\nworld\n", kind="FILE", source="t")
    assert s["compat"]["state"] == "NO_DATA" and s["overall"] == "UNKNOWN"


def test_mixed_snapshots_are_flagged():
    t = (FIX / "stressed.txt").read_text().replace("de.seq=2", "de.seq=5")
    s = devdiag.parse_text(t, kind="SYNTHETIC", source="t")
    assert any("different snapshots" in n for n in s["compat"]["notes"])


def test_firmware_marked_synthetic_is_never_hardware():
    s = devdiag.parse_text((FIX / "stressed.txt").read_text(), kind="HARDWARE", source="serial")
    assert s["kind"] == "SYNTHETIC"


def test_counter_at_top_and_wrapped_uptime():
    t = (FIX / "healthy_after.txt").read_text().replace("dd.uptime_s=36000", "dd.uptime_s=4294967295")
    s = devdiag.parse_text(t, kind="SYNTHETIC", source="t")
    assert s["uptime"]["seconds"] == 4294967295
    t = (FIX / "healthy_after.txt").read_text().replace("dd.uptime_s=36000", "dd.uptime_s=4294967296")
    assert devdiag.parse_text(t, kind="SYNTHETIC", source="t")["uptime"]["seconds"] is None   # out of range: unknown


# ---- section 53: the Audio Test (PR #17, telemetry v1) ---------------------------------------------------------------

def test_audio_test_section_all_22_keys():
    s = snap("stressed")
    at = s["audio_test"]
    assert at["available"] and at["keys_given"] == 22 and at["keys_dropped"] == 0
    for k in devdiag.ATEST_NUMBERS + tuple(devdiag.ATEST_NAMED):
        assert at[k] is not None, k
    assert at["state"] == "recorded" and at["last_error"] == "preempted" and at["version"] == 1
    assert len(devdiag.ATEST_KEYS) == 22


def test_audio_test_unknown_names_are_unknown():
    t = (FIX / "stressed.txt").read_text().replace("atest.state=recorded", "atest.state=hacked")
    s = devdiag.parse_text(t, kind="SYNTHETIC", source="t")
    assert s["audio_test"]["state"] is None


def test_audio_test_newer_telemetry_noted():
    t = (FIX / "stressed.txt").read_text().replace("atest.version=1", "atest.version=2")
    s = devdiag.parse_text(t, kind="SYNTHETIC", source="t")
    assert any("telemetry version 2" in n for n in s["compat"]["notes"])


def test_atest_keys_match_pr17_list():
    """The 22 keys as docs/phase22c/INTEGRATION_REQUESTS.md (PR #17) lists them, in its order"""
    pr17 = ("version level state mode play source last_error pool_bytes pool_used codec_last_us codec_max_us "
            "codec_avg_us saturated out_clipped underruns overruns blocks sessions cycles errors rec_ms cap_ms").split()
    assert devdiag.ATEST_KEYS == tuple("atest." + k for k in pr17)
    c = (ROOT / "firmware/rf_tree/core/m17link/m17link_devdiag.c").read_text()
    m = re.search(r"atest_keys\[M17L_ATEST_KEYS\] = \{(.*?)\};", c, re.S)
    assert re.findall(r'"([a-z_]+)"', m.group(1)) == pr17


# ---- privacy --------------------------------------------------------------------------------------------------------

def test_hostile_keys_dropped_and_never_in_outputs(tmp_path):
    t = (FIX / "stressed.txt").read_text() + (
        "\ndd.lat=32.0853\ndd.lon=34.7818\nmem.0x20000000=deadbeef\nr0=12345678\nmsg.text=secret\n"
        "dd.callsign=4X1ABC\nstk.a=b=c\nstk.toolongtasknameXXXX=5\natest.pcm=1\n")
    s = devdiag.parse_text(t, kind="FILE", source="t")
    assert s["parse"]["dropped_keys"] >= 8
    devdiag.write_snapshot(tmp_path, s)
    for f in tmp_path.iterdir():
        body = f.read_text()
        # the summary and report may name a dropped key, but never carry its value
        for value in ("32.0853", "34.7818", "deadbeef", "12345678", "secret", "4X1ABC"):
            assert value not in body, (f.name, value)
    assert all(v is False for v in s["privacy"].values())
    assert s["gps"]["coordinates"] == "never collected"


def test_values_are_sanitized():
    t = (FIX / "healthy_before.txt").read_text().replace("dd.fw=606f3fe-dirty", "dd.fw=<script>alert(1)</script>")
    s = devdiag.parse_text(t, kind="FILE", source="t")
    assert s["identity"]["firmware"] is None
    s = devdiag.parse_text(t, kind="FILE", source="t", label="<b>x</b>\x07")
    assert "\x07" not in s["label"]


def test_report_html_escapes_embedded_json(tmp_path):
    s = snap("healthy_before", label="</script><script>alert(1)</script>")
    page = devdiag.render_html(s)
    i = page.index('id="embedded">')
    j = page.index("</script>", i)
    blob = page[i + len('id="embedded">'):j]
    assert "<" not in blob and json.loads(blob)["label"].startswith("</script>")


def test_snapshot_has_no_host_identity(tmp_path):
    s = snap("healthy_before")
    text = json.dumps(s)
    for leak in (os.environ.get("USER") or "@@", os.environ.get("HOSTNAME") or "@@", str(pathlib.Path.home())):
        if len(leak) > 3:
            assert leak not in text


# ---- the allowlist and the radio path (mock client) -------------------------------------------------------------

def test_allowlist_is_read_only_views():
    allowed = set(devdiag.ALLOWED_REQUESTS)
    assert ("version",) in allowed
    for r in allowed - {("version",)}:
        assert r[:2] == ("view", "--section")
    words = {w for r in allowed for w in r}
    for bad in ("ptt", "key", "dump", "peek", "mem", "reboot", "crash", "reset", "radio", "volume", "watchdog",
                "screenshot", "chip", "log", "wake", "write", "flash", "erase"):
        assert bad not in words


@pytest.mark.parametrize("req", [("ptt", "--seconds", "1"), ("dump", "--addr", "0", "--len", "4"), ("peek", "0"),
                                 ("mem", "read", "0"), ("reboot",), ("crash", "test", "trap"), ("view",),
                                 ("view", "--section", "core"), ("key", "PTT")])
def test_refused_requests_never_start_a_process(req, mock_client):
    c, requests = mock_client
    with pytest.raises(SystemExit):
        devdiag.run_client(c, "COM4", req, 5)
    assert requests() == []


@pytest.mark.parametrize("port,ok", [("COM4", True), ("COM256", True), ("/dev/ttyUSB0", True), ("/dev/ttyACM1", True),
                                     ("COM0", False), ("com4", False), ("/dev/sda", False), ("/etc/passwd", False),
                                     ("COM4; rm -rf /", False), ("", False), (None, False), ("\\\\.\\COM4", False)])
def test_port_names(port, ok, mock_client):
    c, _ = mock_client
    assert (devdiag.collect_prereq(port, c) is None) == ok


def test_client_must_be_the_debug_client(tmp_path):
    other = tmp_path / "evil.py"
    other.write_text("print(1)")
    assert devdiag.collect_prereq("COM4", other) is not None
    assert devdiag.collect_prereq("COM4", tmp_path / "rfoundry_debug.py") is not None   # missing


def test_collect_needs_confirmation(mock_client, tmp_path, monkeypatch):
    c, requests = mock_client
    monkeypatch.setattr(sys, "stdin", open(os.devnull))     # not a console
    rc = devdiag.main(["collect", "--port", "COM4", "--client", str(c), "--out", str(tmp_path / "o")])
    assert rc == 2 and requests() == []
    assert not (tmp_path / "o").exists()


def test_collect_wrong_word_stops(mock_client, tmp_path, monkeypatch):
    c, requests = mock_client

    class Tty:
        def isatty(self):
            return True
    monkeypatch.setattr(sys, "stdin", Tty())
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    rc = devdiag.main(["collect", "--port", "COM4", "--client", str(c), "--out", str(tmp_path / "o")])
    assert rc == 2 and requests() == []


def test_collect_ok_sends_only_allowlisted(mock_client, tmp_path):
    c, requests = mock_client
    rc = devdiag.main(["collect", "--port", "COM4", "--client", str(c), "--yes", "--out", str(tmp_path / "o"),
                       "--label", "before"])
    sent = requests()
    assert [tuple(r[2:]) for r in sent] == list(devdiag.ALLOWED_REQUESTS)
    assert all(r[:2] == ["--port", "COM4"] for r in sent)
    s = json.loads((tmp_path / "o" / "snapshot.json").read_text())
    # the fixture says synthetic=1: the tool must not call it a radio reading
    assert s["kind"] == "SYNTHETIC" and s["source"] == "serial"
    assert s["identity"]["version_line"].startswith("RadioFoundry")
    assert s["sections"]["m17_diag"] == "read" and s["sections"]["m17_diag_atest"] == "read"
    assert s["parse"]["dropped_keys"] == 0     # section= and ms= lines are not counted as names
    assert (tmp_path / "o" / "report.html").exists() and (tmp_path / "o" / "summary.txt").exists()
    assert rc in (0, 1)


def test_collect_timeout_stops_knocking(mock_client, tmp_path, monkeypatch):
    c, requests = mock_client
    monkeypatch.setenv("MOCK_MODE", "timeout")
    s = devdiag.collect("COM4", c, timeout=0.5)
    assert s["sections"]["m17_diag"] == "timeout"
    assert s["sections"]["m17_diag_err"] == "skipped (no answer)"
    assert len(requests()) == 2          # version, then the first view; then it stops
    assert s["compat"]["state"] == "NO_DATA"


@pytest.mark.parametrize("mode,state", [("disconnect", "NO_DATA"), ("old_firmware", "NO_DATA"),
                                        ("garbage", "NO_DATA"), ("huge", "NO_DATA"), ("hostile", "OK")])
def test_collect_failure_modes(mock_client, monkeypatch, mode, state):
    c, _ = mock_client
    monkeypatch.setenv("MOCK_MODE", mode)
    s = devdiag.collect("COM4", c, timeout=5)
    assert s["compat"]["state"] == state
    assert s["kind"] in ("HARDWARE", "SYNTHETIC")
    if mode == "old_firmware":
        assert s["sections"]["m17_diag"] == "error 2" and s["stacks"]["source"] == "m17_stack"
    if mode == "hostile":
        assert "32.0853" not in json.dumps(s)
    if mode == "huge":
        assert s["sections"]["m17_diag"] == "answer too large" and len(json.dumps(s)) < 64 * 1024


def test_collect_rapid_repeats_are_stable(mock_client):
    c, _ = mock_client
    first = None
    for _ in range(5):
        s = devdiag.collect("COM4", c, timeout=5)
        s.pop("collected_utc")
        if first is None:
            first = s
        assert s == first


# ---- comparison -----------------------------------------------------------------------------------------------------

def test_compare_flags_worse_and_restart():
    a, b = snap("healthy_before"), snap("healthy_after")
    c = devdiag.compare(a, b)
    worse = {r["field"] for r in c["rows"] if r["worse"]}
    assert "memory.heap_min_free_b" in worse and "audio.underruns" in worse
    assert c["state"] == "WARN"
    c2 = devdiag.compare(b, a)       # uptime went down
    assert any("restarted" in n for n in c2["notes"])


def test_compare_other_firmware_noted():
    a = snap("healthy_before")
    b = json.loads(json.dumps(snap("healthy_after")))
    b["identity"]["firmware"] = "other"
    assert any("firmware" in n for n in devdiag.compare(a, b)["notes"])


def test_cli_compare_and_report(tmp_path):
    out = tmp_path / "d"
    assert devdiag.main(["demo", "--out", str(out)]) == 0
    assert devdiag.main(["compare", str(out / "healthy_before.json"), str(out / "healthy_after.json"),
                         "--out", str(tmp_path / "c")]) == 0
    assert json.loads((tmp_path / "c" / "compare.json").read_text())["schema"] == "m17link.devdiag.v1.compare"
    assert devdiag.main(["report", str(out / "stressed.json"), "--out", str(tmp_path / "r")]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text('{"schema": "other"}')
    with pytest.raises(SystemExit):
        devdiag.main(["report", str(bad)])


def test_parse_file_command(tmp_path):
    f = tmp_path / "saved.txt"
    f.write_text((FIX / "healthy_after.txt").read_text())
    rc = devdiag.main(["parse", str(f), "--out", str(tmp_path / "p")])
    s = json.loads((tmp_path / "p" / "snapshot.json").read_text())
    assert rc == 0 and s["kind"] == "FILE" and s["label"] == "saved"


def test_no_command_is_the_offline_demo(monkeypatch, tmp_path):
    called = {}
    monkeypatch.setattr(devdiag, "cmd_demo", lambda a: called.setdefault("demo", True) and 0)
    monkeypatch.setattr(devdiag, "cmd_collect", lambda a: pytest.fail("collect without a command"))
    devdiag.main([])
    assert called.get("demo")


def test_open_print_only(tmp_path, capsys):
    assert devdiag.main(["open", str(tmp_path / "nothing.html"), "--print-only"]) == 0
    assert "dashboard.html" in capsys.readouterr().out


# ---- stability ------------------------------------------------------------------------------------------------------

def test_stress_10000_cycles(tmp_path):
    out = tmp_path / "stress.json"
    rc = devdiag.main(["stress", "--cycles", "10000", "--out", str(out)])
    r = json.loads(out.read_text())
    assert rc == 0, r
    assert r["exceptions"] == 0 and r["memory_stable"]
    assert r["largest_snapshot_json_bytes"] < 64 * 1024


# ---- the dashboard and the kit's files --------------------------------------------------------------------------

def test_dashboard_offline_and_examples_current():
    page = (TOOL / "dashboard.html").read_text()
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", page)
    assert "fetch(" not in page and "XMLHttpRequest" not in page and "WebSocket" not in page
    assert "default-src 'none'" in page
    assert "innerHTML" not in page          # data reach the page as text nodes only
    assert make_dashboard.render(page) == page, "run tools/device-diagnostics/make_dashboard.py"
    ex = json.loads(re.search(r'id="examples">(.*?)</script>', page, re.S).group(1))
    assert ex and all(v.get("kind", "SYNTHETIC") == "SYNTHETIC" for k, v in ex.items() if k != "compare_healthy")


def test_launchers():
    bats = sorted(TOOL.glob("*.bat"))
    names = {b.name for b in bats}
    assert {"INSTALL_DIAGNOSTICS.bat", "START_DIAGNOSTICS_DEMO.bat", "COLLECT_DIAGNOSTICS.bat",
            "COMPARE_DIAGNOSTICS.bat", "OPEN_DIAGNOSTICS_REPORT.bat"} <= names
    for b in bats:
        raw = b.read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), b.name   # CRLF throughout
        low = raw.decode().lower()
        for bad in ("rfoundry_debug.py\" ptt", " ptt ", " dump ", " peek ", "reboot", "flash.py", "curl", "invoke-webrequest"):
            assert bad not in low, (b.name, bad)
    for sh in ("install_diagnostics.sh", "start_diagnostics_demo.sh", "collect_diagnostics.sh",
               "compare_diagnostics.sh", "open_diagnostics_report.sh"):
        assert os.access(TOOL / sh, os.X_OK), sh


def test_rf_tree_test_copy_matches():
    a = (ROOT / "tests/device_diagnostics/c/devdiag_test.c").read_bytes()
    b = (ROOT / "firmware/rf_tree/tests/host/m17lDevDiagTest.c").read_bytes()
    assert a == b


# ---- the C side (when a C compiler is here) ----------------------------------------------------------------------

CC = shutil.which(os.environ.get("CC", "cc"))


@pytest.mark.skipif(CC is None, reason="no C compiler")
def test_fixtures_match_the_firmware_formatters(tmp_path):
    h = ROOT / "tests/device_diagnostics/c"
    exe = tmp_path / "emit"
    subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-DM17L_DIAG_HOST", f"-I{h}",
                    f"-I{ROOT / 'firmware/rf_tree/core'}", "-o", str(exe), str(h / "emit_fixtures.c"),
                    str(ROOT / "firmware/rf_tree/core/m17link/m17link_devdiag.c"), str(h / "dl_fmt_double.c")],
                   check=True)
    out = tmp_path / "fx"
    out.mkdir()
    subprocess.run([str(exe), str(out)], check=True)
    for f in FIX.glob("*.txt"):
        assert (out / f.name).read_text() == f.read_text(), f"{f.name}: regenerate with emit_fixtures"


@pytest.mark.skipif(CC is None, reason="no C compiler")
def test_c_module_host_tests(tmp_path):
    r = subprocess.run(["sh", str(ROOT / "tests/device_diagnostics/c/run.sh"), "2000", str(tmp_path)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert '"failures":0' in r.stdout


# ---- Phase 27A: the grading gaps the RC1 examples showed (docs/phase27a/DIAGNOSTICS_INTEGRATION.md) ----------------
def _healthy_with(changes: dict, drop_view: str | None = None) -> dict:
    out, skip = [], False
    for ln in (FIX / "healthy_before.txt").read_text(encoding="utf-8").splitlines():
        if ln.startswith("## view "):
            skip = drop_view is not None and ln == f"## view {drop_view}"
        if skip:
            continue
        k = ln.split("=", 1)[0]
        out.append(f"{k}={changes[k]}" if k in changes else ln)
    return devdiag.parse_text("\n".join(out) + "\n", kind="SYNTHETIC", source="test")


def test_audio_test_failure_is_a_warning_and_the_operators_ptt_is_not():
    assert _healthy_with({})["overall"] == devdiag.PASS
    for err in ("no_memory", "codec", "timeout", "no_mic"):
        assert _healthy_with({"atest.last_error": err, "atest.state": "error"})["overall"] == devdiag.WARN, err
    for err in ("preempted", "busy"):
        assert _healthy_with({"atest.last_error": err})["overall"] == devdiag.PASS, err


def test_a_full_level_radio_that_leaves_a_view_unanswered_is_a_partial_snapshot():
    s = _healthy_with({}, drop_view="m17_diag_audio")
    assert s["sections"]["m17_diag_audio"] != "read" and s["overall"] == devdiag.WARN
    assert "NOT ANSWERED" in devdiag.summary_text(s)
    m = _healthy_with({"dd.level": 1}, drop_view="m17_diag_audio")	# minimal level: no audio view by design
    assert m["overall"] == devdiag.PASS and "minimal level" in devdiag.summary_text(m)


def test_a_junk_schema_value_cannot_put_control_characters_in_the_summary():
    for k in ("da.schema", "dat.schema", "m17_stack.units"):
        s = _healthy_with({k: "\x1b[2J\x07evil"})
        assert not any(ord(c) < 32 and c not in "\n\t" for c in devdiag.summary_text(s)), k
