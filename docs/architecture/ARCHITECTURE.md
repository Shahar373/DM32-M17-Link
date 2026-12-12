# Architecture

```
                 ┌──────────────────────── DM-32UV (RadioFoundry + PR 1593 + overlay) ─────────────────────────┐
 operator keys ─▶│ UI ─▶ radio_sm (TX gate: inhibit, band, TOT, callsign) ─▶ M17 engine ─▶ HR_C7000 PHY / FD6818 │
                 │                          ▲                                                                   │
                 │        m17_tnc (planned) ┘◀── UART0 115200 (shared with PTT) ──┐                             │
                 └──────────────────────────────────────────────────────────────────┼─────────────────────────────┘
                                                                                    │ M17 KISS v0.1 + M17L ctl v1
   ┌────────────────────────────── host PC (Windows x64 / Linux / Raspberry Pi 5) ──┼─────────────────────────────┐
   │  transport.py (serial / TCP / sim) ─▶ client.py (KissClient, bounded queues) ◀─┘                             │
   │        ▲                                   │                                                                 │
   │  tnc_sim.py (SIMULATED TNC: real core TX → channel → real core RX)                                          │
   │                                            ▼                                                                 │
   │  Studio (Qt) ◀── engine.py ◀── core (libm17link, C) ◀── iq.c front end ◀── adapters/ (SigMF replay, Soapy RX) │
   │  CPS model (cps.py): schema v1, validation, approval token, no write path                                    │
   │  OnAir plugin (m17link-m17.so/.dll): ABI v1, RX only, links core statically                                  │
   └─────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
          RSP1B / PLUTO RX ──▶ SoapySDR ──▶ adapters/soapy (receive only)
```

## Layers

### 1. Core (`core/`, C11, MIT, no dependencies)
- **m17_basic / fec / frames / packet**:
  - address codec (spec 2.2.0 categories)
  - CRC-16 0x5935
  - Golay(24,12)
  - K=5 convolutional encoder and soft Viterbi decoder, with punctures P1/P2/P3
  - QPP interleaver and randomizer
  - LSF, LICH, stream, packet and BERT frames
  - PRBS9
- **rx.c**: symbol-domain receiver. Main steps:
  - Optional RRC matched filter.
  - Least-squares sync fit, which gives gain, offset and timing.
  - Tracking with parabolic timing refinement, and flywheel coasting through damaged syncs.
  - LICH late entry.
  - A *trusted* flag on stream frames. Stream frames have no CRC, so the trusted flag gates on FEC metrics and LICH
    consistency.
  - Events go out through one callback: `sync`, `lsf`, `stream`, `packet_frame`, `packet`, `bert`, `eot` and
    `sync_lost`.
- **iq.c**: tune (NCO), channel low-pass, integer decimation, FM quadrature discriminator, then fractional
  resampling to 48 kHz and `m17_rx`.
- **tx.c**: symbol generation, RRC modulation and FM IQ. This is for synthetic signals only; nothing drives a radio.
- **voice.c**: Codec 2 through `dlopen`, so the core stays MIT and Codec 2 (LGPL-2.1) stays a separate library.
- The core is built as a static library (for the CLI, tests and the plugin) and as the shared `libm17link`, which
  Python uses through ctypes.

### 2. Host link
- **`host/kiss/`** (freestanding C, also built into the firmware-side TNC):
  - KISS encoder and incremental decoder
  - M17 KISS port helpers
  - M17Link control-extension codec
- **`firmware/host_interface/m17_tnc.c`**: the TNC state machine.
  - Talks to the radio only through a HAL of function pointers, so it runs unchanged on the host and in the
    firmware.
  - Enforces the TX rules: disarmed at start, operator confirmation, SRC == own callsign, no encryption, 80 ms
    underrun watchdog, maximum TX duration, bounded queues, abort.
  - 1232 bytes of state; no large stack buffers.
- **Python SDK** (`host/sdk/python/m17link/`):
  - `kiss.py`: a Python mirror of the C codec.
  - `transport.py`: serial (DTR and RTS held low, because UART0 shares PTT), TCP, and a simulated link.
  - `client.py`: a reader thread with a bounded drop-oldest queue, control requests with sequence numbers and
    timeouts, reconnect with backoff, and paced stream TX with cancel.
  - `tnc_sim.py`: SimulatedTNC.
  - `cps.py`: the CPS model.
  - `core.py`: ctypes bindings.

### 3. Firmware (`firmware/`)
Upstream RadioFoundry is pinned and fetched, not copied. Our changes are overlays (patches), applied by
`build_profiles.sh`. Overlay 0001 adds `CONFIG_M17LINK_RX_ONLY` (see `firmware/profiles.md`). The TNC integration
is planned (ROADMAP item 1).

### 4. Applications
- **Studio** (`studio/`):
  - A source thread (Demo, File or, later, KISS/SDR) feeds `Engine`.
  - `Engine` holds bounded deques for events (with a drop counter), the scope buffer and the spectrum buffer.
  - The Qt GUI polls the engine on a timer, so the decoder never blocks the UI and the UI never blocks the decoder.
- **OnAir plugin**: a thin C adapter from `OnAirPluginVTable` to `m17_iq_rx`. No OnAir code is linked; only the CC0
  ABI header is used.
- **Adapters**:
  - `adapters/replay` reads SigMF recordings.
  - `adapters/soapy` is receive-only SoapySDR capture and live decode.
  - Directories `adapters/pluto` and `adapters/sdrplay` are reserved. Both devices are reached through Soapy.

## Data flow rules
- Every queue is bounded and counts its drops: the client RX queue, the TNC host queue (64 frames), the TNC RX queue
  (256), the Studio event deque, and the OnAir frame table.
- Every synthetic source marks its data:
  - SigMF `m17link:synthetic: true`
  - the Studio banner
  - the SIMULATION capability bit in GET_INFO
  - the "SYNTHETIC DEMO DATA" footer in the UI simulator
- TX paths exist only in the simulated TNC (loopback into the simulated channel) and in the planned firmware TNC.
  The SDR adapters and the OnAir plugin have no TX code.
