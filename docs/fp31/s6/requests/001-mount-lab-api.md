<!-- SPDX-License-Identifier: MIT -->
# 001 (to S4): mount the lab and offline-map routers

**Status 2026-12-24: met by S4's extension loader.** `routers/lab.py` and `routers/maps.py` define `build(ctx)`; in an
isolated merge with `bd4a6ab` both mounted with no edit to S4 files. The text below is the original request.

**Files:** `gateway/vgw/m17link_vgw/api/__init__.py`, new `api/routers/__init__.py`.

**Change**, inside `create_app`, **before** the SPA catch-all route (registered later, it would swallow these paths):

```python
from .routers import lab as lab_routes, maps as map_routes
from ..lab import LabService, LabStore
from ..lab.recorder import Recorder

store = LabStore(Path(data_dir) / "lab.sqlite3")
service = LabService(store, allow_location=<station may_show_location(callsign)>)
recorder = Recorder(store, local="B", callsigns={"A": <peer>, "B": <own>}, category=<"SIMULATION" for the simulator,
                    else "HOST">, gateway_position=<fixed position or None>, mode_requested=<configured mode>,
                    boot_id=<boot id>)
gw.bus.listen(recorder.on_event)
app.include_router(lab_routes.create_router(service, viewer=viewer, admin=admin, recorder=recorder,
                                            audit=<(user, action, detail) -> gw.log>))
app.include_router(map_routes.create_router(<list of installed map sources>, viewer=viewer))
```

`provider_info` and `spectrum` are optional arguments of the lab router. The recorder never sets `HARDWARE` by itself:
that category is the operator's decision.

**Why:** the router registry is S4's. **Contract:** C15 (roles, CSRF through the existing `admin` dependency, audit).
The lab uses its own database file, so no gateway schema migration is needed.

**Test that shows it:** `gateway/tests/integration/test_fp31_s6_lab_api.py` mounts the routers the same way. After
mounting, add a test that `GET /api/v1/lab/experiments` returns 401 without a session and 200 as viewer, and that
`POST /api/v1/lab/demo` without a CSRF token returns 403.
