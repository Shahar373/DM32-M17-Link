# End-to-end voice+data test (simulation)

**Status: SIMULATION_VERIFIED (2026-12-13).** 38 checks, 0 failures. This is simulated interoperability, built on
synthetic IQ and an independent decoder. **It is not RF interoperability and not a hardware result.** Nothing here
touches a radio, a transmitter or an SDR.

## The chain

```
station A  firmware/apps (the code the radio runs): Messages composes; m17l_apps_tx_data fills each frame's
           8-byte data half, as the radio's audio callback does
        -> Codec 2 1600 (reference libcodec2, loaded at run time) encodes synthetic speech into the voice half
        -> M17 stream: LSF, LICH, FEC (M17Link Core)
        -> 4FSK baseband, RRC -> FM IQ, 240 kS/s, +5 kHz carrier offset, AWGN (CNR 30 dB in 9 kHz)
channel    tools/e2e/indep_rx.py: an FM demodulator, channel filter and RRC matched filter written separately
           with numpy (no M17Link Core code) -> float symbols -> SP5WWP's m17-decoder-sym / m17-packet-decode,
           run as separate processes (GPL-2.0: executed, never linked or copied)
station B  frames by frame number; missing numbers are lost frames -> m17l_apps_rx_slot / m17l_apps_rx_packet
           (the firmware's receive path) -> inbox, receipts; the voice half -> Codec 2 1600 decode -> PCM
```

Both directions run. B answers in its own voice transmissions, and its receipts ride on them back to A.

Program: `tests/e2e/m17l_e2e.c` (ctest `m17l_e2e`, with `-DM17LINK_SP5WWP=<dir>`). The independent tools come from
`tools/e2e/build_sp5wwp.sh <dir>`, pinned to libm17 `c749bb40` and M17_Implementations `92630c35`. CI runs both
the test and the existing cross-check ([CROSSCHECK.md](CROSSCHECK.md)) in the `linux` job and uploads `e2e.json`.

## Scenarios and results (CNR 30 dB)

| # | Scenario | Result |
|---|---|---|
| 1 | A→B, short text in A's voice transmission, receipt requested | 50/50 frames; voice bits exact; text in B's inbox, sender A, notification |
| 2 | B→A, reply, with the receipt for 1 | 50/50 frames; message 1 becomes DELIVERED on A; reply in A's inbox |
| 3 | A→B, 80-byte text fragmented over many slots; frame 6 blanked in the IQ | the decoder lost 2 frames while it resynchronised; the repeat delivers the text; B counts the lost slots |
| 4 | A→B, a data half corrupted after decoding (errors the FEC let through) | VD CRC rejects it (`crc_fail` +1); the repeat delivers exactly one copy |
| 5 | A→B, the same transmission received twice | one inbox entry; duplicates counted |
| 5b | B→A, receipts for 3–5 | 4 or more of A's sent messages DELIVERED; B's queue empty |
| 6a | A→B packet, VD RAW 0x00 with a receipt request | packet decoded by SP5WWP's packet decoder, byte-identical; in B's inbox |
| 6b | B→A voice | the packet message becomes DELIVERED (receipts ride on voice only) |
| 6c | A→B plain M17 SMS 0x05 (no receipt) | decoded, CRC match, in B's inbox flagged SMS |
| 7 | A queues 8 messages; the queue holds 4 | 4 queued, 4 refused at once as FAILED (visible, resend by hand); 120/120 voice frames exact |
| 7b | A→B with the opt-in battery report | report received |

**Voice is never blocked by data.** In every frame of every transmission, the voice half equals Codec 2's output for
the same audio encoded with no data. The data source is called exactly once per 40 ms frame, and on the host it
takes 0.6–5.5 µs at most. That is host time, not C-SKY time: the radio's figure is unmeasured. A full queue refuses
new messages instead of waiting. Every received frame was decoded to 320 PCM samples.

At CNR 15 and 10 dB, all 38 checks still pass (one lost frame in some runs).

**Not checked bit-for-bit:** decoded PCM. Codec 2's decoder draws random phases for unvoiced speech from one state
shared by all decoders in a process. Bit-exact voice parameters are the meaningful check here.

## What it does not show

- **No RF.** Real-world effects are absent: real transmitters, receivers, fading, clock error, deviation error and
  interference. The channel is synthetic.
- **No on-radio Codec 2.** The voice codec is the reference libcodec2, not the radio's native c2x1600. The
  c2x1600 port is bit-exact to the reference in the host tests (`m17VoiceC1600Test`), but it has not run on the
  radio.
- **The radio's own receiver is not tested.** The receive side is SP5WWP's decoder, not the DM32's receiver;
  station B's application code is the firmware's.
- **Not interoperable with other M17 radios.** Only that the M17 layer matches an independent implementation. The
  VD application protocol is specific to M17Link: other M17 stations hear the voice and ignore the data half.
