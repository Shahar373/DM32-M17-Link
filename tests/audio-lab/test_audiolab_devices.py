# SPDX-License-Identifier: MIT
import numpy as np
import pytest

from audiolab import audio_io
from audiolab.audio_io import AudioDeviceError, MicrophonePermissionError, Player, record


class FakeSD:
    def __init__(self, fail_play=None, fail_rec=None):
        self.calls = []
        self.fail_play, self.fail_rec = fail_play, fail_rec

    def play(self, x, rate):
        self.calls.append(("play", len(x), rate))
        if self.fail_play:
            raise self.fail_play

    def stop(self):
        self.calls.append(("stop",))

    def rec(self, n, samplerate, channels, dtype):
        self.calls.append(("rec", n))
        if self.fail_rec:
            raise self.fail_rec
        return np.zeros((n, 1), dtype=np.float32)

    def wait(self):
        pass


def test_devices_disabled_in_tests():
    assert audio_io.devices_disabled()
    assert audio_io.device_status()["available"] is False
    with pytest.raises(AudioDeviceError, match="disabled"):
        Player().play(np.zeros(10), 8000)
    with pytest.raises(AudioDeviceError, match="disabled"):
        record(1.0, consent=True)


def test_playback_and_cancellation():
    sd = FakeSD()
    p = Player(sd)
    p.play(np.ones(800) * 2, 8000, volume=0.5)
    assert p.playing and sd.calls[-1][0] == "play"
    p.stop()
    assert not p.playing and sd.calls[-1] == ("stop",)
    p.stop()                     # cancelling twice is harmless
    with pytest.raises(ValueError):
        p.play(np.zeros(0), 8000)


def test_missing_output_device():
    p = Player(FakeSD(fail_play=RuntimeError("Error querying device -1")))
    with pytest.raises(AudioDeviceError, match="no usable output"):
        p.play(np.ones(10), 8000)
    assert not p.playing


def test_record_requires_consent_and_bounds():
    with pytest.raises(PermissionError):
        record(1.0, backend=FakeSD())
    with pytest.raises(ValueError):
        record(0, consent=True, backend=FakeSD())
    with pytest.raises(ValueError):
        record(1000, consent=True, backend=FakeSD())
    assert record(0.5, consent=True, backend=FakeSD()).size == 4000


def test_missing_microphone_and_permission():
    with pytest.raises(MicrophonePermissionError, match="Privacy"):
        record(1, consent=True, backend=FakeSD(fail_rec=OSError("Error opening InputStream: Permission denied")))
    with pytest.raises(AudioDeviceError, match="No usable microphone"):
        record(1, consent=True, backend=FakeSD(fail_rec=OSError("Invalid number of channels / no device")))


def test_sounddevice_missing(monkeypatch):
    import builtins
    real = builtins.__import__
    monkeypatch.delenv("AUDIOLAB_NO_DEVICES")

    def fake(name, *a, **k):
        if name == "sounddevice":
            raise OSError("PortAudio library not found")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake)
    st = audio_io.device_status()
    assert st["available"] is False and "PortAudio" in st["reason"]


def test_selftest_mode_reports_missing_backends():
    """Phase 16.4: the self-test names its mode, so a reduced run is never reported as the full one."""
    from audiolab.cli import selftest_mode
    full = {k: {"available": True} for k in ("reference", "system", "radio-fx", "ref-pinned")}
    assert selftest_mode(full) == ("full", [])
    part = dict(full, **{"radio-fx": {"available": False}, "ref-pinned": {"available": False}})
    assert selftest_mode(part) == ("reduced", ["radio-fx", "ref-pinned"])
