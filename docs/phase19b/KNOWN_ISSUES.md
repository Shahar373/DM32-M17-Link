<!-- SPDX-License-Identifier: MIT -->
# Phase 19B: known issues and limits

| Id | Issue | Impact | Follow-up |
|---|---|---|---|
| K-19B-1 | **Nothing persists on a radio.** The storage adapter runs on simulated NOR only. Favorites, drafts, quick-reply order and the filter are lost at power-off on a radio, as in Phase 19A. | Re-marking after a restart | Phase 18B (IR-19B-3) |
| K-19B-2 | **Messenger V2 text slots cost about 352 B in images without V2** (2.5 B per key, every key in `he.po`). Not zero. | Flash only | IR-19B-2 (`tools/i18n.py`, upstream) |
| K-19B-3 | **The layout check reports the keypad editor** (Phase 16.2) when it holds Hebrew text: it draws one glyph per cell, and the cursor bar touches the glyph next to it. The captures look correct by eye. Gallery screens 16 and 25 run without the layout check, and say so. | None seen; a checker false positive or a 1-pixel overlap | editor owner: draw a word per call, or teach the checker the editor's cells |
| K-19B-4 | **The destination class keeps "this radio / another station / broadcast", not the address.** After a save and load "this radio" and "another station" both read "one station (direct)". | Less detail after a restart | none (by design; the full address costs 160 B RAM) |
| K-19B-5 | **Old images load with "not recorded".** If any inbox message's class is unknown when saving, the whole image is written without the destination bit. | Honest, but loses classes until the old messages leave | none |
| K-19B-6 | **Standard M17 SMS has no message id**, so an SMS received twice is listed twice. | Possible repeats | none (protocol) |
| K-19B-7 | **8 of the 10 Hebrew example replies fit 24 bytes**; "אגיע בעוד כמה דקות" and "אחזור אליך בהמשך" do not (1 English example does not). | Shorter wording needed in the standard store | the long store (48 B) fits all 20 |
| K-19B-8 | **Reception, channel and wall-clock time are not stored per message.** The detail page says "not recorded". | Less detail than a phone | MESSAGE_METADATA.md, IR-19B-5 |
| K-19B-9 | **The voice-message screen is a concept** in the simulator only (synthetic metadata, no audio). | — | Session 3 (IR-19B-4) |
| K-19B-10 | **Search is about 5 times slower than Phase 19A** on the host (11.9 µs vs 2.5 µs for 20 messages), because it compares code points. The CK803S time is not measured. | None expected (once per query) | measure on hardware |
| K-19B-11 | **Latin letters beyond ASCII are not case-folded** in search (É/é). | Rare on this radio | none |
| K-19B-12 | **The storage adapter loses the route (VD, SMS, voice+data), the status code and the VD wire id** across a restart: m17m has no field for them. | Duplicate window empty after a restart; route shown as packet | IR-19B-3 (a TLV) |
| K-19B-13 | **All screens are SIMULATION; nothing is hardware verified**: rendering time, the panel, Hebrew on the real display, key feel. | Not validated | HARDWARE checklist in HANDOFF.md |
| K-19B-14 | **The before captures use Phase 19A's UI with this phase's simulator commands** (`bmsg`, `restart`, peer 0), because Phase 19A's simulator could not make broadcasts or unknown senders. The UI code is develop's. | None | none |

Phase 19A issues closed here: K-19A-2 (search folds Hebrew finals and niqqud), K-19A-3 (a received broadcast goes to
Everyone and the destination is shown). Still open: K-19A-1 (as K-19B-1), K-19A-6 (as K-19B-8), K-19A-8 (callsigns
in search are slow in Hebrew mode; `#` to 123 helps), K-19A-11 (as K-19B-13).
