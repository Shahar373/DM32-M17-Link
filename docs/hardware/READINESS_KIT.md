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

Built (Phase 3) from RadioFoundry PR 1593 at `56417e3e` with overlays 0001 and 0002, csky-elf-gcc 14.2.0. The images say
`56417e3e-dirty` as their version because the overlays are applied on top. A rebuild with the same inputs should give
the same hashes; check that before a bench session.

| Profile | Use | Flash / RAM | SHA-256 of `rfoundry_dm32.bin` |
|---|---|---|---|
| **daily-rx-only-novoice** | **First image on the radio (Alpha 0.1).** The daily feature set, cannot key (TX stub checked in the binary), no on-radio M17 voice and no c2fx | 547,672 / 164,976 | `b8dea97720a324c091aeb792b1799e69b3d01c3bc2269afef9f1e993ea197cfe` |
| daily-rx-only | The same with on-radio M17 voice (links c2fx, licence question open) | 585,988 / 172,960 | `abbd16fe4215db87aa3567d1facbf2b4ccf98d51eba6e544b7e20c5195528b69` |
| daily | Daily use after TX gates H1/H2 pass. Host TX only after local arming | 594,204 / 173,128 | `f59de63fce93b41ae79b9d2e57c969f9ffaaf14f00d9da8943b6ea31f76f6482` |
| daily-aprs | daily + APRS (host link personality selectable) | 631,656 / 179,432 | `34cb0360a268913a805f1c77f5abd8273d3ee1c1ad4a5b84af991b1e72576e57` |
| daily-no-kiss | daily without M17 KISS (reference for the KISS cost) | 582,744 / 166,704 | `01a622b74fae9928e61df287a0accdc7d6345e49fb0a2a7edb24de1406266ecd` |
| lab-rx-only | Full upstream feature set, cannot key | 797,992 / 186,112 | `1c46629a8ec0f1a73c0be5464b8b48261a610c904afb2cd50cdfffdeffdca76f` |
| baseline | Upstream PR 1593, M17 off (regression reference) | 794,864 / 188,632 | `15bb9b37b178f634069d682cf94789585c40e5a2de551e126fcd62d5542f56c1` |
| m17-voice | Upstream + M17 voice | 812,360 / 192,064 | `588e2c7bef61d1695702e5a1ad6e29a7c5240e3a7cfbdff53c20f6c3744d0d55` |
| m17-voice-packet | Upstream + M17 voice and packet | 823,476 / 194,136 | `bcb99e31308686a9f2f4292af703dec790aa22c5686f9fd8e3b090494545c0b0` |
| m17-full-exp | Everything on (over the 10 % headroom target; not for the radio) | 864,856 / 199,912 | `b6b6391010a9956d39dcd9f953ce36bfb7dc238680cc9f2cf5d66c5c72fa9ab0` |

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
   stock file: `dm32_migrate.py flash --image images/daily-rx-only-novoice/rfoundry_dm32.bin --codec-from DM32.01.01.049.bin`.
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
| R0 | Identification | daily-rx-only-novoice | `version` matches section 2; Tools > M17 host link opens | ☐ |
| R1 | FM RX, CTCSS / DCS | daily-rx-only-novoice | Own FM source opens squelch only with the right tone/code | ☐ |
| R2 | DMR Tier II RX | daily-rx-only-novoice | Own repeater or hotspot, both timeslots, talkgroup shown, audio clean | ☐ |
| R3 | Airband RX | daily-rx-only-novoice | AM audio on a local ATIS/tower frequency. PTT shows refusal; SDR sees no carrier | ☐ |
| R4 | Broadcast FM RX | daily-rx-only-novoice | RDA5807M audio and station | ☐ |
| R5 | PTT refused | daily-rx-only-novoice | PTT on FM, DMR and M17 channels: "TX inhibited", SDR waterfall shows no carrier | ☐ |
| R6 | M17 RX | daily-rx-only-novoice | Own licensed M17 signal: frames and callsign reach the host (R7); voice decoded on the host. Whether the radio itself shows the caller with voice off is to be observed, not assumed. On-radio voice only with daily-rx-only, after the c2fx licence is settled | ☐ |
| R7 | Host link RX | daily-rx-only-novoice | `m17kiss.py monitor` shows the frames of R6; radio page shows RX counters rising; host TX request is auto-refused (RX-only never asks) | ☐ |
| R8 | Networking | daily-rx-only-novoice | PPP up over the cable, web control page, SNMP get, TFTP ID DB fetch | ☐ |
| H1 | **[GATE]** Bench TX | daily | Dummy load, licensed frequency, lowest power. Record deviation (±2400/±800 Hz), occupied bandwidth, ACP, 4800 sym/s, TX stops at TOT and the M17 packet cap ([HARDWARE_PROFILE.md](HARDWARE_PROFILE.md#bench-test-h1-operator-not-done)) | ☐ |
| H2 | **[GATE]** Host TX via KISS | daily | `request_tx_arm()`, the radio asks "Host TX?" (default No), operator answers Yes, one packet into the dummy load, SDR decode matches, Disarm works, and closing the host tool disarms (session timeout) | ☐ |

Anything recorded here is the first hardware evidence. Mark results HARDWARE_VERIFIED only for what was actually
observed, and keep the logs and captures with the kit.
