<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.0: baseline audit

Baseline: branch `claude/eloquent-meitner-ukhjdw` at `affdf56` (Phase 10 head). RadioFoundry tree
`firmware/_work/pr` at `56417e3e` with overlays 0001-0302 applied. Measured on 2026-12-14 in the cloud container.
No hardware was touched.

## Firmware images

`firmware/scripts/build_profiles.sh m17link-daily m17link-integration m17link-experimental m17link-c1a
m17link-c1a-ramfft m17link-msg-long daily-rx-only`. Every profile built with zero warnings and passed its image
checks (TX guard linked, no RAM-stub entry, Codec 2 1600 linked, KISS linked, no simulator code; RX-only: the
`tx()` stub).

| Profile | Flash | RAM (static) | sha256 (first 8) |
|---|---|---|---|
| m17link-daily | 678,636 B (75.31%) | 183,536 B (86.80%) | 9dad63f7 |
| m17link-integration | 722,348 B (80.16%) | 184,032 B (87.03%) | 83a7c845 |
| m17link-experimental | 721,872 B (80.11%) | 184,040 B (87.03%) | c532b0dc |
| m17link-c1a | see build log, CPU accounting on | | c122e49b |
| m17link-c1a-ramfft | 682,088 B (75.69%) | 185,192 B (87.58%) | 69c17815 |
| m17link-msg-long | 678,996 B (75.35%) | 186,456 B (88.18%) | dd2cf121 |
| daily-rx-only | 586,992 B (65.14%) | 173,000 B (81.81%) | d58a7ef6 |

## Stack headroom (static, `make stack-check`, deepest path plus port overhead)

| Task | Stack | daily | integration | experimental | c1a | c1a-ramfft | msg-long | rx-only |
|---|---|---|---|---|---|---|---|---|
| ui | 2064 | 392 | 392 | 392 | 392 | 392 | 332 (Phase 9) | 392 |
| audio | 6144 | 1620 | 1620 | 1620 | 1620 | 1620 | 1620 | - |
| host | 3008 | 948 | 948 | 948 | 948 | 948 | 948 | 948 |
| radio | 3104 | 680 | 680 | 680 | 680 | 680 | 680 | - |
| dmr | 2048 | 708 | 708 | 708 | 708 | 708 | 708 | - |
| input | 1024 | 396 | 396 | 396 | 396 | 396 | 396 | - |
| start | 2560 | 640 | 640 | 640 | 640 | 640 | 640 | - |
| idle | 576 | 120 | 120 | 120 | 120 | 120 | 120 | 120 |

"-": the same as daily within the rows the check prints for that profile (the full logs are in the reproduction
commands below). Every profile reports "every task fits, the least free: prvIdleTask 120 bytes". The UI task has
392 B free in integration: the Phase 11 target is at least 384 B, so new UI code has 8 B of deepening budget on the
UI task's deepest path. New screens must not sit on that path, or must use less stack than it.

## Hebrew coverage

Measured with the keys each source compiles in the integration build (`build/.../*.tr`, the `--used` lists the
language tables are generated from).

| Measure | Value |
|---|---|
| Keys used by m17link-integration | 1358 |
| Of those, untranslatable (`TRX`, not in any catalog: APRS paths, labels such as "RX", "TX", "ID") | 53 |
| Applicable keys (in he.po and used) | 1305 |
| Translated in he.po | 285 (21.8%) |
| he.po as a whole (all builds) | 308 of 1534 (20%) |
| Other catalogs (es, fr, it, zh) as a whole | 1194 of 1534 (77%) |

Untranslated keys by area (top): M17L 72, SET 70, DUAL 53, CHAN 52, M17A 52, QUICK 47, ZONE 44, APRS 39, WHY 39,
ROAM 33, DENY 31, HOME 28, ABOUT 27, MSG 26, GPS 24, CRASH 23, M17 21, SIG 21, CALL 18, CONTACT 15.

## Screens

| Measure | Value |
|---|---|
| Screens reached by the menu audit (`m17lMenuAudit 6`, DM32 daily feature set, home D, from Home with OK and Down only) | 77 |
| Distinct screen names among them | 45 |
| Navigation checks (`m17lMenuAudit --check`: Back, no dead-end Tools rows, Hub 8) | passed (76 screens) |
| M17 Apps screens (`m17a-*`) | 18: all, health, input, linkq, linkq-station, linktest, linktest-ask, msgs, notices, quick, quick-act, read, scope, sent, settings, stations, to, write |

## Tests

| Suite | Result |
|---|---|
| `make -C firmware/_work/pr/tests/host -j8` (RadioFoundry host suite with overlays) | exit 0, 0 warnings, 3 min 27 s |
| `ctest --test-dir build` | 11 of 11 passed |
| pytest (integration, sdk, tools, gateway) | passed in Phase 10 CI at b848b35; rerun in REGRESSION_REPORT.md |

## Baseline screenshots

71 screens from the Phase 9 review set, drawn by uiSim from this tree: docs/development/ui-previews/phase11/baseline/
(`review/*.png`, `review/manifest.json` with the build switches and key sequence of each).

## Checklist

| Area | Existing | Missing | Partial | Hardware-blocked | Offline-completable |
|---|---|---|---|---|---|
| Boot splash | M17LINK screen with logo, title, owner lines, footer | the approved minimal design | | the look on the real panel | yes (Phase 11.1) |
| Hebrew UI | Hebrew font, bidi, 285 used strings, Hebrew menus | 1020 used strings | menus and M17 screens | readability on the panel | yes |
| RTL and bidi | UAX #9 port, differential tests | the 20 Phase 11 sentences in the tests | | | yes |
| Keypad editor | layouts A and B, bytes counter, cursor | language indicator, word delete, draft keep, discard confirm | | key feel | partly |
| Home | designs A-D, D in integration | design E | | | yes |
| Messages | M17 and DMR inboxes, all-messages view, read, sent | conversations by callsign | | | yes |
| Delivery status | queued, sending, sent, delivered (ACK only), not sent | delivery unknown, details screen | | real receipts on air | yes |
| Drafts | none | RAM draft | | | yes |
| Quick replies | list, edit, reorder, delete, defaults, QR_GET/QR_SET | restore with preview | edit | | yes |
| Notifications | list, incoming, delivered, failed, host, battery | duplicate suppression check | | | yes |
| Link quality | per-station counters, SCALED note | min/avg/latest RSSI units in one screen | | real RSSI | partly |
| DATA ONLY | host TX state lines | a radio-side status screen | | | yes |
| Standalone voice messages | 1600 voice+data path | record/store/send | | microphone, audio task, RF | design only |
| Settings persistence | RAM-only M17 settings (`M17L_APPS_NO_PERSIST` in sim) | storage | | flash layout on the radio | prototype only |

## Reproduce

```
firmware/scripts/build_profiles.sh m17link-daily m17link-integration m17link-experimental m17link-c1a \
    m17link-c1a-ramfft m17link-msg-long daily-rx-only
cd firmware/_work/pr
for p in m17link-daily m17link-integration; do
  make -s BOARD=dm32 BUILD=build/m17link-$p CSKY_GCC_DIR=$PWD/../toolchain/opt/csky-elf/bin/ \
      $(../../scripts/build_profiles.sh --vars $p) stack-check
done
make -C tests/host m17lMenuAudit M17L_HOME=4 && tests/host/m17lMenuAudit 6 && tests/host/m17lMenuAudit --check
make -C tests/host -j8
```
