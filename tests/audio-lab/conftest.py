# SPDX-License-Identifier: MIT
"""Phase 22A audio lab tests. Offline: no microphone, no speaker, no radio, no network beyond 127.0.0.1."""
import os
import socket
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

LAB = Path(__file__).resolve().parents[2] / "tools" / "audio-lab"
sys.path.insert(0, str(LAB))
os.environ["AUDIOLAB_NO_DEVICES"] = "1"
os.environ["AUDIOLAB_NO_GUI"] = "1"

_real_connect = socket.socket.connect


def _guard(self, addr):
    host = addr[0] if isinstance(addr, tuple) else addr
    if isinstance(host, str) and host not in ("127.0.0.1", "localhost", "::1") and not host.startswith("/"):
        raise AssertionError(f"test tried to reach the network: {addr!r}")
    return _real_connect(self, addr)


# Full or reduced mode (Phase 16.4). Without pycodec2, the native build or the system libcodec2, some tests skip and
# the suite is smaller. The header says which mode ran; AUDIOLAB_REQUIRE_FULL=1 (CI's full job) turns every skip into
# a failure, so a missing dependency cannot pass as a shorter green run. AUDIOLAB_ALLOW_SKIP (a substring of the skip
# reason) exempts a known optional skip.
_REQUIRE_FULL = os.environ.get("AUDIOLAB_REQUIRE_FULL") == "1"
_ALLOW_SKIP = os.environ.get("AUDIOLAB_ALLOW_SKIP", "")


def pytest_report_header(config):
    try:
        from audiolab.cli import selftest_mode
        from audiolab.codecs import available_backends
        mode, missing = selftest_mode(available_backends())
        line = f"audio lab mode: {mode.upper()}" + (f" (missing backends: {', '.join(missing)})" if missing else "")
    except Exception as e:  # noqa: BLE001 - the header must not stop the run
        line = f"audio lab mode: UNKNOWN ({type(e).__name__}: {e})"
    return [line + ("; AUDIOLAB_REQUIRE_FULL=1: a skip is a failure" if _REQUIRE_FULL else "")]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if _REQUIRE_FULL and rep.skipped:
        reason = rep.longrepr[2] if isinstance(rep.longrepr, tuple) else str(rep.longrepr)
        if not (_ALLOW_SKIP and _ALLOW_SKIP in reason):
            rep.outcome = "failed"
            rep.longrepr = f"AUDIOLAB_REQUIRE_FULL=1 and this test skipped: {reason}"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _guard)
    yield


def make_wav(samples=None, rate=8000, channels=1, bits=16, fmt=1, extensible=False, extra_chunks=b"",
             data_override=None) -> bytes:
    """Build a WAV file in memory. samples: float array (frames x channels or 1-D)."""
    if samples is None:
        samples = 0.3 * np.sin(2 * np.pi * 440 * np.arange(rate) / rate)
    x = np.asarray(samples, dtype=np.float64)
    if x.ndim == 1:
        x = np.repeat(x[:, None], channels, axis=1)
    if fmt == 3:
        raw = x.astype("<f4" if bits == 32 else "<f8").tobytes()
    elif bits == 8:
        raw = np.clip(np.round(x * 127 + 128), 0, 255).astype(np.uint8).tobytes()
    elif bits == 16:
        raw = np.clip(np.round(x * 32767), -32768, 32767).astype("<i2").tobytes()
    elif bits == 24:
        v = np.clip(np.round(x * 8388607), -8388608, 8388607).astype(np.int32).reshape(-1)
        raw = b"".join(int(s).to_bytes(3, "little", signed=True) for s in v)
    else:
        raw = np.clip(np.round(x * 2147483647), -2147483648, 2147483647).astype("<i4").tobytes()
    if data_override is not None:
        raw = data_override
    align = channels * bits // 8
    if extensible:
        guid = struct.pack("<H", fmt) + b"\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"
        fmtc = struct.pack("<HHIIHH", 0xFFFE, channels, rate, rate * align, align, bits) + \
            struct.pack("<HHI", 22, bits, 0) + guid
    else:
        fmtc = struct.pack("<HHIIHH", fmt, channels, rate, rate * align, align, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmtc)) + fmtc + extra_chunks + \
        b"data" + struct.pack("<I", len(raw)) + raw + (b"\x00" if len(raw) & 1 else b"")
    return b"RIFF" + struct.pack("<I", len(body)) + body


@pytest.fixture
def speech():
    from audiolab import corpus
    return corpus.generate("demo_male")


def backends_available():
    from audiolab.codecs import available_backends
    return [k for k, v in available_backends().items() if v["available"]]
