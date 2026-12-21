<!-- SPDX-License-Identifier: MIT -->
# RC2.1 reception data per message

## Rule

A message shows only what was measured for that message. The radio never copies "the last received level" into a
message received earlier or later.

## How

1. When the RF path queues a packet (`m17l_apps_rx_packet`), it samples the RSSI into the queue slot
   (`m17l_apps_pkt_t.rssi`, in what was padding, so the slot size is unchanged).
2. When the app task processes the slot, it creates the inbox entry and tags **only that entry** with
   `M17L_RXM_RF | [M17L_RXM_RSSI | level] | [M17L_RXM_SMS]`. It checks that the new entry's local id is the one it
   just created. A duplicate creates no entry, so nothing is tagged and the earlier entry keeps its own data.
3. The tag is stored in `m17l_msg_t.tok`, which is RAM only and never saved. After a restart, a message loaded from
   storage shows "Reception: not recorded".
4. For a delivered sent message, `tok` holds the receipt time in ms + 1. Attempts on air come from `tries`.

| Case | Details screen |
|---|---|
| Packet with a level | Reception: M17 packet, CRC valid. Signal at reception: −71 dBm |
| Packet, no level available | Signal at reception: UNKNOWN |
| SMS packet | Reception: M17 SMS packet, CRC valid |
| Message inside a voice transmission | in a voice transmission, not measured per message |
| Loaded after restart | Reception: not recorded |
| Every packet | SNR, BER: not measured for packets |

Source identity, delivery status and duplicate suppression are unchanged.

## Tests

- HOST, `tests/unit/test_m17l_apps_rc21.c`: two messages keep −71 and −95 dBm after the level changes; a missing
  level gives RF without a level; a duplicate adds nothing and changes nothing; SMS tagging; save/load clears the
  tag; receipt time 2,400 ms; a receipt creates no inbox entry.
- SIMULATION, `run-m17l-rc21`: `meta_missing`, `meta_restart`, `ack`, `ack_info`.
