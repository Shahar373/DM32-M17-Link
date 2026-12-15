# Phase 16G: end-to-end scenarios

`tests/system/test_phase16_e2e.py`, 37 tests for the 35 scenarios (s30 has three). Run:
`python -m pytest -q tests/system`. Also in CI (`apps` and `apps-arm64` jobs).

**What is real and what is simulated.** These components are the real code: the SDR decoder and `ReceiverRun` on
synthetic IQ from the real M17 encoder, the session log, the Home Station store, adapters and REST API, the Station
Map engine, store and server, the gateway core and its state machine, and the SDK location codec. These are
simulated or mocked: the radio (the gateway's simulated world), the SDR hardware (synthetic IQ), Telegram
(`MockBotApi`, `MockTelegramApi`) and the Internet (absent). No scenario bypasses a component with a mock of that
component. **Result type: SIMULATION / SYNTHETIC.** None of this is a hardware result.

Last run: 37 passed, x86-64 dev container, Python 3.13 (CI: 3.11, 3.12, arm64).

| # | Scenario | Test | Components exercised | What is asserted | Result |
|---|---|---|---|---|---|
| 1 | Synthetic message through the SDR decoder | `test_s01_…` | encoder → IQ → decoder → session log | both SMS and VD text decoded, right sender | PASS |
| 2 | Into the Home Station | `test_s02_…` | + Home Station SDR adapter, store | stored once, label SYNTHETIC, validation kept | PASS |
| 3 | Shown in the dashboard | `test_s03_…` | + Home Station REST API with a viewer token | message visible via `/api/v1/messages` | PASS |
| 4 | To mock Telegram | `test_s04_…` | SDR Telegram bridge (mock) → Home Station forwarding state | sent once to the mock; state "forwarded" | PASS |
| 5 | Location to the map | `test_s05_…` | decoder `LOCATION` → `m17link.location.v1` → Station Map engine | position stored at the right coordinates | PASS |
| 6 | Duplicate via two receivers | `test_s06_…` | two receivers → Home Station + map | map: one position, the second copy flagged `duplicate`; Home Station: both copies kept, one marked `duplicate_of` | PASS |
| 7 | Identity across channel changes | `test_s07_…` | map dedupe | one station marker across channels | PASS |
| 8 | Identity across receiver changes | `test_s08_…` | Home Station | one station across receivers | PASS |
| 9 | Station restart | `test_s09_…` | Home Station close / reopen | data kept, nothing read twice | PASS |
| 10 | Receiver restart (crash) | `test_s10_…` | `SessionLog.abandon()` (IR-6), Home Station | interrupted session reported; message not re-sent | PASS |
| 11 | Gateway restart | `test_s11_…` | gateway core restart | radio message kept and not auto-authorized; in-flight Telegram → UNCERTAIN | PASS |
| 12 | Map restart | `test_s12_…` | Station Map store reopen | stations and dedupe survive | PASS |
| 13 | Database restart | `test_s13_…` | Home Station SQLite | integrity check ok after reopen | PASS |
| 14 | Interrupted external delivery | `test_s14_…` | gateway Telegram, lost reply | UNCERTAIN, not re-sent automatically | PASS |
| 15 | Temporary database unavailability | `test_s15_…` | Home Station vs an exclusive lock held elsewhere | ingest fails cleanly; after release, each message once | PASS |
| 16 | Missing GPS fix | `test_s16_…` | decoder META GNSS without fix; map | no position invented; text still delivered; map `no_fix` | PASS |
| 17 | Delayed location | `test_s17_…` | map + Home Station | an hours-old report is never "current"/"fresh" | PASS |
| 18 | Out-of-order events | `test_s18_…` | map | an older report never replaces a newer position | PASS |
| 19 | Invalid or malformed input | `test_s19_…` | map validation, SDK codec, Home Station log reader | rejected; torn and garbage log lines skipped | PASS |
| 20 | Unknown protocol versions | `test_s20_…` | map, SDR | unknown `schema_version` rejected; format B refused by default | PASS |
| 21 | Stale location | `test_s21_…` | map status | status `old` after the stale threshold | PASS |
| 22 | Consent disabled | `test_s22_…` | map withdraw; Home Station integration off | position hidden (`sharing_disabled`); location API 404 | PASS |
| 23 | No Internet | `test_s23_…` | gateway Telegram outage | message waits (QUEUED), sent once after recovery | PASS |
| 24 | Missing offline tiles | `test_s24_…` | Station Map server | 404 with `X-Tile: missing`; placeholder served; app loads | PASS |
| 25 | Duplicate timestamps | `test_s25_…` | Home Station store, gateway cursor | all stored; paging by `(created_at, id)` loses and repeats nothing | PASS |
| 26 | Shutdown during active processing | `test_s26_…` | `ReceiverRun.close()` with a waiting Telegram send | reported as not forwarded; never "sent" | PASS |
| 27 | Backup and restore | `test_s27_…` | Home Station backup/restore | messages and positions back; old DB kept | PASS |
| 28 | Upgrade and rollback | `test_s28_…` | Home Station v1→v2; both DBs | data kept on upgrade; newer schema refused | PASS |
| 29 | Pagination | `test_s29_…` | Home Station list API | 130 messages paged without loss or repeat | PASS |
| 30 | Hebrew UI rendering | `test_s30_…` (3) | i18n of Home Station and Station Map (node); Hebrew text end to end | no missing Hebrew key; Hebrew text byte-exact | PASS |
| 31 | Windows paths | `test_s31_…` | devlock keys, launcher `.bat`, paths with spaces | `COM3` keys, no path separators in lock names | PASS (Linux host; Windows NOT VERIFIED) |
| 32 | Resource exhaustion | `test_s32_…` | gateway queue limit, Home Station disk full, map body limit | `QueueFull`; backups refused at disk full; oversized body refused | PASS |
| 33 | Disabled optional components | `test_s33_…` | location decoding off; no Telegram; no map | messages still flow, forwarding "not configured" | PASS |
| 34 | Pure noise | `test_s34_…` | decoder on noise | 0 messages, 0 positions | PASS |
| 35 | Long-running mixed activity | `test_s35_…` (short) + [60-minute run](ENDURANCE.md) | two receivers, messages + positions + noise | every text once, three stations on the map, DB integrity ok | PASS |

## Old features still working

The full suites of every session ran on the merged tree (gateway 99, Home Station 143, Station Map 144, SDK +
integration + tools 562, SDR in CI), plus ctest and the conformance vectors in CI.
