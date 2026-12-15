> **Superseded (Phase 16).** Historical record. Current state: [STATUS.md](../../STATUS.md); hand-off: [docs/phase16/HANDOFF.md](../phase16/HANDOFF.md).

# Claude — Phase 8 status

Branch `claude/nice-ramanujan-2zu5nc` (the brief proposed `claude/data-only-studio`; this session's rules fix the
branch name), based on `codex/c1a-timing` 8d7c583. No PR, no merge, no force push. Coordination with ChatGPT:
docs/development/PHASE8_COORDINATION.md.

## 1. Status

| Feature | Status | Evidence |
|---|---|---|
| DATA ONLY audit (8.1) | IMPLEMENTED (document) | DATA_ONLY_AUDIT.md, D-01…D-15 |
| Studio DATA ONLY tab (8.2) | SIMULATION_VERIFIED | test_data_only_studio.py, screenshot docs/ui-ux/screens/studio/data_only_simulation.png |
| DATA ONLY session / state machine | SIMULATION_VERIFIED | test_data_session.py |
| Serial port exclusivity (Studio) | HOST_VERIFIED | PortRegistry tests; hardware H-2 pending |
| Two-peer simulator with fault injection (8.3) | HOST_VERIFIED | test_data_only_protocol.py (32) |
| CR-001 pacing problem | SIMULATION_VERIFIED (problem shown); fix is ChatGPT's | CR-001 |
| Large file transfer design + benchmark (8.4) | IMPLEMENTED; APL over DATA ONLY SIMULATION_VERIFIED | FILE_TRANSFER.md, FILE_TRANSFER_BENCHMARK.md |
| Standalone DATA ONLY on DM32 (8.5) | design | RADIO_UI_REDESIGN.md §4 |
| Reliable messaging (9.1) | existing receipts kept; DATA ONLY receipts NOT_IMPLEMENTED (wait for CR-005) | — |
| Quick replies sync (9.2) | BLOCKED on Q-3 | — |
| Hebrew bidi (9.3) | HOST_VERIFIED (reference); radio NOT_IMPLEMENTED | HEBREW_SUPPORT.md, test_bidi.py |
| Radio menu redesign (10) | design; needs ui_menus.c audit | RADIO_UI_REDESIGN.md |
| Link quality (11) | design | LINK_QUALITY.md |
| Raspberry Pi gateway (12) | design | RASPBERRY_PI_GATEWAY.md |
| AES-256 (13), boot logo (15) | research | FUTURE_CAPABILITIES.md |
| Voice messages (14) | feasibility | VOICE_MESSAGES.md |
| Hardware | nothing HARDWARE_VERIFIED | §8 |

## 2. Commits

51d6f62 DATA ONLY Studio tab, session, simulator · 9a8bf6a APL over DATA ONLY, tx_gap guard, benchmark ·
3b70897 Hebrew bidi reference and prototype screens · then the documentation commit.

## 3. Files

New: `host/sdk/python/m17link/{peer_sim,data_session,payloads,ports,bidi}.py`,
`studio/m17link_studio/data_only_view.py`, `tools/benchmark/file_transfer.py`, `tools/ui_mock/hebrew_proto.py`,
7 test files, the documents above, screenshots.
Modified: `studio/m17link_studio/app.py` (DATA ONLY tab, shutdown), `messenger_view.py` (claims the serial port),
`host/sdk/python/m17link/apl.py` (`Endpoint(tx_gap=0.0)`, default keeps old behaviour).
Not touched: firmware, Codec2, DSP, audio, KISS framing, `bearer.py`, `client.py`, `data_only.py`.

## 4. Tests

309 passed, 3 skipped (pre-existing Codec2-build skips), ctest 7/7. Details: DATA_ONLY_TEST_REPORT.md.

## 5. Known issues

- K-1: real DATA ONLY > ~1 KB can zero-fill on the radio with the current SDK pacing (CR-001). Studio warns, the
  simulation shows it, the radio has not been measured.
- K-2: Studio cancel uses `client.abort()` (OP_ABORT) itself; the SDK bearer still sends a 0-byte frame (CR-002).
- K-3: SUBMITTED is judged from GET_STATUS counter deltas, which cannot see zero-fill or TX inhibit (CR-003, CR-004).
- K-4: DATA ONLY has no end-to-end receipt; DELIVERED is never shown.
- K-5: Studio Conversations and DATA ONLY cannot share one radio at the same time (one serial owner; CR-007).

## 6. Requests

To ChatGPT: CR-001…CR-007 and Q-2, Q-3, Q-5 (PHASE8_COORDINATION.md). To Shahar: Q-1, Q-4 and §8.

## 7. Next

CR-001/002/005 → H-3 → Studio fragmented transfers on APL with the guard → DATA ONLY receipts → link-quality table in
Studio → Hebrew C port → quick-reply sync after Q-3.

## 8. Hardware tests for Shahar

General: Windows PowerShell in the repository root. Before every step: radio on a channel you are licensed for, a
dummy load where the step transmits, TX inhibit on where the step does not. **Stop** at any unexpected key-up, any
crash/reboot of the radio, or any Studio error dialog you cannot explain; copy the log (Export log) and send it.

Setup, once:
```powershell
py -3 -m pip install PySide6 numpy pyserial
$env:PYTHONPATH = "$PWD\host\sdk\python;$PWD\studio"
```

### H-1 Studio reads the radio (1 radio, no TX)
```powershell
py -3 -m m17link_studio
```
Messenger → DATA ONLY → choose the radio's COM port → Connect. Pass: status CONNECTED, firmware version and
capabilities shown, "TX disarmed", no error. Fail: timeout, wrong firmware, or the radio keys up (stop).

### H-2 Port exclusivity (1 radio, no TX)
With H-1 connected, open Messenger → Conversations and connect the same COM port. Pass: Studio refuses with "COMx is in
use by DATA ONLY"; disconnect DATA ONLY, then Conversations connects. Fail: both connect, or either crashes.

### H-3 DATA ONLY sizes (2 radios, TX, dummy loads or licensed antenna)
Radio B (receiver, COM5), radio A (sender, COM4); replace CALLA/CALLB with your callsigns, same channel.
```powershell
py -3 -m m17link.data_only --port COM5 --own CALLB --can 0 receive received.bin
```
```powershell
py -3 -c "import os; [open(f's{n}.bin','wb').write(os.urandom(n)) for n in (100,1000,3836)]"
py -3 -m m17link.data_only --port COM4 --own CALLA --can 0 send CALLB --file s100.bin
```
When the sender prints "Confirm Host TX on the radio within 15 seconds", confirm on radio A's keypad; it
ends with "Submitted N bytes. Delivery unconfirmed." Repeat with s1000.bin and s3836.bin (restart the receiver each time, new
output name). Compare: `(Get-FileHash s3836.bin).Hash -eq (Get-FileHash received.bin).Hash`. Pass: True for all
three. Expected with today's SDK: 100/1000 pass, 3836 may fail (K-1) — record which. Repeat after CR-001 lands.

### H-4 Channel CAN (2 radios, TX)
As H-3 with 100 B, but the receiver started with `--can 5` while the channel CAN is 0. Pass (as the code suggests):
nothing received with `--can 5`, received with `--can 0` → confirms the radio uses the channel CAN (Q-2).

### H-5 Busy channel (2 radios + a third voice transmitter, TX)
Key voice on the third radio, and during it send 100 B from radio A. Record whether A keys up over the voice (Q-1).
Pass criterion is only that nothing crashes; the behaviour itself is the result.

### H-6 Cancel (1 radio, TX into a dummy load)
In Studio DATA ONLY, send a 3836 B file, arm, press Cancel after ~1 s. Pass: the radio unkeys within 1 s, state
CANCELLED, GET_STATUS counters show no protocol violation. Fail: the radio keeps transmitting to the end (stop and
report).
