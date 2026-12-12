# On-radio applications (Phase 6)

The primary firmware, `m17link-daily` (RX+TX, native Codec 2 1600, no DMR Tier III trunking), carries four
applications that need no PC: **Messages**, **Link test** and **Radio health**; the `m17link-experimental` build adds
the receive-only **Band scope**. They are reached from *Tools > M17 host link* (the 0 key), above the host-link rows,
so every other Tools entry keeps its number.

**Status: host-verified only.** Unit tests (`tests/unit/test_m17l_apps.c`, 200,728 checks under ASan/UBSan), 27
scripted flows in RadioFoundry's uiSim (`run-ui`), cross builds for the DM32's C-SKY CPU with stack analysis.
**Nothing here has run on a radio**; no timing, RF or battery figure below is a hardware measurement.

| | Document |
|---|---|
| Wire format | [M17LINK_VD.md](../protocol/M17LINK_VD.md) |
| Messages | [MESSENGER.md](MESSENGER.md) |
| Link test | [LINK_TESTER.md](LINK_TESTER.md) |
| Band scope | [BAND_SCOPE.md](BAND_SCOPE.md) |
| Radio health | [HEALTH_MONITOR.md](HEALTH_MONITOR.md) |
| Voice+data source and sink | [STANDALONE_VOICE_DATA.md](STANDALONE_VOICE_DATA.md) |

## 1. Structure

```
firmware/apps/                 portable C, no RadioFoundry types (also built for the host tests)
  m17l_vd       VD codec, slot TX queue (SPSC), RX reassembly, duplicate filter
  m17l_msgr     inbox 12, sent 8, quick messages 8, stations heard 6, settings, receipts, reports
  m17l_lt       link tester: sequence numbers, PRBS-9, PER/BER/RTT/goodput/continuity, responder limits
  m17l_scope    band scope state machine (experimental)
  m17l_store    A/B record store (simulated flash only)
  m17l_apps     the service: rings from the receiver task, poll from the UI task, ops to the radio
firmware/rf_tree/m17link_apps/m17l_rf_glue.c   binds the service to RadioFoundry (radio requests, view, codec hooks)
firmware/rf_tree/core/m17link/m17link_ui.c     the screens (RadioFoundry's list/draw framework, translatable text)
firmware/overlays/0006-m17link-apps.patch      hooks: build flags, codec RX data callback, packet tap, menu rows, uiSim
```

Threads: the M17 receiver task hands slots and packets to two bounded rings (16 slots = 640 ms, 2 packets of up to
128 bytes; full rings drop and count). The UI task polls the service every tick. The audio callback takes at most one
7-byte slot per 40 ms frame from the TX queue in O(1). Nothing blocks, nothing allocates.

## 2. Transmission rules (unchanged protections)

- Every packet goes through the radio core's own message request (`radio_req_m17_msg_send` /
  `radio_req_m17_packet_send`): band limits, runtime TX inhibit, timeout, busy lockout and the M17Link TX guard apply
  exactly as for a message typed in RadioFoundry's own Messages.
- Stream data travels only inside the operator's own 1600 voice transmissions; receipts and opt-in reports too.
  **The firmware never keys the transmitter to send stream data.**
- Messages are sent only when the operator chooses Send. Destinations are explicit (a station, or "Everyone").
- The link tester transmits only after a question that defaults to No and accepts only the radio's own keys (a host
  injecting keys through the debug link is refused); see [LINK_TESTER.md](LINK_TESTER.md) for its limits.
- The band scope never transmits, and stops when PTT is pressed.
- Normal local PTT on supported, authorized channels is untouched.

## 3. Resources (C-SKY cross build, pinned toolchain, `build_profiles.sh`)

| Image | FLASH (of 880 KB) | RAM (of 206.5 KB) | Least free stack: host / radio / UI / audio |
|---|---|---|---|
| `m17link-daily` before Phase 6 apps | 603,448 B (66.97 %) | 173,832 B (82.21 %) | 1016 / 680 / 428 / 1620 B |
| `m17link-daily` with Messages, Link test, Health | 655,884 B (72.79 %) | 181,088 B (85.64 %) | 880 / 680 / 412 / 1620 B |
| `m17link-experimental` (+ Band scope) | 658,860 B (73.12 %) | 181,576 B (85.87 %) | 880 / 680 / 412 / 1620 B |

So the applications cost about 52 KB of flash and 7.1 KB of RAM (the service state is 5.5 KB of that, the screens'
shared buffers about 1 KB). Stack figures are the static worst case from `make stack-check` (call graph plus `-fstack-usage`),
not measured on the radio; every task fits. The image still ends below the codec slot at 0x0E8000.

Measured after each step: the baseline row is Phase 5B's consolidated build; the first sizes with the apps
(658,484 / 182,168, experimental) dropped to the figures above after the screens' body buffers were merged.

## 4. What is not done

- On-radio validation of anything here (see the operator plan; first physical candidate is RX+TX under runtime TX
  inhibit, receive-only checks first).
- Persistent message storage on the radio (RAM only until a flash region is approved; [MESSENGER.md](MESSENGER.md)).
- Settle time and RSSI behaviour of the band scope on the HR_C7000 receiver ([BAND_SCOPE.md](BAND_SCOPE.md)).
- Frequency error in the link tester (the radio core reports none; shown as unavailable).
