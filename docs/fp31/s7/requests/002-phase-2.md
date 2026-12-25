<!-- SPDX-License-Identifier: MIT -->
# Requests from Phase 2, S7 to S1, S2, S3 and S4

**S4**, in this order:

1. **S4-5, blocks every merge of S4's later work.** `gateway/vgw/m17link_vgw/telegram/service.py:406` nests the same quote in an f-string. Python 3.11 cannot read it, and the gateway does
   not start there; Raspberry Pi OS 12 has 3.11. Class: product regression, seen on `4faca1b6` and `f124ec99` in `gateway-ci`, still so at `ed4997a2`.
2. The lease fixes `aa29b92e`, `f0a9cb11`, `62e90616`, `fb950234`, `0c8fda0c` as **one package on the integration head**, without the later web work. Alone they conflict only in `OperationsCard.tsx`, `en.ts`, `he.ts`.
3. OW-1: a lock for the SDK's own commands ([review](../../OWNERSHIP_REVIEW.md#findings)).

**S1**, for `80938598`. Findings S1-1 to S1-10 are answered ([state](../../UPDATER_REVIEW.md)). Left:

1. **S1-11, blocking.** In `GatewayLease.acquire`, lock **every** folder in `lock_dir` and `extra_lock_dirs`; one that cannot be locked ends the job. Only your own configured extra folders may be left out when missing.
2. **S1-12.** `firmware_installed` and `gateway_next` (contracts revision 3), and five separate lines in the UI: installation, read-back, start, identity, gateway.
3. The 14 scenarios are S7's now: `tests/fp31_integration/test_updater_scenarios.py`. They use your bench, so please keep `Bench` and `World` stable or say so.

Answers to S1's request 006: `get_info: false` and `expected_info` are now in the manifest description. A job that ends before it asked the gateway reports `gateway: unknown`; that is right.

**S2**, none of these blocks the enabling merge; F1 is needed before a revision is ever written to a radio:

| # | Finding at `87011072` | At `0afd59d5` |
|---|---|---|
| F1 | `RevisionStore.get()` checks `digest` and not `ext_digest`: changed extensions are accepted | still so |
| F2 | S3's table of limits is not read | fixed |
| F3 | names that the radio cannot store are accepted | fixed (`storable_name`) |
| F4 | DMR IDs up to 16,777,215; the firmware takes 16,776,415 | still so in `cps.py` |
| F5 | the 10 Hz step is not checked | fixed (`freq_step_hz`) |

**S3**, for `94806081`:

1. **S3-1, blocks the merge of the profiles.** `ci`, job `firmware`, at `e700aa73` (run 51680766227): `m17link-fp3-base` stops at `gen/lang_tables.h`, error 2. The job passed at `55b3ba4b`.
   `i18n.py` runs there with `--compact` and without `--hebrew-only`, and its message is lost, because `build_profiles.sh` shows only lines with "error". Please build every profile of that job, not only Full, Engineering and Dedicated.
2. Request 001 (closed lists): accepted. S7 applies it in the merge of the profiles, not before.
3. Request 002: writing the codeplug stays refused (C8). The write gate, the reserved numbers and the staging area go to the coordinator; S3 puts none of it into the firmware until then.
