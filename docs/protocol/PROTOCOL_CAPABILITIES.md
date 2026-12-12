# Protocol capabilities

Specification: **M17 2.2.0** (M17_spec 02ea095). Physical layer:
- 4FSK at 4800 symbols/s, so 9600 bit/s raw
- RRC pulse, α = 0.5
- deviation ±800 / ±2400 Hz
- 40 ms frames of 192 symbols (16 sync + 184 payload)

## Operating modes A–D

| Mode | What | Per 40 ms frame | Rate | Core (host) | DM32 firmware (PR 1593) | KISS |
|---|---|---|---|---|---|---|
| **A** voice | Stream, Codec 2 3200 | 16 B voice | 3200 bit/s | HOST_VERIFIED (encode/decode, bit-exact over IQ) | IMPLEMENTED upstream, upstream on-air report | port 2 |
| **B** voice + data | Stream, Codec 2 1600 + 8 B data | 8 B voice + 8 B data | 1600 + 1600 bit/s | HOST_VERIFIED | RX: played on the radio (native 1600, both primary images since Phase 6) and passed raw to the host over KISS; data half parsed by the VD application layer. TX: local PTT with "My voice codec: 1600+data" (data half from the apps queue) or host-encoded frames over KISS port 2. Host- and build-verified, HARDWARE_UNVERIFIED | port 2 (payload carried transparently) |
| **C** data stream | Stream, 16 B data | 16 B | 3200 bit/s | HOST_VERIFIED | RX: to the host over KISS (overlay 0002). TX: host frames over KISS port 2 after local arming (Phase 3 host stream source, host-tested, HARDWARE_UNVERIFIED) | port 2 |
| **D** packet | Packet frames, 25 B each, CRC-16 over the whole packet | 25 B | 5000 bit/s raw | HOST_VERIFIED | Upstream: SMS (type 0x05). Overlay 0002: every type RX to the host, TX of host packets after local arming | ports 0 and 1 |

Overlay 0002 rows are BUILD_VERIFIED and HOST_VERIFIED, not hardware verified. "Not written" means the code does not exist. The UI and CPS must not offer such a mode as working; the UI design
simulator shows it greyed out.

## Theoretical throughput (from the frame structures)

Every transmission has a preamble (40 ms), an LSF (40 ms) and an EOT (40 ms), so 120 ms of overhead. Radio TX delay
and KISS TXDELAY come on top.

**Mode D, packets.** On air: 1 type byte + data + 2 CRC bytes, rounded up to whole 25-byte frames.

| Application data | Frames | Air time | Goodput |
|---:|---:|---:|---:|
| 20 B (short SMS) | 1 | 160 ms | 1000 bit/s |
| 100 B | 5 | 320 ms | 2500 bit/s |
| 400 B | 17 | 800 ms | 4000 bit/s |
| 822 B (maximum) | 33 | 1440 ms | 4567 bit/s |

**Modes A, B and C, streams.** Payload rate during the stream, plus 120 ms once per transmission.

| Mode | Payload rate | Goodput, 10 s transmission |
|---|---:|---:|
| A (voice) | 3200 bit/s | 3200 × 10 / 10.12 = 3162 bit/s |
| B (data part) | 1600 bit/s | 1581 bit/s |
| C | 3200 bit/s | 3162 bit/s |

**Host link.** UART0 at 115200 baud carries about 11.5 kB/s, far above the M17 payload rate. A port-2 frame is 26 B
plus KISS framing every 40 ms, which is about 0.7 kB/s.

## Measured
- **Simulation (synthetic, core only):** see [SDR_DECODER](SDR_DECODER.md) and `tests/simulation/sweep_results.md`.
  PER for 100-byte packets is 0 at CNR 10 dB or more, and 0.25 at 8 dB.
- **Hardware goodput: not measured.** It needs phases 10–12.

## Capability matrix, protocol features

| Feature | Core | Firmware (PR 1593) | Notes |
|---|---|---|---|
| Address encode/decode (callsign, broadcast, hash/extended categories) | yes | yes | |
| LSF + CRC, META (text, GNSS position, extended callsign) | LSF parse yes; META GNSS decoder (`m17_meta_gnss_decode`); other META shown raw | RX yes, TX META 0 | |
| LICH, late entry | yes | yes | |
| Golay, K=5 conv, P1/P2/P3 puncture, interleaver, randomizer | yes | yes | |
| Soft-decision Viterbi | yes | yes | |
| Packet CRC | yes | yes | |
| BERT (PRBS9) | yes | yes (debug link) | |
| EOT | yes | yes | |
| Encryption | **not implemented by design** (type bits 0x18 refused for host TX; RX shows "encrypted", no decryption) | not written | |
| Signatures | no | not written | |
| Reflector / hotspot (Part II) | no | not written | |

## Multi-mode (radio as a whole)
See [HARDWARE_PROFILE](../hardware/HARDWARE_PROFILE.md#multi-mode-capability-matrix-dm-32uv-with-radiofoundry--pr-1593).

- FM, DMR Tier II, airband RX and broadcast RX are upstream RadioFoundry features. They are preserved as they are.
- Airband and broadcast TX are refused in every layer.

## Host streams and Codec 2 1600 on the radio (Phase 3)

The firmware engine used to take stream payload only from the radio's own 3200 vocoder. Overlay 0002 now adds a host
stream source (`radio_m17.c`, `hs_*`): a stream request from the KISS port (LSF type: stream, data type 1 = data or
3 = voice+data) goes through the same message TX pipeline as packets (generation check, central TX gate, TOT,
RX-busy check), and the engine pulls its 16-byte payloads from an 8-frame ring that the TNC fills. Limits and
behaviour, all tested in RadioFoundry's host harness (`m17MessageRadioKissTest`, `m17MessageTxAdapterKissTest`) and in
`tests/unit/test_m17link_port.c`:

- The radio only keys once two frames are queued (or the whole stream, if shorter); 400 ms without them: FAILED, never
  keyed.
- A stream longer than 10.5 s is ended (TIMEOUT); the channel TOT applies first if it is shorter.
- An underrun sends a zero payload and is counted; a cancel, an empty port-2 frame, disarming or the radio's own abort
  end the stream at once.
- The LSF from the host is checked: no encryption, no signature, no subtype bits, META zero, the channel's CAN, a
  valid destination. Anything else is refused.
- RX-only builds (`CONFIG_M17LINK_RX_ONLY`) have no stream TX code and do not offer `TX_STREAM`.

**Codec 2 1600 is not played by the radio.** RadioFoundry's c2fx is a fixed-point port of the 3200 mode only. A 1600
decoder would have to be written from Codec 2's LGPL tables and quantisers and measured on the target; that is not
done. Voice+data (mode B) therefore works end to end through the host: the host encodes 1600 (Codec 2 via the SDK),
the radio relays the stream frames over the air, and the receiving host decodes them. On the radio's own speaker,
mode B voice is silent. This is a documented limitation of Alpha 0.1, not a removed feature.

**Phase 5B:** `m17link-experimental` (overlay 0005) decodes mode B voice on the radio with the native fixed-point
1600 decoder and can send it from local PTT ("My voice codec: 1600+data"). The stream is still forwarded to the host
as before. This is IMPLEMENTED, BUILD_VERIFIED and HOST_VERIFIED only; real-time behaviour on the DM32 is unmeasured.
`m17link-daily` and Alpha 0.2 keep the behaviour above.


## Capability matrix, Phase 6 (`m17link-daily` / `m17link-experimental`)

Every row is HARDWARE_UNVERIFIED: nothing has run on the radio. "Kept" means compiled in, with RadioFoundry's own host
tests passing on the overlay tree.

| Capability | daily | experimental | Status |
|---|---|---|---|
| FM, DMR Tier II (simplex, repeaters), DMR SMS, DMR IP Gateway | yes | yes | kept; HOST_VERIFIED (upstream tests) |
| DMR Tier III trunking | no | no | removed from both in Phase 6 (`-5b` profiles keep the old set) |
| M17 voice 3200 / native 1600 on the radio | yes / yes | yes / yes | BUILD_VERIFIED, HOST_VERIFIED; 1600 timing on the radio unmeasured |
| M17 voice+data, packets, data streams, KISS host link | yes | yes | HOST_VERIFIED, BUILD_VERIFIED |
| Standalone VD application protocol ([M17LINK_VD.md](M17LINK_VD.md)) | yes | yes | HOST_VERIFIED |
| Messages (RAM storage only) | yes | yes | HOST_VERIFIED, SIMULATION_VERIFIED (uiSim) |
| Link test (BERT, PER, BER, RSSI, goodput, RTT, frequency error, audio continuity) | yes | yes | HOST_VERIFIED, SIMULATION_VERIFIED |
| Radio health (debug link, HTTP; host CSV/JSONL) | yes | yes | HOST_VERIFIED |
| Band scope (receive-only stepped RSSI) | no | yes | HOST_VERIFIED, SIMULATION_VERIFIED; no performance claim |
| Airband AM, broadcast FM | RX only | RX only | kept |
| GPS, PPP, TCP/IP, HTTP, Web Control, SNMP, TFTP, ID database, mDNS, rig control, CPS, Debug Link, watchdog | yes | yes | kept |
| Runtime TX inhibit, TX guard (overlay 0004) | yes | yes | BUILD_VERIFIED, `m17linkTxGuardTest` |
