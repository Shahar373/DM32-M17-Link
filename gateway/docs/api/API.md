# Vehicle gateway HTTP and WebSocket API (v1)

**Base URL:** `http://<host>:8480`. The default host is 127.0.0.1. For remote use, set the Tailscale address in
`[server] host`. All JSON. The running gateway also serves the full OpenAPI description at `/openapi.json` and
`/docs`.

## Authentication

| Role | How to get it | Can do |
|---|---|---|
| none | — | `GET /api/v1/health` (up/down only), the web app files, `POST /api/v1/auth/login` |
| viewer | a token created with `--role viewer` | read everything except secrets; download the redacted diagnostics ZIP |
| admin | a token created with `--role admin` | everything a viewer can, plus every control operation (send, arm/disarm TX, inhibit, cancel, settings, simulator) |

**Tokens.**

- Create one with `m17link-vgw token create NAME --role admin|viewer --config FILE`.
- The token is shown once. Only its SHA-256 hash is stored (`tokens.json`, mode 600).

**Browser login.**

- `POST /api/v1/auth/login {"token": "..."}` sets the `m17gw_session` cookie (HttpOnly, SameSite=Strict) and
  returns a `csrf` value.
- Every state-changing request from a cookie session must send `X-CSRF-Token: <csrf>`.

**Scripts.** Send `Authorization: Bearer <token>` instead. No CSRF header is needed.

**Turning auth off.**

- `[security] auth_required = false` is accepted only when the server listens on loopback.
- The demo uses it. Every caller is then treated as admin.

**Rate limits and errors.**

- Per-client request rate: `[security] api_rate_per_min`, default 600.
- Login attempts: `login_attempts_per_min`, default 10.
- Answers: 429 when a limit is exceeded, 401 when not logged in, 403 for the wrong role or a bad CSRF token.
- Request bodies are limited to `[server] max_body_bytes` (2.5 MB). This covers a 30 s voice upload.

**Never returned:** the Telegram bot token, its file path, API token hashes or session cookies. Diagnostics exports
go through `security.redact()` twice.

## Endpoints

Generated from `m17link_vgw/api/__init__.py`. "role" is the minimum role.

| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/api/v1/auth/login` | none |  |
| POST | `/api/v1/auth/logout` | none |  |
| GET | `/api/v1/auth/me` | viewer |  |
| GET | `/api/v1/health` | none | Unauthenticated liveness for systemd / monitoring: no data beyond up/down. |
| GET | `/api/v1/readiness` | viewer | Web server, radio link, data arriving (IQ or KISS), the last station heard and TX, each reported on its own. See [DM32_BRINGUP](../hardware/DM32_BRINGUP.md). |
| GET | `/api/v1/status` | viewer |  |
| GET | `/api/v1/dashboard` | viewer |  |
| GET | `/api/v1/radio` | viewer |  |
| POST | `/api/v1/radio/arm` | admin |  |
| POST | `/api/v1/radio/disarm` | admin |  |
| POST | `/api/v1/radio/inhibit` | admin |  |
| POST | `/api/v1/radio/reconnect` | admin |  |
| POST | `/api/v1/radio/config` | admin |  |
| POST | `/api/v1/radio/queue/{ref}/cancel` | admin |  |
| GET | `/api/v1/radio/receivers` | viewer | the main receiver, the RSP1B beside it, and what each of them heard |
| POST | `/api/v1/radio/rsp1b/{release\|reclaim}` | admin | lend the RSP1B to another program, and take it back. The DM32 goes on |
| GET | `/api/v1/protocols` | viewer | the five protocols, receive and transmit: `ready`, `simulated`, `off` or `no`, with the reason |
| GET | `/api/v1/stations` | viewer |  |
| GET | `/api/v1/stations/{sid}` | viewer |  |
| PATCH | `/api/v1/stations/{sid}` | admin |  |
| GET | `/api/v1/messages` | viewer |  |
| GET | `/api/v1/conversations` | viewer |  |
| GET | `/api/v1/messages/{mid}` | viewer |  |
| POST | `/api/v1/messages` | admin |  |
| POST | `/api/v1/messages/{mid}/retry` | admin |  |
| POST | `/api/v1/messages/{mid}/cancel` | admin |  |
| POST | `/api/v1/messages/{mid}/confirm-sent` | admin |  |
| POST | `/api/v1/messages/release` | admin |  |
| GET | `/api/v1/messages/export` | viewer | `format=csv`, `json` or `txt`; the same filters as the list; at most 50,000 |
| GET | `/api/v1/quick-messages` | viewer |  |
| GET | `/api/v1/voice` | viewer |  |
| POST | `/api/v1/voice` | admin |  |
| GET | `/api/v1/voice/{vid}/audio` | viewer |  |
| POST | `/api/v1/voice/{vid}/cancel` | admin |  |
| GET | `/api/v1/audio` | viewer | which codecs are here, whether live push-to-talk is possible, and why not |
| WS | `/api/v1/audio/live` | viewer | calls while they are received: JSON `start`, `problem`, `end`; binary = call id, lost flag, 320 samples (s16le, 8 kHz, 40 ms) |
| WS | `/api/v1/audio/ptt` | admin | push-to-talk. Simulator only; every real radio refuses it |
| POST | `/api/v1/voice/{vid}/retry` | admin |  |
| GET | `/api/v1/hddata` | viewer | HD DATA prototype: state, transfers, received objects; see below |
| POST | `/api/v1/hddata/text`, `/position`, `/telemetry` | admin | JSON; returns `{id, bytes}` |
| POST | `/api/v1/hddata/file`, `/voice` | admin | multipart form: `file`, or `audio` (WAV, up to 60 s) and `codec` |
| POST | `/api/v1/hddata/{id}/{action}` | admin | `cancel`, `resume`, `release`, `send-again` |
| POST | `/api/v1/hddata/link/{name}` | admin | simulated link: `strong`, `medium`, `weak`, `fading`, `off`; `refusing`: the partner takes nothing |
| POST | `/api/v1/hddata/sim/{kind}` | admin | **simulation**: the partner sends an example (`text`, `position`, `telemetry`, `file`, `voice_imbe`, `voice_opus`); 409 with a real radio |
| GET | `/api/v1/hddata/received/{id}/content` | viewer | a received file, or a voice message as WAV |
| DELETE | `/api/v1/hddata/received/{id}` | admin |  |
| GET | `/api/v1/positions` | viewer |  |
| GET | `/api/v1/tracks/{sid}` | viewer |  |
| GET | `/api/v1/tracks/{sid}/export` | viewer |  |
| GET | `/api/v1/maps` | viewer | Offline maps, and `online_sources` when `[maps] online = true`. See [CONTROL_CENTER](../CONTROL_CENTER.md#maps). |
| GET | `/tiles/{source}/{z}/{x}/{y}` | viewer |  |
| GET | `/api/v1/telegram` | viewer |  |
| POST | `/api/v1/telegram/outbox/{oid}/retry` | admin |  |
| POST | `/api/v1/telegram/outbox/{oid}/dismiss` | admin |  |
| GET | `/api/v1/network` | viewer |  |
| GET | `/api/v1/system` | viewer |  |
| GET | `/api/v1/diagnostics` | viewer |  |
| GET | `/api/v1/diagnostics/export` | viewer | A ZIP for support: configuration (no secrets), counters, recent events, metrics. Redacted twice. `location=remove` also takes out coordinates |
| GET | `/api/v1/settings` | viewer |  |
| POST | `/api/v1/settings` | admin |  |
| GET | `/api/v1/settings/backup` | admin | Non-secret configuration as TOML-equivalent JSON, plus station names and permissions. |
| POST | `/api/v1/settings/restore` | admin | Restores station names and permissions and the run-time settings. The configuration file itself is not |
| GET | `/api/v1/sim` | viewer |  |
| POST | `/api/v1/sim` | admin |  |
| WEBSOCKET | `/api/v1/ws` | viewer | cookie session or `Authorization: Bearer`; closed with code 4401 otherwise |
| GET | `/{path}` | none | the web app (single-page app fallback to index.html) |
| GET | `/` | none | the web app |

### Behaviour that matters for clients

**Messages.**

- `POST /api/v1/messages` with `{"station": "4X1ABC", "text": "...", "request_id": "...", "priority": "normal"}`
  creates a QUEUED message. `station` may be `@ALL`. Sending the same `request_id` again returns the same message
  (idempotent). `priority` is `normal` (default) or `urgent`; see "Queue policy" below.
- Errors come back as `{"error": <code>, "detail": <text>}`. The codes are listed in the following table.

  | Code | Meaning |
  |---|---|
  | `bad_callsign` (422) | the destination is not a valid callsign |
  | `empty` (422) | the text is empty |
  | `invalid_text` (422) | NUL or other control characters |
  | `too_long` (422) | more than `max_text_bytes` (800) UTF-8 bytes |
  | `station_blocked` (403) | sending to this station is disabled |
  | `queue_full` (429) | the outgoing queue is full |
  | `bad_priority` (422) | `priority` is not `normal` or `urgent` |
  | `conflict` / `bad_transition` | the action does not fit the message's state |

- **Every error has the same shape** (`api/__init__.py` exception handlers):

  | Case | Status | Body |
  |---|---|---|
  | unknown path / method | 404 / 405 | `{"error": "not_found" \| "method_not_allowed", "detail": ...}` |
  | request fails validation | 422 | `{"error": "invalid", "detail": ..., "fields": [{"field": "body.text", "problem": ...}]}` |
  | the radio driver failed | 502 | `{"error": "radio", "detail": <redacted text>}` |
  | anything unexpected | 500 | `{"error": "internal", "detail": "internal error (see Diagnostics)"}`; the trace goes to the log, never to the client |

- States:
  - CREATED → QUEUED → TRANSMITTING → TRANSMITTED → ACKNOWLEDGED.
  - The other states are FAILED, EXPIRED, CANCELLED, DELIVERY_UNKNOWN and RECEIVED.
- TRANSMITTED means the radio sent it, with the evidence `iq_sent`, `radio_reported` or `simulated` in the
  `evidence` field. It does not mean delivered.
- Only ACKNOWLEDGED, which needs an ACK from the far station, claims delivery.

**Queue policy** (`core/messages.py`, `radio/txgate.py`):

- Order: priority first (`urgent` = 0, `normal` = 5), then age. Voice is never urgent.
- Capacity: at most `messaging.queue_limit` (200) text messages and `voice.queue_limit` (20) voice messages wait. A
  new one beyond that is refused with `queue_full` (429); queued messages are never dropped to make room.
- Expiry: a text message expires `messaging.ttl_s` (3600 s) after it was created, a voice message after
  `voice.ttl_s` (1800 s), whether held, waiting for arming or waiting for a budget. EXPIRED is final unless an
  operator retries it.
- Budgets (persisted in `tx_log`, so a restart does not reset them): `radio.max_tx_per_hour` (120) and
  `radio.max_airtime_s_per_hour` (360 s). Normal traffic stops at 90 % of either (`messaging.urgent_reserve` 0.1);
  the last 10 % is kept for urgent messages. A waiting message shows why: `budget`, `airtime_budget`,
  `budget_reserved`, `not_armed`, `arm_expired`, `tx_disabled`, `inhibited`, `device_not_ready`, `radio_unavailable`.
- Connectivity loss: while the radio is down, messages wait without using an attempt; the Telegram outbox keeps its
  order and expires after 6 h.
- Positions: an inbound position older than the station's current one never replaces it. A Telegram location answer
  that is still queued is marked EXPIRED ("superseded by a newer position") when a newer one is queued for the same
  chat and station, and expires after `location.lost_after_s` anyway.
- `GET /api/v1/status` → `queue.detail`: `depth`, `limit`, `urgent`, `held`, `waiting` (count per reason),
  `oldest_wait_s`, `ttl_s`, `expired_total`. An alert `queue_congested` is raised when the depth reaches half the
  limit or the oldest message has waited half its TTL.

**After a restart:**

- Messages that were QUEUED are `held`. They are not sent until an admin calls `POST /api/v1/messages/release`.
- A message that was TRANSMITTING when the gateway stopped becomes DELIVERY_UNKNOWN. It is never re-sent
  automatically: `confirm-sent` or `retry` is an operator decision.

**Voice.**

- `POST /api/v1/voice` takes a multipart form with the fields `station` and `audio`.
- The file may be any format ffmpeg reads, at most 30 s.
- It is converted to Codec 2 and an OGG preview of the *decoded* Codec 2 audio is made, so you hear what the far
  end hears.
- `GET /api/v1/voice/{id}/audio` returns OGG/Opus when there is one, otherwise WAV decoded from the Codec 2
  frames.
- After a restart, voice is never sent automatically.

**HD DATA (prototype).**

- Off by default (`[hddata] enabled`). While it is off, sending returns 409 `hddata_off`.
- `source = "simulator"` (default) needs `[radio] backend = "simulator"`: own simulated air, one simulated partner. Every burst asks the transmit gate, counts against its hourly limits and waits while an M17 transmission is queued or on air (`blocked: m17_turn`).
- `source = "dm32"` needs `[radio] backend = "dm32"`: **receive only** over the same serial connection. Everything that sends returns 409 `receive_only`; `receipts` is false. `radio.state`: `waiting`, `listening`, `no_answer`, `lost`, `unsupported`. Tested with the simulated DM32 only.
- Progress of a transfer: `percent`, `confirmed`/`frames`, `block`/`blocks`, `bytes_confirmed`, `rate_bps`. `receiving` lists objects that are partly here.
- Received positions and telemetry are also stored as usual, with `source` `hd-data/…` and telemetry path `hd_data`. Nothing of HD DATA goes to Telegram. `info.ingested` counts stored, duplicate and refused reports.
- Every `POST` that sends takes an optional `mcs` (1 sturdy, 2, 3 fast). States and their meaning: [HD DATA](../../../docs/hd-data/README.md#what-the-operator-sees).
- `DELIVERED` means that the other station checked and stored the object. `UNKNOWN` is final and nothing is repeated automatically.

**Positions.**

- Each position has a `status`: `valid` (age < 90 s), `stale` (< 180 s), `lost` or `missing`.
- A station with no fix has no `lat`/`lon` at all. 0,0 is never returned as a position.

**TX control.**

- `POST /api/v1/radio/arm` succeeds only if `[radio] tx_enabled = true` in the configuration file and the radio is
  not inhibited. Arming lasts `arm_timeout_s`, default 600 s.
- Arming is not kept across restarts. The TX inhibit is.
- A transmission that has not returned after its airtime + 10 s is reported failed; TX is disarmed and refused with
  `tx_stuck` until the driver call returns (alert `tx_stuck`).
- The simulator is always allowed: it never transmits RF.

## WebSocket `/api/v1/ws`

1. Connect, optionally with `?since=<seq>` to replay missed events from the in-memory ring of the last 2000.
2. The server sends `{"type":"hello","seq":N,"ts":...}` and then events
   `{"seq":N,"ts":...,"type":"...","data":{...}}`.
3. It sends a ping every 20 s.

**Slow clients.** Each client has a bounded queue of 1000. When it is full, the oldest events are dropped and
counted. The client should then reload state over REST.

### Event catalogue

| Type | Meaning |
|---|---|
| `status` | global status bar changed (radio, internet, telegram, alerts) |
| `radio.state` | radio backend connection / RX / TX / idle state |
| `radio.tx` | a transmission started or ended (kind, airtime, result) |
| `radio.rx` | a frame was received (kind, src, signal) |
| `radio.arm` | TX armed, disarmed or inhibited |
| `message.new` | a message was created or received |
| `message.state` | a message changed state |
| `station.update` | a station was created or its data changed |
| `position.new` | a new position (current or history) was stored |
| `voice.new` | a voice message was created or received |
| `voice.state` | a voice message changed state |
| `audio.live` | a call that can be heard live started or ended |
| `hddata.update` | an HD DATA transfer changed or an object arrived (prototype) |
| `telegram.state` | Telegram connectivity changed |
| `network.state` | Internet / interface state changed |
| `system.metrics` | periodic CPU / RAM / temperature / disk sample |
| `alert` | an alert was raised or cleared |
| `log` | a structured log record (warning and above) |
| `sim` | simulator scenario event |
