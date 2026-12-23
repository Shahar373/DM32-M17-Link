# FP3 review: vehicle gateway (Field Preview 2.1)

> **Status at the end of the review (gw 5050cc6): GW-01 to GW-10 are repaired; the same tests pass there and still fail at `7261563`.** GW-11 to GW-13 are closed too (gw 6999001): [RELEASE_READINESS.md](../RELEASE_READINESS.md). What follows describes the older commit.

Reviewed: `7261563` (`integration/field-preview-2.1`, tree `base`) and the gateway part of `781f17c`
(`feature/hd-data-prototype`, tree `data`). All results are HOST or SIMULATION: no radio, no SDR, no real Telegram.

Run: `FP3_WT=<worktrees> python -m pytest -q -rxX review/fp3/tests/gateway` (M17LINK_LIB is optional; without it the native
library is built in a temporary directory). Add `--runxfail` to see each finding's failure. One scenario alone:
`python review/fp3/tests/gateway/fp3_gw_scenarios.py <worktree> <empty dir> <scenario>`.
Paths are relative to `gateway/vgw/m17link_vgw/` unless they start with `gateway/` or `host/`.

## Findings

No P0. One P1, five P2, four P3. All ten are confirmed by a run.
Responsible session for all: FP3 gateway integration (`integration/fp3-gateway`).

### GW-01 (P1) Telegram commands and texts that waited while the gateway was away are executed as if new
- Where: `telegram/service.py:112-130` (`_poll`), `:218` (`handle_update`), `:259` (`_to_radio`), `:356` (`/arm`), `:367`
  (`/uninhibit`). The update's `message.date` is never read.
- Reproduce: scenario `stale_telegram` (physical-type fake radio, updates dated 6 h ago, then the gateway starts).
- Evidence: `{"armed_before_start": false, "armed": true, "transmitted": ["go to point A now"], "ttl_s": 3600}`. Same on `data`.
- Impact: Telegram keeps updates for up to 24 h. An `/arm` sent while the vehicle was off or without Internet arms the
  transmitter when it returns, and queued texts go on the air hours late with a fresh 1 h TTL. This defeats two rules
  that work elsewhere: a restarted gateway is disarmed, and waiting messages are held. Needs `tx_enabled = true`,
  Telegram enabled and an administrator's own old message; a stranger cannot cause it.
- Fix: refuse `/arm`, `/uninhibit` and `/autonomy start|confirm` older than about 60 s; count a text's TTL from `message.date`
  and hold or refuse it when old. Keep executing old `/disarm` and `/inhibit`. Until fixed: no Telegram administrators
  during the physical test, or Telegram off.

### GW-02 (P2) The DM32 can send 80 bytes; the gateway accepts 800
- Where: `config/__init__.py:227`, `core/messages.py:140`, `gateway/frontend/src/pages/Messages.tsx:147`; the real limit is
  `host/sdk/python/m17link/messenger.py:349` (`vdata.TEXT_MAX = 80`). The `oldsdr-dm32` profile does not lower the limit.
- Reproduce: scenario `dm32_text_limit` (the repository's DM32 simulator).
- Evidence: 80 bytes `TRANSMITTED`; a 97-byte Hebrew sentence is queued, tried 3 times, then `FAILED`: "refused by the
  SDK: too long: 80 bytes at most (97)".
- Impact: Hebrew texts longer than about 40 letters never leave, and the user learns it only after all retries. Nothing wrong is transmitted.
- Fix: limit by the active backend at creation (web, API, Telegram). Workaround for the test: `max_text_bytes = 80`.

### GW-03 (P2) An automatic rollback can leave a gateway that cannot start, reported as "restored"
- Where: `gateway/deployment/raspberry-pi/upgrade.sh:21-22`, `rollback.sh:18` and its default target, `config/__init__.py:43`.
- Reproduce: `test_fp3_gw_deploy.py`. The reviewed upgrade, rollback, backup and common scripts run unchanged in a temporary
  root; `install.sh` is a stub that switches to NEW, raises the schema by one and exits 1.
- Evidence:
  1. `upgrade.sh` says "OLD restored", but OLD then fails with `SchemaTooNew: database schema 8 is newer than this gateway (7)`.
  2. `rollback.sh --to OLD --restore-db DIR` refuses: "OLD is already the current release".
  3. `rollback.sh --restore-db DIR`, the documented form, switches to the release that just failed.
  4. A configuration with `[hddata]` (from `781f17c`) is refused by `7261563`: "Extra inputs are not permitted". The unit's
     `ExecStartPre=check-config` then fails. The backup holds the old configuration, but no script restores it.
- Impact: the gateway stays down until someone repairs files by hand. No data is lost; the backup before the upgrade is good.
  `base` and `data` both use schema 7, so (1) does not occur between those two. It does occur when the release
  being replaced has an older schema: check the installed one first (`meta.schema_version`).
- Fix: when `upgrade.sh` rolls back, restore its own backup if the schema changed; allow `--restore-db` on the current release;
  restore or check the configuration; validate every argument before stopping the service (`rollback.sh:19` stops it first).

### GW-04 (P2) A position with an unknown, possibly very old fix is shown as VALID
- Where: `rc23.py:178`, `:205`; `location/__init__.py:130`, `:224`. In D1 an age of 62 means "62 s or older".
- Reproduce: scenario `d1_saturated_age` (fix taken 90 minutes earlier).
- Evidence: the stored report has `age_older: true`, but the position says `status: valid, fix_known: true, age_s: 62.0`, and
  `/location` sends "4X1ABC: VALID, fix 62 s old" with a map point.
- Impact: a radio that lost GPS long ago looks freshly located on the dashboard and in Telegram.
- Fix: carry `age_older` into the position, show "at least 62 s", and never call it `valid`.

### GW-05 (P2) After the clock steps back, new positions are ignored in favour of an old one
- Where: `location/__init__.py:93` (`out_of_order`), `:225` (`max(0, ...)`).
- Reproduce: scenario `clock_stepped_back` (one position stored with the clock 1 h ahead, then one at the right time).
- Evidence: current position is still the old one (`lat 31.0`, not `32.0`), `age_s: 0.0`, `valid`.
- Impact: without a battery-backed clock or Internet, a Raspberry Pi can boot with a time earlier than its last stored
  positions. Until the clock passes them, the map stays on the last position from before the power cut and calls it fresh.
- Fix: treat a stored time later than now as unknown, not as age 0, and do not let it outrank a new report. Fit an RTC battery.

### GW-06 (P2) The field card and history stop after 5000 stored positions of one station
- Where: `fieldtelemetry.py:40-41` (`ORDER BY rx_time, id LIMIT ?` keeps the oldest); the same order in `location/__init__.py:160`.
- Reproduce: scenario `many_positions` (5200 positions, one a minute; retention is 30 days).
- Evidence: newest position 30 s old and `valid`; the card reports 12030 s, `lost`; the history also ends 12030 s ago.
- Impact: distance, bearing, signal and freshness on the card freeze, then fall further behind. 5000 reports is 3.5 days at one a minute.
- Fix: select the newest rows (`DESC`), then reverse them.

### GW-07 (P3) `/stations` gives a distance and position status while location sharing is off
- Where: `telegram/service.py:327-338`; `_cmd_location` checks sharing, `/stations` does not.
- Reproduce / evidence: scenario `stations_when_sharing_is_off`. `/location`: "Location sharing is disabled."; `/stations`:
  "4X1ABC: heard 0 s ago; position valid, 11.1 km".
- Impact: limited: distance from the gateway only, and only to users on the allow list. It ignores `allow_location` and `telegram_sources` too.
- Fix: use the same check in both commands.

### GW-08 (P3) A database that is only locked is set aside as corrupt and replaced by an empty one
- Where: `storage/__init__.py:200-212`: every `sqlite3.DatabaseError`, including "database is locked", counts as corruption.
- Reproduce / evidence: scenario `locked_database` (another connection holds an exclusive lock; the 10 s wait is shortened).
  Result: `x.sqlite3.corrupt-...` and a new empty file; the stored TX inhibit reads `null`.
- Impact: unlikely in service. History and queue disappear from view (the file is kept) and a stored inhibit is lost; the gateway is still disarmed.
- Fix: act only on a `quick_check` answer other than "ok" or on SQLITE_CORRUPT / SQLITE_NOTADB; otherwise stop with an error.

### GW-09 (P3) An inbound text repeated days later with the same id is dropped but still counts as delivered
- Where: `core/messages.py:221-229`: the key has no time limit; `dedup_window_s` (600 s) applies only to messages without an id.
- Reproduce / evidence: scenario `inbound_dedup`: "OK", id 7, sent again five days later: not shown. The duplicate path calls
  `_answer(duplicate=True)`, so a sender that asked for a receipt gets one (the receipt itself: code reading only).
- Impact: low probability: 16-bit ids from a random start, and the text must be identical.
- Fix: apply the window to messages with ids.

### GW-10 (P3) Over the size cap, the whole position history is deleted and the file does not shrink
- Where: `core/gateway.py:494-500`: `DELETE` without `VACUUM`, looping on the file size.
- Reproduce / evidence: scenario `size_cap` (cap set 5 % below a 6.98 MB database): `left: 0, after_mb: 6.98`.
- Impact: only at the cap (512 MB by default), so not a concern for the first test. After that every retention run deletes all positions.
- Fix: count used pages (`page_count - freelist_count`) or use incremental vacuum, and keep a minimum history.

## Checked and sound

By a run in this review (unmarked tests):
- A restart disarms, keeps the inhibit and holds queued texts, also after arming again (`restart_guard`).
- 25 messages with seeded random results (success, failure, ambiguous, exception) mixed with disarm and inhibit: no send while blocked, none after
  an unknown result, never more than 3 attempts (`random_outcomes`).
- USB loss on the production backend with pyserial on a pseudo-terminal, three times, once with half a frame: noticed in 0.2 s,
  back in 1.7 s, disarmed, nothing sent until armed, then each text once, no leaked threads (`pty_unplug`). The far end is the
  simulated radio and the DTR/RTS calls are stubbed. A device that says it is a simulation was refused as a physical radio.
- 150 random D1 positions in all quadrants decode within 0.001 degree; about 300 damaged packets, none accepted (`fuzz_d1`).
- Migrations 2 to 7 interrupted at each of 24 points: reopened and completed, data kept. A newer schema is refused and left unchanged.
- Upgrade backs up first; a manual rollback with `--restore-db` from the newer release works; rotation keeps the newest 14.
- `[hddata]` loads on `781f17c` with `enabled = false`.

By code reading only: physical TX, return telemetry and location sharing are off by default; the scheduler is the only path to the
radio's transmit call; the wrong handheld is blocked; the diagnostics export leaves out positions and texts; HD DATA is refused on physical
backends and goes through the gate and budgets; `install.sh` verifies SHA256SUMS and switches the release atomically.

## Code reading only, not confirmed (possible P3)

- A late negative receipt for a `DELIVERY_UNKNOWN` message seems to raise instead of being recorded (`core/reliable.py`, `core/messages.py`).
- A receipt with a matching id appears to be accepted before the first transmission.
- Inhibit does not appear to stop a DM32 voice transmission between its segments (`voice_tx` is off by default).
- `SerialTransport.open` lets pyserial assert DTR and RTS briefly before clearing them (`host/sdk/python/m17link/transport.py:44-48`).
  The serial cable shares the PTT line: watch the radio while plugging in and starting the gateway, on a dummy load.

## Existing suite (base worktree, HOST)

`cd gateway && PYTHONPATH=vgw python -m pytest -q -p no:cacheprovider -rs`: **817 passed, 1 skipped, 0 failed** in 9 min 28 s.
The skip, `test_reliable_air.py:209`, is a test for an older SDR interface; `test_reliable_sdr_real.py` covers the current one.
Without `libm17link.so` the suite does not start (13 collection errors): build `m17link_core` first.

## Not checked

- Real DM32 radios, CH340 cables, Raspberry Pi, systemd, SD-card power loss, RF, real Telegram.
- Pluto, split SDR and RSP1B backends and the voice codecs, beyond the existing suite; autonomy; the web interface in a browser.
- The complete `install.sh` and `test-dry-run.sh` (they need package downloads); `uninstall.sh` was only read.
- `integration/fp3-gateway` (not available when this review ran).
