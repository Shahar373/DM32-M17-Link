<!-- SPDX-License-Identifier: MIT -->
# Regression report (Phase 15A)

Everything below was run in this session on the build host (Ubuntu 24.04, x86_64, gcc host compiler,
csky-elf-gcc 14.2.0 for the target). No hardware was flashed, no serial port was opened, and nothing was
transmitted. Hardware checks that remain are listed in [HANDOFF.md](HANDOFF.md#hardware-validation-checklist).

## 1. Summary

| Suite | Command | Result |
|---|---|---|
| RadioFoundry host tests (UI, radio core, M17, M17Link, KISS, DMR, analog, GPS, Hebrew) | `make -C firmware/_work/pr/tests/host -j2 run` | **PASS**: exit 0, 105 "0 failures" summaries, no "N failures" line with N > 0, 0 compiler warnings |
| M17Link CTest (13 suites) | `cmake -B build && cmake --build build && ctest --test-dir build` | **PASS**: 13/13 |
| M17Link CTest under ASan + UBSan | `cmake -B build-asan -DM17LINK_SANITIZE=ON`, then build and ctest | **PASS**: 13/13 |
| Python SDK, KISS integration, report tool | `python3 -m pytest tests/sdk tests/integration/test_kiss.py tests/tools/test_c1a_report.py` | **PASS**: 321 passed, **4 skipped** (see 4) |
| Codec2 1600 golden vectors (normal and sanitized) | `research/codec2/fetch.sh && SANITIZE=1 research/codec2/build_host.sh` | **PASS**: test_c2x1600 and test_c2x1600_san, digest 0x98eb96fd |
| Memory tools | `python3 -m pytest -q tests/memory` | **PASS**: see 5 |
| Lean symbol checks (built images) | `firmware/scripts/build_profiles.sh m17link-lean m17link-lean-net` | **PASS**: see 3 |
| Menu audit (host UI with each profile's switches) | `tools/memory/menu_audit.sh` | **PASS**: see 6 |
| Firmware builds | `tools/memory/build_matrix.sh` | 44 rows, all link with 0 warnings after overlay 0502 (B20a failed before it, see [KNOWN_ISSUES.md](KNOWN_ISSUES.md)) |

The host tests compile the UI and radio core with the host simulation config. They do not compile with the
lean switches, so a lean image gets its proof from three things: its link (every referenced symbol
resolves), the symbol checks in 3, and the menu audit in 6.

## 2. What the host tests cover, by mandatory feature

| Mandatory feature | Evidence in the host run |
|---|---|
| M17 voice 3200 / 1600 | radioCoreTest variants (7,130-7,571 checks each), c2fxSeamTest, test_c2x1600 golden |
| M17 packet, SMS, Messenger, receipts, quick replies | m17Message*Kiss tests, m17BenchMessageTest (25 checks), m17l_apps_unit, m17l_apps_long_unit |
| Contacts, VFO, channels | uiFlowTest crawls, m17lStationTest, uiSimM17L |
| Hebrew input and RTL | m17lInputTestB/D/E/NoUx, m17h_text_unit, m17h_input_unit, the 3 bidi-dependent pytest skips (see 4) |
| Link quality, GPS readiness | m17lStationTest, aprsRadioTest (767 checks), ui_gps paths in uiFlowTest |
| TX guard, inhibit, remote TX authorization, refusals | m17linkTxGuardTest, dmrCallTest test_tx_refused (9,302 checks), radioListenBandsTest `radio_am_tx_refused` (263 checks) |
| Analog FM / NFM / WFM, broadcast FM, airband AM RX, CTCSS / DCS / DTMF, scan, dual watch | radioCoreTest, radioListenBandsTest, uiFlowTest (radio_am.c, radio_bcast.c, tones.c, ui_dual.c are in the test link), switchFollowTest, rx2LinkTest |
| Basic DMR Tier II | dmrCallTest (9,302 checks), dmrRxChainTest, dmrDataChainTest, dmrSoftBptcTest, dmrSoftCombTest |
| HostLink, KISS, DebugLink, CPS, firmware identity | kiss_unit, tnc_unit, tests/integration/test_kiss.py, selftest "golden line CRC eaf9" |
| Voice messages (prototype) | uiSimVmsg, m17l_vmsg_unit |

## 3. Lean image checks (from build_profiles.sh)

Both lean images are checked after linking. Each named symbol is looked up in the ELF:

- **Forbidden in both:** `m17l_scope_*`, `ws_*`, `webctl_*`, `rigctld_*`, `snmp_*`, `tftp_*`, `mdns_*`.
- **Also forbidden in lean:** `ppp_*`, `tcp_*`, `http_*`, `hostlink_ppp*`, `ipGateway*`.
- **Required in lean-net:** `ppp_input`, `http_poll`, `tcp_poll` (PPP, /status and /api/view stay).
- **Required in both** (mandatory features): `m17l_msgr_init`, `m17h_glyph`, `m17h_in_backspace`,
  `m17h_disp_has_rtl`, `position_nmea`, `radio_am_tx_refused`, `bcast_cfg`, `dtmf_poll`, `ctcss_by_addr`,
  `dmr_call_poll`, `m17link_remote_tx_use`, `crash_commit`.

Result: all checks passed for m17link-lean and m17link-lean-net, in the matrix run and in the final
reproducibility build ([HANDOFF.md](HANDOFF.md)).

## 4. Skipped tests (not hidden)

| Test | Reason |
|---|---|
| tests/sdk/test_bearer (1) | "CLI not built": it needs the host bearer CLI. It does not cover firmware memory. |
| tests/sdk/test_m17h_diff.py and two bidi tests (3) | `python-bidi` is not installed on the build host. The C RTL path is covered by m17h_text_unit and m17lInputTest*. |

## 5. Memory tool tests

tests/memory/test_memory_tools.py checks:
- the symbol and object classifier;
- that group sums plus padding equal the used RAM and flash for every analyzed build (accounting);
- the B00 SHA-256 against the physical image;
- that the lean images contain no removed group;
- target evaluation, interaction sums and budget policy (item L is never spent).

## 6. Menu audit

`tools/memory/menu_audit.sh` builds the host UI (m17lMenuAudit) with each profile's switches and walks every menu. The check pass
verifies three things: each expected screen is reached at the expected depth, Back goes exactly one level up,
and no Tools row opens only an information page. The walk also counts rows that say "not in this build". Result (exit 0 for all three):

| Profile | Screens walked | Check pass | "not in this build" rows |
|---|---|---|---|
| m17link-integration | 79 | 78 screens, navigation checks passed | 5 (voice prompts, 4 language rows) |
| m17link-lean | 73 | 72 screens, navigation checks passed | 8 (+ talker alias, privacy, DMR position) |
| m17link-lean-net | 74 | 73 screens, navigation checks passed | 8 (same as lean) |

Lean walks six fewer screens than integration (diff of the two walks): Band Scope (`m17a-scope`), the two
combined-inbox screens (`m17a-all`), Tools > Roaming (`roaming`, overlay 0501), the network data-services screen
(`data-services`) and one DMR settings group (`group`). Lean-net keeps `data-services`. Every other screen is
present with the same rows; some are reached with one fewer Down press because the M17 hub lost the inbox row above them. The three new "not in this build" rows are DMR settings
whose service is off. They are kept as rows (not hidden) so that a codeplug setting is never silently invisible;
[INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) asks Session 1 whether to hide them.

## 7. Default profiles unchanged

Overlays 0500, 0501 and 0502 only add guards that match their callers' build conditions. Rebuilding the
three reference rows after adding 0502 gave the same SHA-256 as before:

| Row | sha256 |
|---|---|
| B00 m17link-integration (measurement identity) | 84ef3207a97a6583670416d0e46b5ded121b8da3b2ae3c43fecc68cdb081798f (= the physical image) |
| B18 m17link-lean | a083d426b8833c09… (unchanged) |
| B19 m17link-lean-net | 6d19f6ef7879e058… (unchanged) |

The daily, integration and experimental profile definitions in build_profiles.sh were not edited.
