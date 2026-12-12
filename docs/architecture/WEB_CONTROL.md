# Web Control and status

## What the radio already serves (RadioFoundry, unchanged)

The `daily` image builds RadioFoundry's HTTP server (`CONFIG_NET_HTTP`, `NET_WEBCTL`). It is reachable over PPP on the
programming cable, at the radio's link address. It serves:

| Path | What | Access (RadioFoundry `tcp-services.md` 5) |
|---|---|---|
| `/` | the front-panel page | the radio's own page |
| `/status` | state, channel, frequencies, mode, power, RSSI, battery, DMR IDs, LEDs, as JSON | any page (no position in it) |
| `/api/view?section=NAME` | any Debug Link view section, as JSON | the radio's page, and allowed pages on the host |
| `/api/screen.bmp` | the screen | same |
| `/ws` | the front panel: keys, encoder, status, receive audio | the radio's page or an allowed page **on the host computer only**; one client |

PTT from the front panel already exists in RadioFoundry, and it is restricted. It is accepted only from the computer
the radio is plugged into; a connection from beyond the host is reset. A press holds for 4 s unless the page repeats
it, and it is released after 180 s whatever the page does. Everything is released when the client goes away. It goes
through the input task like a key press, so the central TX gate, band limits and TOT apply, and an RX-only image
cannot key at all. M17Link does not change, extend or loosen any of this.

## What M17Link adds

1. **A read-only `m17link` view section (46)** (overlay 0002, `m17link_view()` in `core/m17link/m17link_rf.c`). It
   contains whether M17 KISS is built, whether this is an RX-only image, TX capability, the personality (M17 or
   APRS), the session, arming, a pending confirmation, the host-link mode, and the RX, TX and stream counters. It is
   readable over the Debug Link (`rfoundry_debug.py view m17link`) and over HTTP (`GET /api/view?section=m17link`),
   under the same origin rules as every other section. It has no write path: arming stays on the keypad. Cost: 632 B
   of flash, no RAM.
2. **A host-served status page** (`python -m m17link.webstatus --radio http://<radio> [--kiss COMx]`). It is one page
   in sections: device and firmware, TNC capabilities, radio state, mode, channel, frequencies and repeater shift, DMR
   IDs, RF metrics, battery, the M17 host link, packet statistics, network and services, resources (task stacks), and
   faults (crash, reset, watchdog). Every value shows its source (`radio /status`, `radio /api/view`,
   `KISS GET_INFO`, ...). A value nobody reported is shown as **unavailable**, never guessed. M17 contacts and
   messages belong to the host application (Studio, SDK) and are listed as unavailable on this page.
   - Read only: GET and HEAD. Every other method gets 405. The page has no PTT, arming or settings.
   - It binds to 127.0.0.1 by default. Any other address prints a warning.
   - `--simulate` shows made-up values under a SIMULATION banner, and every field is labelled `simulation`.
   - Tests: `tests/sdk/test_webstatus.py` (field mapping, unavailable values, a read-only server, the simulation label,
     and a check that the page sends only GETs to the radio).

## Changing settings

Changes stay where they are validated today: the CPS (codeplug, with a backup and a verify), the radio's own menus,
and the Debug Link for the lab. This project adds no remote setter. FM and DMR repeater settings are codeplug
channels; Studio's CPS tab edits them offline and writes through the validated CPS path.
