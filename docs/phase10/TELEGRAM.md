<!-- SPDX-License-Identifier: MIT -->
# M17Link Gateway: Telegram

Status: **mock only.** No bot was created, no token was requested or used, no Telegram user was contacted, no
message left this computer. Everything below was exercised against `MockTelegramApi`, which never opens a socket.
The production adapter (`BotApi`, long polling over HTTPS with the standard library) is written and reviewed but has
**never run against the real Telegram service** (it is excluded from coverage for that reason).

## Two transports, one service

| Mode | Transport | Used by |
|---|---|---|
| `mock` (default) | `MockTelegramApi`: tests and the demo "type" as users (`user_says`), the bot's answers are kept in a list | tests, demo, dashboard simulation panel |
| `bot` | `BotApi`: `getUpdates` long poll (25 s), `sendMessage`; `allowed_updates = ["message"]` | a real deployment, after the steps below |

## Access

- **Numeric user ids only.** Usernames can change hands; they are never used for authorization.
- `admins` -> admin, `allowed_users` -> operator, `readonly` -> viewer. Anyone else: one short refusal per hour,
  every attempt audited (`telegram.refused`).
- Per-user rate limit (`rate_limit_per_min`, 20). Repeated `update_id`s are ignored; the offset is kept in the
  database, so a restart neither loses nor repeats updates.
- Being in a Telegram group (or on the same network) grants nothing: every command checks the sender's id.

## Commands

| Command | Role | |
|---|---|---|
| `/start`, `/help` | viewer | the command list (Hebrew or English by the user's language) |
| `/status`, `/health`, `/radio` | viewer | gateway and radio state |
| `/devices`, `/contacts`, `/lastheard` | viewer | stations heard, with when. Never "online". |
| `/inbox`, `/outbox`, `/queue`, `/history <CS>`, `/link <CS>` | viewer | |
| `/send <CALLSIGN> <text>` | operator | queues a radio message (waits for authorization) |
| a reply to a relayed radio message | operator | goes back to that station (waits for authorization) |
| `/cancel <id>` | operator | |
| `/approve <id>` | admin | the gateway's authorization, one message at a time (`/approve all` was removed in Phase 11, docs/phase11/GATEWAY_DECISIONS.md). The answer says that the radio's operator must still confirm Host TX on the radio. |

Simulated data is marked `(SIMULATION)` in every answer.

## Radio to Telegram

A text from a station goes to `notify_users` (default: the admins) and to any user mapped to that callsign
(`callsign_mappings`). During a Telegram outage it stays `QUEUED` with exponential backoff and is sent after it
(tested: `demo-check` "Telegram outage"). The writer of a Telegram message is told its outcome (DELIVERED, FAILED,
EXPIRED).

## The bot token

- Lives only in `telegram.token_file` (e.g. `/etc/m17link-gateway/telegram.token`), mode 0600, owned by the service
  user `m17gw`. Any group/other permission, or another owner, and the gateway refuses to start.
- Never in the configuration file, the database, a log line, an API answer or an error message (errors say
  `Telegram sendMessage: HTTP 401`, never the URL).

## Going live (for Shahar; not done in Phase 10)

1. Create a bot with @BotFather on your own account; keep the token private.
2. `sudo install -m 600 -o m17gw -g m17gw /dev/stdin /etc/m17link-gateway/telegram.token` and paste the token.
3. Find your numeric user id (e.g. from @userinfobot) and put it in `admins`.
4. `[telegram] enabled = true`, `mode = "bot"`, `token_file = ...`; `m17link-gateway check-config`; restart.
5. Send `/status` from your account. Expect `(SIMULATION)` while `radio.transport = "simulation"`.
6. Outbound network: only `api.telegram.org:443`. No inbound port is needed (long polling, no webhook).
