# Architecture

## Goals

* **One appliance, two processes.** A receiver that can crash, hang or lose its USB device must never take down the
  dashboard. The dashboard must never hold the radio.
* **Never lose a message silently.** Every message the receiver decoded is either in the database or still in the
  receiver's session log, and the dashboard says which. A message is ingested exactly once across restarts.
* **Read-only by default.** No transmission, no firmware writes, no Telegram sends from the home station itself.
* **Reuse, do not duplicate.** The M17 decoder, the Telegram bridge and the gateway router are used through their
  public APIs (see the reuse matrix). Upstream changes that would help are listed in INTEGRATION_REQUESTS.md.

## Processes (Profile A)

```
 SDRplay RSP1A/1B (USB)
        │  SDRconnect headless (WebSocket IQ)  or  SoapySDRPlay3
        ▼
┌───────────────────────────────────────────┐   m17link-home-receiver.service
│ receiver worker (m17link_home.receiver_    │   Type=notify, Restart=always, MemoryMax=450M
│ worker)                                   │
│  • flock /run/m17link/m17link-sdr-*.lock  │   one owner per device
│  • m17link_sdr.runner.make_source         │   (reused)
│  • m17link_sdr ReceiverRun + decoder      │   (reused: the M17 decoder)
│  • m17link_sdr.bridge.Bridge → Telegram   │   (reused: allow-list, LIVE-only, retries)
│  • m17link_sdr.session.SessionLog         │   (reused: events.jsonl + messages.jsonl)
│  • heartbeat JSON (atomic rename)         │   /run/m17link/receiver-status.json
└──────────────┬────────────────────────────┘
               │ files only (session logs + heartbeat), no sockets
               ▼
┌───────────────────────────────────────────┐   m17link-home.service
│ home station (m17link_home.station)       │   Type=notify, WatchdogSec=30, MemoryMax=300M
│  • SdrSessionAdapter: tails the logs,     │   PrivateDevices=yes: it CANNOT open a device
│    offsets stored with the records        │
│  • Store: SQLite (WAL), migrations        │
│  • Supervisor: components with backoff    │
│  • sysmon / disk / services / hardware    │
│  • FastAPI + WebSocket dashboard          │   127.0.0.1:8020 by default
└───────────────────────────────────────────┘
```

The two processes share nothing but files. The worker can be restarted, killed or left without a device, and the
dashboard keeps serving. It shows "receiver not responding" once the heartbeat is older than `stale_after_s`. The
home station runs with `PrivateDevices=yes`, so it cannot open a USB or serial device even by mistake.

## Profile B

```
 DM32 ── USB serial ── m17link-gateway (existing, unchanged) ── REST /api/v1 (viewer token)
                                                                 │
                                                  GatewayApiAdapter (home station)
```

The adapter reads `/api/v1/status`, `/api/v1/messages` (paging back with `before`) and the Telegram channel view.
It accepts only a gateway **viewer** token: if the role in `/api/v1/status` is not `viewer`, the adapter refuses to run
(`GatewayRefused`) and the dashboard says why. The serial port stays the gateway's. The home station has no TX
path and cannot acquire one.

## Components and their states

| Component | Runs in | Failure behaviour |
|---|---|---|
| `ingest` | station | restarted with exponential backoff (1 s … 60 s); offsets are transactional, so a crash re-reads only uncommitted lines |
| `live-status` | station | heartbeat reader; stale → receiver "not responding" |
| `health` | station | CPU, memory, temperature, disk, network, systemd units (read only); disk critical → database read-only except messages |
| `retention` | station | message/event/health pruning; favourites are never pruned |
| `hardware` | station | read-only USB discovery from sysfs, never opens a device |
| `backup` | station or timer | manifest + SHA-256, rotation |
| receiver worker | its own unit | exit 75: device locked by another process; exit 78: configuration error (systemd does not loop) |

Each component reports `ok / degraded / failed / stopped` with its last error. The dashboard shows these. An optional
component (hardware, backup) failing degrades the station but does not stop ingest.

## Data model (SQLite, `home.sqlite3`)

* `messages`: one row per received message. `ext_id` (receiver message id or gateway id) is unique per source.
  Fields: label (`LIVE`, `SIMULATED`, `SYNTHETIC`, … as the source reports it), forwarding state and detail, RF level, device,
  session, `dup_of` (duplicate within a 10 s window by the message's own time).
* `stations`: callsign, alias, notes, favourite, first/last heard, count, labels seen.
* `events`: level, component, code, text, JSON data (redacted).
* `ingest_offsets`: per session file, the byte offset. It is committed in the same transaction as the records it
  produced.
* `tokens`: dashboard tokens (prefix + PBKDF2 hash, role, expiry, revoked).
* `health_samples`: samples for the sparklines; `audit`: administrative actions; `settings`.
* `PRAGMA user_version` = schema version. A newer schema than the code knows is refused (after a rollback, restore
  a backup instead).

### Forwarding states

`not_configured` (Telegram off) · `filtered` · `pending → retrying → uncertain → forwarded | failed | interrupted`

Each state has a rank, and a late or out-of-order event never moves a message back. `uncertain` (timeout without
an answer) says plainly that the message may show twice in Telegram. `interrupted` means that the receiver session
ended without SESSION_END (crash, power cut) while the message was queued. Nothing re-sends it automatically:
automatic re-sending after a restart would risk duplicates. `filtered` carries the allow-list reason. The home
station never changes the allow-list.

## Reuse matrix

| Need | Reused component (public API) | How | Not duplicated |
|---|---|---|---|
| IQ source (SDRconnect / Soapy / synthetic / file) | `m17link_sdr.runner.make_source` | worker calls it with the SDR config | ✔ |
| M17 demodulation and decoding | `m17link_sdr.runner.ReceiverRun` (native `libm17link` core) | worker runs it | ✔ decoder |
| Telegram forwarding, allow-list, LIVE-only policy, retries | `m17link_sdr.bridge.Bridge`, `m17link_sdr.telegram` | worker; the station only reads the result | ✔ Telegram protocol |
| Session log format | `m17link_sdr.session.SessionLog` | worker writes, the station tails | ✔ |
| SDR config | `m17link_sdr.config` | worker loads `sdr_rx.toml` | ✔ |
| Mock Telegram | `m17link_sdr.telegram.MockBotApi` | simulated receiver, tests | ✔ |
| Gateway router, radio, TX safeguards | `m17link_gateway` (unchanged) | Profile B over its REST API, viewer token | ✔ router |
| Event fan-out | `m17link_gateway.eventbus.EventBus` | station → WebSocket clients | ✔ |
| Body size limit, rate limiter | `m17link_gateway` `BodyLimit`, `Limiter` | dashboard middleware | ✔ |
| sd_notify | `m17link_gateway.sdnotify` | both services | ✔ |
| Simulated gateway for tests | `tools/gateway_stress.py` `Live` | `tools/home_station/sim_gateway.py` | ✔ |
| Station map location (`m17link.location.v1`) | Session 2 (not merged) | disabled placeholder (`[integrations] station_map = false`) | — |

New code is limited to what did not exist: the supervisor, the store, the adapters, the dashboard, the worker
wrapper (locks, heartbeat, systemd integration), install/upgrade tooling, discovery and backups.

## Ingest guarantees

1. The worker writes each message line before it offers the message to the bridge, so a message is never
   forwarded without being logged.
2. The station reads complete lines only. A partial last line (power cut) waits for its newline.
3. Records and the new offset are committed in one SQLite transaction, so they are applied exactly once.
4. Sessions are processed in the order of their first event's time, not their directory name.
5. A session without `SESSION_END` whose worker is gone is `interrupted`: its queued messages are marked as such,
   and a single warning event is written (once per session).
6. Disk critical: the database stops accepting anything except messages. Disk full: the event is logged first.
   Messages then wait in the session log (on the same disk) and are ingested when space returns.

## Dashboard

A vanilla JavaScript single-page app (no framework, no CDN, works offline), served by the station. The pages are
Overview, Messages, Receiver, Stations, Telegram, System health, Diagnostics, Logs, Backups, Settings and About.
It has English and Hebrew (RTL) and dark and light themes. Live updates come over one WebSocket
(`/api/v1/ws`): the first message is `{type:"auth", token, since}`. Each client has a bounded queue, and a slow
client gets a `resync` instead of blocking others. If the WebSocket drops, the app reconnects with backoff.

REST (all under `/api/v1`, Bearer token): `livez` (no auth), `auth/whoami`, `overview`, `health`, `messages`,
`messages/{id}`, `conversations`, `messages/export` (POST, confirmation), `stations`, `stations-export`,
`stations/import`, `receiver`, `telegram`, `system`, `events`, `diagnostics` (redacted), `discovery`, `about`,
`settings`, `backups` (+ create and verify), and admin-only `admin/tokens`, `admin/components/{name}/restart`,
`admin/reload-config`. `sim/{action}` exists only when the simulated receiver is configured.
