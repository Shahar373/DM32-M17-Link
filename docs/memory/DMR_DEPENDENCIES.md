<!-- SPDX-License-Identifier: MIT -->
# DMR dependencies (Phase 15A)

Basic DMR Tier II stays in every profile: voice, simplex, repeaters, talkgroups, private calls, color code, timeslot, contacts, VFO and codeplug. `CONFIG_DMR` is never switched off. This page lists the advanced DMR services, what turns them on, what they cost (measured, B00 = `m17link-integration`), and why `CONFIG_DMR_DATA_CORE` stays on in the lean profiles.

Sizes are the change in the linker's FLASH and RAM use against B00 (751,804 / 184,200 B), measured with the same toolchain and build identity ([BUILD_MATRIX.md](BUILD_MATRIX.md)). Negative is a saving.

## 1. Derivation (RadioFoundry `config/features.mk`)

| Switch | Default | Turned on by |
|---|---|---|
| `DMR_PRIVACY` | `DMR` | |
| `DMR_AES` | `DMR_PRIVACY` | |
| `DMR_TALKER_ALIAS` | `DMR` | |
| `DMR_GPS` | `DMR` | |
| `DMR_SMS` | `DMR` | |
| `DMR_TMS` | `DMR_SMS` | |
| `DMR_ARS` | `DMR` | |
| `DMR_LRRP` | `DMR` | |
| `DMR_SIGNALING` | `DMR` | |
| `DMR_EMERGENCY` | `DMR` | kept |
| `DMR_ROAMING` | `DMR` | |
| `DMR_IP_GATEWAY` | `DMR` and (`USB_NETWORK` or `NET_PPP`) | |
| `DMR_UDP_COMPRESS` | `DMR` | |
| `IDDB_COMPACT` | `DMR` | |
| `DMR_CONTROL_STATION` | `DMR_IP_GATEWAY` | |
| `CRASH_REPORT` | `CRASH_SCREEN` and `DMR` | kept |
| `DMR_DATA_CORE` (derived, `:=`) | any of `DMR_SMS DMR_ARS DMR_LRRP DMR_SIGNALING DMR_EMERGENCY DMR_IP_GATEWAY ZONE_SHARE CRASH_REPORT APRS_DMR` | |

`NET_PPP` on hrc7000 follows `HOSTLINK` and `DMR`. `NET_TCP`, `NET_HTTP`, `NET_WEBCTL`, `NET_RIGCTL`, `MDNS`, `TFTP` and `SNMP` follow the IP gateway, so `CONFIG_DMR_IP_GATEWAY=n` takes the whole IP stack with it (B15).

## 2. Measured cost of each service (single switch off, vs B00)

| Build | Off | ΔFLASH | ΔRAM | Note |
|---|---|---|---|---|
| B02 | `DMR_SMS` (and TMS) | −3,608 | −480 | |
| B02a | `DMR_TMS` | −1,280 | −320 | |
| B03 | `DMR_GPS` `DMR_LRRP` | −7,212 | −112 | |
| B03a | `DMR_GPS` | −900 | 0 | |
| B03b | `DMR_LRRP` | −3,416 | −112 | |
| B04 | `DMR_ARS` `DMR_SIGNALING` | −2,384 | −40 | |
| B04a | `DMR_ARS` | −1,552 | 0 | |
| B04b | `DMR_SIGNALING` | −816 | −32 | |
| B05 | `DMR_ROAMING` | −13,084 | −1,384 | largest single DMR service |
| B06 | `DMR_PRIVACY` (takes `DMR_AES`) | −7,708 | −920 | |
| B06a | `DMR_AES` | −4,912 | −480 | |
| B07 | `DMR_TALKER_ALIAS` | −1,036 | 0 | |
| B08 | `IDDB_COMPACT` | −1,148 | −24 | DMR ID database falls back to format N |
| B09 | all of the above together | −36,644 | −2,952 | bundle |
| B14b | `DMR_CONTROL_STATION` | −372 | 0 | |
| B14c | `DMR_UDP_COMPRESS` | −688 | 0 | |

The bundle B09 saves 36,644 B of flash. The sum of B02, B03, B04, B05, B06, B07 and B08 is 36,180 B, so the bundle saves 464 B more: helpers shared by several services drop only when all of them are off. For RAM the bundle saves 2,952 B against a 2,960 B sum, a difference of one 8-byte alignment step. RAM rounds to 8-byte steps, so single RAM figures below 8 B are not meaningful.

## 3. Why `DMR_DATA_CORE` stays on

`DMR_DATA_CORE` is derived, never set directly. In the lean profiles two of its sources stay on:

- **`DMR_EMERGENCY`** is a mandatory feature. Emergency alarm and call use the DMR data core for the alarm PDU. The brief says to keep existing emergency functionality unless it is reviewed and approved separately.
- **`CRASH_REPORT`** sends the crash log as a UDP datagram over DMR data (`dmrDataBuildUDP`, which writes the shared `ipPacket` buffer, `core/dmr/dmrData.c:575-609`). The brief says not to remove crash logging to drop the data core.

Experiments on lean, not adopted:

| Build | Off | ΔFLASH vs lean | ΔRAM vs lean | Why not adopted |
|---|---|---|---|---|
| B20c | `CRASH_REPORT` | −2,100 | −312 | crash reporting is a preserved safety feature |
| B20a | `DMR_EMERGENCY` `CRASH_REPORT` (so `DMR_DATA_CORE` drops) | −26,240 | −6,616 | emergency is mandatory and crash logging is preserved; this only measures the data core's cost |

B20a failed to link before overlay 0502 ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) U7). With 0502 it links (sha256 ba620829…). Dropping the data core is worth 26,240 B of flash and 6,616 B of RAM. B20a is at 74.57 % RAM (53,768 B free), which meets the 75 % RAM stretch target and the 50 KiB free-RAM absolute stretch. Its flash, 67.63 % (291,712 B free), still misses the 65 % / 300 KiB stretch. It is the only measured row that reaches any stretch target, and it does so by removing two preserved features. Getting there takes a separate review of emergency over DMR and a crash-report path that does not use DMR data. The size is measured here so that review has the number; nothing was removed.

## 4. Buffers that stay

With the data core on, these buffers remain in `.ram_lo` / `.bss`, sized for SMS and IP:

| Buffer | Size | Users in lean |
|---|---|---|
| `txBursts[DMR_DATA_MAX_BURSTS=64]` | 1,728 B | emergency, crash report |
| `txPacket`, `ipPacket`, `dmrDataRxPacket` (`DMR_DATA_MAX_PACKET=612` each) | 1,836 B | crash report (UDP), RX of data PDUs |
| SMS layer-4 state and the DMR inbox | about 1.3 KB | still referenced: `dmrDataService.c` is not guarded by `CONFIG_DMR_SMS` everywhere |

An experiment (not committed) put each `RFOUNDRY_CPU_RAM` buffer in its own section so `--gc-sections` could drop unused ones. It saved **0 B**, because every buffer is still referenced. Guarding the SMS paths in `dmrDataService.c` is an upstream change ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) U1). Sizing the burst and packet buffers to the crash report and emergency PDUs needs a protocol review (U2).

## 5. What the user loses in lean

DMR SMS (send, receive, inbox), TMS, ARS registration, LRRP and DMR GPS position, DMR signaling (call alert, radio check, remote monitor), roaming, Basic and Enhanced privacy (AES), talker alias, compact ID database format, the DMR IP gateway and control station. Basic voice, talkgroups, private calls, contacts and emergency stay. The menu changes are in [REGRESSION_REPORT.md](REGRESSION_REPORT.md) (menu audit).
