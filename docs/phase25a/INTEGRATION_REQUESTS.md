<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: integration requests

Requests to other owners that E.3 needs or would benefit from. The central register
([docs/development/INTEGRATION_REQUESTS.md](../development/INTEGRATION_REQUESTS.md)) was **not** edited in this phase
(shared documentation). Its owner should copy these rows with the next free IDs.

| ID | To | Request | Why | Priority | Status |
|---|---|---|---|---|---|
| IR-25A-01 | Messaging (Messenger V2 owner) | Accept the one-line guard change in `core/m17link/m17link_ui.c`: `ui_m17a_msg_status()` is compiled for `CONFIG_M17LINK_HOME == 5 \|\| == 6`. No behavior change; images of every profile are byte-identical. | E.3 shows an outgoing message's state in the Sent list's own words, so the home never says "delivered" before a receipt. Reusing the function avoids a second copy of the status logic. | High (E.3 does not build without it) | DONE in this branch, needs the owner's review |
| IR-25A-02 | Radio core / RadioFoundry upstream | Add the time of the last RSSI reading (or a "stale" flag) to `radio_view_t`. | Today `rssi_dbm == 0` means "no reading" and `rx_sleeping` means battery save. A reading that stops updating for another reason cannot be detected, so E.3 cannot mark it stale. | Medium | OPEN |
| IR-25A-03 | Messaging | A translation key for "(status)" (a status report without text), used by the messenger and E.3. | The string is English in the Hebrew UI. | Low | OPEN |
| IR-25A-04 | Messaging / link quality | Per-message RSSI for received messages (already tracked as M04 in the central register). | E.3 could show the signal of the message being previewed. Until then it shows only the station's average, labeled as such. | Low | OPEN (duplicate of M04) |
| IR-25A-05 | GPS / platform | A time source other than the GPS fix (RTC set from the host or the GPS, with a validity flag). | E.3 shows a clock only with a GPS fix. Without one there is no valid time, so no clock is shown. | Low | OPEN |
| IR-25A-06 | Build owner | Decide whether E.3 replaces D or E in a profile after owner review. Today no profile selects `CONFIG_M17LINK_HOME=6`. | The brief forbids changing defaults in this phase. | Owner decision | OPEN |
| IR-25A-07 | Simulator (tests/host) owner | Accept four synthetic uiSim tokens added by overlay 1100: `rssi:`, `rxsleep:`, `airam:`, `chname:`. | The meter, battery save, air-band AM and long names could not be shown otherwise. | Low | DONE in overlay 1100, needs review |
| IR-25A-08 | Hardware owner | Check E.3 on a DM-32UV with the evaluation image (supervised, no TX needed for most checks). See [HANDOFF.md](HANDOFF.md). | Nothing in this phase ran on a radio. | Before any default change | BLOCKED_BY_HARDWARE |
