# System architecture (Phase 16)

How the parts fit together after the Phase 16 integration. Internals of each part: [ARCHITECTURE.md](ARCHITECTURE.md)
(core, KISS, Studio), [RASPBERRY_PI_GATEWAY.md](RASPBERRY_PI_GATEWAY.md), [docs/station-map/](../station-map/),
[docs/home-station/](../home-station/). Data paths: [DATA_FLOW.md](DATA_FLOW.md). Status per component:
[COMPONENT_MATRIX.md](COMPONENT_MATRIX.md).

```
  ┌──────────── DM-32UV radio (RadioFoundry PR 1593 + M17Link overlay; profiles in firmware/profiles.md) ───────────┐
  │ UI (EN/HE) · Messenger (SMS, VD text, receipts, location v1) · TX gate (inhibit, band, TOT, operator action)     │
  │ GPS (location sharing OFF after every reboot) · host link (UART0 KISS / debug) · optional PPP + HTTP (lean-net)  │
  └────────────┬───────────────────────────────────── RF (M17 4FSK) ───────────────────────────────┬────────────────┘
               │ serial (USB cable)                                                                │
  ┌────────────▼──────────────────────┐                                         ┌──────────────────▼─────────────────┐
  │ M17Link Gateway  (Pi 5, :8017)    │                                         │ SDR receiver (receive-only)        │
  │ FastAPI + SQLite (schema v4)      │                                         │ RSP1A/RSP1B via SDRconnect,        │
  │ store and forward, TX authorization│                                        │ SoapySDR, Pluto; synthetic source  │
  │ Telegram (bot) ◀▶ mock in tests   │                                         │ decoder → session log (JSONL)      │
  │ REST + WebSocket, tokens, allow-list│                                       │ → optional private Telegram notice │
  └────────────┬──────────────────────┘                                         └─────┬──────────────────┬───────────┘
               │ REST (viewer token, cursor pagination)              session folders │   location JSONL │
  ┌────────────▼────────────────────────────────────────────────────────────────────▼─┐   (location_v1)  │
  │ Home Station (Pi, :8020)  receive-only dashboard; SQLite schema v2                 │                  │
  │ messages, forwarding state, stations + positions, receiver status, backups, disk   │                  │
  │ link (not iframe) ─────────────────────────────────────────────────┐               │                  │
  └────────────────────────────────────────────────────────────────────┼───────────────┘                  │
                                                                       ▼                                  ▼
                                          ┌─────────────────────────────────────────────────────────────────────────┐
                                          │ Station Map (:8417)  m17link.location.v1 engine, dedupe, freshness,     │
                                          │ consent, offline tiles (MBTiles), Hebrew/English, link back to Home     │
                                          └─────────────────────────────────────────────────────────────────────────┘
  Desktop: Studio (Qt) + CPS + SDK (Python) + OnAir plugin, over KISS/serial; Studio can embed the Station Map
  (adapters/studio.py) and push contact positions dated by their report.
```

## Principles that hold across components

1. **Receive by default.** Only the radio transmits, and only after an operator action. The gateway can queue a
   message for the radio but it needs an explicit authorization. The SDR receiver and the Home Station never
   transmit; the Home Station's gateway token must be a viewer token.
2. **Independent applications.** Each app has its own process, port, database and configuration. They talk over
   loopback HTTP or files and keep working when another is down (s11–s13, s33). The demo launcher
   (`tools/demo/launch_demo.py`) starts all three side by side.
3. **Versioned contracts.** VD protocol (`docs/protocol/M17LINK_VD.md`), `m17link.location.v1`, the session-log
   events, the gateway REST API. See [PROTOCOL_COMPATIBILITY.md](PROTOCOL_COMPATIBILITY.md).
4. **Honest data.** Every record carries its label (LIVE, SIMULATED, SYNTHETIC, REPLAY). A position carries its
   receive time and, if known, its fix time; consumers never show it fresher than that.
5. **Local first.** No cloud service is required. Telegram is optional and off unless configured. Maps work
   offline from local tiles.
6. **One device, one owner.** A shared device lock (`m17link/devlock.py`) keeps the SDR worker, `m17link_sdr run`
   and the gateway's serial transport from opening the same receiver or radio twice.
