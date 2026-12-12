# Unified host transport (`m17link.bearer`)

One host API over several ways of moving bytes through, or around, the DM32. An application picks a bearer,
reads its capabilities, submits payloads and gets `Transfer` objects back. Received payloads come out as `Datagram`s.
The SDK's application layer (`apl.py`) and IP simulation (`ipnet.py`) run on top of any bearer.

| Bearer | Path | Max payload | Integrity | Transmits | Status |
|---|---|---|---|---|---|
| `M17PacketBearer` | M17 packet mode, KISS port 1 of the radio's TNC | 822 B per packet (after the type byte) | M17 CRC-16 per packet | after the operator arms TX **on the radio** | host-tested against the simulated TNC; firmware path host-tested in RadioFoundry; HARDWARE_UNVERIFIED |
| `M17StreamBearer` | M17 data stream (LSF data type 1), KISS port 2 | 3,836 B per transmission (240 frames, 9.6 s) | our CRC-16 over length + data (**stream frames have no CRC of their own**) | same | same; firmware stream TX added in Phase 3 |
| `DmrIpBearer` | UDP through RadioFoundry's DMR IP gateway, reached over PPP | 556 B (PPP MRU 584 less IPv4/UDP) | UDP checksum, plus DMR data CRCs on the air | whatever the radio's DMR configuration allows | the UDP side is tested on loopback; the gateway itself is upstream RadioFoundry, unchanged |
| `SimBearer` / `SimMedium` | in-process; loss, duplication, corruption, delay, bit rate | configurable | simulated | always (SIMULATION) | tested |
| `ReplayBearer` | packets decoded from a recording by the shared C core | – | M17 CRC-16 | never | tested on generated recordings |

LoRa and Meshtastic bearers are not written. The API has room for them (a `Protocol` value and a `_transmit`).

## API

Every bearer has the following:

- `capabilities`: protocol, MTU, can_transmit, can_receive, integrity, nominal bit rate, addressing (callsign or IPv4),
  half duplex, operator_arming, simulated, notes. It is the capability discovery. KISS bearers also expose the TNC's
  own capability bits through `KissClient.get_info()`.
- `open()` / `close()` and `state`: CLOSED, OPEN, RX_ONLY or ERROR. Closing cancels everything queued.
- `submit(dst, payload) -> Transfer`. The transfer has `state` (QUEUED, SENDING, SENT, FAILED, CANCELLED),
  `progress`, `bytes_sent`, `error`, `wait()` and `cancel()`. SENT means "handed to the radio or link". It does not
  mean delivered; delivery confirmation is the application layer's job.
- `receive(timeout)` and `on_receive(callback)`, for incoming `Datagram(src, dst, payload, protocol, received_at, meta)`.
- `status()`: link state, armed (KISS: read from the TNC, so it is never guessed), queue statistics (depth, limit,
  submitted, sent, failed, cancelled, rejected_full, rx_delivered, rx_dropped, rx_rejected), measured TX and RX bit
  rates, and the last error.
- Queues are bounded. A full TX queue raises `BearerError` instead of growing, and a full RX queue drops the oldest
  entry, which is counted.

## Rules

- **No bearer changes the radio's mode or keys a transmitter on its own.** M17 TX goes through the TNC, which refuses
  anything until the operator confirms arming on the radio's keypad, and which disarms after 30 s of host silence. The
  firmware's central TX gate, band limits, TOT and RX-only builds apply as well.
- **DMR and M17 are alternatives, not concurrent.** The DM32 has one RF chain, and the operator's channel decides which
  protocol is live. An application that wants both opens one bearer at a time; nothing switches channels for it.
- Receive-only bearers (`ReplayBearer`, an RX-only image, an SDR) report `can_transmit=False`, and `submit()` refuses.
  The application layer's unconfirmed mode exists for them, because they cannot send acknowledgements.
- Throughput figures are measured, from bytes actually handed over in a sliding window. They are never computed from
  the nominal rate. In tests the figures are SIMULATION figures.

## Measured goodput (SIMULATION/model, not hardware)

The bearer layer adds nothing on the air: a packet is the application's bytes plus the type byte and CRC. The figures
below are models built from the M17 frame timing (40 ms frames, 120 ms preamble, LSF and EOT per transmission). They
match the simulated-TNC runs in `tests/sdk` and have **not** been measured on a radio.

| Payload | Packet mode: frames, air time, goodput | Stream bearer: frames, air time, goodput |
|---|---|---|
| 20 B | 1 packet, 0.24 s, 667 bit/s | 2 frames, 0.20 s, 800 bit/s |
| 140 B | 1 packet, 0.40 s, 2,800 bit/s | 9 frames, 0.48 s, 2,333 bit/s |
| 822 B | 1 packet, 1.44 s, 4,567 bit/s | 52 frames, 2.20 s, 2,989 bit/s |
| 2,000 B | 3 packets, 3.72 s, 4,301 bit/s | 126 frames, 5.16 s, 3,101 bit/s |

Packet mode carries 25 B per frame (5,000 bit/s raw) and has a CRC per packet. Stream mode carries 16 B per frame
(3,200 bit/s) and has no CRC of its own. Packet mode is therefore the better bearer for data. Streams are useful for
voice+data, and for receivers that only follow streams.
