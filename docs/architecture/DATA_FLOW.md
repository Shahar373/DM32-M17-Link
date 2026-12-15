# Data flow

Each path, the format at each hop, and the test that exercises it in software. The scenario numbers refer to
`tests/system/test_phase16_e2e.py` ([END_TO_END_TESTS.md](../phase16/END_TO_END_TESTS.md)).

## 1. Text message: radio → SDR → Home Station → Telegram

| Hop | Format | Dedupe / identity | Test |
|---|---|---|---|
| Radio → air | M17 packet (SMS 0x05) or VD text (0x00), CRC-16 | VD message id per sender | core conformance |
| Air → SDR decoder | IQ → symbols → frames; validated only after CRC | candidate vs validated counters | s01, s34 |
| Decoder → session log | `events.jsonl`, `MESSAGE_DECODED` (label, validation) | session id + msg id | s01, s02 |
| Session log → Home Station | adapter `sdr_session.py`, `messages` table | UNIQUE `(source, ext_id)`; duplicates across receivers linked by `duplicate_of` | s02, s06, s08, s09 |
| SDR → Telegram (optional) | private chat, allow-listed callsigns only, mock in tests | per message; never re-sent after a crash | s04, s10, s26 |
| Home Station → browser | REST `/api/v1/messages` (cursor), WebSocket updates | `(received_at, id)` cursor | s03, s29 |

## 2. Text message: radio ↔ gateway ↔ Telegram / web

| Hop | Format | Test |
|---|---|---|
| Radio ↔ gateway | KISS over serial; gateway states QUEUED → WAITING_FOR_AUTHORIZATION → SUBMITTED → TRANSMITTING → SENT → AWAITING_ACK → DELIVERED | `tests/gateway` |
| Gateway → Telegram | Bot API; states QUEUED, TRANSMITTING, SENT, FAILED, **UNCERTAIN** | s14, s23 |
| Gateway restart | in-flight Telegram → UNCERTAIN; radio messages never auto-authorized | s11 |
| Gateway → Home Station | REST, viewer token, `next_cursor` | `tests/home_station/test_hs_gateway.py`, s25 |

## 3. Position: radio → map

| Hop | Format | Rule | Test |
|---|---|---|---|
| Radio GPS → VD location | v1: 11 bytes `>iihB` (no fix time); v2 / format B: 16 bytes behind `M17L_VD_LOC_V2` (off) | sent only with sharing ON (off after reboot); only GPS or host source | firmware unit tests |
| META GNSS (M17 LSF meta) | validity bits | no fix → no position | s16 |
| SDR decoder → `LOCATION` event | `m17link.location.v1` with `received_time_utc`, `fix_time_utc` (null in v1), `consent_state`, `event_id = vd:CALL:id:window30s` | format B refused unless enabled | s05, s20 |
| → Station Map engine | outcomes: position, duplicate, late, no_fix, withdrawn, rejected, untrusted_source | dedupe across receivers and channels; never newer → older | s05–s07, s12, s17, s18, s21, s22 |
| → Home Station | `locations` table, station `loc_*` | moves only forward in time; fresh only with a valid GPS fix ≤ `location_fresh_s` | s17, s27 |
| Gateway contacts → Home Station | `location_v1` (receive time, no fix time) | a later battery report does not refresh it | `test_gateway_contact_position_reaches_the_station_once` |
| Export | JSON/CSV | positions only after an explicit confirmation | Home Station tests |

## 4. Status and health

SDR worker → `--status-file` JSON → Home Station receiver card; Home Station disk guard → read-only mode at "full";
gateway `/api/v1/status` → Home Station Telegram card.
