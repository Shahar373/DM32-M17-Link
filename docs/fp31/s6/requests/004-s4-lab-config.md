<!-- SPDX-License-Identifier: MIT -->
# 004 (to S4): lab settings and backup

1. A `[lab]` config section: database size limit, free disk to keep, records per experiment, research directory,
   uncertainty limit. Today they are constants in `lab/store.py` and `lab/service.py`, and `<data_dir>/research/s5`.
2. Say whether `<data_dir>/lab.sqlite3` belongs in the gateway's backup and restore. It holds coordinates.
3. When S6 and S4 are merged, CI should run `gateway/tests` on the merge: the lab module once failed to mount (a missing
   import) and only the merge showed it. A test on S6's branch now calls `build(ctx)`.

**Contract:** C13, C15. **Test that shows it:** `GET /api/v1/features` lists `lab` and `maps` as available.
