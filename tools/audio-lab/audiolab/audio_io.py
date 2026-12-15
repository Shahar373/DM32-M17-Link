# SPDX-License-Identifier: MIT
"""Optional desktop playback and microphone capture for the command line (the browser UI uses the browser's own audio).

Safety rules, enforced here:
  * nothing opens an audio device on import, on start-up or in a self-test;
  * recording needs consent=True from an explicit user action and a positive duration (at most 120 s);
  * AUDIOLAB_NO_DEVICES=1 (set by every automated test and by TEST_AUDIO_LAB) refuses all device access;
  * output goes to the computer's default sound device only; the lab has no path to a radio, a serial port or an SDR.
"""
from __future__ import annotations

import os
import threading

import numpy as np

MAX_RECORD_S = 120


class AudioDeviceError(RuntimeError):
    """No usable sound device, or device access is disabled; message is for the user."""


class MicrophonePermissionError(AudioDeviceError):
    pass


def devices_disabled() -> bool:
    return os.environ.get("AUDIOLAB_NO_DEVICES", "") not in ("", "0")


def _sd():
    if devices_disabled():
        raise AudioDeviceError("Audio device access is disabled (AUDIOLAB_NO_DEVICES=1)")
    try:
        import sounddevice as sd  # type: ignore
    except Exception as e:  # ImportError or PortAudio library missing (OSError)
        raise AudioDeviceError(f"Desktop audio is unavailable: {e}. The browser UI still plays and records") from e
    return sd


def device_status() -> dict:
    """Describe what is installed without opening any stream."""
    if devices_disabled():
        return {"available": False, "reason": "disabled by AUDIOLAB_NO_DEVICES"}
    try:
        sd = _sd()
        devs = sd.query_devices()
        ins = [d["name"] for d in devs if d.get("max_input_channels", 0) > 0]
        outs = [d["name"] for d in devs if d.get("max_output_channels", 0) > 0]
        return {"available": bool(outs), "inputs": len(ins), "outputs": len(outs)}
    except AudioDeviceError as e:
        return {"available": False, "reason": str(e)}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": f"device query failed: {e}"}


class Player:
    """Non-blocking playback with cancellation. `backend` is injectable for tests."""

    def __init__(self, backend=None):
        self._backend = backend
        self._lock = threading.Lock()
        self.playing = False

    def _b(self):
        return self._backend if self._backend is not None else _sd()

    def play(self, x: np.ndarray, rate: int, volume: float = 1.0) -> None:
        if x.size == 0:
            raise ValueError("nothing to play")
        v = float(np.clip(volume, 0.0, 1.0))
        b = self._b()
        with self._lock:
            try:
                b.stop()
                b.play(np.clip(x * v, -1, 1).astype(np.float32), rate)
            except Exception as e:  # PortAudioError and friends
                self.playing = False
                raise AudioDeviceError(f"Playback failed: no usable output device ({e})") from e
            self.playing = True

    def stop(self) -> None:
        with self._lock:
            if self.playing:
                try:
                    self._b().stop()
                finally:
                    self.playing = False


def record(seconds: float, rate: int = 8000, *, consent: bool = False, backend=None) -> np.ndarray:
    """Record from the default microphone. Requires consent=True (an explicit user action)."""
    if not consent:
        raise PermissionError("Recording needs explicit consent (--i-consent on the command line, or the checkbox "
                              "in the UI)")
    if not (0 < seconds <= MAX_RECORD_S):
        raise ValueError(f"duration must be between 0 and {MAX_RECORD_S} s")
    b = backend if backend is not None else _sd()
    try:
        y = b.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="float32")
        b.wait()
    except Exception as e:  # noqa: BLE001
        msg = str(e).lower()
        if "permission" in msg or "denied" in msg or "access" in msg:
            raise MicrophonePermissionError("The microphone is blocked. Windows: Settings > Privacy & security > "
                                            "Microphone > allow desktop apps") from e
        raise AudioDeviceError(f"No usable microphone ({e})") from e
    return np.asarray(y, dtype=np.float64).reshape(-1)
