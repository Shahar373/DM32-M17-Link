# Inbound position metadata (experimental, read only)

Status: EXPERIMENTAL. Host and SIMULATION evidence only (not HARDWARE). Nothing here transmits, and nothing here
turns position sharing on.

## 1. Audit of the current receive path

| Step | What exists today |
|---|---|
| Radio receive | Every CRC-valid, unencrypted packet goes to KISS port 1 (RAW packets also to port 0). A VD location is a normal VD message (`VD_RAW`) in a packet, or rides the data slots of a voice+data stream. |
| RX_META (cap 10, only after the host declared its role) | `kind`, `ref`, `rssi`, `quality`, `can`, `crc_ok` and a `location_vd` flag per reception. |
| Firmware VD location | **Format v1 only**, 11 bytes: `lat_e7`, `lon_e7`, `alt_m`, flags (bit 0 = altitude valid). It has no fix flag, no fix time, no source and no accuracy. Format B (16 bytes, fix time and source/quality) exists in the host SDK and simulation only. |
| LSF META GNSS (encryption type 0, subtype 1) | Carries validity bits (8 position, 4 altitude, 2 motion, 1 radius) and `radius_log2` accuracy, but no time. |
| Existing decoders | `m17link.location` (SDK) and `sdr/m17link_sdr/decoder.py` produce `m17link.location.v1` events. |

Conclusion: F2 forwarding already exists at the KISS level. What was missing was one read-only host object that keeps
the provenance of each field and refuses to invent the rest.

## 2. The interface: `m17link.position_rx`

`PositionReceiver.feed(event)` takes the events of `KissClient` and returns `InboundPosition` objects;
`flush()` releases any position that still waits for its RX_META. It has no send path and holds no state beyond a
30 s duplicate window.

| Field | Value and provenance |
|---|---|
| `source`, `destination` | From the LSF of the reception. Destination is `@ALL` or a callsign. Without an LSF there is no sender, so no position is reported. |
| `latitude`, `longitude` | As carried. Malformed bodies are rejected and counted. |
| `altitude_m` | Only when the altitude flag or validity bit is set. |
| `fix_valid` + `fix_basis` | `None` / `not_carried` for VD v1 (the radio sent no fix flag; we do not assume one). `True`/`False` from VD v2 source (`fixed` = typed in, not a fix) or from META GNSS validity bit 8. |
| `accuracy_m` | Only from META GNSS radius. `None` otherwise. |
| `fix_time_utc` + `time_basis` | Only from VD v2, labelled `sender_claimed_utc`. Otherwise `None` / `not_carried`. |
| `received_time_utc` + `received_basis` | Host clock, labelled `host_clock`. |
| `rssi_dbm`, `quality`, `radio_ref`, `radio_meta` | From the paired RX_META (0.5 s wait). `None` and `radio_meta = False` when the radio sent none. |
| `consent_state` | `shared` (the sender chose to send it). |

`InboundPosition.to_event()` produces an `m17link.location.v1` event, so existing consumers keep working. An event
with `fix_valid = False` is dropped by the Station Map as before.

## 3. Rules

1. Never fabricate: a field the air interface did not carry is `None`, never a default, and `fix_basis`/`time_basis`
   say why.
2. Read only: no transmit call exists in the module; the simulation test asserts nothing was transmitted.
3. No automatic sharing: receiving a position does not change any sharing setting of this host or of the radio.
4. Encrypted LSF META is never interpreted.

## 3a. Contract summary (v1 of `m17link.inbound_position`)

Every field is labelled by where it comes from: MEASURED (the radio or this host observed it), DECLARED (the sender
put it in the packet), DERIVED (computed from other fields) or INFERRED. The full table, with the answers about ages,
`last_rx_src` and the zero-length stream frame, is in [SDR interface answers](../post-rc1/SDR_INTERFACE_ANSWERS.md).

| Field | Label |
|---|---|
| `source` (LSF SRC), `destination` (LSF DST), `can`, `via` | MEASURED |
| `latitude`, `longitude`, `altitude_m`, `accuracy_m` (META radius), `speed`/`heading` (META) | DECLARED |
| `fix_valid` | DECLARED (META validity bit, VD v2 source); `None` for VD v1 |
| `fix_time_utc` | DECLARED (v2 only, sender-claimed); `None` otherwise |
| `received_time_utc` | DERIVED (`host_clock`); it is never a fix time |
| `rssi_dbm`, `quality`, `radio_ref` | MEASURED (RX_META) |
| gap or loss of a voice stream | INFERRED |

A future on-air Location v2 is a proposal only: [LOCATION_V2_PROPOSAL](LOCATION_V2_PROPOSAL.md).

## 4. Evidence

`tests/sdk/test_position_rx.py` (15 tests, SIMULATION): v1/v2 bodies, addressed destination, missing LSF, bad CRC,
repeats, malformed v2, RX_META pairing and its absence, META GNSS validity and accuracy, an end-to-end run over
`SimTransport` with a packet, a voice+data stream and a v2 position, and a no-transmit check.

## 5. Not verified

Reception from a real radio (HARDWARE). Whether the firmware will ever send format B or a fix flag (a protocol change,
separate approval).
