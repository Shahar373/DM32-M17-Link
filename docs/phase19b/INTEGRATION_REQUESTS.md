<!-- SPDX-License-Identifier: MIT -->
# Phase 19B: integration requests

Requests to the owners of other areas. Phase 19B did not make these changes itself.

| Id | To | Request | Why | Size |
|---|---|---|---|---|
| IR-19B-1 | CI owner | Raise the flow floor in `tests/messenger-ui/test_phase19a_ui_flows.py` from 80 to 130 (133 PASS now), and add `make -C tests/messenger-ui run` (host tests, ASan/UBSan, the storage adapter) to the `messenger-ui` job. | Keep the 19B flows and the host tests in CI | +10 s |
| IR-19B-2 | Tools owner (`tools/i18n.py`, RadioFoundry upstream) | Give slots only to keys a source uses, or build the tables per profile. | About 352 B of text slots in every image without V2 (K-19B-2) | −352 B flash in Lean |
| IR-19B-3 | Session 1 (Phase 18A/18B storage) | (a) Agree the settings tags 0x40–0x43 in group UI (filter, quick order, quick favorites, selected reply) or assign others. (b) Add a `m17m_msg_t` TLV for the route and status code. (c) On the radio: mount at start-up, then `m17la_load`; `m17la_save` on idle when the messenger or local state changed. The contract is STORAGE_ADAPTER.md. | Persistence of the Chats' local data on a radio (K-19B-1, K-19B-12) | adapter 4,065 B code (csky-elf-gcc -Os, ck803s, object only, not linked), 0 static RAM; the m17m library is extra |
| IR-19B-4 | Session 3 (audio) | The play API and metadata in VOICE_UI_PROPOSAL.md, if voice messages are wanted. | Voice messages in a chat (K-19B-9) | the UI side about 1.5 KB |
| IR-19B-5 | Radio core / link-quality owner | IR-19A-4 stays open: the RSSI of the frame that carried a received message, if available at that point. | The detail page could show reception (K-19B-8) | 1 B a message, possibly in padding |
| IR-19B-6 | Memory budget owner | Update the MEASURED item for Messenger V2 in `firmware/memory/budgets.json`: experimental +2,224 / +16 over Phase 19A; Lean+V2 +22,428 flash, +736 RAM, stack 0. | Keep the budget complete | — |
| IR-19B-7 | Editor owner (Phase 16.2) | K-19B-3: the layout check and the per-glyph drawing of the editor. | Lets the gallery check editor screens too | — |

## Hot files touched (for the parallel sessions)

| File | Change |
|---|---|
| `firmware/apps/m17l_msgr.c/.h` | `M17L_MSG_F_BCAST`, `m17l_dst_t`, the `dst` byte (in padding), `inbox_add()` takes the target, image header bit 0x20. No change to packet formats, receipts, channel access or transmit behavior |
| `firmware/apps/m17l_conv.c/.h` | grouping by `m17l_conv_peer()`, `M17L_CONV_UNKNOWN`, search folding (`m17l_conv_contains`), quick duplicate and move, `m17l_conv_quick_check` |
| `firmware/rf_tree/core/m17link/m17link_ui.c` | the Chats block moved, unchanged, to the new `m17link_chats.h` and included in its place (under `#if CONFIG_M17LINK_MSG_V2`) |
| `firmware/rf_tree/core/m17link/m17link_chats.h` | new: the Chats screens with the 19B changes and the simulator-only voice concept |
| `firmware/overlays/0910-m17link-messenger-19b.patch` | new: simulator commands, the concept screen's entry (guarded), 24 Hebrew strings |

Not touched: external flash drivers, `research/storage`, the audio implementation, the home screen overlays, GitHub
Actions, shared root documentation, `firmware/scripts/*` (build and sync), `firmware/upstream.lock`, the radio
transport and the packet formats.
