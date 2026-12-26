<!-- SPDX-License-Identifier: MIT -->
# Request 007 (S2 to S7): record reading in the contracts

1. **C8:** reading the stored configuration exists (debug link `0x1C`, operations 0–2 only, Session 3's contract);
   writing stays refused. Record the formats `m17link.radio_config` 1 (S3) and `m17link.codeplug_backup` 1 (S2).
2. **C8:** a backup holds no secrets, so it cannot restore them.
3. **Reserve, without assigning:** refusal reason 11 (write gate not opened on the radio), the discovery record in the
   INFO answer, and how one-byte Hebrew names are announced. The coordinator accepted the gate's concept; no host code
   depends on a number yet.
4. **Hardware plan:** CPS-H1 to H3 (read only) before a real radio is read.
5. S1's request 007 is done in `tools/apps/m17link_apps.py` (`update`). S1 can add `windows/FP31_UPDATE.bat`.
