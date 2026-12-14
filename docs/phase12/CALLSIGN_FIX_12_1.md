<!-- SPDX-License-Identifier: MIT -->
# Phase 12.1: Messages refused a valid callsign

## Symptom (DM32, `m17link-integration` at `b07c0f6`)

The on-radio Messages refused every send with "Needs an M17 channel and your callsign":
- with the callsign `SHAHAR` and `SHAHAR-1`
- in the M17 VFO and on stored channel 7

The debug view at the same time showed `mode=m17`, `m17.on=1`, `m17.run.call=SHAHAR-1` and `dst=ALL`.

## Root cause

RadioFoundry keeps two M17 settings sets (`core/radio/radio_m17.c`, docs/spec/m17-codeplug.md 1.1 and 1.2):

| Call | Returns | Callsign |
|------|---------|----------|
| `radio_m17_settings()` | the session settings | the session override (debug link op 44) only. It is empty after every boot and after a Settings write. |
| `radio_m17_in_force()` | the settings the engine runs with | the session override, else the codeplug record (Settings > My radio > M17 callsign), else the radio name's first word |

Both M17Link bindings read `radio_m17_settings()`:
- the Messages and Link test (`m17link_apps/m17l_rf_glue.c` `g_own`)
- the host TNC (`core/m17link/m17link_rf.c` `station()`)

The session callsign was empty, so both bindings returned no station address, and `m17link_ui.c` showed the toast before any submission. `m17.run.call` reads `radio_m17_in_force()`, which is why it showed the right callsign.

None of these was the cause: the hyphen, the channel type (VFO or stored), the destination, the delivery option, or the earlier BUSY (2) result.

## Fix

The fix adds `core/m17link/m17link_station.h` with `m17link_own_station(mode, call, why)`, a single answer used by both bindings. It reads the settings in force. It still requires:
- an M17 channel selected
- the engine running
- a standard station address (`m17_addr_encode_station`, which rejects broadcast `@ALL`, hash `#...` and reserved addresses)

The fix does not touch the TX guard, TX inhibit, Remote TX permission or any refusal path.

## Diagnostics (debug view, read only)

```
m17link.id.session=      session override (op 44)
m17link.id.stored=       codeplug record (Settings)
m17link.id.in_force=     callsign the engine transmits with
m17link.id.ui_m17=       1 if the UI's selected channel is M17
m17link.id.own=          callsign the Messages and host TNC use
m17link.id.valid=        1 if a send can have a source address
m17link.id.reason=       ok | not_m17 | engine_off | no_callsign | invalid_callsign | unstable
```

After the fix, the radio should show `m17link.id.session=` (empty), `m17link.id.stored=SHAHAR-1`, `m17link.id.in_force=SHAHAR-1`, `m17link.id.own=SHAHAR-1`, `m17link.id.valid=1` and `m17link.id.reason=ok`.

## Test

`tests/host/m17lStationTest.c` (overlay 0308, run by `make -C tests/host run`) drives the real radio core. It covers:
- a callsign from the record only (`SHAHAR`, `SHAHAR-1`)
- a session override
- a change at runtime through the Settings path
- a reboot
- no callsign (TX denied as before)
- an invalid callsign, broadcast and hash
- a non-M17 channel
- the engine off
- a stored channel, temporary mode and the VFO
- identical Messages and host addresses

It also checks that both bindings call the helper. Built against the pre-fix bindings, it fails in 12 checks.

## Size

`m17link-integration`:
- flash 751,804 B (+672 B vs Phase 11)
- RAM 184,200 B (unchanged)
- 0 warnings
- static stack check passes (UI task 392 B free, unchanged)
