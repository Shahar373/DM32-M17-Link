<!-- SPDX-License-Identifier: MIT -->
# Feature dependencies (Phase 15A)

This page covers how the build switches of the removal candidates depend on each other, and which mandatory features each one touches. Switch derivations come from RadioFoundry `config/features.mk`, `platform/hrc7000/config.mk` and `boards/dm32/config.mk` (PR 1593 tree 56417e3e), and from the M17Link overlays. Measured sizes are in [BUILD_MATRIX.md](BUILD_MATRIX.md).

## 1. Dependency graph of the removal candidates

```
CONFIG_DMR (kept)
├── DMR_PRIVACY ── DMR_AES
├── DMR_TALKER_ALIAS
├── DMR_GPS
├── DMR_SMS ── DMR_TMS
├── DMR_ARS, DMR_LRRP, DMR_SIGNALING, DMR_ROAMING, DMR_UDP_COMPRESS, IDDB_COMPACT
├── DMR_EMERGENCY (kept: mandatory)
├── CRASH_REPORT (kept: CRASH_SCREEN and DMR; safety)
├── NET_PPP (hrc7000: HOSTLINK and DMR)
│   └── DMR_IP_GATEWAY (DMR and (USB_NETWORK or NET_PPP))
│       ├── NET_TCP ─┬── NET_HTTP ─┬── NET_HTTP_GZIP
│       │            │             └── NET_WEBCTL
│       │            ├── NET_RIGCTL
│       │            └── TCP_CONNS (default 3, platform)
│       ├── NET_USRP (board: n), MDNS, TFTP ── TFTP_IDDB, SNMP, DMR_CONTROL_STATION
└── DMR_DATA_CORE := any of DMR_SMS, DMR_ARS, DMR_LRRP, DMR_SIGNALING, DMR_EMERGENCY, DMR_IP_GATEWAY,
                     ZONE_SHARE, CRASH_REPORT, APRS_DMR  (derived, never set directly)

CONFIG_M17LINK_APPS (kept)
├── M17LINK_SCOPE ── M17LINK_SCOPE_ON      (Band scope, removal candidate)
└── M17LINK_INBOX_ALL                      (combined M17+DMR inbox, overlay 0205, removal candidate)
```

Consequences used by the profiles:

- `CONFIG_DMR_IP_GATEWAY=n` takes TCP, HTTP, gzip, web control, rigctld, mDNS, TFTP, SNMP and the control station with it (B15). Lean adds `CONFIG_NET_PPP=n` implicitly: with no IP gateway, nothing uses PPP, and the build check confirms no `ppp_` symbol is linked.
- `CONFIG_DMR_PRIVACY=n` takes `DMR_AES`. `CONFIG_DMR_SMS=n` takes `DMR_TMS`.
- `DMR_DATA_CORE` stays on in both lean profiles, because `DMR_EMERGENCY` and `CRASH_REPORT` stay ([DMR_DEPENDENCIES.md](DMR_DEPENDENCIES.md) §3).
- The combined inbox only merges DMR SMS into the M17 messages list. With DMR SMS off it would show M17 messages only, so it goes too (B16).
- `NET_HTTP_GZIP=n` **grows** the image by about 19 KB (B14a). The HTTP server's static files (and with web control its front panel) are stored gzip-compressed. Without gzip they are stored as they are (`Makefile:477-489`). It is not a removal candidate on its own.

## 2. Removal candidates against mandatory features

| Candidate | Touches a mandatory feature? | Evidence |
|---|---|---|
| Band scope | no. RX-only diagnostic; no other screen uses it | `m17l_scope.c` is only linked through `M17L_APPS_SCOPE`; menu audit: only `m17a-scope` disappears |
| Combined inbox | no. Messenger, conversations and quick replies are separate screens | menu audit: only `m17a-all` disappears |
| DMR SMS, TMS | no. M17 messaging is separate | `m17l_msgr` does not call `dmrDataService` |
| DMR GPS, LRRP | no. The GPS receiver, `position_*`, GPS screens and M17 location stay | lean check: `position_nmea` linked |
| DMR ARS, signaling, roaming, talker alias, privacy/AES, compact ID database | no. Basic Tier II voice, talkgroups, private calls, color code, timeslot and contacts stay | lean check: `dmr_call_poll` linked; DMR ID database falls back to format N |
| DMR IP gateway, PPP, TCP, HTTP and services | no. KISS, DebugLink and CPS are separate host-link personalities | lean check: KISS TNC and `m17link_remote_tx_use` linked; [NETWORK_COMPATIBILITY.md](NETWORK_COMPATIBILITY.md) |
| DMR emergency | **yes, mandatory**. Not removed | |
| Crash report | **safety**. Not removed | |

## 3. Mandatory features: what links them (checked in every lean build)

`build_profiles.sh` refuses a lean image unless these symbols are linked:

| Feature | Symbol |
|---|---|
| M17 messenger | `m17l_msgr_init` |
| Hebrew glyphs, keypad input, RTL | `m17h_glyph`, `m17h_in_backspace`, `m17h_disp_has_rtl` |
| GPS | `position_nmea` |
| Airband AM RX-only refusal | `radio_am_tx_refused` |
| Broadcast FM | `bcast_cfg` |
| DTMF, CTCSS | `dtmf_poll`, `ctcss_by_addr` |
| Basic DMR | `dmr_call_poll` |
| TX guard (remote TX authorization) | `m17link_remote_tx_use` |
| Crash log | `crash_commit` |

It also runs the existing RX+TX checks on each image: the real `tx()`, the TX guard symbols, no `stub_entry_request`, and the KISS TNC. And it refuses any symbol of a removed service: `m17l_scope_`, `ws_`, `webctl_`, `rigctld_`, `snmp_`, `tftp_`, `mdns_`, and for lean also `ppp_`, `tcp_`, `http_`, `hostlink_ppp` and `ipGateway`.

## 4. Kept on purpose, although they cost memory

| Feature | Why kept |
|---|---|
| DebugLink (`CONFIG_DEBUGLINK`) | connectivity (mandatory), the HIL test path, and the only serial path to `health.*` and `lq.*` |
| CPS | codeplug programming (mandatory) |
| Crash log, crash screen, crash report | safety (brief §4.7) |
| M17 1600 benchmark code (about 2.4 KB flash, 120 B RAM) | the C1 timing gate for Codec 2 1600 on hardware. There is no switch, so B17 is UNAVAILABLE |
| `DEBUG_MEM`, `GPS_SKY`, `CPS_FAST`, `FONT_BIG`, `DIAG` | measured as experiments B20d-B20h. Not removed: each is a diagnostic or user feature outside the brief's removal list |
