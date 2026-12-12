# Roadmap

Ordered by dependency. Items marked **(operator)** need a human at the bench and the hardware gate in
[BUILD_GUIDE §5](docs/development/BUILD_GUIDE.md#5-hardware-gate).

## Done in Phase 2 (no hardware)
- M17 KISS TNC integrated into RadioFoundry PR 1593 (overlay 0002), `daily*` profiles with ≥ 10 % flash and RAM
  headroom and the full networking stack kept ([RESOURCE_REPORT.md](firmware/RESOURCE_REPORT.md)).
- Tools > M17 host link and the "Host TX?" question in the firmware UI, with `uiSim` tests.
- Voice concealment and stream-trust fixes, voice-quality regression gate.
- Windows x64 package, reproducible OnAir plugin package, synthetic SigMF recordings, hardware readiness kit.

## Next (host side, no hardware)
1. **Extend the independent cross-check** ([CROSSCHECK.md](docs/development/CROSSCHECK.md), stream mode passes both ways) to packets and voice.
2. **Host stream TX** in the firmware: the PR's engine pulls Codec 2 frames from the local vocoder; it needs a source
   switch so KISS port 2 can feed it. Then Codec 2 1600 / data-stream TX.
3. **Codec 2 1600 playback** on the radio (today it is classified and passed to the host, not played).
4. **Share the APRS host TNC buffers with the M17 KISS ring** in `daily-aprs` once exclusivity is proven (≈ 2 KB).
5. **Decimator** for rates of 2 MS/s and above.
6. **Run CI on GitHub** and fix whatever the Windows MSVC job reports.
7. **Load the plugin in real OnAir 4.3.0** and walk through the acceptance table in [ONAIR.md](docs/install/ONAIR.md).
8. Propose the KISS personality upstream in a RadioFoundry issue first, as its AGENTS rules ask.

## Hardware (operator)
9. **Phase 10a: flash `daily-rx-only`** following [READINESS_KIT.md](docs/hardware/READINESS_KIT.md).
   - Record the bootloader install log.
   - Check that FM RX, DMR RX, airband RX and broadcast RX still work, and that every PTT shows "TX inhibited".
10. **Phase 10b: RSP1B captures**
   - authorized M17 signals only (own lab signal or a licensed amateur M17 channel)
   - record SigMF, run replay, compare with Studio
11. **Bench H1: spectrum check into a dummy load** with a TX-capable profile.
   - deviation
   - occupied bandwidth
   - RRC 0.2 approximation cost
   - mic route (GPIO 0x2E)
12. **Bench H2: host TX via KISS** into a dummy load (`daily`).
13. **Phase 11: PLUTO**. Bidirectional M17 in a shielded or attenuated setup on the operator's licensed frequency.
14. **Phase 12**: reliable packet layer (acknowledgements, retries) on top of KISS port 1, measured goodput.

## Later
15. Phase 13: second DM32 (none available).
16. Phase 14: Android client over the KISS/TCP transport.
17. qdmr export verification against a real qdmr import.

## Open engineering questions
- The "robotic" speech in the PR 1593 on-air report. Host measurements ([VOICE_QUALITY.md](docs/development/VOICE_QUALITY.md)):
  Codec 2 3200's own timbre (c2fx adds only 0.17 dB), occasional c2fx octave jumps (upstream), and on weak signals
  the handling of lost frames. Audio underruns on the radio are the open question: the firmware has no RX audio
  underrun counter, so it needs the bench.
- c2fx's quantizer tables come from LGPL Codec 2, and the MIT grant request is unanswered. This matters for
  distributing a firmware image with the `STATIC_CODEC` profiles.
- PR 1593 has 28 conflicting files against RadioFoundry `main`. When it will merge is unknown.
- UART0 shares the PTT line. Is a host link safe enough during TX? The `sharedptt` gate exists; it needs measuring.
- The airband AM demodulator path in the FD6818 is a hypothesis in the upstream docs. So are the RDA5807M wiring
  questions B1–B5.
