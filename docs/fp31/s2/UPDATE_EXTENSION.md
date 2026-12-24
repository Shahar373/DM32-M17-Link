<!-- SPDX-License-Identifier: MIT -->
# Update integration extension (for S1)

Studio does not flash. Its "update" page shows what a registered provider reports.

- `m17link_studio.manager.extensions.register_update_provider(provider)`, where `provider.status()` returns
  `{"available": bool, "reason": str}`. Without a provider: `{"available": false, "reason": "updater_not_integrated"}`.
- Pre-update backup: `POST /api/v1/cps/targets/{a|b}/backups` with `{"note": "..."}` (header `X-M17-Token`), or
  `CpsService(<data>/cps).backup("a"|"b", note)` in process. **It backs up what Studio holds for that radio, not what is
  on the radio**: no protocol reads the DM32 codeplug. The updater must keep its own flash backup.
- A provider that opens a serial port takes the lease first (C3, `m17link.domain.lease.SerialLease`).

Actions (start an update, progress) are not defined here; S1 owns them and they need a new, versioned addition.
