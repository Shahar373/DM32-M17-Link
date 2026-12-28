# DM32 firmware build profiles

## Primary profiles: RX+TX (Phase 6)

The release line is RX+TX from the first release; there is no RX-only primary image. Two user-facing profiles, both
with every protection kept, the TX guard of overlay 0004 ([TX_AUTHORIZATION.md](../docs/architecture/TX_AUTHORIZATION.md))
and RadioFoundry's runtime TX inhibit. Neither has DMR Tier III trunking (Phase 6 took it out of experimental too).

| Profile | Make variables (besides `BOARD=dm32`) | Flash (of 880 KB) | RAM (of 206.5 KB) | Purpose |
|---|---|---|---|---|
| **m17link-daily** ("M17Link-Daily") | Daily set `CONFIG_M17LINK_KISS=y CONFIG_M17LINK_TX_GUARD=y CONFIG_STUB_ENTRY=n CONFIG_M17LINK_C2_1600=y CONFIG_M17LINK_APPS=y CONFIG_M17LINK_SCOPE=y` | 659,576 B (73.20 %) | 181,616 B (85.89 %) | Normal operation. RX+TX: FM and DMR Tier II simplex and repeaters, DMR SMS, DMR IP Gateway, M17 voice 3200 and native Codec 2 1600 (voice+data) on the radio, M17 packets, KISS host link. Standalone apps: Messages, Link test, Radio health, and the receive-only Band scope, **off at every power-on** (Phase 7: an experimental feature until hardware validation; OK on its screen switches it on until power-off, only with the radio's own keys). Airband AM and broadcast FM stay RX-only. All network services |
| **m17link-experimental** ("M17Link-Experimental") | as m17link-daily, plus `CONFIG_M17LINK_SCOPE_ON=y` | 659,580 B (73.20 %) | 181,616 B (85.89 %) | Daily with the Band scope on at power-on. New diagnostics land here first |

Least free stack (static, `make stack-check`), both images (Phase 7): host 968 B, radio 680 B, UI 428 B, audio
1,620 B; every task fits ([RESOURCE_CONCURRENCY_AUDIT.md](../docs/development/RESOURCE_CONCURRENCY_AUDIT.md); Phase 6:
host 880 B, UI 412 B). Before the Phase 6 apps `m17link-daily` was 603,448 B / 173,832 B (host 1,016 B, UI 428 B free); details in
[STANDALONE_APPS.md §3](../docs/architecture/STANDALONE_APPS.md). The Phase 5B images stay buildable as
`m17link-daily-5b` (no 1600, no apps) and `m17link-experimental-5b` (with trunking) for comparison.

Both are **BUILD_VERIFIED** (2026-12-12, sizes above; the build checks below pass) and **HARDWARE_UNVERIFIED**.
Both link c2fx and Codec 2 1600, whose licence questions are open ([LICENSES.md](../docs/LICENSES.md),
[CODEC2_LICENCE_PATHS.md](../docs/development/CODEC2_LICENCE_PATHS.md)). So no binary of either is published: CI
builds and checks them and generates the LGPL relink kit ([LGPL_RELINK_KIT.md](../docs/development/LGPL_RELINK_KIT.md)),
and the operator builds them locally ([WSL_BUILD.md](../docs/development/WSL_BUILD.md),
[RXTX_OPERATOR_TEST_PLAN.md](../docs/release/RXTX_OPERATOR_TEST_PLAN.md)). The first physical candidate is
`m17link-daily` with runtime TX inhibit on.

- **Standalone apps (overlay 0006, `CONFIG_M17LINK_APPS`).** Messages, Link test and Radio health under Tools > M17
  host link, plus the Band scope (`CONFIG_M17LINK_SCOPE`, experimental). The firmware never keys by itself: receipts
  and reports ride only on the operator's 1600 voice TX; the link-test echo responder is the only exception and needs
  local confirmation, keys only within limits (≤ 10 min, ≤ 500 echoes, ≥ 500 ms apart) and goes through the same TX
  guard. Messages are kept in RAM only. [STANDALONE_APPS.md](../docs/architecture/STANDALONE_APPS.md).
- **Runtime TX inhibit**: RadioFoundry's persisted TX inhibit (Settings) works in both. The guard makes it one-way for
  the host: a host can never switch it off, and switching it on drops the Remote TX permission.
- **Checks made by `build_profiles.sh` on each RX+TX image:**
  - the board's `tx()` is the real one;
  - `m17link_remote_tx_use`, `_grant`, `m17link_tx_menu_hold`, `m17link_inhibit_clear_allowed` and
    `m17link_tx_injected_hold` are linked;
  - `stub_entry_request` is absent;
  - the KISS TNC is linked.

  `m17link_preflight.py --rxtx` repeats the TX-guard and RAM-stub checks from the linker map and flags. On images
  with `CONFIG_M17LINK_C2_1600=y` (both primary profiles) `build_profiles.sh` also checks that
  `c2x1600_decode_half`, `c2x1600_encode_half`, `c2x1600_dec_flush`, `c2x1600_envelope`, `m17VoiceSetTx1600` and
  `m17link_codec/c2x1600.o` are linked.
- **Native Codec 2 1600 (overlay 0005, both primary profiles since Phase 6).** It costs 9,020 B flash and 576 B RAM over the
  same image without it (Phase 5B: 4,220 / 536 at integration, then +2,484 B for the faster envelope and
  +2,316 B / +40 B for the timing diagnostics and the codec-bench stage). The research decoder and encoder (`research/codec2/c2x1600`, copied to `m17link_codec/` by
  `sync_tree.sh`) run in two 20 ms halves per 40 ms frame, so no audio block carries a whole frame's work. The
  output is bit-identical to the whole-frame calls (golden digest `98eb96fd` since the Phase 5B envelope; it was
  `f9a0285d`). The decoder shares c2fx's memory; the
  3200 and 1600 encoders share one union. Status: IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED (`m17VoiceC1600Test`,
  1,716 checks; `m17BenchC1600Test`; uiSim codec row), HARDWARE_UNVERIFIED. Whether it meets the 40 ms frame deadline on the radio is
  **not known** until C1 and C6. On local 1600 TX the data half carries the Phase 6 application data (messages, receipts, reports) when any is queued, else zeros.
- **Codec diagnostics (both primary profiles).** The debug link's `m17link` view reports each 1600 half's decode and
  encode time (`c1600_dec_us_avg`/`_peak`, `c1600_enc_us_avg`/`_peak`, µs) and `c1600_late` (halves of 20 ms or
  more). The codec bench command, which needs no RF, now also times 40 decode halves of a worst-case frame and 40
  encode halves (`c2.c1600_*` in the m17 cal view). Stack, heap, watchdog gaps and audio queue under/overruns come
  from RadioFoundry's `tasks` and `watchdog` sections and the `m17v.*` lines. List:
  [CODEC2_NATIVE_RESEARCH.md §10.5](../docs/development/CODEC2_NATIVE_RESEARCH.md). Stack check with all of it:
  every task fits; the audio task has 1,620 B of 6,144 B free.
- **Overlay 0004 leaves the other profiles byte-identical.** Built at one commit time, `daily-rx-only-novoice` and
  `daily` give the same SHA-256 with and without it. The guard's input hook is a macro, so `input_task.c`'s line
  numbers, which `configASSERT` reports, do not move. Overlay 0005 leaves `m17link-daily`, `daily-rx-only-novoice`
  and `daily` byte-identical in the same way (all of it is under `CONFIG_M17LINK_C2_1600`).

## Lean profiles (Phase 15A, not in the default list)

Two additional memory-optimized profiles, built only when named (`build_profiles.sh m17link-lean m17link-lean-net` or
[firmware/lean/build_lean.sh](lean/README.md)). The daily, experimental and integration profiles are unchanged.

| Profile | Make variables | Removed | Purpose |
|---|---|---|---|
| **m17link-lean** | `m17link-integration` without `CONFIG_M17LINK_SCOPE=y CONFIG_M17LINK_INBOX_ALL=y`, plus `CONFIG_DMR_SMS=n CONFIG_DMR_GPS=n CONFIG_DMR_LRRP=n CONFIG_DMR_ARS=n CONFIG_DMR_SIGNALING=n CONFIG_DMR_ROAMING=n CONFIG_DMR_PRIVACY=n CONFIG_DMR_TALKER_ALIAS=n CONFIG_IDDB_COMPACT=n CONFIG_DMR_IP_GATEWAY=n CONFIG_DMR_UDP_COMPRESS=n` | Band scope, combined inbox, advanced DMR services, all on-radio IP | most free RAM and flash; host tools use KISS, DebugLink and CPS |
| **m17link-lean-net** | as lean, but instead of `CONFIG_DMR_IP_GATEWAY=n`: `CONFIG_NET_WEBCTL=n CONFIG_NET_RIGCTL=n CONFIG_SNMP=n CONFIG_TFTP=n CONFIG_MDNS=n CONFIG_DMR_CONTROL_STATION=n TCP_CONNS=1` (Phase 16C: one TCP connection, owner decision) | as lean, but PPP, TCP, the read-only HTTP server (`/status`, `/api/view`) and the DMR IP gateway stay; at most one TCP connection open at a time (how a second, simultaneous client — gateway and Studio together — behaves is NOT VERIFIED on hardware) | lean with the HTTP status views for Studio and the gateway |

Both keep every mandatory feature and protection: M17 (3200/1600, packet, messenger, Hebrew), analog FM, broadcast FM and
airband RX-only, basic DMR Tier II with emergency, GPS, KISS, DebugLink, CPS, crash log and report, TX guard and TX
inhibit. `build_profiles.sh` checks the mandatory symbols and refuses any symbol of a removed service. Overlays 0500
(an include guard fix), 0501 (Tools > Roaming hidden without roaming) and 0502 (a call guarded by its callee's build condition) leave the other profiles bit-identical. Sizes,
the build matrix and the network compatibility table: [docs/memory/](../docs/memory/HANDOFF.md). Both are
**BUILD_VERIFIED** and **HARDWARE_UNVERIFIED**; no binary is published.

## Historical and reference profiles

The profiles below are kept, with their tests, for reproducibility (Alpha 0.1 and 0.2 were built from
`daily-rx-only-novoice`). They are no longer the primary deployment path.

Base: RadioFoundry PR 1593 head `56417e3e` (pskillen `feat/m17`) with `overlays/0001-dm32-lab-rx-only.patch` and
`overlays/0002-m17link-kiss-host-data-path.patch` (and 0003, 0004 since Phases 4 and 5B), plus this repository's own sources copied in by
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
| **m17link-hd-ref** | Daily set `CONFIG_M17LINK_RX_ONLY=y CONFIG_M17LINK_STUB_ENTRY=n CONFIG_M17LINK_NO_TX_PATH=y` | 552,240 B (61.28 %) | 164,504 B (77.80 %) | every task fits (idle task 120 B free) | Research reference: receive only, transmit code not linked |
| **m17link-hd-rx** | m17link-hd-ref `CONFIG_M17LINK_HD_RX=y` | 569,072 B (63.15 %) | 164,648 B (77.86 %) | every task fits | Research: **receives** experimental HD voice beside standard M17. Not flashed, not verified on a radio. [Evidence](../research/m17link-hd-voice-data/phase2/README.md) |
| **m17link-hd-bench** | m17link-hd-rx `CONFIG_M17LINK_HD_BENCH=y` | 574,688 B (63.77 %) | 171,760 B (81.23 %) | every task fits | Research: as above, and times the IMBE encoder, decoder and Viterbi on the radio (no RF) |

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

### m17link-c1a (diagnostics only)

Build with `firmware/scripts/build_profiles.sh m17link-c1a` in a fresh pinned
tree. This inherits m17link-daily including its TX guard and adds CONFIG_TASK_CPU.
Keep TX inhibited and 3200 selected. No change to normal playback. CPU accounting
adds overhead, so record the image and keep results separate from daily.

Use the matching patched tools/rfoundry_debug.py from that tree. On Windows,
with Studio disconnected, capture one run per file:

```powershell
py .\rfoundry_debug.py --port COM4 tasks cpu --window 2
py .\rfoundry_debug.py --port COM4 m17 bench | Tee-Object bench1.txt
py .\rfoundry_debug.py --port COM4 view --section tasks | Tee-Object tasks1.txt
```

The CPU window above is a baseline outside the benchmark. After 40 scheduled
decode halves the benchmark resets the decoder and replays one frame. The two
c2.c1600_ns0/ns1 readings suspend scheduling separately for each half with
interrupts enabled and a yield between halves. They include interrupt time.
They cannot establish the cause of an outlier or replace the scheduled peak.
Only the diagnostic build adds this work. Compare several runs using
`python tools/diagnostics/c1a_report.py bench1.txt tasks1.txt` from this repo.
Keep the 16 ms target and 20 ms deadline separate. An isolated result above
target warrants profiling the decoder and interrupts before changing priorities.

Since Session 2 (overlay 0100) the 1600 keys are in their own view section,
`m17_c16`, which `m17 bench` reads too (in `m17_cal` they made the reply too long
and the last block was cut off). The section breaks the same 40 scheduled halves
down: `c16.own_*` is a half's time less the time other tasks ran in its place
(from the scheduler's switch hooks), `c16.steal_by` names the task behind the
longest absence, `c16.cyc_ms` is the counter rate measured against `hal_micros`,
and `c16.hist` counts halves per 2 ms bin. The gate stays `c2.c1600_dec_cycles`.
The test procedure is docs/development/NEXT_HARDWARE_TEST.md.

### m17link-c1a-ramfft (diagnostics only, A/B)

`m17link-c1a` plus `CONFIG_M17LINK_FFT_RAM` (overlay 0102): the MBE real FFT, about
half of the 1600 decode's instructions, runs from RAM instead of execute-in-place
flash. The code and its output are the same (bit-exact); RAM use rises about 1.2 KB
(86.68 %). It exists only to compare with `m17link-c1a` on the same radio: if the
own decode time drops clearly, the decode waits on flash. Not a release image.

### m17link-msg-long (experimental)

`m17link-daily` plus `CONFIG_M17LINK_MSG_LONG` (overlay 0104): 160-byte message store, 12 quick replies of 48 bytes.
The VD protocol stays at 80 bytes: a longer text goes as an M17 SMS only when the user chooses it, and the radio says
that this route has no delivery receipt. 679,528 B flash, 186,456 B RAM at Phase 9; UI stack 332 B free.

### m17link-integration (Phase 9 test candidate)

`m17link-daily` plus every reviewed radio UI switch: home design D, English by default with Hebrew selectable
(`CONFIG_LANG_HE`), keypad layout A at start-up (B selectable), the combined inbox as an extra view next to the
separate M17 and DMR inboxes, notifications, link quality screens, the quick reply editor, the placeholder boot logo
and the Band scope off at power-on. Standard message store. It exists to test those switches together on the radio;
it does not replace `m17link-daily`. 722,256 B flash, 184,032 B RAM at Phase 9. The build refuses an image whose
linker map contains simulator code. Overlays 0300 (host TX state on Tools > M17 host link) and 0301 (a simulator
build switch, no image change) are in every profile's tree. Sizes and hashes: docs/integration/BUILD_MATRIX.md.

## m17link-preview-rc2-fp2 (Field Preview 2)

`m17link-rc23-c4` with `CONFIG_M17LINK_DATAONLY=n` and no other difference: the experimental DATA ONLY (APL) receiver, which
answers by radio, is not in the image. The build refuses an image that links it. Same stack floors as `m17link-rc23-c4`.
753,412 B flash, 178,584 B RAM. For a supervised bench evaluation only; details in
[docs/field-preview-2](../docs/field-preview-2/README.md).

## m17link-preview-rc2-fp21 (FP2.1)

`m17link-preview-rc2-fp2` plus `CONFIG_M17LINK_FP21=y`: guarded channel deletion, kept preferences with the device role, live callsign
validity and the latest report's result. No transmit permission or location consent is kept. The only profile that carries the switch; not
run on a radio. [docs/field-preview-2.1/FIRMWARE.md](../docs/field-preview-2.1/FIRMWARE.md)

## m17link-fp3-hd-lab and m17link-fp3-hd-lab-ref (FP3 HD laboratory, research)

`m17link-fp3-base` with the transmitter locked (`CONFIG_M17LINK_RF_LOCK=y`; checked in the linked image). `-ref` stops there. The laboratory adds `CONFIG_M17LINK_HD_RX`,
`HD_DATA` and `HD_SELF` (overlay 2100): HD voice and HD DATA reception beside standard M17. **Never run on a radio, not for release; the IMBE review is open.**
[HD_LAB](../docs/fp3/HD_LAB.md), sizes in [RESOURCES](../docs/fp3/RESOURCES.md)

## m17link-fp3-full, m17link-dedicated, m17link-engineering (FP3.1)

`m17link-fp3-full`: [FULL](../docs/fp3/FULL.md). The other two derive from it: [OPTIMIZATION](../docs/fp31/s3/OPTIMIZATION.md). All three have the corrected end of a
computer's stream (`CONFIG_M17LINK_STREAM_END`, overlay 3500, [STREAM_END](../docs/fp31/s3/STREAM_END.md)), so `m17link-fp3-full` no longer builds the installed image:
the way back is the file of source `5ea1b0d`.

## m17link-fp3-base (FP3 resource study, experimental)

`m17link-preview-rc2-fp21` with four switches that save flash and RAM and take out no function: `CONFIG_M17LINK_SMALL_LIBC`, `HE_COMPACT`, `COLD_RAM`
and `SHARED_POOL` (overlay 2000, all off by default). The base for adding FP3 features. Same stack floors as FP2.1. **Never run on a radio, not for
release.** Sizes, trade-offs and the recommended FP3 set: [docs/fp3/RESOURCE_STUDY.md](../docs/fp3/RESOURCE_STUDY.md)
