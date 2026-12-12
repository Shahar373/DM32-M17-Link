# Status

Last updated: 2026-12-12 (Phase 4, Alpha 0.2), branch `claude/stoic-goldberg-go1z0c`.

**Alpha 0.2** is the hardware-validation candidate for the operator's DM-32UV (DM32.NRF.01.049, RF Rev. A) and is
**not install-ready** ([ALPHA_0.2.md](docs/release/ALPHA_0.2.md)); it supersedes Alpha 0.1, whose install and
recovery steps were wrong for this radio. CI builds it as the `M17Link-alpha-0.2` artifact. Software and hardware
gates are kept apart in [READINESS_MATRIX.md](docs/release/READINESS_MATRIX.md); results from DM32-Trunking on the
same radio are labelled HISTORICALLY_VERIFIED (other firmware) and pass no M17Link gate. Hardware gates G0, HW0–HW9
and the TX gates H1/H2 are open. Next operator action: G0 (Windows validation and the offline preflight), then HW0
(read-only identification).

**Phase 5B (in progress): RX+TX is now the primary line.**
- `m17link-daily` and `m17link-experimental` are BUILD_VERIFIED, with the TX guard of overlay 0004
  ([TX_AUTHORIZATION.md](docs/architecture/TX_AUTHORIZATION.md)).
- Neither is published, because both link c2fx.
- The operator plan is receive first, then separately approved transmission into a dummy load
  ([RXTX_OPERATOR_TEST_PLAN.md](docs/release/RXTX_OPERATOR_TEST_PLAN.md)).
- `m17link-experimental` now plays and sends Codec 2 1600 voice+data on the radio itself (overlay 0005).
  IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED. Its real-time behaviour on the DM32 is unmeasured.
- 1600 decoder optimised (−12 % ARM-proxy instructions, quality unchanged); estimate for the radio ≈ 25.7 ms
  average and ≈ 32.9 ms worst case per 40 ms frame. That is an estimate, not a measurement; the 25–30 ms worst-case
  target is not met by estimate. The firmware now times every 1600 half and the codec bench times 1600 with no RF
  ([CODEC2_NATIVE_RESEARCH.md §10](docs/development/CODEC2_NATIVE_RESEARCH.md)).
- Encoder pitch tested against known-pitch signals: as accurate as the reference encoder; CI gate added.
- Licence paths: [CODEC2_LICENCE_PATHS.md](docs/development/CODEC2_LICENCE_PATHS.md). Standalone voice+data design:
  [STANDALONE_VOICE_DATA.md](docs/architecture/STANDALONE_VOICE_DATA.md) (not implemented).
- Next operator action: R0 (build and preflight on the PC) and G0/HW0, then R1–R3 receive-only on `m17link-daily`.
- Alpha 0.2 (RX-only) is unchanged.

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
| 6 | Firmware M17 capability and KISS host interface | **BUILD_VERIFIED** (firmware), HOST_VERIFIED, HARDWARE_UNVERIFIED | M17 KISS TNC integrated into RadioFoundry PR 1593 by overlay 0002 (`CONFIG_M17LINK_KISS`, in the `daily*` profiles): RX streams and packets to the host, host packet TX only after local arming. Phase 3: host data streams and host-encoded voice+data (1600) TX through the same TX gate, TOT and 10.5 s cap; Codec 2 1600 is relayed to the host, not played on the radio (c2fx is 3200 only). Images link and pass the stack check; firmware-tree host tests pass |
| 7 | Firmware UI/UX and simulator | **SIMULATION_VERIFIED** | Design simulator: 22 screens × 2 themes, 51 tests. Firmware UI: Tools > M17 host link and the "Host TX?" question (default No) in RadioFoundry's UI, 14 `uiSim` checks in `run-ui` (Phase 3: the page shows the serial port's protocol and host stream counters), screenshots in `docs/ui-ux/firmware/`. The 22-scenario mapping is in [FIRMWARE_UI.md](docs/ui-ux/FIRMWARE_UI.md) |
| 8 | M17Link Studio | **HOST_VERIFIED** | PySide6 app with nine tabs (Phase 3: SDR research, Communication, Networking, full CPS with backup/restore), 15 tests offscreen; UI responsiveness under load p95 61 ms; gallery in `docs/ui-ux/studio/` |
| 9 | OnAir plugin | **HOST_VERIFIED** (stand-in host) | ABI v1 header verified byte-identical across OnAir v4.3.0, v5.1 and HEAD. Reproducible `.onairplugin` with Linux and Windows libraries; [ONAIR.md](docs/install/ONAIR.md). **Not loaded in real OnAir yet** |
| 10 | Hardware validation, DM32 + RSP1B | **BLOCKED** (operator) | Operator kit ready ([OPERATOR_VALIDATION.md](docs/release/OPERATOR_VALIDATION.md), [READINESS_KIT.md](docs/hardware/READINESS_KIT.md)): gates HW0–HW8, first image `daily-rx-only-novoice`. Needs the operator's approval to flash |
| 11 | Bidirectional lab validation with PLUTO | **BLOCKED** (operator) | Needs licensed operator, dummy load or attenuated cable, own frequency |
| 12 | Reliable application-layer communication | **SIMULATION_VERIFIED**; on air BLOCKED (on 10) | SDK application-layer protocol (fragments, ACK/NACK, resume, CRC-32) and IPv4/UDP over M17 packets, simulation only. 24 simulated hours: 0 failed, 0 mismatches; packet goodput 4,238 bit/s, application goodput 3,163 bit/s (simulated, not on air) |
| 13 | Second DM32 interoperability | **BLOCKED** | Only one DM32 exists |
| 14 | Android and future | not started | |

## Components

| Component | Label(s) | Notes |
|---|---|---|
| `core/` M17 PHY, FEC, frames, receiver | HOST_VERIFIED | Conformance 969/0; ASan/UBSan clean |
| `core/` IQ front end | SIMULATION_VERIFIED | Synthetic 240 kS/s and 1.92 MS/s, ±3 kHz offsets |
| `host/kiss` + Python KISS/SDK | HOST_VERIFIED | 13,841 C checks (fuzz included), 18 Python tests |
| `host/sdk/.../tnc_sim.py` | SIMULATION_VERIFIED | Clearly labelled SIMULATION in GET_INFO capabilities |
| `firmware/host_interface/m17_tnc.c`, `m17link_port.c` | HOST_VERIFIED, BUILD_VERIFIED | 37 + 52 checks; compiled into the `daily*` images through overlay 0002 |
| Firmware profiles | BUILD_VERIFIED, HARDWARE_UNVERIFIED | 10 profiles; `daily` 65.94 % flash / 81.87 % RAM, `daily-rx-only-novoice` 60.78 % / 78.02 % (target ≤ 90 % met). See [RESOURCE_REPORT.md](firmware/RESOURCE_REPORT.md) |
| `lab-rx-only` TX lock-out | BUILD_VERIFIED | Board `tx` is 4 bytes (`movi r0,0; rts`) in the binary; `pa_select` and `key_tx` are eliminated |
| FM, DMR Tier II, airband RX, broadcast RX, networking stack preservation | HOST_VERIFIED (upstream host tests), HARDWARE_UNVERIFIED | Every profile keeps them; [REGRESSION.md](docs/development/REGRESSION.md) |
| UI design simulator | SIMULATION_VERIFIED | |
| Studio + CPS | HOST_VERIFIED | `write_to_radio` is gated and not implemented (raises) |
| OnAir plugin | HOST_VERIFIED | Only `onair_plugin_entry` exported |
| Replay adapter | HOST_VERIFIED | cf32/ci16/ci8/cu8/rf32 |
| Synthetic SigMF recordings | SIMULATION_VERIFIED | 9 recordings, all decode as expected; `captures/synthetic/MANIFEST.md` |
| Voice quality | HOST_VERIFIED | Concealment and trust fixes; regression gate in CI; [VOICE_QUALITY.md](docs/development/VOICE_QUALITY.md) |
| Independent cross-check (SP5WWP, separate process) | HOST_VERIFIED (synthetic): stream and packet modes, both directions PASS | [CROSSCHECK.md](docs/development/CROSSCHECK.md) |
| Soapy adapter | IMPLEMENTED, HARDWARE_UNVERIFIED | Receive only |
| Host-link mode selection (UART0: KISS, PPP, CPS, Debug Link) | HOST_VERIFIED | RadioFoundry's `hostlink.c` unchanged; `hostlinkModeTest` 419 checks; one protocol at a time ([HOSTLINK_MODES.md](docs/architecture/HOSTLINK_MODES.md)) |
| Web Control status page | HOST_VERIFIED | Read-only, values the radio lacks shown as unavailable, no PTT ([WEB_CONTROL.md](docs/architecture/WEB_CONTROL.md)) |
| SDK bearer, application layer, IP over M17 | SIMULATION_VERIFIED | M17 IP exists only in simulation; no on-radio M17 IP routing and no interoperability claimed |
| SigMF analyzer (`tools/analyzer/m17analyze.py`) | SIMULATION_VERIFIED | CLI and Studio tab; JSONL/CSV; cross-checked against SP5WWP's packet encoder |
| Soak / fuzz / leak harness | SIMULATION | All phases pass; [TEST_REPORT.md](docs/development/TEST_REPORT.md) |
| Alpha 0.1 package (`tools/scripts/package_alpha.sh`) | BUILD_VERIFIED | `manifest.json` with `install_ready: false` and the reasons |
| Windows build | BUILD_VERIFIED (MinGW cross) | x64 zip package with SHA-256 (`package_windows.sh`), [WINDOWS.md](docs/install/WINDOWS.md). Not executed here; the CI MSVC job runs a CLI round trip on GitHub |
| CI | IMPLEMENTED | `.github/workflows/ci.yml`; first run happens on GitHub |
