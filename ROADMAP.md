# Roadmap

Ordered by dependency. Items marked **(operator)** need a human at the bench and the hardware gate in
[BUILD_GUIDE §5](docs/development/BUILD_GUIDE.md#5-hardware-gate).

## Next (host side, no hardware)
1. **Integrate the TNC state machine into RadioFoundry** as a setting-selected host-link personality.
   - Needed because 0xC0 KISS on UART0 already belongs to the APRS TNC.
   - Map `tx_packet` to `radio_m17_packet_tx_prepare()`.
   - Map stream TX to the M17 engine.
   - `operator_confirmed` must come from a UI dialog equivalent to the simulator's `host_confirm` screen.
   - Propose it upstream in an issue first, as RadioFoundry's AGENTS rules ask.
2. **Port the new DM32 screens** (mode selector, host link, host TX confirm, M17 BERT and stream) from the design
   simulator to RadioFoundry's UI framework, with `uiSim` gallery entries.
3. **Independent cross-check decoder.** Run mobilinkd `m17-cxx-demod` (GPL-3) as a separate process on the same
   synthetic files, and compare decoded LSF and payloads. No GPL code is linked.
4. **Decimator** for rates of 2 MS/s and above. This avoids the CPU cost of the single-stage FIR at the RSP1B's
   higher rates.
5. **Run CI on GitHub** and fix whatever the Windows MSVC job reports.
6. **Codec 2 1600 (voice+data)** on the firmware side. It is not written in PR 1593.

## Hardware (operator)
7. **Phase 10a: flash `lab-rx-only`.**
   - Record the bootloader install log.
   - Check that FM RX, DMR RX, airband RX and broadcast RX still work, and that every PTT shows "TX inhibited".
8. **Phase 10b: RSP1B captures**
   - authorized M17 signals only (own lab signal or a licensed amateur M17 channel)
   - record SigMF, run replay, compare with Studio
9. **Bench H1: spectrum check into a dummy load** with a TX-capable profile.
   - deviation
   - occupied bandwidth
   - RRC 0.2 approximation cost
   - mic route (GPIO 0x2E)
10. **Phase 11: PLUTO**. Bidirectional M17 in a shielded or attenuated setup on the operator's licensed frequency.
11. **Phase 12**: reliable packet layer (acknowledgements, retries) on top of KISS port 1, measured goodput.

## Later
12. Phase 13: second DM32 (none available).
13. Phase 14: Android client over the KISS/TCP transport.
14. qdmr export verification against a real qdmr import.

## Open engineering questions
- Root cause of the "robotic" speech in the PR 1593 on-air report. Candidates: c2fx on C-SKY, the soft modem, or
  the old-call gate.
- c2fx's quantizer tables come from LGPL Codec 2, and the MIT grant request is unanswered. This matters for
  distributing a firmware image with the `STATIC_CODEC` profiles.
- PR 1593 has 28 conflicting files against RadioFoundry `main`. When it will merge is unknown.
- UART0 shares the PTT line. Is a host link safe enough during TX? The `sharedptt` gate exists; it needs measuring.
- The airband AM demodulator path in the FD6818 is a hypothesis in the upstream docs. So are the RDA5807M wiring
  questions B1–B5.
