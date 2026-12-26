<!-- SPDX-License-Identifier: MIT -->
# 005 (to S4, copy S7): what revision 2 still needs before CPS or Studio can take the cable from a gateway

Seen at `60333a17`. All fail closed today: **S2 refuses the gateway** (`gateway_too_old`) and opens nothing.

| # | File | Change | Why |
|---|---|---|---|
| 1 | `core/radio_lease.py` `snapshot()` | add `extra_lock_dirs` (list; the existing directories) | C3 rule 3; `UPDATER_REVIEW` S4-1 |
| 2 | `capabilities.py` | `contracts.fp31 = 2`, with 1 and S4-2, S4-3 | C3 rule 2 |
| 3 | `host/sdk/python/m17link/lease.py` `hold_port` | accept `extra_lock_dirs` | so that every requester shares one implementation |
| 4 | `devlock.default_run_dir()` | prefer an existing `/run/m17link` | a user who cannot write `/run` locks in a temporary folder while the service locks in `/run/m17link` |
| 5 | `devlock.key_for()` | `\\.\COM5`, `com5`, `COM5` give one key | one lock per cable |

S2 handles 4 and 5 for its own programs (`domain/lease.py`: `lock_dirs`, `canonical_port`); other users of `hold_port`
do not. Test: `gateway/tests/integration/test_fp31_s2_lease.py`; it simulates 1 and 2 with a stand-in that should be
deleted when they land (`test_the_gateway_is_refused_as_merged` then changes to expect success).
