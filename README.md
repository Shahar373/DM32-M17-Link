# DM32-M17-Link

An open M17 digital voice, data and SDR research platform for the Baofeng DM-32UV, with an independent M17 decoder
in C, a desktop Studio, a CPS, an OnAir plugin and a Python SDK.

> **2026-12-22 · Field Preview 2.1 (release candidate, software only)** — Seven branches in one tested baseline: kept settings and safe channel deletion on the radio, a readiness dashboard and optional street maps in the gateway. Not on hardware yet. [Overview](docs/field-preview-2.1/README.md) · [feature matrix](docs/field-preview-2.1/FEATURE_MATRIX.md) · [מדריך למפעיל](docs/field-preview-2.1/OPERATOR_GUIDE_HE.md)
>
> **2026-12-15 · Phases 16.1–22A and 16.4 (software only)** — Firmware stack headroom and reproducible builds (16.1), application stabilization (16.2), **Messenger V2** with Chats and delivery states (19A, on in `m17link-experimental` only), research into persistent message storage (18A, not in any image), an offline **audio lab** for Codec 2 (22A), and encryption research (17A; **encryption implementation PAUSED**, **frequency hopping PAUSED**) are merged into `develop`. Phase 16.4 put the storage, messenger, audio-lab and Windows-launcher suites into CI. Nothing new was tested on hardware. [Status and defaults](STATUS.md) · [open integration requests](docs/development/INTEGRATION_REQUESTS.md) · [offline project dashboard](docs/development/PROJECT_DASHBOARD.html) · [what needs hardware](docs/release/HARDWARE_VALIDATION_MATRIX.md)
>
> **2026-12-15 · Phase 16 (software only)** — The parallel work of Phases 12.2–15 is merged into `develop`: the SDR receiver, the **Station Map**, the **Home Station** and the lean firmware profiles now work as one system, checked by 35 end-to-end scenarios on simulated radios, synthetic IQ and a mock Telegram. Nothing new was tested on hardware. `main` stays at the Phase 12.1 hardware-validated baseline. [Phase 16 report (Hebrew)](docs/phase16/REPORT_HE.md) · [documentation index](docs/INDEX.md) · [what still needs hardware](docs/phase16/HARDWARE_CHECKLIST.md)
>
> **2026-12-14 · Phase 12.1** — The operator verified two broadcast M17 SMS messages from a DM32 to a private Telegram chat via an RSP1A and SDRconnect on Windows. Both arrived once, including Hebrew. This test covers one direction. The Pi gateway, two-radio receipts and range still need validation.
>
> **Phase 12.2–12.4 (host, simulation and build only; nothing new on hardware)** — The radio can now record why an M17 message waited or ended BUSY (`view --section m17_csma`), and Messages names the reason in English and Hebrew. The SDR decoder no longer credits a packet to the previous station, and its counters separate noise candidates from validated messages. 100/100 synthetic messages pass byte-exact to a mock chat. Also new: a compact Telegram format, a secret-free diagnostics ZIP and new Windows launchers. [Report in Hebrew](docs/release/PHASE12_4_REPORT_HE.md)
>
> [Roadmap](ROADMAP.md) · [Status](STATUS.md) · [validation and test plan in Hebrew](docs/phase12/VALIDATION_AND_NEXT_HE.md)

## תקציר מנהלים (עברית)

**מה זה?** פלטפורמה פתוחה ל-M17 (קול ונתונים דיגיטליים) עבור מכשיר הקשר Baofeng DM-32UV, עם מפענח SDR עצמאי.

**מה אומת בבית** — שתי הודעות מתוך שתיים הגיעו מה־DM32 לטלגרם, כולל ״הכול תקין״ בעברית. [תוצאות ותוכנית בדיקות](docs/phase12/VALIDATION_AND_NEXT_HE.md).

**רכיבי המערכת**
- ספריית ליבה ב-C שכתבנו מאפס (רישיון MIT). היא מקודדת ומפענחת M17 לפי התקן 2.2.0.
  - עוברת את חבילת הבדיקות הרשמית: 969 מעברים, 0 כישלונות.
- ממשק KISS למחשב: לפי התקן הרשמי, ובנוסף הרחבת בקרה נפרדת עם גרסה.
  - כולל TNC מדומה שמריץ את המקודד והמפענח האמיתיים.
- קושחה: בסיס RadioFoundry (MIT), עם ענף ה-M17 של PR 1593.
  - פרופילי הבנייה נבנו עם המהדר האמיתי של המכשיר.
  - בפרופיל "מעבדה – קליטה בלבד" השידור חסום בארבע נקודות בקוד. בדקנו בקובץ הבינארי שפונקציית השידור ריקה.
- Studio (Qt) לניתוח אותות ו-CPS לתכנות ערוצים.
  - אין כתיבה למכשיר בלי אישור מפורש.
- תוסף ל-OnAir, ו-SDK בפייתון.
- מתאמי SDR: הקלטת SigMF בקליטה בלבד, והשמעה חוזרת של הקלטות.

**בהמשך** — אבחון כשלים, בדיקות מפענח לא מקוונות, שיתוף מיקום ומפת תחנות בהדמיה. בדיקות טווח נדחו.

**בטיחות:**
- ברירת המחדל היא ללא שידור.
- שידור באוויר-ים (airband) ובשידורי FM לעולם אינו מתאפשר.
- אין התחזות לאות קריאה אחרת, ואין שידור מוצפן מהמחשב.
- הפרויקט DM32-Trunking לא נגע ולא שונה.

## Components

| Component | Path | Status |
|---|---|---|
| **Core**: M17 PHY/FEC/frames, receiver, IQ front end, Codec 2 glue (C, MIT) | `core/` | HOST_VERIFIED, conformance 969/0 |
| **KISS**: M17 KISS v0.1 codec plus the M17Link control extension v1 (C and Python) | `host/kiss/`, `host/sdk/python/m17link/kiss.py` | HOST_VERIFIED |
| **TNC state machine** (portable C, for the firmware) | `firmware/host_interface/` | HOST_VERIFIED, linked in integration. Physical host path pending |
| **Firmware** (RadioFoundry plus PR 1593, overlay and profiles) | `firmware/` | Integration boot, identity and SMS verified on DM32. Other profiles require separate checks |
| **DM32 UI design simulator** | `tools/ui_mock/` | SIMULATION_VERIFIED |
| **Studio** (PySide6) plus CPS | `studio/`, `host/sdk/python/m17link/cps.py` | HOST_VERIFIED, offline/synthetic only |
| **Messenger V2** (Chats, threads, delivery states; overlay 0900) | `firmware/overlays/0900-*`, `firmware/rf_tree/` | IMPLEMENTED, BUILD_VERIFIED, SIMULATION_VERIFIED; on in `m17link-experimental` only; hardware NOT_VERIFIED |
| **Persistent storage research** (`m17s` record store, NOR simulator, backup analyzer) | `research/storage/`, `tools/storage-analysis/` | SIMULATION_VERIFIED; not in any firmware image |
| **Audio lab** (offline Codec 2 A/B, metrics, Windows launchers) | `tools/audio-lab/` | HOST_VERIFIED; Windows launchers checked in CI |
| **Encryption research** (AES-256-CTR, Phase 17A) | `research/phase17a/`, `docs/phase17a/` | DESIGN_ONLY; implementation PAUSED |
| **OnAir plugin** (ABI v1, RX only) | `plugins/onair/` | HOST_VERIFIED against a stand-in host, not loaded in OnAir |
| **Python SDK** and diagnostics | `host/sdk/python/`, `tools/diagnostics/` | HOST_VERIFIED |
| **SDR adapters** (SigMF replay; SoapySDR receive-only) | `adapters/` | replay HOST_VERIFIED; Soapy HARDWARE_UNVERIFIED |
| **M17Link Gateway** (radio <-> Telegram <-> web dashboard, store and forward, voice messages; Raspberry Pi 5) | `gateway/` | SIMULATION_VERIFIED; Pi, radio and Telegram UNVERIFIED |
| **SDR receiver** (Phase 12; receive only): an SDRplay RSP1A or RSP1B through SDRconnect (the active one, or by name or serial), SoapySDR or Pluto, then M17 SMS and VD decoding, then an optional private Telegram notification for allow-listed callsigns. Windows launchers in the package; field test: `docs/phase12/FIELD_TEST_TODAY_HE.md` | `sdr/` | RSP1A SMS to Telegram verified on Windows. Other live paths pending |
| **Station Map** (positions from `m17link.location.v1`, dedupe, freshness, consent, offline tiles, EN/HE) | `station_map/` | SIMULATION_VERIFIED |
| **Home Station** (Raspberry Pi receive-only dashboard: messages, forwarding state, stations and positions, backups) | `home_station/` | SIMULATION_VERIFIED; Pi UNVERIFIED |
| **Offline demo** of Gateway + Station Map + Home Station side by side | `tools/demo/launch_demo.py` (`.sh`, `.bat`) | HOST_VERIFIED (Linux) |

## Quick start (Linux)

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
```

```bash
ctest --test-dir build
```

```bash
tools/scripts/build_codec2.sh && python3 -m pytest -q tests/integration
```

```bash
python3 tools/diagnostics/m17kiss.py --sim selftest
```

```bash
python3 -m m17link_studio --demo
```

```bash
cd gateway && pip install -r requirements.txt && python3 -m m17link_gateway demo --scenario
```

(The gateway's offline demo: simulated radios, a mock Telegram, the dashboard on 127.0.0.1; see
[OFFLINE_SIMULATION.md](docs/phase10/OFFLINE_SIMULATION.md).) (Run the Studio command from `studio/`, with `host/sdk/python` on `PYTHONPATH`.) Full instructions, Windows and
firmware builds: [docs/development/BUILD_GUIDE.md](docs/development/BUILD_GUIDE.md).

## Documents

- [STATUS.md](STATUS.md): per-phase and per-component status labels
- Phase 11, radio experience and Hebrew: [baseline audit](docs/phase11/BASELINE_AUDIT.md),
  [splash](docs/phase11/BOOT_SPLASH.md), [Hebrew](docs/phase11/HEBREW_LOCALIZATION.md),
  [glossary](docs/phase11/HEBREW_GLOSSARY.md), [Home E](docs/phase11/HOME_SCREEN_DESIGN_E.md),
  [messaging](docs/phase11/MESSAGING_EXPERIENCE.md), [link quality](docs/phase11/LINK_QUALITY_UI.md),
  [DATA ONLY](docs/phase11/DATA_ONLY_RADIO_UI.md), [standalone data](docs/phase11/STANDALONE_DATA_ONLY_FEASIBILITY.md),
  [voice messages](docs/phase11/STANDALONE_VOICE_MESSAGES.md), [settings](docs/phase11/SETTINGS_PERSISTENCE.md),
  [gateway decisions](docs/phase11/GATEWAY_DECISIONS.md), [memory](docs/phase11/MEMORY_REPORT.md),
  [regression](docs/phase11/REGRESSION_REPORT.md), [known issues](docs/phase11/KNOWN_ISSUES.md),
  [handoff](docs/phase11/CHATGPT_HANDOFF.md), [Hebrew report](docs/release/PHASE11_REPORT_HE.md)
- Phase 10, the M17Link Gateway: [status](docs/phase10/STATUS.md), [architecture](docs/phase10/ARCHITECTURE.md),
  [operation](docs/phase10/GATEWAY.md), [API](docs/phase10/API.md), [dashboard](docs/phase10/WEB_DASHBOARD.md),
  [Telegram](docs/phase10/TELEGRAM.md), [voice messages](docs/phase10/VOICE_MESSAGES.md),
  [quick reply profiles](docs/phase10/QUICK_REPLY_PROFILES.md), [database](docs/phase10/DATABASE.md),
  [Raspberry Pi installation](docs/phase10/RASPBERRY_PI_INSTALLATION.md),
  [offline demo](docs/phase10/OFFLINE_SIMULATION.md), [performance](docs/phase10/PERFORMANCE_REPORT.md),
  [security](docs/phase10/SECURITY.md), [known issues](docs/phase10/KNOWN_ISSUES.md),
  [handoff](docs/phase10/CHATGPT_HANDOFF.md)
- Phase 9 integration: [docs/integration/PHASE9_STATUS.md](docs/integration/PHASE9_STATUS.md) (build matrix, API
  compatibility, memory, regression, known issues, hardware readiness, Windows kit)
- [ROADMAP.md](ROADMAP.md)
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- Architecture: [docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md)
- Hardware: [docs/hardware/HARDWARE_PROFILE.md](docs/hardware/HARDWARE_PROFILE.md)
- Protocol:
  - [docs/protocol/PROTOCOL_CAPABILITIES.md](docs/protocol/PROTOCOL_CAPABILITIES.md)
  - [docs/protocol/KISS_INTERFACE.md](docs/protocol/KISS_INTERFACE.md)
  - [docs/protocol/SDR_DECODER.md](docs/protocol/SDR_DECODER.md)
- Development:
  - [docs/development/UPSTREAM_AUDIT.md](docs/development/UPSTREAM_AUDIT.md)
  - [docs/development/BUILD_GUIDE.md](docs/development/BUILD_GUIDE.md)
  - [docs/development/ONAIR_INTEGRATION.md](docs/development/ONAIR_INTEGRATION.md)
  - [docs/development/TEST_REPORT.md](docs/development/TEST_REPORT.md)
- UI: [docs/ui-ux/UI_UX_SPEC.md](docs/ui-ux/UI_UX_SPEC.md)
- [docs/LICENSES.md](docs/LICENSES.md)

## Safety rules (summary)

1. The primary profiles `m17link-daily` and `m17link-experimental` are RX+TX. Local PTT works as normal on supported,
   authorized channels. Every protection is kept: band limits, power limits, busy-channel lockout, time-out,
   watchdog and runtime TX inhibit. Every host-originated transmission needs the local Remote TX permission
   ([TX_AUTHORIZATION.md](docs/architecture/TX_AUTHORIZATION.md)). The historical RX-only profiles
   (`daily-rx-only-novoice`, `lab-rx-only`) cannot key the transmitter. Hardware validation starts receive-only
   ([RXTX_OPERATOR_TEST_PLAN.md](docs/release/RXTX_OPERATOR_TEST_PLAN.md)).
2. No flashing, programming mode, radio-setting change or RF transmission without an explicit operator approval gate
   ([BUILD_GUIDE §5](docs/development/BUILD_GUIDE.md#5-hardware-gate)).
3. Airband (108–136 MHz) and broadcast FM (65–108 MHz) are receive-only everywhere: firmware, UI, CPS and SDK.
4. Host-initiated TX:
   - is disarmed at power-up
   - needs a local confirmation on the radio (only the radio's own keys can give it)
   - must use the radio's own callsign as the source
   - is never encrypted
   - is bounded by watchdogs and a maximum duration
5. There is no interception of private communications, no encryption bypass and no impersonation.

License: MIT (see [LICENSE](LICENSE) and [docs/LICENSES.md](docs/LICENSES.md)).
