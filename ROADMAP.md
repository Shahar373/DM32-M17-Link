# Roadmap

> **Next (2026-12-22):** hardware acceptance of Field Preview 2.1, then the merges into `develop` and `main`:
> [status](STATUS.md) · [commissioning](docs/field-preview-2.1/HARDWARE_COMMISSIONING.md) · [migration plan](docs/field-preview-2.1/MIGRATION_PLAN.md).

## Current state (2026-12-17, RC1 on the radio)

The operator installed RC1 and reports the first over-the-air messages in both directions, Hebrew included:
- DM32 → RSP1B → Telegram.
- Telegram → Pluto → DM32, through an experimental gateway on their PC.

See [results](docs/phase27a/OPERATOR_HARDWARE_RESULTS.md) and
[architecture](docs/architecture/EXPERIMENTAL_RF_GATEWAY.md). This is a proof of concept. Not established yet:
- Unattended operation.
- Simultaneous RX/TX.
- Long-duration reliability.
- Acks, retry and duplicate suppression.
- Multiple radios.
- A Pi deployment.
- Field range.
- Voice.

Proposed order, pending the owner's decisions ([assessment](docs/phase27a/NEXT_STEPS_ASSESSMENT.md)):
1. Owner: kit stage B and the read-back on the real radio.
2. A post-RC1 image with the KI-14 fix only.
3. A gateway service in the repo: Pluto TX modem, half duplex, queue, ids and dedup, allow-list, rate limit; tested
   on synthetic data first.
4. Pi 5 bring-up, receive-only first.
5. A decision on radio-side receipts (an on-air format question).

## State on 2026-12-16 (Phase 27A)

Phases 16.1, 16.2, 17A, 18A, 19A and 22A are merged into `develop` (software only); Phase 16.4 consolidated CI and
this documentation. Phase 25.1 merged 18B, 19B, 22B and 25A and evaluated their combination in Lean
([docs/phase25-1](docs/phase25-1/EXECUTIVE_SUMMARY.md)); no default changed. Phase 27A merged 22C, 25B and 26A
and made Preview 1 RC1 (`m17link-preview` with the Audio Test and device diagnostics) and its hardware evaluation
package ([docs/phase27a](docs/phase27a/EXECUTIVE_SUMMARY.md)); hardware NOT_VERIFIED. Status words: IMPLEMENTED,
BUILD_VERIFIED, HOST_VERIFIED, SIMULATION_VERIFIED, HARDWARE_VERIFIED, NOT_VERIFIED, DESIGN_ONLY, PAUSED
([STATUS.md](STATUS.md)). Open work is tracked in one place:
[docs/development/INTEGRATION_REQUESTS.md](docs/development/INTEGRATION_REQUESTS.md).

| Phase | Scope | Status | Next step |
|---|---|---|---|
| 16.1 | Firmware stabilization | BUILD_VERIFIED, HOST_VERIFIED | Read `m17_stack` on a radio ([checklist](docs/phase16-1/HARDWARE_CHECKLIST.md)) |
| 16.2 | Application stabilization | HOST_VERIFIED, SIMULATION_VERIFIED | Pi 24 h run, Windows PC install ([checklist](docs/phase16-2/HARDWARE_CHECKLIST.md)) |
| 16.4 | CI consolidation, register, dashboard | HOST_VERIFIED (CI) | – |
| 17A | Encryption research | DESIGN_ONLY; **implementation PAUSED** | Resumes only by owner decision after the legal review (Phase 17B not started) |
| 18A | Persistent storage research | SIMULATION_VERIFIED; not in firmware | 18B: an owner-approved flash area (IR-18A-2), then integration |
| 19A | Messenger V2 | BUILD_VERIFIED, SIMULATION_VERIFIED; experimental only | 19B: operator review on the radio, persistence through 18B |
| 22A | Offline audio lab, Codec 2 audit | HOST_VERIFIED | 22B: recordings from the radio; c2fx 3200 table licence |
| 18B | Storage contract, messenger and voice storage, endurance | SIMULATION_VERIFIED (full 500k campaign PASS in Phase 25.1); not in firmware | Owner-approved flash area (IR-18B-2), then hardware plan group F |
| 19B | Messenger V2: broadcasts, Hebrew search, quick replies, storage adapter | BUILD_VERIFIED, SIMULATION_VERIFIED; experimental only | Hardware plan group A (one radio), then D (two radios) |
| 22B | Audio diagnostics module (self-listen candidate) | HOST_VERIFIED; not in any profile | IR-22B-1 integration, IR-25.1-A1 1600 first frame, licence (A03) |
| 25A | Home design E.3 | BUILD_VERIFIED, SIMULATION_VERIFIED; not a default | KI-25.1-1 ("Last heard"), hardware plan A-1…A-5, owner decision on a default |
| 25.1 | Integration of 18B/19B/22B/25A; combined Lean + E.3 + V2 evaluation | BUILD_VERIFIED, HOST_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED | Owner picks a hardware group ([plan](docs/phase25-1/HARDWARE_VALIDATION_PLAN.md)) |
| 27A | Preview 1 RC1: integration of 22C/25B/26A, stabilization, evaluation package | BUILD_VERIFIED, HOST_VERIFIED, SIMULATION_VERIFIED; hardware NOT_VERIFIED; CONDITIONAL GO | Phase 27B: the owner's physical validation ([plan](docs/phase27a/HARDWARE_VALIDATION_PLAN.md)), only after the owner's own install decision |
| 24 | Frequency hopping | **PAUSED** | None while paused |

## Earlier priorities (2026-12-14)

**Phase 12.1 milestone reached.** One DM32 with the callsign fix sent two broadcast SMS messages, including Hebrew. Both reached a private Telegram chat through Windows, SDRconnect and an RSP1A. See the [validation and test plan in Hebrew](docs/phase12/VALIDATION_AND_NEXT_HE.md). This validates one receive-only bridge path. Two-radio receipts, range and the Pi gateway remain open.

Work in sequence. Phase numbers below are proposed planning labels. The older phase notes and hardware checklist use their original numbering.

| Order | Deliverable | Exit check |
|---|---|---|
| 12.2 | Diagnose packet BUSY and report the actual failure in Messages | **Done on the host (Phase 12.4 report).** Per-request CSMA record and `view --section m17_csma`, `m17_packet_report.py`; reason-specific Messenger results in EN/HE verified in uiSim. Open: read the record on the radio after a VHF BUSY (BLOCKED_BY_HARDWARE). |
| 12.3 | SDR decoder diagnostics | **Done on SYNTHETIC IQ.** Counters explained (candidates vs validated); stale sender attribution fixed; dataset 11/11. No physical IQ of the field session exists. |
| 12.4 | Offline regression campaign | **Done on SYNTHETIC IQ.** 100/100 byte-exact at the decoder and in the offline mock chat, impairment sweeps, 60 min noise endurance, 15 recovery scenarios, Telegram COMPACT/DETAILED, diagnostics ZIP, Windows launchers. [Report](docs/release/PHASE12_4_REPORT_HE.md). |
| 12.5 | Field read of the CSMA record | Operator: one VHF send that ends BUSY, then `m17_packet_report.py` (read only). Decide on the busy line only from that reading. |
| Next | GPS sharing and Studio map prototype | Design: [GPS_ARCHITECTURE.md](docs/phase13/GPS_ARCHITECTURE.md), [STATION_MAP_DESIGN.md](docs/phase13/STATION_MAP_DESIGN.md). Simulated stations first. No automatic or background sharing, coarse by default, stale fixes visible, one marker per station across channels. |
| Then | Radio UI, persistence and gateway reliability | Track the backlog below and the linked acceptance tests. No field trip or second radio needed for the first three steps. |

## Phases 16–24 (plan of record, Phase 16)

Completion levels: **DONE (software)** = implemented and tested on the host or in simulation;
**DESIGN** = a reviewed design document, no code; **PARTIAL** = earlier prototypes exist; **NOT STARTED**.
No phase below is hardware-validated unless it says so.

| Phase | Scope | Level | Where | Exit check before it is called done |
|---|---|---|---|---|
| 16 | System integration, repository consolidation, stabilization | **DONE (software)**; hardware NOT VERIFIED | [docs/phase16/](docs/phase16/MASTER_CHECKLIST.md) | Hardware matrix rows of [HARDWARE_CHECKLIST.md](docs/phase16/HARDWARE_CHECKLIST.md) pass on a DM32, an RSP1A and a Pi |
| 17 | Encryption and key management | **DESIGN** only (17A research done); implementation **PAUSED**; encryption stays disabled | [PHASE17_SECURITY_DESIGN.md](docs/planning/PHASE17_SECURITY_DESIGN.md) | Legal review of encrypted amateur traffic per band; vetted library; test vectors; nothing enabled by default |
| 18 | External storage (SPI flash) for messages and logs | PARTIAL: 18A record store, simulator and backup analyzer ([docs/phase18a](docs/phase18a/HANDOFF.md)); design and RAM-flash prototype ([STORAGE.md](docs/architecture/STORAGE.md), [EXTERNAL_FLASH.md](docs/memory/EXTERNAL_FLASH.md)) | | Power-cut test on the radio; no write to physical flash before an explicit plan |
| 19 | Delivery acknowledgements end to end | PARTIAL: 19A Messenger V2 shows 8 delivery states from evidence ([docs/phase19a](docs/phase19a/HANDOFF.md), experimental image only); VD receipts in the messenger and the gateway; UNCERTAIN state (Phase 16E) | [MESSENGER.md](docs/architecture/MESSENGER.md) | Two-radio receipt test on hardware |
| 20 | Quick messages and the Hebrew UI | PARTIAL: quick replies, Hebrew integration build (Phase 11) | [docs/phase11/](docs/phase11/) | Operator UI review on the radio |
| 21 | Short voice messages | PARTIAL: fixed-pool store and simulator screen | [VOICE_MESSAGES.md](docs/architecture/VOICE_MESSAGES.md) | Two radios, dummy loads, 5 s message |
| 22 | Link quality | PARTIAL: backend and list with ages | [LINK_QUALITY.md](docs/architecture/LINK_QUALITY.md) | Field comparison against an SDR reference |
| 23 | Boot logo | PARTIAL: placeholder splash | [BOOT_LOGO.md](docs/architecture/BOOT_LOGO.md) | Owner-approved artwork; flash budget in lean |
| 24 | Frequency hopping review | **PAUSED** (not started; backlog item below) | | Retune-time measurement first; text only; never before Phase 17's legal review |

## Phase history and earlier plans

### Phase 11 radio experience, Hebrew UI and standalone messaging (host work followed by [operator checks](docs/phase11/OPERATOR_HARDWARE_VALIDATION.md))

[docs/phase11/](docs/phase11/). Splash, full Hebrew for the integration build, RTL and input, conversations and
receipt-aware status, Home E, link-quality ages, DATA ONLY and standalone feasibility studies, voice message and
settings prototypes (host only), the gateway decisions, a 58-screen visual review.

Remaining UI work includes Home E panel review, mixed-direction labels, M17 Apps clipping checks and persistence. See [known issues](docs/phase11/KNOWN_ISSUES.md).

## Phase 10: offline development, M17Link Gateway (done on the host, no hardware)

[docs/phase10/STATUS.md](docs/phase10/STATUS.md). A headless gateway for a Raspberry Pi 5 (radio <-> Telegram <->
web dashboard, store and forward, voice messages, quick reply profiles), its deployment, an offline demo and a stress
run; the qsync `.bss` change and the SCALED note on the radio. Everything ran against simulated radios and a mock
Telegram.

Next, in order:
1. **(operator)** The Phase 9 parts A-C still come first (firmware identification, the Codec 2 A/B diagnostic, the
   candidate receive-only).
2. **(operator)** Install the gateway on the Pi in simulation (`install.sh`, `--quick` stress run on the Pi), then
   connect the radio receive-only ([RASPBERRY_PI_INSTALLATION.md](docs/phase10/RASPBERRY_PI_INSTALLATION.md)).
3. **(operator)** One authorized text and one 5 s voice message between two radios into dummy loads.
4. **(operator)** A private Telegram bot on your own account, then `mode = "bot"`.
5. Review [docs/phase10/CHATGPT_HANDOFF.md](docs/phase10/CHATGPT_HANDOFF.md) (D1-D10, five questions).
6. Later: token expiry, a Host allow-list, in-browser recording, `qsync_out` (needs a TNC HAL change).

## Phase 9: full integration and stabilization, Alpha 0.3 integration candidate (done on the host, no hardware)

[PHASE9_STATUS.md](docs/integration/PHASE9_STATUS.md). Sessions 1, 2 and 3 integrated on one branch; S2-B, quick
reply ids, link quality saturation and the message size limits fixed; QR_GET/QR_SET, host TX state on the radio and
`m17link-integration` added; complete regression; review package; Windows kit.

Next, in order:
1. **(operator)** Part A: identify the firmware on the radio (read only).
2. **(operator)** Part B: the Codec 2 A/B diagnostic at `fef59f1`, unchanged. Decide the 1600 timing path from its
   numbers (KNOWN_ISSUES.md K1).
3. **(operator)** Part C: the Phase 9 candidate, receive-only first, TX inhibit on.
4. Review decisions in [CHATGPT_HANDOFF.md](docs/integration/CHATGPT_HANDOFF.md): S2-C, quick reply persistence,
   link quality "scaled" mark, memory candidate 1.
5. After hardware results: promote reviewed UI switches from `m17link-integration` to daily, or drop them.

## Phase 8 (merged into Phase 9)

[Codec timing, DATA ONLY host mode and proposed Claude Studio work](docs/development/PHASE8.md). Hardware timing remains open. Claude's DATA ONLY Studio work, simulation and change requests: [CLAUDE_STATUS.md](docs/development/CLAUDE_STATUS.md), [PHASE8_COORDINATION.md](docs/development/PHASE8_COORDINATION.md).

Ordered by dependency. Items marked **(operator)** need a human at the bench and the hardware gate in
[BUILD_GUIDE §5](docs/development/BUILD_GUIDE.md#5-hardware-gate).

## Phase 7: integration closure, first operational candidate (done on the host, no hardware)
- **Done:**
  - Band scope in `m17link-daily`, off at power-on;
  - end-to-end voice+data test through synthetic IQ and SP5WWP's independent decoders (CI);
  - the Studio Messenger live client;
  - the log-structured store (host-tested; the flash backend disabled) and safer Studio history;
  - the resource and concurrency audit, with one race fixed, larger UI and host stack margins and new runtime
    counters;
  - the WSL build kit, the C1a report tool, and the host SDK wheel as a CI artifact.
- **Next (host side):**
  - a flash area for the store, which RadioFoundry has to allocate (a map field or settings records) and the NRF-049
    backup has to show unused;
  - the Band scope's settle time from measurements;
  - the licence decision.
- **Hardware (operator), in this order:**
  1. NRF-049 backups;
  2. a kit build at the tested commit, with the SHA-256 compared;
  3. R0–R2 receive-only with TX inhibit on;
  4. **C1a**, with `c1a_report.py`;
  5. C1b–C5 and A1–A4, receive-only;
  6. the T steps and C6, only with separate authorization, a dummy load and an isolated lab.

## Phase 6: one RX+TX firmware and standalone communication (done on the host, no hardware)
- **Done:**
  - `m17link-daily` is the single primary image: RX+TX, runtime TX inhibit, every protection, native Codec 2 1600
    and 3200, no trunking. `m17link-experimental` adds only the receive-only Band scope;
  - versioned voice+data application protocol with a real source and sink on the radio (overlay 0006);
  - Messages, Link test, Radio health, Band scope on the radio; SDK `health.py`; Studio Health, Messages and Link
    test tabs; 27 uiSim flows with screenshots;
  - LGPL relink kit generator and the Windows/WSL build guide; CI runs the UI flows, the RX+TX stack check and the
    relink kit.
- **Next (host side):**
  - message storage in flash once a free, erase-safe area is proven on the radio ([MESSENGER.md](docs/architecture/MESSENGER.md));
  - the Band scope's settle time from measurements, not the 60 ms placeholder;
  - the licence decision (operator, with advice); no binary is published before it.
- **Hardware (operator), in this order:** R0–R4 on `m17link-daily` with runtime TX inhibit on; C1a (codec bench, no
  RF) and C1b–C5; A1–A4 (apps, receive-only); then the separately approved T steps and C6 into a dummy load
  ([RXTX_OPERATOR_TEST_PLAN.md](docs/release/RXTX_OPERATOR_TEST_PLAN.md)). C1 decides whether 1600 stays on the
  radio; no further ARM-proxy optimisation is planned before it.

## Done in Phase 5B (no hardware)
- Profiles `m17link-daily` and `m17link-experimental` with the TX guard (overlay 0004): one local Remote TX
  permission for every host-originated TX path, host can never clear TX inhibit, no debug-link register writes, no
  RAM stub; preflight `--rxtx`; CI builds and checks both without publishing binaries.
- Native Codec 2 1600 decode and encode (overlay 0005), decoder optimisation, encoder pitch gate, runtime codec
  diagnostics, licence paths and the standalone voice+data design.

## Done in Phase 2 (no hardware)
- M17 KISS TNC integrated into RadioFoundry PR 1593 (overlay 0002), `daily*` profiles with ≥ 10 % flash and RAM
  headroom and the full networking stack kept ([RESOURCE_REPORT.md](firmware/RESOURCE_REPORT.md)).
- Tools > M17 host link and the "Host TX?" question in the firmware UI, with `uiSim` tests.
- Voice concealment and stream-trust fixes, voice-quality regression gate.
- Windows x64 package, reproducible OnAir plugin package, synthetic SigMF recordings, hardware readiness kit.

## Done in Phase 4 (no hardware)
- Docs corrected for the operator's radio (NRF 049, boot-ROM route with read-back, calibration page 0x0B3000,
  existing backups); DM32-Trunking knowledge transfer; overlay 0003 (RX-only: no debug-link register writes, no
  RAM-stub entry).
- Offline preflight GO/NO-GO, Windows validation kit, Windows package run on a CI Windows runner, CI release
  artifact `M17Link-alpha-0.2`.
- Two-stage IQ decimator for 2–10 MS/s; Codec 2 firmware study.

## Done in Phase 3 (no hardware)
- Host data streams and host-encoded voice+data TX in the firmware (overlay 0002), behind the same TX gate.
- Host-link mode test for UART0 (KISS, PPP, CPS, Debug Link), `m17link` Debug Link view, read-only Web status page.
- SDK: unified bearer API, application-layer protocol, IPv4/UDP over M17 packets (simulation).
- Studio: SDR research, Communication, Networking and full CPS tabs; SigMF analyzer (CLI + Studio).
- Cross-check extended to packet mode; soak, fuzz, leak and UI responsiveness runs; aarch64 under qemu.
- `daily-rx-only-novoice` profile (no c2fx); Alpha 0.1 package, readiness matrix, operator kit.

## Additional host engineering backlog
1. **c2fx licence**: follow up the MIT grant request; until then on-radio M17 voice images stay unpublished.
2. **Share the APRS host TNC buffers with the M17 KISS ring** in `daily-aprs` once exclusivity is proven (≈ 2 KB).
3. **Decimator** for rates of 2 MS/s and above.
4. **Windows MSVC** restored in Phase 10. Keep the CI regression check.
5. Propose the KISS personality upstream in a RadioFoundry issue first, as its AGENTS rules ask.

## Hardware checklist (original numbering, deferred)
9. **G0 and HW0** following [OPERATOR_VALIDATION.md](docs/release/OPERATOR_VALIDATION.md): Windows validation,
   identification, two backups, revision check. Then the RX+TX plan above on `m17link-daily` with TX inhibit on
   (the Alpha 0.2 RX-only image remains a historical fallback, not the primary path), host link on the CH340, SDR
   decoder validation and the first real OnAir run.
10. **Phase 10b: RSP1B captures**
   - authorized M17 signals only (own lab signal or a licensed amateur M17 channel)
   - record SigMF, run replay, compare with Studio
11. **Bench H1: spectrum check into a dummy load** with a TX-capable profile.
   - deviation
   - occupied bandwidth
   - RRC 0.2 approximation cost
   - mic route (GPIO 0x2E)
12. **Bench H2: host TX via KISS** into a dummy load (`daily`).
13. **Phase 11: PLUTO**. Bidirectional M17 in a shielded or attenuated setup on the operator's licensed frequency.
14. **Phase 12 on air**: the application-layer protocol (done in simulation) between two stations, measured goodput.
   - RSP1A to Telegram passed the two-message home test. RSP1B, Pluto and a larger live campaign remain separate checks. Field testing is deferred.

## Later
15. Second DM32 when available. Verify bidirectional SMS, receipts and link quality.
16. Android client over the KISS/TCP transport.
17. qdmr export verification against a real qdmr import.

## Future feature backlog

- [ ] **GPS position sharing between DM32 radios.** Let an operator explicitly share a valid GPS fix with another station. Include the station callsign and fix time. Show missing or stale fixes clearly. Verify GPS availability on the target hardware and test with simulated stations first.
- [ ] **Station map in M17Link Studio.** Plot received GPS reports on the desktop by callsign. Update one marker per station across channels, show the time of the last fix and flag stale positions. Keep stations without coordinates off the map. Test with simulated reports before two-radio validation.

- [ ] **DM32 menu cleanup and UI/UX optimization (daily firmware).** Audit the menu tree against enabled build features and runtime capabilities; hide unsupported, disabled, duplicate and irrelevant entries, including legacy trunking options. Keep all supported FM, conventional DMR, M17 and networking functions accessible, with advanced diagnostics and configuration grouped separately. Prioritize everyday actions (channel/mode selection, contacts, messages, link status and quick replies); reduce button presses and nesting, use consistent Back/Home behavior and configurable shortcuts, and improve display readability and response latency. Preserve TX inhibit, Remote TX permissions and explicit transmit confirmations. Acceptance: no dead menu entries, common tasks reachable in 1–3 actions where practical, UI responsiveness measured on the DM32 during radio activity, and uiSim regression flows plus physical operator validation. Schedule after the current baseline hardware validation; no firmware changes in this documentation update.
- [ ] **Raspberry Pi ↔ Telegram messaging gateway.** Simulated on host. Verify deployment, recovery and 24-hour memory trend on Pi. Bridge text messages in both directions through the DM32 host link. A Telegram bot forwards messages to the radio, and messages received from the radio are delivered to the configured Telegram chat. Radio transmission follows the existing [Remote TX authorization](docs/architecture/TX_AUTHORIZATION.md).
- [ ] **AES-256 encryption for message contents.** Add an option to encrypt the text payload. Define key provisioning and whether encrypted messages can be forwarded through the Telegram gateway. The [current host TX policy](docs/architecture/TX_AUTHORIZATION.md) permits only unencrypted transmissions.
- [x] **Custom DM32 startup logo.** Minimal splash with shahar verified on the integration build by the operator.
- [ ] **Message delivery acknowledgements.** Implemented in simulation. Verify with two physical radios, including lost and late receipts.
- [ ] **Quick replies from the radio.** UI verified on the radio. Verify a preset end to end and test host synchronization and reboot behavior.
- [x] **Hebrew input and text on the DM32.** Verified on integration, including a real Hebrew SMS received in Telegram. Mixed-direction layout issues remain tracked separately.
- [ ] **Per-message reception metrics and radio-to-radio link quality.** Show the receiving radio's RSSI and available decode-quality metrics next to each message. Summarize link quality for each pair of radios in both directions during normal use. Measure performance at known distances to estimate usable range.
- [ ] **Short voice messages.** Host transfer simulated, radio storage prototype only. Record a short clip on the DM32, send it as a message, and let the recipient replay it on the radio.
- [ ] **Frequency hopping (experimental, lowest priority).** Measure DM32 retuning time and test whether two radios can stay synchronized and recover after missed hops. Start with text messages and compare delivery rates against a fixed channel before considering live voice.

## Open engineering questions
- The "robotic" speech in the PR 1593 on-air report. Host measurements ([VOICE_QUALITY.md](docs/development/VOICE_QUALITY.md)):
  Codec 2 3200's own timbre (c2fx adds only 0.17 dB), occasional c2fx octave jumps (upstream), and on weak signals
  the handling of lost frames. Audio underruns on the radio are the open question: the firmware has no RX audio
  underrun counter, so it needs the bench.
- c2fx's quantizer tables come from LGPL Codec 2, and the MIT grant request is unanswered. This matters for
  distributing any firmware image with on-radio M17 voice (`CONFIG_M17_VOICE=y`), which includes both primary images.
- PR 1593 has 28 conflicting files against RadioFoundry `main`. When it will merge is unknown.
- UART0 shares the PTT line. Is a host link safe enough during TX? The `sharedptt` gate exists; it needs measuring.
- The airband AM demodulator path in the FD6818 is a hypothesis in the upstream docs. So are the RDA5807M wiring
  questions B1–B5.
