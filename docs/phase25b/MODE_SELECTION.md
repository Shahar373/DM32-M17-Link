<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: M17 mode audit

Evidence: source review and **SIMULATION**. No air protocol was added or changed. Nothing was transmitted.

## Capability matrix (m17link-preview)

| Capability | In the image | Selected on the radio | How | Default | Status |
|---|---|---|---|---|---|
| Voice, Codec 2 3200 | yes | **M17 > 2 M17 mode** (new), Tools > M17 Apps & Link > M17 mode | toggles 3200 / 1600 | **3200** | as before |
| Voice + data, Codec 2 1600 | yes (`CONFIG_M17LINK_C2_1600`) | the same row | toggles; the toast says "experimental" | off | experimental, as before |
| Data only (stream) | receive: yes. Transmit: only from a host over the KISS link (`radio_req_m17_stream_send`, data type 1) | **no on-radio control** | host software | – | unchanged; no radio control added (it would be a new feature, out of scope) |
| Packet messaging (M17 SMS) | yes | Messages / Chats: write, then **Send** | each message is sent only from its Send row | – | as before |
| Receiving any of the above | yes | – | the home names the stream type while receiving | – | new display only |

## What changed

* The mode is visible: the M17 screen shows the current value on row 2 ("Voice 3200" or "Voice + data 1600"), and the
  home's codec chip shows 3200 or 1600.
* The mode is 3 key presses from the home (**OK 8 2**) instead of 6 (**OK 6 Up OK Up OK**).
* While receiving, the home's heard row says which kind of stream arrives (Voice, Voice + data, Data). The codec chip
  stays the radio's own transmit mode.

The M17 screen uses the same service as the existing row (`ui_svc_m17link_codec`) and the same toasts. With the TX
guard on, it ignores a key a host injected (`ui_svc_m17link_local`), so a host cannot change how the radio transmits.
A key pressed on the radio still works while a host is linked, as in the existing row.

## Tests

`mode_toggle` (3200 → 1600 → 3200), `mode_home` (1600 shown on the home after the change), `he_mode` (the same in
Hebrew), and `run-m17l-preview` in the RadioFoundry host suite.
