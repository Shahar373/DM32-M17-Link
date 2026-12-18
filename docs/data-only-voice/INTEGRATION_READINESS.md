<!-- SPDX-License-Identifier: MIT -->
# Integration-readiness matrix (Session 4, PR #39)

Labels as in `FEATURE_READINESS.md`. **HARDWARE_VERIFIED appears nowhere.** Nothing here transmitted, flashed or used
Telegram. Product decision unchanged: **no voice message is stored on the DM32**; live PTT and live playback only. Voice
storage, history and audio files belong to the Gateway and Telegram.

| Capability | RC2-core (frozen RC1 + core) | RC2-next (`m17link-preview-next`) | Gateway (PR #23, open) | Raspberry Pi (Debian 13 ARM64, Py 3.13.5) |
|---|---|---|---|---|
| Voice 3200 / 1600 stream <-> payloads | HOST_VERIFIED (core lib is shared) | upstream voice, unchanged | `bridge.to_radio/to_telegram` are the proposed calls; **not wired** | package ready; **PI_VERIFIED only after the operator runs it**; CI runs the same suite on `debian:trixie` ARM64 |
| Telegram OGG -> M17 -> IQ -> receiver -> audio | SIMULATION_VERIFIED | n/a (host chain) | not exercised | same, via `run_pi_validation.sh` |
| Simulated PTT -> M17 -> IQ -> Gateway rx -> OGG | SIMULATION_VERIFIED | n/a | not exercised against `VoiceService` | same |
| Impairments (CFO, SRO, fading, burst loss, interruption, turnaround) | SIMULATION_VERIFIED (synthetic IQ) | n/a | - | same; 200 us / 0.7 multipath is a known failure |
| DATA ONLY (mode C) over the C layer | HOST_VERIFIED | **not in any firmware image** (BLOCKED: firmware integration) | - | HOST_VERIFIED loopback + simulated throughput |
| Reliability vs F7 | no F7 | F7 not implemented (proposal); VD ack is queued, not immediate | retry rules in the proposal; one owner per message modelled in `dataonly/f7.py` (SIMULATION_VERIFIED) | - |
| Firmware memory cost | - | ARM cross-compiled proxy: ~2.2 KB code, <=104 B stack, 0.8-4.4 KB RAM; **C-SKY link BLOCKED** (firmware session) | - | - |
| Persistent voice storage | **none (decision)** | **none (decision)** | allowed (Gateway DB / Telegram) | allowed |
| Delivery levels | - | - | Gateway received / submitted / transmitted; **"played on handheld" is never produced** | - |

## Gates before a status can be raised
1. **Gateway**: merge PR #23, then call `bridge` from `VoiceService` and run `tests/datavoice/test_e2e.py` against it (IR-S4-1).
2. **RC2-next**: F7 immediate ack + capability bit (Session 1) -> re-run `test_f7_*` against the real behaviour (IR-S4-2).
3. **C-SKY cost**: firmware session builds `m17l_aplmin.c` with the pinned toolchain and reports flash/RAM/`m17_stack` (IR-S4-3).
4. **Pi**: operator runs `datavoice/pi/run_pi_validation.sh` on the Pi and returns the zip (Hebrew steps in `PI_INSTALL_HE.md`).
5. **Radio**: the Hebrew physical checklist (`HARDWARE_CHECKLIST_HE.md`) is the only route to HARDWARE_VERIFIED.

## CI evidence (GitHub Actions, commit f453ad1)
- `datavoice-ci.yml` / `suite (3.12)` and `suite (3.13)` (Ubuntu x86_64): **132 collected, 132 executed, 0 skipped**, guard ok.
- `debian13-arm64` (`debian:trixie` container on an ARM64 runner, **aarch64, Python 3.13.5**, ffmpeg 7.1.6): 132 collected,
  131 executed, **1 skipped** (path F needs the optional radio-fx native build; allowed by `--max-skipped 1`), guard ok,
  Pi validation script PASS. This is a CI container, **not a physical Raspberry Pi**: label HOST_VERIFIED, not PI_VERIFIED.
