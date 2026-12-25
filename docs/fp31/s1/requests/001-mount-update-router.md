# Request 001 (to S4): mount the update API

**File:** `gateway/vgw/m17link_vgw/api/__init__.py`
**Change:** after `admin` is defined: `from .routers.update import build_router` and
`app.include_router(build_router(viewer, admin, gw.log))`, before the static files are mounted. If `api/routers` should
be a regular package, add its `__init__.py`; check that the release build includes the folder and `update/`.
**Why:** the web update API exists but no URL reaches it.
**Contract:** fp31 C15 (auth, CSRF, second confirmation), C7.
**Test:** `tests/fp31_updater/test_web.py`; then a viewer gets 403 on `POST /api/v1/update/jobs` in the real app.

**Settled** (2026-12-24): the module has `build(ctx)` and `NAME = "update"`; S4's loader mounts it. Nothing is asked of S4.
