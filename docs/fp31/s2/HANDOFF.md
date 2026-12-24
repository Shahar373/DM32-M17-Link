<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 2

- Branch: `feature/fp31-studio-cps`, base `d3c3c176`; enabling commit `87011072`. No PR.
- Done, not done: [README.md](README.md).
- Tests: `python -m pytest -q tests/fp31_studio`;
  `PYTHONPATH=gateway/vgw python -m pytest -q -c gateway/pytest.ini --rootdir gateway gateway/tests/integration/test_fp31_s2_cps_api.py`;
  `node tools/apps/studio_demo.mjs`; `python tools/fp31/check_ownership.py --session S2 --base d3c3c176`;
  workflow `fp31-s2-studio`.
- Contracts changed: none. Added: channel `ext.alias`; CPS API `/api/v1/cps`. Older files load unchanged.
- Requests: [001](requests/001-package-domain.md) (package), [002](requests/002-mount-cps-router.md) (router),
  [003](requests/003-cps-page-and-nav.md) (page and navigation).
- Open in code outside this work: the old Studio's `messenger_view.py` and `quick_replies_view.py` open serial ports
  without the device lock (on this cable the data line is PTT).
- Hardware checks: [HARDWARE_PLAN.md](HARDWARE_PLAN.md).
- Next: after S4 mounts the router, a browser test of `/cps`; a QtWebEngine spike on Windows, if a Qt window is wanted.
