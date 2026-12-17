# SPDX-License-Identifier: MIT
"""The Raspberry Pi receive-only validation package (sdr/pi): syntax, its refusals, and the example config.
Only the refusal paths run here: they exit before anything else starts, so no hardware is touched."""
import pathlib
import shutil
import subprocess
import sys

import pytest

PI = pathlib.Path(__file__).resolve().parents[1] / "pi"
SCRIPT = PI / "rx_validate.sh"
bash = shutil.which("bash")
pytestmark = pytest.mark.skipif(bash is None or sys.platform == "win32", reason="needs bash")


def _run(*args):
    return subprocess.run([bash, str(SCRIPT), *args], capture_output=True, text=True, timeout=30)


def test_syntax():
    assert subprocess.run([bash, "-n", str(SCRIPT)]).returncode == 0


def test_live_needs_explicit_confirmation(tmp_path):
    r = _run("--live", str(PI / "rx_validation.toml.example"), "--out", str(tmp_path / "o"))
    assert r.returncode == 2 and "--i-confirm-receive-only" in r.stderr
    assert not (tmp_path / "o").exists()


def test_live_refuses_a_config_that_enables_forwarding(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text((PI / "rx_validation.toml.example").read_text().replace("enabled = false", "enabled = true"))
    r = _run("--live", str(bad), "--i-confirm-receive-only", "--out", str(tmp_path / "o"))
    assert r.returncode == 2 and not (tmp_path / "o").exists()


def test_unknown_argument():
    assert _run("--transmit").returncode == 2


def test_script_has_no_transmit_path():
    text = "\n".join(ln for ln in SCRIPT.read_text().splitlines() if not ln.lstrip().startswith("#"))
    for bad in ("tx_lo", "tx_buffer", "tx(", "--tx", "xo_correction", "fw_setenv", "sendMessage"):
        assert bad not in text


def test_example_config_is_receive_only_and_refuses_unset_channel():
    from m17link_sdr import config as C
    cfg = C.load(str(PI / "rx_validation.toml.example"))
    assert cfg.receiver.source == "pluto" and cfg.telegram.enabled is False
    assert cfg.receiver.sample_rate == 1_000_000 and cfg.receiver.lo_offset_hz == 100_000
    assert any("channel_hz" in e for e in C.validate(cfg))
