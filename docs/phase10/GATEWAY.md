<!-- SPDX-License-Identifier: MIT -->
# M17Link Gateway: operation and configuration

The gateway is one Python process (`m17link-gateway`). Architecture: [ARCHITECTURE.md](ARCHITECTURE.md). Install on
a Raspberry Pi: [RASPBERRY_PI_INSTALLATION.md](RASPBERRY_PI_INSTALLATION.md). Try it without hardware:
[OFFLINE_SIMULATION.md](OFFLINE_SIMULATION.md).

## Commands

| Command | What it does |
|---|---|
| `m17link-gateway [--config F] run` | start the service (default config `/etc/m17link-gateway/gateway.toml`) |
| `m17link-gateway demo [--auto] [--scenario] [--port P] [--data-dir D] [--token-file F]` | the offline demo: simulated radios, mock Telegram, dashboard on 127.0.0.1 |
| `m17link-gateway demo-check [--json] [--keep]` | the 11 offline scenarios, headless, pass/fail |
| `m17link-gateway check-config` | validate the configuration (exit 2 on an error) |
| `m17link-gateway example-config` | print a commented configuration |
| `m17link-gateway init-db` | create or migrate the database |
| `m17link-gateway token create NAME admin\|operator\|viewer` | a dashboard/API token, shown once |
| `m17link-gateway token list` / `token revoke PREFIX` | list or revoke tokens |
| `m17link-gateway backup DEST` | an online, consistent copy of the database (SQLite backup API, integrity checked) |
| `m17link-gateway restore SRC` | replace the database (the service must be stopped; the old one is kept) |

From a source checkout, run them as `python3 -m m17link_gateway ...` from `gateway/`.

## Configuration (TOML)

Unknown keys are errors (a typo never silently falls back to a default). Secrets are never in this file.

| Section.key | Default | Meaning |
|---|---|---|
| `gateway.callsign` | `N0GW` | the gateway radio's callsign (the radio decides what goes on air) |
| `gateway.data_dir` | `./gateway-data` | database, files, voice, lock files (`/var/lib/m17link-gateway` when installed) |
| `gateway.tag` | `GW` | prefix on texts relayed from other channels (counts toward the 80-byte limit) |
| `radio.transport` | `simulation` | `simulation`, `serial` or `tcp` |
| `radio.port` | | serial: use `/dev/serial/by-id/...` (stable across replugs); tcp: `host:port` |
| `radio.baudrate` | 115200 | |
| `radio.request_arm` | false | when an authorized message waits, ask the radio to show its Host TX question (never arms) |
| `radio.view_url` | | the radio's read-only HTTP view (link quality, health), e.g. `http://12.0.0.1` over PPP |
| `authorization.mode` | `manual` | `simulated-auto` is refused unless the radio is simulated |
| `messages.max_text_bytes` | 80 | the M17 VD text capacity |
| `messages.default_ttl_s` | 86400 | a message not sent by then becomes `EXPIRED` |
| `messages.queue_limit` / `per_destination_limit` | 500 / 50 | beyond these: HTTP 429, nothing dropped |
| `messages.dedup_window_s` | 600 | the same wire id and text from the same station within this window is one message |
| `api.bind` / `api.port` | `127.0.0.1` / 8017 | anything but loopback needs `allow_public_bind = true` |
| `api.rate_limit_per_min` | 240 | per token |
| `telegram.enabled` / `mode` | false / `mock` | `bot` needs `token_file` |
| `telegram.token_file` | | mode 0600, owned by the service user, else refused |
| `telegram.admins` / `allowed_users` / `readonly` | [] | numeric Telegram user ids only |
| `telegram.notify_users` | admins | who receives radio traffic |
| `telegram.rate_limit_per_min` | 20 | per user |
| `retention.telemetry_days` / `events_days` / `messages_days` | 7 / 30 / 365 | hourly pruning |
| `retention.telemetry_interval_s` | 30 | SD-card friendly |

## Roles

| Role | Can |
|---|---|
| viewer | read everything except the audit log |
| operator | + send messages and files, authorize transmissions, cancel, retry, request arm, read the audit log, the simulation panel |
| admin | + quick reply profiles (save, import, delete, restore to the radio), database backup |

Telegram: `admins` -> admin, `allowed_users` -> operator, `readonly` -> viewer. Only admins can `/approve`.

## Health

- `GET /api/v1/livez`: no token, `{"alive": true}` or 503. For local checks only.
- `GET /api/v1/health`: details (pump, radio, queue, host CPU, memory, disk, temperature). Needs a token.
- systemd: `Type=notify`, `WatchdogSec=60`; the watchdog is fed only while the pump is alive.

## Logs

The service writes few lines to stdout (journald: `journalctl -u m17link-gateway`). Events live in the database:
`system_events`, `radio_events`, `connection_events`, `audit_events` (dashboard: Logs; API: `/api/v1/events`).

## Stopping

SIGTERM (systemd stop) ends the HTTP server, the pump finishes its pass, the radio link and database are closed,
`STOPPING=1` is sent. Tested: exit 0 within 10 s and a sound database (`tests/gateway/test_deploy.py`).
