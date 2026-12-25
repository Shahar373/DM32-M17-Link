<!-- SPDX-License-Identifier: MIT -->
# S4 enabling work: how other sessions plug in

Contracts `fp31-contracts 1`. Evidence for everything here: HOST / SIMULATION (simulated DM32). Nothing ran on a radio or a Pi.

## API routers (S1, S2, S6)

Add `gateway/vgw/m17link_vgw/api/routers/<area>.py` (your paths in `ownership.json`). Nothing else is edited.

```python
from fastapi import APIRouter, Depends

NAME = "update"                              # optional; default is the module's name
EVENT_TYPES = {"update.job": "a job changed state"}   # optional; names start with NAME.

def build(ctx):
    r = APIRouter(prefix="/api/v1/update")

    @r.get("")
    async def state(_=Depends(ctx.viewer)): ...

    @r.post("/start")
    async def start(u=Depends(ctx.admin)):
        ctx.audit(u, "update start", {...})
    return r
```

`ctx` has `gw`, `cfg`, `viewer`, `admin`, `actor`, `audit()`, `websocket()`; `startup(ctx)` / `shutdown(ctx)` are optional.
A module that declares no role, changes state without `admin`/`actor`, leaves `/api/v1/`, takes an existing path, declares
a raw WebSocket or fails to import is **not mounted**; `GET /api/v1/features` reports the problem and the gateway runs on.

## Web features

Add `gateway/frontend/src/features/<area>/index.tsx`, default-exporting a `FeatureModule` (`features/types.ts`): `id`
(the folder), `catalog` (`he` required), `routes` and `nav` under `/<id>`, and optionally `requires` (your server module's
NAME: without it the page and menu entry are not offered). Text: `useFeatureText(catalog)`. `useFeatures()` gives
`GET /api/v1/features`; a radio capability that is `null` is unknown. `MapPage` and the telemetry pages stay where they are.

## Serial lease (`fp31.lease` v1)

| Call | Role | Body |
|---|---|---|
| `GET /api/v1/radio/lease` | viewer | |
| `POST /api/v1/radio/lease/release` | admin | `owner` (`updater` `cps` `studio` `diagnostics` `manual`), `purpose`, `claim_within_s` (120), `resume_if_unclaimed` (false) |
| `POST /api/v1/radio/lease/resume` | admin | `generation` |
| `POST /api/v1/radio/lease/cancel` | admin | `generation` (only while nothing has taken the lock) |

Then, in your own process:

```python
from m17link import lease
with lease.hold_port(s["port"], "updater", "firmware update", run_dir=s["lock_dir"], generation=s["generation"]):
    ...  # open the port here, close it before leaving
# then POST resume with the same generation
```

States: `gateway → releasing → released → held → returned → gateway`, and `expired`. The gateway **never** resumes by
itself once anything has taken the lock, including after your process dies or the gateway restarts. A hand-over is
refused when the radio does not confirm that it is disarmed (`stop_unconfirmed`), when another program already holds the
port (`port_busy`) or while another lease is open (`lease_busy`). Queued messages and voice are held, receipt repeats
stop, and HD DATA transfers are treated as after a restart.

`m17link.lease.hold_port` also works with no gateway. **External flash tools do not take this lock**: whoever runs one
must hold it around the tool (S1).

## Compatibility notes

- No database migration. The lease state is one row in the existing `kv` table.
- **Rolling back to an FP3 gateway while a lease is open:** that gateway does not know the lease and opens the port.
  Resume (or finish the job) before rolling back.
- An FP3 radio (`5ea1b0d`) reports none of the FP3.1 capability bits (20–22); those functions read as unavailable.

## Since revision 2

The lease snapshot has `extra_lock_dirs` and `problem`; new errors `resume_failed` and `close_failed`; a `releasing` lease
with a `problem` accepts `resume` and `cancel`. A module without `build(ctx)` can be wired in `api/adapters.py`.
