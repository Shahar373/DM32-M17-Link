<!-- SPDX-License-Identifier: MIT -->
# Integration requests (Phase 15A)

These are changes this session found useful but did not make, because another session or RadioFoundry upstream owns the code. Each entry has its evidence and expected effect. Sizes are MEASURED unless marked ESTIMATED.

## Shared files this session changed

They are isolated in dedicated commits (`firmware: lean profiles and overlays 0500-0501` and `firmware: overlay 0502 guards dmrDataSetClearedBitsRepair with DMR_DATA_CORE`) so integration can review them on their own:

| File | Change | Effect on existing profiles |
|---|---|---|
| `firmware/scripts/build_profiles.sh` | adds `LEAN_OFF`, `LEAN_SED`, the profiles `m17link-lean` and `m17link-lean-net`, and a lean check block (forbidden and mandatory symbols). The new profiles are **not** in the default list | none: default list, daily, experimental and integration variables unchanged; the check block runs only for `m17link-lean*` |
| `firmware/overlays/0500-m17link-lean-guard-includes.patch` | include guard fix in `core/debuglink/debuglink_dmr_data.c` | none: B00 is bit-identical (SHA 84ef3207… before and after) |
| `firmware/overlays/0501-m17link-lean-no-roaming-tool.patch` | hides Tools > Roaming when `CONFIG_DMR_ROAMING=n`, extending overlay 0202's `tool_shown()` | none: B00 bit-identical |
| `firmware/overlays/0502-m17link-lean-data-core-guard.patch` | guards the `dmrDataSetClearedBitsRepair()` call in `core/radio/radio_sm.c` with `CONFIG_DMR_DATA_CORE`, the condition `dmrData.c` is built under (U7) | none: B00, B18 and B19 are bit-identical before and after |
| `firmware/profiles.md` | a short "Lean profiles" section | docs only |

The overlay stamp (`.m17link-overlays`, the sha256 of all patches) changes, so each existing work tree re-applies the overlays once (`git checkout -- . && git clean -fdx` in `firmware/_work/pr`, as for any new overlay).

## Session 1 (UI)

| ID | Request | Why | Effect |
|---|---|---|---|
| S1-1 | Hide the dimmed Settings rows "Talker alias", "Privacy" and "DMR position" when their feature is compiled out, or move them to the end of their group | they only say "not in this build" in lean. This session did not hide them: the Settings list is numbered and hiding rows renumbers it, which is Session 1's design | 3 fewer dead rows in lean and lean-net |
| S1-2 | Review the lean menu audit (`tools/memory/menu_audit.sh`) after each UI change | integration 79 screens, lean 73, lean-net 74; all navigation checks pass | keeps lean menus free of dead ends |
| S1-3 | Reorder `m17l_msg_t` fields: `local, at_ms, tok, peer, wire_id, state, via, flags, code, text` | 112 → 108 B on ck803s (MEASURED sizeof); 20 records | −80 B RAM; RAM-only image format unchanged, but the messenger tests must pass |
| S1-4 | Studio's default radio URL `http://192.168.17.1` disagrees with the gateway's `http://12.0.0.1` | NETWORK_COMPATIBILITY.md §4 | correct default for PPP |

## Session 2 (host link, KISS, Studio, gateway)

| ID | Request | Why | Effect |
|---|---|---|---|
| S2-1 | `QR_GET`: write the answer straight into the KISS TX frame (`m17l_rf_quick_get(uint8_t *dst, size_t cap)`) and drop `qsync_out` | the copy already happens outside the critical section from a consistent snapshot ([STRUCTURAL_OPTIMIZATIONS.md](STRUCTURAL_OPTIMIZATIONS.md) §9.5) | −220 B RAM |
| S2-2 | KISS `GET_HEALTH` and `GET_LQ` (read only), or a DebugLink framer in `host/sdk` that interleaves with KISS | the lean profile (no HTTP) has health and link quality on DebugLink only | Studio, Pi and gateway keep radio health on lean |
| S2-3 | `webstatus.py`: treat missing sections (`snmp`, `net_svc`) as "not in this build", not as an error | lean-net has no SNMP | clean output on lean-net |
| S2-4 | Fix the "USB network" (webstatus) and "USB CDC" (Pi doc) wording: the DM32 link is PPP on the CH340 UART | doc contradiction | |

## Session 3 (SDR, Telegram, gateway)

| ID | Request | Why | Effect |
|---|---|---|---|
| S3-1 | None required. The Telegram SDR bridge and the SDR receiver use no radio IP service | audit of `sdr/` and the Telegram code | |
| S3-2 | If the gateway's `[radio] view_url` is set, document that it needs `m17link-lean-net` or integration | lean has no HTTP | |

## RadioFoundry upstream

| ID | Request | Why | Effect |
|---|---|---|---|
| U1 | Guard the SMS paths of `core/dmr/dmrDataService.c` (`smsL4`, inbox, `sms_inbox_delete`) with `CONFIG_DMR_SMS` | with SMS off, about 1.3 KB of SMS state is still referenced through the shared service | ESTIMATED −1.3 KB RAM in lean |
| U2 | Size `txBursts` (`DMR_DATA_MAX_BURSTS` 64) and the 612 B packet buffers by the enabled services | with only emergency and crash report, the largest PDU is the crash report's UDP datagram | ESTIMATED 1-2 KB RAM; needs a protocol review |
| U3 | `ui_svc_stub.c` `settings[]` as `int16_t` with a range check | 344 B mutable `.data` | −172 B RAM, −172 B flash |
| U4 | A switch for the M17 1600 benchmark code (`m17_bench.o`, `debuglink_m17_bench.o`) | about 2.4 KB flash and 120 B RAM, needed only for the C1 timing gate | allows B17 to be measured |
| U5 | Settings-store keys (RFKV) for M17Link settings, quick replies and the messenger store | [EXTERNAL_FLASH.md](EXTERNAL_FLASH.md) §6: no free data-flash range is documented | persistence without a second store mechanism |
| U6 | None for gzip: `NET_HTTP_GZIP=n` grows the image by about 19 KB (B14a) because the HTTP server's static files (`core/net/http_assets`, and with web control `webctl_assets`) are then stored uncompressed (`Makefile:477-489`). Gzip is a saving, and both lean-net and integration keep it | recorded so nobody switches it off to save memory | |
| U7 | Guard the `dmrDataSetClearedBitsRepair()` call in `core/radio/radio_sm.c` (in `radio_sm_init`, after `dmr_call_init`) with `CONFIG_DMR_DATA_CORE`. It is called under `CONFIG_DMR`, but `dmrData.c` is compiled only with the data core (`Makefile:235-236`), so any build with DMR on and every data-core service off fails to link (matrix row B20a). Overlay 0502 carries the fix until upstream takes it | a build-condition mismatch, not a size change | lets B20a link; no other image changes |
