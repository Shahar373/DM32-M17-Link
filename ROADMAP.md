# Roadmap

Ordered by dependency. Items marked **(operator)** need a human at the bench and the hardware gate in
[BUILD_GUIDE §5](docs/development/BUILD_GUIDE.md#5-hardware-gate).

## Phase 5B: RX+TX from the first release (in progress, no hardware)
- **Done:**
  - profiles `m17link-daily` and `m17link-experimental` (RX+TX, all networking, every protection);
  - TX guard (overlay 0004): one local Remote TX permission for every host-originated TX path, host can never clear TX
    inhibit, no debug-link register writes, no RAM stub;
  - preflight `--rxtx`; CI builds and checks both without publishing binaries;
  - RX-then-TX operator plan with a dummy load ([RXTX_OPERATOR_TEST_PLAN.md](docs/release/RXTX_OPERATOR_TEST_PLAN.md));
  - native Codec 2 1600 decode and encode in `m17link-experimental` (overlay 0005; split into 20 ms halves,
    bit-exact; c2fx stays for 3200). Host-verified and build-verified, not timed on the radio.
  - 1600 decoder optimisation from a per-function profile (−12 % on the ARM proxy, quality unchanged);
  - encoder pitch tests against known pitch, with a CI gate (no tracker change needed);
  - runtime diagnostics: 1600 decode/encode time per half, deadline misses, 1600 codec bench with no RF;
  - licence paths ([CODEC2_LICENCE_PATHS.md](docs/development/CODEC2_LICENCE_PATHS.md)) and the standalone
    voice+data design ([STANDALONE_VOICE_DATA.md](docs/architecture/STANDALONE_VOICE_DATA.md)).
- **Next:**
  - C1 on the radio decides whether more CPU work is needed (estimate: ≈ 32.9 ms worst case per 40 ms, above the
    25–30 ms target); candidates: a faster 512-point real FFT, one log per bin pair, fewer envelope bins;
  - standalone voice+data: RX data sink, then text and position sources;
  - the licence decision (operator, with advice).
- **Hardware (operator):** R0–R4 receive-only on `m17link-daily`, then the separately approved T steps into a dummy
  load; C1–C6 on `m17link-experimental`.

## Done in Phase 2 (no hardware)
- M17 KISS TNC integrated into RadioFoundry PR 1593 (overlay 0002), `daily*` profiles with ≥ 10 % flash and RAM
  headroom and the full networking stack kept ([RESOURCE_REPORT.md](firmware/RESOURCE_REPORT.md)).
- Tools > M17 host link and the "Host TX?" question in the firmware UI, with `uiSim` tests.
- Voice concealment and stream-trust fixes, voice-quality regression gate.
- Windows x64 package, reproducible OnAir plugin package, synthetic SigMF recordings, hardware readiness kit.

## Done in Phase 4 (no hardware)
- Docs corrected for the operator's radio (NRF 049, boot-ROM route with read-back, calibration page 0x0B3000,
  existing backups); DM32-Trunking knowledge transfer; overlay 0003 (RX-only: no debug-link register writes, no
  RAM-stub entry).
- Offline preflight GO/NO-GO, Windows validation kit, Windows package run on a CI Windows runner, CI release
  artifact `M17Link-alpha-0.2`.
- Two-stage IQ decimator for 2–10 MS/s; Codec 2 firmware study.

## Done in Phase 3 (no hardware)
- Host data streams and host-encoded voice+data TX in the firmware (overlay 0002), behind the same TX gate.
- Host-link mode test for UART0 (KISS, PPP, CPS, Debug Link), `m17link` Debug Link view, read-only Web status page.
- SDK: unified bearer API, application-layer protocol, IPv4/UDP over M17 packets (simulation).
- Studio: SDR research, Communication, Networking and full CPS tabs; SigMF analyzer (CLI + Studio).
- Cross-check extended to packet mode; soak, fuzz, leak and UI responsiveness runs; aarch64 under qemu.
- `daily-rx-only-novoice` profile (no c2fx); Alpha 0.1 package, readiness matrix, operator kit.

## Next (host side, no hardware)
1. **c2fx licence**: follow up the MIT grant request; until then on-radio M17 voice images stay PARTIAL.
2. **Codec 2 1600 playback** on the radio would need a 1600 decoder in c2fx (it is 3200 only).
3. **Share the APRS host TNC buffers with the M17 KISS ring** in `daily-aprs` once exclusivity is proven (≈ 2 KB).
4. **Decimator** for rates of 2 MS/s and above.
5. **Run CI on GitHub** and fix whatever the Windows MSVC job reports.
6. Propose the KISS personality upstream in a RadioFoundry issue first, as its AGENTS rules ask.

## Hardware (operator)
9. **Alpha 0.2 validation, gates G0 and HW0–HW9** following [OPERATOR_VALIDATION.md](docs/release/OPERATOR_VALIDATION.md):
   identification, two backups, revision check, then (with approval) `daily-rx-only-novoice`, RX-only checks,
   host link on the CH340, conventional RX, SDR decoder validation and the first real OnAir run.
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
14. **Phase 12 on air**: the application-layer protocol (done in simulation) between two stations, measured goodput.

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
  distributing any firmware image with on-radio M17 voice (`CONFIG_M17_VOICE=y`); `daily-rx-only-novoice` avoids it.
- PR 1593 has 28 conflicting files against RadioFoundry `main`. When it will merge is unknown.
- UART0 shares the PTT line. Is a host link safe enough during TX? The `sharedptt` gate exists; it needs measuring.
- The airband AM demodulator path in the FD6818 is a hypothesis in the upstream docs. So are the RDA5807M wiring
  questions B1–B5.
