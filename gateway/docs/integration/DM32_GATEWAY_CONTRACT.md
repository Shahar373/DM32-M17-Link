# DM32 ⇄ vehicle gateway contract (G13)

**Status of this document:** a proposal written by the gateway session.

- It changes no firmware, no shared protocol document and no build infrastructure.
- The firmware session owns every item marked *needs firmware change*. The firmware owner decides whether to accept
  them, and when.
- The companion hand-off for that session is [FIRMWARE_HANDOFF.md](FIRMWARE_HANDOFF.md).

**Sources read** (at `origin/develop` 2e0f68a):

- [KISS_INTERFACE.md](../../../docs/protocol/KISS_INTERFACE.md)
- [PROTOCOL_CAPABILITIES.md](../../../docs/protocol/PROTOCOL_CAPABILITIES.md)
- [M17LINK_VD.md](../../../docs/protocol/M17LINK_VD.md)
- [HOSTLINK_MODES.md](../../../docs/architecture/HOSTLINK_MODES.md)
- [TX_AUTHORIZATION.md](../../../docs/architecture/TX_AUTHORIZATION.md)
- [HARDWARE_PROFILE.md](../../../docs/hardware/HARDWARE_PROFILE.md)
- [docs/memory](../../../docs/memory/BASELINE.md)
- `firmware/host_interface/m17_tnc.h` and `m17link_port.h`
- [GPS_INTEGRATION.md](../../../docs/phase16/GPS_INTEGRATION.md)
- PR 22's `EXPERIMENTAL_RF_GATEWAY.md`

## 1. What the gateway needs from a DM32

**DM32 serial backend.** The vehicle gateway uses a DM32 as one of four radio backends (`radio.backend = "dm32"`,
code in `gateway/vgw/m17link_vgw/radio/dm32`). It needs the following from the radio:

| # | Need | Why |
|---|---|---|
| N1 | Send a text packet (SMS) | Telegram and web messages to stations |
| N2 | Receive text packets with source callsign | Messages from stations to Telegram and the web app |
| N3 | Know whether TX is allowed and why not | The central scheduler must never queue blindly behind a refusal |
| N4 | Know when a transmission really ended and how | Message state (TRANSMITTED vs FAILED) and the half-duplex scheduler |
| N5 | Channel busy / RX active | Listen-before-talk; without it the gateway can only wait a fixed gap |
| N6 | RSSI / signal report per received frame | Station list, diagnostics |
| N7 | Positions received over RF (M17Link VD location) | Live map, Telegram live location |
| N8 | Send and receive voice (Codec 2 frames) | Asynchronous voice messages, at most 30 s |
| N9 | Identity: own callsign, CAN, firmware, capabilities | Display, safety checks (SRC = radio's callsign) |
| N10 | A clear simulation flag | A simulated result must never be shown as hardware |

## 2. Current state, by category

### 2.1 Implemented (in the firmware sources and the host code)

| Item | Where | Gateway use |
|---|---|---|
| KISS over UART0, 115200 Bd, through the CH340 programming cable | `KISS_INTERFACE.md` §1, HARDWARE_PROFILE | `Dm32SerialBackend` uses the Phase 10 `ExclusiveSerialTransport`, which holds DTR and RTS low |
| Port 0 basic packet (1–822 B), port 1 full packet, port 2 stream | §1 | N1, N2 (SMS = `0x05` + UTF-8 + NUL, sent through the Phase 10 `RadioAdapter.compose_and_submit`) |
| M17L control extension v1: PING, GET_INFO, GET_STATUS, TX_DISARM, TX_ARM_REQUEST, SET_POLARITY, ABORT, QR_GET, QR_SET | §2 | N3, N9; the gateway calls TX_ARM_REQUEST at most every 30 s while it has queued traffic |
| Capability bits RX_STREAM, RX_PACKET, TX_PACKET, TX_STREAM, VOICE_3200, STATUS_EXT, QUICK_REPLIES advertised; SIMULATION (bit 15) for simulators | §2 | Capabilities shown in Radio Control; bit 15 → `device_simulated` |
| Status extension v3 (24 B): on_air, tx_inhibit, last_refusal, last_result, result_seq, per-stream and per-packet ids/results | §2.1 | N3, N4: `packet_result` 8 means "handed to the radio's TX pipeline (air time not confirmed)", so the gateway labels such a message TRANSMITTED with evidence `radio_reported`, never delivered |
| Operator approval of host TX on the radio ("Host TX?"), automatic disarm after 30 s of host silence, remote TX lapse after 10 min | TX_AUTHORIZATION.md | The gateway's own arming (admin, 600 s) is a second, independent gate. Both must agree. |
| Maximum TX 10 s (`max_tx`), stream cap 10.5 s, TOT 180 s, 2.5 s M17 packet cap | §3, TNC header | `radio.max_tx_seconds = 10.5` matches; longer voice is refused before queueing |
| SRC must equal the radio's callsign; no encryption bits | §3 rule 7 | In DM32 mode the gateway's callsign must be the radio's callsign; otherwise the radio refuses (refusal 4, source callsign mismatch) |
| Location VD v1 (11 B) over RF, sharing off after reboot | M17LINK_VD.md, GPS_INTEGRATION.md | Not available to the host over KISS (see 2.3) |

### 2.2 Exists, needs hardware validation

The host TNC path has **never** run against a real DM32 (HW-D1 in the hardware validation records). Everything
below is HOST or SIMULATION verified only.

| Item | Evidence so far | What the validation must show |
|---|---|---|
| KISS link over the CH340 cable without keying the PTT | Host code holds DTR/RTS low; the firmware's `sharedptt` gate is documented | Opening and closing the port with a dummy load attached never keys TX |
| GET_INFO / GET_STATUS v3 parsing | `m17link.kiss` tests, Phase 10 simulated peer | Real answers decode; status ext version 3 with 24 B |
| TX_ARM_REQUEST → operator confirms → armed | Simulated peer with `operator_auto` | The radio's prompt appears; a refusal and a timeout are both reported correctly |
| Packet TX result codes (8 queued / 6 refused) | Simulation | Codes and refusal reasons match the table |
| RX packet with valid CRC on port 0/1 | Simulation, SDR decoder loopback | A packet from a second radio reaches the gateway with the right SRC |
| Underrun watchdog (80 ms) and 0-byte loss frame | TNC fake-HAL tests (37 checks) | Seen on a real stream |
| Sharing the serial port: the M17Link device lock | `m17link.devlock` tests | The gateway refuses to open the port while Studio or the Phase 10 gateway holds it |

### 2.3 Needs a firmware change

| Item | Gap today | Proposed change (section 4) |
|---|---|---|
| N5 channel busy / RX active | Status ext bits 2 and 3 are **reserved**: "valid only when byte 16 has bit 0x20 (no radio reports them yet)" | Fill `channel_busy` and `rx_active` and set valid bit 0x20 |
| N6 RSSI | No RSSI over KISS | RX metadata frame with RSSI (dBm) and a quality value |
| N7 positions | Location VD is decoded and shown on the radio but not forwarded to the host as a position | Forward received location VD frames on port 1 (already a packet), or add the decoded position to the RX metadata |
| N8 voice TX | Stream TX exists, but the whole stream must fit in 10.5 s (`max_tx`); a 30 s voice message needs three or more transmissions, or a longer cap for a host voice message | Either documented segmentation by the host (no firmware change; three separate transmissions, each with its own approval of airtime) or a firmware option for a longer host stream. **Recommendation: segmentation by the host; no change to the TX caps.** |
| N8 voice RX | Received streams are forwarded on port 2 when the host session is active (30 s after the last valid KISS frame) | No change: the Phase 10 adapter the gateway uses polls GET_STATUS every 0.25 s, which keeps the session open. The 30 s session rule must be documented for gateway use |
| VOICE_1600 | The capability bit is never set | Only if 1600 voice is wanted; 3200 is enough for the gateway |
| Gateway mode flag | No way for the radio to show "a gateway is attached" | Optional: GET_INFO host-role byte so the radio can show "GW" |
| Frequency, power, mode | Not settable over KISS, by design (§3 rule 6) | **No change proposed.** The gateway must not control these. |

### 2.4 Needs a hardware change

| Item | Reason |
|---|---|
| A cable that cannot key the PTT | The CH340 programming cable carries PTT on DTR/RTS. Software holds them low, but a cable without those lines (or a USB-serial adapter wired for TX/RX/GND only) removes the risk entirely. |
| Galvanic isolation / ground loop | In a vehicle the Pi and the radio share the 12 V ground. An isolated USB adapter is advisable. Not measured. |
| Power | The DM32 in a vehicle needs a regulated supply; the Pi 5 needs 5 V 5 A. Brown-out behaviour of both is unknown. |

### 2.5 Unknowns

| Unknown | How to find out |
|---|---|
| Whether UART0 at 115200 keeps up with a 3200 stream (16 B/40 ms + KISS overhead ≈ 1.1 kB/s, well under 11.5 kB/s) while the radio also writes debug output | Hardware test with a scope or by counting `dropped_host_frames` |
| Real latency from a KISS packet to RF and from RF to KISS | Timestamped hardware test with an SDR |
| Whether the radio's own TX (PTT pressed by the operator) is visible to the host | Status `on_air` covers host streams only; needs a test |
| Behaviour after the radio reboots while armed | Expected: comes up disarmed (§3 rule 1). Must be checked. |
| How the radio handles a host that sends while the operator is on the menu | Hardware test |
| The Hebrew notification asterisk bug on the DM32 | **Owned by the firmware session. Not touched here.** |

## 3. What the gateway does today with a DM32 (without firmware changes)

**Supported now:**

- Text messages both ways.
- TX permission: arm request plus operator confirmation, and the gateway's own gate.
- Results from status ext v3.
- Identity and capabilities.

**Reported as unavailable:**

- In the DM32 backend's capabilities (`capabilities()`), `voice`, `location`, `channel_busy` and `rssi` are
  `False`.
- The web app hides or disables those features for this backend.

**Listen-before-talk:**

- The scheduler falls back to the minimum gap (`min_tx_gap_s`, 1 s).
- `device_tx_ready()` is `False` until the radio reports armed. The scheduler then keeps the message QUEUED with
  the reason `device_not_ready` instead of failing it.

**Statuses:**

- A packet that the radio reports as queued (result 8) → TRANSMITTED (evidence `radio_reported`).
- Refused (6) → FAILED with the refusal reason.
- Delivery is claimed only when an ACK message from the destination arrives.

## 4. Proposed minimal gateway-mode interface (M17L extension v1, additive)

**Design goals:**

- No new KISS port.
- No change to existing opcodes or byte layouts.
- Everything is additive behind a new capability bit, so a v1 host and an old image are unaffected.
- RAM cost below 1 KB.
- No new task.

### 4.1 Versioning and discovery

- New capability bit **GATEWAY_META = 10** in GET_INFO.
- A host that sees it may use the opcodes below.
- An image without it answers them with `ERR_UNKNOWN_OPCODE` (1). The host must treat that as "not supported".
- GET_INFO `info_ext_version` stays at its current value. A new trailing byte `gw_ext_version = 1` follows the own
  address. Hosts ignore trailing bytes they do not know (existing rule).

### 4.2 Channel activity (fills existing reserved bits; no new opcode)

- GET_STATUS ext byte 1 bit 2 `channel_busy`: the M17 demodulator has carrier/sync, or the squelch is open, now.
- Bit 3 `rx_active`: a frame is being received.
- Byte 16 bit 0x20 marks both as valid.
- Cost: two reads of existing radio state in the host task. No new RAM.

### 4.3 RX metadata (new, unsolicited, on port 0 SetHardware)

After each received packet or stream LSF that the TNC forwards, the TNC sends one extension frame:

```
'M' '1' '7' 'L'  version(1)  0x40(RX_META)  seq(1)
  kind(u8: 1 packet, 2 stream start, 3 stream end)
  ref(u8: packet_id / stream_id of the forwarded frame, as status ext v3)
  rssi_dbm(i8, 0x7F unknown)
  quality(u8: 0..100 or 0xFF unknown; e.g. 100 - Viterbi errors scaled)
  can(u8)
  flags(u8: bit0 crc_ok, bit1 location_vd present)
```

- **Size:** 14 bytes plus framing.
- **Rate:** at most one per received packet and two per stream, so far below the UART budget.
- **Retransmission:** none. It is information only. A host that misses it shows "unknown signal".

### 4.4 Positions (no new opcode)

- Received M17Link VD location frames (11 B, `M17LINK_VD.md`) are already packets.
- The proposal is that the TNC forwards them on port 1 like any packet with a valid CRC.
- The RX_META `flags` bit 1 tells the host that a location VD is present.
- The gateway decodes them with the same schema as the Station Map.
- The radio keeps its rule that its **own** location sharing is off after every reboot.

### 4.5 Voice

- **No firmware change.** This is the planned design; it is **not implemented yet**, because the DM32 backend
  sends text only today.
- The gateway would send a voice message as segments of at most 10 s, each a separate stream with its own LSF.
- Before each segment it waits for the radio to report the previous one SENT (status ext v3 `stream_result`).
- The gateway counts every segment against its own TX budget.
- If any segment is refused or aborted, the remaining segments are cancelled and the message is FAILED. It is not
  retried automatically.
- On RX, the host's GET_STATUS polling (every 0.25 s) keeps the session alive, so that port 2 frames are forwarded.

### 4.6 Framing, CRC, flow control, state and errors (summary of what the gateway relies on)

| Aspect | Rule |
|---|---|
| Framing | Standard KISS (FEND/FESC), type byte `port<<4 \| cmd`, escaped as today |
| CRC | M17 CRC-16 on LSF and packets (port 1 host CRC must check, §1); stream frames carry their CRC on bytes 24–25. Extension frames rely on KISS framing only (UART, short cable); a malformed extension frame is dropped and counted as `protocol_violations` |
| Flow control | Port 2: the host paces at 40 ms per frame; the radio's ring holds 8 frames (status ext bytes 14/15). The host must not send more than `capacity - queued` frames ahead. Packets: one at a time; the host waits for a new `packet_id` result before the next |
| State | Disarmed at power-up; arming needs operator confirmation; disarm after 30 s of host silence; TX_DISARM is always honoured |
| Errors | Existing error codes 1–5; refusal codes 1–11 (status ext byte 11) |
| Versioning | Capability bits + trailing bytes; never a changed meaning of an existing byte |

### 4.7 Memory budget

**Current figures** (measured from linker maps by the memory phase; see
[BASELINE.md](../../../docs/memory/BASELINE.md)):

| Profile | Flash used / 901,120 B region | RAM used / 211,456 B region | Least stack headroom |
|---|---|---|---|
| integration | ≈ 758 KB | 184,200 B (87.11 %, 27,256 B free) | dmrrf 76 B beyond the 128 B margin |
| lean | 642,520 B | 164,632 B | dmrrf 116 B |

**Estimated cost of the proposal.** This is an estimate, not a measurement.

**Flash:** below 1.5 KB.

- One opcode handler.
- One unsolicited frame builder.
- Two status bits.

**RAM:**

| Item | Size |
|---|---|
| RX_META scratch buffer, in the existing `M17L_OUT_BYTES` (1800 B) output buffer | 0 B |
| `seq` and a pending flag | 4 B |

**Stack:** no new deep call chain. It runs in the host task, not in `dmrrf`.

The firmware session must measure the real figures with `tools/memory/analyze_firmware.py` before accepting the
proposal.

## 5. Acceptance tests (when the firmware implements 4.2–4.4)

All simulation tests come first: the Phase 10 simulated peer and `m17link.tnc_sim` gain the new fields.

**Hardware tests** need the operator, a dummy load and a second radio, under the repository's hardware rules:

1. Capability bit 10 present → the gateway's DM32 capabilities show `channel_busy` and `rssi` True.
2. With a second radio transmitting, `channel_busy` = 1 within 200 ms. The gateway's scheduler waits.
3. RX_META RSSI agrees with the radio's own display within ±3 dB.
4. A location VD from a second radio appears on the gateway's map with the right coordinates.
5. A 25 s voice message goes out as three segments, each confirmed SENT, and is received complete by a second
   radio.

## 6. Stale documentation noticed (not changed: outside this session's scope)

- `docs/protocol/KISS_INTERFACE.md` line 4 says the firmware side is "not written yet". The firmware TNC exists
  (`firmware/host_interface/m17_tnc.c`).
- `firmware/README.md` has the same stale status.
- `RASPBERRY_PI_GATEWAY.md` mentions a "USB CDC" link. The DM32 link is UART0 through the CH340 cable, not USB
  CDC.

These are listed in [INTEGRATION_PROPOSALS.md](INTEGRATION_PROPOSALS.md) for the documentation owner.
