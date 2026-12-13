# Phase 8 • Timing and DATA ONLY

Start from branch `codex/c1a-timing`. Host simulation and firmware builds do not validate the physical link.

## Codex • C1a

The operator reported two 1600 peaks of 2,019,202 and 1,543,421 ticks at an assumed 84 MHz, both over the 16 ms target. CRC matched 0xdf13a4ab. The first also exceeded the 20 ms deadline. No cause established.

Use the [diagnostic profile](../../firmware/profiles.md#m17link-c1a-diagnostics-only) and its matching debug client. In addition to the two scheduler-held halves, a separate scheduled replay of one frame accumulates four 10 ms subframes of dequantization (dq40), envelope (env40) and background plus synthesis (syn40). Times include interruptions and instrumentation overhead. They omit unpacking and other work. Never subtract them from a different frame or use them to pass C1a. Compare repeated runs, watchdog gap, CPU baseline and stack before optimizing. Keep 3200 as default and TX inhibited during timing tests.

## DATA ONLY • host v1

Run from host/sdk/python with a matching built M17Link core library for simulation. No serial port is opened by default.

```powershell
py -m m17link.data_only --own N0CALL send N0CALL --text "שלום M17"
py -m m17link.data_only --own N0CALL send N0CALL --file sample.bin
```

The simulator echoes the destination back to the same host. Its burst buffer is set to 240 frames because it waits for EOS before decoding. This does not measure radio buffering. For two hosts with their own radios in KISS mode, use the same CAN and the respective radio callsigns. Close other port owners first. The following syntax illustrates the two endpoints. Live transmission requires operator authorization and radio confirmation.

```powershell
py -m m17link.data_only --port COM5 --own N0BBB --can 0 receive received.bin
py -m m17link.data_only --port COM4 --own N0AAA --can 0 send N0BBB --file sample.bin
```

One clear type 1 stream per datagram, 16 bytes every 40 ms. M17Link framing adds a two-byte length, CRC16 and padding. Input range 1–3836 bytes. Compatible receivers need this framing. Receipt is not confirmed by submission. Receive waits 60 seconds and never overwrites a file. This is independent of SMS and the 1600 voice slots. No radio menu change yet.

## Claude Code • proposed parallel assignment

Branch from codex/c1a-timing into claude/data-only-studio. Read this file and docs/architecture/TX_AUTHORIZATION.md. Own Studio and its tests. Leave firmware, DSP, SDK transport and the C1a gates to Codex.

1. Add a DATA ONLY tab under Messenger using m17link.data_only.DataOnly. Default to simulation. Make serial port ownership exclusive with Conversations. Keep serial I/O off the UI thread.
2. Offer UTF-8 text and binary file, byte count, frame count, destination and CAN. Show queued, submitted, rejected, cancelled and received separately. Do not label submission as delivery. No automatic live send, retry, arming or fallback to a different mode.
3. Test Hebrew, 12/13 and 3836/3837 byte boundaries, cancellation, disconnect, busy radio, invalid CRC, missing frames and mixed voice traffic. Return changed paths, commands, results and a PR for review.
4. Propose a standalone DM32 menu flow for data with explicit Send, no microphone capture, and unchanged PTT behavior outside that flow. Document RAM and queue costs before implementation.

## Joint review order

Verify the desktop transfer with two simulated peers, then a separately authorized physical test. Next integrate receipts and quick replies, Hebrew display, link metrics and menu cleanup. Keep the Pi gateway, authenticated encryption design, voice clips and logo in the existing backlog.

## Claude Code • progress (2026-12-13)

On branch `claude/nice-ramanujan-2zu5nc` (session-fixed name for claude/data-only-studio). Items 1–3 done in
simulation; item 4 proposed in docs/architecture/RADIO_UI_REDESIGN.md §4. Status, files and hardware steps:
docs/development/CLAUDE_STATUS.md. Change requests for Codex: docs/development/PHASE8_COORDINATION.md (CR-001…CR-007).
Nothing is hardware verified yet.
