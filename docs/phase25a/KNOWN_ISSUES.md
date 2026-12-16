<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: known issues

| ID | Issue | Impact | Workaround / next step |
|---|---|---|---|
| K-01 | The concept image referred to in the brief (E.3 rightmost) was not attached to the session. E.3 was built from the written description. | The look may differ from the owner's concept in details (spacing, font sizes, exact row order). | Owner compares the gallery with the concept and lists differences. |
| K-02 | Nothing was run on a radio. | Display timing, panel contrast and readability in sunlight are NOT VERIFIED. | IR-25A-08, hardware checklist in [HANDOFF.md](HANDOFF.md). |
| K-03 | The RSSI meter is relative and uncalibrated. The scale (-120 to -60 dBm) is RadioFoundry's FM meter scale. | Values are the receiver's readings, not a calibrated level. No S-units are shown. | Calibration would need a signal generator and is out of scope. |
| K-04 | The view has no RSSI timestamp. A reading that stops updating (other than "no reading" or battery save) would still be shown. | Possible stale value in an unknown failure mode. | IR-25A-02. |
| K-05 | "(status)" is English in the Hebrew UI. | Cosmetic; matches the messenger. | IR-25A-03. |
| K-06 | While a stream is received, RadioFoundry's call lines take the bottom of the screen, so E.3 shows only the sections above the messages. | The message preview is hidden during a call. | By design: the call lines are RadioFoundry's and unchanged. |
| K-07 | The unread count can show "99+", but the inbox holds 12 messages, so the highest count reached is 12. | None. | The cap protects against a larger inbox in future. |
| K-08 | Channel names are stored in 16 characters; a longer name is cut by the channel model, not by E.3. | A long name shows its first 16 characters without an ellipsis. | Not an E.3 change. |
| K-09 | Host draw time of E.3 is about 5 to 30 % above D and E (more text, 20 segments). | Measured on the host CPU only. On the radio the display transfer, not drawing, usually dominates. | Measure on the radio (IR-25A-08). |
| K-10 | E.3 costs about 3.1 to 3.6 KB of flash more than D or E. | The lean image has room (see [MEMORY_REPORT.md](MEMORY_REPORT.md)). | Accepted for evaluation. |
| K-11 | E.3's code is in a new file, so A to E and E.3 do not share row helpers. | Some duplication of small helpers (place row, age text). | Merge helpers if E.3 is adopted and an older design is retired. |
| K-12 | Translations used by E.3 are the existing catalog's; none were reviewed by a native speaker in this phase. | Wording only. | Review with the Hebrew catalog owner. |
| K-13 | In the gallery, the RadioFoundry hint bar shows "Hold OK save / Back undo" after the simulator's `dlmode:` tokens (the channel's mode was changed by the debug link). | Only in simulator pictures; same in D and E. | None needed. |
