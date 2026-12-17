# Integration proposals outside `sdr/`

This branch changed only `sdr/` and added `.github/workflows/sdr-modem-ci.yml`. Each item below belongs to another
owner. The gateway items (G1–G9) are in [GATEWAY_SESSION_HANDOFF.md](GATEWAY_SESSION_HANDOFF.md).

## Core (`core/`, M17Link Core)

| # | Proposal | Evidence | Risk |
|---|---|---|---|
| P1 | Expose the IQ front end's channel bandwidth in the public API (already a parameter of `IqReceiver` in the bindings) and document 6 kHz as the recommended value for receivers with AFC | `channel_bw` sweep: at CNR 5 dB, 8 kHz 14 %, 6 kHz 35 %, 5 kHz 40 %; at CNR ≥ 8 dB no difference (n=100 per point, SYNTHETIC) | low. Without AFC, a narrower filter cuts an off-frequency signal earlier, so keep 8 kHz as the core default |
| P2 | A coherent (or multi-symbol non-coherent) 4FSK demodulator as an alternative to the FM discriminator | Both receivers lose most packets below about 6 dB CNR. The discriminator's threshold is the limit, not the FEC | medium–high: new DSP in C. Needs the m17ref/SP5WWP cross-checks and the conformance suite to stay green |
| P3 | Report the sync-fit frequency offset with every LSF/packet/stream event (already done) **and** the decoder's internal sample index at a fixed reference (the input, not 48 kS/s since the last rebuild) | The modem layer has to keep its own clock (`n_out/rate`) because the event sample restarts at each decoder rebuild | low |
| P4 | A "carrier present" flag that is independent of M17 sync, from the core's channel filter output | `channel_busy` today relies on the decoder's `_rf_on` or on the modem layer's FFT | low |

## Firmware (`firmware/`, DM32)

| # | Proposal | Evidence | Risk |
|---|---|---|---|
| F1 | None needed for receive. The modem tolerates a DM32 frequency error up to ±8 kHz (SYNTHETIC) | CFO sweeps | — |
| F2 | When the lab measures the DM32's TX frequency error and deviation (SDR-PL-05/06), record them in the firmware validation docs, per radio. No firmware change | — | — |

The RC1 image and `firmware/upstream.lock` are untouched. Nothing is proposed for them.

## CI (`.github/workflows/`)

| # | Proposal | Note |
|---|---|---|
| C1 | `sdr-modem-ci.yml` (added): host x86_64 and ARM64 (`ubuntu-24.04-arm`) jobs, clean install, `compat-check`, `sdr/tests`, `tests/sdr`, short sweeps, benchmark artefacts. Weekly/manual: the full campaign and a 30-minute endurance run | read-only permissions; no binaries uploaded; `tests/tools/test_ci_policy.py` passes |
| C2 | Optionally add `sdr/tests` to `ci.yml`'s `linux` job instead | `ci.yml` is not changed by this branch; its required check names are kept |

## Repository documentation

STATUS.md, ROADMAP.md and the docs index are root-level and are not changed by this branch. Suggested one-line
STATUS entry for the owner of STATUS.md:

> SDR modem layer (`sdr/`, `feature/sdr-modem`): AFC ±8 kHz, 6 kHz channel filter, voice assembly by FN, channel
> activity, telemetry, TX burst shaping, Pluto HAL with a fake IIO device, lab CLI. SYNTHETIC/HOST verified; no
> hardware.
