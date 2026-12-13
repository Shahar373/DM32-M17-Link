# Extended messages: memory cost and limits (Session 2, cycle 2)

Status: **experimental, not in daily.** Profile `m17link-msg-long` (overlay 0104, `CONFIG_M17LINK_MSG_LONG=y`):
`M17L_MSGR_TEXT` 80 → 160, `M17L_MSGR_QUICK_LEN` 24 → 48, `M17L_MSGR_QUICK` 8 → 12. All numbers below are from
builds and host tests in this repository (SIMULATION/BUILD). Nothing here ran on a radio.

## 1. What a longer text means end to end

Raising a local buffer alone would have broken two things that the code below now handles:

| Path | Limit before | What happened to a 160-byte text | Now |
|---|---|---|---|
| Messenger store (`m17l_msg_t.text`) | 80 (= VD limit) | refused at send; cut silently on receive | `M17L_MSGR_TEXT`, 80 by default, 160 in msg-long |
| VD message (receipts, voice+data, status) | 80 (wire format, `M17L_VD_TEXT_MAX`) | n/a | unchanged. A text over 80 goes as **standard M17 SMS without a receipt** (`M17L_MSG_F_LONG`); by voice it is **refused**; a status text over 80 is refused. Nothing is cut silently |
| `transmit()` SMS buffer | `M17L_VD_MSG_MAX + 1` = 113 | **would overflow** with 160 | `max(112, TEXT) + 1` |
| Apps receive ring (`M17L_APPS_PKT_MAX`) | 128 | an SMS over 128 bytes was **dropped** (counted only) | `max(128, TEXT + 1)`; an SMS longer than the ring is now **kept cut and flagged** (`M17L_MSG_F_CUT`, `rx_cut`), in every profile |
| Receive cut in `m17l_msgr_rx_sms` | silent | | on a UTF-8 character boundary, flagged `M17L_MSG_F_CUT` |
| Radio core message slot (`RADIO_M17_MSG_TX_TEXT_MAX`) | 821 | fits | unchanged |
| M17 packet (`M17_PACKET_MAX_BYTES`) | 825 | fits: 1 type + 160 + NUL + 2 CRC = 164 B = 7 frames | unchanged |
| Save image (`m17l_msgr_save`) | u8 lengths, v1 assumes 8 × 24 quick | an image of the fullest 160-byte store is 4,163 B > the 4,096 B buffer: **save would fail** | `M17L_MSGR_IMG_MAX` sizes the buffer; image v2 (limits + quick ids) only when the sizes or ids are not the defaults, so **default images stay byte-identical v1**; v1 loads into any build; a longer stored text loads cut and flagged instead of failing the whole image |
| Host KISS path (Studio) | own packets, up to 821 | not affected | unchanged |
| RadioFoundry's own SMS display (`RADIO_M17_MSG_DISPLAY_MAX`) | 143 | its own Messages screen cuts at 143 | not ours; noted for Session 3 |
| UI compose (`m17link_ui.c`, Session 3) | `M17L_MSGR_TEXT` | buffers follow the macro; the toast still says "80 bytes"; the editor's `UI_MSG_TEXT_MAX` decides what can be typed | **Session 3** (request S3-C2-1) |

Air time: an 80-byte SMS is 84 bytes with type, NUL and CRC (4 packet frames); 160 bytes is 164 (7 frames), about
120 ms more on air. Another M17Link radio with the default store keeps the first 80 bytes and shows the message as
cut. A standard M17 radio reads the whole SMS.

## 2. Measured cost (C-SKY build, `m17link-daily` vs `m17link-msg-long`, same tree)

| | daily | msg-long | Δ |
|---|---:|---:|---:|
| FLASH | 663,384 | 663,544 | +160 |
| Static RAM | 182,136 (86.13%) | 184,272 (87.15%) | **+2,136** |
| `app` (messenger, link tester, rings) | 5,508 | 7,564 | +2,056 |
| `c_text` (UI compose text, Session 3's file) | 81 | 161 | +80 |
| UI task stack, deepest path (2,064 B stack) | 1,440 (free 428) | 1,468 (free 400) | +28 |
| audio / radio / host / dmr free | 1,620 / 680 / 948 / 708 | same | 0 |

Where the +2,056 B of `app` goes (target sizes; `m17l_msg_t` is 112 B → 192 B):

| Copy | Count | Default | Long | Δ |
|---|---:|---:|---:|---:|
| Inbox entries | 12 | 1,344 | 2,304 | +960 |
| Sent entries (outbox and history are one list) | 8 | 896 | 1,536 | +640 |
| Quick replies (text + id) | 8 → 12 | 208 | 600 | +392 |
| Packet receive ring | 2 | ~304 | ~368 | +64 |

Temporary copies on the **UI task stack** (not static; the static analysis above already includes the deepest of
them): `rx_vd` text +80, `rx_sms` cut buffer +80, `transmit` SMS buffer +48, `deliver_pkt` +33, the image parser's
scratch entry +80 and quick buffer +24, and in Session 3's UI `text_kept` `u[2·TEXT+2]` +160, `rd_body` `disp` +80.
They are on different call paths; the analysis reports the worst one (+28 B).

Persistence buffers (`m17l_apps.c`, two of `IMG_MAX`) are compiled out on the radio (`M17L_APPS_NO_PERSIST=1`: no
flash region is approved). On hosts they grow from 4,096 to 4,163 B each.

Host build (x86-64) for comparison: `m17l_msgr_t` 3,384 → 5,376 B (printed by `test_m17l_apps[_long]`).

## 3. Alternatives considered

| Layout | Static RAM for 20 messages | Pros | Cons |
|---|---:|---|---|
| **Fixed 161-byte slots (implemented)** | 3,840 | O(1), no fragmentation, simple save image, tested | pays 160 B for "QSL" |
| Shared text pool (fixed headers + one byte pool, e.g. 20 × 32 + 2,048) | ~2,700 | short texts cost little | compaction on delete, the number of messages kept depends on their length, eviction rules change |
| Variable-length ring (newest first, evict oldest) | ~2,500 | natural for an inbox | deleting from the middle needs tombstones and compaction; harder save/load |
| Compact metadata (48-bit peer, token only for sent) | −160 | small win, any layout | changes `m17l_msg_t`, which Session 3's UI reads |
| Full text for the newest N, previews for older | smaller | | loses text: rejected |

Recommendation: keep fixed slots for the hardware trial (the cost is measured, bounded and has no runtime risk). If
RAM becomes the limit after hardware measurements, the pool is the next step, behind the same API.

## 4. Remaining RAM

Daily after cycle 2: 182,136 of 211,456 B static (29,320 B left, of which the FreeRTOS heap `ucHeap` is already
33,152 B inside the static total). msg-long: 27,184 B left. With Session 3's overlays combined, see
`docs/coordination/SESSION2_INTEGRATION_REPORT.md` (section 10). The runtime heap low-water mark and the real stack
peaks are hardware measurements (`health.heap_min_free`, `health.stack_free.*`): not available yet.

## 5. Tests (host, `ctest`: `m17l_apps_unit` and `m17l_apps_long_unit`, the same file in both configurations)

80 bytes (VD with receipt), 81 bytes (refused by default; SMS without receipt in long, the whole text on air, voice
and status refused, manual resend), the limit and one byte over in Hebrew, mixed Hebrew/Latin/digits, empty, truncated
and overlong UTF-8, receive of 160 bytes (whole or cut and flagged), an odd length over the limit (never splits a
letter), invalid UTF-8 inside (valid start kept, flagged), 300 receive/delete cycles (bounded, unique ids, exact unread
count), send saturation with the radio refusing, the fullest save image (2,160 B default, 4,163 B long), v1 images
into either build, v2 images from a larger store (cut and flagged), broken v2 images (repeated id, id over 99, id
without text, unknown version) changing nothing, custom quick ids forcing v2, and through the apps layer: 160 bytes
end to end, a 300-byte SMS from another radio kept cut, a too-long VD packet still dropped, persistence of cut
messages.

## 6. Before it can be enabled in daily

1. Session 3: the compose screen's limit and toast (`M17L_MSGR_TEXT`, not "80"), a "cut" mark for `M17L_MSG_F_CUT`,
   "no receipt" for `M17L_MSG_F_LONG`.
2. Hardware: heap and stack low-water marks with the long store during a messaging session.
3. ChatGPT decision: whether long texts without a receipt are acceptable, or whether a multi-part VD format is wanted
   (a protocol change: not started).
