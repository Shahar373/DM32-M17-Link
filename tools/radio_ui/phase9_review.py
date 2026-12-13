#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 9 visual review package: the Session 3 review (tools/radio_ui/session3_review.py) on the integrated tree,
plus the Phase 9 screens.

Writes docs/development/ui-previews/phase9/review/ (PNGs, manifest.json, home_comparison.png, RADIO_UI_REVIEW.pdf)
and docs/development/ui-previews/phase9/RADIO_UI_REVIEW.html. Added to the Session 3 set:
  integration    the m17link-integration profile's look: home D, English, keypad layout A
  host TX state  Tools > M17 Apps & Link with the host TX lines (overlay 0300): unavailable, idle, busy with a
                 queue, stopping, TX inhibit
  message sizes  the standard store (80 bytes) and the extended one (m17link-msg-long, 160 bytes, overlay 0301 sim
                 switch): the byte counter, a 94-byte M17 SMS cut by the standard store and whole in the extended one
Every picture is drawn by the radio's own UI code in uiSim. The data is simulated: see each shot's note.
  tools/radio_ui/phase9_review.py [RF_TREE]      default firmware/_work/pr
"""
import os

import session3_review as s3

s3.OUT_DIR = os.path.join(s3.ROOT, "docs", "development", "ui-previews", "phase9")
s3.OUT = os.path.join(s3.OUT_DIR, "review")
s3.BIN = os.path.join(s3.HOST, "out", "p9review")
s3.HTML_TITLE = "DM32-M17-Link radio UI review, Phase 9 integration candidate"
s3.HTML_H1 = "סקירה חזותית של ממשק המכשיר — Phase 9, מועמד אינטגרציה Alpha 0.3"
s3.COMMON = s3.COMMON + ("; Phase 9 builds add overlays 0300 (host TX state) and 0301 (M17L_MSG_LONG sim switch). "
                         "The m17link-integration firmware profile corresponds to build \"int\" (home D, English "
                         "default, keypad A)")

s3.BUILDS.update({
    "int": ("uiSimDM32", "M17L_HOME=4"),
    "int_long": ("uiSimDM32", "M17L_HOME=4 M17L_MSG_LONG=1"),
})

HOST = "m17host:host"
LONG = "Long_message_test:_this_text_is_ninety-four_bytes_long_so_the_standard_store_cuts_it_at_80_ok!"
WRITE = "ok 8 ok 8 8 8 wait:1100 5 5 5 wait:1100 3 3 3 wait:1100 6 wait:1100 ok"

shot = s3.shot
shot("int_home_m17", "phase9", "פרופיל אינטגרציה: בית D, ערוץ M17", "int", s3.STATE,
     "The m17link-integration profile's home (D), English, same radio state as the home comparison.")
shot("int_all", "phase9", "פרופיל אינטגרציה: כל ההודעות (תצוגה נוספת)", "int",
     "m17apps:msg,4X1ABC,הגעתי_לנקודה msg:4251234,Net_check_at_20:00 wait:2000 m17apps:sms,4Z5XYZ,Meeting_at_08:30 "
     "back back back ok 8 up ok", "The combined inbox is an additional view; the M17 and DMR inboxes stay separate.")
shot("tx_unavailable", "phase9", "מצב שידור מהמחשב: לא זמין", "int", f"{HOST} ok 6 0",
     "A build or simulator that does not report the host TX state: every value says 'unavailable', nothing guessed.")
shot("tx_idle", "phase9", "מצב שידור מהמחשב: פנוי", "int", f"{HOST} m17host:txidle ok 6 0",
     "Simulator values (m17host:txidle): TX inhibit off, host stream idle, last host TX sent.")
shot("tx_busy", "phase9", "מצב שידור מהמחשב: זרם פעיל ותור", "int", f"{HOST} m17host:txbusy ok 6 0",
     "Simulator values (m17host:txbusy): a host stream is on air with 3 of 8 frames queued.")
shot("tx_stopping", "phase9", "מצב שידור מהמחשב: ביטול ממתין", "int", f"{HOST} m17host:txstop ok 6 0",
     "Simulator values (m17host:txstop): a stop from the radio's keys waits for the host link.")
shot("tx_inhibit", "phase9", "מצב שידור מהמחשב: חסימת שידור", "int", f"{HOST} m17host:inhibit ok 6 0",
     "Simulator values (m17host:inhibit): the radio refuses every TX; the last host TX was refused.")
shot("size_std_write", "phase9", "גודל הודעה רגיל: 80 בתים", "int", WRITE,
     "Write after typing שלום (8 UTF-8 bytes) in the standard build: the counter reads 8/80 bytes.")
shot("size_long_write", "phase9", "גודל הודעה מורחב: 160 בתים", "int_long", WRITE,
     "The same in the extended build (m17link-msg-long): 8/160 bytes.")
shot("cut_std_inbox", "phase9", "הודעה ארוכה ברשימה, אחסון רגיל: סימון cut", "int", f"m17apps:sms,4Z5XYZ,{LONG} ok 8",
     "A 94-byte M17 SMS received by the standard build: the row carries the 'cut' mark.")
shot("cut_std_read", "phase9", "הודעה ארוכה, אחסון רגיל: הודעת קטיעה", "int",
     f"m17apps:sms,4Z5XYZ,{LONG} ok 8 down down down down down ok",
     "The read screen says the end is missing because the message was longer than this radio stores.")
shot("long_inbox", "phase9", "הודעה ארוכה ברשימה, אחסון מורחב", "int_long", f"m17apps:sms,4Z5XYZ,{LONG} ok 8",
     "The same SMS in the extended build: no cut mark.")
shot("long_read", "phase9", "הודעה ארוכה, אחסון מורחב: שלמה", "int_long",
     f"m17apps:sms,4Z5XYZ,{LONG} ok 8 down down down down down ok", "The whole 94 bytes are kept and shown.")

s3.GROUPS.insert(1, ("phase9", "Phase 9: פרופיל אינטגרציה, מצב שידור מהמחשב, גודל הודעות וסימוני קטיעה"))

if __name__ == "__main__":
    s3.main()
