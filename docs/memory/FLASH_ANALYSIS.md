<!-- SPDX-License-Identifier: MIT -->
# Flash analysis (Phase 15A)

All figures are MEASURED from the linker maps of B00 (`m17link-integration`), B18 (`m17link-lean`) and B19 (`m17link-lean-net`). The application region is 901,120 B. FLASH used = `.text + .rodata + .ramfunc load + .data load`.

## 1. Summary

| Profile | FLASH used | % | Free | Δ vs integration |
|---|---|---|---|---|
| m17link-integration (B00) | 751,804 | 83.43 | 149,316 | |
| **m17link-lean (B18)** | **635,648** | **70.54** | **265,472** | **−116,156** |
| **m17link-lean-net (B19)** | **663,732** | **73.66** | **237,388** | **−88,072** |

## 2. By section

| Section | B00 | B18 | Δ | B19 | Δ |
|---|---|---|---|---|---|
| `.text` | 556,788 | 463,664 | −93,124 | 488,376 | −68,412 |
| `.rodata` | 183,464 | 160,660 | −22,804 | 164,020 | −19,444 |
| `.ramfunc` (load) | 10,292 | 10,292 | 0 | 10,292 | 0 |
| `.data` (load) | 1,260 | 1,032 | −228 | 1,044 | −216 |

## 3. By subsystem (Δ vs B00)

| Subsystem | B00 FLASH | lean Δ | lean-net Δ |
|---|---|---|---|
| Networking | 61,508 | −61,508 | −41,228 |
| DMR | 69,218 | −26,102 | −23,184 |
| UI | 253,525 | −8,991 | −8,230 |
| Merged strings | 31,341 | −7,141 | −4,636 |
| Radio core | 45,351 | −4,558 | −4,490 |
| C runtime | 36,903 | −2,016 | −2,016 |
| Diagnostics | 35,833 | −1,831 | −920 |
| Storage | 26,089 | −1,728 | −1,728 |
| Band scope | 886 | −882 | −882 |
| HostLink | 18,828 | −635 | −52 |
| Messenger | 15,047 | −430 | −430 |
| M17, RTOS, all others | | −40 | −24 |

No M17, Codec 2, Hebrew, GPS, analog FM, broadcast FM, AM or audio code was removed. Those groups have 0 change in both profiles, apart from 16 B of M17 glue and 24 B of RTOS hooks.

## 4. Largest items removed (lean, B18 vs B00)

| Δ | Item | Object |
|---|---|---|
| −7,132 | merged string pool shrinks (`app_start.str1.1`) | core/app/app.o (LTO output) |
| −6,924, −1,941 | HTTP static files (`http_asset_0`, `_2`) | core/net/http.o |
| −2,580 | `r_recv` (rigctld) | core/net/rigctld.o |
| −2,142, −920, −708 | roaming (`roam_poll`, `roam_sample`, `roam_publish`) | core/radio/roam.o, radio_sm.o |
| −2,016, −1,088 | mDNS | core/net/mdns.o |
| −1,948 | `ipGatewayEthernetIn` | core/dmr/ipGateway.o |
| −1,783, −1,229 | Hebrew and English strings of removed screens (`lang_he_text`, `lang_en_text`) | core/ui/i18n.o |
| −1,722 | `tcp_input_to` | core/net/tcp.o |
| −1,444, −908, −620, −608 | HTTP server | core/net/http.o |
| −1,346, −616 | SNMP | core/snmp |
| −1,268 | TFTP | core/net/tftp.o |
| −1,212, −1,008 | web control | core/net/webctl.o |
| −1,020 | PPP state machine | core/net/ppp.o |
| −968, −944, −692 | DMR data service (SMS, LRRP paths) | core/dmr/dmrDataService.o |
| −870 | DMR GPS | core/dmr/call/dmr_lc.o |
| −864 | Band scope drawing (`sc_draw`) | core/m17link/m17link_ui.o |
| −756 | LRRP decoder | core/dmr/dmrLrrp.o |

The Hebrew catalog shrinks only by the strings of the removed screens. Every string a lean screen uses is still there, and the menu audit checks every screen in Hebrew mode ([REGRESSION_REPORT.md](REGRESSION_REPORT.md)).

## 5. Unattributed bytes

The analyzer counts every byte in its section, object and subsystem. It also reports bytes inside an input section that no symbol covers (`flash_unattributed`, 65,904 B in B00): anonymous string literals, switch tables and literal pools between functions. The largest share, 30,965 B, is anonymous `.rodata` in the LTO output, which the map attributes to `core/app/app.o`. Separately, the linker merged away 34,125 B of duplicate strings (`flash_strings_merged_away`). Totals reconcile exactly with `csky-elf-size` in every row.

## 6. Single features (from the matrix, FLASH Δ vs B00)

| Row | Switch | FLASH Δ |
|---|---|---|
| B15 | `DMR_IP_GATEWAY=n` (all IP) | −73,340 |
| B09 | all advanced DMR | −36,644 |
| B15a | `NET_TCP=n` | −31,336 |
| B12 | SNMP + TFTP + mDNS | −25,832 |
| B14 | `NET_HTTP=n` | −22,064 |
| B10 | `NET_WEBCTL=n` | −15,540 |
| B05 | `DMR_ROAMING=n` | −13,084 |
| B12a | `SNMP=n` | −9,184 |
| B12b | `TFTP=n` | −9,140 |
| B06 | `DMR_PRIVACY=n` | −7,708 |
| B03 | `DMR_GPS=n LRRP=n` | −7,212 |
| B12c | `MDNS=n` | −7,216 |
| B11 | `NET_RIGCTL=n` | −4,240 |
| B01 | `M17LINK_SCOPE=n` | −3,792 |
| B02 | `DMR_SMS=n` | −3,608 |
| B16 | `M17LINK_INBOX_ALL=n` | −1,084 |
| B14a | `NET_HTTP_GZIP=n` | **+18,872** (files stored uncompressed) |

Lean experiments (vs B18 = 635,648): `GPS_SKY=n` −6,448 (B20e), `FONT_BIG=n` −7,224 (B20g), `CPS_FAST=n` −4,200 (B20f), `DIAG=n` −3,296 (B20h), `DEBUG_MEM=n` −1,152 (B20d), `CRASH_REPORT=n` −2,100 (B20c). None is adopted: each removes a user, diagnostic or safety feature outside the brief's removal list.
