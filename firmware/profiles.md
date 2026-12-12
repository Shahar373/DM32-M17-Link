# DM32 firmware build profiles

Base: RadioFoundry PR 1593 head `56417e3e` (pskillen `feat/m17`) with `overlays/0001-dm32-lab-rx-only.patch` and
`overlays/0002-m17link-kiss-host-data-path.patch`, plus this repository's own sources copied in by
`firmware/scripts/sync_tree.sh` (`core/m17link/`).
Toolchain: csky-elf-gcc 14.2.0 from RadioFoundry's `rfoundry-csky-gcc14:20261011b` image (layer sha256
`1375ddea…c6b0`). Board: `dm32`. Built on 2026-12-12 with `firmware/scripts/build_profiles.sh`.

**Status for every row: BUILD_VERIFIED. HARDWARE_UNVERIFIED.** Nothing was flashed or keyed. The images still
report the version `56417e3e-dirty` because the overlay was applied to the tree.

The DM32 application region is 880 KB of flash (0x0300C000) and 211,456 B of RAM.

| Profile | Make variables (besides `BOARD=dm32`) | Flash | RAM | Stack check | Purpose |
|---|---|---|---|---|---|
| **simulation** | – (no image) | – | – | – | Host only: `tnc_sim.py`, RadioFoundry's `tests/host` and the UI simulator. **SIMULATION_VERIFIED** |
| **baseline** | `CONFIG_M17=n` | 794,864 B (88.21 %) | 188,632 B (89.21 %) | – | PR tree with M17 compiled out (regression reference for FM, DMR, airband and broadcast) |
| **lab-rx-only** | `CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=n CONFIG_DMR_TRUNK=n CONFIG_M17LINK_RX_ONLY=y` | 797,992 B (88.56 %) | 186,112 B (88.01 %) | every task fits; least free: idle task, 120 B | **First hardware profile.** It cannot key the transmitter: see below |
| **m17-voice** | `CONFIG_M17=y CONFIG_M17_PACKET=n CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n` | 812,360 B (90.15 %) | 192,064 B (90.83 %) | – | M17 voice (Codec 2 3200 on the radio, c2fx) |
| **m17-voice-packet** | `… CONFIG_M17_PACKET=y …` (same as m17-voice) | 823,476 B (91.38 %) | 194,136 B (91.81 %) | every task fits (idle task 120 B free) | Voice + SMS packets |
| **m17-full-exp** | `CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=y` | 864,856 B (95.98 %) | 199,912 B (94.54 %) | every task fits (idle task 120 B free) | Everything, including DMR trunking. Under the 10 % headroom target |
| **daily** | Daily set (below) `CONFIG_M17LINK_KISS=y` | 594,204 B (65.94 %) | 173,128 B (81.87 %) | every task fits (idle task 120 B free) | **Recommended everyday image.** All networking, FM, DMR Tier II, airband/broadcast RX, M17 voice and packet, M17 KISS host data path, Tools > M17 host link |
| **daily-rx-only** | Daily set `CONFIG_M17LINK_KISS=y CONFIG_M17LINK_RX_ONLY=y` | 585,988 B (65.03 %) | 172,960 B (81.79 %) | every task fits | **First hardware image for the host path:** receives and forwards to the host, cannot key (tx() stub checked, host TX path absent) |
| **daily-rx-only-novoice** | Daily set with `CONFIG_M17_VOICE=n CONFIG_M17_STATIC_CODEC=n CONFIG_M17LINK_KISS=y CONFIG_M17LINK_RX_ONLY=y` | 547,672 B (60.78 %) | 164,976 B (78.02 %) | every task fits (idle task 120 B free) | **Alpha 0.1 first image.** As daily-rx-only without on-radio M17 voice: links no c2fx (the build checks the map), so no open licence question. M17 voice frames still go to the host, which decodes them |
| **daily-aprs** | Daily set with `CONFIG_APRS=y`, `CONFIG_M17LINK_KISS=y` | 631,656 B (70.10 %) | 179,432 B (84.86 %) | every task fits | Daily plus APRS, KISS over TCP and APRS-IS (see RESOURCE_REPORT.md) |
| **daily-no-kiss** | Daily set | 582,744 B (64.67 %) | 166,704 B (78.84 %) | every task fits | Reference: the cost of the M17 KISS path |

Daily set: `CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n CONFIG_P25=n
CONFIG_P25_TRUNK=n CONFIG_NXDN=n CONFIG_APRS=n CONFIG_SFR=n CONFIG_HOTSPOT=n CONFIG_SATELLITE_TLE=n CONFIG_ZONE_SHARE=n
CONFIG_LANG_ES=n` (the operator-approved removals). Full analysis, retained-feature check and stacks:
[RESOURCE_REPORT.md](RESOURCE_REPORT.md).

With overlay 0002 applied but `CONFIG_M17LINK_KISS=n`, every phase-1 image grows by 12–16 B: the build-info string of
features that are off now names `M17LINK_KISS`. The code is identical. `build_profiles.sh` prints each image's SHA256.

Reference builds without the overlay, from the upstream audit: PR default 794,656 B; RadioFoundry main 606f3fe default
800,472 B. The baseline differs from the PR default by +40 B, which is the "-dirty" version string.

None of these profiles disables an existing protection to make an image fit. In all of them, airband and broadcast TX
are refused by RadioFoundry's core (`radio_am_tx_refused`, `TXDENY_AM/BCAST`) and board code, as upstream.

## How lab-rx-only is enforced (defence in depth)

`CONFIG_M17LINK_RX_ONLY=y` (overlay 0001) changes four places:

1. `core/radio/radio_sm.c` `tx_held()`: always held, so `key_tx()` never calls the board.
2. `core/radio/radio_sm.c` `tx_check()`: every PTT is denied with `TXDENY_INHIBIT`; the UI shows "TX inhibited".
3. `core/m17/m17_engine.c` `m17_engine_tx_start()`: always false (M17 voice, packet and BERT).
4. `boards/dm32/radio_dm32.c` `tx()` returns false, and `pa_select()` returns without writing the PA select pins.
   `pa_select()` is the only code that drives `PIN_UHF_PA`/`PIN_VHF_PA` high (checked with grep).

`build_profiles.sh` checks the result in the binary itself for every RX-only profile: the board's `tx` symbol must be
4 bytes long (`movi r0, 0; rts`), and `radio_req_m17_packet_send` (the host packet TX path) must be absent, otherwise
the script fails. Measured: `tx` is 4 bytes, `m17_engine_tx_start` is 4 bytes, and
`key_tx` and `pa_select` are eliminated as dead code. Compare 590 bytes (`tx`) and 102 bytes (`m17_engine_tx_start`)
in the same configuration without the overlay.

Residual risk, unverified until hardware tests: the HR_C7000 and FD6818 are still initialised as upstream does it. A
receive-only build cannot prove what the RF chips do. The bench test (HARDWARE_PROFILE.md, test H1) is a spectrum
check, made with the SDR into a dummy load, that nothing is emitted while PTT is pressed.
