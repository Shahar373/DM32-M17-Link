# DM32 direct-path capability roadmap (code-backed, Round 10)

Each row separates **protocol blockers** (nothing the Gateway can do), **Gateway work** (ours) and **physical verification** (a person with the
radio, never done by an agent). Status is what the code does today.

| Feature | Today (code) | Protocol blocker | Gateway work | Physical verification |
|---|---|---|---|---|
| Connection monitoring | **Done** (`state.link`, GET_DEVICE age, line discipline, reconnect, host restart; SIMULATION + browser) | none for bit 13 firmware; older firmware shows `limited` | none | cable pull/replug on a real DM32 (HARDWARE: not verified) |
| Channel activity | **Done**: STATUS_EXT valid bit 0x20 (F1) feeds the TX gate (G1); unknown keeps TX blocked | none | none | confirm busy/clear against a real carrier |
| RSSI / quality (RX_META) | **Read-only capture done** (`HostMessenger._on_event`, `rx_meta` in the view). It exists only while the gateway role is declared, i.e. only with reliable ownership | the radio sends RX_META only to a declared gateway role (bit 10); the field is not tied to a message (wrapping u8 `ref`) | attach to a message only when the radio gives a stable id; until then "last measured reception" | check dBm scale against a signal generator |
| GPS / position forwarding | **Not implemented.** The management row says why | firmware profile does not forward location VD packets to the host (F2); `RX_META.location_vd` only flags that one was heard | consume location VD from `RxPacket` into the existing position store (`location` module) once the firmware forwards it; the SDK `location` helpers parse it | field position from a real handheld |
| Digital voice RX | **Not implemented** over DM32 (the adapter carries text); voice works through the SDR path | KISS stream port exists (`RX_STREAM`, bit 0) but the DM32 firmware profile does not announce voice caps (5/6) | receiver chain: stream frames → `core/voice.py` (loss validation G-6 is ready and applies) | audible check (never by an agent) |
| Digital voice TX | **Not implemented** | needs `TX_STREAM` and the vocoder cap on the DM32; stream TX needs the PTT path, which the line discipline forbids to automate (LAB-1…5) | scheduler already treats voice as priority 4 below receipts; needs an adapter `transmit(kind="voice")` | RF: operator only |

Order proposed: (1) enable reliable text on one handheld and observe ownership on the hardware (software ready); (2) RX_META association once the
firmware stabilises the reference; (3) GPS forwarding (firmware change F2 first); (4) voice RX; (5) voice TX last, it touches PTT.
