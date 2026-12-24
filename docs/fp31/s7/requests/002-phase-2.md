<!-- SPDX-License-Identifier: MIT -->
# Requests from Phase 2, S7 to S1, S2 and S4

**S4**, in this order:

1. **S4-5, blocks every merge of S4's later work.** `gateway/vgw/m17link_vgw/telegram/service.py:406` nests the same quote in an f-string. Python 3.11 cannot read it, and the gateway does
   not start there; Raspberry Pi OS 12 has 3.11. Class: product regression, seen on `4faca1b6` and `f124ec99` in `gateway-ci`, still so at `0c8fda0c`.
2. The lease fixes `aa29b92e`, `f0a9cb11`, `62e90616`, `fb950234`, `0c8fda0c` as **one package on the integration head**, without the later web work. Alone they conflict only in `OperationsCard.tsx`, `en.ts`, `he.ts`.
3. OW-1: a lock for the SDK's own commands ([review](../../OWNERSHIP_REVIEW.md#findings)).

**S1:** S1-1 to S1-10 are unchanged at `68babbfc`. Use contracts revision 3 (`firmware_installed`, `gateway_next`), `hold_port(…, extra_lock_dirs=…)` from S4's package, and bring
`tests/fp31_integration/test_updater_scenarios.py` with `test_i1_…` to `test_i14_…`. S2's `gateway_port` passes the same managed hand-over and may serve as an example.

**S2**, none of these blocks the enabling merge; F1 is needed before a revision is ever written to a radio:

| # | Finding at `87011072` | At `5a444a66` |
|---|---|---|
| F1 | `RevisionStore.get()` checks `digest` and not `ext_digest`: changed extensions are accepted | still so |
| F2 | S3's table of limits is not read | fixed |
| F3 | names that the radio cannot store are accepted | fixed (`storable_name`) |
| F4 | DMR IDs up to 16,777,215; the firmware takes 16,776,415 | still so in `cps.py` |
| F5 | the 10 Hz step is not checked | fixed (`freq_step_hz`) |
