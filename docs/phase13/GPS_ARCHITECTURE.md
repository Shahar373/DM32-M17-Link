# GPS and position — architecture (Phase 13 design)

Status: **design only**. Nothing in this document is implemented in Phase 12.4, and no position is sent, stored or
shown by any M17Link code path that was not already there. No real personal location appears in this repository;
examples use fictional coordinates in open ocean.

## Principles (non-negotiable)

1. **No automatic location sharing.** A position leaves the radio only when the operator performs an explicit,
   single action for that one transmission ("Send my position" → confirm). There is no setting that makes it
   automatic.
2. **No background transmission.** No beacon, no periodic report, no position attached to other messages, no answer
   to a remote "where are you" request without the operator confirming on the radio.
3. **Coarse by default.** The default precision is a 6-character Maidenhead locator (about 5 × 2.5 km). Full precision
   is a per-send choice, shown on the confirm screen.
4. **Visible.** The confirm screen shows exactly what goes out (locator or coordinates, to whom, on which channel).
   The Sent list keeps a record of each position sent.
5. **Receive is not consent.** A received position is shown to the operator who received it. Forwarding it anywhere
   else (Telegram, a map service) needs its own opt-in, off by default.
6. **Channel access unchanged.** A position message goes through the same M17 message pipeline and CSMA as a text.

## What exists today (Phase 12.4)

| Piece | Where | State |
|---|---|---|
| NMEA parsing, fix, satellites | RadioFoundry `core/position/` (`nmea.c`, `nmea_sky.c`, `position.c`) | upstream, built with `CONFIG_GPS` |
| DM32 GPS driver | RadioFoundry `boards/dm32/board.c` (`hrc_gps`; "the module is fitted, but say so only once it has been heard") | upstream. **Whether the operator's DM32 has a working module is not verified** |
| Manual fixed position | RadioFoundry position settings | upstream |
| M17Link VD message type `LOCATION` (2) | `firmware/apps/m17l_vd.[ch]`, `host/sdk/python/m17link/vdata.py` | encode/decode and range checks only; the header comment already says "only ever sent after an explicit opt-in". No UI sends one |
| Gateway contact table lat/lon columns | `gateway/m17link_gateway/` | stores what a simulated station reports; no real data |

## Proposed data flow

```
GPS module / manual position / host NMEA (USB)
        │  (radio: position task; RadioFoundry core/position)
        ▼
position snapshot  ── read on demand only, never polled for sending
        │
        ▼  operator: Messages > Send position > choose precision > confirm
M17Link VD LOCATION (lat_e7, lon_e7, optional alt, flags: precision)
        │  same pipeline as a text: m17l_msgr → radio_req_m17_packet_send → CSMA → air
        ▼
receiver (radio / SDR receiver / gateway)
        ├─ radio: shows distance and bearing in the message detail
        ├─ SDR receiver: logs it in the session; Telegram only if [telegram] forward_positions = true (default false)
        └─ Studio: station map (STATION_MAP_DESIGN.md)
```

Precision travels in the VD `flags` byte (proposal: bits 1–2 = 0 full, 1 locator-6, 2 locator-4), and coarse values
are rounded *before* encoding, on the radio, so full precision is never on the air unless chosen.

M17's own LSF META field can also carry GNSS data. Using it would attach position to the LSF of a transmission, which
is closer to automatic sharing; it stays out of scope unless a later decision, with the same confirm rule, says
otherwise. Its exact layout must be checked against the M17 specification version the radio implements before any
use.

## Cost and risk on the radio

- UI stack: the send screen must fit inside the existing UI stack gate (≥ 384 B free in the Hebrew profiles). The
  position read is a short copy under the position lock; no work in the audio task or ISRs.
- Flash: CONFIG_GPS is already in the build; the new code is a screen and a message type already defined.
- Messages stay ≤ 80 bytes; a VD LOCATION body is 11 bytes.

## Open questions (need the operator)

1. Does the operator's DM32 have a GPS module that reports a fix? (The radio's Tools > Position page shows it, read only.
   The debug link's position keys sit in the APRS view sections, which the M17Link profiles do not build.)
2. Is a locator-6 default acceptable, or should the default be locator-4?
3. Should a received position ever be forwarded to Telegram as a map pin (Telegram location message), or only as
   text?

## Tests to write with the implementation

- uiSim: the confirm screen in EN and HE at 240×320, each precision; Back sends nothing.
- Unit: rounding to locator precision happens before encoding; full precision only with the flag.
- Unit: no code path sends LOCATION without the confirm token (grep-able single entry point).
- SDR: LOCATION from a non-allow-listed source is never forwarded; forwarding off by default.
- Fixtures: fictional ocean coordinates only (e.g. 0.5° S, 23.5° W), labelled SYNTHETIC.
