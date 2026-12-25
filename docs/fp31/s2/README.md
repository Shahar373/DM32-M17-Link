<!-- SPDX-License-Identifier: MIT -->
# Session 2: Studio and CPS

Evidence: HOST, SIMULATION, SYNTHETIC. **Nothing was read from or written to a radio.**

| Document | What |
|---|---|
| [AUDIT.md](AUDIT.md) | what was reused, what did not fit |
| [WINDOWS.md](WINDOWS.md) | install (Hebrew), technology, build |
| [OPTIONAL_FEATURES.md](OPTIONAL_FEATURES.md) | updater, maps, RF lab: states and how Studio opens them |
| [CAPABILITY_MATRIX.md](CAPABILITY_MATRIX.md) | firmware limits and what each setting is |
| [ADAPTER_CONTRACT.md](ADAPTER_CONTRACT.md) | the boundary for a real codeplug protocol |
| [SERIAL_ACCESS.md](SERIAL_ACCESS.md) | who opens a port, under which lock |
| [HARDWARE_PLAN.md](HARDWARE_PLAN.md) | what hardware must show |
| [requests/](requests/) | changes other owners must make |
| [screenshots/](screenshots/) | from `node tools/apps/studio_demo.mjs`, simulated radios |

## Architecture

```
React screens (gateway/frontend/src/features/cps)  ── one UI, Hebrew, RTL
   ├── Studio app: m17link_studio/manager, loopback + token
   └── Web CPS: vgw router routers/cps.py (found by S4's router loader)
                       │ /api/v1/cps
m17link.domain: model, validate, limits, edit (undo), diff, revisions, CSV, A↔B copy, lease, adapters
                       │
m17link.cps (unchanged v2 codeplug), m17link.devlock
```

## State

| Works (offline) | Simulated only | Missing |
|---|---|---|
| channels: add, edit, duplicate, bulk delete, reorder; zones, contacts, talkgroups, scan lists, profiles | reading a radio's configuration, also as native records ([CODEPLUG_READ](CODEPLUG_READ.md)) | reading a real radio (hardware tests CPS-H1 to H3, serial transport, approval) |
| undo/redo, active-channel and last-channel guards, reference checks | writing it: preview, approval, backup, readback | a protocol to write it (contract C8) |
| CSV (Hebrew) and JSON import/export, backups, history, diff | device identity and capabilities | `contracts.fp31 = 2` on the gateway (request 005) |
| A↔B copy without identity or private data | the two revision 2 additions of the gateway (stand-in in tests) | S1's updater in this tree |
| save refused on a stale revision; Windows package and installer | | packaging of `m17link.domain` (request 001) |

## Limits from the firmware (S3 `cps_limits.json`, source evidence)

1024 channels, 68 zones, 80 channels in a zone (16 with older zone records), 1024 contacts and talkgroups together,
names of 16 bytes, 10 Hz steps. No scan lists in the radio (kept on the computer, warned). Hebrew names are refused for
writing; a Hebrew **alias** is kept on the computer.

The radio's five power levels are a separate field from the v2 Low/Mid/High, with no mapping
([matrix](CAPABILITY_MATRIX.md)). At most 255 M17 channels are accepted. An M17 channel is two records on the radio,
which a future write adapter must write together.
