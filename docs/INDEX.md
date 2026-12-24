# Documentation index

Start here. Newest material first; older phase folders are kept as history.

**Field Preview 3.1 (coordination, no product code yet):** [package](fp31/README.md)

**Field Preview 3 RC1:** [hand-off](field-preview-3/README.md) · [feature matrix](field-preview-3/FEATURE_MATRIX.md)

## Project

| Document | What |
|---|---|
| [README](../README.md) | overview, components, quick start |
| [STATUS](../STATUS.md) | current state of every component |
| [ROADMAP](../ROADMAP.md) | Phases 16–24 and history |
| [CHANGELOG](../CHANGELOG.md) | changes |
| [CONTRIBUTING](../CONTRIBUTING.md) · [SECURITY](../SECURITY.md) · [AGENTS](../AGENTS.md) | how to work here |

## Current state (Field Preview 2.1)

[STATUS](../STATUS.md) · [FP2.1 documents](field-preview-2.1/README.md) · [FEATURE_MATRIX](field-preview-2.1/FEATURE_MATRIX.md) ·
[status history](development/STATUS_HISTORY.md) ·
[INTEGRATION_REQUESTS](development/INTEGRATION_REQUESTS.md) (central register of open requests and known issues) ·
[PROJECT_DASHBOARD.html](development/PROJECT_DASHBOARD.html) (offline overview, EN/HE; regenerate with
`python tools/repo/make_project_dashboard.py`) · [HARDWARE_VALIDATION_MATRIX](release/HARDWARE_VALIDATION_MATRIX.md)

## Phases 16.1–27A

| Phase | Hand-off | Report (Hebrew) | Other |
|---|---|---|---|
| 16.1 firmware stabilization | [HANDOFF](phase16-1/HANDOFF.md) | [REPORT_HE](phase16-1/REPORT_HE.md) | [STACK_ANALYSIS](phase16-1/STACK_ANALYSIS.md) · [screenshots](development/ui-previews/phase16-1/index.html) |
| 16.2 application stabilization | [HANDOFF](phase16-2/HANDOFF.md) | [REPORT_HE](phase16-2/REPORT_HE.md) | [CI_REPORT](phase16-2/CI_REPORT.md) · [screenshots](development/ui-previews/phase16-2/index.html) |
| 17A security research (implementation PAUSED) | [HANDOFF](phase17a/HANDOFF.md) | [REPORT_HE](phase17a/REPORT_HE.md) | [RESEARCH_DASHBOARD](phase17a/RESEARCH_DASHBOARD.html) · [concepts](phase17a/ui-concepts/index.html) |
| 18A persistent storage research | [HANDOFF](phase18a/HANDOFF.md) | [REPORT_HE](phase18a/REPORT_HE.md) | [STORAGE_DASHBOARD](phase18a/STORAGE_DASHBOARD.html) · [backup analyzer](phase18a/BACKUP_ANALYZER.md) |
| 19A Messenger V2 | [HANDOFF](phase19a/HANDOFF.md) | [REPORT_HE](phase19a/REPORT_HE.md) | [MEMORY_REPORT](phase19a/MEMORY_REPORT.md) · [screenshots](development/ui-previews/phase19a/index.html) |
| 22A offline audio lab | [HANDOFF](phase22a/HANDOFF.md) | [REPORT_HE](phase22a/REPORT_HE.md) | [AUDIO_LAB](phase22a/AUDIO_LAB.md) · [RESEARCH_DASHBOARD](phase22a/RESEARCH_DASHBOARD.html) · [screenshots](development/ui-previews/phase22a/index.html) |
| 18B storage integration (research, SIMULATION) | [HANDOFF](phase18b/HANDOFF.md) | [REPORT_HE](phase18b/REPORT_HE.md) | [STORAGE_CONTRACT](phase18b/STORAGE_CONTRACT.md) · [STORAGE_DASHBOARD_18B](phase18b/STORAGE_DASHBOARD_18B.html) · [ENDURANCE](phase18b/ENDURANCE.md) |
| 19B Messenger V2 integration | [HANDOFF](phase19b/HANDOFF.md) | [REPORT_HE](phase19b/REPORT_HE.md) | [STORAGE_ADAPTER](phase19b/STORAGE_ADAPTER.md) · [screenshots](development/ui-previews/phase19b/index.html) |
| 22B audio diagnostics (not in any profile) | [HANDOFF](phase22b/HANDOFF.md) | [REPORT_HE](phase22b/REPORT_HE.md) | [AUDIO_DIAGNOSTICS](phase22b/AUDIO_DIAGNOSTICS.md) · [screenshots](development/ui-previews/phase22b/index.html) |
| 25A home design E.3 (not a default) | [HANDOFF](phase25a/HANDOFF.md) | [REPORT_HE](phase25a/REPORT_HE.md) | [gallery](development/ui-previews/phase25a/HOME_E3_GALLERY.html) · [selector](development/ui-previews/phase25a/HOME_E3_SELECTOR.html) |
| 25.1 integration and combined firmware evaluation | [HANDOFF](phase25-1/HANDOFF.md) | [REPORT_HE](phase25-1/REPORT_HE.md) | [EXECUTIVE_SUMMARY](phase25-1/EXECUTIVE_SUMMARY.md) · [BUILD_MATRIX](phase25-1/BUILD_MATRIX.md) · [INTEGRATION_DASHBOARD](phase25-1/INTEGRATION_DASHBOARD.html) · [gallery](development/ui-previews/phase25-1/GALLERY.html) · [selector](development/ui-previews/phase25-1/SELECTOR.html) |
| 22C Audio Test (self-listen, levels 1–3) | [HANDOFF](phase22c/HANDOFF.md) | [REPORT_HE](phase22c/REPORT_HE.md) | [AUDIO_DASHBOARD](phase22c/AUDIO_DASHBOARD.html) |
| 25B Preview 1 UI (`m17link-preview`) | [HANDOFF](phase25b/HANDOFF.md) | [REPORT_HE](phase25b/REPORT_HE.md) | [DASHBOARD](phase25b/DASHBOARD.html) |
| 26A device diagnostics (read only) | [HANDOFF](phase26a/HANDOFF.md) | [REPORT_HE](phase26a/REPORT_HE.md) | |
| **27A Preview 1 RC1: integration, stabilization, evaluation package** | [HANDOFF](phase27a/HANDOFF.md) | [REPORT_HE](phase27a/REPORT_HE.md) | [EXECUTIVE_SUMMARY](phase27a/EXECUTIVE_SUMMARY.md) · [DASHBOARD](phase27a/PREVIEW_RC1_DASHBOARD.html) · [gallery](phase27a/gallery/index.html) · [Phase 27B plan](phase27a/HARDWARE_VALIDATION_PLAN.md) · [user guide (HE)](phase27a/USER_GUIDE_HE.md) |
| **Post-RC1 firmware (next Preview)** | [KI-14 fix](phase27a/HEBREW_NOTIFICATION_BUG.md) | [Gateway F1–F5](post-rc1/GATEWAY_REQUESTS_F1_F5.md), [session hold](post-rc1/SESSION_HOLD_AND_PTT_LINE.md), [gateway voice handoff](post-rc1/GATEWAY_VOICE_HANDOFF.md), [GPS guide (HE)](post-rc1/GPS_VALIDATION_GUIDE_HE.md), [location dedup proposal](post-rc1/LOCATION_DEDUP_PROPOSAL.md), [boot experience](post-rc1/BOOT_EXPERIENCE.md), [reliable messaging (experimental)](protocol/RELIABLE_MESSAGING.md), [memory accounting and combined-image recipe](post-rc1/MEMORY_AND_COMBINED_RECIPE.md), [DATA ONLY receiver policy (experimental)](post-rc1/APL_FIRMWARE_POLICY.md), [RC2 integration readiness (HE)](post-rc1/RC2_INTEGRATION_READINESS.md), [report (HE)](post-rc1/REPORT_HE_RELIABLE.md), [SDK host interfaces](post-rc1/SDK_HOST_INTERFACES.md), [device roles (experimental)](post-rc1/DEVICE_ROLES.md), [round 5 report (HE)](post-rc1/REPORT_HE_ROUND5.md), [gateway session v1 (GET_DEVICE)](protocol/GATEWAY_SESSION_V1.md), [host reliability audit](post-rc1/HOST_RELIABILITY_AUDIT.md), [persistent settings audit](post-rc1/PERSISTENT_SETTINGS_AUDIT.md) | profile `m17link-preview-next` |
| **RC2.1 handheld experience (experimental)** | [HANDOFF](rc2-1/HANDOFF.md) | [README](rc2-1/README.md) | [menu audit](rc2-1/MENU_AUDIT.md) · [Link Quality](rc2-1/LINK_QUALITY.md) · [reception data](rc2-1/RECEPTION_METADATA.md) · [physical checklist](rc2-1/PHYSICAL_VALIDATION.md) · [contact sheet](rc2-1/screens/contact_sheet.png) | profile `m17link-preview-rc21` |
| **RC2.3 telemetry UI (experimental, dry run)** | [PHASE_C1](rc2-3/PHASE_C1.md) | [PHASE_B](rc2-3/PHASE_B.md) | [Phase A](rc2-3/PHASE_A.md) · [contact sheet](rc2-3/screens/C1_CONTACT_SHEET.png) | profile `m17link-rc23-field` |
| **RC2.3 D1 / DT1 transmission (experimental, offline only)** | [PHASE_C2](rc2-3/PHASE_C2.md) | [PHASE_C1](rc2-3/PHASE_C1.md) | [contact sheet](rc2-3/screens/C2_CONTACT_SHEET.png) · [golden packets](rc2-3/golden/c2_golden_packets.json) | profile `m17link-rc23-c2` |
| **RC2 Field Preview 2 (experimental, branch `integration/field-preview-2`)** | [README](field-preview-2/README.md) | [install (HE)](field-preview-2/INSTALL_HE.md) · [rollback (HE)](field-preview-2/ROLLBACK_HE.md) | [physical acceptance (HE)](field-preview-2/ACCEPTANCE_HE.md) · [known issues](field-preview-2/KNOWN_ISSUES.md) · [release notes (HE)](field-preview-2/RELEASE_NOTES_HE.md) | profile `m17link-preview-rc2-fp2` |
| **Field Preview 2.1 (release candidate, branch `integration/field-preview-2.1`)** | [README](field-preview-2.1/README.md) | [operator guide (HE)](field-preview-2.1/OPERATOR_GUIDE_HE.md) · [install (HE)](field-preview-2.1/INSTALL_HE.md) · [rollback (HE)](field-preview-2.1/ROLLBACK_HE.md) · [physical acceptance (HE)](field-preview-2.1/ACCEPTANCE_HE.md) | [release notes](field-preview-2.1/RELEASE_NOTES.md) · [feature matrix](field-preview-2.1/FEATURE_MATRIX.md) · [commissioning](field-preview-2.1/HARDWARE_COMMISSIONING.md) · [Pi deployment](field-preview-2.1/RASPBERRY_PI_DEPLOYMENT.md) · [firmware](field-preview-2.1/FIRMWARE.md) · [build](field-preview-2.1/BUILD_PREFLIGHT.md) · [audio](field-preview-2.1/AUDIO.md) · [migration](field-preview-2.1/MIGRATION_PLAN.md) |
| **RC2.1 Field Preview 1 (experimental, branch `integration/rc21-field-preview-1`)** | [README](field-preview-1/README.md) | [install and rollback (HE)](field-preview-1/INSTALL_ROLLBACK_HE.md) | [physical acceptance (HE)](field-preview-1/ACCEPTANCE_HE.md) | profile `m17link-preview-rc21` |
| **Session 4: DATA ONLY and bidirectional voice (no stored voice on the handheld)** | [HANDOFF](data-only-voice/HANDOFF.md) | [REPORT_HE](data-only-voice/REPORT_HE.md) | [capability matrix](data-only-voice/CAPABILITY_MATRIX.md) · [architecture](data-only-voice/ARCHITECTURE.md) · [measurements](data-only-voice/MEASUREMENTS.md) · [integration contract](data-only-voice/INTEGRATION_CONTRACT.md) · [readiness matrix](data-only-voice/INTEGRATION_READINESS.md) · [Pi validation (HE)](data-only-voice/PI_INSTALL_HE.md) · [hardware checklist (HE)](data-only-voice/HARDWARE_CHECKLIST_HE.md) |
| **System integration and end-to-end verification (Session 4 follow-up)** | [README](system-integration/README.md) | [ACCEPTANCE_REPORT_HE (round 3, single handheld)](system-integration/ACCEPTANCE_REPORT_HE.md) · [REPORT_HE (rounds 1-2)](system-integration/REPORT_HE.md) | [integration matrix](system-integration/INTEGRATION_MATRIX.md) · [roles](system-integration/ROLES_ROUND3.md) · [requests to components](system-integration/INTEGRATION_REQUESTS_ROUND3.md) |

## Phase 16 (integration and stabilization)

[MASTER_CHECKLIST](phase16/MASTER_CHECKLIST.md) · [INTEGRATION_REPORT](phase16/INTEGRATION_REPORT.md) ·
[MERGE_REPORT](phase16/MERGE_REPORT.md) · [BUILD_REPORT](phase16/BUILD_REPORT.md) ·
[MEMORY_REPORT](phase16/MEMORY_REPORT.md) · [STACK_REPORT](phase16/STACK_REPORT.md) ·
[GPS_INTEGRATION](phase16/GPS_INTEGRATION.md) · [HOME_STATION_INTEGRATION](phase16/HOME_STATION_INTEGRATION.md) ·
[END_TO_END_TESTS](phase16/END_TO_END_TESTS.md) · [PERFORMANCE](phase16/PERFORMANCE.md) ·
[ENDURANCE](phase16/ENDURANCE.md) · [CI_REPORT](phase16/CI_REPORT.md) · [KNOWN_ISSUES](phase16/KNOWN_ISSUES.md) ·
[HARDWARE_CHECKLIST](phase16/HARDWARE_CHECKLIST.md) · [REPOSITORY_CLEANUP](phase16/REPOSITORY_CLEANUP.md) ·
[HANDOFF](phase16/HANDOFF.md) · [דוח בעברית](phase16/REPORT_HE.md) · [screenshots](development/ui-previews/phase16/index.html)

## Architecture

[SYSTEM_ARCHITECTURE](architecture/SYSTEM_ARCHITECTURE.md) · [DATA_FLOW](architecture/DATA_FLOW.md) ·
[COMPONENT_MATRIX](architecture/COMPONENT_MATRIX.md) · [PROTOCOL_COMPATIBILITY](architecture/PROTOCOL_COMPATIBILITY.md) ·
core and Studio: [ARCHITECTURE](architecture/ARCHITECTURE.md) · [TX_AUTHORIZATION](architecture/TX_AUTHORIZATION.md) ·
[MESSENGER](architecture/MESSENGER.md) · [RASPBERRY_PI_GATEWAY](architecture/RASPBERRY_PI_GATEWAY.md) ·
[STORAGE](architecture/STORAGE.md) · other topics in [architecture/](architecture/)

## Development

[GIT_WORKFLOW](development/GIT_WORKFLOW.md) · [BUILD_MATRIX](development/BUILD_MATRIX.md) ·
[TESTING](development/TESTING.md) · [RELEASE_PROCESS](development/RELEASE_PROCESS.md) ·
[PARALLEL_SESSIONS](development/PARALLEL_SESSIONS.md) · [DEPENDENCIES](development/DEPENDENCIES.md) ·
[BUILD_GUIDE](development/BUILD_GUIDE.md) · [WSL_BUILD](development/WSL_BUILD.md) ·
[branch audit](development/repository/BRANCH_AUDIT.md)

## Release and hardware

- [Receive-only RSP1B gateway on the Pi](../gateway/docs/hardware/RSP1B_RX_ONLY.md)
- [DM32 gateway bring-up and commissioning](../gateway/docs/hardware/DM32_BRINGUP.md)

[HARDWARE_VALIDATION_MATRIX](release/HARDWARE_VALIDATION_MATRIX.md) · [RELEASE_CHECKLIST](release/RELEASE_CHECKLIST.md) ·
[READINESS_MATRIX](release/READINESS_MATRIX.md) · [HARDWARE_PROFILE](hardware/HARDWARE_PROFILE.md) ·
[RECOVERY](hardware/RECOVERY.md)

## Protocols

[M17LINK_VD](protocol/M17LINK_VD.md) (incl. location v1 and format B) · [RELIABLE_MESSAGING](protocol/RELIABLE_MESSAGING.md) (experimental ack-by-packet and retry contract v1) · [KISS_INTERFACE](protocol/KISS_INTERFACE.md) ·
[INBOUND_POSITION](protocol/INBOUND_POSITION.md) (experimental read-only inbound position interface) · [LOCATION_V2_PROPOSAL](protocol/LOCATION_V2_PROPOSAL.md) · [SDR interface answers](post-rc1/SDR_INTERFACE_ANSWERS.md) · [APP_LAYER](protocol/APP_LAYER.md) · [SDR_DECODER](protocol/SDR_DECODER.md) · [M17_IP](protocol/M17_IP.md) ·
[LOCATION_SCHEMA](station-map/LOCATION_SCHEMA.md)

**Research and prototypes:** [**FP3 full**](fp3/FULL.md), the RC1 evaluation candidate (sends and receives; SIMULATION and BUILD, never on a radio), its [two-radio plan](fp3/TWO_RADIO_PLAN.md) and
[host contract](fp3/HOST_CONTRACT.md) · [FP3 HD laboratory](fp3/HD_LAB.md) (HD voice and HD DATA beside M17, receive only; SIMULATION and BUILD, never on a radio) ·
[HD DATA](hd-data/README.md) with its Gateway page, Studio tab and receive-only mode

## Applications

| App | Docs |
|---|---|
| Gateway | [phase10/GATEWAY](phase10/GATEWAY.md), [API](phase10/API.md), [RASPBERRY_PI_INSTALLATION](phase10/RASPBERRY_PI_INSTALLATION.md) |
| SDR receiver | [phase12/SDR_ARCHITECTURE](phase12/SDR_ARCHITECTURE.md), [SDRPLAY_WINDOWS_SETUP](phase12/SDRPLAY_WINDOWS_SETUP.md), [FIELD_TEST_TODAY_HE](phase12/FIELD_TEST_TODAY_HE.md) |
| Station Map | [station-map/ARCHITECTURE](station-map/ARCHITECTURE.md), [PRIVACY](station-map/PRIVACY.md), [OFFLINE_MAPS](station-map/OFFLINE_MAPS.md), [FP2 redesign and online maps](development/STATION_MAP_FP2.md) |
| Home Station | [home-station/README](home-station/README.md), [RASPBERRY_PI_INSTALL](home-station/RASPBERRY_PI_INSTALL.md), [BACKUP_RESTORE](home-station/BACKUP_RESTORE.md) |
| Memory (firmware) | [FP3 resource study](fp3/RESOURCE_STUDY.md), [memory/BASELINE](memory/BASELINE.md), [STACK_REPORT](memory/STACK_REPORT.md), [MEMORY_DASHBOARD.html](memory/MEMORY_DASHBOARD.html) |

## History (superseded, kept for reference)

`docs/integration/` (Phase 9), `docs/phase10/`–`docs/phase13/`, `docs/coordination/` (Sessions 1–3 of Phases 12–15),
the `CHATGPT_HANDOFF*.md` files. Files that a newer document replaces carry a "Superseded" note at the top.
