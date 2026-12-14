<!-- SPDX-License-Identifier: MIT -->
# Network compatibility of the lean profiles (Phase 15A)

Two lean profiles replace optional on-radio IP services:

- `m17link-lean` (Profile A) has no on-radio IP. PPP, TCP, the HTTP server and all network services are gone, and so is the DMR IP gateway.
- `m17link-lean-net` (Profile B) keeps PPP, TCP and the read-only HTTP server: `GET /status` and `GET /api/view`. It drops the web control UI (`/ws`, `NET_WEBCTL`), rigctld, SNMP, TFTP, mDNS and the DMR control station. TCP connections go from 3 to 2.

`m17link-integration` (the base of both) is unchanged.

## 1. What the host side uses

This audit covers the host code in this repository at 5be7a85: `host/sdk`, `studio`, `gateway`, `sdr`, `tools` and `tests`.

| Radio service | Used by host code? | Where |
|---|---|---|
| `GET /status` (HTTP over PPP) | yes, read only | `host/sdk/python/m17link/webstatus.py:60`; Studio Net panel `studio/m17link_studio/panels.py:273` |
| `GET /api/view?section=...` | yes, read only | `host/sdk/python/m17link/health.py:207` (`fetch_view`); `webstatus.py:62`; Studio Radio health and Link test panels (`apps_panels.py`); gateway `[radio] view_url` (`gateway/m17link_gateway/config.py:39`) |
| `/ws` web control | no | none |
| rigctld (TCP 4532) | no | none |
| SNMP, TFTP, mDNS | no | none |
| DMR IP gateway routing | no M17Link host code | none |
| KISS TNC (serial) | yes | SDK `kiss`, Studio, gateway, Telegram SDR bridge |
| DebugLink (serial) | yes, as a tool | `tools/diagnostics`, RadioFoundry `rfoundry_debug.py` |
| CPS (serial) | yes, as a tool | codeplug programming |

Every HTTP consumer is optional. When the radio does not answer, it shows "unavailable" and carries on (`health.fetch_view` returns `None`; the gateway shows "Not configured" without `view_url`).

The single CH340 UART runs one protocol at a time, chosen by the first byte: 0xC0 KISS, 0x7E PPP, 0xA5 DebugLink, a letter for CPS ([HOSTLINK_MODES.md](../architecture/HOSTLINK_MODES.md)). So **KISS and PPP never run at the same time on the integration image either**. A host that needs HTTP status already gives up KISS while it uses PPP.

## 2. Compatibility table

Legend: **OK** works unchanged. **DEGRADED** works, and the named optional part shows "unavailable". **SERIAL** the same data is available over a serial protocol. **MISSING** no path today (see section 3).

| Consumer / capability | integration | lean (A) | lean-net (B) | Notes |
|---|---|---|---|---|
| M17Link Studio: KISS, messaging, voice data | OK | OK | OK | KISS only |
| Studio: Radio health panel (`/api/view`) | OK | DEGRADED | OK | lean: "unavailable"; the same `m17link` view is on DebugLink |
| Studio: Link test panel | OK | OK (KISS) / DEGRADED (HTTP view) | OK | link test runs over KISS; only the radio's own view needs HTTP |
| Studio: Net panel (`/status`) | OK | DEGRADED | OK | lean has no IP |
| KISS SDK (`host/sdk`) | OK | OK | OK | no IP use |
| `webstatus.py` sections `snmp`, `net_svc` | OK | DEGRADED | DEGRADED (`snmp` absent) | other sections OK on lean-net |
| Telegram SDR bridge | OK | OK | OK | no radio IP use |
| Pi home station | OK | OK (KISS) | OK | uses KISS; the "USB CDC" network in its doc is not used by code |
| Gateway: KISS link | OK | OK | OK | |
| Gateway: `linkq` from `view_url` | OK | DEGRADED | OK | optional; empty by default |
| DebugLink (`view`, `support`, `version`) | OK | OK | OK | DEBUGLINK is kept in every profile |
| CPS codeplug programming | OK | OK | OK | serial |
| Radio health (`health.*`) | DebugLink + HTTP | DebugLink | DebugLink + HTTP | not on KISS (section 3) |
| Link quality (`lq.*`) | DebugLink + HTTP | DebugLink | DebugLink + HTTP | not on KISS (section 3) |
| Firmware identity | KISS GET_INFO, DebugLink, HTTP | KISS GET_INFO, DebugLink | all | serial path exists |
| Quick-reply sync | KISS `QR_GET`/`QR_SET` | same | same | KISS only already |
| Future GPS position to host | DebugLink `position`, HTTP | DebugLink | DebugLink + HTTP | no KISS opcode yet |
| Web control UI (`/ws`, browser) | OK | MISSING | MISSING | not used by M17Link host code |
| rigctld, SNMP, TFTP ID database, mDNS | OK | MISSING | MISSING | not used by M17Link host code; DMR ID database loads by CPS instead |
| DMR IP gateway (DMR data to IP) | OK | MISSING | OK | lean-net keeps `DMR_IP_GATEWAY` |

## 3. Missing serial API (for an integration request)

Profile A loses only HTTP views, and the DebugLink serves the same data. But host code has no DebugLink framer that can interleave with KISS. So a host that keeps KISS open cannot read health or link quality without switching protocol. Requested additions, in order of value:

1. **KISS GET_HEALTH** (one opcode, read only): the `health.*` keys that `c1a_report.py` and `health.py` read (stack free per task, heap minimum free, audio underruns and overruns, ring drops, watchdog gap, deadline misses).
2. **KISS GET_LQ**: the `lq.*` link-quality keys (RSSI, BER, sync and frame counters).
3. **KISS GET_POSITION** for the future GPS work, or an extension of GET_INFO.
4. Alternatively, a host-side **DebugLink framer** in `host/sdk`. HOSTLINK_MODES.md says DebugLink frames (0xA5) may interleave with KISS, so no firmware change is needed. This needs HIL confirmation.

Each opcode has to come from `tools/rfoundry_debug.py` or the KISS SDK constants by name, never as a number (AGENTS.md).

## 4. Documentation contradictions found

- `webstatus.py` mentions a "USB network". The DM32 has no USB device, so the link is PPP on the CH340 UART.
- The Pi home station doc says "USB CDC". That is not used by its code.
- Studio's default URL is `http://192.168.17.1` (`apps_panels.py:30,176`, `panels.py:276`), while the gateway config and the docs say `http://12.0.0.1`. One of them is wrong for PPP. This goes to Studio's owner.

## 5. Verification

- Symbols: `build_profiles.sh` checks that lean links no `ppp_`, `tcp_`, `http_`, `hostlink_ppp` or `ipGateway` symbol, that lean-net links `ppp_input`, `http_poll` and `tcp_poll`, and that both lack `ws_`, `webctl_`, `rigctld_`, `snmp_`, `tftp_` and `mdns_`.
- Menus: `tools/memory/menu_audit.sh` (see [REGRESSION_REPORT.md](REGRESSION_REPORT.md)).
- HTTP behavior of lean-net: NOT TESTED on hardware. The host test `tests/host` HTTP cases build with the integration set only.
