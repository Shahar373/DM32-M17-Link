# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Per-device frequency calibration: profiles, offline estimators and the rule that a correction is applied once.

Profile schema ``m17link.sdr.calibration.v1`` (JSON, one file per device serial in a directory the operator chooses).
Nothing here ever writes to a device: no Pluto ``xo_correction``, no EEPROM, no firmware variable. A profile is a
file on the host that the gateway or the lab tools read.

What is separated (sdr/docs/FREQUENCY_CALIBRATION.md):

* **Hardware oscillator error** of the SDR: the same fractional (ppm) error on its RX and TX LO, plus its sample
  clock. Measured against a reference of known frequency (a CW signal generator, or a calibrated transmitter).
* **RX correction / TX correction**: what is added to the LO frequency to cancel that error. They are stored
  separately because a lab may measure only one of them, and because a Pluto's RX and TX LO are separate PLLs.
* **Residual carrier offset** of one received transmission: the remote transmitter's own error plus whatever our
  correction left. The receiver's AFC (modem_rx) estimates it per transmission; it is *not* a device calibration.

The rule against applying a correction twice: the profile's correction goes into the LO (hardware), once, and is
recorded in the configuration as ``applied_by = <profile id>``. The AFC only ever estimates the residual. A
configuration that already carries a non-zero correction applied by the same profile is refused by
:func:`apply_profile`; a non-zero correction of unknown origin is refused too unless ``replace=True``.

Example (one historical lab observation, NOT a default): during one Pluto TX experiment a +3600 Hz TX correction
was used for one unit in one laboratory configuration. It must be measured per unit.
"""
from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import math
import pathlib
import re

import numpy as np

SCHEMA = "m17link.sdr.calibration.v1"
LABELS = ("SYNTHETIC", "FILE_REPLAY", "HARDWARE")
METHODS = ("m17-sync-residual", "cw-tone-fft", "manual")


@dataclasses.dataclass
class Measurement:
    """One estimate of a frequency error (measured minus expected), Hz."""
    error_hz: float
    uncertainty_hz: float
    n: int = 1
    method: str = "manual"


@dataclasses.dataclass
class CalibrationProfile:
    device_model: str
    serial: str
    uri: str = ""
    timestamp: str = ""
    reference_frequency_hz: float | None = None
    rx_error_hz: float | None = None              # measured: received frequency minus the reference
    tx_error_hz: float | None = None              # measured: transmitted frequency minus the wanted one
    rx_uncertainty_hz: float | None = None        # 1 sigma
    tx_uncertainty_hz: float | None = None
    method: str = "manual"
    n_measurements: int = 0
    temperature_c: float | None = None
    operating_conditions: str = ""
    notes: str = ""
    label: str = "SYNTHETIC"
    schema: str = SCHEMA

    def __post_init__(self):
        if self.label not in LABELS:
            raise ValueError(f"label must be one of {LABELS}")
        if self.method not in METHODS:
            raise ValueError(f"method must be one of {METHODS}")
        if not self.timestamp:
            self.timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

    # Sign conventions (both corrections are ADDED to the LO setting, as the gateway does:
    # rx_lo = f - lo_offset + rx_correction, tx_lo = f + tx_correction):
    #   RX: a signal measured e Hz above its true frequency means the receiver's LO is e Hz low; raising the LO
    #       setting by e moves the signal back: rx_correction = +rx_error.
    #   TX: a transmitter measured e Hz above the wanted frequency is e Hz high: tx_correction = -tx_error.
    @property
    def rx_correction_hz(self) -> float | None:
        return None if self.rx_error_hz is None else self.rx_error_hz

    @property
    def tx_correction_hz(self) -> float | None:
        return None if self.tx_error_hz is None else -self.tx_error_hz

    def ppm(self, error_hz: float | None) -> float | None:
        """Fractional error, only when the reference frequency is known (ppm is meaningless without it)."""
        if error_hz is None or not self.reference_frequency_hz:
            return None
        return error_hz / self.reference_frequency_hz * 1e6

    @property
    def profile_id(self) -> str:
        h = hashlib.sha256(f"{self.serial}|{self.timestamp}|{self.rx_error_hz}|{self.tx_error_hz}".encode())
        return f"{safe_serial(self.serial)}@{self.timestamp}#{h.hexdigest()[:8]}"

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d.update(rx_correction_hz=self.rx_correction_hz, tx_correction_hz=self.tx_correction_hz,
                 rx_error_ppm=self.ppm(self.rx_error_hz), tx_error_ppm=self.ppm(self.tx_error_hz),
                 profile_id=self.profile_id)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CalibrationProfile":
        if d.get("schema") != SCHEMA:
            raise ValueError(f"not a {SCHEMA} profile (schema {d.get('schema')!r})")
        names = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def safe_serial(serial: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]", "_", serial or "unknown")
    return s[:64] or "unknown"


class CalibrationStore:
    """Profiles as JSON files in a directory, one per serial (``<serial>.json``). Never touches a device."""

    def __init__(self, directory):
        self.dir = pathlib.Path(directory)

    def path(self, serial: str) -> pathlib.Path:
        return self.dir / f"{safe_serial(serial)}.json"

    def save(self, profile: CalibrationProfile) -> pathlib.Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self.path(profile.serial)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(profile.to_dict(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(p)
        return p

    def load(self, serial: str) -> CalibrationProfile | None:
        p = self.path(serial)
        if not p.exists():
            return None
        return CalibrationProfile.from_dict(json.loads(p.read_text(encoding="utf-8")))

    def list(self) -> list[str]:
        return sorted(p.stem for p in self.dir.glob("*.json")) if self.dir.exists() else []


# ---- estimators -----------------------------------------------------------------------------------------------------
def estimate_tone_offset(z: np.ndarray, rate: float, expected_hz: float = 0.0, *, search_hz: float = 20_000.0
                         ) -> dict:
    """Frequency of a CW reference tone in complex IQ: Blackman-windowed FFT peak (zero-padded 4x) refined by a
    quadratic fit on the log magnitude. Returns the error (measured - expected) with a 1-sigma uncertainty from the
    Cramer-Rao bound for the measured SNR, never below a resolution floor (1 % of a bin)."""
    z = np.asarray(z, np.complex128)
    n = len(z)
    if n < 64:
        raise ValueError("too few samples for a tone estimate")
    w = np.blackman(n)
    nfft = 1 << int(math.ceil(math.log2(n * 4)))
    spec = np.abs(np.fft.fft(z * w, nfft)) ** 2
    f = np.fft.fftfreq(nfft, 1 / rate)
    m = np.abs(f - expected_hz) <= search_hz
    if not m.any():
        raise ValueError("search window outside the sampled band")
    idx = np.nonzero(m)[0]
    k = int(idx[np.argmax(spec[idx])])
    a, b, c = (np.log(spec[(k + d) % nfft] + 1e-300) for d in (-1, 0, 1))
    den = a - 2 * b + c
    delta = 0.5 * (a - c) / den if den < 0 else 0.0
    fhat = f[k] + delta * rate / nfft
    # per-sample SNR from a least-squares fit of the tone at the estimated frequency
    e = np.exp(2j * np.pi * fhat * np.arange(n) / rate)
    amp = np.vdot(e, z) / n
    res = z - amp * e
    snr = max(float(abs(amp) ** 2) / max(float(np.mean(np.abs(res) ** 2)), 1e-300), 1e-12)
    crlb = math.sqrt(6.0 / ((2 * math.pi) ** 2 * snr * n * (n * n - 1.0))) * rate     # Rife & Boorstyn (1974)
    floor = 0.01 * rate / n
    return {"measured_hz": float(fhat), "error_hz": float(fhat - expected_hz),
            "uncertainty_hz": float(max(crlb, floor)), "snr_db": round(10 * math.log10(snr), 1),
            "method": "cw-tone-fft", "samples": n,
            "note": "uncertainty: Cramer-Rao bound at the measured SNR, floor 1 % of the 1/T resolution"}


def estimate_m17_offset(z: np.ndarray, rate: float, offset_hz: float, *, block: int = 50_000,
                        nominal_hz: float = 0.0) -> dict:
    """Carrier offset of the M17 transmissions in a recording: the ModemReceiver's AFC estimate plus the sync fit's
    residual (``cfo_total_hz``), one value per valid frame event. Median, MAD-based 1-sigma uncertainty of the median,
    count. ``nominal_hz``: where the carrier should be relative to ``offset_hz`` (normally 0)."""
    from .modem_rx import ModemReceiver
    vals: list[float] = []
    holder: dict = {}

    def on_event(d):
        ev = d.get("event")
        if ev in ("lsf", "packet", "stream") and (d.get("crc_ok") or d.get("trusted")) and "rx" in holder:
            v = holder["rx"].m.get("cfo_total_hz")
            if v is not None:
                vals.append(float(v))

    rx = ModemReceiver(rate, offset_hz, label="CALIBRATION", afc=True, on_event=on_event)
    holder["rx"] = rx
    z = np.asarray(z, np.complex64)
    for i in range(0, len(z), block):
        rx.feed(z[i:i + block])
    rx.flush()
    msgs = rx.decoder.stages.c.get("message_decoded", 0)
    rx.close()
    if not vals:
        return {"n": 0, "error_hz": None, "uncertainty_hz": None, "messages": msgs, "method": "m17-sync-residual",
                "note": "no valid M17 frame: nothing to measure"}
    v = np.array(vals) - nominal_hz
    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med))) * 1.4826
    # 1-sigma of the median ~ 1.25 sigma / sqrt(n); never below the sync fit's resolution (~10 Hz)
    unc = max(1.2533 * mad / math.sqrt(len(v)), 10.0)
    return {"n": len(v), "error_hz": round(med, 1), "uncertainty_hz": round(unc, 1), "spread_hz": round(mad, 1),
            "messages": msgs, "method": "m17-sync-residual",
            "note": ("error = received carrier - expected: the remote transmitter's error plus this receiver's. With a "
                     "reference transmitter of known accuracy it measures the receiver; otherwise it is a link "
                     "offset, not a device calibration.")}


def analyze_recording(path, *, method: str = "m17-sync-residual", offset_hz: float | None = None,
                      expected_hz: float = 0.0, max_seconds: float = 120.0) -> dict:
    """A calibration report from a SigMF or raw recording (read through sources.FileSource). ``offset_hz``: where
    the channel is relative to the recording's centre (default: the SigMF's ``m17link:offset_hz``, else 0)."""
    import json as _json
    from .sources import FileSource
    p = pathlib.Path(path)
    meta_path = p if p.suffix == ".sigmf-meta" else p.with_suffix(".sigmf-meta")
    g = {}
    if meta_path.exists():
        g = _json.loads(meta_path.read_text(encoding="utf-8")).get("global", {})
    src = FileSource(str(path))
    src.open()
    parts, n = [], 0
    limit = int(max_seconds * src.rate)
    try:
        while n < limit:
            try:
                b = src.read()
            except EOFError:
                break
            parts.append(b.z)
            n += len(b.z)
    finally:
        src.close()
    z = np.concatenate(parts)[:limit] if parts else np.zeros(0, np.complex64)
    off = offset_hz if offset_hz is not None else float(g.get("m17link:offset_hz", 0.0) or 0.0)
    if method == "cw-tone-fft":
        est = estimate_tone_offset(z, src.rate, off + expected_hz)
    elif method == "m17-sync-residual":
        est = estimate_m17_offset(z, src.rate, off, nominal_hz=expected_hz)
    else:
        raise ValueError(f"unknown method {method!r}")
    label = "SYNTHETIC" if src.label == "SYNTHETIC" else "FILE_REPLAY"
    return {"label": label, "recording": str(path), "rate_hz": src.rate, "centre_hz": src.centre_hz,
            "offset_hz": off, "seconds": round(len(z) / src.rate, 3), "estimate": est,
            "ppm": (est["error_hz"] / src.centre_hz * 1e6
                    if est.get("error_hz") is not None and src.centre_hz else None),
            "note": "ppm only when the recording's centre frequency is known"}


def profile_from_report(report: dict, *, device_model: str, serial: str, uri: str = "", direction: str = "rx",
                        reference_frequency_hz: float | None = None, **kw) -> CalibrationProfile:
    est = report["estimate"]
    if est.get("error_hz") is None:
        raise ValueError("the report holds no measurement")
    ref = reference_frequency_hz or report.get("centre_hz")
    fields = {f"{direction}_error_hz": est["error_hz"], f"{direction}_uncertainty_hz": est["uncertainty_hz"]}
    return CalibrationProfile(device_model=device_model, serial=serial, uri=uri, reference_frequency_hz=ref,
                              method=est["method"], n_measurements=int(est.get("n", 1) or 1),
                              label=report.get("label", "FILE_REPLAY"), **fields, **kw)


# ---- applying a profile once --------------------------------------------------------------------------------------
class DoubleCorrection(ValueError):
    pass


def apply_profile(cfg: dict, profile: CalibrationProfile, *, replace: bool = False) -> dict:
    """Return the configuration values for the profile's hardware (LO) correction.

    ``cfg`` keys read: ``rx_freq_correction_hz``, ``tx_freq_correction_hz``, ``applied_by`` (the profile id that
    set them). Refused (DoubleCorrection) when the same profile was already applied with a non-zero correction, or a
    non-zero correction of another origin is present and ``replace`` is False. The AFC is never given the profile's
    value: it only estimates the residual."""
    rx0 = float(cfg.get("rx_freq_correction_hz") or 0)
    tx0 = float(cfg.get("tx_freq_correction_hz") or 0)
    by = cfg.get("applied_by")
    pid = profile.profile_id
    if (rx0 or tx0) and by == pid:
        raise DoubleCorrection(f"profile {pid} is already applied ({rx0:+.0f} / {tx0:+.0f} Hz): not adding it again")
    if (rx0 or tx0) and not replace:
        raise DoubleCorrection(f"a correction is already configured ({rx0:+.0f} / {tx0:+.0f} Hz, applied by "
                               f"{by or 'unknown'}); pass replace=True to replace it, never to add to it")
    rx = profile.rx_correction_hz
    tx = profile.tx_correction_hz
    return {"rx_freq_correction_hz": int(round(rx)) if rx is not None else int(rx0),
            "tx_freq_correction_hz": int(round(tx)) if tx is not None else int(tx0),
            "applied_by": pid, "replaced": bool(rx0 or tx0),
            "afc_prior_hz": 0.0,
            "rule": "the profile corrects the LO once; the AFC estimates only the residual (its prior stays 0)"}
