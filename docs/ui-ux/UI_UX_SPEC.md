# UI/UX specification

There are two user interfaces:
1. **the DM-32UV's own screen**: a design, prototyped in `tools/ui_mock/`
2. **M17Link Studio** on the desktop

## 1. DM-32UV radio UI

**Display:**
- 240×320 portrait.
- Safe area 220×310, because the bezel hides 10/10/5/5 px.
- 16 colours, as in RadioFoundry's 4-bit frame buffer.
- Fonts: anti-aliased, large for the frequency, 9×18 for lists.

**Status:**
- The design simulator (`tools/ui_mock/dm32ui.py`) is **SIMULATION_VERIFIED**. It renders with Pillow and drives
  every screen through the same key handler that the tests use.
- RadioFoundry PR 1593 already has most of these screens (27 of them M17), which we reuse. The two it lacked,
  `host_link` and `host_tx_confirm`, are now firmware screens in overlay 0002 (SIMULATION_VERIFIED in RadioFoundry's
  `uiSim`, not yet seen on a radio): see [FIRMWARE_UI.md](FIRMWARE_UI.md) for the screenshots, tests and the map of
  all 22 scenarios.

### Keys
| Key | Home | Lists | Dialogs |
|---|---|---|---|
| UP / DOWN | Frequency step: 12.5 kHz for FM/DMR/M17, 25 kHz for airband/broadcast | Move | – |
| OK | – | Select | Confirm |
| BACK (red) | – | Up one level | Cancel |
| MENU (green) | Menu | Menu | – |
| P1 | Switch VFO A/B | – | – |
| PTT | Transmit, or show why not | Same | Same |

### Screens
Gallery: `docs/ui-ux/screens/<name>_{dark,light}.png`, 22 scenarios × 2 themes. The goldens in `tests/golden/ui/` are
the same images.

| Screen | Content | Rule |
|---|---|---|
| `home_dual_vfo` | Two VFOs (A active, B dim), mode badge, frequency, tone/TG/CAN, RSSI bar, battery, zone | The active VFO is highlighted |
| `menu` | Mode, Zones, Contacts, Talkgroups, M17, Scan, Last Heard, Host Link, Diagnostics, FM Repeater, DMR Repeater, Theme | |
| `mode_selector` | FM, DMR, M17, AIRBAND, BCAST FM | Choosing AIRBAND or BCAST moves the VFO into that band |
| `airband_rx_only` | Header **"AIRBAND - RX ONLY"**, AM 25 / 8.33 kHz, squelch and RSSI, "Transmit is disabled in this band by firmware and board" | Never shows a TX element |
| `airband_ptt_refused` | PTT banner "AIRBAND - RX ONLY" | PTT never keys |
| `bcast_fm_rx_only` | "BROADCAST FM - RX ONLY", WFM via RDA5807M; PTT banner "BROADCAST - RX ONLY" | Same |
| `fm_repeater` | Name, RX, TX with offset, TX tone, RX tone, power, bandwidth | Editable from the keypad. To add when porting: DCS, custom split, 1750 Hz burst, reverse, talkaround, BCL, TOT (all exist in RadioFoundry's codeplug) |
| `dmr_repeater` | Name, RX, TX, colour code, timeslot, contact, RX group | To add when porting: admit criteria, talker alias, roaming |
| `talkgroups`, `contacts`, `zones` | Lists | |
| `m17_menu`, `m17_stream`, `m17_sms`, `m17_bert` | Stream status (SRC, DST, CAN, mode, FN, LICH, BER estimate, META), messages, receiver BERT | The stream screen says "BER is an FEC estimate, not measured"; the BERT screen shows measured PRBS9 errors. Modes that are not written (voice+data 1600, stream data) must not be offered when porting |
| `scan` | Scan list with current channel and hits | |
| `last_heard` | Mode, ID/callsign, time, RSSI | |
| `host_link` | Link (KISS M17 v0.1 + M17L v1), port, host TX armed/pending/disarmed, build (RX-only or TX capable) | Softkey DISARM while armed |
| `host_tx_confirm` | "Allow the connected computer to transmit with this radio?", callsign, channel, "Disarms on power-off, channel change or DISARM"; BACK: no, OK: allow | **The only way host TX gets armed** |
| `diagnostics` | Battery, temperature, RSSI, firmware, profile, uptime | To add when porting: RAM and stack headroom |
| `rx_only_build_ptt` | "TX INHIBITED (RX-only build)" | |
| `home_transmitting` | Red TX bar with timer | |

### Themes
| Role | Dark | Light |
|---|---|---|
| Background | #0A0C10 | #F5F6F8 |
| Text | #E1E6EB | #14161A |
| Accent | #40AAFF | #0064C8 |
| OK | #50C878 | #148C3C |
| Warning | #FFBE28 | #B46E00 |
| Bad / TX | #F04646 | #C81E1E |

Every state is shown with text as well as colour. TX is always red, together with the word "TX".

### Tests (`tests/integration/test_ui_mock.py`, 51 tests)
- **Navigation:** every menu entry reachable; BACK returns.
- **Safety:**
  - airband and broadcast never transmit, whatever the inhibit state
  - the RX-only build never transmits
  - M17 needs a callsign
  - host TX needs an OK on the radio, and BACK cancels it
- **Screenshot regression** against the goldens. Tolerance: under 1 % of pixels may differ by more than 40 levels.
- **Synthetic marker:** every rendered image has the footer "SYNTHETIC DEMO DATA".

## 2. M17Link Studio
PySide6 (Qt 6). Screenshots are in `docs/ui-ux/studio/`.

| Tab | Content |
|---|---|
| Dashboard | Source, state, station (SRC→DST, CAN), counters, drop counter |
| Timeline | Events over time |
| Packets | Decoded packets with CRC result, SMS text |
| Frame inspector | Selected event: LSF fields, LICH, FN, payload hex, FEC corrected bits, trusted flag |
| Signal | Spectrum and waterfall, eye diagram, symbol histogram |
| CPS | Channel table, validation, JSON/CSV import and export, experimental qdmr YAML export, and "Write to radio…" |

**Rules:**
- **Synthetic data is labelled.** A "SYNTHETIC DATA — generated by M17Link's own encoder. Not a recording, not a
  hardware result." banner shows whenever the source is the demo or a SigMF file marked synthetic.
- **Bounded queues.** The decoder runs on a worker thread; the GUI polls. Dropped events are counted and shown.
- **Hardware writes.** "Write to radio…" refuses if validation has errors. Otherwise it shows the codeplug digest and
  asks the operator to type `WRITE <callsign>`. The approval token is bound to that digest. Then it stops: the write
  path is not implemented, by design, until the hardware gate.
- **CPS validation refuses:**
  - TX in 65–136 MHz
  - TX outside 136–174 and 400–480 MHz
  - bad colour code or timeslot
  - a bad M17 callsign or CAN
  - a bad CTCSS tone
  - dangling zone entries
- Themes: dark and light, toggled from the toolbar.
