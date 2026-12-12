# DM32 firmware resource report (Phase 2)

Measured on 2026-12-12 from linker maps and `make stack-check` of images built by `firmware/scripts/build_profiles.sh`
(RadioFoundry PR 1593 head `56417e3e`, overlays 0001 and 0002, csky-elf-gcc 14.2.0, `BOARD=dm32`).
**BUILD_VERIFIED, HARDWARE_UNVERIFIED.** Stack figures are static worst-case analysis, not measurements on the radio.

The application region is 880 KB (901,120 B) of flash and 211,456 B of RAM. Target: at least 10 % free in both.

## Before and after

| Image | Flash | Flash free | RAM | RAM free | Stack check |
|---|---|---|---|---|---|
| **Before:** m17-full-exp (all features, phase 1) | 864,800 B (95.97 %) | 36,320 B (4.0 %) | 199,912 B (94.54 %) | 11,544 B (5.5 %) | every task fits |
| baseline (PR tree, M17 off) | 794,864 B (88.21 %) | 106,256 B | 188,632 B (89.21 %) | 22,824 B | – |
| daily-no-kiss (approved removals only) | 582,744 B (64.67 %) | 318,376 B | 166,704 B (78.84 %) | 44,752 B | every task fits |
| **After: daily** (approved removals + M17 KISS + its UI) | **594,204 B (65.94 %)** | **306,916 B (34.1 %)** | **173,128 B (81.87 %)** | **38,328 B (18.1 %)** | every task fits; least free: idle task 120 B (unchanged from upstream) |
| daily-rx-only (daily, cannot key; Phase 4: no host register writes, no RAM-stub entry) | 584,352 B (64.85 %) | 316,768 B | 172,784 B (81.71 %) | 38,672 B | every task fits |
| daily-rx-only-novoice (daily-rx-only without on-radio M17 voice; no c2fx; Phase 4 as above) | 546,044 B (60.60 %) | 355,076 B (39.4 %) | 164,800 B (77.94 %) | 46,656 B (22.1 %) | every task fits |
| daily-aprs (daily with APRS kept) | 631,656 B (70.10 %) | 269,464 B (29.9 %) | 179,432 B (84.86 %) | 32,024 B (15.1 %) | every task fits |

Both targets are met by `daily`, `daily-rx-only`, `daily-rx-only-novoice` and `daily-aprs`. The 10 % target was not reached by removing or
weakening anything outside the operator-approved list: no protection, watchdog, TX gate or stack was touched.

Phase 4 (2026-12-12) made the RX-only profiles stricter, ported from DM32-Trunking's no-RF patch: overlay 0003 refuses every debug-link register, memory and pin write in `CONFIG_M17LINK_RX_ONLY` builds, and the RX-only profiles set `CONFIG_STUB_ENTRY=n` (no jump from the debug link to code loaded into RAM). Together (the RAM-stub entry removed, the small refusal check added) they save 1,628 B flash and 176 B RAM in `daily-rx-only-novoice` (547,672 → 546,044 B; 164,976 → 164,800 B) and 1,636 B / 176 B in `daily-rx-only`. Sizes are those of the CI build, whose version stamp names this repository as the source; a few bytes of the image are that label. `make stack-check`: every task fits in both, least free idle task 120 B. Only the RX-only rows above changed.

Phase 3 added the host stream source (host data streams and host-encoded voice+data, `radio_m17.c` `hs_*`, an
8-frame 128 B ring) and the stream request path in `radio_sm.c`: +2,004 B flash and +208 B RAM in `daily`
(591,316 / 172,904 before). The stack check still passes for daily and daily-rx-only (idle task 120 B free, as
upstream). The module tables below are from the Phase 2 maps and do not include this delta.

Phase 3 then added the Debug Link `m17link` view section (`m17link_view()`, read by `/api/view?section=m17link`
and by the Web Control status page): +632 B flash, 0 B RAM in `daily` (593,952 B). In builds without the TNC the
section reports `m17link.built=0` (+44 B in daily-no-kiss). The host-link mode selector itself is RadioFoundry's
existing `core/hostlink/hostlink.c`, unchanged; Phase 3 only added a host test for it.

Last, the Tools > M17 host link page gained the serial port's current protocol (KISS, PPP, CPS, hotspot or idle)
and the host stream counters: +252 B flash, +16 B RAM in `daily` (**594,204 B / 173,128 B**, the figures in the
table above). Stack check after this change: every task fits, least free idle task 120 B, for daily and
daily-rx-only.

The M17 KISS host data path with its UI cost 8,616 B of flash and 6,200 B of RAM in Phase 2 (daily minus
daily-no-kiss; 10,620 B / 6,408 B with the Phase 3 stream source): the TNC
6,388 B / 5,776 B, the Tools > M17 host link screens 2,228 B / 424 B (two 200 B text buffers). Builds without
`CONFIG_M17LINK_KISS` are unchanged, except that RadioFoundry's generated translation catalog indexes every `TR()` key in
the sources whether compiled or not, so profiles with the Spanish catalog (baseline, m17-*) carry 88 – 92 B more than in
phase 1; Daily has no catalog (daily-no-kiss: 582,700 B in Phase 2, 582,744 B with the Phase 3 Debug Link section stub). The TNC's RAM is
`port` 5,132 B (the TNC state 1,240 B on the host build, a 2,048 B receive record ring and a 1,800 B output staging
buffer) and `view` 628 B (the host link task's copy of the radio view, too large for its stack), plus 16 B of flags.

## What the Daily profile removes (operator-approved list only)

`CONFIG_DMR_TRUNK=n CONFIG_P25=n CONFIG_P25_TRUNK=n CONFIG_NXDN=n CONFIG_APRS=n CONFIG_SFR=n CONFIG_HOTSPOT=n
CONFIG_SATELLITE_TLE=n CONFIG_ZONE_SHARE=n CONFIG_LANG_ES=n`. The DM32 build has only English and Spanish catalogs.

The full feature diff of `make print-config` between m17-full-exp and daily is exactly: APRS (and APRS_AFSK, APRS_DMR,
APRS_RX, APRS_IGATE), DMR_TRUNK (TX, SUPL, GW), HOTSPOT (and HOTSPOT_SPLIT, the split-duplex repeater), LANG_ES,
NXDN (and its scrambler), P25, P25_TRUNK, SATELLITE_TLE, SFR (CWID, DUALPATH_RX), ZONE_SHARE, and two network services
that RadioFoundry builds only with APRS: **NET_KISS** (KISS over TCP, port 8001) and **NET_APRSIS** (APRS-IS gateway).
M17LINK_KISS is the only feature added.

### Retained, checked in the Daily configuration

DMR_IP_GATEWAY, NET_PPP, NET_TCP, NET_HTTP (+ gzip), NET_WEBCTL, NET_RIGCTL, SNMP, TFTP, TFTP_IDDB, MDNS,
DMR_CONTROL_STATION, DEBUGLINK, CPS_OPENFW, CPS_FAST, FM, FM_TX_TONES (CTCSS/DCS), DMR Tier II with privacy, SMS, GPS,
talker alias, roaming and emergency, AM_RX (airband, RX only), BCAST_FM (RX only), WATCHDOG, M17 voice/packet/contacts.

### Constraint: "keep KISS" and "remove APRS" conflict on NET_KISS

`core/net/kiss_tcp.c` is the APRS TNC's KISS port on TCP: it hands AX.25 frames to `aprs_host_kiss_bytes()` and has no
function without the APRS engine (`config/features.mk` refuses NET_KISS without APRS_AFSK). The serial KISS port is
kept in `daily` and now carries M17 KISS. If KISS over TCP must stay, use **`daily-aprs`**, which keeps APRS, NET_KISS
and NET_APRSIS at 70.00 % flash and 84.85 % RAM. In daily-aprs the serial KISS personality is M17 by default; the operator
switches it to the APRS TNC in Tools > M17 host link > "Host link serves" (`m17link_host_select`; see
docs/ui-ux/FIRMWARE_UI.md), so the APRS host TNC is reachable and linked in that image. M17 KISS over TCP does not exist and is not claimed (see "Common IP transport").

## Stacks (static worst case, `make stack-check`, daily)

| Task | Stack | Deepest path | Free |
|---|---|---|---|
| start | 2,560 | 1,724 | 640 |
| host (host link: PPP, CPS, debug link, KISS) | 3,008 | 1,796 | 1,016 |
| input | 1,024 | 432 | 396 |
| radio | 3,104 | 2,228 | 680 |
| ui | 2,064 | 1,440 | 428 |
| audio | 6,144 | 4,328 | 1,620 |
| dmr (soft modem, M17 receiver and its taps) | 2,048 | 1,144 | 708 |
| dmrrf | 1,024 | 376 | 452 |
| gps | 1,536 | 352 | 988 |
| timer | 1,024 | 296 | 532 |
| idle | 576 | 260 | 120 |
| interrupts | 2,048 | 424 | 1,496 |

The tool includes a 128 B margin and 68 B of port overhead. The M17 KISS path does not deepen the host task (its
deepest path is the debug link's M17 SMS request); the receiver taps add 12 B on the dmr task (1,132 → 1,144). The
TNC's KISS writer calls through a macro the tool cannot resolve; overlay 0002 names its target in
`tools/stack_check_edges.txt`, so no unresolved call from our code remains. No stack size was changed.

## Shared memory and lifecycle allocation

RadioFoundry already lends large workspaces between modes that cannot run together (`core/radio/radio_lend.c`; the
M17 engine, 3,784 B, asks `radio_p25_idle_mem()` for its memory). That mechanism was left as it is.

| Candidate | Saving | Decision |
|---|---|---|
| M17 KISS ring + staging (3,848 B) with the APRS host TNC buffers | ≈ 2 KB in daily-aprs | **Not done.** Exclusive only through the personality selector (now on Tools > M17 host link in daily-aprs); no proof yet that no APRS buffer is live after a switch |
| M17 KISS buffers with the DMR IP gateway / PPP buffers | ≈ 3.8 KB | **Rejected.** Both run on the host link task and can alternate within a session (PPP 0x7E and KISS 0xC0 share UART0); they are concurrently live |
| Output staging buffer (1,800 B): encode straight into the host link's output buffer | 1,800 B | **Candidate.** Safe by construction (single task) but changes the port API; needs its own host tests. Not needed for the target |
| `view` copy (628 B) | 628 B | Keep: the host link task's stack has 1,016 B free; moving it there would cut that to under 400 B |

None of these is needed to meet the target; no memory is shared between concurrently active components.

## Common IP transport (investigation, not implemented)

The DMR IP gateway carries IP over DMR data (ETSI TS 102 361-3) and PPP/TCP to the host. M17 has its own IP-over-M17
packet type (0x04, IPv4) in the M17 specification. A shared transport would put the gateway's IP stack above both air
interfaces. Nothing of this exists: the M17 path carries KISS frames only, and **M17 IP transport is not implemented**.
What the integration does preserve for it: M17 packets of any type except SMS are passed byte-exact in both directions.

## Per-module tables

Generated by `firmware/scripts/resource_audit.py` from the five link maps. Each byte is counted once, by address; the
linker merges all string literals into one pool, listed apart.


### Flash (bytes)

| module | m17-full-exp | daily-no-kiss | daily | daily-rx-only | daily-aprs | change vs m17-full-exp |
|---|---|---|---|---|---|---|
| core/ui | 231,952 | 143,847 | 145,090 | 145,090 | 146,259 | -85,693 |
| core/dmr | 100,109 | 60,448 | 60,448 | 59,909 | 61,118 | -38,991 |
| core/radio | 89,848 | 62,777 | 63,129 | 59,010 | 64,597 | -25,251 |
| (merged string literals) | 49,747 | 60,517 | 61,236 | 61,224 | 64,163 | +14,416 |
| core/net | 48,084 | 44,788 | 44,788 | 44,788 | 48,086 | +2 |
| core/debuglink | 35,544 | 27,108 | 27,108 | 27,108 | 28,326 | -7,218 |
| core/codeplug | 25,715 | 18,129 | 18,129 | 18,129 | 18,861 | -6,854 |
| third_party/c2fx | 24,722 | 24,722 | 24,722 | 24,722 | 24,722 | +0 |
| core/aprs | 22,678 | 0 | 0 | 0 | 22,678 | +0 |
| core/satellite | 22,398 | 0 | 0 | 0 | 0 | -22,398 |
| core/hotspot | 21,740 | 0 | 0 | 0 | 0 | -21,740 |
| platform/hrc7000 | 21,561 | 19,636 | 19,636 | 19,568 | 20,988 | -573 |
| core/p25 | 17,826 | 0 | 0 | 0 | 0 | -17,826 |
| core/mbe | 17,159 | 1,836 | 1,836 | 1,836 | 2,023 | -15,136 |
| core/m17 | 16,228 | 15,862 | 16,000 | 15,800 | 16,000 | -228 |
| drivers/modem | 14,972 | 12,633 | 12,633 | 12,165 | 12,715 | -2,257 |
| core/air | 10,394 | 10,340 | 10,340 | 10,340 | 10,340 | -54 |
| boards/dm32 | 8,977 | 8,717 | 8,717 | 7,727 | 8,977 | +0 |
| core/snmp | 8,692 | 7,875 | 7,947 | 7,947 | 8,636 | -56 |
| third_party/FreeRTOS-Kernel | 8,248 | 8,248 | 8,248 | 8,248 | 8,248 | +0 |
| core/cps | 7,371 | 7,363 | 7,364 | 7,364 | 7,363 | -8 |
| core/hostlink | 6,263 | 5,102 | 5,115 | 5,099 | 5,116 | -1,147 |
| core/nxdn | 6,218 | 0 | 0 | 0 | 0 | -6,218 |
| core/m17link | 0 | 0 | 6,030 | 5,938 | 6,050 | +6,050 |
| libgcc | 5,966 | 5,092 | 5,092 | 5,092 | 5,092 | -874 |
| core/position | 4,926 | 3,894 | 3,894 | 3,894 | 4,426 | -500 |
| core/input | 4,159 | 4,159 | 4,159 | 4,159 | 4,159 | +0 |
| core/storage | 4,051 | 4,056 | 4,056 | 4,056 | 4,056 | +5 |
| core/fec | 4,022 | 1,224 | 1,224 | 1,224 | 1,224 | -2,798 |
| drivers/rf | 3,640 | 3,640 | 3,640 | 3,574 | 3,640 | +0 |
| libc | 3,488 | 3,384 | 3,384 | 3,384 | 3,488 | +0 |
| core/settings | 2,336 | 2,340 | 2,340 | 2,340 | 2,340 | +4 |
| core/crash | 2,336 | 2,336 | 2,336 | 2,336 | 2,336 | +0 |
| core/support | 2,113 | 2,143 | 2,143 | 2,143 | 2,143 | +30 |
| drivers/cal | 1,838 | 1,838 | 1,838 | 1,326 | 1,838 | +0 |
| drivers/bcast | 1,530 | 1,530 | 1,530 | 1,530 | 1,530 | +0 |
| core/app | 1,304 | 1,304 | 1,304 | 1,304 | 1,304 | +0 |
| core/stubentry | 1,140 | 1,106 | 1,106 | 1,106 | 1,106 | -34 |
| drivers/input | 806 | 806 | 806 | 806 | 806 | +0 |
| drivers/gps | 694 | 694 | 694 | 694 | 694 | +0 |
| drivers/flash | 677 | 677 | 677 | 677 | 677 | +0 |
| drivers/display | 658 | 658 | 658 | 658 | 658 | +0 |
| drivers/bus | 528 | 528 | 528 | 528 | 528 | +0 |
| **total** | **862,658** | **581,357** | **589,925** | **582,843** | **627,311** | -235,347 |

### RAM (bytes, MODEM_BSS apart)

| module | m17-full-exp | daily-no-kiss | daily | daily-rx-only | daily-aprs | change vs m17-full-exp |
|---|---|---|---|---|---|---|
| platform/hrc7000 | 53,625 | 52,299 | 52,299 | 52,299 | 52,645 | -980 |
| core/ui | 51,738 | 50,143 | 50,575 | 50,575 | 50,579 | -1,159 |
| core/radio | 24,414 | 15,863 | 15,867 | 15,854 | 15,899 | -8,515 |
| core/dmr | 15,322 | 13,054 | 13,054 | 13,054 | 13,054 | -2,268 |
| drivers/modem | 9,750 | 7,486 | 7,486 | 7,486 | 7,486 | -2,264 |
| core/net | 9,004 | 8,653 | 8,653 | 8,653 | 9,004 | +0 |
| core/hotspot | 7,407 | 0 | 0 | 0 | 0 | -7,407 |
| core/m17link | 0 | 0 | 5,772 | 5,768 | 5,772 | +5,772 |
| core/aprs | 5,515 | 0 | 0 | 0 | 5,515 | +0 |
| core/codeplug | 3,996 | 1,351 | 1,351 | 1,351 | 1,351 | -2,645 |
| core/debuglink | 3,580 | 3,380 | 3,380 | 3,380 | 3,380 | -200 |
| core/hostlink | 3,097 | 2,680 | 2,680 | 2,680 | 2,680 | -417 |
| core/snmp | 2,683 | 2,683 | 2,683 | 2,683 | 2,683 | +0 |
| core/settings | 1,798 | 1,798 | 1,798 | 1,798 | 1,798 | +0 |
| core/input | 892 | 892 | 892 | 892 | 892 | +0 |
| drivers/display | 640 | 640 | 640 | 640 | 640 | +0 |
| core/crash | 538 | 538 | 538 | 538 | 538 | +0 |
| (modules under 512 B) | 3,267 | 2,714 | 2,714 | 2,696 | 2,756 | -511 |
| **total** | **197,266** | **164,174** | **170,382** | **170,347** | **176,672** | -20,594 |

### Output sections (bytes)

Linker total, then in brackets the bytes the module tables leave out (alignment fill).

| section | m17-full-exp | daily-no-kiss | daily | daily-rx-only | daily-aprs |
|---|---|---|---|---|---|
| .text | 679,936 (1,998) | 468,044 (1,248) | 475,776 (1,296) | 468,840 (1,268) | 509,064 (1,362) |
| .rodata | 170,792 (64) | 103,456 (42) | 104,340 (42) | 104,168 (44) | 108,264 (42) |
| .vectors | 512 (0) | 512 (0) | 512 (0) | 512 (0) | 512 (0) |
| .ramfunc | 13,236 (52) | 10,420 (32) | 10,420 (32) | 10,420 (32) | 10,640 (32) |
| .ram_lo | 23,964 (2,058) | 16,556 (2,058) | 16,556 (2,058) | 16,556 (2,058) | 21,208 (2,054) |
| .data | 836 (28) | 780 (21) | 780 (21) | 780 (21) | 804 (25) |
| .bss | 128,204 (500) | 105,280 (415) | 111,480 (407) | 111,444 (406) | 112,892 (425) |
| .rtos_heap | 33,152 (0) | 33,152 (0) | 33,152 (0) | 33,152 (0) | 33,152 (0) |
| .modem_bss | 6,144 (0) | 6,144 (0) | 6,144 (0) | 6,144 (0) | 6,144 (0) |

### Largest input sections, m17-full-exp

| bytes | section | symbol | module |
|---|---|---|---|
| 38,037 | .rodata | `app_start.str1.1` | (merged string literals) |
| 34,100 | .bss | `fb_words` | core/ui |
| 33,152 | .rtos_heap | `.rtos_heap` | platform/hrc7000 |
| 21,050 | .rodata | `lang_es_text` | core/ui |
| 20,231 | .rodata | `lang_en_text` | core/ui |
| 15,034 | .rodata | `jbmono_16x32_bits` | core/ui |
| 8,319 | .rodata | `jbmono_12x24_bits` | core/ui |
| 7,384 | .bss | `static_codec` | core/radio |
| 7,168 | .bss | `state` | platform/hrc7000 |
| 6,924 | .rodata | `http_asset_0` | core/net |
| 6,804 | .rodata | `jbmono_9x18_bits` | core/ui |
| 6,356 | .text | `radio_sm_request` | core/radio |
| 5,968 | .text | `radio_sm_poll` | core/radio |
| 5,656 | .text | `deliver` | core/dmr |
| 4,828 | .text | `radio_sm_tick` | core/radio |
| 4,624 | .ram_lo | `.ram_lo` | core/aprs |
| 4,550 | .text | `dmr_call_poll` | core/dmr |
| 4,448 | .text | `debuglink_view_section` | core/debuglink |
| 4,096 | .modem_bss | `.modem_bss` | core/storage |
| 4,032 | .rodata | `jbmono_8x16_bits` | core/ui |
| 4,020 | .ram_lo | `.ram_lo` | core/radio |
| 3,996 | .text | `ui_app_tick` | core/ui |
| 3,792 | .text | `c2fx_lpc_analyze` | third_party/c2fx |
| 3,692 | .bss | `sp` | core/hotspot |
| 3,444 | .ram_lo | `.ram_lo` | core/net |
