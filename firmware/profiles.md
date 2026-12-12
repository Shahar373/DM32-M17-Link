# DM32 firmware build profiles

Base: RadioFoundry PR 1593 head `56417e3e` (pskillen `feat/m17`) with `overlays/0001-dm32-lab-rx-only.patch`.
Toolchain: csky-elf-gcc 14.2.0 from RadioFoundry's `rfoundry-csky-gcc14:20261011b` image (layer sha256
`1375ddea…c6b0`). Board: `dm32`. Built on 2026-12-12 with `firmware/scripts/build_profiles.sh`.

**Status for every row: BUILD_VERIFIED. HARDWARE_UNVERIFIED.** Nothing was flashed or keyed. The images still
report the version `56417e3e-dirty` because the overlay was applied to the tree.

The DM32 application region is 880 KB of flash (0x0300C000) and 211,456 B of RAM.

| Profile | Make variables (besides `BOARD=dm32`) | Flash | RAM | Stack check | Purpose |
|---|---|---|---|---|---|
| **simulation** | – (no image) | – | – | – | Host only: `tnc_sim.py`, RadioFoundry's `tests/host` and the UI simulator. **SIMULATION_VERIFIED** |
| **baseline** | `CONFIG_M17=n` | 794,696 B (88.19 %) | 188,632 B (89.21 %) | – | PR tree with M17 compiled out (regression reference for FM, DMR, airband and broadcast) |
| **lab-rx-only** | `CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=n CONFIG_DMR_TRUNK=n CONFIG_M17LINK_RX_ONLY=y` | 797,832 B (88.54 %) | 186,112 B (88.01 %) | every task fits; least free: idle task, 120 B | **First hardware profile.** It cannot key the transmitter: see below |
| **m17-voice** | `CONFIG_M17=y CONFIG_M17_PACKET=n CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n` | 812,196 B (90.13 %) | 192,064 B (90.83 %) | – | M17 voice (Codec 2 3200 on the radio, c2fx) |
| **m17-voice-packet** | `… CONFIG_M17_PACKET=y …` (same as m17-voice) | 823,308 B (91.36 %) | 194,136 B (91.81 %) | every task fits (idle task 120 B free) | Voice + SMS packets |
| **m17-full-exp** | `CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=y` | 864,696 B (95.96 %) | 199,912 B (94.54 %) | every task fits (idle task 120 B free) | Everything, including DMR trunking. 11.5 KB of RAM is left |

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

`build_profiles.sh` checks the result in the binary itself: the board's `tx` symbol must be 4 bytes long
(`movi r0, 0; rts`), otherwise the script fails. Measured: `tx` is 4 bytes, `m17_engine_tx_start` is 4 bytes, and
`key_tx` and `pa_select` are eliminated as dead code. Compare 590 bytes (`tx`) and 102 bytes (`m17_engine_tx_start`)
in the same configuration without the overlay.

Residual risk, unverified until hardware tests: the HR_C7000 and FD6818 are still initialised as upstream does it. A
receive-only build cannot prove what the RF chips do. The bench test (HARDWARE_PROFILE.md, test H1) is a spectrum
check, made with the SDR into a dummy load, that nothing is emitted while PTT is pressed.
