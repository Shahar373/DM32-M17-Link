# Phase 19A: known issues and limits

| Id | Issue | Impact | Follow-up |
|---|---|---|---|
| K-19A-1 | **The local state is volatile.** Favorites (messages, chats, quick replies) and the filter are lost at power-off. The image and the interface exist; nothing writes them. | Operators re-mark favorites after a restart | Phase 18A (STORAGE_INTERFACE.md, IR-19A-1) |
| K-19A-2 | **Search folds ASCII case only.** Hebrew final and regular forms (ם/מ) and niqqud are not folded, and search turns off the editor's automatic final letters. | A Hebrew word typed without its final letter misses | IR-19A-3 (fold in `m17l_conv_match`) |
| K-19A-3 | **A received message's destination is not stored.** A broadcast from a station goes into that station's chat, and the information page says "To: not recorded". | No "Everyone" chat for received broadcasts | IR-19A-2 (store and image change, owner decision) |
| K-19A-4 | **TRANSMITTING is radio-level evidence:** the store is SENDING and the radio is in TX. The radio cannot say which frame is on the air. | Rare: TX for another reason while a packet waits | none (documented) |
| K-19A-5 | **CANCELLED is defined but never set.** The messenger has no cancel for a queued message. | none | a cancel action needs a messenger change, so it is not in 19A |
| K-19A-6 | **Reception (RSSI, link quality) and channel are not kept per message.** The information page says "not recorded" and nothing is invented. | Less detail than a phone app | IR-19A-4 |
| K-19A-7 | **The menu audit (`tools/memory/menu_audit.sh`) follows OK only**, so it does not reach the Chats (`#`). Its counts are unchanged. The Chats are covered by the Phase 19A flows instead. | The audit's screen count does not include the Chats | IR-19A-6 (follow `#` in the audit) |
| K-19A-8 | **Digits are a long press in the editor, so searching for a callsign is slow** (multi-tap in English mode). | UX | consider a callsign picker for search |
| K-19A-9 | **The arrow marks (→ ↩ ↑) are not mirrored in Hebrew.** | Cosmetic | none |
| K-19A-10 | **Characters outside the font draw as `?`** (emoji, ✓). The stored text is unchanged. | Cosmetic | none (font scope) |
| K-19A-11 | **The CK803S time and the panel rendering are not measured.** All timing is HOST; all screens are SIMULATION. | Not hardware verified | HARDWARE checklist in HANDOFF.md |
| K-19A-12 | **The 20-conversation limit is the store's** (12 received + 8 sent). Older messages leave as Phase 11 drops them. | As before | Phase 18A (a larger store in flash) |
| K-19A-13 | **One SDK test failed once in this container and passed on two full reruns** (312 passed, 3 skipped; see TEST_RESULTS.md). No SDK file was changed in Phase 19A. It looks timing-dependent. | Possible flaky test | owner of the SDK |
