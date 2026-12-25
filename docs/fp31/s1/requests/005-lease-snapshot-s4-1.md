# Request 005 (to S4): what a managed update is waiting for

**File:** `core/radio_lease.py`, `capabilities.py`, `host/sdk/python/m17link/lease.py`.
**Change:** UPDATER_REVIEW S4-1: `extra_lock_dirs` (a list of directory paths) in every lease snapshot, and
`contracts.fp31 = 2` in `GET /api/v1/features` once S4-1 to S4-3 are in. S1 locks each listed directory itself with the
existing `hold_port`; an extra argument of `hold_port` is welcome but not needed.
**Why:** below revision 2 the updater refuses the hand-over (C3 rule 2), so **no gateway-managed update can run today**.
**Test:** `tests/fp31_updater/test_s4_integration.py`: its `stand_in` fixture stands aside once the gateway reports 2.

Smaller: `features/update/` needs no `index.tsx` (yours registers it); `api/adapters.py`'s `update` entry is now unused
and can be removed.

**Settled** by S4 `aa29b92` (in `0c8fda0`), tested. Open until it is in the integration branch.
