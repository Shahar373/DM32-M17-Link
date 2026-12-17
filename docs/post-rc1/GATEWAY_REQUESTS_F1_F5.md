<!-- SPDX-License-Identifier: MIT -->
# Firmware answers to the gateway's requests F1–F5 (post-RC1)

The vehicle gateway session (branch `feature/gateway`) asked for five firmware changes in
`gateway/docs/integration/FIRMWARE_HANDOFF.md` and `DM32_GATEWAY_CONTRACT.md` §4. This page records what the firmware
session did. The protocol is in [KISS_INTERFACE.md §2.4](../protocol/KISS_INTERFACE.md).

**Labels.** HOST and SIMULATION verified. Nothing here ran on a DM32: **HARDWARE_UNVERIFIED**. RC1 (`1579c0e`) and
the `m17link-preview` profile are unchanged. `gateway/` is not changed.

## Status

| # | Request | Result | Where |
|---|---|---|---|
| F1 | `channel_busy`, `rx_active` in status ext byte 1, valid 0x20 | **Implemented** behind `CONFIG_M17LINK_GW_META`. Busy: squelch open or M17 call; RX active: M17 call. Sampled every 20 ms | `m17link_rf.c` `station()`, `radio_status()` |
| F2 | Location VD to the host | **Already in place** (no change): every CRC-valid, unencrypted packet with the channel's CAN goes to port 1, RAW packets also to port 0. Location VD is a RAW packet. Now proven by tests, and flagged in RX_META | `m17_air.c` → `m17link_tap_packet()`; tests below |
| F3 | Capability bit 10, RX_META | **Implemented**, with two deviations (below) | `m17_tnc.c`, `m17link_port.c`, `host/kiss` |
| F4 | Session stays open while polling; streams on port 2 | **Confirmed in writing** in KISS_INTERFACE.md §2.4 (from the code: `M17L_SESSION_MS` 30 s, any valid KISS frame renews it), **with a caution**: polling during a received stream sends in both directions at once on the shared PTT line, a latch risk (see `docs/post-rc1/VOICE_OVER_CABLE.md` §5–6 in PR #26, proposal R2) | `m17link_port.c` |
| F5 | Host-role byte | **Implemented in the protocol** (GET_INFO argument, echoed). The radio's "GW" indicator is **not** implemented: the role is exposed as `m17l_port_host_role()` for a later UI change | `m17_tnc.c`, `m17link_port.c` |

## Deviations from the contract (for the gateway session)

| Contract §4.3 | Firmware | Why |
|---|---|---|
| RX_META sent after each forwarded reception | Sent only after the host declared `ROLE_GATEWAY` in GET_INFO | Backward compatibility: Studio, the Phase 10 adapter and older SDK clients would otherwise receive unsolicited control frames. The gateway sends `GET_INFO` with argument `0x01` once per session |
| `ref` = `packet_id` / `stream_id` "as status ext v3" | `ref` counts received packets, and received streams, per port. Separate from the TX ids | Those ids number host **transmissions**. A reception has no TX id |
| `quality` e.g. 100 − Viterbi errors | Packets and stream start: unknown (0xFF). Stream end: from the mean corrections per frame over the stream | The packet path does not pass per-frame corrections to the tap. A stream's quality is only known at its end |

**Gateway contact point** (owned by the gateway session, not changed here):
`gateway/vgw/m17link_vgw/radio/dm32/__init__.py` `capabilities()`. With bit 10 it may report `channel_busy` and `rssi`
as available. Positions are available on every image with an open session (F2).

## SDK (`host/sdk/python`, this session)

- `kiss.CAP_GATEWAY_META`, `OP_RX_META`, `ROLE_*`, `META_*`, `RxMeta`, `parse_rx_meta()`.
- `TncInfo.gw_ext_version`, `TncInfo.host_role`.
- `KissClient.get_info(role=…)`.
- `KissClient` queues an `RxMeta` event instead of a raw frame.
- Not done: the Phase 10 `peer_sim` and `tnc_sim` do not generate RX_META yet. The gateway's own simulation needs
  that next. It is an SDK task, not a firmware task.

## Cost (BUILD, `m17link-preview-next`, measured)

| Configuration | Flash (B) | RAM (B) | Static stack |
|---|---|---|---|
| `m17link-preview` (RC1 configuration) | 697,356 | 175,888 | UI 640 free |
| `m17link-preview-next` without GW_META (KI-14 only) | 697,420 | 175,888 | unchanged |
| `m17link-preview-next` with GW_META | 698,288 | 175,920 | unchanged in every task |
| **GW_META alone** | **+868** | **+32** | **0** |

`m17link-preview` builds byte-identical code with the new sources (the switch is off). The contract estimated
< 1.5 KB flash and about 4 B RAM. RAM is 32 B: the port's stream-quality accumulators, the RX_META staging bytes and
the binding's samples.

## Tests

| Test | What | Label |
|---|---|---|
| `tests/unit/test_m17link_port.c` (`test_gateway_meta`, 27 checks) | capability only with the binding's support; no RX_META without the role; role echo; location VD on ports 1 and 0 then RX_META with `location_vd`; SMS; stream start and end with quality; channel bits in GET_STATUS; role cleared when the session ends | HOST |
| Same file and `test_tnc.c` built with `M17L_GW_META=0` | the old behavior and check counts unchanged | HOST |
| `tests/sdk/test_gateway_meta.py` (9) | the SDK parses the bytes the C TNC produces (compiled in the test); `RxMeta` round trip; old GET_INFO without the bytes; client event | HOST, SIMULATION |
| `tests/preview` | `m17link-preview-next` = Preview + exactly the post-RC1 switches; RC1 Preview has neither | HOST |
| RF host suite, `run-ui`, `run-m17l-rc1`, `run-m17l-next`, stack gate, preflight | regressions | HOST, SIMULATION, BUILD |

## Hardware checks needed (operator; dummy load; nothing automatic)

1. GET_INFO with role 1: capability bit 10, `gw_ext_version` 1, role 1.
2. A second radio transmits M17: `channel_busy` and `rx_active` go to 1 within 200 ms (host polling 0.25 s), and back
   to 0 after it stops. An FM carrier on the channel: `channel_busy` 1, `rx_active` 0.
3. A packet from the second radio: port 1 frame, then RX_META kind 1 with an RSSI within ±3 dB of the radio's own
   display.
4. A location VD from the second radio (Location sharing on there): RX_META `location_vd` = 1. The gateway's map
   shows the position.
5. A voice transmission: RX_META kinds 2 and 3, quality plausible (strong signal near 100).
6. Close the host program and wait 30 s: the radio forgets the role; reopening without the role gives no RX_META.
