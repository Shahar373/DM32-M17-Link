<!-- SPDX-License-Identifier: MIT -->
# S2 audit: Studio, CPS, packaging, adapters, the two gateways

Base `d3c3c176`. Read from the code; nothing was run on hardware.

## Reused

| What | Where | How |
|---|---|---|
| Codeplug model v2, CSV, digest, verified backup, refused radio write | `m17link/cps.py` | unchanged format; `Issue` gained `code` and `params` |
| Device lock | `m17link/devlock.py` | used as it is (serial lease, revision store lock) |
| Web stack: React, TypeScript, Vite, Tailwind, RTL | `gateway/frontend/` | the CPS screens are one feature, built by the gateway app and by the Studio app |
| FastAPI, roles, CSRF | `vgw/api` | the CPS router takes the gateway's `viewer` and `admin` dependencies |
| Per-user data folder, launcher conventions | `tools/apps/m17link_apps.py` | same `%LOCALAPPDATA%\M17Link` |

## Incompatibilities and gaps

| Finding | Effect | Handling |
|---|---|---|
| Studio's `CpsView` is English, has no undo, diff, revisions or references on rename; its CSV import replaces channels even when rows failed | not reused | left in the old Studio; the new application does not call it |
| `Codeplug.from_json` builds `Channel(**keys)` | an added key breaks older readers | FP3.1 fields live in `ext`, beside the v2 document |
| Backup digest covers the v2 document only | `ext` needs its own | `ext`, `ext_sha256` beside it |
| No supported protocol reads or writes the DM32 codeplug | no hardware read or write | disabled with a reason; simulated adapter |
| Firmware limits (counts, name bytes, Hebrew) are not in this repository (the codeplug code is in the pinned upstream) | cannot be enforced | `None` until S3 publishes an `fp31.limits` file |
| `vgw` (:8480, roles, CSRF) and the Phase 10 gateway (:8017, different message states, no roles) | Studio's hub, Home Station and launcher point at Phase 10 | the new application talks to `vgw` only; Phase 10 is untouched |
| `messenger_view.py`, `quick_replies_view.py` open serial ports without the lock (C3, X-11) | two writers on the PTT line | not fixed here: old views; see the hand-off |
| Windows delivery is batch files and a Python installed by hand | not for a non-developer | a self-contained build (`tools/windows/studio/`) |
| `host/sdk/python/pyproject.toml` lists its packages | an installed SDK would miss `m17link.domain` | request 001 to S4 |
