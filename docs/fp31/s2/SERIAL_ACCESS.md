<!-- SPDX-License-Identifier: MIT -->
# Who opens a serial port, and under which lock

HOST and SIMULATION evidence only; no physical port was opened.

| Path | Opens | Lock | When |
|---|---|---|---|
| Studio tabs: messenger, quick replies, data only, file transfer | a chosen port | `port_guard` → `SerialLease` in every applicable directory | when the person connects; never at start-up |
| Studio manager and CPS service | none (ports are listed only) | – | – |
| CPS real-radio adapter | none (no protocol exists) | will use `gateway_port` or `SerialLease` | – |
| `tools/diagnostics/*.py`, SDK command-line tools | a given port | **none**; not S2 files | by hand |

Modes (C3 rule 1): `gateway_port` for a computer with a gateway, `SerialLease` for one without. Neither turns into the other.

## Remaining limits

- A gateway configured with its own `radio.dm32.lock_dir` cannot be found by a direct-mode program. On such a computer
  use the gateway-managed mode or set `M17LINK_RUN_DIR` to the same folder.
- A known lock directory that exists but is not writable makes direct mode refuse the port. That is intended.
- A program that does not use `devlock` (a vendor CPS, a terminal) is not excluded.
- Gateway-managed mode is unavailable with the merged gateway: [requests/005](requests/005-s4-lease-revision2.md).
- No Studio screen uses gateway-managed mode yet; it is the library the CPS write adapter will use.
