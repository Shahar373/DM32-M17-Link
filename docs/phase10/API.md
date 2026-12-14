<!-- SPDX-License-Identifier: MIT -->
# M17Link Gateway: REST API and WebSocket

Base: `http://127.0.0.1:8017/api/v1` (loopback by default). OpenAPI schema: `GET /api/v1/openapi.json` (there is no
Swagger page: it would load scripts from a CDN). Every response that carries simulated data says
`"simulated": true`.

## Authentication

`Authorization: Bearer m17gw_<prefix>_<secret>`. Tokens are created with `m17link-gateway token create NAME ROLE`,
shown once, stored as PBKDF2-SHA256 (120 000 iterations, per-token salt). Roles: viewer < operator < admin
([GATEWAY.md](GATEWAY.md#roles)). Rate limit: `api.rate_limit_per_min` per token (429 with `Retry-After`).

Request bodies over 64 KiB are refused with 413 before authentication (the two upload routes stream and allow 8 MiB
for voice and 256 KiB for files).

## Errors

Always JSON: `{"error": {"code": "...", "message": "..."}}`.

| Status | code | When |
|---|---|---|
| 400 | `bad_request`, `loop` | an invalid request, a routing loop (a message relayed back to where it came from) |
| 401 | `unauthorized` | missing, unknown or revoked token |
| 403 | `forbidden` | the role is too low |
| 404 | `not_found` | |
| 409 | `conflict` | the state does not allow it (e.g. a DELIVERED message cannot be cancelled) |
| 409 | `not_armed` | ACKs for an incoming file need Host TX on the radio |
| 409 | `qr_refused` | a quick reply restore was refused (stale radio contents, a checksum mismatch, over the radio's limits) |
| 409 | `telegram_disabled`, `telegram_mock_off` | the Telegram channel (or its mock) is not on |
| 413 | `too_large` | body over the limit |
| 422 | `invalid_request`, `too_long`, `bad_callsign`, `empty`, `invalid_text`, `invalid_voice`, `confirm_required` | validation |
| 429 | `rate_limited`, `queue_full` | per-token rate, or the queue limits (nothing is dropped silently) |

## Endpoints

| Method and path | Role | Notes |
|---|---|---|
| `GET /livez` | none | `{"alive": bool}`, 503 when the pump is dead. Nothing else. |
| `GET /status` | viewer | gateway, health, radio, queue depth, today's counts, Telegram, last event seq |
| `GET /health` | viewer | pump, radio, host CPU/memory/disk/temperature, 120 telemetry rows |
| `GET /radio` | viewer | adapter state, radio health, radio events, connection history |
| `POST /radio/request-arm` | operator | shows the Host TX question on the radio. Never arms. |
| `GET /devices`, `GET /contacts`, `PUT /contacts/{cs}` | viewer, operator | stations heard (last heard, counts, link summary; never "online") |
| `GET /link/{cs}` | viewer | link quality for one station, with the evidence source |
| `GET /messages?state=&peer=&channel=&before=&limit=` | viewer | newest first, cursor `before` |
| `POST /messages` | operator | `{"to", "text", "channel": "radio"\|"telegram", "receipt", "priority", "ttl_s"}`; `Idempotency-Key` header: a repeat returns the first message with 200 |
| `GET /messages/{id}` | viewer | with attempts, receipts (evidence) and audit |
| `POST /messages/{id}/authorize` \| `cancel` \| `retry` | operator | authorize = the gateway's authorization only; the radio's operator still confirms Host TX |
| `GET /conversations`, `GET /queue` | viewer | |
| `GET /transfers`, `POST /transfers?to=&name=` (raw body) | viewer, operator | files up to 256 KiB |
| `POST /transfers/{id}/authorize` \| `cancel` \| `retry` | operator | retry resumes from the last bitmap |
| `GET /transfers/acks`, `POST /transfers/acks/send` | viewer, operator | ACKs for incoming files are transmissions too: 409 `not_armed` without Host TX |
| `GET /voice`, `GET /voice/estimate?codec=3200\|1600&seconds=` | viewer | |
| `POST /voice?to=&codec=` (WAV body), `POST /voice/synthetic?to=&codec=&seconds=&seed=` | operator | WAV up to 8 MiB and 60 s; any PCM WAV 8-48 kHz is converted to 8 kHz mono |
| `GET /voice/{id}/wav`, `GET /voice/{id}/vmsg` | viewer | decoded audio, the container |
| `GET /qr/profiles`, `GET /qr/profiles/{id}/export`, `GET /qr/radio`, `GET /qr/profiles/{id}/compare` | viewer | |
| `POST /qr/profiles`, `POST /qr/import`, `DELETE /qr/profiles/{id}`, `POST /qr/radio/save`, `POST /qr/profiles/{id}/restore` | admin | restore needs `confirm`, the profile's `expect_sha256` and the `radio_sha256` you compared against |
| `GET /metrics?callsign=&limit=` | viewer | link metrics rows (source: radio-lq or simulated) |
| `GET /events?kind=system\|radio\|connection\|audit` | viewer (audit: operator) | |
| `GET /telegram`, `GET /settings` | viewer | settings never include secrets |
| `POST /backup` | admin | a consistent copy in `data_dir/backups` |
| `/sim/...` | operator | only when the radio is simulated: station sends, operator confirm/decline, faults, streams, mock Telegram |

## WebSocket `/api/v1/ws`

1. Connect, then send within 5 s: `{"type": "auth", "token": "...", "since": <seq or omitted>}`. A bad token closes
   with 4401. The token is never in the URL.
2. The server answers `{"type": "hello", "user", "seq", "simulated"}`. With `since`, the events after it that are
   still in the ring (1000) follow; if some were already dropped, `{"type": "resync"}` comes first.
3. Then `{"type": "event", "seq", "event", "at", "t", "data"}` in seq order. Event names:
   `message.queued`, `message.state`, `message.submitted`, `message.delivered`, `message.failed`,
   `message.received`, `queue.updated`, `radio.status`, `device.heard`, `metrics.updated`, `transfer.progress`,
   `voice.received`, `gateway.health`.
4. A client that cannot keep up (500 events behind) gets `{"type": "resync"}` instead of a silent gap: reload the
   state with REST, then continue.
5. Send `ping` for `{"type": "pong", "seq"}`; the server sends `{"type": "ping"}` after 25 s of silence.

The stress run checks every event's seq on every client: no gaps without a resync
([PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md)).
