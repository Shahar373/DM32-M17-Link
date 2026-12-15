# Hardware validation matrix (Phase 16, extended in Phase 16.4)

Every row that needs a real radio, SDR or Raspberry Pi. **A software result never passes a row here.** A row passes
only when the licensed operator ran it on the real equipment and recorded what was seen (use the
"Hardware validation result" issue form). Earlier gates: [READINESS_MATRIX.md](READINESS_MATRIX.md). Step-by-step
for Phase 16: [docs/phase16/HARDWARE_CHECKLIST.md](../phase16/HARDWARE_CHECKLIST.md).

Status words: **PASS**, **NOT VERIFIED** (not yet run), **PARTIAL**, **FAIL**, **BLOCKED** (reason given).

## Radio firmware

| ID | Item | Profile | Software evidence | Hardware status |
|---|---|---|---|---|
| HW-F1 | Boot, identity screen, callsign in force | m17link-integration | build + host UI tests | **PASS** (Phase 12.1) |
| HW-F2 | Broadcast M17 SMS received by RSP1A → Telegram, incl. Hebrew | m17link-integration | SDR synthetic 100/100 | **PASS** (Phase 12.1, 2/2) |
| HW-F3 | Same boot and SMS checks | **m17link-lean** (preferred daily) | build, stack gate | NOT VERIFIED |
| HW-F4 | Same, plus `/status` over PPP with one TCP connection; gateway and Studio polling together | m17link-lean-net | build, stack gate | NOT VERIFIED |
| HW-F5 | Location sharing is OFF after every power cycle | lean, integration | firmware unit test | NOT VERIFIED |
| HW-F6 | Coordinates −0.5° shown with a minus sign on the screen | lean, integration | unit test (`test_m17l_location`) | NOT VERIFIED |
| HW-F7 | Without a GPS fix the screen never shows a fresh position; a typed-in position is not sent as GPS | lean, integration | unit test | NOT VERIFIED |
| HW-F8 | DMR emergency, FM VHF/UHF, broadcast FM RX, airband RX, crash report still work | lean | build switches checked | NOT VERIFIED |
| HW-F9 | UI under stress (long Hebrew message, menus) without a stack-overflow crash report | lean, integration | static stack 640 B free in UI (Phase 16.1; 628 B in experimental) | NOT VERIFIED |
| HW-F10 | Two radios: VD receipt (DELIVERED) | integration | messenger simulation | NOT VERIFIED |
| HW-F11 | VHF send that ends BUSY: read the CSMA record | integration | host tests | NOT VERIFIED |

## Phases 16.1–22A (added in Phase 16.4)

| ID | Item | Profile / tool | Software evidence | Hardware status |
|---|---|---|---|---|
| HW-F12 | `m17_stack` view: run-time stack high-water of ui and dmrrf after menus, Hebrew text and a call (Phase 16.1) | lean, integration | BUILD_VERIFIED, host test | NOT VERIFIED |
| HW-F13 | Messenger V2: Chats, thread, delivery states, search and filters on the radio's screen and keys, EN and HE (Phase 19A) | m17link-experimental only | SIMULATION_VERIFIED, 44 flows / 83 runs in CI | NOT VERIFIED |
| HW-F14 | Messenger V2 is absent in lean, lean-net and integration images (menus show the Phase 11 Messages) | lean, lean-net, integration | profile test, menu audit | NOT VERIFIED |
| HW-F15 | Two radios: delivery states change only on evidence (sent, receipt, failed) in the Chats | m17link-experimental | simulation | NOT VERIFIED |
| HW-F16 | Voice with c2fx 3200 and c2x1600 compared with the audio lab's decoders on recordings from the radio (Phase 22A) | lean, integration | HOST_VERIFIED decoders | NOT VERIFIED |
| HW-ST1 | Persistent storage (research store `M17P`) on the radio's flash (Phase 18A); plan: [HARDWARE_VALIDATION_PLAN](../phase18a/HARDWARE_VALIDATION_PLAN.md) | – | SIMULATION_VERIFIED store | **BLOCKED**: no owner-approved flash area (IR-18A-2); nothing may be written |
| HW-ST2 | Backup analyzer on a real backup file of the owner's radio (read-only) | `tools/storage-analysis` | synthetic backups in CI (Linux and Windows) | NOT VERIFIED |
| HW-W1 | Audio lab and backup analyzer launchers on an end user's Windows PC, path with Hebrew letters | Windows | `windows-labs` CI job (Phase 16.4) | NOT VERIFIED |
| HW-SEC | Encryption | – | research only | **PAUSED**: not implemented |
| HW-FH | Frequency hopping | – | – | **PAUSED**: not implemented |

## SDR receiver

| ID | Item | Software evidence | Hardware status |
|---|---|---|---|
| HW-S1 | RSP1A via SDRconnect on Windows, SMS → private Telegram | synthetic 100/100 | **PASS** (Phase 12.1) |
| HW-S2 | RSP1B in place of RSP1A | CI on Windows | NOT VERIFIED |
| HW-S3 | Location report from a DM32 decoded into `LOCATION` (`m17link.location.v1`) | synthetic tests, s05 | NOT VERIFIED |
| HW-S4 | Second `m17link_sdr run` on the same device is refused (`DEVICE_BUSY`) | devlock tests | NOT VERIFIED |
| HW-S5 | Pluto / SoapySDR live path | stand-in tests | NOT VERIFIED |

## Raspberry Pi applications

| ID | Item | Software evidence | Hardware status |
|---|---|---|---|
| HW-P1 | Gateway installed on a Pi 5, simulated radio, `--quick` stress | x86 + arm64 CI | NOT VERIFIED |
| HW-P2 | Gateway with the radio connected, receive-only | sim tests | NOT VERIFIED |
| HW-P3 | Gateway → real private Telegram chat (owner's own bot) | mock tests | NOT VERIFIED |
| HW-P4 | Home Station on a Pi 4/5 with an SDR worker, 24 h (`tools/phase16/pi_endurance_24h.sh`) | 60 min x86 run | NOT VERIFIED |
| HW-P5 | Station Map on the Pi with offline tiles; opened from the Home Station link | s24, launcher | NOT VERIFIED |
| HW-P6 | Backup → restore on the Pi's SD card | s27 | NOT VERIFIED |
| HW-P7 | Power cut during ingest; restart without loss or duplicates | s09, s15 | NOT VERIFIED |

## Desktop

| ID | Item | Hardware status |
|---|---|---|
| HW-D1 | Studio on Windows with the radio over the USB cable (KISS) | NOT VERIFIED |
| HW-D2 | OnAir loads the plugin | NOT VERIFIED |
| HW-D3 | Unified demo launcher (`launch_demo.bat`) on Windows | NOT VERIFIED (Linux: PASS in software) |
