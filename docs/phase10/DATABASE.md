<!-- SPDX-License-Identifier: MIT -->
# M17Link Gateway: database

One SQLite file, `<data_dir>/gateway.sqlite3` (`/var/lib/m17link-gateway/gateway.sqlite3` when installed). Code:
`gateway/m17link_gateway/db.py`.

## Settings

- `journal_mode = WAL`, `synchronous = NORMAL`: a power cut can lose the last commits but never corrupts the file;
  readers (the API) never block the writer (the pump).
- `foreign_keys = ON`, `busy_timeout = 10000`.
- Schema version in `PRAGMA user_version` (now 2). Migrations run in order at start, each in one transaction; a newer
  database than the code is refused.
- Telemetry every 30 s (SD-card friendly); retention hourly.

## Tables

| Table | Holds |
|---|---|
| `messages` | every message in or out: channels, peers, text, kind, state, detail, timestamps per state (`queued_at`, `submitted_at`, `radio_accepted_at`, `sent_at`, `delivered_at`, `finished_at`), `authorized_by/at`, attempts, SDK local id, wire id, dedup key, idempotency key, `simulated` |
| `message_queue` | one row per message waiting for a channel (priority, `enqueued_at`, `not_before` for backoff) |
| `message_attempts` | each hand-over to the radio: start, end, result |
| `delivery_receipts` | the evidence behind `DELIVERED` (kind, from, wire id) |
| `file_transfers`, `voice_messages` | files and voice: direction, peer, name, size, sha256, path, state, progress; codec, bitrate, seconds, ratio |
| `contacts`, `devices` | stations heard (first/last heard, counts, link summary) and the gateway's radio(s) |
| `link_metrics` | link quality rows with their source (`radio-lq` from the radio, `simulated`) |
| `radio_events`, `connection_events`, `system_events`, `audit_events` | logs; audit has actor, action, target, data |
| `telemetry` | host CPU, memory, disk, temperature, queue depth |
| `users`, `api_tokens` | API users; tokens as PBKDF2-SHA256 hash + salt + a public prefix (never the token) |
| `telegram_accounts`, `callsign_mappings` | Telegram users seen; callsign -> Telegram user routing |
| `quick_reply_profiles` | saved quick reply sets (version, canonical JSON, sha256) |
| `settings` | small key/values (Telegram offset, transfer authorizations). Never secrets. |

No secret is stored in an ordinary record: API tokens are hashed, the Telegram bot token stays in its own file.

## Retention (hourly)

| What | Default |
|---|---|
| telemetry | 7 days |
| radio, connection, system events | 30 days |
| link metrics | 200 000 rows at most |
| finished messages (with attempts, receipts) | 365 days |
| audit events | kept |

## Backup and restore

- `m17link-gateway backup DEST` or `POST /api/v1/backup` or `deploy/backup.sh`: the SQLite backup API (a consistent
  copy while the service runs), written to `DEST.part`, checked with `integrity_check`, then renamed. Returns size,
  schema version and the check result.
- `m17link-gateway restore SRC` with the service stopped: the source is checked first, the current database is kept
  as `gateway.sqlite3.before-restore` (one generation), a newer schema is refused.
- `deploy/upgrade.sh` makes a backup before every upgrade.

## Sizes (x86 development container, SIMULATION)

See [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md): the database size at 10 000 messages, page times, retention and
backup times.
