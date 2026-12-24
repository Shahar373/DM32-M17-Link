<!-- SPDX-License-Identifier: MIT -->
# FP3.1 architecture

2026-12-24. Design only. Existing paths are in [BASELINE_AUDIT.md](BASELINE_AUDIT.md); interfaces in [SHARED_CONTRACTS.md](SHARED_CONTRACTS.md).

## Shape

```
 Radio A (handheld) ◀──── RF ────▶ Radio B (base) ── CH340 / UART0 (data line = PTT line) ── Pi 5 "oldsdr"
   standalone                        standalone                                              vehicle gateway (vgw) :8480
                                                                                             ├ messages, voice, HD, Telegram
 Windows PC: M17Link Studio ── CH340 to one radio (lease)                                    ├ updater agent (new, S1)
             │                                                                               ├ RF lab store (new, S6)
             └── HTTPS over Tailscale ────────────────────────────────────────────────────▶  └ web UI (React)
 optional: SDRplay RSP1B, receive only (Pi or Windows)
```

The radios never depend on the right half (PD-02).

## Decisions

| # | Decision | Reason |
|---|---|---|
| A-1 | **The vehicle gateway `gateway/vgw` is the only target for new gateway features.** The Phase 10 gateway (`gateway/m17link_gateway`, port 8017) is frozen; `vgw` keeps importing its transport and message helpers. | Two gateways exist. Studio, Home Station and the Windows launcher still point at Phase 10; S2 moves Studio. |
| A-2 | **Domain logic lives in Python, once.** Codeplug model, validation, diff, update state machine and metric model are in the SDK (`m17link`, `m17link/domain/`) or a package both sides import. The web UI calls the API; it does not re-implement rules. | PD-03 |
| A-3 | Serial ownership is the existing `devlock`, plus an explicit hand-over ([C3](SHARED_CONTRACTS.md#c3-serial-port-ownership-and-leases--fp31lease-v1)). | No new lock system. |
| A-4 | New API code goes in router modules (`vgw/api/routers/<area>.py`); new web screens in `frontend/src/features/<area>/`. S4 owns the shell and mounts them. | `api/__init__.py` (1,263 lines, one `create_app`) and the shell are the conflict hotspots. |
| A-5 | Production firmware makes no automatic link-mode decision in FP3.1. | PD milestones. |

## Desktop and web technology

Evaluated what is in the repository:

| Part | Today |
|---|---|
| Studio | Python + PySide6 (Qt Widgets), 16 modules, no web view |
| Web | React 18, TypeScript, Vite, Tailwind, Leaflet; `en` and `he` catalogs with the same 762 keys; RTL support; PWA |
| API | FastAPI (vgw) |
| Windows delivery | batch files that build a venv; no installer |

| Option | For | Against |
|---|---|---|
| 1. Keep building native Qt screens beside the web app | no new runtime | every screen twice; breaks PD-03 |
| 2. **Studio = PySide6 shell that shows the web app in QtWebEngine, with a local Python service for serial, flash and files** (recommended) | one UI, one set of rules; no new language or framework; PySide6 is already a dependency | QtWebEngine makes the download much larger; the local service needs the same authentication; the React build becomes a Windows build step |
| 3. New desktop framework (Electron, Tauri) | familiar web packaging | new toolchain and language for serial and flash work; not justified |

**Recommendation: option 2.** S2 starts with a spike that proves QtWebEngine loads the built app offline with Hebrew RTL on Windows,
measures package size, and only then commits to it. No new dependency is added before that result. Existing native views stay
until their replacement works.

The two interface levels (PD-10) are one application with a per-user `level` = `normal` | `engineering`. The level hides screens;
**it grants nothing**. Permissions come from the role (C15) and the radio's own checks.

## Gateway operations

- **Role:** C5. Automatic role on the host side only until firmware supports it.
- **Priority and cancel:** C6. The line is half-duplex with the PTT on it; see its stated limit.
- **Recovery:** after any restart, TX is disarmed, held messages wait for release (existing behaviour), `DELIVERY_UNKNOWN` is never resent.
- **Updater on the Pi:** a separate process that takes the lease; the gateway never flashes inside its own process.

## Ownership transitions

```
GATEWAY_OWNS ─release(purpose)─▶ STOPPING ─stop confirmed─▶ FREE ─acquire─▶ UPDATER|CPS_OWNS ─release─▶ FREE ─resume─▶ GATEWAY_OWNS
                                   └ stop unconfirmed ─▶ GATEWAY_OWNS (refused)
UPDATER_OWNS ─process dies─▶ FREE (lock released by OS) + job state UNKNOWN: the gateway does NOT resume by itself
```

## Other documents

[UPDATE_ARCHITECTURE.md](UPDATE_ARCHITECTURE.md) · [RF_LAB_ARCHITECTURE.md](RF_LAB_ARCHITECTURE.md) ·
[HEBREW_UX.md](HEBREW_UX.md) · [ADAPTIVE_RESEARCH.md](ADAPTIVE_RESEARCH.md) · [RESOURCE_BUDGET.md](RESOURCE_BUDGET.md)
