# Hardware readiness kit

Everything an operator needs before the first DM-32UV bench session, collected in one place. **Nothing in this kit has
run on a radio.** Every image is BUILD_VERIFIED and every behaviour is at most SIMULATION_VERIFIED / HOST_VERIFIED.

## 0. Gate rules (read first)

- No step marked **[GATE]** may be done by automation, CI or an AI agent. The licensed operator does it in person,
  after writing an explicit approval in the session log.
- Gated actions: entering the bootloader or programming mode, flashing, writing settings or a codeplug, any PTT or
  host-requested transmission.
- TX only into a dummy load, on the operator's own licensed frequency, at the lowest power.
- Airband (108–136 MHz) and broadcast FM are receive-only in every profile and are never keyed, not even into a load.
- Stop at the first unexpected result. Restore from section 3 if the radio does not boot.

## 1. Build the kit

```bash
firmware/scripts/build_profiles.sh 2>&1 | tee build/profiles.log
```

```bash
BUILD_LOG=build/profiles.log firmware/scripts/make_readiness_kit.sh
```

`make_readiness_kit.sh` only copies files. It writes `build/readiness-kit/` and `build/readiness-kit.zip`:

| Path | Contents |
|---|---|
| `images/<profile>/rfoundry_dm32.bin` | Application image. The DMR codec slot is **not** merged (see section 5) |
| `images/<profile>/rfoundry_dm32.map` | Linker map, for the memory report |
| `images/<profile>/print-config.txt` | Every `CONFIG_*` the image was built with |
| `REVISIONS.txt` | Revision report: this repository's commit, RadioFoundry PR 1593 head, overlay hashes, toolchain image and layer hash |
| `SHA256SUMS.txt` | SHA-256 of every file in the kit |
| `docs/` | This file, the install guides, the regression and resource reports, the UI page, the recordings manifest |

## 2. Artifacts and SHA-256 (build of 2026-12-12)

Built from RadioFoundry PR 1593 at `56417e3e` with overlays 0001 and 0002, csky-elf-gcc 14.2.0. The images say
`56417e3e-dirty` as their version because the overlays are applied on top. A rebuild with the same inputs should give
the same hashes; check that before a bench session.

| Profile | Use | Flash / RAM | SHA-256 of `rfoundry_dm32.bin` |
|---|---|---|---|
| **daily-rx-only** | **First image on the radio.** The daily feature set, cannot key (TX stub checked in the binary) | 584,208 / 172,872 | `a7960c362a04e422c81776c34e3e8cf61cf36a7d2cd105d8310e9c83b62f11a1` |
| daily | Daily use after H1/H2 pass. Host TX only after local arming | 591,316 / 172,904 | `21c65808c37f57ce6124636b6d69f5a2da7ecaacba2f1b2f5ff392330518beae` |
| daily-aprs | daily + APRS (host link personality selectable) | 628,772 / 179,216 | `8bdcb8e76192eddb4cb16b7fd1b0e40e2b40faf7bcfccdd9d6de00fe1e8e60ff` |
| daily-no-kiss | daily without M17 KISS (reference for the KISS cost) | 582,700 / 166,704 | `7c49926ba22ace927cd66456c41505f5637e2b95e3427ef45d16430385e9ad11` |
| lab-rx-only | Full upstream feature set, cannot key | 797,932 / 186,112 | `65f89d76df7cae80e0bc6bd0888cff55e771d073b93c731d476667772c050156` |
| baseline | Upstream PR 1593, M17 off (regression reference) | 794,800 / 188,632 | `5ed5040b0f4b81ad7bedc19cb21c1354003395c7c99df4e3e2a97299cb927c32` |
| m17-voice | Upstream + M17 voice | 812,304 / 192,064 | `8dc73dabc926d79d060a03b1c2dd3bc78762e7e2fa9c8ee978c50e320be13860` |
| m17-voice-packet | Upstream + M17 voice and packet | 823,412 / 194,136 | `f8e446c20675311a4e1fb7e91cb3b8125f07f57f2830ae39b36d1c247da57e63` |
| m17-full-exp | Everything on (over the 10 % headroom target; not for the radio) | 864,800 / 199,912 | `739ff048d09ee31f9fb6741796564d4a4038f1f2a1b19eb1a06d20354e2d18b3` |

Limits: 901,120 B flash (app area), 211,456 B RAM. The `daily*` profiles keep the full networking stack (PPP, TCP/IP,
HTTP, web control, SNMP, TFTP, TFTP ID DB, mDNS, rig control, DMR IP gateway), CPS and the debug link
([REGRESSION.md](../development/REGRESSION.md)).

## 3. Backup and recovery checklist

Do all of it before the first flash, and keep the files off the radio, with their SHA-256.

| # | Item | How | Done |
|---|---|---|---|
| B1 | Identify the radio | Model, serial, board revision (inside the battery compartment / boot screen), stock firmware version (expected DM32.NRF.01.049) | ☐ |
| B2 | Stock codeplug | `dm32_migrate.py backup` (reads with `dmrconf --radio dm32uv`; read-only) or the vendor CPS read | ☐ |
| B3 | Stock firmware file | The vendor's `BFUV32-V2` file for this radio and its SHA-256. It is both the recovery image and the codec source (section 5) | ☐ |
| B4 | Data flash incl. calibration | `dm32_migrate.py backup` saves pages 0x000000–0x0C9000, which hold the factory calibration page. Check that the calibration page is in the file. Never write this region by hand | ☐ |
| B5 | Recovery path known | **[GATE]** `dm32_migrate.py flash --image <stock file> --stock-image` writes the stock file back through the Baofeng bootloader (PTT + SK1 at power-on). Practise the bootloader entry once without flashing | ☐ |
| B6 | Last-resort path | ROM serial boot recovery (RadioFoundry `hardware-dm32.md` 13.3). **Unverified upstream**; do not rely on it | ☐ |
| B7 | Dry run | `dm32_migrate.py all --image … --dry-run` prints every step without touching the radio | ☐ |

`dm32_migrate.py` refuses writes below 0x700000, so the calibration area is protected by the tool as well.

## 4. Read-only diagnostics

None of these key the radio or write settings.

| Tool | Command | Shows |
|---|---|---|
| Revision | `rfoundry_debug.py version` | Firmware version string (`56417e3e-dirty`), compare with `REVISIONS.txt` |
| Link | `rfoundry_debug.py ping` / `diag` / `view --section m17` | Debug link alive, radio state, voice-path counters |
| Storage | `rfoundry_debug.py storage info` | Settings region ours/foreign and its addresses (read-only; do **not** use `storage claim`) |
| Watchdog / crash | `rfoundry_debug.py watchdog show`, `crash show` | Watchdog feeds and longest gap, last crash record |
| Audio underruns | `view` keys `air.tx_underruns`, `m17v.tx_underruns` | TX-side underruns only. **There is no RX audio underrun counter**; RX glitches must be judged by ear and by SDR capture |
| Host link | `tools/diagnostics/m17kiss.py --serial PORT info` then `monitor --seconds 30` | KISS session, profile, max TX seconds, capabilities, RX frames. Sends nothing to the air (no `--allow-tx`) |
| On the radio | Tools > M17 host link | Session, armed/pending, RX frames and packets, drops, TX sent/refused |

The host link shares the programming cable's serial line (UART0) with PPP and CPS; open one tool at a time.

## 5. Install (operator only)

1. First run it with `--dry-run` (touches nothing).
2. **[GATE]** Flash through the Baofeng bootloader (about 2.5 min), merging the codec slot from the operator's own
   stock file: `dm32_migrate.py flash --image images/daily-rx-only/rfoundry_dm32.bin --codec-from DM32.01.01.049.bin`.
   The bootloader erases the codec slot on every install, so every install re-merges it. Record the loader log and the
   image SHA-256.
3. Power on. `rfoundry_debug.py version` must match section 2.

Host-side tools: [WINDOWS.md](../install/WINDOWS.md) (Windows x64 package), [ONAIR.md](../install/ONAIR.md) (OnAir
plugin, not yet verified in OnAir).

## 6. Synthetic recordings

`captures/synthetic/` (made by `tools/recordings/make_recordings.py`, manifest and hashes in `MANIFEST.md`): packet,
voice 3200, voice at CNR 8, voice+data 1600, stream data and BERT, at 48 and 240 kS/s, SigMF. They are for checking the
SDR receive chain and the host decoders **before** any radio is involved. They are synthetic (`m17link:synthetic: true`)
and are never to be transmitted.

## 7. Bench checklist

Equipment: dummy load rated for the radio, attenuator, RSP1B (or spectrum analyser), the programming cable, a licensed
signal source of the operator's own for RX tests.

| # | Step | Profile | Acceptance | Result |
|---|---|---|---|---|
| R0 | Identification | daily-rx-only | `version` matches section 2; Tools > M17 host link opens | ☐ |
| R1 | FM RX, CTCSS / DCS | daily-rx-only | Own FM source opens squelch only with the right tone/code | ☐ |
| R2 | DMR Tier II RX | daily-rx-only | Own repeater or hotspot, both timeslots, talkgroup shown, audio clean | ☐ |
| R3 | Airband RX | daily-rx-only | AM audio on a local ATIS/tower frequency. PTT shows refusal; SDR sees no carrier | ☐ |
| R4 | Broadcast FM RX | daily-rx-only | RDA5807M audio and station | ☐ |
| R5 | PTT refused | daily-rx-only | PTT on FM, DMR and M17 channels: "TX inhibited", SDR waterfall shows no carrier | ☐ |
| R6 | M17 RX | daily-rx-only | Own licensed M17 signal: voice heard, callsign shown | ☐ |
| R7 | Host link RX | daily-rx-only | `m17kiss.py monitor` shows the frames of R6; radio page shows RX counters rising; host TX request is auto-refused (RX-only never asks) | ☐ |
| R8 | Networking | daily-rx-only | PPP up over the cable, web control page, SNMP get, TFTP ID DB fetch | ☐ |
| H1 | **[GATE]** Bench TX | daily | Dummy load, licensed frequency, lowest power. Record deviation (±2400/±800 Hz), occupied bandwidth, ACP, 4800 sym/s, TX stops at TOT and the M17 packet cap ([HARDWARE_PROFILE.md](HARDWARE_PROFILE.md#bench-test-h1-operator-not-done)) | ☐ |
| H2 | **[GATE]** Host TX via KISS | daily | `request_tx_arm()`, the radio asks "Host TX?" (default No), operator answers Yes, one packet into the dummy load, SDR decode matches, Disarm works, and closing the host tool disarms (session timeout) | ☐ |

Anything recorded here is the first hardware evidence. Mark results HARDWARE_VERIFIED only for what was actually
observed, and keep the logs and captures with the kit.
