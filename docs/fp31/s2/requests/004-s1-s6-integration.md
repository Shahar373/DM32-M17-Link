<!-- SPDX-License-Identifier: MIT -->
# 004 (to S1, S6): what Studio needs to reach your screens

S1 (`68babbfc`):
- The router exposes `build_router(viewer, admin, ...)`; S4's gateway mounts modules with `build(ctx)`. Without it the
  gateway does not list `update`, and Studio shows the web updater as unavailable.
- The web page needs `features/update/index.tsx` (S4 `FeatureModule`, route `/update`).
- If the Windows Studio package should include the updater, say which files and dependencies (PySide6 is not bundled).

S6 (`b127bc80`): keep the module name `lab` and the web route `/lab`; tell S2 if either changes.
