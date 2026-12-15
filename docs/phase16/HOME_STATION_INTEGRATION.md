# Phase 16E: Home Station integration

Status: the nine integration requests (IR-1 … IR-9) from Session 3 are **implemented and tested in software**.
Nothing here was run on a Raspberry Pi, a radio, an SDR or real Telegram. The Home Station stays
**receive-only by default**; it can never send, cancel or authorize a radio message. Its gateway token must be a
viewer token. Operator and admin tokens are refused (`tests/home_station/test_hs_gateway.py`).

The request list and each change's owner are in [INTEGRATION_REQUESTS.md](../home-station/INTEGRATION_REQUESTS.md).

## 1. What changed, by request

| IR | Component | Change | Tests |
|---|---|---|---|
| IR-1 | Gateway | New `UNCERTAIN` state. A Telegram send that was in flight at a crash, or whose reply was lost (`maybe_sent`), is never re-sent automatically. The operator re-sends, confirms (`POST /api/v1/messages/{id}/confirm-sent`) or dismisses it. The dashboard has a card for these. No exactly-once claim. | `tests/gateway/test_phase16_ir.py`, scenario s14 |
| IR-2 | Gateway | API tokens expire: schema v3 `expires_at`, `[api] token_ttl_days` (90), `token_max_ttl_days` (365), `token create --ttl-days`. Revocation and expiry are re-read on every request and every WebSocket ping (25 s). | same |
| IR-3 | Gateway | `[api] allowed_hosts`: other Host headers get 421 `bad_host`, foreign Origins 403 `bad_origin`, and a WebSocket closes 4403. Wildcards are refused in the configuration. | same |
| IR-4 | Gateway / Home Station | Stable pagination over `(created_at, id)`: `next_cursor` and `?cursor=`. The Home Station adapter uses it. | same, scenario s25 |
| IR-5 | SDR | `m17link_sdr run --status-file`: the worker writes its status for the Home Station. | `tests/sdr/test_location.py` |
| IR-6 | SDR | `SessionLog.abandon()`: a crashed worker's session is visible as interrupted and its waiting messages are not re-sent. | same, scenario s10 |
| IR-7 | SDR | `make_source(..., repeat=True)`: a long synthetic soak is one session. | same |
| IR-8 | SDR / Home Station | `LOCATION` session events carry `m17link.location.v1`. Home Station schema v2 stores positions (`locations`), shows them in the Station Directory with freshness rules and links to the Station Map. Positions are exported only after an explicit confirmation. Off by default (`[integrations] station_map = false`). | `tests/home_station/test_hs_locations.py`, s05, s17, s22, s27 |
| IR-9 | SDK | One device lock, `m17link/devlock.py`, used by the Home Station worker, `m17link_sdr run` (live sources only, `DEVICE_BUSY` exit 3) and the gateway's serial transport. A Windows fallback (`msvcrt`) is included. | `tests/sdk/test_devlock.py`, s31 |

Phase 16D added: the gateway records when each contact position was received (schema v4 `contacts.loc_at`) and
offers it as `location_v1`. The Home Station's gateway adapter stores it as a `locations` record (source
`gateway`) with no fix time, so it is never shown as a fresh GPS fix
(`tests/home_station/test_hs_gateway.py::test_gateway_contact_position_reaches_the_station_once`).

## 2. Lifecycle checks

| Check | Result | Evidence |
|---|---|---|
| Start, stop, restart with data kept, nothing read twice | PASS (software) | s09 |
| Receiver crash, then restart: interrupted session reported, message not re-sent | PASS | s10 |
| Database locked by another process, then released: nothing lost or doubled | PASS | s15 |
| Disk full: writes pause, backups refused, nothing half-written | PASS | s32 |
| Backup and restore including positions; the previous database is kept | PASS | s27 |
| Schema v1 → v2 upgrade; a newer database is refused (rollback protection) | PASS | s28 |
| Gateway outage: reported, not fatal | PASS | `test_gateway_down_is_reported_not_fatal` |
| Run on a Raspberry Pi under systemd, with real SDR, for 24 h | **NOT VERIFIED** | `tools/phase16/pi_endurance_24h.sh` is ready |

## 3. Compatibility

- The Home Station database migrates v1 → v2 by itself at start-up. Older software refuses a v2 database and
  says why.
- The gateway migrates v2 → v3 → v4 by itself. Tokens made before v3 have no expiry until they are replaced;
  `token list` says "no expiry".
- An older gateway without `next_cursor` is still read with `before`.
- An older gateway without `location_v1` in its contacts simply gives no positions.

## 4. Open items

- Pi 4/5 measurements and the 24-hour run (see [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md)).
- Whether a real SDRconnect session holds its device lock correctly across a Windows sleep/resume is
  NOT VERIFIED.
