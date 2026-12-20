# Answers to the SDR session's interface questions (F2, GET_DEVICE, stream loss)

Status: verified by reading the source on `develop` plus the overlays; **not executed on a radio** (no HARDWARE
result). Where a statement comes from the RadioFoundry tree at the pin, it says so; that tree is not in this
repository, so those citations are `path:line` inside the pin `56417e3e` with the overlays applied
(`firmware/overlays/`). Labels follow the SDR proposal: MEASURED, DECLARED, DERIVED, INFERRED.

## 1. Which F2 statement is true?

Both documents describe the same thing from two sides; the roadmap's wording is out of date for the **packet** path.

- A CRC-valid, unencrypted packet is forwarded to the host on KISS port 1 (RAW packets also on port 0) when a host
  session is open and the packet passes the channel CAN filter. Source: `firmware/overlays/0002-m17link-kiss-host-data-path.patch`
  (`give_packet`: CAN reject is counted and dropped, encrypted is dropped "for every consumer", otherwise
  `m17link_tap_packet`); `firmware/host_interface/m17link_port.c:373-385` (`m17l_port_rx_packet`).
- A location VD is an ordinary RAW packet whose payload starts `00 D1 02` (type specifier RAW, magic, type 2). The
  firmware does not parse or special-case it on the way out; it only sets the RX_META flag `location_vd`
  (`m17link_port.c`, `is_location_vd`, `emit_record`, case `REC_PACKET`). So **location VD is forwarded**, as raw bytes.
- This holds for RC1 and for `m17link-preview-next` alike for the data path; RX_META needs capability 10 and a declared
  host role (`m17_tnc_meta_wanted`, `firmware/host_interface/m17_tnc.c`), which RC1 does not have.
- There is **no planned typed KISS event** with a parsed position. F2 as designed is "the raw packet as today". Parsing is
  the host's job (`m17link.position_rx`, `docs/protocol/INBOUND_POSITION.md`). A future Location v2 is a proposal only
  (`docs/protocol/LOCATION_V2_PROPOSAL.md`).

## 2. Proposed inbound position semantics

The proposal is correct as written, with two clarifications:

| Field | Label | Note |
|---|---|---|
| source | MEASURED | LSF SRC of the CRC-valid packet; never read from the body. |
| lat/lon, altitude | DECLARED | Whatever the sender put in VD v1 (`lat_e7`, `lon_e7`, `alt_m`, flags bit 0 = altitude valid) or in LSF META GNSS. |
| fix time, fix validity, source of the position | none in v1 | The firmware sends **v1 only** (`m17l_vd_set_location`, `firmware/apps/m17l_vd.c:195`); `M17L_VD_LOC_V2` is 0 in every firmware profile (`m17l_vd.h:114-117`). v2 fields are DECLARED and only exist in host/simulation. |
| META GNSS validity bits, radius | DECLARED | Carried in the LSF; no time. |
| receive time | DERIVED | Host arrival stamp (`host_clock`); never a fix time. |
| RSSI, quality, CAN, reference | MEASURED | RX_META (needs cap 10 and a declared role); `quality` is reported as unknown for a packet (`M17L_META_QUALITY_UNKNOWN`). |

**Does the radio add its own timestamp or age to a forwarded packet? No.** A forwarded packet record carries the LSF and
the data only (`ring_push(p, REC_PACKET, lsf, 30, type_and_data, len)`); RX_META has no time field. The only radio-side
ages are `last_rx_age_ms` and `rxack_age_ms` in GET_DEVICE (answers 3 and 4).

## 3. `last_rx_age_ms` and `rxack_age_ms`: reference time

Both are **capture time to request time**, computed on the radio.

- At reception the port stores a millisecond stamp: `m17link_port.c:269` (`p->last_rx_at = now(p)`) and `:288`
  (`p->rxack_at = now(p)`), where `now()` is the radio's `hal_millis()`.
- When GET_DEVICE is answered, `m17link_role.c:110` and `:118` compute `now_ms - at` with `now_ms` of that request.
- Therefore the age is MEASURED on the radio as "time between reception and the moment the radio built the record".
  The time the record spends on the cable and in the host is **not** included: a host that reads it later must add its
  own elapsed time (DERIVED: `host_receive_time - host_request_time + age`, with the usual uncertainty of the cable
  latency). `0xFFFFFFFF` means unknown (`M17L_GWREC_AGE_UNKNOWN`); the counter is 32-bit milliseconds and the subtraction
  is modulo 2^32, so an age is only meaningful while less than about 49 days.

## 4. `last_rx_src`: what it includes

`last_rx_src` is the source address of the **latest LSF the radio's M17 receiver accepted for the host**, and it is not
limited to traffic addressed to this station:

- The destination is never examined: `note_rx` copies LSF bytes 6..11 only (`m17link_port.c:262-271`). Broadcast and
  traffic for other stations count.
- It is updated per **LSF** (stream start, or a late-entry LSF rebuilt from LICH chunks, whose CRC is 0 in
  `m17_rx.c`'s `m17_rx_on_lich` call) and per CRC-valid **packet** (`m17l_port_rx_packet` → `note_rx`). Individual
  stream frames do not update it. A late-entry LSF can therefore carry a source rebuilt from LICH; treat it like any
  other LSF but note it was not CRC-protected as a whole LSF.
- It only sees what reaches the tap: the tap runs for the **M17 personality with a host session open**
  (`m17link_rf.c:248-251` `host_wants`) and only when the CAN filter passes (`m17_rx_can_passes`, `m17_rx.c:76`).
  The comment in `note_rx` ("the screen shows what was heard even with no host on the cable") does not match this call
  path: without an open session `last_rx_src` is **not** updated. That is a documentation/behaviour gap worth fixing
  (either update the comment or move the tap); it is not changed here.
- `rxack_*` is stricter: only a CRC-checked receipt (VD type 6) whose LSF destination equals this radio's station
  (`m17link_port.c:284`).

## 5. The zero-length KISS stream frame

**A 0-byte frame on KISS port 2 is the end-of-reception marker for every way a stream call ends, not only a lost
signal.** Sources:

- `m17_rx.c:16-24` `call_end` calls `m17link_tap_end()` ("a 0-byte stream frame to the host") and is reached from
  `finish()` (`m17_rx.c:38-61`).
- `finish()` is called on: the end-of-transmission marker (`m17_rx_on_eot`, `m17_rx.c:240`, driven from
  `m17_air.c:355`), loss of lock (`m17_rx_on_lost`, `m17_rx.c:226`), a new LSF while a call is up
  (`m17_rx_on_lsf`), a LICH type change or a new set of addresses (`m17_rx_on_lich`), and packet end.
- The port turns it into the 0-byte frame (`m17_tnc_rx_lost`, `m17_tnc.c:572`, via `emit_record` `REC_END`) and, with
  RX_META, into a `stream end` event whose quality is the mean of the corrections of the frames seen.

So the host must decide *why* it ended:

| Observation | Meaning | Label |
|---|---|---|
| Last forwarded frame had EOS (FN bit 15) and then the 0-byte frame | normal end | DECLARED by sender (EOS) + MEASURED end |
| 0-byte frame without an EOS frame before it | signal lost before EOS, or the call was pre-empted by a new LSF | INFERRED (cause), MEASURED (end) |
| FN gap between forwarded frames | frames not received **or not forwarded** | INFERRED |

On the SDR session's reading: "0-byte frame = signal lost before EOS" is correct only when no EOS frame preceded it.
The tail length is unknown, and a missing frame is not necessarily a lost one: frames the radio considers untrusted are
**not forwarded** (`m17link_port.c:363`, `untrusted_drops`: more than the trust limit of corrected bits, bad LICH or an
invalid LICH counter), and a full ring drops records (`ring_push` returns false and `ring_drops` counts it; GET_DEVICE
reports `err_ring_drops`, `err_untrusted` and the session-less drops). FN gaps are therefore INFERRED loss, and a count of frames
the radio saw but did not forward is available only as counters, not per call.

**Caveat found while reading, not yet confirmed by execution:** `finish()` clears `type_known` (`m17_rx.c:46`) before
`call_end` tests `m17_rx_can_passes()` (`m17_rx.c:76-84`). With CAN squelch enabled (`can_squelch` true) that test
returns false when `type_known` is false, so `m17link_tap_end()` would **not** be called and no 0-byte frame (and no
RX_META stream end) would be sent for that call. With CAN squelch off the test returns true and the marker is sent.
This needs a host test in the RF tree before it is called a defect; hosts that run with a CAN filter should not rely on
the 0-byte frame alone to close a stream (use EOS, a new LSF, or a silence timeout as well).

## 6. The distinction that must stay clear

Receive time is when this host (or the radio, for the two ages above) heard the packet. GPS fix time is when the
sender's receiver computed the position. VD v1 and META GNSS carry no fix time; only host/simulation format B carries a
sender-claimed one. Receive time must never be presented as, or used in place of, a fix time.
