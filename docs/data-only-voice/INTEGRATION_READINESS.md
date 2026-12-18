<!-- SPDX-License-Identifier: MIT -->
# Integration-readiness matrix (Session 4, PR #39)

Labels as in `FEATURE_READINESS.md`: IMPLEMENTED, SIMULATION_VERIFIED, HOST_VERIFIED, PI_VERIFIED, HARDWARE_VERIFIED, BLOCKED.
**HARDWARE_VERIFIED appears nowhere.** Nothing here transmitted, flashed, connected to a radio/SDR or used Telegram.
**Product decision (unchanged): no voice message is stored on the DM32.** Live PTT and live playback only. Voice storage, history
and audio files belong to the Gateway (`<data_dir>/voice`, retention settings) and Telegram.

Columns: **RC2-core** = frozen RC1 + core library; **RC2-next** = `m17link-preview-next` (develop) and, separately,
**PR #40** = `m17link-preview-reliable`; **Gateway** = PR #23 head, exercised in an isolated worktree; **Pi** = Debian 13 ARM64, Python 3.13.5.

| Capability | RC2-core | RC2-next / PR #40 | Gateway (PR #23, open) | Raspberry Pi |
|---|---|---|---|---|
| Voice 3200 stream <-> payloads, Telegram OGG <-> M17 | HOST_VERIFIED | upstream voice, unchanged | **SIMULATION_VERIFIED through the real `VoiceService` + `M17Modulator`/`M17Demodulator` + synthetic IQ** (CFO, burst loss, half-duplex) | CI container (aarch64, 3.13.5): HOST_VERIFIED; **PI_VERIFIED only after the operator runs the package** |
| Voice 1600 | HOST_VERIFIED | upstream | **defect G-1: airtime x2 in the Gateway's `voice_engine.py`** (patch provided, not applied: not our tree); 3200 is the default and is correct | same |
| DM32 PTT -> Gateway -> OGG | SIMULATION_VERIFIED (simulated PTT) | n/a | SIMULATION_VERIFIED | same |
| Half-duplex transitions (own TX blanked, reply heard once, gaps 20 ms - 1 s) | SIMULATION_VERIFIED | n/a | SIMULATION_VERIFIED | same |
| Channel impairments | SIMULATION_VERIFIED; multipath limitation **diagnosed** (ISI, phase dependent, SDR-side) | n/a | - | same |
| Reliable text (VD ack, retries) | no | **PR #40: IMPLEMENTED + host unit-tested (86+19 checks), off by default, in no shipped profile; not on a radio**. Model constants == header (CI) | `core/delivery.py` agrees on the bound (3), differs on timing (fixed 30 s vs 6/12/18 s: safe). **Nothing sends ACKREQ yet; the Gateway does not acknowledge. Defect G-2 (dedup)** | - |
| DATA ONLY (mode C) over the bounded C layer | HOST_VERIFIED | **not in any firmware image** (BLOCKED: IR-S4-3) | status model only (`core/dataonly.py`, simulator) | HOST_VERIFIED loopback + throughput |
| C layer cost | - | **csky-elf-gcc 14.2.0 ck803s -Os: 2.4 KB code, 88 B stack, 2.3 KB RAM (1024 B message slot); compiled object, not linked** | - | - |
| Persistent voice storage | **none** | **none** | allowed | allowed |
| Delivery levels | - | - | gateway received / submitted / transmitted / app delivered; **"played on the handheld" is never produced** | - |

## What blocks each status
1. **Gateway** (merge PR #23, then): fix G-1 (`patches/gateway-voice-engine-1600.patch`) and G-2 (dedup key = src + id + type + CRC, 10 min);
   implement the receiver role (acknowledge once per copy after >= 400 ms, never a broadcast, behind the TX gate) and the sender role
   (same bytes, <= 3 on-air copies) from PR #40 section 8. Then remove the two `xfail` markers (the CI job turns red when it is time).
2. **RC2-next / PR #40**: decide whether `CONFIG_M17LINK_RELIABLE` goes into a profile; an on-air test of the real ack timing is operator-only
   (`HARDWARE_CHECKLIST_HE.md`). Until then the 400 ms turnaround and the 6 s window are unmeasured on air.
3. **C-SKY integration of DATA ONLY**: see `HANDOFF.md` "What remains for firmware integration".
4. **Pi**: the operator runs `datavoice/pi/run_pi_validation.sh` and returns the zip.
5. **SDR**: equaliser for ISI (optional, IR-S4-7); confirm the noiseless-gap behaviour of the new floor estimator (IR-S4-8).

## CI evidence
- `datavoice` / `suite (3.12, 3.13)` (x86_64) and `debian13-arm64` (`debian:trixie`, aarch64, Python 3.13.5): the suite with a skip guard
  (see the workflow run of the current head; the numbers are in the PR conversation, not frozen here).
- `integration` (informational, `continue-on-error`): checks out `feature/gateway` and `claude/reliable-messaging`, runs the real-adapter
  tests, the Gateway's own dv-engine tests and the firmware's own reliable-messaging unit tests. A CI container is **not** a Raspberry Pi.
