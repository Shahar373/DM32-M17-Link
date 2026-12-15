# Phase 16.2: databases, migrations and retention

All three services use SQLite in WAL mode with `synchronous=NORMAL` and a busy timeout. Every migration is
automatic at start, forward-only and transactional; a database newer than the software is refused with a message
(never opened and damaged).

## Schema changes in 16.2

| Store | Before → after | Change | Rollback to the previous release |
|---|---|---|---|
| Gateway | v4 → **v5** | `api_tokens.legacy_grace`; tokens with no expiry get `expires_at = now + 30 days` and `legacy_grace = 1` (K12) | the previous release refuses v5: restore the pre-upgrade backup (the upgrade script takes one) |
| Station Map | v2 → **v3** | `stations.archived` + index (K18) | the column is additive; an older release ignores it but would show archived stations again |
| Home Station | v2 → v2 | read-only index `messages_src_fwd` created with `IF NOT EXISTS`, **no version change** | none needed: the previous release opens it unchanged |

Tests: `tests/gateway/test_k12_legacy_tokens.py` (migration, restart does not extend the deadline, restore of a
pre-v5 backup, expiry with the token cache, CLI, status), `tests/gateway/test_phase16_ir.py`
(`test_schema_v2_database_migrates_and_keeps_tokens`), `tests/station_map/test_k18_retention.py`
(v2 database gains the column), `tests/home_station/test_api_json_fast_path.py` (index present, version unchanged,
opening twice is idempotent).

## Retention

| Store | Data | Default | Configurable |
|---|---|---|---|
| Gateway | telemetry / events / messages | 7 / 30 / 365 days | `[retention]` |
| Home Station | messages, events, health samples | 365 / 30 / 7 days; at most 200 000 messages (oldest non-favourite first) | `[retention]` |
| Station Map | location history (real) | **off** by default (consent) | settings; 24 h when on |
| Station Map | location history (simulated) | on, 24 h | settings |
| Station Map | station records (K18) | archive after 30 days without a report; **never deleted** by default; simulated stations deleted 24 h after archiving; **favorites never archived or deleted** | `[retention] archive_inactive_days`, `delete_inactive_days` (0 = never), `simulation_delete_inactive_hours`, `max_sources` |

K18 policy details:

- Archiving removes the station from memory and from the map, not from the database. Hearing the station again
  revives it with its history, alias and favorite flag.
- Deletion of real stations happens only if the operator sets `delete_inactive_days`; it is counted
  (`retention.deleted_real`) and shown in `/api/v1/info`.
- `sources` (per-source counters) are bounded by `max_sources`; drops are counted.
- The operator restores an archived station from Settings → Archived stations (screenshots 16–17) or
  `POST /api/v1/stations/{id}/restore` (UI token required).

## SQLite lifetime (16.2H item)

Each service holds one long-lived connection per process (Home Station, Gateway: one connection guarded by a lock;
Station Map: one connection with a lock, writes batched). Connections are not opened per request, so open file
descriptors stay flat: the endurance runs record fds per process (ENDURANCE.md). WAL checkpoints are SQLite's
automatic ones; the WAL size is recorded by the Pi runner (`wal_max_mb`).
