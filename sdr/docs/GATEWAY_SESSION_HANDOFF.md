# Hand-off to the gateway session (from the SDR modem session)

To: the session that owns `gateway/` (PR `feature/gateway`, first reviewed at `eacd1df`, rechecked at `68d63a0`).
From: the SDR modem session, branch `feature/sdr-modem`.
This branch changed **no file outside `sdr/`**, apart from one new workflow, `.github/workflows/sdr-modem-ci.yml`.
Every item below is a proposal. The gateway session decides, edits its own files and owns the tests. Details and
evidence are in [GATEWAY_INTEGRATION_CONTRACT.md](GATEWAY_INTEGRATION_CONTRACT.md).

## Proposed changes, in priority order

| # | File in `gateway/` | Change | Why | Evidence (label) |
|---|---|---|---|---|
| G1 | `radio/pluto/__init__.py` `channel_busy()`; `radio/scheduler.py` | Return `True` (not `None`) when the demodulator is absent, and treat `None` as busy in the scheduler | Today "don't know" means "clear to transmit" | code reading (HOST) |
| G2 | `radio/modem.py` `M17Demodulator.__init__` | `Decoder` → `m17link_sdr.modem_rx.ModemReceiver`, **and** in `_event` read `d.get("offset_total_hz", d["offset"])` for `carrier_offset_hz` (two lines) | AFC ±8 kHz and a narrower channel filter. Baseline 0 % at \|CFO\| ≥ 5 kHz, CNR 8–12 dB; modem 94–96 % (CNR 8) and 100 % (CNR 12) at 5–7 kHz | CFO and CNR sweeps, n=100 per point (SYNTHETIC); gateway unit + integration tests 257/257 with both lines at `68d63a0` (HOST, scratch). With only the first line, 3 carrier-offset tests fail (the gateway would report the residual, about 0 Hz) |
| G3 | `radio/modem.py` voice | Use `m17link_sdr.voice.VoiceAssembler` (or `ModemSession`) in place of payload concatenation | A lost frame shortens the audio, a duplicate repeats it, untrusted frames are mixed in | `sdr/tests` voice-assembler tests; golden 3200/1600 bit-exact loopback (SYNTHETIC) |
| G4 | `radio/pluto/__init__.py` `channel_busy()` | Read `ModemSession.channel_busy()` (ActivityDetector) in place of `dec._rf_on` | `_rf_on` is "the decoder sees a carrier". It does not see non-M17 users, and it does not go stale | activity tests: noise → IDLE, M17 → M17_DETECTED, FM → OTHER_ACTIVITY (SYNTHETIC) |
| G5 | `radio/pluto/__init__.py` `_iq_for()` | Use `m17link_sdr.modem_tx.shape()` (2 ms raised-cosine ramp) in place of zero padding; keep a single back-off | Without a ramp, energy beyond ±12.5 kHz is −43.8 dBc; with it, −72.7 dBc (key clicks) | waveform analyzer (SYNTHETIC) |
| G6 | `radio/pluto/__init__.py` | `rx_rf_bandwidth` ≥ 2·(lo_offset + 7 kHz); 400 kHz at the 100 kHz offset | 200 kHz puts the channel at the analog filter edge | `hw.pluto.validate()` rule; not measured (SDR-PL-04) |
| G7 | packaging (K18) | Depend on `m17link-sdr` (`pip install ./sdr`) **or** vendor it, never both in one environment | An installed copy shadows the `_paths.py` checkout copy (observed) | clean-venv install (HOST); `m17link-sdr doctor` |
| G8 | configuration docs | State the correction sign convention: `rx_correction = +measured RX error`, `tx_correction = −measured TX error` | A sign mix-up doubles the error | calibration unit test (HOST) |
| G9 | telemetry/UI | Show `SignalReport.snr_db` (estimated) and keep `rssi_dbm` empty unless calibrated | `snr_db` is now filled; dBm is not calibrated | telemetry tests (SYNTHETIC) |

## Not proposed

- Any change to keying, `tx_enabled`, arming, LO power-down or attenuation. Those stay entirely gateway-owned.
  `m17link_sdr.hw.halfduplex` is a reference state machine with tests, not a replacement.
- Any default frequency correction. The +3600 Hz seen once on one Pluto is not a default.

## How to check G2 locally (no hardware)

With the two G2 lines applied, from `gateway/` (needs `pytest-asyncio`, `httpx` and `python-multipart`):

```bash
PYTHONPATH=vgw python -m pytest -q tests/unit tests/integration
```

From the repository root:

```bash
PYTHONPATH=sdr:host/sdk/python python sdr/examples/gateway_adapter.py
```

Use either the vendored copy of `sdr/` or an installed `m17link-sdr`, not both (G7).

## Physical tests this depends on

SDR-PL-01…SDR-PL-15 in [LAB_VALIDATION_HE.md](LAB_VALIDATION_HE.md), with a mapping to the gateway's PL-1…PL-6,
SP-1…SP-4 and DM-1…DM-4 in [HARDWARE_VALIDATION_MATRIX.md](HARDWARE_VALIDATION_MATRIX.md). None of them has run.
