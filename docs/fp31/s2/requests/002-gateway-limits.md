<!-- SPDX-License-Identifier: MIT -->
# 002 (to S4): two gateway limits the CPS meets

The router and the page are found by your registry; nothing is needed to mount them.

1. `server.max_body_bytes` is 2,500,000; the CPS accepts imports of 4,000,000 characters, so a large backup file is
   refused by the gateway first (413). Raise it for `/api/v1/cps/*/import`, or say that 2.5 MB is the limit.
2. A program other than the gateway that takes the cable on the Pi must be able to write the lock file in `lock_dir`
   (`/run/m17link`, files are mode 0640, owned by the gateway's user). Please state which user or group a CPS or updater
   runs as; otherwise a hand-over on the Pi ends in `lease_busy` for a permission error. Not tested on a Pi.
