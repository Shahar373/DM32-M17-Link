# Request 008 (to S4; a run for S7): a lock folder that cannot be seen must not disappear

**S4, `core/radio_lease.py` `_extra_dirs()` and `radio/devlocks.py`** (at `39d0f85`): both keep a configured folder only
if `os.path.isdir()` is true. It is false for a folder the gateway's user may not look at, so the grant omits it and no
requester can know about it. Change: leave a folder out only on `FileNotFoundError` from `os.stat`; name it otherwise (the
requester then refuses), and have the gateway itself treat it as held.

**S4, `m17link.lease.hold_port`:** `DeviceLock` creates a missing directory. For a named `extra_lock_dirs` entry it
should raise instead. The updater checks that each folder exists before calling it.

**Install:** the updater's user (`m17gw`) needs write access to `/var/lib/m17link-gateway/run` wherever a Phase 10
gateway was installed. Without it every update is refused.

**S7:** please run independently `test_updater_scenarios.py::test_a_named_folder_that_cannot_be_locked_ends_the_job` and
`tests/fp31_updater/test_lock_folders.py` (includes real permission refusals) over S1's new head.
