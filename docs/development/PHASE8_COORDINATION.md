# Phase 8 — coordination (Claude Code ⇄ ChatGPT/Codex ⇄ Shahar)

The shared hand-off document. Update after every milestone. Keep the other developer's sections as they are.

## Branches

| Item | Value |
|---|---|
| Claude working branch | `claude/nice-ramanujan-2zu5nc` (the session's assigned branch; the brief proposed `claude/data-only-studio`, same content) |
| Base branch / commit | `codex/c1a-timing` @ `8d7c583d748e0b1525234e19468d3091ea6d17a0` |
| Latest Claude commit | see `git log origin/claude/nice-ramanujan-2zu5nc` (this file is part of it) |
| Open PRs at start | none. No earlier unmerged Claude work (`claude/stoic-goldberg-go1z0c` = base `6ee3c5e`, no extra commits) |
| Current phase | 8.1–8.4 done on host/simulation; 8.5, 9–15 research documents |

## Completed (Claude)

| Work | Files | Status |
|---|---|---|
| DATA ONLY audit, 15 findings | `docs/development/DATA_ONLY_AUDIT.md` | done |
| Two-peer firmware-faithful simulator | `host/sdk/python/m17link/peer_sim.py` | SIMULATION_VERIFIED |
| DATA ONLY application session (state machine, milestones) | `host/sdk/python/m17link/data_session.py` | SIMULATION_VERIFIED |
| Payload kinds, safe names, no-overwrite save | `host/sdk/python/m17link/payloads.py` | HOST_VERIFIED |
| Exclusive port ownership | `host/sdk/python/m17link/ports.py`, `studio/.../messenger_view.py` | HOST_VERIFIED |
| Studio Messenger > DATA ONLY tab | `studio/m17link_studio/data_only_view.py`, `app.py` | SIMULATION_VERIFIED (offscreen Qt) |
| APL over DATA ONLY + half-duplex guard `tx_gap` | `host/sdk/python/m17link/apl.py` (opt-in, default unchanged) | SIMULATION_VERIFIED |
| File-transfer benchmark | `tools/benchmark/file_transfer.py`, `docs/development/FILE_TRANSFER_BENCHMARK.md` | SIMULATION MODEL |
| Hebrew bidi reference + prototype screens | `host/sdk/python/m17link/bidi.py`, `tools/ui_mock/hebrew_proto.py` | HOST_VERIFIED (differential fuzz) |
| Architecture/feasibility docs | `docs/architecture/{FILE_TRANSFER,HEBREW_SUPPORT,LINK_QUALITY,RADIO_UI_REDESIGN,RASPBERRY_PI_GATEWAY,VOICE_MESSAGES,FUTURE_CAPABILITIES}.md` | documents |

## Work in progress / next (Claude)

1. Quick-reply editor in Studio (import/export JSON, reorder, favourites) on top of the radio Messenger's existing
   quick replies — needs the on-radio storage format from ChatGPT (Q-3).
2. Link-quality table per station in Studio from VD echo/heard data (LINK_QUALITY.md §4).
3. Mock Telegram gateway on `peer_sim` (RASPBERRY_PI_GATEWAY.md §6).
4. Switch Studio DATA ONLY to fragmented transfers (APL) once CR-005 lands.

## Files owned by Claude in this phase

`studio/m17link_studio/data_only_view.py`, `host/sdk/python/m17link/{data_session,payloads,ports,peer_sim,bidi}.py`,
`tools/benchmark/file_transfer.py`, `tools/ui_mock/hebrew_proto.py`, the new tests, the docs listed above.

## Files changed that others own or share

| File | Change | Why | Compatibility |
|---|---|---|---|
| `host/sdk/python/m17link/apl.py` | `Endpoint(..., tx_gap=0.0)` + `_guard()` | half-duplex guard for stream bearers (D-04) | default 0: identical behaviour, all `test_apl.py` pass |
| `studio/m17link_studio/messenger_view.py` | claims/releases its port in `REGISTRY` | exclusive port with DATA ONLY | UI unchanged |
| `studio/m17link_studio/app.py` | adds the tab; shuts the session down on close | — | — |

No firmware, Codec2, DSP, audio, RTOS, KISS internals or `bearer.py`/`data_only.py`/`client.py` were changed.

## Interfaces introduced

- `DataOnlySession(owner, on_event, registry, poll_s, auth_timeout_s)`: `connect(target, own, can, sim)`,
  `disconnect()`, `request_arm()`, `send(dst, Payload, confirm_broadcast)`, `retry(id)`, `cancel()`,
  `shutdown()`, `snapshot()`, `export_log()`, `sim_control(action, ...)`. Events: `connection, status, transfer,
  progress, received, peer_received, log, error`.
- `XState`: IDLE, PREPARING, QUEUED, WAITING_FOR_AUTHORIZATION, TRANSMITTING, SUBMITTED, AWAITING_ACK, DELIVERED,
  FAILED, CANCELLED, TIMEOUT.
- `peer_sim`: `Medium`, `VirtualRadio`, `RadioConfig`, `ChannelModel`, `PeerTransport`, `ProtocolHarness`, `pair()`.
- `ports.REGISTRY.claim/release`, `PortBusy`.
- `payloads.make(kind, value)`, `classify()`, `safe_name()`, `write_new()`.
- `bidi.visual()`, `visual_lines()`, `wrap()`, `levels()`.

## Dependencies

No new runtime dependency. `python-bidi` is used only by an optional differential test (skipped when absent).
Pillow (already used by `tools/ui_mock`) for the Hebrew prototype.

## Known issues

D-01 … D-14 in DATA_ONLY_AUDIT.md. Claude-side limits: the "measured elapsed" includes the 0.25 s status-poll
granularity; DATA ONLY v1 cannot confirm delivery; the simulator's busy-channel and RX-loss timing are assumptions.

## Open questions

- Q-1 (Shahar/ChatGPT): does the DM32 key a host stream while it is receiving another station (D-10)?
- Q-2 (ChatGPT): which CAN does a host stream use — channel CAN as the code suggests (D-06)?
- Q-3 (ChatGPT): format and location of the radio Messenger's quick-reply list (for Studio sync, Phase 9.2).
- Q-4 (Shahar): policy for automatic ACKs. APL's receiver answers ACKs by itself once its radio is armed; the radio
  Messenger's PC client queues receipts for manual submission. Is "armed for this session" consent for ACKs?
- Q-5 (ChatGPT): RadioFoundry's bitmap font format and the free flash in the profile meant to carry Hebrew.

## Change requests for ChatGPT

### CR-001 Absolute-deadline stream pacing with a small lead
- PRIORITY: P0 (blocks reliable transfers above ~1 KB on hardware, predicted)
- PROBLEM: relative `time.sleep(0.040)` drifts; the radio zero-fills an empty ring (D-01).
- EVIDENCE: `test_host_pacing_drift_zero_fills_on_the_radio_cr001`; real-time sim run failed 3836 B with 1 zero frame.
- AFFECTED FILES / FUNCTIONS: `host/sdk/python/m17link/bearer.py` `M17StreamBearer._transmit`; also
  `client.py` `KissClient.send_stream` (absolute already, but no lead).
- PROPOSED SOLUTION:
  ```python
  t0 = time.monotonic()
  for i, f in enumerate(frames):
      if t._cancel.is_set(): self.client.abort(); return        # CR-002
      d = t0 + max(0, i - LEAD) * 0.040 - time.monotonic()        # LEAD = 3 (ring is 8)
      if d > 0: time.sleep(d)
      self.client.send_frame(K.PORT_STREAM, f)
  ```
  Validated in `peer_sim` (3836 B, 10 ms jitter, 5 ms serial latency: 0 zero-fill, 0 drops).
- API IMPACT: none. MEMORY IMPACT: none (host). BACKWARD COMPATIBILITY: same wire bytes, earlier.
- REQUIRED TESTS: the CR-001 simulation test with `lead=3`; Shahar H-3.

### CR-002 Cancel with OP_ABORT, not a 0-byte frame
- PRIORITY: P1. PROBLEM/EVIDENCE: D-03, `test_empty_frame_is_not_a_stop_but_abort_is`.
- AFFECTED: `M17StreamBearer._transmit` (cancel branch). SOLUTION: `self.client.abort()`.
- API/MEMORY: none. COMPATIBILITY: ABORT is in control v1. TESTS: sim cancel test; Shahar H-6.

### CR-003 Export the stream zero-fill counter in GET_STATUS
- PRIORITY: P1. PROBLEM: D-02, zero-fill is invisible to hosts.
- AFFECTED: `firmware/host_interface/m17_tnc.c` GET_STATUS reply; overlay 0002 `radio_m17_host_stream_underruns()`;
  `client.py get_status()` (add optional 7th counter `stream_zero_fill` when present).
- SOLUTION: append one u32 after `protocol_violations`.
- API IMPACT: additive. MEMORY: +4 B reply. COMPATIBILITY: older hosts ignore trailing bytes.
- TESTS: `test_m17link_port.c`/TNC unit test for the new field; SDK parse test with 6 and 7 counters.

### CR-004 Report TX inhibit in GET_STATUS
- PRIORITY: P2. PROBLEM: Studio cannot show TX inhibit; today it shows "not reported".
- SOLUTION: one more status flag byte (or a flags u8 appended), meaning "TX inhibited by profile/operator".
- COMPATIBILITY: additive. TESTS: unit + Studio display test.

### CR-005 Stream bearer: wait for the radio to finish, and fail on refusal
- PRIORITY: P1. PROBLEM: D-04, D-05.
- AFFECTED: `M17StreamBearer._transmit`, `Bearer._run`.
- SOLUTION: after the EOS frame, poll `get_status()` until `stream_active == 0` (timeout = ring depth × 40 ms + 1 s);
  compare `tx_refused`/`underruns`/`dropped_host_frames` (and CR-003's counter) before/after; FAILED with reason.
- API IMPACT: SENT then means "aired without radio-reported error". TESTS:
  `test_without_the_guard_back_to_back_datagrams_collide` must then deliver both.

### CR-006 Report the channel CAN (and own callsign) in GET_INFO
- PRIORITY: P2. PROBLEM: D-06. SOLUTION: append CAN (u8) and own callsign (6 B) to GET_INFO.
- COMPATIBILITY: `TncInfo.unpack` already tolerates trailing data after profile.

### CR-007 Event fan-out in KissClient (shared connection manager)
- PRIORITY: P3. PROBLEM: D-09. SOLUTION: `KissClient.subscribe(filter) -> queue`; each bearer gets its own bounded
  queue. Lets Conversations and DATA ONLY share COM4. TESTS: two bearers on one SimTransport.

### Notes for the C1a work (no request)
Nothing in this phase touches Codec2, DSP or audio. The 1600 decode peak investigation is untouched.

## Requests for Shahar (hardware only)

All tests: TX inhibited unless the step says otherwise; transmitting steps need a dummy load or an antenna on a
frequency you are licensed for, and your explicit go-ahead. Stop at the first unexpected key-up.

| ID | Purpose | Radios | Transmits |
|---|---|---|---|
| H-1 | Studio DATA ONLY connects to the real radio, reads info/status | 1 | no |
| H-2 | Exclusive port: Conversations and DATA ONLY | 1 | no |
| H-3 | DATA ONLY 100 / 1000 / 3836 B, before and after CR-001 | 2 | yes |
| H-4 | Channel CAN vs host CAN | 2 | yes |
| H-5 | Busy channel behaviour | 2 (+ a third transmitter or voice) | yes |
| H-6 | Cancel stops the radio within one frame | 1 | yes (dummy load) |

Commands and pass/fail criteria are in `docs/development/CLAUDE_STATUS.md` §8.

## Next planned work (joint)

CR-001/002/005 (ChatGPT) → H-3 (Shahar) → Studio fragmented transfers on APL with the guard (Claude) → receipts and
quick-reply sync (joint) → Hebrew on the radio (C port of `bidi.py`, glyphs; joint) → link quality UI.
