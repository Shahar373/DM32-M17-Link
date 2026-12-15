# Phase 19A: delivery states (19A.4)

The Phase 11 store has five states: QUEUED, SENDING, SENT, DELIVERED and FAILED. It also has a reason code (`why`,
Phase 12). `m17l_conv_ds()` (firmware/apps/m17l_conv.c) maps a message to one of eight display states. It uses only
evidence the store or the radio holds. No ACK, packet or timer was added; the receipt wait is the Phase 11 UI
constant (120 s).

| State | EN / HE | Mark | Color | Evidence (and only this) |
|---|---|---|---|---|
| DRAFT | draft / טיוטה | `~` | dim | Text kept in Write (`d_text`), not handed to the messenger. Shown only for the draft block and row. |
| QUEUED | queued / בתור | `…` | dim | Store QUEUED: the voice route waits for the next 1600 PTT (`wait_ptt`). Or store SENDING while the radio is **not** transmitting: the packet waits for a clear channel (`wait_channel`). |
| TRANSMITTING | transmitting / משדרת | `↑` | tx | Store SENDING **and** the radio's own state is RS_TX at the moment of drawing. |
| SENT | sent / שודרה | `→` | fg | Store SENT. Reason: receipt awaited (within 120 s), no receipt asked, broadcast, or long SMS (no receipt possible). **Never shown as delivered.** |
| DELIVERED | delivered / נמסרה | `↩` | rx | Store DELIVERED: the station's receipt carried this message's id. Detail: "A receipt does not mean it was read." **Never "read".** |
| FAILED | failed / נכשלה | `!` | warn | Store FAILED with a radio reason (busy, inhibit, …): the Phase 12 reason word and detail, unchanged. |
| UNCERTAIN | unknown / לא ידוע | `?` | warn | A receipt was asked and none came within the wait (`receipt_late`). Or FAILED with `no_result` (the radio gave no result: it may have gone out). Or FAILED with no reason and no stamp (loaded after a restart: `restart`). |
| CANCELLED | cancelled / בוטלה | `x` | dim | Defined for Phase 18A or later. The messenger offers no cancel, so the state is **never set** (KNOWN_ISSUES.md). |

Every color has a word next to it (RadioFoundry principle P5). In Hebrew the words are translated. The arrow glyphs
are not mirrored.

## Two corrections to what the UI showed before (SIMULATION, baseline screenshots)

1. **FAILED with `no_result` was shown as "not sent".** The radio gave no result, so the message may well have gone
   out. It is now UNCERTAIN, and the Phase 12 detail sentence is unchanged.
2. **A message loaded from the save image has `at_ms = 0`.** The image keeps no stamps, so the Phase 11 age showed
   the time since start-up. The new screens show `--` or "time not recorded". An outgoing message whose result was
   lost across a restart is UNCERTAIN (`restart`), not FAILED.

## Broadcast

Messages to ALL stay SENT ("Transmitted. Messages to everyone get no receipt.") for good. The receipt wait does not
apply to them (flow `state-broadcast-stays-sent`: SENT after 600 s).

## Checked (SIMULATION flows; HOST unit tests)

| Flow / test | Expect |
|---|---|
| `state-queued` (hold) | QUEUED |
| `state-transmitting` (hold + `datatx`: the view says TX) | TRANSMITTING |
| `state-sent` | SENT |
| `state-uncertain` (`clock,130`: past the 120 s wait) | UNCERTAIN |
| `state-broadcast-stays-sent` | SENT |
| `state-failed` (`fail,busy`) | FAILED |
| `state-restart` (`notime,sent`) | UNCERTAIN |
| `state-delivered` (send to N0PEER: the simulator answers with a receipt) | DELIVERED |
| `state-voice-queued` | QUEUED, and no packet sent |
| `test_m17l_conv.c` | every mapping above, the 32-bit clock wrap, save/load across a restart |

The TRANSMITTING evidence is radio-level: the radio transmits *something* while this message is handed over. The
store cannot say which frame is on the air (KNOWN_ISSUES.md K-19A-4).
