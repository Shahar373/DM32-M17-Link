# M17 compatibility matrix (SDR modem layer)

The receive and transmit bit paths are the M17Link Core's (`core/src`). The SDR modem layer adds front-end DSP
(AFC, channel filter, measurements), voice assembly, TX burst shaping and lab tools. It does not change any bit
format. "Same core" means the modem layer passes samples to the core and adds no bit processing of its own.

## Evidence sources

| Source | What it checks | Where | Label |
|---|---|---|---|
| **m17ref** (this branch) | An encoder written independently from the M17 specification, compared bit for bit with the core: CRC vectors, Golay(24,12), callsigns, LSF frames, whole packet transmissions (19–822 B, including frame boundaries and Hebrew) and stream transmissions (1–50 frames) | `sdr/m17link_sdr/m17ref.py`; `m17link-sdr compat-check` (25 checks, 0 failed) | HOST_VERIFIED |
| SP5WWP cross-check (existing) | The core against SP5WWP's independent M17 implementation (end-to-end voice+data through IQ) | `ci.yml` → `tools/crosscheck/crosscheck.py` | CI (not re-run here) |
| m17-conformance (existing) | Recorded result: layer 1, 608 pass / 0 fail, spec 2.2.0 | `upstream/m17-conformance/m17link-core-0.1.0-spec2.2.0.json` | CI record (not re-run here) |
| Phase 12 live reception (existing) | An SMS from a DM32 received with an RSP1A through SDRconnect, with the baseline `Decoder` | STATUS.md, Phase 12.1 | HARDWARE (earlier phase, baseline receiver, not the modem) |

The m17ref and the core were written by different code paths, but this session wrote m17ref after reading the
same specification. A shared misreading is possible. The SP5WWP cross-check is the independent check for that.

## Matrix

| Feature | Spec | RX (modem layer) | TX (samples) | Evidence |
|---|---|---|---|---|
| 4FSK, 4800 sym/s, ±800/±2400 Hz, dibit map 01→+3, 00→+1, 10→−1, 11→−3 | yes | same core | same core + `shape()` | m17ref symbols; waveform analyzer: levels 2391/795/−797/−2385 Hz after the RX RRC (ratio 3.001) — SYNTHETIC |
| RRC α = 0.5 matched filter | yes | same core | same core | analyzer (SYNTHETIC) |
| Preamble, EOT | yes | same core | same core | m17ref packet/stream transmissions |
| Sync words LSF 0x55F7, stream 0xFF5D, packet 0x75FF | yes | same core | same core | m17ref |
| BERT (0xDF55) | yes | **not decoded** | not generated (m17ref has the BERT preamble variant only) | — |
| LSF: DST/SRC base-40, TYPE, META, CRC-16 (0x5935, init 0xFFFF) | yes | same core | same core | m17ref LSF, CRC vectors |
| Broadcast `@ALL` (0xFFFFFFFFFFFF) | yes | yes | yes | tests |
| LICH, Golay(24,12) ×4, late entry | yes | same core; the voice assembler continues a stream after late entry | same core | m17ref Golay; assembler tests |
| Convolutional code K=5; puncturing P1/P2/P3; QPP interleaver; randomizer | yes | same core (soft Viterbi) | same core | m17ref whole-frame comparison |
| Packet mode: 25-byte chunks, EOF + counter, CRC | yes | same core | same core | m17ref (19–822 B) |
| SMS (type 0x05), strict UTF-8, NUL terminator | M17 packet type | `Decoder` validation unchanged | `M17Transmitter.sms` | Hebrew/English/emoji corpus, exact recovery — SYNTHETIC |
| Stream voice 3200 (data type 2) | yes | same core + `VoiceAssembler` (by FN) | `voice.stream_iq` | golden Codec 2 bits bit-exact — SYNTHETIC |
| Stream voice 1600 + data (data type 3) | yes | same core + assembler; VD text through the existing decoder | `voice.stream_iq` | golden 1600 bit-exact — SYNTHETIC |
| EOS bit, FN wrap (15 bit) | yes | assembler handles wrap and out-of-order | core | assembler tests |
| Encryption (any type) | yes | **not supported**; voice with the encryption bits set is not assembled | not supported | — |
| META GNSS / VD location | M17Link use | existing decoder | — | `tests/sdr` (unchanged) |
| CAN | yes | reported | settable | tests |
| On-air interoperability with a DM32 (RC1) for the **modem** receiver | — | NOT VERIFIED | NOT VERIFIED | SDR-PL-06, SDR-PL-13 |
| Interoperability with other M17 radios / M17 reflectors | — | NOT VERIFIED | NOT VERIFIED | — |

## What could still be incompatible

- **Codec 2 mode 1600 frame layout:** taken from the existing code (8 bytes of voice per 40 ms plus 8 data bytes).
  Only checked against our own encoder.
- **TX ramp:** the shaped burst adds `ramp_ms` of unmodulated carrier before the preamble. A receiver that needs
  the preamble from the first sample is unaffected (the preamble is complete), but no real M17 radio has received
  it yet (SDR-PL-13).
- **DM32 TX frequency error and deviation:** unknown. The AFC handles up to ±8 kHz in simulation.
