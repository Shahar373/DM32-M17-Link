# Hardware compatibility report (Alpha 0.2)

What each piece of the operator's equipment has been checked against, and how. Labels follow
[READINESS_MATRIX.md](READINESS_MATRIX.md). **No row is M17LINK_HARDWARE_VERIFIED**: no M17Link image has run on the
radio yet. Rows marked HISTORICALLY_VERIFIED come from DM32-Trunking on the same radio with other firmware
([DM32_TRUNKING_KNOWLEDGE_TRANSFER.md](../hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md)).

## The radio

| Item | Value | Source | Label |
|---|---|---|---|
| Model | Baofeng DM-32UV | operator | recorded |
| Original firmware | DM32.NRF.01.049, file `DM32_NRF_049_20251017.bin`, SHA-256 `aff6b4dc09dcce45847173defba26e94157cc628af86826e21e5af227bdc52dd` | operator, DM32-Trunking | HISTORICALLY_VERIFIED |
| RF section | Revision A | DM32-Trunking | HISTORICALLY_VERIFIED |
| Program flash | JEDEC `C8 40 14` (1 MB) | DM32-Trunking | HISTORICALLY_VERIFIED |
| Data flash | JEDEC `85 20 18` (Puya, 16 MB); RadioFoundry needs `flash 852018` accepted | DM32-Trunking | HISTORICALLY_VERIFIED |
| Calibration | one factory page at 0x0B3000 | DM32-Trunking backups | HISTORICALLY_VERIFIED; the preflight re-checks it offline |
| Programming route | boot-ROM stub v7 over the CH340 cable on COM4, `--slow-cable` | DM32-Trunking | HISTORICALLY_VERIFIED |
| RadioFoundry RX-only firmware | ran; FM RX and DMR RX worked | DM32-Trunking research/18, 23 | HISTORICALLY_VERIFIED (other firmware) |
| **Installed firmware now** | **unknown** | — | to be confirmed read-only at HW0 |
| M17Link `daily-rx-only-novoice` | builds for `dm32` at RadioFoundry 56417e3e + overlays 0001–0003; stack check; host suite | this project | BUILD_VERIFIED, SIMULATION_VERIFIED; M17Link hardware gates HW2–HW9 open |
| Other DM-32UV revisions or stock versions | nothing | — | UNSUPPORTED |

## Other equipment

| Equipment | Used for | What was checked | Label | Gate |
|---|---|---|---|---|
| CH340 cable (UART0) | CPS, KISS, PPP, Debug Link | Mode arbitration on the host (`hostlinkModeTest`, 419 checks); pyserial against a simulated port. The cable itself worked with the boot-ROM route under DM32-Trunking | HOST_VERIFIED; HISTORICALLY_VERIFIED for the boot-ROM route | HW7 |
| SDRplay RSP1B | RX monitor, captures | SoapySDR adapter; decode path with synthetic IQ at 240 kS/s and RSP1B-style rates (2 MS/s, decimated on the host), offsets, wrong rates, damaged files | IMPLEMENTED, SIMULATION_VERIFIED; not run against the device | HW4, HW8 |
| ADALM-PLUTO Rev.C | receive-only capture | Same adapter, `driver=plutosdr`; its TX is not used | IMPLEMENTED | HW8 |
| Windows x64 | Studio, CLI, SDK, OnAir | MinGW cross build; the package unpacked and self-tested on a GitHub Windows runner | BUILD_VERIFIED; HOST_VERIFIED on a CI runner; operator PC at G0 | G0 |
| OnAir 4.3.0 | plugin host | ABI header identical across 4.3.0–5.1; stand-in host; package layout checked against 4.3.0's install code | HOST_VERIFIED (stand-in); **not loaded in real OnAir** | HW8 |
| Raspberry Pi 5 | host stack | aarch64 cross build, tests under qemu | SIMULATION_VERIFIED (emulated) | later |

## Runtime requirements on the Windows PC

| Requirement | Needed by | Checked |
|---|---|---|
| Python 3.9+ with numpy | SDK, analyzer, Studio | Windows CI runner (Python 3.11) |
| PySide6 | Studio | Windows CI runner, offscreen |
| pyserial | serial transport | simulated port only |
| Codec 2 DLL (`libcodec2.dll`, LGPL-2.1, shipped beside `m17link.dll` with its notice) | voice on the PC | loaded on the Windows CI runner |
| SoapySDR + SoapySDRPlay3 | SDR capture | not installed or run here |
| CH340 driver | COM port | worked under DM32-Trunking; not checked by this project |

## What this report does not claim

- That any M17Link image boots, receives or behaves correctly on the DM-32UV.
- That the SDR adapters work with the real RSP1B or PLUTO, or that OnAir loads the plugin.
- That DM32-Trunking's results transfer to M17Link firmware. They describe the radio, not our image.
