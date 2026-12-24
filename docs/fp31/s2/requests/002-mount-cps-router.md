<!-- SPDX-License-Identifier: MIT -->
# 002 (to S4): mount the CPS router in the `vgw` gateway

- Files: new `gateway/vgw/m17link_vgw/api/routers/__init__.py`; `gateway/vgw/m17link_vgw/api/__init__.py`.
- Change: in `create_app`, after the `viewer` and `admin` dependencies exist:

```python
from .routers import cps
app.include_router(cps.create(cfg.gateway.data_dir, viewer=viewer, admin=admin,
                              audit=lambda who, what, target: gw.log("info", "config", f"{who} {what} {target}")))
```

  Match the `audit` arguments to `build_router` in `m17link/domain/webapi.py`. Leave `simulated` off in production.
- Body limit: `server.max_body_bytes` is 2,500,000. The CPS accepts imports up to 4,000,000 characters, so a large
  backup file is refused by the gateway first (413). Either accept that or raise the limit for `/api/v1/cps/*/import`.
- Needs request 001 (the package) first.
- Contracts: C8, C15. Test: `gateway/tests/integration/test_fp31_s2_cps_api.py` mounts it in the real app (cookie, CSRF, viewer role).
