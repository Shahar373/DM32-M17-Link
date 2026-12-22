<!-- SPDX-License-Identifier: MIT -->
# FP2.1 release candidate: notes

2026-12-22, branch `integration/field-preview-2.1`, from `integration/vehicle-gateway-rsp1b` at `ee7e340`. **Software only. No radio was flashed, nothing was
transmitted, no live Telegram account and no Pi was used.** No binary is published.

## What came in

| Branch · commit | Taken |
|---|---|
| `integration/field-preview-2` · `dba1767` | all; FP2's firmware and profile are unchanged |
| `feature/fp2-channel-management` · `af76282` | the settings record, its validation, part of the deletion guards |
| `feature/fp21-firmware-operations` · `1c509b2` | role, stronger guards, settings key, callsign check, report result |
| `feature/fp21-dm32-gateway-readiness` · `e9c3122` | all |
| `feature/fp21-gateway-control-center` · `b426b8c` | all, and the map service it was waiting for |
| `feature/fp2-station-map-redesign` · `e23da8c` | all |
| `research/fp21-audio-quality` · `fce7dea` | tools and findings; nothing in production code |

## New for the operator

- **Radio (FP2.1 only):** role, gateway, report settings and message preferences survive a restart. Channels can be deleted; a channel still in use is refused with the
  reason. A callsign is checked while you type. Statistics show what became of the latest report.
- **Still off after every start:** location sharing, Host TX, Remote TX, answering receipts, sharing battery.
- **Gateway:** a readiness card with five separate answers; a new dashboard, telemetry history and diagnostics; "delivery unknown" for messages and voice; street maps if you
  configure and choose them.
- **Station Map:** new live map, tracks and offline handling.

## Decisions and conflicts

| Conflict | Decision |
|---|---|
| Two settings formats, both called version 3 | one version 4 record; both old ones are read once. [Why](FIRMWARE.md#one-implementation-out-of-two) |
| The channel branch had added its features to the FP2 profile | not taken: FP2 stays as flashed; the features are in FP2.1 only |
| Overlays that changed our own files | moved to `firmware/rf_tree`; the build now refuses such an overlay |
| User services against a check written for system services | two rule sets; user units must not name a user, system units must |
| Online maps | off; provider hosts come from the configuration into the page's security policy |

## Fixed on the way

| Problem | Effect |
|---|---|
| `m17l_set_encode not linked` in CI, and two different image sizes | one cause: the overlays above |
| `[location] telegram_sources` was ignored on every backend but the RSP1B | changing to a DM32 could have sent other stations' positions to Telegram; a list now restricts everywhere |
| The Phase 10 uninstaller removed `/opt/m17link-gateway` | it would have deleted the vehicle gateway's program files; it now refuses |
| Leaving the gateway's map page during a zoom | error in the page |
| Studio pointed to a command that does not exist | text corrected |

## Build

Recorded in the next commit, from a clean build of this one.

## Tests

Recorded in the next commit.

## Known limits

- Settings key `0x8D17` is a development key. A release needs one assigned by RadioFoundry.
- The licence of the c2fx codec tables is open: images are for the owner's own use.
- There is no install kit for the FP2.1 image.
- Two copies of a text without an ID, received by two routes, are shown twice.
- A setting changed less than 3 s before power-off can be lost.
- A gateway older than FP2.1 refuses a configuration with `[maps]`.
- Web pages were checked in Chromium only.
- Everything else, per feature: [matrix](FEATURE_MATRIX.md).

## Going back

Radio: [ROLLBACK_HE](../field-preview-2/ROLLBACK_HE.md). Pi: [rollback](RASPBERRY_PI_DEPLOYMENT.md#rollback). Both keep their data: FP2 ignores the FP2.1 record, and the
database format did not change.
