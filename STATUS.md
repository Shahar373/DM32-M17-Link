# Status

**2026-12-22 · Field Preview 2.1 is a software release candidate** on branch `integration/field-preview-2.1`. It joins seven development branches.
**Nothing in FP2.1 has run on a radio or on the Raspberry Pi.** `develop` and `main` are unchanged.

**Field Preview 3.1** is being integrated on `integration/field-preview-3.1`: [fourth host candidate `83e6afc9`, accepted by the independent review for tests on a computer](docs/fp31/CANDIDATE_4_READINESS.md), [state of its sessions](docs/fp31/COORDINATION.md). [Package for Windows and the plan for radio A](docs/fp31/windows-prep/README.md). Not released, not on any radio or Pi.

This is the only current status page. Details per feature: [feature matrix](docs/field-preview-2.1/FEATURE_MATRIX.md). Everything before this date:
[status history](docs/development/STATUS_HISTORY.md).

## What is in use, and what is ready to try

| | In use today (operator-reported) | FP2.1 |
|---|---|---|
| Handheld | DM-32UV with FP2, `m17link-preview-rc2-fp2` at `4720bd3` | `m17link-preview-rc2-fp21`: kept preferences and role, safe channel and zone deletion, live callsign check, report result. Tested on a host and in simulation. Install kit for two radios: rehearsed in simulation, nothing installed |
| Gateway | Raspberry Pi 5 with RSP1B, receive only: SMS, voice, GPS, DT1; user service, Tailscale | the same, plus readiness card, new dashboard, "delivery unknown", optional streets on the map |
| Second DM-32UV as gateway radio | not connected | software ready, tested against a simulated radio; every hardware step open |

"Operator-reported" means that the operator said so. No logs were supplied, the result was not reproduced by anyone else, and the commit that ran on the Pi was not stated.

## Components

| Component | State | Hardware |
|---|---|---|
| Firmware FP2 | release candidate; the image on the radio | flashed; no filled-in result sheet in the repository |
| Firmware FP2.1 | release candidate | none |
| Firmware FP3 base, `m17link-fp3-base` | experimental: FP2.1 with 48.9 KB less flash and 5.8 KB less RAM ([study](docs/fp3/RESOURCE_STUDY.md)) | none |
| Vehicle gateway, RSP1B | in use | operator-reported, 2026-12-22 |
| Vehicle gateway, DM32 · Pluto | tested in simulation | none with the gateway application |
| Station Map · Home Station | tested on a host | none on a Pi |
| SDR receiver | in use | operator-reported, 2026-12-14 (RSP1A), later RSP1B |
| Studio, SDK, CPS files | tested on a host and Windows CI | not used with a radio |
| Audio research | report and tools only; nothing in production | listening plan ready |
| HD voice receiver (research, `m17link-hd-*`) | host and simulation only; receive only; not in any production profile | none; [checklist](research/m17link-hd-voice-data/phase2/HARDWARE_VALIDATION.md) awaits approval |
| FP3 HD laboratory, `m17link-fp3-hd-lab` ([docs](docs/fp3/HD_LAB.md)) | research image: M17, HD voice and HD DATA reception, transmitter locked; HOST, SIMULATION and BUILD | none; [plan](docs/fp3/HARDWARE_PLAN.md) awaits approval |
| **FP3 full, `m17link-fp3-full`** ([docs](docs/fp3/FULL.md)) | RC1 evaluation candidate on `integration/field-preview-3` (TX inhibit on when nothing is saved): M17, HD LIVE (also over the serial cable), HD DATA and DATA ONLY, sending and receiving; all firmware findings of the independent review repaired, ST-02 in software only; HOST, SIMULATION and BUILD | none, never on air; [two-radio plan](docs/fp3/TWO_RADIO_PLAN.md) awaits approval |
| FP3.1: updater, codeplug reader, RF lab, `m17link-dedicated` and `m17link-engineering` | [host candidate](docs/fp31/CANDIDATE_4.md): HOST, SIMULATION, SYNTHETIC, BUILD | none; not approved for a radio |
| HD DATA on the computer ([docs](docs/hd-data/README.md)) | Gateway page, Studio tab, receive-only mode, SDR reception (`--hd`): SIMULATION and SYNTHETIC; off by default; real transmission disabled in code | none; nothing on air |
| Encryption, frequency hopping | paused, no code in any image | – |

## Open before hardware

1. Build the [install kit](docs/field-preview-2.1/BUILD_PREFLIGHT.md#lab-kit) on the operator's computer and compare the image hash.
2. Back up the second radio in its own folder ([how, Hebrew](docs/field-preview-2.1/INSTALL_HE.md)). Then the kit's checks with the real files.
3. Then [commissioning](docs/field-preview-2.1/HARDWARE_COMMISSIONING.md), in order.

## Open before a release

| Item | Who decides |
|---|---|
| Settings key `0x8D17` is a development key; a release needs one from RadioFoundry | RadioFoundry |
| Licence of the c2fx codec tables | the table's author, or another codec |
| MBE / IMBE patents, only if that research goes on | legal review |
| Commissioning stages 1 to 3 passed | operator |
| Merge into `develop`, then `main`: [plan](docs/field-preview-2.1/MIGRATION_PLAN.md) | operator |

## Status words

IMPLEMENTED (code exists) · BUILD_VERIFIED (builds for the radio, size and stack checked) · HOST_VERIFIED (tests on a computer) · SIMULATION_VERIFIED (simulated
radio or screens, synthetic data) · HARDWARE_VERIFIED (run by the operator, with evidence) · OPERATOR_REPORTED (the operator says it works, no evidence file) ·
NOT_VERIFIED · DESIGN_ONLY · PAUSED.
