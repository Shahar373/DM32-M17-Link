# M17Link Alpha 0.1

> **Superseded by [ALPHA_0.2.md](ALPHA_0.2.md).** Kept as a record. Its install and recovery instructions
> (`dm32_migrate.py`, the generic `DM32.01.01.049.bin`, the Baofeng bootloader) are **wrong for the operator's
> radio** (DM32.NRF.01.049, already moved off stock) and must not be used. Use
> [OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md) and [RECOVERY.md](../hardware/RECOVERY.md).

**Purpose:** operator-assisted hardware validation on one DM-32UV, following
[OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md). **Status: NOT install-ready** (reasons below). Every result in this
package comes from builds, host tests and simulation; none comes from a radio.

Built by `BUILD_LOG=<build_profiles.sh output> tools/scripts/package_alpha.sh` into `build/M17Link-alpha-0.1.zip`
(with `.sha256`). The zip is reproducible: its entries carry fixed times and are sorted, and two builds from the same
commit gave the same SHA-256. `manifest.json` records the commit, so the zip's hash changes with every commit. `manifest.json` lists every file with its SHA-256 and status
labels; `SHA256SUMS.txt` has the same hashes in `sha256sum -c` form.

## Contents

| Folder | What | Status |
|---|---|---|
| `firmware/daily-rx-only-novoice/` | **First image for the radio.** Daily set (FM, DMR Tier II + SMS, airband AM RX, broadcast FM RX, GPS, scan, dual watch, CPS, KISS/TNC, PPP, DMR IP gateway, TCP/IP, HTTP, SNMP, TFTP + ID DB, mDNS, rig control, Debug Link, watchdog). RX-only: `tx()` is a stub. No on-radio M17 voice and no c2fx | BUILD_VERIFIED, HOST_VERIFIED, HARDWARE_UNVERIFIED |
| `firmware/daily-rx-only/` | The same with on-radio M17 voice (Codec 2 3200/1600 playback); links c2fx | same; licence PARTIAL |
| `firmware/daily/` | TX-capable Daily. Not for Alpha 0.1 validation: TX gates H1/H2 first | same; licence PARTIAL |
| each image folder | `rfoundry_dm32.bin`, `.map`, `print-config.txt`; `firmware/REVISIONS.txt` names the RadioFoundry commit and overlays | The DMR codec slot is **not** in the image: `dm32_migrate.py --codec-from` merges it from the operator's own stock file |
| `windows/M17Link-0.1.0-windows-x64.zip` | `m17link.dll`, `m17link.exe` CLI, Python SDK, Studio, `m17kiss`, `m17analyze`, replay adapter, `.bat` launchers | BUILD_VERIFIED (MinGW cross); not executed on Windows |
| `onair/m17link-m17-0.1.0.onairplugin` | OnAir plugin, ABI 1, minimum OnAir 4.3.0, Linux and Windows x64 | HOST_VERIFIED in a stand-in host; **not loaded in real OnAir** |
| `python/m17link-sdk-0.1.0.zip` | Python SDK source (KISS, transports, APL, IP-over-M17 simulation, CPS, web status) | HOST_VERIFIED |
| `recordings/` | Synthetic SigMF captures (stream, packet, voice 3200/1600, voice+data, BERT) | SYNTHETIC: never to be transmitted |
| `gallery/` | Firmware screens (RadioFoundry uiSim), Studio tabs (offscreen Qt), design mock-ups | SIMULATION, not photographs |
| `evidence/` | Soak, fuzz, UI responsiveness, cross-check reports (JSON) | Simulation and host measurements |
| `docs/` | This file, readiness matrix, operator kit, hardware compatibility, install guides, licences, test report, resource report | |

Image sizes (DM-32UV: 901,120 B flash for the application, 211,456 B RAM; details in
[RESOURCE_REPORT.md](../../firmware/RESOURCE_REPORT.md)):

| Profile | Flash | RAM | Stack check |
|---|---|---|---|
| daily-rx-only-novoice | 547,672 B (60.78 %) | 164,976 B (78.02 %) | every task fits |
| daily-rx-only | 585,988 B | 172,960 B | every task fits |
| daily | 594,204 B (65.94 %) | 173,128 B (81.87 %) | every task fits |

## Why it is not install-ready

1. No image has run on a DM-32UV. Hardware gates HW0–HW8 are all open
   ([READINESS_MATRIX.md](READINESS_MATRIX.md)).
2. Licence: c2fx's quantizer tables come from Codec 2 (LGPL-2.1). The MIT grant requested upstream is unanswered. This
   affects every image with on-radio M17 voice. `daily-rx-only-novoice` does not contain c2fx.
3. The DMR codec slot must be merged from the operator's own stock firmware at install time; this package cannot
   carry it.
4. The OnAir plugin has not been loaded in a real OnAir installation.
5. The Windows binaries are cross-built and have not run on Windows.
6. The factory calibration page can only be backed up after the install (see OPERATOR_VALIDATION.md, HW1).

## Known limitations

- **Transmit.** No artifact transmits on its own. RX-only images cannot key. `daily` keys only after the operator arms
  host TX on the radio; that path is behind TX gates H1 and H2, which are outside Alpha 0.1.
- **Airband** is receive-only in every image.
- **One protocol on the cable at a time.** CPS, KISS, PPP and the Debug Link share UART0 (CH340). The radio shows the
  active one ([HOSTLINK_MODES.md](../architecture/HOSTLINK_MODES.md)).
- **M17 IP** exists only as an SDK simulation (IP over M17 packets between two simulated stations). Nothing on the
  radio routes IP over M17, and no interoperability with other M17 IP software is claimed. The DMR IP Gateway is a
  separate, existing RadioFoundry feature.
- **Web Control** is a read-only status page. Values the radio does not report are shown as "unavailable". There is
  no remote PTT ([WEB_CONTROL.md](../architecture/WEB_CONTROL.md)).
- **Network services** reach the host over PPP on the programming cable. Use them on the cable-attached host or an
  isolated lab LAN only; do not forward their ports ([NETWORK_SERVICES.md](../network/NETWORK_SERVICES.md)).
- **Stream modes have no packet CRC.** A stream frame is only marked trusted by heuristics (LICH decode, LSF match,
  Viterbi error count, frame-number continuity; [SDR_DECODER.md](../protocol/SDR_DECODER.md)). Data that needs an
  integrity check uses packet mode or the application-layer protocol's own CRC.
- **Goodput figures** in the test report come from simulation, not from a radio.
- **SDR**: the RSP1B and PLUTO paths (SoapySDR adapter) have not been run against real hardware. A receive-only SDR
  cannot send acknowledgements; confirmed delivery needs a transmitting peer.
- **Pi 5**: tested only under qemu (aarch64 user mode).

## Install and recovery

- Before anything: [OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md), gates HW0–HW2 (identification and backups).
- Install (gate HW3, operator approval): `dm32_migrate.py flash --image firmware/daily-rx-only-novoice/rfoundry_dm32.bin
  --codec-from DM32.01.01.049.bin`, with `--dry-run` first.
- Recovery: bootloader entry (PTT + SK1 at power-on), then
  `dm32_migrate.py flash --image DM32.01.01.049.bin --stock-image` writes the stock firmware back
  ([READINESS_KIT.md](../hardware/READINESS_KIT.md)).
- Host software: [WINDOWS.md](../install/WINDOWS.md), [ONAIR.md](../install/ONAIR.md).
