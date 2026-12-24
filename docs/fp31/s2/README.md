<!-- SPDX-License-Identifier: MIT -->
# Session 2: Studio and CPS

Evidence: HOST, SIMULATION, SYNTHETIC. **Nothing was read from or written to a radio.**

| Document | What |
|---|---|
| [AUDIT.md](AUDIT.md) | what was reused, what did not fit |
| [WINDOWS.md](WINDOWS.md) | install (Hebrew), technology, build |
| [UPDATE_EXTENSION.md](UPDATE_EXTENSION.md) | the hook for S1 |
| [HARDWARE_PLAN.md](HARDWARE_PLAN.md) | what hardware must show |
| [requests/](requests/) | changes other owners must make |
| [screenshots/](screenshots/) | from `node tools/apps/studio_demo.mjs`, simulated radios |

## Architecture

```
React screens (gateway/frontend/src/features/cps)  ── one UI, Hebrew, RTL
   ├── Studio app: m17link_studio/manager, loopback + token
   └── Web CPS: vgw router routers/cps.py (mounted by S4, request 002)
                       │ /api/v1/cps
m17link.domain: model, validate, limits, edit (undo), diff, revisions, CSV, A↔B copy, lease, adapters
                       │
m17link.cps (unchanged v2 codeplug), m17link.devlock
```

## State

| Works (offline) | Simulated only | Missing |
|---|---|---|
| channels: add, edit, duplicate, bulk delete, reorder; zones, contacts, talkgroups, scan lists, profiles | reading a radio's configuration | a firmware protocol to read the codeplug |
| undo/redo, active-channel and last-channel guards, reference checks | writing it: preview, approval, backup, readback | a protocol to write it (contract C8) |
| CSV (Hebrew) and JSON import/export, backups, history, diff | device identity and capabilities | S4's lease release/resume API |
| A↔B copy without identity or private data | gateway lease hand-over (fake) | S1's updater; the update page is disabled |
| save refused on a stale revision; Windows package and installer | | mounting of the Web CPS (requests 001–003) |

## Limits from the firmware (S3 `cps_limits.json`, source evidence)

1024 channels, 68 zones, 80 channels in a zone (16 with older zone records), 1024 contacts and talkgroups together,
names of 16 bytes, 10 Hz steps. No scan lists in the radio (kept on the computer, warned). Hebrew names are refused for
writing; a Hebrew **alias** is kept on the computer.

Not handled yet: the radio has five power levels and the v2 codeplug has Low/Mid/High (the mapping is not defined);
M17 channel count is also limited by a settings area of 4096 bytes (no number published); an M17 channel is two
records on the radio, which a future write adapter must write together.
