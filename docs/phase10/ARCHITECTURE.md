<!-- SPDX-License-Identifier: MIT -->
# M17Link Gateway: architecture

Status: Phase 10, **SIMULATION_VERIFIED and HOST_VERIFIED**. Nothing here has run against a physical radio or a
real Telegram bot. See [STATUS.md](STATUS.md).

## What it is

A headless service for a Raspberry Pi 5 (any Linux machine works) that owns one M17Link radio over USB serial and
relays text, files and voice messages between that radio, a Telegram bot and a local web dashboard. It keeps every
message in SQLite (store and forward), and it never transmits without a person's authorization plus the radio
operator's Host TX confirmation on the radio itself.

```
                 +-------------------------------- m17link-gateway (one process) ---------------------------------+
 DM-32UV  USB    |  RadioAdapter ---- KissClient/Messenger (SDK)        TelegramService ---- BotApi | MockTelegram |
 (KISS) <------> |  exclusive serial, reconnect,     ^                      roles, rate limit, dedup, /commands      |
                 |  arm request only                 |                                   ^                         |
                 |        |                          |                                   |                         |
                 |        v                          |                                   |                         |
                 |   GatewayCore: router, state machine, store and forward, TTL, dedup, audit  <---------------+   |
                 |        |       ^            |                                                               |   |
                 |        v       |            v                                                               |   |
                 |   SQLite (WAL) |        EventBus (seq, ring 1000) ---> WebSocket /api/v1/ws                  |   |
                 |        ^       |                                                                            |   |
                 |   TransferService (APL files)  VoiceService (Codec 2 + VMSG)  QuickReplyProfiles  LinkQuality |   |
                 |        ^                                                                                    |   |
                 |   FastAPI REST /api/v1 + static dashboard (no CDN) on 127.0.0.1:8017 ---------------------------+   |
                 +-------------------------------------------------------------------------------------------------+
```

## Threads and loops

| Part | Where it runs | Notes |
|---|---|---|
| Pump (`GatewayCore._run`) | one thread, every 20 ms | simulation tick, radio, services, radio queue, expiry, telemetry, retention. Holds `core.lock` per pass. |
| HTTP and WebSocket | uvicorn asyncio loop (main thread) | REST handlers are sync and run in the thread pool; the WebSocket reads the EventBus through an asyncio queue. |
| Telegram polling | one thread (bot mode only) | long poll; the mock is driven by the pump. |
| systemd watchdog | one thread | `WATCHDOG=1` every 10 s only while the pump is alive. |

The pump is the only writer of radio state. API handlers take `core.lock` for anything that touches the radio or the
simulation.

## Message life cycle

`CREATED -> QUEUED -> [WAITING_FOR_RADIO | WAITING_FOR_AUTHORIZATION] -> SUBMITTED -> TRANSMITTING -> SENT ->
AWAITING_ACK -> DELIVERED`, with `FAILED`, `EXPIRED`, `CANCELLED` as ends and `RECEIVED` for inbound. The table
`TRANSITIONS` in `core.py` is the only authority; any other change is refused (and since Phase 10's stress run, the
check happens **before** a message is handed to the radio, so a refused change can never cause a transmission).

Evidence rules:
- `SENT` needs the radio's own report of the transmission (tx_bursts advanced).
- `DELIVERED` needs a receipt from the far station for the wire id. It is never inferred.
- A station is "heard" when it was heard; nothing marks it "online".

## Authorization (two independent gates)

1. **The gateway's authorization**: a person (admin or operator, dashboard, API or Telegram `/approve`) authorizes
   one transmission. Stored with who and when, audited.
2. **The radio's Host TX**: only the radio's operator, on the radio's keys, can arm Host TX. The gateway can only
   *ask* (`request-arm` shows the question on the radio). It never arms the radio.

After a restart nothing is transmitted automatically: messages that were in flight need a new authorization.
`authorization.mode = "simulated-auto"` exists only with the simulated radio (the demo and tests).

## Store and forward

Every accepted message is a row in `messages` plus a row in `message_queue` while it waits. The radio sends one
transmission at a time, highest priority first, then oldest. Limits: `queue_limit` (500) and
`per_destination_limit` (50) answer 429 when full; nothing is dropped silently. Each message has a TTL
(`default_ttl_s`, 24 h): past it, `EXPIRED`. Telegram delivery has its own queue with backoff during outages.

## Files and voice

Files use the SDK's application layer (APL): fragments, a bitmap of what arrived, selective resend, resume on
retry. Voice messages are Codec 2 (3200 default, 1600 optional) in a VMSG container (24-byte header, CRC-32) sent as
an APL file. See [VOICE_MESSAGES.md](VOICE_MESSAGES.md).

## Packages

| Path | Role |
|---|---|
| `gateway/m17link_gateway/` | the service (core, radio, db, telegram, transfers, voice, qr_profiles, linkq, monitor, auth, web) |
| `gateway/m17link_gateway/web/static/` | the dashboard (vanilla JS, no CDN, he/en, RTL) |
| `gateway/deploy/` | systemd unit and install/upgrade/backup/uninstall scripts |
| `host/sdk/python/m17link/` | the SDK the gateway reuses (Messenger, KISS, APL, peer_sim, voice_msg, quick_replies) |
| `tools/gateway_stress.py` | the reliability and stress run |
| `tests/gateway/` | the gateway's tests |
