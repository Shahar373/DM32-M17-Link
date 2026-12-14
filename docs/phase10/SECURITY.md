<!-- SPDX-License-Identifier: MIT -->
# M17Link Gateway: security review (Phase 10, section 18)

Reviewer: the development session, over the code as committed on `claude/eloquent-meitner-ukhjdw`. Not an external
audit. Scope: the gateway (`gateway/`), its deployment (`gateway/deploy/`) and the SDK parts it uses.

## What is protected

1. **The transmitter.** Nothing goes on air without (a) a person's authorization in the gateway and (b) Host TX armed
   by the radio's operator on the radio. The gateway can ask the radio to show the question; it cannot arm it.
2. **The radio's contents.** No write on connection. The only write (quick reply restore) needs an admin, an explicit
   confirmation, the exact profile hash and the radio's hash from the preview, and is verified by reading back.
3. **Credentials.** API tokens and the Telegram bot token.
4. **The host.** The Pi and its network.

## Threats and controls

| Threat | Control | Where |
|---|---|---|
| Someone on the LAN uses the dashboard or API | binds to 127.0.0.1; another bind needs `allow_public_bind = true`; every API route but `/livez` needs a token | `config.py`, `web/server.py` |
| Remote access opens the gateway to the Internet | documented: SSH tunnel or `tailscale serve` (tailnet only, HTTPS); never `funnel`, never a port forward. Tailnet membership grants nothing without a token. | [RASPBERRY_PI_INSTALLATION.md](RASPBERRY_PI_INSTALLATION.md#6-remote-access-without-exposing-the-gateway) |
| A stolen database reveals tokens | tokens stored as PBKDF2-SHA256 (120 000 iterations, per-token salt) with a public prefix; shown once | `auth.py` |
| The bot token leaks | only in a 0600 file owned by the service user (else refused at start); never in config, database, logs, API answers or error text | `config.read_secret_file`, `telegram.BotApi` |
| A Telegram user who is not allowed sends commands | numeric ids only; unknown ids get one refusal per hour, every attempt audited; per-user rate limit; replayed updates ignored; the offset is persisted | `telegram.py` |
| A Telegram user (operator) makes the radio transmit | `/send` only queues; `/approve` is admin-only and only the gateway's authorization; the radio's operator still confirms | `telegram.py`, `core.py` |
| A restart or reconnect transmits old traffic | after a restart, in-flight messages need a new authorization; no auto-arm; **since Phase 10's stress run, a message is never handed to the radio unless the state machine allows SUBMITTED** (this closed a repeated-transmission bug after a reconnect) | `core.py` |
| Delivery claimed without evidence | DELIVERED only with a receipt for the wire id (stored in `delivery_receipts`); SENT only with the radio's TX report | `core.py` |
| Shell execution, firmware flashing, arbitrary radio writes through the API | no such route exists; the API has no file path input (uploads are bodies; names are sanitized; files are stored under generated ids) | `web/*`, `transfers.safe_name` |
| Raw serial access | the gateway holds the port exclusively (flock lock file + `exclusive=True`); there is no pass-through route | `radio.py` |
| Cross-site attacks on the dashboard | token in `sessionStorage` sent as a Bearer header (no cookies: no CSRF); strict CSP without inline script or style; `frame-ancestors 'none'`, `X-Frame-Options: DENY`; message text rendered as text | `web/static`, `web/server.py` |
| WebSocket token leak through URLs or logs | the token goes in the first WebSocket message, never in the URL | `web/server.py` |
| Large requests exhaust memory | bodies over 64 KiB refused **before** authentication (pure ASGI middleware, also for chunked bodies); uploads streamed with their own limits (8 MiB voice, 256 KiB files); queue limits answer 429 | `web/server.py`, `voice_routes.py` |
| SQL injection | every value is a bound parameter; the few interpolated identifiers come from code or a fixed whitelist | `db.py`, `core.py`, `web/server.py` |
| Corrupted input accepted silently | the M17 CRC and the APL checks for texts and files; VMSG CRC-32 for voice; the stress run's seeded bit flips found no corrupted text, file or voice accepted | `tools/gateway_stress.py` |
| A compromised gateway process damages the Pi | systemd: dedicated user, `NoNewPrivileges`, no capabilities, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`, only `ttyUSB*`/`ttyACM*` devices, native syscalls only, AF_UNIX/INET/INET6 only (`systemd-analyze security`: 3.2 OK) | `deploy/m17link-gateway.service` |
| Supply chain | no CDN; the dashboard is static files in the package; Python dependencies are well-known (FastAPI, uvicorn, pydantic, pyserial, numpy); `requirements.txt` has upper bounds | `requirements.txt` |

## Findings during this review (fixed)

| # | Finding | Severity | Fix |
|---|---|---|---|
| 1 | An authorized message that waited through a radio disconnect was transmitted again on every pump pass after the reconnect (the state change came after the hand-over and was refused) | **high** (repeated RF transmissions) | the transition is allowed and is checked before the hand-over; regression tests (`test_router.py`) |
| 2 | FastAPI read JSON bodies before the authentication dependency: an unauthenticated client could make the gateway buffer any size | medium (loopback by default) | `BodyLimit` middleware, test |
| 3 | WebSocket: an event and an incoming ping completing together dropped the event; a slow client lost events silently | low (dashboard consistency) | events never dropped once taken; overflow sends `resync`; tests |
| 4 | `/api/docs` loaded Swagger UI from a public CDN (and the CSP blocked it) | low | removed; the schema stays at `/api/v1/openapi.json` |
| 5 | CSP lacked `frame-ancestors`, `base-uri`, `form-action`, `object-src` | low | added |
| 6 | uvicorn re-raised SIGTERM after its shutdown, so the database and the radio link were not closed cleanly | low | own signal handling; test |

## Residual risks and recommendations

- **No TLS of its own.** Fine on loopback and through `tailscale serve` or an SSH tunnel; anything else needs a TLS
  proxy in front.
- **No Host header check.** A DNS-rebinding page could reach the unauthenticated `/livez` and the static files on
  127.0.0.1 (nothing else without a token). Acceptable; an allow-list of Host names would close it.
- **Tokens do not expire.** Revoke with `token revoke`; consider expiry in a later phase.
- **The Telegram production adapter has never talked to Telegram.** Review its first real run.
- **The real radio's KISS stack under the gateway's load is untested.**
- **One admin approves for everyone.** Each approval is audited. `/approve all` existed in Phase 10 and was removed in Phase 11 (docs/phase11/GATEWAY_DECISIONS.md, decision 1).
- **Backups contain the message history** (not tokens in clear). Treat them as personal data.
- The SD card is the single store: take backups off the Pi.
