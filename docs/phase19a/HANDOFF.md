# Hand-off: Session 2 (Phase 19A, advanced messenger)

- **Branch and last commit:** `claude/modest-hopper-5h9k47` @ the PR's head; PR: [#9](https://github.com/Shahar373/DM32-M17-Link/pull/9) → develop (not merged).
  Base: develop @ `237bc1c`. Commits:
  - `291847c` messenger view model (conversations, delivery states, local state)
  - `34a3289` Chats screens (overlay 0900, `CONFIG_M17LINK_MSG_V2`)
  - `6fe97ce` messenger simulator, flows and gallery
  - `abfa0a8` contact-name cache for the Chats, HOST bench, baseline shots
  - `413c75f` documentation, quick-reply demo and RTL flows
  - a last commit that adds the PR link to this file and REPORT_HE.md
- **Done (with evidence label):**
  - SIMULATION: Chats (conversations by contact, "Everyone"), thread, message information page, 8 delivery states
    shown on evidence only, message and chat actions, confirmations with Cancel first, search, filters, mark unread,
    favorites, clear read, draft kept, quick reply manager with preview. English and Hebrew (RTL). Dark and light
    themes. 44 flows / 83 runs, 0 failed; gallery 52 images.
  - HOST: `m17l_conv` view model with unit tests and a bench; firmware builds of 5 profiles; stack gate; ASan+UBSan
    over 116 simulator runs, 0 findings.
  - SYNTHETIC: every contact and message in the screenshots and demos.
- **Not done / blocked (and why):**
  - Anything on a radio: not allowed in this phase.
  - Persistence of favorites and the filter: Phase 18A owns storage (IR-19A-1). The interface and the 133-byte image
    are ready.
  - Received-broadcast routing and the information page's destination: needs a store change (IR-19A-2).
  - Hebrew search folding (IR-19A-3). The full list is in [KNOWN_ISSUES.md](KNOWN_ISSUES.md).
- **Tests run and results (commands):** see [TEST_RESULTS.md](TEST_RESULTS.md). In short:
  - `python3 tools/messenger-simulator/messenger_sim.py --tree firmware/_work/pr-ui flows` → `# flows: 0 failed`
  - `M17LINK_FW_TREE=firmware/_work/pr-ui python -m pytest -q tests/messenger-ui` → 2 passed
  - `make -C tests/messenger-ui run bench` → pass (unit tests with ASan+UBSan, a long-text build and -O2)
  - `firmware/scripts/build_profiles.sh` on all profiles and `make stack-check` → OK, UI free 640/640/640/628
  - `ctest`: 15/15. firmware_validation: 28 passed. memory: 16 passed. sdk: 312 passed, 3 skipped (one earlier
    failure did not repeat).
- **Contracts changed (old version still supported?):** none.
  - No wire format, save image, SDK contract or quick-sync contract changed.
  - One function was added to the messenger store: `m17l_msgr_mark_unread()`.
  - The new local-state image "M17C" v1 is not stored anywhere yet.
- **Integration requests for other owners:** [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) (IR-19A-1 to IR-19A-8).
- **Hot files touched:**
  - `firmware/scripts/build_profiles.sh`: `MSG_V2` on the m17link-experimental line only (V2 is off in integration, lean,
    lean-net and daily).
  - `firmware/apps/m17l_msgr.c/.h`: one new function.
  - `firmware/rf_tree/core/m17link/m17link_ui.c`: the V2 block (behind `CONFIG_M17LINK_MSG_V2`), plus small hooks in
    the Messages screen and the editor (search mode).
  - Everything else is new: `firmware/apps/m17l_conv.*`, overlay `0900-…patch`, `tools/messenger-simulator/`,
    `tests/messenger-ui/`, `docs/phase19a/`, `docs/development/ui-previews/phase19a/`.
- **Hardware checks needed before this can be called validated:**
  1. Flash the experimental profile to a bench DM-32UV, by the owner, under the normal flashing procedure.
  2. Menu → 8 "M17 messages" → `#` opens the Chats; Back returns to Messages.
  3. Check the Chats, the thread and the information page for legibility on the panel, in both themes and both
     languages, including the large font.
  4. Check that the keys `0` and `#`, and the long press of digits in the search editor, feel right on the keypad.
  5. Receive a message from a second radio:
     - it appears in its chat, unread;
     - opening the chat marks it read;
     - the information page says "not recorded" where nothing was recorded.
  6. Send with a receipt to a second radio. The state goes QUEUED → TRANSMITTING (during TX) → SENT → DELIVERED, and
     never READ.
  7. With the far radio off: the state ends as UNCERTAIN or FAILED with its reason, never as DELIVERED.
  8. Confirm that no Chats action keys the transmitter. Only Send on the Write screen does, including after a quick
     reply.
  9. Measure the draw time of a full Chats (20 rows) on the CK803S.
  10. Power-cycle the radio. The messages come back from the existing image. Favorites and the filter are lost, which
      is the expected result until Phase 18A (K-19A-1).
- **Next step:**
  - Phase 18A integration of `m17l_conv_store_t` (IR-19A-1).
  - The owner decides on IR-19A-2 (store the destination).
  - Then the hardware checks above.
