# Hardware compatibility report (Alpha 0.1)

What each piece of the operator's equipment has been checked against, and how. **No row is HARDWARE_VERIFIED**: this
project has not yet run anything on the physical equipment. Labels follow [READINESS_MATRIX.md](READINESS_MATRIX.md).

| Equipment | Used for | What was checked | Status | Gate that closes it |
|---|---|---|---|---|
| Baofeng DM-32UV, stock DM32.NRF.01.049 (HR_C7000 + FD6818) | Target radio | Images build for RadioFoundry's `dm32` board at the pinned commit with PR 1593; linker maps, stack check and RadioFoundry's host suite (incl. `hostlinkModeTest`, `pppTest`) pass; uiSim renders every screen. Board facts come from RadioFoundry's `hardware-dm32.md` and PR 1593 bring-up records, not from our own bench | BUILD_VERIFIED, HOST_VERIFIED, HARDWARE_UNVERIFIED | HW0–HW6 |
| Other DM-32UV board revisions or stock versions | — | Nothing | UNSUPPORTED until checked | HW2 |
| CH340 programming cable (UART0) | CPS, KISS, PPP, Debug Link | One protocol at a time on the one UART: the host-link mode selector arbitrates, tested on the host (`hostlinkModeTest`, 419 checks). Host side: pyserial transport tested against a simulated port | HOST_VERIFIED | HW5 |
| SDRplay RSP1B | RX monitor, captures | SoapySDR adapter (`adapters/soapy/m17_soapy_rx.py`) written to the SoapySDRPlay3 API; decode path tested with synthetic IQ (240 kS/s and others), with frequency offset, a wrong recorded sample rate (detected), damaged files and noise | IMPLEMENTED; not run against the device | HW4 (carrier watch), HW7 |
| ADALM-PLUTO Rev.C | Receive-only capture in Alpha 0.1 | Same adapter with `driver=plutosdr` | IMPLEMENTED; not run against the device. Its TX is not used | HW7 |
| Windows x64 | Studio, CLI, SDK, OnAir | MinGW-w64 cross build: DLL, CLI, tests, plugin, 0 warnings; PE imports checked | BUILD_VERIFIED; not executed on Windows | HW8 |
| OnAir 4.3.0 (Windows x64) | Plugin host | ABI-1 header byte-identical across OnAir SDKs 4.3.0–5.1 ([ONAIR_INTEGRATION.md](../development/ONAIR_INTEGRATION.md)); plugin loaded and exercised by our stand-in host | HOST_VERIFIED (stand-in); **not loaded in real OnAir** | HW7 |
| Raspberry Pi 5 (aarch64 Linux) | Host stack | Cross-built with `gcc-aarch64-linux-gnu`; `ctest` 5/5 under qemu-user; decode of 3 synthetic captures byte-identical to x86-64 | SIMULATION_VERIFIED (emulated); not run on a Pi 5 | HW8 |

## Runtime requirements on the host

| Requirement | Needed by | Checked |
|---|---|---|
| Python 3.9+ with numpy | SDK, analyzer, Studio | Linux CI-equivalent runs; Windows: not yet |
| PySide6 (Qt 6) | Studio | Offscreen Qt on Linux |
| pyserial | serial transport (CH340) | simulated port only |
| SoapySDR + SoapySDRPlay3 / SoapyPlutoSDR | SDR capture | not installed or run here |
| Codec 2 shared library (`libcodec2`) | voice decode on the host | Linux system library; loaded at run time. Valgrind reports uninitialised reads inside the system `codec2_encode_3200` (its own stack); that is external to this project |
| CH340 driver | Windows serial port | not checked |

## What this report does not claim

- That any image boots, receives or behaves correctly on a DM-32UV.
- That the SDR adapters work with the real RSP1B or PLUTO.
- That the plugin loads in OnAir, or that the Windows or Pi 5 builds run natively.
- Interoperability with other M17 radios beyond the synthetic cross-check against SP5WWP's tools
  ([CROSSCHECK.md](../development/CROSSCHECK.md)).
