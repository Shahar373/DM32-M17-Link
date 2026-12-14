<!-- SPDX-License-Identifier: MIT -->
# Phase 10: known issues and limits

Nothing in Phase 10 ran on a physical radio, a real Telegram bot or a Raspberry Pi.

## Hardware-dependent (cannot be closed offline)

| # | Issue | Impact | Next step |
|---|---|---|---|
| H1 | The gateway has only talked to simulated radios (`peer_sim`, the real SDK and KISS code on both ends) | the real firmware's KISS behaviour under the gateway's load is unknown | Shahar: the radio on USB, `transport = "serial"`, receive-only first ([RASPBERRY_PI_INSTALLATION.md](RASPBERRY_PI_INSTALLATION.md#what-to-check-on-the-real-pi-for-shahar)) |
| H2 | No Raspberry Pi numbers | the performance report is x86 only | `tools/gateway_stress.py --quick` on the Pi |
| H3 | Voice messages never crossed a real radio link | air time is an estimate | one 5 s message between two radios into dummy loads |
| H4 | The radio's link quality and health come from its HTTP view (`view_url`, over PPP); untested against the real view | the Link Quality and Radio Health pages show simulated data only | connect the PPP view and compare with the radio's screen |
| H5 | Channel busy and RX activity are unavailable (decision 3.1: squelch is not M17 activity) | the dashboard shows "not available", never a guess | a firmware feature, if ever |

## Gateway behaviour worth knowing

| # | Behaviour | Why |
|---|---|---|
| B1 | A message being transmitted when the gateway stops (or the radio link drops) becomes **FAILED** ("retry by hand"), even if it may have gone out | the gateway cannot know; it never retries a transmission on its own. The stress run shows such messages sometimes did arrive. |
| B2 | A receipt that arrives while the gateway is down is lost: the message stays **AWAITING_ACK** and becomes **SENT** ("delivery not confirmed") after 300 s | delivery is never inferred |
| B3 | After a restart every pending radio message needs a new authorization | by design (no automatic transmission after a restart) |
| B4 | Quick replies live in the radio's RAM: gone at power-off; restoring a profile is a manual act | decision 3.2 |
| B5 | The SDK's outbox holds 32 messages per Messenger; the gateway sends one transmission at a time and queues the rest in its database (500) | no practical effect on the gateway; a station script must pace itself (the stress tool does) |
| B6 | The SDK's `webstatus` tool also defaults to port 8017 | run one of them on another port |

## Software limits (could be done later)

| # | Limit |
|---|---|
| S1 | The Telegram production adapter (`BotApi`) was written and reviewed but never talked to Telegram |
| S2 | No TLS in the gateway (loopback, SSH tunnel or `tailscale serve` provide it) |
| S3 | API tokens do not expire (revocation works) |
| S4 | No Host header allow-list (see [SECURITY.md](SECURITY.md)) |
| S5 | No microphone recording in the browser: upload a WAV (the Studio imports WAV too) |
| S6 | The dashboard reconnects every 2 s without backoff |
| S7 | A slow WebSocket client is covered by a unit test; in the stress run the kernel's socket buffers absorbed the backlog, so the resync path was not reached there |
| S8 | `ruff` line-length nits (lines of 121-126 characters) in a few gateway files; no errors |
| S9 | `fastapi.testclient` warns that `httpx` support is deprecated upstream (tests only) |
| S10 | Long-run memory: one real leak was fixed (an SDK id map), and the simulation's unbounded station logs are now capped. The gateway's own containers do not grow. A 10-minute stress run still shows RSS rising while caches and the simulation's caps fill; whether it levels off on a Pi over days is for a soak there ([PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md#memory-the-long-run-trend-and-what-it-was)) |
