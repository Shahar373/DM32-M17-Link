# Phase 19A.1: audit of the existing messaging UI

**Baseline:** develop @ `237bc1c` (Phase 16.1, 16.2 and 17A merged). The radio UI is RadioFoundry PR 1593 (pinned)
with overlays 0001-0601 and Phase 11-12 `m17link_ui.c`. **SIMULATION:** the screenshots were taken in RadioFoundry's
host simulator, built with the m17link-lean profile's switches, at 240x320. They are in
[`docs/development/ui-previews/phase19a/baseline/`](../development/ui-previews/phase19a/baseline/), and the gallery's
screens 01-02 are the same "before" state.

Documents reviewed: AGENTS.md, STATUS.md, ROADMAP.md, docs/phase11 (MESSAGING_EXPERIENCE, HEBREW_LOCALIZATION,
BASELINE_AUDIT, MEMORY_REPORT), docs/phase12 (message reasons, CSMA diagnostics), docs/phase16 (HANDOFF),
docs/phase16-1 (UI_REGRESSION, STACK_ANALYSIS), docs/phase16-2, docs/architecture, docs/ui-ux, docs/memory
(budgets, FEATURE_DEPENDENCIES).

## Feature inventory

| Feature | State before 19A | Where |
|---|---|---|
| Inbox (12), Sent (8), Read, Write, keypad editor (Hebrew/English, two layouts) | **exists** | m17link_ui.c `ms_*`, `rd_*`, `se_*`, `co_*`, `in_*` |
| Delivery states QUEUED/SENDING/SENT/DELIVERED/FAILED and the Phase 12 reasons | **exists** | m17l_msgr, `why_word` / `why_detail` |
| Receipts (ACK by message id), "awaiting receipt" / "delivery unknown" | **exists** (Phase 11) | Read and Sent |
| Conversations list and thread | **incomplete**: callsign only (no contact names); broadcasts left out; reached at the bottom of the Messages list, below every inbox row | `cv_*`, `th_*` |
| Draft kept in RAM | **exists** (Phase 11) | `d_dst`, `d_text` |
| Delete a message (select twice) | **exists**; no conversation delete | `rd_*` |
| Quick replies: 8 own (edit, move, delete, restore) + 10 Hebrew built-ins | **exists** | `qk_*`, `qa_*` |
| Message metadata | **incomplete**: the Read screen puts metadata first and cuts the body at the screen end; time shown even when unknown | `rd_body` |
| Mark unread, favorites, search, filters, clear read | **missing** | — |
| A state between "sent" and "failed" for an unknown outcome | **missing**: FAILED + `no_result` reads "not sent" although the message may have gone out | `why_word` |
| Persistence of local UI state | **missing** (Phase 18A) | — |
| Status vocabulary | **duplicated**: "not sent", "waits for PTT", "waiting for channel" and "failed" are used for overlapping cases on different screens | Sent, Read, toasts |
| Message lists | **duplicated**: the inbox rows on Messages and the Conversations thread show the same messages two ways | — |

## Usability findings (SIMULATION screenshots)

1. **Conversations is hard to reach.** With a full inbox it is the 18th row of Messages (`msgs2-*.png`).
2. **Stations are shown as callsigns only.** "Paddy" (MM9PDY, a contact) appears as MM9PDY everywhere (`conv.png`).
3. **Broadcasts are not in Conversations.** A message to ALL appears only in Sent.
4. **The Read screen** shows metadata before the text and cuts long text without a scroll hint (`read.png`).
5. **The Sent list has no time column** (`sent.png`).
6. **Loaded messages have `at_ms = 0`.** The save image keeps no stamps, so the age shows the time since start-up.
   This is a latent bug, not visible in the simulator, which does not persist.
7. **FAILED with `no_result` says "not sent",** but the radio only lacked a result (`fail.png`).
8. **There is no way to mark unread, favorite, search, filter, or delete a whole conversation.**
9. **Hebrew is complete for the existing screens** (Phase 11 he.po). Rows mirror correctly (`msgs-he.png`).

## What Phase 19A did about each

| Finding | Phase 19A |
|---|---|
| 1 | `#` on Messages opens the Chats directly (the rows did not move, so habits and scripts keep working) |
| 2 | contact names in the Chats, chat titles, information and confirmations (8-entry name cache) |
| 3 | an "Everyone" conversation |
| 4 | Message information: text first, every field, "not recorded" where unknown, scrolling with a hint |
| 5 | an age on every row and bubble |
| 6 | "--" / "time not recorded"; UNCERTAIN (`restart`) for an outgoing message whose result was lost |
| 7 | UNCERTAIN for `no_result` |
| 8 | mark read/unread, favorites, search, four filters, delete chat, clear read, all with confirmations where destructive |
| 9 | 118 new strings, all translated; RTL_VALIDATION.md |

The legacy screens are unchanged and still reachable: every Messages row, Read, Sent, and the classic Conversations
(also from the Chats menu).
