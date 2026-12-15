# Phase 19A: storage interface (for Phase 18A)

Phase 19A stores **nothing** in external flash and adds no storage driver. Session 1 owns host and physical storage
(Phase 18A). This is the contract Phase 19A leaves for it, in `firmware/apps/m17l_conv.h`.

## What would be persisted

| Record | Content | Image | Exists |
|---|---|---|---|
| `M17L_STORE_REC_MSGR` (1) | inbox, sent, quick replies, settings | `m17l_msgr_save` / `m17l_msgr_load` (Phase 11, versioned, CRC-32) | yes, unchanged |
| `M17L_STORE_REC_CONV` (2) | favorite messages (local ids), favorite chats (addresses), favorite quick replies (stable ids), the filter | `m17l_conv_state_save` / `_load`: magic "M17C", version 1, sizes, length, CRC-32; at most `M17L_CONV_IMG_MAX` = 133 B | new |

The image records its own sizes. A load into a build with other sizes is refused, so the state starts empty (HOST
test: every 1-bit flip and every truncation is rejected).

## The interface

```c
typedef struct {
    bool (*read)(void *ctx, uint8_t rec, uint8_t *buf, size_t cap, size_t *len);   /* whole record */
    bool (*write)(void *ctx, uint8_t rec, const uint8_t *buf, size_t len);         /* replaces the record */
    void *ctx;
} m17l_conv_store_t;
bool m17l_conv_state_store(const m17l_conv_state_t *st, const m17l_conv_store_t *ops);
bool m17l_conv_state_restore(m17l_conv_state_t *st, const m17l_conv_store_t *ops);
```

- **Records are written whole.** A failed or torn write must leave the previous record readable, or no record at
  all. `restore` then gives an empty state, which is safe: favorites are lost, and messages are not touched.
- **`m17l_conv_memstore_t`** is the only implementation in Phase 19A. It is RAM only and counts its writes for the
  tests.
- **When to write.** `m17l_conv_state_t.gen` moves on every change. A store can write when `gen` moved and the UI has
  been idle for a while, which avoids a write per key press. Phase 19A calls neither function on the radio, so
  nothing is written.
- **Ids stay valid across a restart:**
  - Message ids come from `m17l_msgr_t.next_local`, which the messenger image restores.
  - Addresses are absolute.
  - Quick reply ids are stable.
- **Pruning.** `m17l_conv_prune` drops marks whose message is gone. It runs on every Chats redraw.

## Integration steps for Phase 18A

1. Implement `m17l_conv_store_t` on the approved storage area (docs/memory/EXTERNAL_FLASH.md).
2. At start: `m17l_conv_state_restore(&cs, &store)` after the messenger image loads.
3. On idle after a `cs.gen` change: `m17l_conv_state_store`.
4. Remove the "volatile" notes from CONVERSATIONS.md and QUICK_REPLIES.md once this is tested on hardware.

The UI holds `cs` as a static in m17link_ui.c. Phase 18A needs an accessor or a hook there
(INTEGRATION_REQUESTS.md IR-19A-1).
