# Hand-off to the DM32 firmware session (from the vehicle gateway session)

**From:** the vehicle gateway session, branch `feature/gateway`.
**To:** the owner of `firmware/`, `docs/protocol/` and the DM32 hardware validation.
**Nature:** requests only. This session changed no firmware, no protocol document and no build file. Nothing is
urgent for RC1: the gateway works today with text-only DM32 support, and with the SDR backends for the rest.

Full reasoning, byte layouts and the memory estimate are in
[DM32_GATEWAY_CONTRACT.md](DM32_GATEWAY_CONTRACT.md). This page is the short list.

## Requests, in priority order

| # | Request | Size (estimate, not measured) | Contract § | Blocks in the gateway |
|---|---|---|---|---|
| F1 | Fill status ext byte 1 bits 2/3 (`channel_busy`, `rx_active`) and set valid bit 0x20 | a few dozen bytes of flash, 0 RAM | 4.2 | listen-before-talk on the DM32 backend (today: fixed 1 s gap) |
| F2 | Forward received M17Link location VD packets to the host on port 1 (they are packets with a valid CRC) | small: a routing decision | 4.4 | positions from DM32-received stations on the live map |
| F3 | Capability bit 10 GATEWAY_META + unsolicited RX_META frame (RSSI, quality, CAN, flags) after each forwarded packet / stream start / stream end | < 1.5 KB flash, ≈ 4 B RAM (uses the existing output buffer) | 4.1, 4.3 | signal column, station quality, diagnostics |
| F4 | Confirm in writing: the host session (30 s) stays open while the host polls GET_STATUS every 0.25 s, and received streams are forwarded on port 2 during it | documentation only | 4.5 | voice RX through the DM32 |
| F5 | Optional: a host-role byte so the radio can show "GW" while a gateway is attached | tiny | 2.3 | nothing (cosmetic) |
| F6 | Announce session retention (PR #26 proposal R2) when it exists: a capability bit or a GET_INFO field saying "the host session stays open while a stream is forwarded, and the 30 s count restarts at the stream's end". Until then the gateway assumes it is absent. | tiny | [DM32_LINE_DISCIPLINE.md](DM32_LINE_DISCIPLINE.md) | gap-free forwarded calls longer than 30 s (voice RX through the DM32, not yet implemented) |
| F7 | Optional immediate acknowledgement (request only, nothing changed in `firmware/`): a radio with "Send receipts" on answers an addressed VD message with ACKREQ by transmitting the type 6 ack as a short packet right away (listen before talk, the radio's usual TX checks), instead of queueing it for its next 1600 voice transmission; a setting, default as today; a capability bit; a repeated (source, id) gets result 1 "duplicate" immediately. | small to moderate (firmware owner's estimate) | [RELIABLE_MESSAGING_PROPOSAL](RELIABLE_MESSAGING_PROPOSAL.md) | addressed acknowledgements and bounded retries on the air path |

**Update after PR #26 (data line = PTT line).** F4 is withdrawn in its original form. The gateway no longer polls
every 0.25 s and does not assume that polling during a received call is safe. It never writes while the radio is
sending to it; see [DM32_LINE_DISCIPLINE.md](DM32_LINE_DISCIPLINE.md). What it still asks for is hardware check H3
(latch test), run by the operator with a dummy load.

**Update after PR #25 merged into `develop` (F1–F5 in the `m17link-preview-next` profile, capability
GATEWAY_META).**

- F1: used. The gateway reads `channel_busy` and `rx_active` from the status extension. Without the valid bit 0x20
  (an RC1 radio), the channel is unknown and the gateway does not transmit (G1).
- F3 and F5: not used yet. The gateway does not declare `ROLE_GATEWAY` in GET_INFO, so the radio sends no RX_META.
  Reading RX_META would add unsolicited frames from the radio, and so more moments when the host must stay quiet
  on the shared PTT line. It is postponed until the H1–H6 line checks pass on hardware.
- After the merge: Phase 10 `tests/gateway` 105 passed, `tests/sdk/test_gateway_meta.py` 9 passed, and the
  gateway's DM32 and backend tests 60 passed (HOST/SIMULATION).

## Not requested (deliberately)

- **No longer TX caps.**
  - The plan is for the gateway to segment a 30 s voice message into transmissions of at most 10 s, each confirmed
    SENT before the next.
  - This is **planned, not implemented**: the DM32 backend sends text only today.
  - TOT 180 s, the 2.5 s packet cap, `max_tx` 10 s and the 10.5 s stream cap stay as they are.
- **No frequency, power or mode control over KISS.** §3 rule 6 stays.
- **No PCM audio over the serial link.** Only Codec 2 frames, as today.
- **No change to arming.**
  - The operator still confirms host TX on the radio.
  - The 30 s and 10 min lapses stay.
  - The gateway has its own admin-armed gate in addition.

## Validation the gateway would like included in the next DM32 hardware session

The DM32 host TNC has never been run against a real radio (HW-D1). These are the gateway-relevant checks, under
the usual hardware rules: the operator, a dummy load, nothing automatic.

1. Opening and closing the serial port through the CH340 cable never keys the PTT.
2. GET_INFO and GET_STATUS v3 decode with `m17link.kiss`. Record the answers as test fixtures, without
   callsigns if you prefer.
3. TX_ARM_REQUEST shows "Host TX?". Check that accept, decline and timeout are each reported correctly.
4. One SMS from the host is received by a second radio.
5. One SMS from a second radio arrives at the host with the right SRC.

## Owned by the firmware session, not touched here

- The DM32 Hebrew notification asterisk bug.
- The stale status lines listed in the contract, §6.
- Every memory and stack decision (`dmrrf` headroom: 76 B integration, 116 B lean).

## Contact point in the gateway code

- `gateway/vgw/m17link_vgw/radio/dm32/__init__.py`
  - Change `capabilities()` when F1–F3 land.
  - The rest of the gateway reads only `Capabilities`, so no other module changes.
- The simulated peer used by the gateway tests is the Phase 10 `SimWorld` / `m17link.peer_sim.PeerTransport`.
  New fields should be added there first, by whoever owns `host/sdk/python`.

## Status note (reliable messaging, gateway side)
The gateway now has the application-side delivery model (`core/delivery.py`, `messaging.reliable`, off by default). It
sends no ACKREQ packet and reads no receipt. The packet contract (ACKREQ + DST VD text, type 6 `acked_id:u16 result:u8`)
and the immediate-ack request F7/F7a/F7b are to be settled with the firmware session; the gateway adopts whatever that
session specifies in `docs/protocol/M17LINK_VD.md` and does not define a protocol of its own.
