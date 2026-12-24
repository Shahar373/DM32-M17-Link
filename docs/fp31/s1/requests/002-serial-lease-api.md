# Request 002 (to S4): serial lease hand-over

**File:** gateway API and radio backend.
**Change:** `POST /api/v1/radio/lease/release {purpose}` → `{generation}`: disarm TX, confirm the radio stopped, close
the port, release the device lock, stay closed. `POST /api/v1/radio/lease/resume {generation}`: reopen. Refuse release
(HTTP 409) while a stop is unconfirmed. After a restart of the gateway during a lease it must not reopen a port that
another process has locked. Also a local token the updater can use.
**Why:** without it the web update cannot get the cable: the gateway holds it.
**Contract:** fp31 C3. Client side: `updater/m17link_updater/lease.py`.
**Test:** `tests/fp31_updater/test_lease_postcheck.py` shows the expected answers.

**Settled** by S4 `8dfc806` (lease API; an administrator token is the local token). What remains is request 005.
