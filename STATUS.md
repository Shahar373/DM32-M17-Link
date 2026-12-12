# Status

Last updated: 2026-12-12, branch `claude/stoic-goldberg-go1z0c`.

**Status labels:**
- **IMPLEMENTED**: the code exists.
- **HOST_VERIFIED**: automated tests ran on a PC and passed.
- **SIMULATION_VERIFIED**: verified in a simulator or with synthetic signals.
- **BUILD_VERIFIED**: compiled for the target, and size and stack were measured.
- **HARDWARE_UNVERIFIED**: never run on the radio or an SDR.
- **HARDWARE_VERIFIED**: measured on real equipment. **Nothing in this repository has this label yet.**
- **BLOCKED**: waiting on something named.

> **Nothing was flashed or transmitted.** A host or simulation pass is never hardware verification.

## Phases

| # | Phase | Status | Evidence / blocker |
|---|---|---|---|
| 0 | Repository and upstream audit | **HOST_VERIFIED** | [UPSTREAM_AUDIT](docs/development/UPSTREAM_AUDIT.md). SHAs pinned in `upstream/README.md` and `firmware/upstream.lock`; licenses read from each LICENSE file |
| 1 | Reproducible RadioFoundry baseline build and resource analysis | **BUILD_VERIFIED** | Toolchain fetched by digest; 5 profiles built; [firmware/profiles.md](firmware/profiles.md). RadioFoundry host suite on our overlay tree: 314 programs, 1,392,821 checks, 0 failures |
| 2 | Independent M17 reference and conformance harness | **HOST_VERIFIED** | Official m17-conformance f11283b: 969 pass, 0 fail, 17 info |
| 3 | Host-side packet and stream decoding | **HOST_VERIFIED** | test_core (1233 checks), test_pipeline |
| 4 | Synthetic IQ generation and offline SDR decoding | **SIMULATION_VERIFIED** | `m17link gen`, SigMF, replay adapter, sweep in `tests/simulation/sweep_results.md`. No real capture decoded yet: HARDWARE_UNVERIFIED |
| 5 | Codec 2 integration and voice decoding | **HOST_VERIFIED** | Codec 2 c7d739e via dlopen; 3200 and 1600 round trips in test_pipeline |
| 6 | Firmware M17 capability and KISS host interface | **BUILD_VERIFIED** (firmware), HOST_VERIFIED, HARDWARE_UNVERIFIED | M17 KISS TNC integrated into RadioFoundry PR 1593 by overlay 0002 (`CONFIG_M17LINK_KISS`, in the `daily*` profiles): RX streams and packets to the host, host packet TX only after local arming. Image links and passes the stack check; firmware-tree host tests pass. Stream TX from the host: not written |
| 7 | Firmware UI/UX and simulator | **SIMULATION_VERIFIED** | Design simulator: 22 screens × 2 themes, 51 tests. Firmware UI: Tools > M17 host link and the "Host TX?" question (default No) in RadioFoundry's UI, 9 `uiSim` navigation checks in `run-ui`, screenshots in `docs/ui-ux/firmware/`. The 22-scenario mapping is in [FIRMWARE_UI.md](docs/ui-ux/FIRMWARE_UI.md) |
| 8 | M17Link Studio | **HOST_VERIFIED** | PySide6 app, 8 tests offscreen; screenshots in `docs/ui-ux/studio/` |
| 9 | OnAir plugin | **HOST_VERIFIED** (stand-in host) | ABI v1 header verified byte-identical across OnAir v4.3.0, v5.1 and HEAD. Reproducible `.onairplugin` with Linux and Windows libraries; [ONAIR.md](docs/install/ONAIR.md). **Not loaded in real OnAir yet** |
| 10 | Hardware validation, DM32 + RSP1B | **BLOCKED** (operator) | Readiness kit ready ([READINESS_KIT.md](docs/hardware/READINESS_KIT.md)): first image `daily-rx-only`, backup/recovery checklist, bench checklist. Needs the operator's approval to flash |
| 11 | Bidirectional lab validation with PLUTO | **BLOCKED** (operator) | Needs licensed operator, dummy load or attenuated cable, own frequency |
| 12 | Reliable application-layer communication | **BLOCKED** (on 10) | Firmware carries packets both ways and streams RX only; measured goodput in [THROUGHPUT.md](docs/development/THROUGHPUT.md) is simulated |
| 13 | Second DM32 interoperability | **BLOCKED** | Only one DM32 exists |
| 14 | Android and future | not started | |

## Components

| Component | Label(s) | Notes |
|---|---|---|
| `core/` M17 PHY, FEC, frames, receiver | HOST_VERIFIED | Conformance 969/0; ASan/UBSan clean |
| `core/` IQ front end | SIMULATION_VERIFIED | Synthetic 240 kS/s and 1.92 MS/s, ±3 kHz offsets |
| `host/kiss` + Python KISS/SDK | HOST_VERIFIED | 13,841 C checks (fuzz included), 18 Python tests |
| `host/sdk/.../tnc_sim.py` | SIMULATION_VERIFIED | Clearly labelled SIMULATION in GET_INFO capabilities |
| `firmware/host_interface/m17_tnc.c`, `m17link_port.c` | HOST_VERIFIED, BUILD_VERIFIED | 37 + 37 checks; compiled into the `daily*` images through overlay 0002 |
| Firmware profiles | BUILD_VERIFIED, HARDWARE_UNVERIFIED | 9 profiles; `daily` 65.62 % flash / 81.77 % RAM (target ≤ 90 % met). See [RESOURCE_REPORT.md](firmware/RESOURCE_REPORT.md) |
| `lab-rx-only` TX lock-out | BUILD_VERIFIED | Board `tx` is 4 bytes (`movi r0,0; rts`) in the binary; `pa_select` and `key_tx` are eliminated |
| FM, DMR Tier II, airband RX, broadcast RX, networking stack preservation | HOST_VERIFIED (upstream host tests), HARDWARE_UNVERIFIED | Every profile keeps them; [REGRESSION.md](docs/development/REGRESSION.md) |
| UI design simulator | SIMULATION_VERIFIED | |
| Studio + CPS | HOST_VERIFIED | `write_to_radio` is gated and not implemented (raises) |
| OnAir plugin | HOST_VERIFIED | Only `onair_plugin_entry` exported |
| Replay adapter | HOST_VERIFIED | cf32/ci16/ci8/cu8/rf32 |
| Synthetic SigMF recordings | SIMULATION_VERIFIED | 9 recordings, all decode as expected; `captures/synthetic/MANIFEST.md` |
| Voice quality | HOST_VERIFIED | Concealment and trust fixes; regression gate in CI; [VOICE_QUALITY.md](docs/development/VOICE_QUALITY.md) |
| Independent cross-check (SP5WWP, separate process) | HOST_VERIFIED (synthetic): stream mode both directions PASS, 8/8 payloads | [CROSSCHECK.md](docs/development/CROSSCHECK.md) |
| Soapy adapter | IMPLEMENTED, HARDWARE_UNVERIFIED | Receive only |
| Windows build | BUILD_VERIFIED (MinGW cross) | x64 zip package with SHA-256 (`package_windows.sh`), [WINDOWS.md](docs/install/WINDOWS.md). Not executed here; the CI MSVC job runs a CLI round trip on GitHub |
| CI | IMPLEMENTED | `.github/workflows/ci.yml`; first run happens on GitHub |
