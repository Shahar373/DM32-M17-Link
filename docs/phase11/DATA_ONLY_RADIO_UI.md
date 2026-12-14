<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.7: DATA ONLY on the radio's screens

Status: an audit of what exists (IMPLEMENTED in earlier phases, SIMULATION_VERIFIED), plus one proposal
(DESIGN_ONLY). No code changed for 11.7 in this phase. Nothing was transmitted.

## What DATA ONLY is on this radio

DATA ONLY is the M17 stream type 1 (16 bytes of user data per 40 ms frame, no CRC per frame). On the DM32 it is
always the host's: a computer sends the frames over M17 KISS (port 2) and the radio airs them. The radio has no
data mode of its own (`m17link_rf.h`: "the radio has no data mode of its own"). Studio's Messenger > DATA ONLY tab
(Phase 8) is the sender. The radio's part is to air the frames, to refuse when TX is not allowed, and to tell the
operator what is happening.

## What the operator sees today

| Where | What | Source | Since |
|---|---|---|---|
| M17 Apps & Link (`m17link`; "M17 host link" before Session 3's menus) | Host: connected or not; Port; Host TX: off / asked / ARMED / never | `ui_svc_m17link()` | Session 2 |
| same screen, body | Host stream: idle / busy, "queue N of M"; "Stopping the host transmission" while a stop waits | `tx_valid`, `on_air`, `queued`, `capacity`, `cancel_pending` | Phase 9.6 (overlay 0300) |
| same screen, body | Last host TX: sent, sent with gaps, stopped, ended (host too slow), ended at the time limit, refused, ended by the radio, packet handed to the radio | `last_result` (`M17_TNC_RESULT_*`) | Phase 9.6 |
| same screen, row | "Disarm host TX": revokes host TX; an open stream ends as "stopped" | `ui_svc_m17link_disarm()` | Session 2 |
| Host TX? (`m17link-ask`) | the operator allows or refuses the host's TX request on the radio's keys | `ui_svc_m17link_answer()` | Session 2 |
| Messages > Notifications | "Computer transfer started" / "Computer transfer ended" lines (list only, no pop-up) | `radio_m17_host_stream_busy()` | Session 3 |
| Notifications, live line | "Radio: transmitting. Computer: linked, transfer with N frames waiting." | `radio_m17_host_stream_queued()` | Session 3 |
| Status strip | RadioFoundry's own TX pill while the radio transmits | RadioFoundry | upstream |

Every value comes from the radio's own state. No screen shows a progress percentage, because the radio does not
know a transfer's total length. Only the host does.

## Gaps

| Gap | Effect | Proposal |
|---|---|---|
| No stop that keeps host TX armed | To stop one transfer, the operator disarms host TX; the host must ask again for the next one | Below, DESIGN_ONLY |
| No progress against the total | The operator sees frames waiting, not how much is left | Not on the radio: the total is the host's. Studio shows it |
| No "delivered" for DATA ONLY | — | Correct as is: DATA ONLY v1 has no receipt (`DATA_ONLY_AUDIT.md`); the radio never says delivered |

## Proposal: "Stop this transfer" (DESIGN_ONLY)

`m17link_host_cancel()` exists (Session 2): the stream stops, or its drain after the EOS frame stops; the result
reads "stopped" (ABORTED), and host TX stays armed. The host link task applies it within one poll (at most 20 ms).
No screen calls it yet.

| Item | Proposal |
|---|---|
| Where | a row on M17 Apps & Link, shown only while `on_air` |
| Label | "Stop this transfer" |
| Confirmation | two selects, like Delete; the armed state resets when the screen opens |
| Feedback | "Stopping the host transmission" while `cancel_pending`, then "Last host TX: stopped" |
| Hebrew | "עצירת ההעברה הזו" (glossary: transfer = העברה) |
| Cost | under 200 B of flash, 1 B of RAM |

It is not built in this phase. The brief rules out changes to TX behavior, and a new control that ends a host
transmission is close to that line. Disarm already stops a transfer from the keys. Shahar decides whether the
gentler stop is wanted (CHATGPT_HANDOFF.md, decisions).

## Tests that cover the existing screens

| Test | What |
|---|---|
| `m17lMenuAudit` | M17 Apps & Link (`m17link`) opens and its rows are reachable |
| `m17lInputTest`, "notices" | the transfer lines and the merge of repeated events |
| `tests/unit/test_tnc.c` | the TNC's results, ABORTED on disarm or abort included |
| uiSim `m17host:txbusy` / `txstop` (rendered in this phase) | "Host stream: busy, queue 3/8", "Stopping the host transmission", "Last host TX: sent" |

No automated test checks that the screen's words follow `last_result`. That is a gap to close with the stop row.

## Related

- `STANDALONE_DATA_ONLY_FEASIBILITY.md`: could the radio send DATA ONLY by itself?
- `docs/development/DATA_ONLY_AUDIT.md`, `DATA_ONLY_STUDIO.md` (Phase 8).
