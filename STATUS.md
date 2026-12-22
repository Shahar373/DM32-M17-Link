# Status

Last updated: 2026-12-17. RC1 is on the operator's radio, and the first over-the-air messages went both ways
through Telegram (operator-reported, [results](docs/phase27a/OPERATOR_HARDWARE_RESULTS.md)). The offline preflight
kit is merged (PR #21, `2e0f68a`). Real-device stage B is pending. New bug
[KI-14](docs/phase27a/HEBREW_NOTIFICATION_BUG.md). Earlier, 2026-12-16 (Phase 27A): Preview 1 RC1, integration of
Phases 22C, 25B and 26A, stabilization and the hardware evaluation package
([docs/phase27a](docs/phase27a/EXECUTIVE_SUMMARY.md)).

`main` is unchanged at the Phase 12.1 hardware-validated baseline `5be7a85`. Everything below this line that is not
marked HARDWARE_VERIFIED was checked on a host, in a simulator or with synthetic data only. Central open items:
[docs/development/INTEGRATION_REQUESTS.md](docs/development/INTEGRATION_REQUESTS.md) · offline overview:
[docs/development/PROJECT_DASHBOARD.html](docs/development/PROJECT_DASHBOARD.html).

**Status words** (used in this file, the README, the roadmap and the dashboard):
IMPLEMENTED (code exists) · BUILD_VERIFIED (builds for the radio, sizes and stack checked) · HOST_VERIFIED (unit or
integration tests on a PC) · SIMULATION_VERIFIED (UI or radio simulator, synthetic data) · HARDWARE_VERIFIED (run by
the operator on the real equipment) · NOT_VERIFIED · DESIGN_ONLY (documents, no product code) · PAUSED (stopped by
decision; not active).

## Branch `feature/fp21-dm32-gateway-readiness` (2026-12-22): DM32 gateway readiness (FP2.1)

A transmission with an unknown outcome is now `DELIVERY_UNKNOWN` and never repeated; a message the radio never got no
longer stays in the SDK to leave later; a radio set to another callsign cannot transmit; `GET /api/v1/readiness`,
read-only `preflight`, DM32 profile, unit and [bring-up guide](gateway/docs/hardware/DM32_BRINGUP.md). HOST and
SIMULATION (firmware C harness included); **the DM32 cable path is NOT_VERIFIED on hardware**. Operator-reported
(2026-12-22, no files): the RSP1B receive gateway runs on the Pi with live SMS, voice, GPS and DT1.

## Branch `integration/vehicle-gateway-rsp1b` (2026-12-22): receive-only RSP1B gateway

New vehicle-gateway backend `rsp1b` (SMS, voice 3200 / 1600, location, filtered Telegram forwarding) and
`m17link_sdr record-voice`: HOST_VERIFIED with SYNTHETIC IQ and mock Telegram. On this Pi and off the air:
**NOT_VERIFIED**. HARDWARE_VERIFIED (operator, standalone receiver only, not this backend): DM32 → RSP1B →
`m17link_sdr` → Telegram SMS. Guide: [RSP1B_RX_ONLY.md](gateway/docs/hardware/RSP1B_RX_ONLY.md).

## Phases since Phase 16

| Phase | Scope | Status | Report |
|---|---|---|---|
| 16 | Integration of Phases 12.2–15 into `develop` | HOST_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED | [docs/phase16](docs/phase16/HANDOFF.md) |
| 16.1 | Firmware stabilization: stack headroom (overlay 0600), `m17_stack` view, RAM −600 B, reproducible builds | BUILD_VERIFIED, HOST_VERIFIED; hardware NOT_VERIFIED | [docs/phase16-1](docs/phase16-1/HANDOFF.md) |
| 16.2 | Application stabilization: Studio as entry point, token grace period, retention, Windows launchers, endurance | HOST_VERIFIED, SIMULATION_VERIFIED; Pi and Windows PC NOT_VERIFIED | [docs/phase16-2](docs/phase16-2/HANDOFF.md) |
| 16.4 | CI consolidation: storage, messenger, audio lab and Windows lab jobs; V2 budget and menu audit; this status | HOST_VERIFIED (CI) | [INTEGRATION_REQUESTS.md](docs/development/INTEGRATION_REQUESTS.md) |
| 17A | Security research: AES-256-CTR libraries, KATs, sizes, legal and key-management review | DESIGN_ONLY (research); **encryption implementation PAUSED** | [docs/phase17a](docs/phase17a/HANDOFF.md) |
| 18A | Persistent storage research: flash ownership, `m17s` record store, NOR simulator, backup analyzer | SIMULATION_VERIFIED (store), BUILD_VERIFIED (C-SKY size); **not in any firmware image** | [docs/phase18a](docs/phase18a/HANDOFF.md) |
| 19A | Messenger V2 (Chats, threads, delivery states, search, filters) | IMPLEMENTED, BUILD_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED | [docs/phase19a](docs/phase19a/HANDOFF.md) |
| 22A | Offline audio lab and Codec 2 audit | HOST_VERIFIED (full mode: 133 tests, self-test 13/13); Windows launchers checked in CI (Phase 16.4) | [docs/phase22a](docs/phase22a/HANDOFF.md) |
| 18B | Storage contract (m17a), messenger and voice persistence simulator, flash investigation, endurance | SIMULATION_VERIFIED (full 500k campaign PASS in Phase 25.1, one seed); **not in any firmware image** | [docs/phase18b](docs/phase18b/HANDOFF.md) |
| 19B | Messenger V2: Everyone grouping, Hebrew search, quick replies, storage adapter (simulation) | BUILD_VERIFIED, SIMULATION_VERIFIED (133 flows); experimental only; hardware NOT_VERIFIED | [docs/phase19b](docs/phase19b/HANDOFF.md) |
| 22B | Audio Test (self-listen) diagnostic module, simulator, limiter and 1600 studies | HOST_VERIFIED (207 tests, selftest 13/13); **not in any profile** | [docs/phase22b](docs/phase22b/HANDOFF.md) |
| 25A | Home design E.3 (`CONFIG_M17LINK_HOME=6`) | BUILD_VERIFIED, SIMULATION_VERIFIED; **no profile selects it** | [docs/phase25a](docs/phase25a/HANDOFF.md) |
| 25.1 | Integration of 18B/19B/22B/25A; fixes; one storage contract m17a@1.1; combined Lean + E.3 + V2 evaluation (within budget, reproducible) | BUILD_VERIFIED, HOST_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED | [docs/phase25-1](docs/phase25-1/HANDOFF.md) |
| RC2 FP2 | Field Preview 2: firmware and modem fixes integrated, profile `m17link-preview-rc2-fp2`, offline lab kit tooling | HOST_VERIFIED, SIMULATION_VERIFIED, BUILD_VERIFIED; hardware NOT_VERIFIED | [docs/field-preview-2](docs/field-preview-2/README.md) |
| FP2.1 | Channel deletion, kept preferences, report diagnostics; profile `m17link-preview-rc2-fp21` | HOST_VERIFIED, SIMULATION_VERIFIED, BUILD_VERIFIED; hardware NOT_VERIFIED | [docs/field-preview-2/FP2_1.md](docs/field-preview-2/FP2_1.md) |
| 22C | Audio Test (meter, recordings in the original, 3200 and 1600 modes, playback, statistics; never transmits) | HOST_VERIFIED, BUILD_VERIFIED, SIMULATION_VERIFIED; only in `m17link-preview` (level 3); hardware NOT_VERIFIED | [docs/phase22c](docs/phase22c/HANDOFF.md) |
| 25B | Preview 1 UI: `m17link-preview` (Lean + E.3 + Messenger V2 + M17 screen + boot screen A) | BUILD_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED | [docs/phase25b](docs/phase25b/HANDOFF.md) |
| 26A | Device diagnostics (debug-link sections 50–53, Device info, read-only PC collector) | HOST_VERIFIED, SYNTHETIC; level 2 only in `m17link-preview`; hardware NOT_VERIFIED | [docs/phase26a](docs/phase26a/HANDOFF.md) |
| 27A | Preview 1 RC1: #16–#18 merged, Audio Test and Device info on the M17 screen, RC1 profile, floors, CI, stability campaigns, evaluation package, Phase 27B plan | BUILD_VERIFIED (reproducible), HOST_VERIFIED, SIMULATION_VERIFIED. Hardware, operator-reported (2026-12-17): install, boot, M17 packet TX/RX, Hebrew inbox, Telegram both ways (proof of concept). Bug KI-14. Kit stage B pending; the rest of the 27B plan NOT_VERIFIED | [docs/phase27a](docs/phase27a/HANDOFF.md) |
| RC2.1 | Handheld experience and diagnostics: 8-entry main menu, per-station Link Quality, per-message reception metadata, Diagnostics, Gateway/PC homes (profile `m17link-preview-rc21`, overlay 1690) | IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED | [docs/rc2-1](docs/rc2-1/README.md) |
| RC2.3 C3 | Gateway receive side of Directed Location D1 / Device Telemetry DT1 / Location v1 (SDR and DM32 KISS hooks, schema 6, field-handheld card, mock alerts); branch `integration/rc23-gateway-c3` | IMPLEMENTED, HOST_VERIFIED, SIMULATION_VERIFIED (firmware-generated packets); hardware NOT_VERIFIED | [docs/rc2-3/PHASE_C3.md](docs/rc2-3/PHASE_C3.md) |
| RC2.3 C4 | Gateway return telemetry offline: C3 fixes (D1 history bounds, one v1 source rule, alert state across restarts), read-only Gateway position (configured / simulated GNSS), GWS1 status codec (Python + C decoder, VD type 10 proposal), simulated return path, Peer page status rows (profile `m17link-rc23-c4`, overlay 1698); branch `integration/rc23-gateway-c4` | IMPLEMENTED, HOST_VERIFIED, SIMULATION_VERIFIED; no TX path; hardware NOT_VERIFIED | [docs/rc2-3/PHASE_C4.md](docs/rc2-3/PHASE_C4.md) |
| RC2.3 C4B | Production return telemetry: GWS1 / D1 / DT1 to the one field handheld through the production scheduler, TX gate, shared budget and both backends (SDR IQ buffer, DM32 KISS); firmware receive chain run as host code; overlay 1699 fixes one-frame packets lost to a false end marker (this profile only, other profiles still have it); branch `integration/rc23-gateway-c4b` | IMPLEMENTED, HOST_VERIFIED, SIMULATION_VERIFIED; OFF by default; hardware NOT_VERIFIED | [docs/rc2-3/PHASE_C4B.md](docs/rc2-3/PHASE_C4B.md) |
| RC2.3 C4C | The false end-marker fix in every M17 packet profile (overlay 1700, no feature switch); the receiver regression runs in CI; branch `integration/rc23-rx-quality-c5` | IMPLEMENTED, HOST_VERIFIED (SYNTHETIC); hardware NOT_VERIFIED; a rarer loss from a false packet sync stays open | [docs/rc2-3/PHASE_C4C.md](docs/rc2-3/PHASE_C4C.md) |
| RC2.3 C5 | Receive event ids: a DM32 level is tied to exactly the packet it measured (KISS capability bit 14, RX_META `EXT_ID`), stored with its basis and age, and returned in DT1; anything ambiguous is unknown; branch `integration/rc23-rx-quality-c5` | IMPLEMENTED, HOST_VERIFIED (SYNTHETIC levels); level calibration and hardware NOT_VERIFIED | [docs/rc2-3/PHASE_C5.md](docs/rc2-3/PHASE_C5.md) |
| 24 | Frequency hopping | **PAUSED**; not designed, not implemented | [ROADMAP.md](ROADMAP.md) |

## Session 4: DATA ONLY and bidirectional voice (2026-12-18, branch `feature/data-only-voice`)

Product decision: **no stored voice on the handheld**. New, additive, host-side only (`datavoice/`, `tests/datavoice`,
`docs/data-only-voice`): streaming voice bridge (Telegram <-> M17), bounded playout model, offline harness paths A-F,
bounded C application layer on the existing APL/DATA ONLY wire, routing and transfer-state model, Pi validation package.
HOST_VERIFIED and SIMULATION_VERIFIED; **nothing is HARDWARE_VERIFIED** (no DM32 voice to or from the Gateway has been
tested), nothing is linked into a firmware image, and the Pi package is PI_VERIFIED only after the operator runs it.
The real Gateway voice adapter (PR #23 tree) and the PR #40 reliable-messaging contract are exercised in simulation only;
the C layer is compiled for the firmware CPU (C-SKY ck803s) but not linked. Readiness per RC2-core / RC2-next / Gateway / Pi:
[INTEGRATION_READINESS](docs/data-only-voice/INTEGRATION_READINESS.md).
Report: [docs/data-only-voice/REPORT_HE.md](docs/data-only-voice/REPORT_HE.md) · [HANDOFF](docs/data-only-voice/HANDOFF.md).

## What is on by default

| Feature | Default | Where it is available | Status |
|---|---|---|---|
| Messenger V2 (Chats) | **On only in `m17link-experimental`**; off in lean, lean-net, integration and the daily profiles (`CONFIG_M17LINK_MSG_V2`, regression test `tests/memory/test_profile_feature_switches.py`) | firmware overlay 0900 | BUILD_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED |
| Persistent message storage (Phases 18A, 18B; contract m17a@1.1 since Phase 25.1) | **Off: not in any image.** Research code in `research/storage`, messenger adapter in `tools/messenger-simulator/storage_adapter`; no write to the radio's flash | host simulator only | SIMULATION_VERIFIED; physical area not allocated (IR-18A-2 / IR-18B-2) |
| Home design E.3 (Phase 25A) | **Only in `m17link-preview`** (`CONFIG_M17LINK_HOME=6`); no other profile | Preview | BUILD_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED |
| Audio Test / self-listen (Phases 22B, 22C) | **Only in `m17link-preview`** (level 3, 8192 B pool; Phase 27A); off in every other profile | M17 screen row 8 | HOST_VERIFIED, SIMULATION_VERIFIED, BUILD_VERIFIED; hardware NOT_VERIFIED |
| Device diagnostics (Phase 26A) | **Only in `m17link-preview`** (level 2; Phase 27A); off elsewhere | M17 screen row 9, debug link, PC collector | HOST_VERIFIED, SYNTHETIC; hardware NOT_VERIFIED |
| Audio lab | A PC tool (`tools/audio-lab`), offline, local only; never part of the firmware | Windows and Linux | HOST_VERIFIED |
| Radio Codec 2 backend | c2fx 3200 in every voice profile; c2x1600 (`CONFIG_M17LINK_C2_1600`) in the M17Link profiles (lean, lean-net, integration, experimental, m17link-daily), not in `daily` | firmware | BUILD_VERIFIED; the decoders HOST_VERIFIED in the audio lab; voice on the radio NOT_VERIFIED in these phases; c2fx 3200 table licence question open (Phase 22A) |
| Home Station | Optional Pi/PC application, off until started (`home_station/`) | Pi, PC | HOST_VERIFIED; Pi NOT_VERIFIED |
| Station Map | Optional application, off until started (`station_map/`) | Pi, PC | HOST_VERIFIED; Pi NOT_VERIFIED |
| Gateway | Optional Pi application, off until started; Telegram only with the owner's own bot | Pi | HOST_VERIFIED; Pi NOT_VERIFIED |
| Encryption | **PAUSED.** Not implemented, not in any image | – | DESIGN_ONLY |
| Frequency hopping | **PAUSED.** Not implemented | – | – |

## Firmware sizes (Phase 25.1 integration commit `6a1d20e`, BUILD_VERIFIED)

Measured with `tools/phase25_1/eval_matrix.py` on a pristine pinned tree ([BUILD_MATRIX.md](docs/phase25-1/BUILD_MATRIX.md));
develop before the integration (`9aab6e6`) in brackets.

| Profile | Flash (B) | RAM (B) | UI task stack free (B) |
|---|---|---|---|
| m17link-lean (preferred daily, pending hardware) | 643,784 (643,596) | 164,584 | 640 |
| m17link-lean-net | 671,344 (671,156) | 172,648 | 640 |
| m17link-integration | 759,968 (759,784) | 184,448 | 640 |
| m17link-experimental (Messenger V2 on) | 782,932 (780,708) | 185,184 (185,168) | 628 |
| daily | 684,224 (684,104) | 183,640 | 640 |
| *evaluation D: lean + E.3 + V2 (not a profile)* | *669,864* | *165,320* | *640* |

## Continuous integration (Phase 16.4, extended in Phase 25.1)

Required checks on `develop` are unchanged (linux, gateway, firmware, memory-and-docs, apps 3.11 and 3.12). New
jobs: `storage` (ASan/UBSan CTest, bounded synthetic recovery campaign, `tests/storage`), `messenger-ui` (the 44
Chats flows in the pinned simulator tree, a missing tree is a failure, menu audit with `#`), `audio-lab` (full mode:
reference and native backends, skips fail; reduced mode reported), `windows-labs` (audio lab and backup analyzer
launchers from a path with a space and Hebrew letters, offline wheelhouse, read-only synthetic backup). Weekly:
`storage-endurance` (the full seed-18 campaign). No firmware or codec binary is uploaded. Phase 25.1 added: the E.3
tests (a missing simulator fails), the 19B flow floor 133, the combined Lean + E.3 + V2 build held to the lean floors
and reserves, a fuzz run of the audio diagnostic module under ASan/UBSan, a case-collision check, and staleness
checks for the project dashboard and the Phase 25.1 reports ([CI_REPORT](docs/phase25-1/CI_REPORT.md)).

## Needs physical testing

Everything in [docs/release/HARDWARE_VALIDATION_MATRIX.md](docs/release/HARDWARE_VALIDATION_MATRIX.md) marked NOT
VERIFIED, in particular: the lean image on a DM32, Messenger V2 on the radio's screen and keys, two-radio delivery
receipts, the stack margins at run time (`m17_stack`), the Pi applications for 24 hours, the Windows launchers on an
end user's PC, and the audio lab against recordings from the radio. Storage needs an owner-approved flash area first.

---

Previous status (Phase 16):

Last updated (then): 2026-12-15 (Phase 16: integration and stabilization; software only), branch `integration/phase-16`
→ `develop`.

**Phase 16 (software only; nothing new on hardware).** The four Phase 12–15 session branches are merged into one
tree (`develop`), with `main` kept at the Phase 12.1 hardware-validated baseline `5be7a85`.
Report: [docs/phase16/REPORT_HE.md](docs/phase16/REPORT_HE.md) · checklist:
[docs/phase16/MASTER_CHECKLIST.md](docs/phase16/MASTER_CHECKLIST.md) · hardware still to do:
[docs/phase16/HARDWARE_CHECKLIST.md](docs/phase16/HARDWARE_CHECKLIST.md).

| Component | Software (Phase 16) | Hardware |
|---|---|---|
| Firmware `m17link-integration` | 20/20 profiles build, 0 warnings; reproducible; stack gate | Phase 12.1 baseline only |
| Firmware `m17link-lean` (preferred daily, pending hardware) | 642,520 B flash (71.30 %), 164,632 B RAM (77.86 %) | NOT VERIFIED |
| Firmware `m17link-lean-net` (optional, 1 TCP connection) | 670,080 B / 172,688 B | NOT VERIFIED |
| Location fixes (sharing off after reboot, −1..0 sign, no stale or manual-as-GPS) | unit tests | NOT VERIFIED |
| Gateway (IR-1..4, schema v4) | 99 tests | NOT VERIFIED |
| SDR receiver (location, status file, device lock) | tests + CI on Windows | RSP1A SMS path PASS (12.1) |
| Station Map | 145 tests | NOT VERIFIED |
| Home Station (IR-5..9, positions) | 143 tests | NOT VERIFIED on a Pi |
| End-to-end | 35 scenarios (`tests/system`) | – |
| Performance | x86 scale 1–1000 stations; 60 min endurance; no leak found | Pi NOT VERIFIED |

---

Previous status (Phase 12.2–12.4):

Last updated (then): 2026-12-14 (Phase 12.2–12.4, host, simulation and build), branch `claude/eloquent-meitner-ukhjdw`.

**HARDWARE_VERIFIED for one path.** The operator installed integration `8636788` and verified readback and runtime SHA-256. With an empty session override, stored, applied and Messenger identities matched. Two of two broadcast SMS messages reached Telegram via Windows and RSP1A, including Hebrew. [Evidence and next tests](docs/phase12/VALIDATION_AND_NEXT_HE.md) · [Roadmap](ROADMAP.md). Field work deferred.

**Phase 12.2–12.4: channel access diagnostics, reasons in Messages, SDR decoder audit, offline campaigns (host,
simulation and build verified; nothing new on hardware).** Report: [docs/release/PHASE12_4_REPORT_HE.md](docs/release/PHASE12_4_REPORT_HE.md);
handoff: [docs/phase12/CHATGPT_HANDOFF_12_4.md](docs/phase12/CHATGPT_HANDOFF_12_4.md).
- 12.2 firmware: a per-request CSMA record (`view --section m17_csma`, `tools/diagnostics/m17_packet_report.py`, read
  only) that counts which condition made each channel sample busy; channel access itself unchanged. Messages names
  why a send failed (15 reasons) in the toast, Sent list and detail, EN and HE, and says broadcasts get no receipt.
  SIMULATION_VERIFIED in uiSim at 240x320; a Hebrew toast that was cut off since Phase 11 now fits.
- 12.3 SDR: a packet whose own LSF was lost was credited to the previous station (fixed, 4 regression tests).
  Candidate and validated counters are separate; the field counters (15 syncs, 4 CRC failures, 3 1600 frames) are
  explained as noise candidates, not lost messages ([audit](docs/phase12/SDR_DECODER_AUDIT.md)).
- 12.4: 100/100 SYNTHETIC messages byte-exact at the decoder and in the offline mock chat; impairment sweeps; 60
  simulated minutes of noise with no message; 15 recovery scenarios; Telegram COMPACT format (DETAILED stays the
  default); a diagnostics ZIP without secrets; `TEST_CAMPAIGN`, `OPEN_SESSION_LOGS`, `EXPORT_DIAGNOSTICS` launchers;
  Studio SDR monitor shows candidates apart from validated counts.
- BUILD_VERIFIED at a6470c2: all profiles, 0 warnings; integration 758,560 B flash (+6,756) / 184,504 B RAM (+304),
  SHA-256 `141da7a2…`; UI task 416 B free (was 392; experimental 404; gate 384); other stacks unchanged; preflight
  passes. [Hashes and reproduction](docs/phase12/PERFORMANCE_REPORT_12_4.md).
- Tests: pytest 615 passed / 46 skipped (gateway suite needs FastAPI, not installed here); CTest 13/13;
  RadioFoundry host suites at a6470c2 (fresh worktree): `make`, `make run-ui`, `make run` all exit 0, 0 warnings.
- Upstream: RadioFoundry main moved 21 commits, PR 1593 none; pin unchanged ([review](docs/phase12/UPSTREAM_REVIEW_12_4.md)).
- BLOCKED_BY_HARDWARE: reading the CSMA record after a real VHF BUSY needs an image with the diagnostics on the radio
  (the operator's decision); the radio still runs the Phase 12.1 baseline 84ef3207….

**Phase 12.1: on-radio Messages refused a valid callsign (fixed, Messenger verified on DM32, physical host TNC pending).**
The Messages and the host TNC read the empty session callsign instead of the one in force (Settings record). Both now
use `m17link_own_station()`; validation and TX guards unchanged; new read-only `m17link.id.*` debug keys; regression
test `m17lStationTest` on the real radio core. Integration image 751,804 B flash (+672 B), RAM unchanged. Details:
[docs/phase12/CALLSIGN_FIX_12_1.md](docs/phase12/CALLSIGN_FIX_12_1.md).

**Phase 12: live SDR receiver and Telegram bridge (receive only, RSP1A SMS verified live).**
Details: [docs/phase12/](docs/phase12/), report [docs/release/PHASE12_REPORT_HE.md](docs/release/PHASE12_REPORT_HE.md).
- `sdr/`: IQ from an SDRplay RSP1A or RSP1B through SDRconnect (WebSocket API 1.0.3; the active receiver by
  default, or one chosen by name or serial; capabilities read from the device; reconnects after a loss), SoapySDR (sdrplay, plutosdr, RX only), a SigMF
  file or a synthetic scene; M17 SMS, VD RAW and VD in Codec 2 1600 streams decoded with CRC, UTF-8 and duplicate
  checks; staged status NO_DEVICE ... PACKET_VALID; per-session events.jsonl, messages.csv and summary.json.
- Telegram: receive-only forwarding of LIVE messages from allow-listed callsigns to one private chat; synthetic and
  replayed messages never reach a real chat; token in a user-only file, never in arguments, logs or reports.
- Studio "SDR monitor (RX)" tab with spectrum, waterfall, LNA/antenna control and bounded SigMF recording; the OnAir
  plugin now shows VD messages; campaign (TEST 001-100) analysis, a 9-case IQ regression dataset and a benchmark.
- HOST_VERIFIED on SYNTHETIC IQ; WINDOWS_CI_VERIFIED (offline test, tests/sdr, dataset, bench); the OnAir plugin
  CROSS_COMPILED. RSP1A and Telegram verified with SDRconnect API 1.0.4. RSP1B, Pluto, VD and device switching remain open.
- Nothing transmits: no TX path, no acknowledgements, no radio configuration changes.

**Phase 11 firmware on the radio (operator-reported, 2026-12-14).** `m17link-integration` at `b07c0f6` (application
SHA256 `38735cd8...38bb`) was previously installed on the operator's DM32: readback verified, bootloader and codec unchanged; boot
splash, Home, Hebrew menus and input, quick replies, local messaging UI, DebugLink and both Codec 2 golden CRCs pass.
Runtime: UI stack 724 B free (static estimate 392 B), heap 6776 B, watchdog max gap 2396 of 4000 ms, no crash. The later SMS test used Phase 12.1. Details: [docs/phase11/OPERATOR_HARDWARE_VALIDATION.md](docs/phase11/OPERATOR_HARDWARE_VALIDATION.md).

**Phase 11: radio experience, Hebrew UI and standalone messaging (host, simulation and build verified; no hardware).**
Details: [docs/phase11/](docs/phase11/), visual review
[docs/development/ui-previews/phase11/RADIO_UI_REVIEW.html](docs/development/ui-previews/phase11/RADIO_UI_REVIEW.html).
- SIMULATION_VERIFIED: minimal splash (0303); Hebrew for 1325 of 1325 applicable keys of m17link-integration (0304,
  0307); conversations, threads, "awaiting receipt" / "delivery unknown", RAM draft, two-step Delete, Discard and
  quick-reply Restore (0305); Home E in m17link-experimental; link-quality age per station.
- HOST_VERIFIED: the brief's 20 bidi sentences against UAX #9; voice message store (`m17l_vmsg`, 43 checks) and
  settings record (`m17l_settings`, 40 checks, power cuts at every byte), both host-only and kept out of every image
  by a build check.
- Gateway: `/approve all` removed; the ten gateway decisions recorded (GATEWAY_DECISIONS.md).
- BUILD_VERIFIED: 7 profiles, zero warnings; integration 751,132 B flash / 184,200 B RAM (+168 B RAM, all
  `CONFIG_M17LINK_MSG_UX`); daily, c1a-ramfft, msg-long and rx-only unchanged; UI task 392 B free (target 384,
  now a CI gate); a fresh tree with the overlays gives byte-identical images.
- Nothing was HARDWARE_VERIFIED in this phase itself; the operator has since verified the image on the radio (above).

**Phase 10: the M17Link Gateway (host and simulation verified; no radio, no Pi, no real Telegram).**
Details: [docs/phase10/STATUS.md](docs/phase10/STATUS.md).
- A headless gateway for a Raspberry Pi 5 (`gateway/`): radio <-> Telegram <-> web dashboard, store and forward in
  SQLite, two-gate transmission authorization (a person in the gateway, Host TX on the radio), file transfers, Codec
  2 voice messages, quick reply profiles with manual restore and read-back, REST API, WebSocket, a 13-page he/en
  dashboard without CDN, systemd deployment, an 11-scenario offline demo and a stress run.
- Found and fixed by its own testing: a repeated transmission after a radio reconnect, WebSocket event loss, large
  unauthenticated bodies, an unclean SIGTERM.
- Firmware: qsync state `.data -> .bss` (flash only, RAM unchanged); SCALED note on the LQ screen (0302). The Phase 9
  candidate and its hashes are unchanged.
- Next operator action: still part A of the Phase 9 hardware readiness, then the gateway on the Pi in simulation.


**Phase 9: full integration and stabilization (host, simulation and build verified; no hardware operation).**
Details: [docs/integration/PHASE9_STATUS.md](docs/integration/PHASE9_STATUS.md).
- **One integration branch** holds the shared baseline `8d7c583` and Sessions 1 (`aec3eab`), 2 (`95d3310`) and 3
  (`c081445`); the mirror `claude/gifted-dirac-wcmwbj` was not merged twice; no Session 4 branch exists. Conflicts
  and the six known issues are resolved ([CONFLICT_RESOLUTION.md](docs/integration/CONFLICT_RESOLUTION.md)).
- **Fixed:** S2-B stream/packet result misattribution (TNC status extension v3); quick reply ids lost by the UI's
  delete/reorder (saved image refused); link quality frozen after 65535 frames (now halved, SCALED flag); the
  hard-coded 80-byte UI limit; a silently dropped receipt on long texts; colliding test module names.
- **New:** QR_GET/QR_SET quick reply sync (capability bit 9, volatile, read back); host TX state on the radio
  (overlay 0300); profile `m17link-integration` (home D, English default, Hebrew selectable, keypad A; daily
  unchanged); simulator-code map check; read-only firmware identification and the Windows validation kit.
- **Builds:** 7 profiles BUILD_VERIFIED, zero warnings, two identical builds; daily 678,776 B flash / 183,536 B RAM;
  every task fits the static stack check (UI 392 B free, msg-long 332 B)
  ([BUILD_MATRIX.md](docs/integration/BUILD_MATRIX.md), [MEMORY_REPORT.md](docs/integration/MEMORY_REPORT.md)).
- **Regression:** CTest 11/11 (also under ASan/UBSan), the full pytest suite, RadioFoundry host suite, uiSim, Hebrew
  differential, Codec 2 golden, conformance and fault injection
  ([REGRESSION_REPORT.md](docs/integration/REGRESSION_REPORT.md)). The campaign discrepancy was an uncommitted tree.
- **Not solved:** Codec 2 1600 timing on the radio (BLOCKED on part B). c2fx licence open: no image is published.
- **Next operator action:** part A of [HARDWARE_READINESS.md](docs/integration/HARDWARE_READINESS.md), the read-only
  identification of the firmware now on the radio (`windows\A_identify.bat COM4`).

**Alpha 0.2** is the hardware-validation candidate for the operator's DM-32UV (DM32.NRF.01.049, RF Rev. A) and is
**not install-ready** ([ALPHA_0.2.md](docs/release/ALPHA_0.2.md)); it supersedes Alpha 0.1, whose install and
recovery steps were wrong for this radio. CI builds it as the `M17Link-alpha-0.2` artifact. Software and hardware
gates are kept apart in [READINESS_MATRIX.md](docs/release/READINESS_MATRIX.md); results from DM32-Trunking on the
same radio are labelled HISTORICALLY_VERIFIED (other firmware) and pass no M17Link gate. Hardware gates G0, HW0–HW9
and the TX gates H1/H2 are open. Next operator action: G0 (Windows validation and the offline preflight), then HW0
(read-only identification).

**Phase 7: integration closure, first operational candidate (host and build verified only; stopped before any
physical hardware operation).**
- **`m17link-daily` is the candidate.**
  - RX+TX, with runtime TX inhibit and every protection; native Codec 2 3200/1600; Messages, Link test, Health,
    networking.
  - The receive-only **Band scope is now in daily but off at every power-on**. Only the radio's own keys switch it
    on, until power-off. `m17link-experimental` differs only in that default.
  - 659,576 B flash (73.20 %), 181,616 B RAM (85.89 %).
  - Phase 7 tested commit `cfffec6`: daily sha256 `ae0c5284…14c79dcf3`, experimental `010e4c47…2b31e1c1`
    (full values in [TEST_REPORT.md](docs/development/TEST_REPORT.md)).
  - Static stack free: UI 428 B, host 968 B, radio 680 B, audio 1,620 B.
  - BUILD_VERIFIED, HARDWARE_UNVERIFIED.
- **End-to-end test** ([E2E_VOICE_DATA.md](docs/development/E2E_VOICE_DATA.md)):
  - path: firmware apps → native 1600 voice+data → modulation → synthetic IQ (AWGN) → our own demodulator plus
    SP5WWP's independent decoders → voice and messages;
  - both directions, lost and corrupt frames, fragmentation, duplicates, receipts, a full queue;
  - 38 checks, 0 failures, at CNR 30/15/10 dB; voice bits identical with and without data.
  - SIMULATION_VERIFIED; no real RF interoperability is claimed.
- **Studio Messenger is a live client** over the KISS SDK and the VD protocol: connection and recovery, incoming
  events, history, outgoing queue, explicit operator submit, delivery states, contacts, progress, offline
  simulation. The radio-side TX authorization is unchanged
  ([MESSENGER.md §6](docs/architecture/MESSENGER.md#6-studio-as-a-live-client-phase-7)).
- **Storage** ([STORAGE.md](docs/architecture/STORAGE.md)):
  - a log-structured store with wear levelling, power-cut recovery (2,487 cuts, none lost both images), schema
    migration and a foreign-data guard;
  - a RadioFoundry adapter that stays **disabled**: the DM-32UV map has no free area, and none is assumed;
  - Studio history: checksum, a backup copy, migration.
- **Resource and concurrency audit** ([RESOURCE_CONCURRENCY_AUDIT.md](docs/development/RESOURCE_CONCURRENCY_AUDIT.md)):
  - one race fixed (the health snapshot flag);
  - the health screen split, so the UI and host stack margins grew;
  - new runtime counters: per-task stack high-water marks and queue high-water marks.
- **Operator tools**:
  - `firmware/scripts/wsl_build_kit.sh`: pinned-commit build, SHA-256, stack check, offline preflight, relink kit,
    export. Never flashes.
  - `tools/diagnostics/c1a_report.py`: the C1a/C2–C4 pass/fail page.
- **Licensing unchanged:** the c2fx table licence is unresolved. No firmware binary is published, `install_ready`
  stays false, and the relink kit still reproduces the image bit for bit.
- **Next operator action:** build with the kit at the tested commit `cfffec6` on your PC and compare the SHA-256
  (no radio involved). Then, each with your approval, the NRF-049 backups, R1–R2 receive-only with TX inhibit on,
  then **C1a** (codec bench, no RF), with the report tool.
- Hebrew report: [PHASE7_REPORT_HE.md](docs/release/PHASE7_REPORT_HE.md).

**Phase 6: one RX+TX firmware line and standalone communication (host and build verified only).**
- **Primary image `m17link-daily`**: RX+TX with runtime TX inhibit and every protection, native Codec 2 1600 and
  3200 on the radio, no DMR Tier III trunking. `m17link-experimental` is the same plus the receive-only Band scope
  (no trunking either). There is no RX-only primary image any more; the historical profiles (`daily-rx-only-novoice`
  for Alpha 0.1/0.2, the `-5b` profiles) stay buildable. Sizes: daily 655,884 B flash (72.79 %), 181,088 B RAM
  (85.64 %); experimental 658,860 B / 181,576 B; every task fits the stack check
  ([firmware/profiles.md](firmware/profiles.md)). BUILD_VERIFIED, HARDWARE_UNVERIFIED.
- **Standalone voice+data** (overlay 0006): a versioned application protocol in the 1600 data half (text,
  opt-in position, battery, status, telemetry, IDs, fragmentation, CRC, duplicate filter, optional receipt) with a
  real source and sink on the radio; data never delays voice ([M17LINK_VD.md](docs/protocol/M17LINK_VD.md),
  [STANDALONE_VOICE_DATA.md](docs/architecture/STANDALONE_VOICE_DATA.md)).
- **Messages** (inbox, sent, stations, compose, quick replies, delivery state, unread count, notifications), **Link
  test** (BERT, sequence numbers, PER, BER, RSSI, goodput, RTT, frequency error, audio continuity; reports from the
  SDK), **Radio health** (debug link `m17link` view, HTTP, Studio, CSV/JSONL logs on the host) and **Band scope**
  (experimental). Overview: [STANDALONE_APPS.md](docs/architecture/STANDALONE_APPS.md). IMPLEMENTED,
  HOST_VERIFIED, SIMULATION_VERIFIED (27 `uiSimApps` flows, screenshots in `docs/ui-ux/firmware/m17a_*.png`).
- The firmware never keys by itself. Receipts and reports ride on the operator's own 1600 voice TX; the link-test
  echo responder needs local confirmation, is time- and count-limited and goes through the same TX guard.
  Messages are kept in RAM only until a flash area is proven safe ([MESSENGER.md](docs/architecture/MESSENGER.md)).
- **Licensing**: LGPL relink kit generator and exact Windows/WSL build steps
  ([LGPL_RELINK_KIT.md](docs/development/LGPL_RELINK_KIT.md), [WSL_BUILD.md](docs/development/WSL_BUILD.md)). No
  licence clearance is claimed; no firmware binary is published; `install_ready` stays false.
- **Codec 2 1600 timing on the radio is unmeasured.** No more ARM-proxy optimisation: the next step is the on-radio
  bench C1a ([RXTX_OPERATOR_TEST_PLAN.md](docs/release/RXTX_OPERATOR_TEST_PLAN.md)).
- **Next operator action**: R0 (build and preflight on the PC), G0/HW0, then receive-only steps on `m17link-daily`
  with runtime TX inhibit on. Any transmission is a separately approved step into a dummy load.
- Alpha 0.2 (RX-only host package and its operator kit) is unchanged and stays available for testing.

**Status labels:**
- **IMPLEMENTED**: the code exists.
- **HOST_VERIFIED**: automated tests ran on a PC and passed.
- **SIMULATION_VERIFIED**: verified in a simulator or with synthetic signals.
- **BUILD_VERIFIED**: compiled for the target, and size and stack were measured.
- **HARDWARE_UNVERIFIED**: never run on the radio or an SDR.
- **HARDWARE_VERIFIED**: measured on real equipment. Applies only to the named path and hardware.
- **BLOCKED**: waiting on something named.

> **Nothing was flashed or transmitted.** A host or simulation pass is never hardware verification.

## Historical phase matrix (original numbering and results)

| # | Phase | Status | Evidence / blocker |
|---|---|---|---|
| 0 | Repository and upstream audit | **HOST_VERIFIED** | [UPSTREAM_AUDIT](docs/development/UPSTREAM_AUDIT.md). SHAs pinned in `upstream/README.md` and `firmware/upstream.lock`; licenses read from each LICENSE file |
| 1 | Reproducible RadioFoundry baseline build and resource analysis | **BUILD_VERIFIED** | Toolchain fetched by digest; 5 profiles built; [firmware/profiles.md](firmware/profiles.md). RadioFoundry host suite on our overlay tree: 314 programs, 1,392,821 checks, 0 failures |
| 2 | Independent M17 reference and conformance harness | **HOST_VERIFIED** | Official m17-conformance f11283b: 969 pass, 0 fail, 17 info |
| 3 | Host-side packet and stream decoding | **HOST_VERIFIED** | test_core (1233 checks), test_pipeline |
| 4 | Synthetic IQ generation and offline SDR decoding | **SIMULATION_VERIFIED** | `m17link gen`, SigMF, replay adapter, sweep in `tests/simulation/sweep_results.md`. Live RSP1A SMS subsequently verified. Real IQ replay pending |
| 5 | Codec 2 integration and voice decoding | **HOST_VERIFIED** | Codec 2 c7d739e via dlopen; 3200 and 1600 round trips in test_pipeline |
| 6 | Firmware M17 capability and KISS host interface | **BUILD_VERIFIED** (firmware), HOST_VERIFIED, HARDWARE_UNVERIFIED | M17 KISS TNC integrated into RadioFoundry PR 1593 by overlay 0002 (`CONFIG_M17LINK_KISS`, in the `daily*` profiles): RX streams and packets to the host, host packet TX only after local arming. Phase 3: host data streams and host-encoded voice+data (1600) TX through the same TX gate, TOT and 10.5 s cap; Codec 2 1600 is relayed to the host, not played on the radio (c2fx is 3200 only). Images link and pass the stack check; firmware-tree host tests pass |
| 7 | Firmware UI/UX and simulator | **SIMULATION_VERIFIED** | Design simulator: 22 screens × 2 themes, 51 tests. Firmware UI: Tools > M17 host link and the "Host TX?" question (default No) in RadioFoundry's UI, 14 `uiSim` checks in `run-ui` (Phase 3: the page shows the serial port's protocol and host stream counters), screenshots in `docs/ui-ux/firmware/`. The 22-scenario mapping is in [FIRMWARE_UI.md](docs/ui-ux/FIRMWARE_UI.md) |
| 8 | M17Link Studio | **HOST_VERIFIED** | PySide6 app with nine tabs (Phase 3: SDR research, Communication, Networking, full CPS with backup/restore), 15 tests offscreen; UI responsiveness under load p95 61 ms; gallery in `docs/ui-ux/studio/` |
| 9 | OnAir plugin | **HOST_VERIFIED** (stand-in host) | ABI v1 header verified byte-identical across OnAir v4.3.0, v5.1 and HEAD. Reproducible `.onairplugin` with Linux and Windows libraries; [ONAIR.md](docs/install/ONAIR.md). **Not loaded in real OnAir yet** |
| 10 | Hardware validation, DM32 + RSP1B | **BLOCKED** (operator) | Operator kit ready ([OPERATOR_VALIDATION.md](docs/release/OPERATOR_VALIDATION.md), [READINESS_KIT.md](docs/hardware/READINESS_KIT.md)): gates HW0–HW8, first image `daily-rx-only-novoice`. Needs the operator's approval to flash |
| 11 | Bidirectional lab validation with PLUTO | **BLOCKED** (operator) | Needs licensed operator, dummy load or attenuated cable, own frequency |
| 12 | Reliable application-layer communication | **SIMULATION_VERIFIED**; on air BLOCKED (on 10) | SDK application-layer protocol (fragments, ACK/NACK, resume, CRC-32) and IPv4/UDP over M17 packets, simulation only. 24 simulated hours: 0 failed, 0 mismatches; packet goodput 4,238 bit/s, application goodput 3,163 bit/s (simulated, not on air) |
| 13 | Second DM32 interoperability | **BLOCKED** | Only one DM32 exists |
| 14 | Android and future | not started | |

## Components

The tables retain earlier baseline results. See the dated update at the top for the integration build and RSP1A test.

| Component | Label(s) | Notes |
|---|---|---|
| `core/` M17 PHY, FEC, frames, receiver | HOST_VERIFIED | Conformance 969/0; ASan/UBSan clean |
| `core/` IQ front end | SIMULATION_VERIFIED | Synthetic 240 kS/s and 1.92 MS/s, ±3 kHz offsets |
| `host/kiss` + Python KISS/SDK | HOST_VERIFIED | 13,841 C checks (fuzz included), 18 Python tests |
| `host/sdk/.../tnc_sim.py` | SIMULATION_VERIFIED | Clearly labelled SIMULATION in GET_INFO capabilities |
| `firmware/host_interface/m17_tnc.c`, `m17link_port.c` | HOST_VERIFIED, BUILD_VERIFIED | 37 + 52 checks; compiled into the `daily*` images through overlay 0002 |
| Firmware profiles | BUILD_VERIFIED, HARDWARE_UNVERIFIED | Primary `m17link-daily` 72.79 % flash / 85.64 % RAM, `m17link-experimental` 73.12 % / 85.87 %; historical `daily-rx-only-novoice` 60.78 % / 78.02 % (target ≤ 90 % met). See [profiles.md](firmware/profiles.md), [RESOURCE_REPORT.md](firmware/RESOURCE_REPORT.md) |
| `lab-rx-only` TX lock-out | BUILD_VERIFIED | Board `tx` is 4 bytes (`movi r0,0; rts`) in the binary; `pa_select` and `key_tx` are eliminated |
| FM, DMR Tier II, airband RX, broadcast RX, networking stack preservation | HOST_VERIFIED (upstream host tests), HARDWARE_UNVERIFIED | Every profile keeps them; [REGRESSION.md](docs/development/REGRESSION.md) |
| UI design simulator | SIMULATION_VERIFIED | |
| Studio + CPS | HOST_VERIFIED | `write_to_radio` is gated and not implemented (raises) |
| OnAir plugin | HOST_VERIFIED | Only `onair_plugin_entry` exported |
| Replay adapter | HOST_VERIFIED | cf32/ci16/ci8/cu8/rf32 |
| Synthetic SigMF recordings | SIMULATION_VERIFIED | 9 recordings, all decode as expected; `captures/synthetic/MANIFEST.md` |
| Voice quality | HOST_VERIFIED | Concealment and trust fixes; regression gate in CI; [VOICE_QUALITY.md](docs/development/VOICE_QUALITY.md) |
| Independent cross-check (SP5WWP, separate process) | HOST_VERIFIED (synthetic): stream and packet modes, both directions PASS | [CROSSCHECK.md](docs/development/CROSSCHECK.md) |
| Soapy adapter | IMPLEMENTED, HARDWARE_UNVERIFIED | Receive only |
| Host-link mode selection (UART0: KISS, PPP, CPS, Debug Link) | HOST_VERIFIED | RadioFoundry's `hostlink.c` unchanged; `hostlinkModeTest` 419 checks; one protocol at a time ([HOSTLINK_MODES.md](docs/architecture/HOSTLINK_MODES.md)) |
| Web Control status page | HOST_VERIFIED | Read-only, values the radio lacks shown as unavailable, no PTT ([WEB_CONTROL.md](docs/architecture/WEB_CONTROL.md)) |
| SDK bearer, application layer, IP over M17 | SIMULATION_VERIFIED | M17 IP exists only in simulation; no on-radio M17 IP routing and no interoperability claimed |
| SigMF analyzer (`tools/analyzer/m17analyze.py`) | SIMULATION_VERIFIED | CLI and Studio tab; JSONL/CSV; cross-checked against SP5WWP's packet encoder |
| Soak / fuzz / leak harness | SIMULATION | All phases pass; [TEST_REPORT.md](docs/development/TEST_REPORT.md) |
| Alpha 0.1 package (`tools/scripts/package_alpha.sh`) | BUILD_VERIFIED | `manifest.json` with `install_ready: false` and the reasons |
| Windows build | BUILD_VERIFIED (MinGW cross) | x64 zip package with SHA-256 (`package_windows.sh`), [WINDOWS.md](docs/install/WINDOWS.md). Not executed here; the CI MSVC job runs a CLI round trip on GitHub |
| Standalone apps: VD protocol, Messages, Link test, Radio health, Band scope (`firmware/apps/`, overlay 0006) | IMPLEMENTED, HOST_VERIFIED, SIMULATION_VERIFIED, BUILD_VERIFIED, HARDWARE_UNVERIFIED | 200,729 C checks under ASan/UBSan; 27 uiSim flows; [STANDALONE_APPS.md](docs/architecture/STANDALONE_APPS.md) |
| SDK health monitor (`host/sdk/python/m17link/health.py`), Studio Health / Messages / Link test tabs | HOST_VERIFIED | CSV/JSONL logs, link-test reports, offline replay; read-only towards the radio |
| LGPL relink kit (`firmware/scripts/make_relink_kit.sh`) | BUILD_VERIFIED | Relinked image byte-identical; not a licence clearance |
| CI | IMPLEMENTED | `.github/workflows/ci.yml`; first run happens on GitHub |
| TNC status extension v3 (S2-B result ownership) | HOST_VERIFIED, BUILD_VERIFIED, HARDWARE_UNVERIFIED | `test_result_ownership` (34 checks), six v3 conformance tests on the firmware's own bytes |
| Quick reply sync QR_GET/QR_SET (Phase 9.5) | HOST_VERIFIED, SIMULATION_VERIFIED, BUILD_VERIFIED, HARDWARE_UNVERIFIED | Volatile (RAM only); C, SDK and tools records byte-identical; Studio read/write |
| Radio UI: host TX state, message sizes, cut/long marks (Phase 9.4/9.6) | SIMULATION_VERIFIED, BUILD_VERIFIED | uiSim checks; [phase9 review](docs/development/ui-previews/phase9/RADIO_UI_REVIEW.html) |
| `m17link-integration` profile | BUILD_VERIFIED, HARDWARE_UNVERIFIED | Test candidate; does not replace daily |
| Link quality counters (`m17l_lq`, halving) | HOST_VERIFIED | 300,000-frame test |
| Phase 9 Windows kit, `fw_identify.py` | IMPLEMENTED, HOST_VERIFIED (Linux) | Read-only; Windows run is the operator's ([WINDOWS_VALIDATION.md](docs/integration/WINDOWS_VALIDATION.md)) |
| Codec 2 1600 timing on the radio | BLOCKED | Peaks 24.04 / 18.37 ms measured earlier; fef59f1 A/B diagnostic pending |
