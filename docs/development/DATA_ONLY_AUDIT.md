# DATA ONLY — end-to-end audit (Phase 8.1)

Author: Claude Code. Base: `codex/c1a-timing` @ `8d7c583`. Date: 2026-12-13.

Scope: the whole DATA ONLY path, Studio GUI → application layer → Python SDK → KISS client → serial transport →
DM32 firmware (KISS TNC, host stream ring, M17 engine) → RF → receiving DM32 → receiving application.

**Evidence levels.** Every finding says where its evidence comes from: *code* (read in this repository), *simulation*
(`m17link.peer_sim`, a model of the firmware's stream path written for this audit), or *hardware* (none yet: no
finding below has been reproduced on a radio). A simulated failure is a prediction for the radio, not a measurement.

## 1. The path as implemented

| Layer | File / function | DATA ONLY support | Status |
|---|---|---|---|
| Studio GUI | `studio/m17link_studio/data_only_view.py` (new) | Messenger > DATA ONLY tab | IMPLEMENTED, SIMULATION_VERIFIED |
| Application session | `host/sdk/python/m17link/data_session.py` (new) | state machine, milestones, radio counters | IMPLEMENTED, SIMULATION_VERIFIED |
| SDK bearer | `bearer.py` `M17StreamBearer`, `data_only.py` `DataOnly` | type 1 stream, u16 length + CRC-16 framing, ≤ 3836 B | IMPLEMENTED, SIMULATION_VERIFIED |
| KISS client | `client.py` `KissClient` | port 2 LSF + 26-byte frames, control ext. v1 | SIMULATION_VERIFIED |
| Serial transport | `transport.py` `SerialTransport` | 115200 8N1, DTR/RTS held low | IMPLEMENTED, HARDWARE_VERIFIED only for status/bench (`rfoundry_debug.py`), not for DATA ONLY |
| Firmware TNC | `firmware/host_interface/m17_tnc.c` `on_stream()` | LSF → `tx_stream_begin`, frames → `tx_stream_frame`, 80 ms watchdog | BUILD_VERIFIED (host tests) |
| Firmware stream ring | overlay 0002 `radio_m17_host_stream_*`, `hs_tx_voice()` | 8-frame ring, start at 2 frames, **zero-fill when empty** | BUILD_VERIFIED |
| M17 engine | overlay 0002 `radio_m17_stream_tx_prepare(dst, data_type)` | builds the LSF itself (own SRC, channel CAN) | BUILD_VERIFIED |
| RX radio → host | `m17_tnc_rx_lsf()` and stream taps | forwards stream LSF and frames on port 2 | BUILD_VERIFIED |
| Receiving app | `DataOnly._on_event` | filters type/CAN/destination, checks FN sequence and CRC | SIMULATION_VERIFIED |

Throughput budget: a stream frame on the cable is 26 bytes + KISS framing (≈ 29–32 B); at 25 frames/s that is
≈ 0.8 kB/s of the serial line's ≈ 11.5 kB/s (7 %). Serial bandwidth is not a bottleneck. Serial *timing* is (D-01).

## 2. Findings

Severity: CRITICAL (data loss in normal use), HIGH (data loss or wrong status in a common case), MEDIUM, LOW, INFO.
Owner follows the team split: ChatGPT/Codex (SDK transport, firmware), Claude (Studio, application layer, simulator),
Shahar (hardware tests).

### D-01 CRITICAL (predicted) — host pacing drift starves the radio's 8-frame ring; the radio inserts zero frames
- **Evidence (code).** `M17StreamBearer._transmit()` sends a frame, then `time.sleep(0.040)` — relative pacing, so
  every frame's write time, scheduler latency and USB latency add up. The firmware's `hs_tx_voice()` (overlay 0002)
  sends **16 zero bytes** whenever the ring is empty at a modem slot and only counts `hs_underruns`. The modem starts
  after 2 queued frames (`radio_m17_host_stream_ready`), so the margin is ≈ 2 frames (80 ms) plus the preamble/LSF.
- **Evidence (simulation).** Real-time run of the unchanged SDK against `peer_sim` on Linux: 100 B and 1000 B
  arrived, **3836 B failed** with one zero-filled frame (`rx_rejected` +1). Deterministic: `ProtocolHarness(lead=0,
  drift_s=0.001)` (1 ms/frame) fails at 3836 B with 3 zero frames
  (`tests/sdk/test_data_only_protocol.py::test_host_pacing_drift_zero_fills_on_the_radio_cr001`).
- **Root cause.** Relative sleeps; no prebuffer.
- **Fix.** CR-001: absolute-deadline pacing `t0 + max(0, i - lead) * 40 ms` with `lead = 3` frames (well under the
  8-frame ring). In simulation it passes 3836 B with 10 ms random jitter per frame and with 5 ms serial latency.
- **Owner.** ChatGPT (SDK transport). **Verify.** Shahar H-3 (two radios, 3836 B ×10); simulation regression test.

### D-02 HIGH — the zero-fill is invisible to the host
- **Evidence (code).** `GET_STATUS` returns `tx_bursts, tx_refused, underruns, dropped_host_frames, dropped_rx_frames,
  protocol_violations`. `underruns` is the TNC's **80 ms watchdog**; `hs_underruns` (zero-fill) is not exported. The
  data_only CLI's post-check therefore passes while the receiver rejects the datagram (shown in the simulation test).
- **Fix.** CR-003: append `stream_zero_fill` (u32) to GET_STATUS. Hosts that read six counters keep working
  (`KissClient.get_status` reads fixed offsets and ignores extra bytes).
- **Owner.** ChatGPT (firmware). The Studio session already reports the simulated equivalent as a warning.

### D-03 HIGH — cancel sends a 0-byte frame, which the firmware does not treat as a stop
- **Evidence (code).** `M17StreamBearer._transmit()` cancels with `send_frame(PORT_STREAM, b"")`. `m17_tnc.c`
  `on_stream()` in STREAM state parses it as a frame, fails, counts `protocol_violations`; the burst continues on
  zero-filled frames until the 80 ms watchdog. Per KISS_INTERFACE.md a 0-byte frame is a *TNC → host* signal.
- **Fix.** CR-002: cancel with `OP_ABORT` (always honoured, flushes queues). `data_session` already calls
  `client.abort()` on cancel and on timeout. **Test:** `test_empty_frame_is_not_a_stop_but_abort_is`,
  `test_cancel_during_transmission_aborts_the_radio`.

### D-04 HIGH — back-to-back datagrams collide with the previous burst's tail
- **Evidence (code + simulation).** The bearer worker starts the next transfer as soon as the previous EOS frame is
  *written*. The radio still airs the ring (and the TNC is already IDLE), so the next LSF hits
  `radio_m17_stream_tx_prepare()` while `hs_on_air` and is refused; the bearer still reports SENT. Reproduced:
  `tests/sdk/test_apl_over_data_only.py::test_without_the_guard_back_to_back_datagrams_collide`.
- **Fix.** CR-005: after EOS, wait until `stream_active == 0` (GET_STATUS) before the next LSF; turn a `tx_refused`
  increase into FAILED. Application mitigation (done): `data_session` sends one transfer at a time and drains;
  `apl.Endpoint(tx_gap=…)` adds a half-duplex guard.

### D-05 MEDIUM — "SENT" means "written to the cable"
- **Evidence.** `Bearer._run()` sets SENT when `_transmit()` returns, even if the radio refused (not armed, inhibit,
  callsign mismatch).
- **Fix (done, application layer).** `data_session` records five separate milestones and requires `tx_bursts` +1 and
  no `tx_refused`/`underruns`/`dropped_host_frames`/`protocol_violations` increase before SUBMITTED. DELIVERED is
  unreachable without a receipt. Bearer-level improvement is part of CR-005.

### D-06 MEDIUM — the host's CAN is not what goes on air
- **Evidence (code).** `radio_m17_stream_tx_prepare(dst, data_type)` takes no CAN: the engine uses the channel's
  configuration. `DataOnly` filters *received* streams by its `can`. A sender's `--can` therefore has no effect, and a
  receiver whose `--can` differs from the far radio's channel CAN silently drops everything.
- **Fix.** Documented in the Studio tooltip ("set this to the radio channel's CAN"); simulator models it
  (`test_radio_uses_channel_can_not_host_can`). CR-006: report the channel CAN in GET_INFO/STATUS so the host can
  show and check it. **Verify:** Shahar H-4.

### D-07 MEDIUM — the old simulator hides D-01 and D-04
- **Evidence.** `tnc_sim.SimulatedTNC` buffers the whole stream until EOS (the data_only CLI raises its buffer to
  240 frames for that reason) and modulates afterwards, so pacing, ring size and tail timing are never exercised.
- **Fix (done).** `m17link.peer_sim` models the rolling ring. Suggest the CLI's offline mode use it (CR-001 notes).

### D-08 MEDIUM — no transfer ID or duplicate suppression in DATA ONLY v1
- A manual retry of a datagram that did arrive is delivered twice; nothing tells the two apart. By design for v1.
  `m17link.apl` (id, bitmap ACK, CRC-32, dedup window) is the layer for that (FILE_TRANSFER.md).

### D-09 MEDIUM — one KISS client, one consumer
- `KissClient` has one event queue; whichever bearer reads it takes every event. DATA ONLY and Conversations cannot
  share a port. **Fix (done):** `m17link.ports.REGISTRY`, an exclusive claim both tabs use. CR-007 proposes an event
  fan-out (shared connection manager) so both can run on one link later.

### D-10 MEDIUM — busy channel behaviour on the radio is unknown
- M17 KISS has no carrier sense. Whether the DM32 keys over a received signal, or refuses, is not in the code we
  have. `peer_sim` refuses (configurable). **Verify:** Shahar H-5.

### D-11 LOW — transmission length margin
- 240 frames × 40 ms = 9.6 s; the TNC stops at `(frames+2)·40 ms > max_tx_s` and at `stream_start + max + 200 ms`.
  Lead-in and drift eat the 0.4 s margin. With CR-001 the host stays ahead and the margin holds; keep STREAM_MTU.

### D-12 LOW — zero-length payload
- The bearer frames 0 bytes (length 0 + CRC). The CLI and `data_session` refuse it. Keep it refused in the UI.

### D-13 LOW — blocking calls on the caller's thread
- `_KissBearer.armed()` and every `KissClient.control()` block up to 1 s. `data_session` makes all of them on its worker;
  the Studio tab never calls the SDK directly.

### D-14 LOW — reconnect during a stream
- `KissClient` reconnects transparently; an interrupted stream cannot resume and the radio disarms after 30 s of host
  silence. `data_session` fails the transfer on link loss and never re-sends by itself.

### D-15 INFO — what is already right
- Type/CAN/destination filtering, FN sequence check, CRC on reassembly, rejection of voice streams, broadcast accepted,
  wrong-length and early-EOS rejected (all covered by `tests/sdk/test_data_only_protocol.py`).
- TX authorization: host TX starts disarmed at power-up, only the radio's own answer arms it, 30 s host silence
  disarms; nothing in the new code changes this.
- Firmware/SDK compatibility: framing is host-to-host; the firmware treats payloads as opaque. Other M17 receivers see
  a valid type 1 stream they cannot interpret (documented in PHASE8.md).

## 3. The 20 audit questions

| # | Question | Answer | Ref |
|---|---|---|---|
| 1 | All layers support DATA ONLY? | Yes, through to the receiving app. Studio tab added. | §1 |
| 2 | Data truncation possible? | Yes on hardware via zero-fill (D-01) or a refused second datagram (D-04); detected by CRC, never delivered wrong. | D-01, D-04 |
| 3 | Buffer limits | Radio ring 8 frames; TNC → host queue bounded; SDK RX 512 events; bearer RX 256 datagrams. | D-01 |
| 4 | Serial throughput | 7 % of 115200 baud. Not limiting. | §1 |
| 5 | Queue overflow | Host too fast → `dropped_host_frames` (sim test `test_host_too_fast_overflows_the_ring`). | D-01 |
| 6 | Frame pacing | Relative sleep drifts. | D-01 |
| 7 | EOS handling | Correct in SDK; firmware TNC idles at EOS while the modem airs the ring. | D-04 |
| 8 | Cancellation | Empty frame ≠ stop; use ABORT. | D-03 |
| 9 | Wrong stream type | Ignored (voice 2/3). | D-15 |
| 10 | Lost frames | Whole datagram rejected; no partial delivery. | D-15 |
| 11 | Duplicate frames | Sequence check rejects. Duplicate *datagrams* not suppressed. | D-08 |
| 12 | Delivery confirmation | None in v1; APL or VD receipts needed. | D-05, D-08 |
| 13 | Shared serial port | Exclusive registry. | D-09 |
| 14 | Thread safety | All radio I/O on one worker per session; counters are monotonic ints. | D-13 |
| 15 | Reconnect | Transparent in client; transfer fails, never auto-resends. | D-14 |
| 16 | Busy channel | Unknown on hardware. | D-10 |
| 17 | Max TX duration | 9.6 s of 10 s; margin needs CR-001. | D-11 |
| 18 | TX authorization | Unchanged and respected. | D-15 |
| 19 | Incorrect CRC | Rejected, counted (`rx_rejected`). | D-15 |
| 20 | FW/SDK compatibility | Compatible; CAN and zero-fill visibility need CR-006/CR-003. | D-02, D-06 |

## 4. How to reproduce

```bash
python3 -m pytest -q tests/sdk/test_data_only_protocol.py tests/sdk/test_apl_over_data_only.py
```
Every case is seeded; `peer_sim.Medium.log` records each frame's fate for replay.
