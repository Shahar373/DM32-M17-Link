# KISS interface (host ⇄ DM32)

Status: **IMPLEMENTED + SIMULATION_VERIFIED** on the host side (C codec, Python SDK, simulated TNC).
Firmware side: **not written yet** (see [firmware/README.md](../../firmware/README.md)). The DM32 has never been
connected to this code. **HARDWARE_UNVERIFIED**.

## 1. Base standard

We use the official **"M17 KISS Protocol" Version 0.1** (Rob Riggs WX9O), repository
`M17-Project/M17_KISS` @ `86e9b5d3ccc249531b9a895926ffd41078b974b2`. This text used to be the KISS appendix of the
M17 spec and was moved out at spec 1.4.0. The current spec, 2.2.0, contains no KISS text.

Framing is standard KISS: `FEND 0xC0`, `FESC 0xDB`, `TFEND 0xDC`, `TFESC 0xDD`. The type byte is `port<<4 | command`.
We also escape the type byte, which only matters for ports 12 and 13; M17 never uses them.

| Port | Type | Content, host → TNC | Content, TNC → host |
|---|---|---|---|
| 0 basic packet | `0x00` | Application payload, 1–822 bytes. The TNC prepends RAW `0x00` and builds the LSF (SRC = **the radio's own callsign**, DST = `@ALL`; v0.1 says "TNC identifier", but on air the station must identify itself) and the CRC. | Payload of a received **RAW** packet with a valid CRC, without the specifier or CRC. |
| 1 full packet | `0x10` | 30-byte LSF (CRC valid, packet mode) + type specifier + data + 2-byte packet CRC. | Same layout. Sent for every received packet with a valid CRC. |
| 2 stream | `0x20` | A 30-byte stream LSF, then 26-byte frames: LICH chunk (5), `cnt<<5` (1), FN with EOS in bit 15 (2), payload (16), CRC over bytes 6–23 (2). | Same. A **0-byte** frame means the signal was lost before EOS, or a TX underrun or early stop. |

Commands: `1` TXDELAY, `2` P, `5` FullDuplex are accepted. `3` SlotTime and `4` TXtail have no effect, as the
document specifies.

### Decisions where v0.1 is ambiguous

- **Port 0 prefix.** We follow `thombles/m17rt`, the only maintained open TNC: it adds the RAW specifier, so the
  maximum payload is 822 bytes.
- **Port 1 CRC.** The host includes the packet CRC (m17rt behaviour). The TNC rejects a frame whose CRC does not check
  and transmits nothing.
- **Stream RX.** The core receiver forwards only frames that pass its integrity gate (`trusted`). A Mobilinkd-style
  24-byte frame (no CRC) is accepted on input. Our TNC always sends 26 bytes.
- **Polarity.** v0.1 says polarity must be adjustable but gives KISS no way to do it. Our extension provides one (below).

## 2. M17Link control extension, version 1

This is a **separate, versioned extension**. It does **not** add ports or redefine standard commands. It travels in
the standard SetHardware command (`cmd 6`) on port 0, and every payload starts with the magic `"M17L"`. A plain M17
KISS TNC ignores it, so the host must treat a timeout as "extension not present". Other vendors' SetHardware payloads
(for example Mobilinkd `0xC1 …`) cannot be confused with it.

```
request : 'M' '1' '7' 'L'  version(1)  opcode(1)  seq(1)  args…
response: 'M' '1' '7' 'L'  version(1)  opcode|0x80 seq   results…
error   : 'M' '1' '7' 'L'  version(1)  0xFF       seq    original_opcode  error_code
```

| Opcode | Name | Args → result |
|---|---|---|
| 0x01 | PING | any → the same bytes |
| 0x02 | GET_INFO | – → protocol version (1), capabilities (u32 BE), max TX seconds (u16), firmware string (len+bytes), profile string (len+bytes) |
| 0x03 | GET_STATUS | – → armed, arm_pending, stream_active (3×u8), then six u32 counters: tx_bursts, tx_refused, underruns, dropped_host_frames, dropped_rx_frames, protocol_violations |
| 0x04 | TX_DISARM | – → –. **Always honoured.** Aborts any queued or active TX. |
| 0x05 | TX_ARM_REQUEST | – → armed(u8). This only *requests* arming. The radio arms only after the **operator confirms on the radio**. RX-only builds answer `ERR_NOT_ALLOWED`. |
| 0x06 | SET_POLARITY | rx_invert, tx_invert → – |
| 0x07 | ABORT | – → –. Cancels TX and flushes queues. Does not change the armed state. |

Error codes: 1 unknown opcode, 2 bad length, 3 not allowed, 4 busy, 5 version.
Capability bits: RX_STREAM 0, RX_PACKET 1, TX_STREAM 2, TX_PACKET 3, BERT 4, VOICE_3200 5, VOICE_1600 6,
**SIMULATION 15**. A simulator always sets bit 15. Tools print a warning when it is set, so that a simulated result is
never reported as a hardware result.

## 3. Safety rules the TNC must enforce (firmware requirements)

1. It powers up **disarmed**, and any data frame is dropped and counted as `tx_refused`. Arming cannot be done from
   the host alone.
2. **Maximum TX duration.** A stream or packet that would exceed the limit is cut or refused. RadioFoundry's existing
   TOT (180 s) and its 2.5 s M17 packet cap stay in force. The extension can only report the limit, never raise it.
3. **Underrun watchdog.** If no frame arrives for 80 ms (2 slots), the TNC stops, finishes the burst and sends a 0-byte
   port-2 frame.
4. **Bounded queues** in both directions: the oldest data is dropped and counted. Malformed frames (bad escape,
   oversize > 1024 bytes, wrong length, bad LSF CRC, `cnt > 5`) are dropped and counted.
5. During a stream, data on another port terminates the stream (as v0.1 specifies) and is counted as a protocol violation.
6. Frequency, power and mode are **not** settable over KISS. Airband (108–136 MHz) and broadcast FM are RX-only in the
   radio's core and board code, and nothing in this interface can change that.
7. **No impersonation, no encryption.** The SRC of every LSF the host supplies (ports 1 and 2) must equal the
   callsign configured on the radio. If it does not, the TNC refuses and counts `src_mismatch`. With no callsign
   configured, arming is refused. Packets with encryption-type bits set are refused. RadioFoundry likewise refuses M17
   TX without a callsign.
8. DM32-specific: the programming cable's serial line is also the PTT line. The firmware's `sharedptt` gate must stay
   enabled. The host never drives DTR or RTS (`SerialTransport` holds them low).

## 4. Implementation map

| Item | File | Status |
|---|---|---|
| C codec, incremental decoder, M17 helpers, control (freestanding, firmware-ready) | `host/kiss/include/m17link/kiss.h`, `host/kiss/src/kiss.c` | IMPLEMENTED, HOST_VERIFIED (13,841 checks plus fuzzing, clean under ASan/UBSan) |
| Python codec (same rules, cross-checked against C on random garbage) | `host/sdk/python/m17link/kiss.py` | IMPLEMENTED, HOST_VERIFIED |
| Transports: serial, TCP, simulator | `host/sdk/python/m17link/transport.py` | Serial/TCP: IMPLEMENTED, HARDWARE_UNVERIFIED. Simulator: SIMULATION_VERIFIED |
| Client: reader thread, bounded queue, control with seq/timeout, reconnect, paced stream TX, cancel | `host/sdk/python/m17link/client.py` | SIMULATION_VERIFIED |
| Simulated TNC (real core TX → baseband → real core RX) | `host/sdk/python/m17link/tnc_sim.py` | SIMULATION_VERIFIED |
| Firmware TNC state machine (portable C, fake-HAL tested, 1,232 B RAM, no 823 B stack copies) | `firmware/host_interface/m17_tnc.{h,c}` | IMPLEMENTED, HOST_VERIFIED (37 checks, ASan/UBSan clean). Not yet linked into RadioFoundry: HARDWARE_UNVERIFIED |
| Diagnostics CLI | `tools/diagnostics/m17kiss.py` | SIMULATION_VERIFIED |
| Tests | `tests/unit/test_kiss.c`, `tests/integration/test_kiss.py` | 18 pytest + C unit pass |

## 5. Known differences from other TNCs

- **m17rt.** It never sends the 0-byte loss frame. It sends received packets only on port 1, and it does not check the
  host CRC on stream frames. All three remain compatible with our host.
- **Mobilinkd TNC3/4 (`m17` branch, 2022).** Its stream frames are 24 bytes, and on RX the last two of 26 bytes are
  reserved plus a quality byte, not a CRC. BERT uses port 3. Our host parses 24-byte frames and treats CRC mismatches on
  RX as information only. Port 3 is passed through as a raw frame.
