# Upstream audit

Audit date: 2026-12-12. SHAs were checked with `git ls-remote` / `git clone`. Licenses were read from each
repository's LICENSE file, not from metadata. The pin table is in [upstream/README.md](../../upstream/README.md);
firmware pins are in [firmware/upstream.lock](../../firmware/upstream.lock).

## Policy
- **Clean room.** M17Link Core is written from the M17 specification 2.2.0 (M17_spec 02ea095) only. No code from the
  GPL implementations (libm17, M17_Implementations, m17-tools, gr-m17, m17-fme, m17-cxx-demod) was copied.
  RadioFoundry's AGENTS rule 1 asks for the same.
- Nothing large is vendored. The only submodule is `upstream/m17-conformance` (test vectors and harness). Firmware
  sources are fetched into `firmware/_work/` (git-ignored) at pinned SHAs.
- Codec 2 (LGPL-2.1) is built from source at a pinned SHA and loaded at run time.

## Pins

| Upstream | SHA | License | Use |
|---|---|---|---|
| M17-Project/M17_spec | 02ea095 (v2.2.0) | GFDL/CC (document) | Normative reference |
| M17-Project/m17-conformance | f11283b | MIT code, CC0 vectors | Submodule; our adapter `tests/conformance/adapter.py` |
| M17-Project/M17_KISS | 86e9b5d | GFDL-1.3+ | KISS port map |
| RadioFoundry/RadioFoundry `main` | 606f3fe3a963dd30a3a56be5a435a959af53a0da | MIT (REUSE) | Firmware base |
| pskillen/RadioFoundry `feat/m17` (PR 1593) | 56417e3ea1660122d5911e94bd4f761efbc46b74 | MIT | M17 firmware base |
| PR merge base | 3326a29b4842360a0bcd12a3f8d79817bcd5b1bb | | |
| pskillen/c2fx | d0b42dc9 (1.0.0) | MIT, with a NOTICE: its quantizer tables come from Codec 2 (LGPL-2.1) | Firmware Codec 2 3200 (STATIC_CODEC profiles) |
| C-SKY toolchain image | `ghcr.io/radiofoundry/rfoundry-csky-gcc14:20261011b`, layer sha256 `1375ddea5d102e07053d7b1989e717e1ad5a6c8889742e5be470f82db4f2c6b0` | GPL toolchain (build tool only) | csky-elf-gcc 14.2.0 |
| drowe67/codec2 | c7d739e5d3b1f3dd90a5324c20e016715c204865 | LGPL-2.1 | Host voice (dlopen) |
| OnAir | 7512830 (HEAD), v5.1, v4.3.0 | GPL-3; `onair_plugin.h` CC0 | ABI header only, sha256 `88ca9264…c0d` (identical at all three) |
| thombles/m17rt | 3fde296 | MIT | KISS behaviour reference (no code) |
| mobilinkd/m17-cxx-demod | 9b8cec2 | GPL-3.0 | Planned cross-check, as a separate process |
| M17-Project/libm17 | c749bb4 | GPL-2 | Not used |
| M17-Project/M17_Implementations | 92630c3 | GPL-2 | Not used |
| M17-Project/pyM17 | d9ac339 | AGPL | Not used |
| M17-Project/m17-tools | 806ec78 | GPL-3.0 | Not used |
| M17-Project/gr-m17 | a6e75cc | GPL-3.0 | Not used |
| lwvmobile/m17-fme | f9ed04e | GPL-3.0 | Not used |
| Shahar373/DM32-Trunking | – | – | **Out of scope. Not read for code, not modified.** |

RadioFoundry submodules (fetched shallow at their pins):
- FreeRTOS-Kernel 3a22924e
- cmsis-core b7487de1
- cmsis-device-f4 0fa0e489
- stm32f4xx-hal-driver b6f0ed38
- tinyusb 1a0e4020
- c2fx d0b42dc9

All of them must be present even for the DM32 build.

## RadioFoundry PR 1593 (M17)

**Size:**
- 250 commits, all by one author.
- 527 files, +32,454 / −1,116 lines.
- `main` is 20 commits past the merge base.

**Conflicts:** `git merge-tree` against `main` 606f3fe gives **28 conflicting files**. Among them:
- `boards/dm32/config.mk` and `boards/dm32/radio_dm32.c`
- `platform/hrc7000/{dmr_glue.c,dmr_glue.h,audio_pcm.c}`
- `config/features.mk`, `hal/hal_vocoder.h`
- `tests/host/Makefile`, `docs/feature-matrix.md`

**Host tests** (`make -C tests/host`):

| Tree | Result |
|---|---|
| PR | 310 binaries + 18 Python, 0 failures |
| main | 283 binaries + 17 Python, 0 failures |
| PR + our overlay | 314 programs, 1,392,821 checks, 0 failures, 4 m 35 s |

**UI:** `uiSim --gallery` renders 27 M17 screens for the DM32 class `240x320i10x5`. They are byte-identical to the
PNGs committed in the PR.

### M17 capability of the PR on the DM32

| Feature | Code | Host tests | On air (from the PR's own records, not re-verified here) |
|---|---|---|---|
| Frames, FEC, addresses | yes | yes | indirectly |
| Soft-modem RX, late entry | yes | yes | yes |
| TX via the HR_C7000 PHY (RRC 0.2 approximation of α=0.5) | yes | yes | yes, eye 0.83, BER 0 |
| Voice RX/TX, Codec 2 3200 (c2fx) | yes | yes | yes ("robotic", dropouts) |
| Codec 2 1600 voice+data, stream data | **not written** | – | – |
| Packet SMS (type 0x05) | yes | yes | **not verified** |
| BERT | yes (debug link) | yes | not recorded |
| Encryption, signatures, META position, hotspot, reflectors | **not written** | – | – |
| KISS or another host M17 data path | **not written**: KISS on UART0 and TCP 8001 is APRS/AX.25 | – | – |

## Safety mechanisms found upstream (all preserved)
- **Central TX gate:** `tx_held()` covers inhibit, hardware option, critical battery and thermal; `key_tx()` goes
  through it.
- **`tx_check()` refusals:**
  - TXDENY_AM and TXDENY_BCAST, whatever the codeplug says
  - RX-only channels and out-of-band frequencies
  - the test TX limit
- **M17-specific checks:**
  - no TX without a callsign
  - no TX on listen-only bands
  - 5 s CSMA wait and a 2.5 s maximum for packets
- **Timers and watchdogs:**
  - TX time-out, default 180 s; M17 obeys it
  - modem watchdog: PHY TX aborts after 200 ms without progress
- **Board level:**
  - the band table marks 65–136 MHz `tx=false`
  - the board's `tx()` re-checks the band and the PLL lock
  - `board_rf_safe()` runs at fault, reset and boot
- **Host side:**
  - the `sharedptt` gate on UART0
  - HIL tests need `--allow-rf`

## Doc drift noticed upstream (reported, not fixed)
- `m17.md:24` says physical-layer TX is "not written", but the provider and the on-air record show it works.
- `hardware-dm32.md` gives the UART0 divisor as 45 with interrupt TX at line 162, and as 46 with polling at
  line 1724.
- The `feature-matrix.md` "Whole images / DM-32UV" table is stale: it gives RAM 165,612 B and an image of about
  365 KB.
