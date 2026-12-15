# Phase 16.2C: re-verification of IR-1 … IR-9

The nine integration requests from Session 3 were implemented in Phase 16
([../phase16/HOME_STATION_INTEGRATION.md](../phase16/HOME_STATION_INTEGRATION.md)). 16.2 re-ran every test that covers
them on this branch and read each implementation again against its requirement. Result on this branch (HOST):
**107 passed** (`tests/gateway/test_phase16_ir.py`, `test_k12_legacy_tokens.py`, `test_api.py`,
`tests/sdr/test_location.py`, `tests/home_station/test_hs_locations.py`, `tests/sdk/test_devlock*.py`,
`tests/system/test_phase16_e2e.py`), and the same files pass in CI (`apps`, `gateway`, `linux`, `windows-apps`).

**One IR was found incomplete: IR-7.** Details in §IR-7.

| IR | Requirement | Implementation | Files | Tests | Verification 16.2 | Limitations | Needs hardware? |
|---|---|---|---|---|---|---|---|
| IR-1 | A Telegram send in flight at a crash, or with a lost reply, is never re-sent automatically | `UNCERTAIN` state; operator re-sends, confirms or dismisses | `gateway/m17link_gateway/core.py`, `telegram.py`, `web/server.py`; Home Station `adapters/base.py`, `store.py` | `test_lost_reply_becomes_uncertain_and_is_not_resent`, `test_uncertain_operator_resend_and_dismiss`, `test_restart_during_telegram_send_is_uncertain_not_requeued`, `test_confirm_sent_api`, e2e s14 | passed | mock Telegram only | no (real Telegram never used) |
| IR-2 | API tokens expire; revocation applies at once | schema v3 `expires_at`; checked every request and every WebSocket ping | `gateway/m17link_gateway/auth.py`, `db.py`, `cli.py` | `test_token_expiry`, `test_revocation_applies_while_cached`, `test_websocket_closes_when_token_revoked`, `test_ttl_limits_and_legacy_tokens` | passed; **extended by K12**: legacy tokens (no expiry) now get a 30-day deadline at upgrade to schema v5 | – | no |
| IR-3 | Host / Origin allow-list | `[api] allowed_hosts`, 421 / 403 / WS 4403 | `gateway/m17link_gateway/config.py`, `web/server.py` | `test_host_and_origin_allow_list`, `test_host_of`, `test_config_validation` | passed | – | no |
| IR-4 | Stable pagination | `(created_at, id)` cursor, `next_cursor` | `gateway/m17link_gateway/web/server.py`, `home_station/m17link_home/adapters/gateway_api.py` | `test_paging_with_identical_timestamps`, `test_cursor_roundtrip`, e2e s25; endurance pagination walks every 5 min | passed; the endurance runs walk the Gateway's pages under load and count duplicates and gaps (ENDURANCE.md) | – | no |
| IR-5 | The SDR worker writes a status file for the Home Station | `m17link_sdr run --status-file` | `sdr/m17link_sdr/cli.py`, `runner.py` | `test_runner_writes_session_log_and_jsonl`, Home Station receiver tests | passed | – | yes for a real SDR (status of a live device) |
| IR-6 | A crashed worker's session is shown as interrupted; its waiting messages are not re-sent | `SessionLog.abandon()` | `sdr/m17link_sdr/session.py` | `test_session_log_abandon_ir6`, e2e s10 | passed | – | no |
| IR-7 | A long synthetic soak is ONE session | `make_source(..., repeat=...)` **plus, new in 16.2,** `[receiver] synthetic_repeat` and `run --repeat` that reach it | `sdr/m17link_sdr/runner.py`, `config.py`, `cli.py` | `test_make_source_repeat_ir7` (Phase 16), `test_make_source_repeat_follows_configuration_ir7`, `test_worker_soak_is_one_session_with_synthetic_repeat_ir7` (16.2) | **was incomplete; fixed and passed** | – | no |
| IR-8 | `LOCATION` events carry `m17link.location.v1`; Home Station stores and shows positions, links to the map | session events, schema v2 `locations`, Station Directory freshness | `sdr/m17link_sdr/decoder.py`, `home_station/m17link_home/db.py`, `store.py`, `station.py`, `web/` | `test_events_validate_against_the_station_map_schema`, `test_locations_reach_the_station_directory`, `test_locations_off_by_default`, e2e s05, s16, s17 | passed; screenshot 09 shows the directory with locations | v1 has no fix time (K10) | yes for real GPS |
| IR-9 | One device lock for every program that opens a radio or SDR | `m17link/devlock.py` (flock / msvcrt) | `host/sdk/python/m17link/devlock.py`, `gateway/m17link_gateway/radio.py`, Home Station worker | `tests/sdk/test_devlock.py`, **new** `test_devlock_portable.py` (spaces, Hebrew, other process, wait) | passed on Linux and **on Windows CI for the first time** (K16) | Gateway default lock folder is its own state folder, not `/run/m17link` (READINESS N9) | yes: two programs and one real radio (HARDWARE_CHECKLIST P7) |

## IR-7 in detail

**Requirement.** A long synthetic soak (hours of the synthetic scene) must be one receiver session, not a new session
every time the scene ends.

**What Phase 16 did.** `make_source()` gained a `repeat` parameter, and `test_make_source_repeat_ir7` checked that
`make_source(..., repeat=True)` loops. But nothing passed it: `Worker.serve()` and `m17link_sdr run` called
`make_source(cfg, ...)` with the default `repeat=False`. The scene (about 6.2 s) ended, the source stopped, the worker
started a new session. The Phase 16 test proved the parameter, not the behaviour.

**What 16.2 changed.** `Receiver.synthetic_repeat` (configuration, default `false`, so nothing changes for existing
users) and `run --repeat`. `make_source(..., repeat=None)` takes the configuration value; an explicit argument still
wins.

**Regression test that fails on the original behaviour.**
`test_worker_soak_is_one_session_with_synthetic_repeat_ir7` runs `Worker.serve()` for 14 s (more than two scene
lengths) with `synthetic_repeat = true` and counts sessions. With `runner.py` and `config.py` restored to
`4f93987` it fails with `assert 3 == 1` (three sessions); with the fix it passes. Verified locally on this branch.

**Conclusion.** IR-7 is now implemented end to end in software (HOST). It needs no hardware.
