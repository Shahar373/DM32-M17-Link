# Location v2 for the firmware: feasibility audit and design proposal

Status: **PROPOSAL ONLY.** No firmware change is made or requested by this document. It changes no on-air protocol and
needs a separate owner decision (an on-air change). Evidence is source reading; nothing was run on a radio.

## 1. What exists

- Firmware sends VD location **v1**: 11-byte body `lat_e7 i32, lon_e7 i32, alt_m i16, flags u8` (bit 0 = altitude valid);
  `firmware/apps/m17l_vd.c:195`, receivers accept exactly 11 bytes (`m17l_vd_get_location`).
- "Format B" (16 bytes) is defined in the SDK and `m17l_vd.[ch]` behind `M17L_VD_LOC_V2`, which is 0 in every profile:
  the 11 bytes plus `fix_time u32` (UTC seconds, 0 = unknown) and `src_q u8` (bits 0-2 source: GPS or fixed, bits 3-4
  dimension, bits 5-7 reserved zero). A v1 receiver drops a 16-byte body as malformed; it never misreads it.
- The radio's position module (`core/position/position.h` in the RF tree) already holds the data: `position_fix_t`
  (`lat`, `lon`, `alt_m`, `speed_kmh`, `course`, `utc_hms`, `date`, `ms`, source), and `position_gps_t` adds `sats`,
  `hdop10` (HDOP x 10) and `mode` (GSA: 1 none, 2 2D, 3 3D). So fix time, 2D/3D, source and a dilution-of-precision
  figure are available with no new hardware access.

## 2. Costs

| Item | v1 | v2 (format B) |
|---|---:|---:|
| VD body | 11 B | 16 B |
| VD message (magic, type, flags, id, len, body, CRC) | 19 B | 24 B (30 B with a destination) |
| M17 packet payload (RAW type byte + VD + packet CRC) | 22 B | 27 B |
| Packet frames (25 data bytes each) | **1** | **2** |

The v2 body crosses the one-frame boundary: a position report would take two packet frames instead of one, roughly
doubling its air time and its collision window. That is the dominant cost, larger than any memory cost. A 13-byte
compromise that stays inside one frame is not available with a 16-byte body (22 + 5 = 27 > 25); a one-frame v2 would
have to be **at most 14 bytes** with no destination (25 − 3 − 8 = 14): e.g. v1's 11 bytes plus a 3-byte
`fix_time` of 2-second resolution modulo ~388 days, or a `src_q` byte plus a 2-byte time-of-day. That is a different
format from the SDK's format B and is an open design choice.

Memory: `m17l_vd_set_location2` and the position read are a few dozen bytes of flash (estimate, not measured), no RAM
beyond a stack temporary. It must sit behind a `CONFIG_` switch, as every flash cost in this tree does, and be measured
against the stack floors before merging.

## 3. Compatibility

- Receivers built from RC1/`preview-next` reject a 16-byte location body (`body_ok` accepts 11 only); the host SDK and
  SDR decoders already accept both when told to (`accept_v2`). So a v2 broadcast is **invisible, not harmful**, to old
  radios, and old Gateways that use `m17link.location` with v2 disabled drop it silently (counted as rejected).
- The M17 packet itself stays valid for any receiver; only the VD body validation differs.
- There is no negotiation on broadcast. Options: (a) send v1 and v2 alternately (doubles traffic, defeats the purpose);
  (b) send v2 only after the operator picks "extended position" (explicit, off by default, like every sharing option);
  (c) carry the fix time in the **LSF META GNSS** field instead of the body: LSF META needs no extra frame, has validity
  bits and a radius already, and lacks only a time (see 4).

## 4. Recommendation

1. Do not change the VD body for now. Position reports are one frame today and the sharing rules (explicit opt-in, never
   automatic) are built around that.
2. If fix time and fix validity are needed on air, evaluate (c) first: fill the **GNSS META field** of the packet's LSF
   (it exists in the M17 spec, decoders for it exist in the SDK and SDR, and `radius_log2` gives accuracy) and add a
   time carried in the spare bits only after checking what the spec leaves free. This costs no extra air time.
3. If the VD body must grow, choose the 14-byte one-frame layout, keep format B for host-only simulation, and gate it
   with a new capability bit (14 is unassigned) so a Gateway knows what its radio sends.
4. In every case: fields stay empty when the radio has no fix (`mode` 1, no `utc_hms`, `src` fixed): the sender sets
   "unknown", never a guessed time; a typed-in position is marked fixed and is never a GPS fix.

## 5. Not decided / needs the owner

Whether on-air position format changes at all; one frame versus two; which of (b), (c) or a capability-gated v2; and an
on-air interoperability test with other M17 implementations (not possible in this environment).
