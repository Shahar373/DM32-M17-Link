# DM32 firmware UI: the design simulator's screens in RadioFoundry

The Phase 1 design simulator (`tools/ui_mock/`, 22 scenarios) specifies the radio's screens. RadioFoundry PR 1593
already has most of them as real firmware screens, so we port only what is missing and reuse the rest. The new
screens are in overlay 0002 (`core/ui/ui_menus.c`, `ui_svc.h`, `ui_nav.h`, `ui_app.c`), behind
`CONFIG_M17LINK_KISS`. They are rendered here by RadioFoundry's own UI simulator `uiSim`, built from the same
`ui_menus.c` that goes into the image, at the DM32's display class `240x320i10x5`.

**Status: SIMULATION_VERIFIED.** The screens are compiled into the Daily images and checked in uiSim. They have not
been seen on a radio.

## New screens (overlay 0002)

| screen (uiSim name) | where | what it does | screenshot |
|---|---|---|---|
| Tools row "M17 host link" | Hub > Tools, row 0 (the 0 key while no zone offer waits) | Value: Off, Host, TX armed, or APRS | [m17link_tools](firmware/m17link_tools.png) |
| `m17link` | Tools > M17 host link | Host connected or not (30 s); **Port:** what the shared serial port carries now (KISS, PPP (IP gateway), CPS (programming), hotspot, idle; Phase 3); host TX off / asked / ARMED / never (RX-only build); RX frames and packets; TX sent / refused / dropped; **Streams** keyed and their frames (host data and voice+data streams, Phase 3) | [idle](firmware/m17link_idle.png), [host](firmware/m17link_host.png), [armed](firmware/m17link_armed.png), [stream](firmware/m17link_stream.png), [PPP](firmware/m17link_ppp.png), [CPS](firmware/m17link_cps.png), [RX-only](firmware/m17link_rx_only.png) |
| `m17link` row "Disarm host TX" | while armed | Disarms at once | [armed](firmware/m17link_armed.png) |
| `m17link` row "Host link serves M17 / APRS" | only when APRS KISS is built too (`daily-aprs`) | Picks which KISS TNC the host link serves (`m17link_host_select`); switching disarms | [aprs](firmware/m17link_aprs.png) |
| `m17link-ask` | opens by itself when the host asks to transmit | "Allow the connected computer to transmit M17 packets with this radio? As <callsign>. Disarms on a channel change, 30 s without the host, or Disarm." Focus on **No**; BACK is No; only "Yes, allow host TX" arms | [ask](firmware/m17link_ask.png) |

Rules the code enforces:
- An RX-only build never shows the question. The UI answers No itself, and the TNC and the radio's TX gate refuse
  anyway.
- A request that goes away (the host gave up or went quiet) closes the question unanswered.
- The question opens once per request, not again while the TNC processes the answer.

## Navigation tests (in `make -C tests/host run-ui`, so RadioFoundry CI)

| script | checks |
|---|---|
| `ok 6 0` | Tools > 0 opens the host link page |
| `m17host:ask` then `ok` | the question opens by itself; OK on the default row is No: not armed, one answer |
| `m17host:ask down ok` | only "Yes" arms |
| `m17host:ask back` | BACK answers No |
| `m17host:rxonly m17host:ask` | an RX-only build never shows it and never arms |
| `m17host:armed ok 6 0 ok` | Disarm works |
| `m17host:aprs ok 6 0 ok` / `ok 6 0 ok` | the TNC can be switched only when APRS is built |
| `m17host:ask m17host:off` | a withdrawn request closes the question |
| `m17host:host ok 6 0` | the page says Port: KISS and shows no stream line before a stream |
| `m17host:stream ok 6 0` | stream count and frames shown |
| `m17host:ppp ok 6 0` / `m17host:cps ok 6 0` / `ok 6 0` | PPP, CPS and idle named on the page (why the TNC is silent) |

Persistence and invalid input: the arming state lives only in RAM (no setting stores it), so host TX starts disarmed
at every power-up; `tests/unit/test_m17link_port.c` checks that a freshly initialised port refuses host TX (nothing reaches the radio) and that a
request only becomes "pending" until the operator answers. The TNC pick is the only choice on the page and is refused
when APRS is not built (the `m17host:aprs` scripts). Each row's BACK is defined by RadioFoundry's list screen.

uiSim's `--layout` check (every gallery screen, every display class and theme) passes with the new screens: 11,975
screens, 0 problems (Phase 3; 11,825 in Phase 2). RadioFoundry's `uiFlowTest` (Tools numbering, zone offer on 0) still passes.

## Phase 6 screens (overlay 0006): Messages, Link test, Radio health, Band scope

Reached from Tools > M17 host link; the four rows come first there, and the Tools value shows "N new" for unread
messages. Built by `tests/host` target `uiSimApps` (uiSim plus the applications service and a simulated peer,
N0PEER, which answers receipts and echoes). Screenshots, 240×320: `docs/ui-ux/firmware/m17a_*.png`.

| Screen | Screenshot | What it shows |
|---|---|---|
| Hub rows | `m17a_hub.png` | Messages (unread count), Link test, Band scope, Radio health above the host-link rows |
| Inbox / read | `m17a_msgs.png`, `m17a_read.png` | newest first, unread marked; reading clears it; Reply and Quick reply |
| Compose / quick | `m17a_compose.png`, `m17a_quick.png` | explicit destination (Everyone or a callsign), "Ask for a receipt", Send "now, as a packet" or "with my next PTT" |
| Sent | `m17a_sent.png` | delivery state: queued, sent, delivered, failed |
| Voice insertion | `m17a_voice.png` | message queued for the next 1600 voice TX, sent in the data half without delaying voice |
| Stations | `m17a_stations.png` | heard stations with battery, position flag, signal and age |
| Settings | `m17a_settings.png` | what this radio reports (position is off until switched on) |
| Link test | `m17a_lt_ask.png`, `m17a_lt_run.png` | peer station and packets; "Start test (transmits)" opens a question that defaults to No ("Yes, transmit" to go); results on screen: round-trip loss, RX count, RTT, goodput; BER, frequency error and audio continuity in the SDK report |
| Radio health | `m17a_health.png` | battery, uptime, mode, RSSI, host link, 1600 timing and late halves, audio under/overruns, least stack and heap, watchdog gap, Remote TX, VD counters; unavailable values show "-" |
| Band scope (experimental) | `m17a_scope_tune.png`, `m17a_scope_novfo.png`, `m17a_scope_off.png` | stepped RSSI around the VFO; refuses outside the VFO and during TX, RX, scan, dual watch. Phase 7: in `m17link-daily` it is **off at every power-on** ("Trial: off. RX only"); OK on its screen, pressed on the radio, switches it on until power-off. A key injected by the host cannot. The hub row shows "Off (trial)" or "On" |

30 navigation flows run in `make run-ui` (27 from Phase 6; Phase 7 added `scope_off`, `scope_hostkeys` and
`scope_onrow`, and the earlier scope flows now switch it on first) (RadioFoundry CI and this repository's CI), among them: refusal when TX is
not authorized (`refused`), a missing callsign, the link-test question answered No or Back or pressed by the host's
keys (no transmission in every case), the responder switched on and off, and the band scope stopping on PTT and on
Back. They are simulations, not hardware results.

## The 22 design scenarios and their firmware screens

| design scenario | firmware screen (uiSim gallery name) | port |
|---|---|---|
| `home_dual_vfo` | `home_dual`, `home_dual_vfo` | existing |
| `menu` | `hub`, `tools`, `settings` | existing (different layout: RadioFoundry's hub) |
| `mode_selector` | `quick_fm`, `quick_dmr`, `m17_vfo_quick` | existing (mode is per channel or VFO, picked in Quick) |
| `airband_rx_only` | an AM channel in the air band (`am chhz:3,121500000`) | existing; see the airband note below |
| `airband_ptt_refused` | radio core `TXDENY_BAND` | existing in the radio core; see below |
| `bcast_fm_rx_only` | broadcast receiver (`bcast`; `UI_FEAT_BCAST`) | existing where the board has the receiver |
| `fm_repeater`, `dmr_repeater` | `channel`, `channel_tone_entry`, `channel_contact` (channel editor) | existing |
| `talkgroups`, `contacts`, `zones` | `contacts`, `zones`, `zone_channels` | existing |
| `m17_menu`, `m17_stream`, `m17_sms`, `m17_bert` | `m17_home`, `m17_rx*`, `m17_message_*`; BERT has no screen | existing (PR 1593's 27 M17 screens); BERT stays a host tool |
| `scan` | `scan_actions` | existing |
| `last_heard` | `recent`, `home_dmr_lastheard` | existing |
| `host_link` | `m17link`, `m17link_host`, `m17link_armed`, `m17link_aprs` | **new** |
| `host_tx_confirm` | `m17link_ask` | **new** |
| `diagnostics` | `diagnostics` | existing (RAM and stack headroom: not added) |
| `rx_only_build_ptt` | `m17link_rx_only`; PTT: radio core `TXDENY_RX_ONLY` / `TXDENY_AIR_NO_TX` ("M17: receive only") | existing deny + new page |
| `home_transmitting` | `tx` | existing |

**Airband note.** The DM32 board table (`boards/dm32/board.c`) makes 108–136 MHz receive-only, and the radio core
refuses PTT there with `TXDENY_BAND` before the transmitter keys. RadioFoundry's `radioCoreTest` (receive-only band)
and `boardBandTest` check this. uiSim's stand-in radio core does **not** model the band gate: with PTT held on a
121.5 MHz AM channel it draws "TALKING". That image is a simulator limitation, not firmware behaviour, so it is not
used as evidence either way. The airband regression evidence is the radio-core host tests, never uiSim.

## Reproduce

```bash
make -C firmware/_work/pr/tests/host uiSim
```

```bash
make -C firmware/_work/pr/tests/host uiSimApps
```

```bash
cd firmware/_work/pr/tests/host && ./uiSimApps --geom 240x320i10x5 --script "ok 6 0 down down down ok" --out health.png --scale 2
```

```bash
cd firmware/_work/pr/tests/host && ./uiSim --geom 240x320i10x5 --script "m17host:ask" --out ask.png --scale 2
```
