# Changelog

All notable changes. Dates are UTC. "Software" means host, simulation or synthetic data; nothing in an entry is
hardware-validated unless it says so. There are no public releases or tags yet.

## [Unreleased] — FP3 full, RC1 evaluation candidate (2026-12-23)

Software only, branch `integration/field-preview-3`. Start at [FULL](docs/fp3/FULL.md) and the [feature matrix](docs/field-preview-3/FEATURE_MATRIX.md).

- `m17link-fp3-full` starts with TX inhibit on when no choice is saved (K19).
- Gateway, installation kit and their documents are integrated with the firmware.
- Firmware: profile `m17link-fp3-full` sends and receives HD LIVE (IMBE 4400) and HD DATA (text, D1 positions, telemetry, confirmations), next to everything of FP2.1.
  DATA ONLY's receiver is back. HD uses M17's own transmit engine, so the PTT, TX inhibit, channel rules and time-out are the same. Older profiles do not change.
- Host interface: raw HD frames can also be sent (KISS port 3, capability bit 17), after the existing permission on the radio's keys. [Contract](docs/fp3/HOST_CONTRACT.md).
- Tests: two complete radios of this image talk to each other in one process (`tests/fp3/test_two_radios.py`).
- Corrected: over HD a radio's own position record (D1) was refused.
- HD LIVE between radio and computer over the serial cable, as compressed IMBE frames ([details](docs/fp3/HD_VOICE_SERIAL.md), capability bits 18 and 19).
- Repaired after the independent review: a packet could leave after Abort or disarm; a new program inherited the transmit permission; a full reply buffer muted the port;
  in the HD DATA library, transfers that waited too long were sent by themselves, silent transfers kept every place, and stray answers kept a sender asking.
- M17 repeats: the operator chooses one to three transmissions; Abort, disarm, TX inhibit, a channel change and a lost session end them. *Send HD receipts* is its own setting, off.
- Second round of the review: everything a computer sends needs a status request right before it; what waits through a reception can still be taken back; packets count when they are on air;
  TX inhibit ends a held call; a failed settings write is finished before the next one and every sector is compared with what was meant; a factory reset clears the kept preferences. [List](docs/fp3/FULL.md#findings-of-the-independent-review),
  [contract revision 4](docs/fp3/HOST_CONTRACT.md).
- Tools: the preflight proves a receive-only image (`--rf-locked`); `tools/fp3/clean_build.sh`.

## [Unreleased] — FP3 HD integration laboratory (2026-12-23)

Research, software only, branch `integration/fp3-hd-lab`. Start at [HD_LAB](docs/fp3/HD_LAB.md).

- Firmware: profiles `m17link-fp3-hd-lab` and `-ref`. HD voice (IMBE 4400), HD DATA, raw frames for a computer (KISS port 3), an offline self-test, Hebrew and
  English screens. The transmitter is locked. Older profiles change by the modem fix only.
- Gateway: HD DATA web page and receive-only `source = "dm32"` ([details](gateway/CHANGELOG.md)). Studio: receive-only mode. SDR package: independent HD reception, `--hd`, off by default.

## [Unreleased] — Field Preview 2.1, integration (2026-12-22)

Software only. Full list: [release notes](docs/field-preview-2.1/RELEASE_NOTES.md).

- Firmware: profile `m17link-preview-rc2-fp21` with kept preferences and role, guarded channel and zone deletion, live callsign check and report result; one
  implementation from two branches. FP2 is unchanged.
- Gateway: readiness, `DELIVERY_UNKNOWN`, new dashboard, optional online streets (`[maps]`, off). `[location] telegram_sources` now restricts every backend.
- Station Map: live map redesign. Audio research with licences and a listening plan.
- Fixed (overlay 1703): after a false sync in noise the soft modem could miss the next call, mostly a packet
  ([evidence](docs/field-preview-2.1/SOFT_MODEM_OFFSET.md)). Every firmware profile, +36 B flash.
- Fixed: the Phase 10 uninstaller deleted the vehicle gateway's program files; leaving the gateway's page during a map zoom threw an error.
- Install kit for FP2.1 (`tools/fp2`, `tools/fp21/make_kit.sh`): two radios with separate backups, a check of the radio on the cable before the install command
  is shown, return to FP2 or stock, interrupted installs. Simulation only; private, not published.
- One status page, one feature matrix; the older ones are marked as history.

## [Unreleased] — Phase 16.4: CI consolidation and repository maintenance (2026-12-15)

### CI
- New jobs: `storage` (ASan/UBSan CTest, bounded synthetic recovery campaign seed 1604, `tests/storage`),
  `messenger-ui` (Phase 19A flows in the pinned simulator tree; a missing tree or compiler fails instead of skipping;
  menu audit), `audio-lab` (full mode with the reference and native backends, skips fail; reduced mode checked),
  `windows-labs` (audio lab and backup analyzer launchers from a path with a space and Hebrew letters, offline
  wheelhouse, missing-dependency error, read-only synthetic backup). Weekly `storage-endurance` in `long.yml`.
  Required check names unchanged; no binary uploaded (IR-18A-1, IR-19A-7, IR-22A-5).
- `build_profiles.sh --prepare` applies the overlays without building; `--vars` and `--prepare` need no toolchain.
- Audio lab self-test reports FULL or REDUCED mode and the missing backends; `--require-full` exits 2.
- `.bat` launchers honour `M17_NOPAUSE` and `M17_NO_OPEN` for unattended runs.
- SDK fix: `FileTransferSession.snapshot()` no longer holds the session lock while it reads the endpoint. A
  received file and a UI refresh could deadlock (lock-order inversion; the Studio files test hung once in CI). Regression
  test `test_snapshot_reads_the_endpoint_without_the_session_lock`.

### Memory and menus
- Budget item M: Messenger V2, MEASURED +20,684 B flash / +712 B RAM, in FULL FEATURE; margin L kept (IR-19A-5).
- The menu audit presses `#` as well as OK, adds the experimental image (reaches the Chats), and fails if a step
  through `#` asks for a transmission, a send or a codeplug write (IR-19A-6).
- Regression test: Messenger V2 on in `m17link-experimental` only; `UI3_EXP` does not carry it.

### Documentation
- STATUS, README, ROADMAP, INDEX and the hardware matrix cover Phases 16.1–22A with one status vocabulary;
  encryption implementation and frequency hopping marked PAUSED.
- Central register `docs/development/INTEGRATION_REQUESTS.md`; offline `docs/development/PROJECT_DASHBOARD.html`
  generated by `tools/repo/make_project_dashboard.py`.

## [Unreleased] — Phases 16.1, 16.2, 17A, 18A, 19A, 22A (merged into `develop` 2026-12-15)

Software only; details and evidence labels in each phase's `HANDOFF.md`.
- **16.1 firmware stabilization** (PR #5): overlay 0600 stack headroom (ui 640 B, dmrrf 396/436 B free), `m17_stack`
  read-only view (overlay 0601), −600 B RAM, 20/20 profiles, 5 reproducible; firmware validation toolkit.
- **16.2 application stabilization** (PR #4): Studio starts Station Map, Gateway and Home Station; legacy token grace
  period (schema v5); Station Map retention (schema v3); Windows launchers; 120-minute endurance runs.
- **17A security research** (PR #6): AES-256-CTR library comparison, KATs, C-SKY sizes, legal and key-management
  review. Design only; **encryption implementation PAUSED**.
- **18A persistent storage research** (PR #8): flash ownership map, `m17s` log-structured store, NOR simulator,
  campaigns, capacity model, offline backup analyzer. Not in any firmware image.
- **19A Messenger V2** (PR #9): Chats, threads, 8 delivery states, search, filters, quick replies, EN/HE;
  `CONFIG_M17LINK_MSG_V2`, on in `m17link-experimental` only (a leak into lean, lean-net and integration fixed before merge).
- **22A offline audio lab** (PR #7): WAV import, Codec 2 3200/1600 A/B with four backends, metrics, Windows launchers,
  Codec 2 audit (c2fx 3200 table licence open).

## [Unreleased] — Phase 16: integration and stabilization (2026-12-14)

### Repository
- `main` (stable, Phase 12.1 baseline `5be7a85`) and `develop` created; `integration/phase-16` merges Sessions 1–4
  (Phases 12.2–12.4, 13A Station Map, 14A Home Station, 15A memory). The two unrelated histories were joined
  without rewriting either (`01bc838`). Branch audit: `docs/development/repository/BRANCH_AUDIT.md`.
- Root docs (CONTRIBUTING, SECURITY, AGENTS, this file), `docs/INDEX.md`, architecture/development/release docs,
  PR and issue templates, a stricter `.gitignore`.

### Firmware (built and stack-checked; NOT flashed)
- Location sharing is OFF after every reboot (never stored as on).
- Coordinates between −1° and 0° keep their minus sign on the radio's screen.
- A missing fix is never shown as fresh; a typed-in position is never sent as GPS.
- Format B location (fix time, source) behind `M17L_VD_LOC_V2`, off in every profile (simulation and host tests only).
- `m17link-lean-net` uses one TCP connection (owner decision; −1,480 B RAM).
- Stack floors per profile (`firmware/stack_floors.json`) checked in CI.

### Gateway
- `UNCERTAIN` delivery state; never re-sent automatically (IR-1).
- API tokens expire (IR-2); Host/Origin allow-list (IR-3); cursor pagination (IR-4).
- Contact positions carry their reception time (`location_v1`); schema v4.

### SDR receiver
- `LOCATION` session events with `m17link.location.v1`; `--status-file`; `SessionLog.abandon()`; repeating
  synthetic source; device lock for live sources.

### Home Station
- Schema v2: positions, Station Directory location column, link to the Station Map, export only with confirmation.
- Reads gateway positions; shared device lock.

### Station Map
- Link back to the Home Station (no iframe); Studio adapter `from_contact()` dates positions by their report.

### Tools and tests
- `tools/demo/launch_demo.py` (+ `.sh`, `.bat`): Gateway, Station Map and Home Station side by side, offline.
- `tests/system`: the 35 end-to-end scenarios of Phase 16G.
- `tools/fwmatrix/` build matrix and stack gate; `tools/phase16/` scale and endurance runs, a 24 h Pi script.

## Earlier phases

Phases 0–12.1 are described in [ROADMAP.md](ROADMAP.md) ("Phase history") and their reports under `docs/phase*/`
and `docs/release/`. Phase 12.1 (2026-12-14) is the first hardware-validated result: two broadcast M17 SMS from a
DM32 to a private Telegram chat via an RSP1A and SDRconnect on Windows.
