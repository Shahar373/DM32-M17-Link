# Vehicle gateway architecture

The M17Link vehicle gateway runs on a Raspberry Pi 5 in a vehicle. It connects an M17 radio path (one of four
backends) to Telegram and to a web control app. It is one Python process (asyncio + FastAPI + uvicorn) with one
SQLite database, managed by systemd.

**Not used:** Docker, Redis, a cloud service or an external database.

```
                 ┌───────────────────────────── m17link_vgw (one process) ─────────────────────────────┐
 browser (PWA) ──┤ api/  REST + WebSocket ── auth (security/) ── rate limits ── static web app          │
                 │   │                                                                                 │
 Telegram ───────┤ telegram/ service (long poll) ── outbox ── live.py (live location)                  │
 (Bot API/mock)  │   │                                                                                 │
                 │ core/gateway.py  (wiring, hooks, status, alerts, maintenance)                       │
                 │   ├─ core/messages.py   text state machine, dedup, held-after-restart              │
                 │   ├─ core/voice.py      Codec 2 ⇄ PCM ⇄ OGG/Opus (audio/), 30 s limit                │
                 │   ├─ core/stations.py   station registry and permissions                           │
                 │   ├─ location/          fix validation, valid/stale/lost/missing, tracks, export    │
                 │   ├─ services/system.py CPU/RAM/temp/throttle/disk, interfaces, Tailscale (read)    │
                 │   └─ events/            event bus → WebSocket, ring buffer for replay              │
                 │                                                                                     │
                 │ radio/scheduler.py  ── the ONLY path to a transmitter (half duplex, one at a time)  │
                 │ radio/txgate.py     ── tx_enabled ∧ armed ∧ ¬inhibit ∧ budget ∧ device ready        │
                 │ radio/<backend>     simulator │ pluto │ split_sdr │ dm32                            │
                 │ radio/modem.py      M17 modulator / demodulator (reuses core + sdr decoder)         │
                 │ storage/            SQLite, WAL, versioned migrations, corruption quarantine        │
                 └─────────────────────────────────────────────────────────────────────────────────────┘
```

## Radio backends

| Backend | `physical` | RX | TX | Voice | Location | Channel busy | RSSI |
|---|---|---|---|---|---|---|---|
| `simulator` | no | simulated world | simulated (never RF) | yes (synthetic speech, real Codec 2) | yes | yes (0.2 s after RX) | simulated |
| `pluto` | yes | ADALM-PLUTO, M17 demodulator | Pluto 4FSK IQ | yes | yes | yes (demodulator carrier state) | level dBFS |
| `split_sdr` | yes | SDRconnect / Soapy / file / synthetic source | Pluto TX only | yes | yes | yes | level dBFS |
| `dm32` | yes | DM32 KISS (Phase 10 adapter) | DM32 KISS, operator-approved | no (see [contract](../integration/DM32_GATEWAY_CONTRACT.md)) | no | no | no |

**Capabilities.**

- Each backend reports its own `Capabilities`. The API and the web app show and hide features from that report,
  not from the backend's name.
- A backend never claims a capability it does not have. For example, the DM32 backend reports
  `voice=False` until the firmware forwards what it needs.

**Simulation flag.** `simulated` travels with every TxResult and RxFrame. A simulated DM32 peer (KISS capability
bit 15) is accepted only when the configuration says so (`device_simulated`). The Phase 10 safety check that refuses
an unexpected simulation is kept.

## The transmit path

Every transmission, of any kind, from any source, goes through `RadioScheduler.submit()`:

1. **Priority queue.**
   - Control/ACK first, then text, then voice.
   - Its length is bounded.
   - A duplicate reference is refused.
2. **One worker.** There is never more than one transmission in flight: half duplex.
3. **Before key-up:**
   - wait for the channel to be clear (bounded by `channel_clear_timeout_s`);
   - wait for the minimum gap `min_tx_gap_s` since the last TX ended;
   - then `TxGate.check()` at that moment, not at submit time.
4. **The gate's rules** (`radio/txgate.py`):
   - The simulator is always allowed.
   - A physical backend needs all of:
     - `radio.tx_enabled = true` in the configuration file (default false);
     - an admin arm at run time, which expires after `arm_timeout_s` (default 600 s) and is held in memory only;
     - not inhibited (persisted);
     - within `max_tx_per_hour`;
     - the device reports itself ready (for the DM32, the operator has confirmed host TX on the radio).
5. **Airtime limits.** An airtime estimate above `max_tx_seconds` (10.5 s), or above `max_voice_tx_seconds` for
   voice, is refused before the radio is touched.
6. **No retry in the scheduler.**
   - Retries are the message service's decision. They are bounded (`max_attempts` 3, backoff) and expire
     (`ttl_s`).
   - Voice is never retried automatically.
7. **When the gate refuses, or the radio is not connected** (`radio_unavailable`: reconnecting, unavailable,
   error): a text or voice message stays QUEUED with the reason ("waiting: not_armed"). No attempt is consumed,
   so arming later, or the radio coming back, sends it.

**Pluto/SDR defence in depth.** The Pluto backends also refuse to transmit when `tx_enabled` is false, even if
called directly. Between bursts they:

- set TX attenuation to −89.75 dB;
- power down the TX LO.

They also blank RX during their own TX.

## Recovery and restart rules

**At start, `Gateway.start()` recovers state before any worker runs:**

| Was | Becomes | Sent again automatically? |
|---|---|---|
| text TRANSMITTING | DELIVERY_UNKNOWN | **no**: an operator chooses *confirm sent* or *retry* |
| text QUEUED | QUEUED, `held` | no, until an admin presses *release* (`hold_queued_after_restart`, default true) |
| text past its TTL | EXPIRED | no |
| voice TRANSMITTING | DELIVERY_UNKNOWN | **never** |
| voice QUEUED | held | only after release, and only if not expired (`voice.ttl_s` 1800 s) |
| voice CONVERTING | FAILED | no |
| Telegram outbox SENDING | UNCERTAIN | no (it may have been sent; shown for retry or dismiss) |
| TX arming | disarmed | arming is never persisted |
| TX inhibit | kept | an inhibit survives a restart |

**After an unclean stop:** the gateway records whether the last stop was clean. If it was not (power loss, crash),
it shows an `unclean_stop` warning until the next clean restart.

**Database checks:**

- The database is opened with `PRAGMA quick_check`.
- A corrupt file is moved aside (`*.corrupt-<time>`), never deleted, and a new database is started. An alert
  says so.
- A database newer than the code (`SchemaTooNew`) is refused rather than downgraded.

## Data

- One SQLite file `gateway.sqlite3` in `gateway.data_dir`, with WAL and `synchronous=NORMAL`.
- Versioned migrations are in `storage/__init__.py` (`SCHEMA_VERSION` 3).
- The tables are: stations, messages (+ message_log), positions, voice, tg_outbox, live_locations, kv, events,
  connectivity, metrics.
- Voice audio files live beside the database (`voice/`).

**Retention** runs every 60 s (`[retention]`):

- delete old rows and audio (finished items only: queued or transmitting ones are never deleted);
- trim the oldest rows while the database is larger than `max_db_mb`.

**Low disk:** below `min_free_disk_mb` free, an error alert is raised and new voice messages are refused
(`disk_full`, HTTP 507).

## Telegram

- **Polling.** Long polling with an offset persisted in the database. The token is read from `token_file`
  (mode 600) and never logged or returned.
- **Users.** Only `allowed_users` and `admin_users` are answered, and both may send to the radio; only
  `admin_users` may arm or disarm TX. An unauthorised user gets one
  refusal, then silence.
- **Loop prevention.** Only messages that came from the radio are forwarded to Telegram. A message that came from
  Telegram is never echoed back.
- **Outbox.** It is persistent and bounded, with states QUEUED → SENDING → SENT / FAILED / UNCERTAIN / EXPIRED.
  A 429 answer is honoured with `retry_after`.
- **Live location.**
  - One live message per (station, chat), with its message id kept in `live_locations`.
  - It is edited no more often than `min_edit_interval_s`, and only with a new valid fix.
  - It is stopped when the station is lost or sharing is switched off.
  - **Off by default** (`location.sharing_enabled = false`).
- **CI.** In CI and the simulator, `MockTransport` replaces the network entirely.

## Web app

- React + TypeScript + Vite + Tailwind, built into static files and served by the same process.
- PWA, English and Hebrew (RTL).
- The map uses Leaflet with offline MBTiles served by the gateway (`/tiles/...`, through the Station Map's
  `MapRegistry`).
- The app receives live updates over the WebSocket and reloads state over REST when it has missed events.

## Process and deployment

- systemd `Type=notify` with `WatchdogSec=60`. The gateway sends READY after start-up and WATCHDOG from its event
  loop, so a hung loop is restarted.
- Hardened unit: no capabilities, `ProtectSystem=strict`, memory limit 600 MB.
- Releases live side by side in `/opt/m17link-gateway/releases/<name>`, with an atomic `current` symlink for
  rollback.
- See [deployment](../../deployment/raspberry-pi) and the Hebrew installation guide.

## Relation to the Phase 10 gateway

`gateway/m17link_gateway` (Phase 10) is a separate, older, synchronous gateway for the DM32 only. The vehicle
gateway:

- imports its `RadioAdapter` and leaves it unchanged;
- installs side by side without sharing a file, port or unit name.

Convergence is proposed in [INTEGRATION_PROPOSALS.md](../integration/INTEGRATION_PROPOSALS.md) (P5).
