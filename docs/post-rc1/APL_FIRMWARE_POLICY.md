<!-- SPDX-License-Identifier: MIT -->
# DATA ONLY receiver in the firmware (APL): policy, validation and measurement

Status: **HOST, SIMULATION and BUILD (C-SKY, linked) verified. Not verified on a radio, nothing transmitted.** Experimental, behind
`CONFIG_M17LINK_DATAONLY` (default off, in no shipped profile; the build profile is `m17link-preview-reliable-dataonly`, overlay 1670).
It answers integration requests IR-S4-2 and IR-S4-3 of [PR #39](../data-only-voice/HANDOFF.md) and the five steps of its handoff.

## 1. What is integrated

| Handoff step | State |
|---|---|
| 1. Module behind a switch | `firmware/apps/m17l_aplmin.[ch]` (a copy of `datavoice/c`, three changes below), `CONFIG_M17LINK_DATAONLY`, requires `CONFIG_M17LINK_RELIABLE` |
| 2. Call it from the packet path, one TX path | `m17l_apps.c`: an APL packet (RAW, first byte `0x11`..`0x14`) is reassembled; the acknowledgement goes through the same `send_packet` slot, TX gate and channel check as a message, and waits while `m17l_msgr_reliable_busy()` or the radio is not free. One acknowledgement waits at most (the sender's QUERY asks again) |
| 3. Slot size against RAM and stack | `APLM_MAX_MSG` stays 1,024 B; measured in section 4; stack unchanged in every task |
| 4. UI transfer screen | **Not done** (a simulator screen first; the receiver delivers into `m17l_apps_dataonly_t`, nothing reads it yet) |
| 5. RF checks | Operator only (`HARDWARE_CHECKLIST_HE.md`); nothing here transmits |

Not added: any stored voice, inbox, history or recording; any persistent storage; any change to APL v1, VD v1 or the air.

Found while integrating: `m17l_apps_rx_packet()` kept only SMS and VD packets, so APL fragments never reached the apps layer; it now also
accepts APL under the switch. The radio's packet ring holds **128 B per packet**: an APL sender must use `frag_payload <= 100` (first
fragment: 18 + name + chunk <= 128). A 1,024 B message is then 11 fragments (limit 64).

## 2. The proposed policy checked against the protocol

| Proposal | Result |
|---|---|
| 16 dedup entries | Accepted. The module had 8; now `APLM_DEDUP` = 16. The 17th delivered message evicts the oldest (tested). APP_LAYER.md remembers 256 on the host: a handheld cannot, and a repeat of an evicted message would be delivered again |
| 120 s dedup retention | **Accepted for the experimental receiver only, with a condition.** APP_LAYER.md keeps a delivered message until the ring overwrites it and a partial for 600 s, so a sender that resumes later (QUERY after minutes) gets UNKNOWN, or a late repeat is delivered twice. The Python sender's own window is `ack_timeout` 3 s x `max_retries` 4, well inside 120 s; a sender that resumes after more than 120 s is outside the policy. `APLM_SEEN_RETAIN_MS` = 0 restores the specified behavior. A stalled partial is dropped after 120 s (`M17L_DATAONLY_PARTIAL_TTL_MS`) |
| 90 s message TTL | The VD sender's value (`M17L_REL_EXPIRE_MS`, [RELIABLE_MESSAGING.md](../protocol/RELIABLE_MESSAGING.md)). There is no APL sender in the firmware yet; when one is added it uses 90 s as its give-up time. Retention (120 s) stays longer than TTL plus the last retry window |
| 3 total transmission attempts | The VD sender's value. The Python APL sender makes 5 (first plus 4 retries) and QUERYs; both interoperate because the receiver only confirms. A future firmware APL sender: 3 attempts per round |
| Key = sender + id + CRC | APL: the message id is 16 bits and **only fragment 0 carries the CRC-32**, so the key is (source, id), refined by the CRC at fragment 0: the same id with another CRC is delivered as a new message (a sender that restarted), counted in `id_reused`. A later fragment, a QUERY and a repeated ACK request can only match (source, id). The source is the 48-bit address XOR-folded to 32 bits (a collision between two stations is 2^-32). VD: already (source, id, CRC-16), 16 entries |
| VD retention 120 s | **Not recommended.** VD keeps 10 min (`M17L_VD_DEDUP_MS`); the worst repeat arrives within about 100 s, so 120 s would work, but it saves no RAM and removes margin. Left unchanged |
| APL separate from VD | Yes: separate state (`m17l_apps_dataonly_t`), separate dedup, separate counters; APL acknowledgements never use the VD acknowledgement queue, and a VD packet is never offered to the APL receiver (tested). The single retry owner per message holds: VD text is the messenger's, an APL transfer is the APL sender's |

The three changes to the module (all in `firmware/apps`; the Session 4 copy under `datavoice/` is untouched): 16 entries; `at_ms` per
entry and `APLM_SEEN_RETAIN_MS`; the CRC comparison at fragment 0. A new `id_reused` counter is at the end of the statistics.

## 3. The two RAM figures (1,304 B and about 2,300 B), reconciled

Both are right; they count different things, at the same parameters (`-mcpu=ck803s -Os`, `APLM_MAX_MSG` 1,024, 8 dedup entries, as in the handoff):

| Part | Bytes | In which figure |
|---|---|---|
| `aplm_rx_t` (reassembly slot 1,024 + bitmap + 8 dedup entries + counters) | 1,236 | both |
| `aplm_tx_t` | 40 | both |
| `aplm_stats_t` | 28 | both |
| **Subtotal (the 1,304 B)** | **1,304** | measured first, from the types alone |
| `aplm_do_rx_t` (the DATA ONLY datagram assembler of the stream path, `APLM_DO_BUF` 1,040 + header) | 1,056 | the "2.3 KB" figure (1,304 + 1,056 = 2,360) |

The firmware integration uses the packet path only: the stream-datagram assembler (`aplm_do_rx_t`) is **not linked** and costs nothing
until a stream path exists (then +1,056 B at this slot size). With the experimental policy the receiver is larger (16 entries with a
timestamp: `aplm_rx_t` 1,432 B).

## 4. Measured, linked into a real C-SKY image (BUILD; GCC 14.2, project toolchain)

| Image | Flash B | RAM B |
|---|---|---|
| `m17link-preview-reliable` (without the switch) | 706,120 | 176,688 |
| `m17link-preview-reliable-dataonly` | 707,988 (**+1,868**) | 178,168 (**+1,480**) |

RAM +1,480 = `sizeof(m17l_apps_dataonly_t)`: receiver 1,432 + acknowledgement buffer, token and counters 48. Flash +1,868 = `aplm_rx_packet` 1,266, init, expire, CRC-32
and the glue. `aplm_tx_*` are not linked (no caller yet): they add about 1 KB (whole module 2,410 B at -Os) when a sender is added. Free stack is **identical in
every task** (ui 640, input 396, dmrrf 436, host 1,228, radio 716, audio 1,620, dmr 708, gps 988, start 676, irq 1,496), `stack_gate`
passes with the reliable floors. Heap: none (FreeRTOS `ucHeap` is 40 KB of static RAM, already inside the figures above; no task or
queue is added). Message slot sizes: `APLM_MAX_MSG` 256 -> about -770 B RAM, 2,048 -> about +1,020 B (override with
`-DAPLM_MAX_MSG=` in the profile).

## 5. Tests

| Test | Checks | Label |
|---|---|---|
| `test_m17l_aplmin` (no retention, as APP_LAYER.md) | 134 | HOST |
| `test_m17l_aplmin_retain` (120 s) | 139 | HOST |
| `test_m17l_apps_dataonly` (inside the apps layer next to reliable messaging: delivery, acknowledgement through the one slot, repeat, refused acknowledgement, busy slot, radio not free, stalled partial, VD not taken for APL) | 17 | SIMULATION |
| `tests/preview`, `tests/datavoice/test_firmware_contract.py` | pass | HOST |
