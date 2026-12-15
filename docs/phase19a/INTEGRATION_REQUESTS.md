# Phase 19A: integration requests

These are requests to the owners of other areas. Phase 19A did not make these changes itself.

| Id | To | Request | Why | Size |
|---|---|---|---|---|
| IR-19A-1 | Session 1 (Phase 18A, storage) | Implement `m17l_conv_store_t` on the approved storage area, restore the local state at start after the messenger image, and store it on idle after `cs.gen` changes. Add an accessor for `cs` in m17link_ui.c (one function), or call it from the UI's idle hook. | Make favorites and the filter survive a restart (K-19A-1) | about 300 B flash; the 133 B image |
| IR-19A-2 | Messenger store owner (owner decision) | Keep a received message's destination (or one "was broadcast" flag; bit 0x80 of `flags` is free) and add it to the save image (a version bump). | A received broadcast could go into "Everyone" and the information page could show the destination (K-19A-3) | 1 bit or 8 B a message |
| IR-19A-3 | Phase 19A follow-up (this owner) | Fold Hebrew final forms and strip niqqud in `m17l_conv_match`. | Hebrew search (K-19A-2) | about 40 B |
| IR-19A-4 | Radio core / link quality owner | Expose the RSSI or link quality of the frame that carried each received message, if the radio has it at that point. | The information page could show reception (K-19A-6) | per message 1-2 B |
| IR-19A-5 | Memory budget owner | Add Phase 19A as a MEASURED item in `firmware/memory/budgets.json`: in experimental: flash 20,676, RAM 720, stack 0 (no deeper path); if later on in lean: flash 20,684, RAM 712. | Keep the budget complete | — |
| IR-19A-6 | Tools owner | Let `tools/memory/menu_audit.sh` follow each screen's `#` action, as well as OK. | Its counts would include the Chats (K-19A-7) | — |
| IR-19A-7 | CI owner | Run `python -m pytest -q tests/messenger-ui` in the firmware job after `build_profiles.sh`. The tree then has overlay 0900, so the 83 simulator flow runs (44 flows, EN and HE) happen instead of being skipped. | Regression of the Chats in CI | 10 s |
| IR-19A-8 | Session 3 (audio, Codec2) | None needed. Phase 19A did not touch the audio or voice-route code. The voice-route message state (QUEUED until the next 1600 PTT) is read from the store only. | — | — |

## Hot files touched (for the parallel sessions)

| File | Change |
|---|---|
| `firmware/scripts/build_profiles.sh` | `MSG_V2` (`CONFIG_M17LINK_MSG_V2=y`) added to the m17link-experimental line only |
| `firmware/apps/m17l_msgr.c/.h` | `m17l_msgr_mark_unread()` added (new function, nothing else changed) |
| `firmware/rf_tree/core/m17link/m17link_ui.c` | Phase 19A block under `#if CONFIG_M17LINK_MSG_V2`; the editor's search mode; `#` on Messages |
| `firmware/overlays/0900-*.patch` | new (UI, switch, simulator only) |
