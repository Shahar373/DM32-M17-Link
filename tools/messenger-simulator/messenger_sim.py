#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 19A messenger simulator: the radio's own UI code (core/m17link/m17link_ui.c with overlay 0900) built for the
host simulator (uiSim, RadioFoundry tests/host) and driven by scripted key presses on synthetic messages. SIMULATION
only: nothing here runs on a radio, opens a serial port or transmits. Every "send" is the messenger's send through the
simulator's fake radio ops, counted by expect:m17a_sends.

  messenger_sim.py list                          the demo scenarios
  messenger_sim.py demo <scenario> [--lang he]   run one, write its screens as PNG, print the paths
  messenger_sim.py flows                         the assertion flows (tests/messenger-ui runs them); exit 1 on a failure
  messenger_sim.py gallery [--out DIR]           24 screens before/after, EN and HE, results.json, index.html, gallery.pdf
  messenger_sim.py gallery19b [--before-tree T]  Phase 19B: 35 screens EN and HE, light theme, before pairs, concepts

The tree (--tree or M17LINK_FW_TREE; default firmware/_work/pr) must carry the overlays, 0900 included:
firmware/scripts/build_profiles.sh applies them (or see docs/phase19a/HANDOFF.md). The simulator is built with the
lean profile's switches (as tools/memory/menu_audit.sh does), M17 contacts on (M17L_CONTACTS=1), and the Phase 19A
screens on (after) or off (before, M17L_MSG_V2=0).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
DM32 = ("-UCONFIG_SATELLITE_TLE -DCONFIG_SATELLITE_TLE=0 -DCONFIG_APRS=0 -DCONFIG_SFR=0 -DCONFIG_HOTSPOT=0 "
        "-DCONFIG_ZONE_SHARE=0 -DCONFIG_USB=0 -DCONFIG_USB_NETWORK=0 -DCONFIG_HOSTLINK=1 -DCONFIG_LANG_ES=0 "
        "-DCONFIG_DMR_TRUNK=0 -DCONFIG_P25=0 -DCONFIG_P25_TRUNK=0 -DCONFIG_NXDN=0 -DCONFIG_VIBRATE=0 -DCONFIG_LANG_HE=1")
DMRX = ("-DCONFIG_DMR_SMS=0 -DCONFIG_DMR_GPS=0 -DCONFIG_DMR_LRRP=0 -DCONFIG_DMR_ARS=0 -DCONFIG_DMR_SIGNALING=0 "
        "-DCONFIG_DMR_ROAMING=0 -DCONFIG_DMR_PRIVACY=0 -DCONFIG_DMR_AES=0 -DCONFIG_DMR_TALKER_ALIAS=0 -DCONFIG_IDDB_COMPACT=0")
LEAN = (f"{DM32} -DCONFIG_NET_PPP=0 -DCONFIG_DMR_IP_GATEWAY=0 -DCONFIG_DMR_UDP_COMPRESS=0 {DMRX} "
        "-UCONFIG_M17LINK_SCOPE -DCONFIG_M17LINK_SCOPE=0 -UM17L_APPS_SCOPE -DM17L_APPS_SCOPE=0 "
        "-UCONFIG_M17LINK_INBOX_ALL -DCONFIG_M17LINK_INBOX_ALL=0")
# Phase 19B.6: the voice message concept screen (synthetic metadata, no audio). Only this simulator defines it
CONCEPT = "-DM17LINK_V2_VOICE_CONCEPT=1"

# ---- synthetic data (no real station: callsigns from the simulator's examples, texts made up) ----
PADDY = "m17contacts m17apps:msg,MM9PDY,Hello_from_Paddy"          # MM9PDY is the simulator's contact "Paddy"
MIX = (f"{PADDY} m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער m17apps:sms,4Z5XYZ,Meeting_at_08:30_(גבעה_3) "
       "m17apps:send,4X1ABC,On_my_way wait:300 m17apps:send,ALL,Net_check_at_20:00 wait:300")
ONE = "m17contacts m17apps:msg,4X1ABC,Radio_check,_how_do_you_copy?"
# at most 80 bytes (the lean store; a Hebrew letter takes two)
LONG_HE = "m17apps:msg,4X1LNG,פגישה_בשער_3_בשעה_08:30,_להביא_סוללה._Meeting_at_gate_3"
LONG_EN = "m17apps:msg,4X1LNG,Meeting_at_gate_3_at_08:30_bring_a_spare_battery_and_the_map_please"
TWENTY = " ".join([f"m17apps:msg,4X{i:02d}IN,Message_{i}_הודעה" for i in range(1, 13)] +
                  [f"m17apps:send,4X{i:02d}OUT,Reply_{i} wait:300" for i in range(1, 9)])
FIVE = (f"{MIX} m17apps:msg,4X5EEE,Everything_is_fine m17apps:hold m17apps:send,4X5EEE,Copy wait:300 "
        "m17apps:fail,busy m17apps:release wait:300")
FAILED = "m17apps:fail,busy m17apps:send,4X1ABC,Check_in wait:500"
PENDING = "m17apps:hold m17apps:send,4X1ABC,Check_in wait:300"
UNCERTAIN = "m17apps:send,4X1ABC,Check_in wait:300 m17apps:clock,130"
DELIVERED = "m17apps:send,N0PEER,Receipt_please wait:1500"
NOTIME = "m17apps:msg,4X1OLD,Saved_before_the_restart m17apps:notime"
QFULL = " ".join(f"m17apps:quick,{i},My_reply_{i}" for i in range(8))
QPARTIAL = "m17apps:quick,7,_ m17apps:quick,6,_"
# the Phase 19A demo set (synthetic): the radio's own 8 slots; the Hebrew built-ins (קבועות) stay below them
QDEMO = " ".join(f"m17apps:quick,{i},{t}" for i, t in enumerate((
    "Received", "Thank_you", "Please_call_me", "I_will_arrive_later", "Everything_is_fine", "I_am_available",
    "I_am_unavailable", "תודה,_קיבלתי")))
# key paths (DM-32 keys: no Left/Right; * is quick settings everywhere)
MSGS = "ok 8"                  # Home > Hub > Messages
CHATS = "ok 8 ctx"             # # on Messages
# the general rows of the Chats menu after the conversation rows: New, Search, Show, Clear, Quick replies, Classic
def menu_row(n_conv_rows: int, general: int) -> str:
    return "ctx" + " down" * (n_conv_rows + general) + " ok"

SCENARIOS = {
    # id: (title, script)
    "empty": ("Empty inbox", CHATS),
    "one": ("One conversation", f"{ONE} {CHATS}"),
    "five": ("Five conversations, mixed states", f"{FIVE} {CHATS}"),
    "twenty": ("Twenty conversations (the store's maximum: 12 received + 8 sent)", f"{TWENTY} {CHATS}"),
    "full": ("Full inbox (12 received, oldest dropped)",
             " ".join(f"m17apps:msg,4X{i:02d}AB,msg_{i}_הודעה" for i in range(1, 16)) + f" {CHATS}"),
    "long-he": ("Long mixed Hebrew/English message", f"{LONG_HE} {CHATS} ok ok"),
    "long-en": ("Long English message", f"{LONG_EN} {CHATS} ok ok"),
    "mixed": ("Mixed Hebrew/English chat", f"{MIX} {CHATS} down ok"),
    "failed": ("Failed message", f"{FAILED} {CHATS} ok"),
    "pending": ("Queued message (waiting for a clear channel)", f"{PENDING} {CHATS} ok"),
    "uncertain": ("Delivery unknown (no receipt in time)", f"{UNCERTAIN} {CHATS} ok ok"),
    "delivered": ("Delivered (the station's receipt arrived)", f"{DELIVERED} {CHATS} ok ok"),
    "favorite": ("Favorite conversation", f"{MIX} {CHATS} down ctx down down down down ok"),
    "no-time": ("Missing timestamp (as after a restart)", f"{NOTIME} {CHATS} ok ok"),
    "unknown-contact": ("Station not in the contacts", f"{MIX} {CHATS} down down ok up ok"),
    "quick-replies": ("Quick replies: the demo set (full: 8 of 8)", f"{QDEMO} {CHATS} {menu_row(0, 4)}"),
}

# ---- the 24 gallery screens: (id, title, build, script, checks). build: before (Phase 11/16 UI) or after ----
GALLERY = [
    ("01-before-messages", "BEFORE: Messages (Phase 16.2)", "before", f"{MIX} {MSGS}", "expect:screen=m17a-msgs"),
    ("02-before-conversations", "BEFORE: classic Conversations", "before",
     f"{MIX} {MSGS}" + " down" * 8 + " ok", "expect:screen=m17a-conv"),
    ("03-messages-hash", "Messages: # opens the Chats", "after", f"{MIX} {MSGS}", "expect:screen=m17a-msgs"),
    ("04-chats-empty", "Chats, empty", "after", CHATS, "expect:screen=m17a-chats expect:m17a_cv_n=0"),
    ("05-chats-one", "Chats, one conversation", "after", f"{ONE} {CHATS}", "expect:m17a_cv_n=1"),
    ("06-chats-five", "Chats, five conversations and their states", "after", f"{FIVE} {CHATS}", "expect:m17a_cv_n=5"),
    ("07-chats-twenty", "Chats, twenty conversations (maximum)", "after", f"{TWENTY} {CHATS}", "expect:m17a_cv_n=20"),
    ("08-chats-unread", "Chats filtered: unread", "after", f"{MIX} {CHATS} 0", "expect:m17a_cv_filter=unread"),
    ("09-chats-filter-empty", "Chats filtered, nothing matches", "after", f"{MIX} {CHATS} 0 0",
     "expect:m17a_cv_n=0 expect:m17a_cv_filter=failed"),
    ("10-chat-mixed", "Chat, Hebrew and English", "after", f"{MIX} {CHATS} down ok",
     "expect:screen=m17a-chat expect:m17a_unread=2"),
    ("11-chat-failed", "Chat with a failed message", "after", f"{FAILED} {CHATS} ok", "expect:m17a_cv_ds=FAILED"),
    ("12-chat-queued", "Chat with a queued message", "after", f"{PENDING} {CHATS} ok", "expect:m17a_cv_ds=QUEUED"),
    ("13-info-incoming", "Message information, received", "after", f"{MIX} {CHATS} down ok up ok",
     "expect:screen=m17a-minfo expect:shows=not_recorded"),
    ("14-info-uncertain", "Message information: delivery unknown", "after", f"{UNCERTAIN} {CHATS} ok ok",
     "expect:m17a_cv_ds=UNCERTAIN"),
    ("15-info-no-time", "Message information: time not recorded", "after", f"{NOTIME} {CHATS} ok ok", ""),
    ("16-info-long", "Message information: long mixed text", "after", f"{LONG_HE} {CHATS} ok ok", ""),
    ("17-message-actions", "Message actions", "after", f"{MIX} {CHATS} down ok up ctx", "expect:screen=m17a-mact"),
    ("18-chat-menu", "Chat menu", "after", f"{MIX} {CHATS} down ctx", "expect:screen=m17a-cact"),
    ("19-confirm-delete", "Delete a chat: the confirmation", "after",
     f"{MIX} {CHATS} down ctx down down down down down ok", "expect:screen=m17a-confirm"),
    ("20-search", "Search results for 08", "after", f"{MIX} {CHATS} {menu_row(5, 1)} long:0 long:8 ok",
     "expect:screen=m17a-search"),
    ("21-quick-replies", "Quick replies (a favorite first)", "after",
     f"{QPARTIAL} {CHATS} {menu_row(0, 4)} down ok down down ok back", "expect:screen=m17a-qr expect:m17a_cv_qfav=1"),
    ("22-quick-preview", "Quick reply preview", "after", f"{CHATS} {menu_row(0, 4)} ok", "expect:screen=m17a-qprev"),
    ("23-draft", "A draft kept in the list", "after",
     "m17apps:msg,4X1ABC,Hi " + f"{CHATS} ok ctx ok long:5 long:5 ok back back", "expect:m17a_cv_draft=yes"),
    ("24-delivered", "Delivered: the receipt arrived", "after", f"{DELIVERED} {CHATS} ok", "expect:m17a_cv_ds=DELIVERED"),
]

# ---- assertion flows: every one also checks that no UI action sent anything (m17a_sends unchanged) ----
FLOWS = [
    ("open-chats", f"{MIX} {CHATS}", "expect:screen=m17a-chats expect:m17a_cv_n=4 expect:m17a_cv_first=ALL"),
    ("names", f"{MIX} {CHATS}", "expect:shows=Paddy"),
    ("filters", f"{MIX} {CHATS} 0 expect:m17a_cv_filter=unread expect:m17a_cv_n=3 0 expect:m17a_cv_n=0 "
                "expect:shows=No_chats 0 expect:m17a_cv_filter=favorite 0", "expect:m17a_cv_filter=all expect:m17a_cv_n=4"),
    ("open-marks-read", f"{MIX} {CHATS} down ok", "expect:screen=m17a-chat expect:m17a_unread=2 expect:m17a_cv_peer=4X1ABC"),
    ("mark-unread", f"{MIX} {CHATS} down ok up ctx down down down down ok", "expect:m17a_unread=3 expect:screen=m17a-chats"),
    ("favorite-chat", f"{MIX} {CHATS} down ctx down down down down ok",
     "expect:m17a_cv_favpeers=1 expect:m17a_cv_first=4X1ABC"),
    ("favorite-message", f"{MIX} {CHATS} down ok up ctx down down down ok", "expect:m17a_cv_favmsgs=1"),
    ("delete-cancel", f"{MIX} {CHATS} down ctx down down down down down ok ok", "expect:screen=m17a-cact expect:m17a_inbox=3"),
    ("delete-chat", f"{MIX} {CHATS} down ctx down down down down down ok down ok",
     "expect:screen=m17a-chats expect:m17a_cv_n=3 expect:m17a_inbox=2"),
    ("delete-message", f"{MIX} {CHATS} down ok up ctx down down down down down down down ok down ok",
     "expect:m17a_inbox=2 expect:screen=m17a-chat"),
    ("clear-read", f"{MIX} {CHATS} down ok back {menu_row(6, 3)} down ok", "expect:m17a_inbox=2 expect:screen=m17a-chats"),
    ("clear-read-nothing", f"{MIX} {CHATS} {menu_row(5, 3)} down ok", "expect:m17a_inbox=3"),
    ("search", f"{MIX} {CHATS} {menu_row(5, 1)} long:0 long:8 ok", "expect:screen=m17a-search expect:shows=Meeting"),
    ("search-none", f"{MIX} {CHATS} {menu_row(5, 1)} long:9 long:9 ok", "expect:screen=m17a-search expect:shows=No_message"),
    ("search-open", f"{MIX} {CHATS} {menu_row(5, 1)} long:0 long:8 ok ok", "expect:screen=m17a-minfo"),
    ("quick-full", f"{CHATS} {menu_row(0, 4)} expect:m17a_quick_used=8" + " down" * 18 + " ok",
     "expect:m17a_quick_used=8 expect:toast=*"),
    ("quick-delete-cancel", f"{CHATS} {menu_row(0, 4)} ok down down down ok ok", "expect:m17a_quick_used=8"),
    ("quick-delete", f"{CHATS} {menu_row(0, 4)} ok down down down ok down ok", "expect:m17a_quick_used=7"),
    ("quick-add", f"{QPARTIAL} {CHATS} {menu_row(0, 4)}" + " down" * 16 + " ok expect:screen=m17a-input long:1 long:2 ok",
     "expect:m17a_quick_used=7 expect:screen=m17a-qr"),
    ("quick-favorite", f"{QPARTIAL} {CHATS} {menu_row(0, 4)} down ok down down ok", "expect:m17a_cv_qfav=1"),
    ("quick-use-needs-send", f"{CHATS} {menu_row(0, 4)} ok ok", "expect:screen=m17a-write"),
    ("quick-edit", f"{CHATS} {menu_row(0, 4)} ok down ok", "expect:screen=m17a-input"),
    ("draft-kept", "m17apps:msg,4X1ABC,Hi " + f"{CHATS} ok ctx ok long:5 long:5 ok back back back back {CHATS}",
     "expect:m17a_cv_draft=yes expect:shows=Draft"),
    ("reply-back-to-chat", f"{MIX} {CHATS} down ok up ctx ok expect:screen=m17a-input back back", "expect:screen=m17a-chat"),
    ("state-queued", f"{PENDING}", "expect:m17a_cv_ds=QUEUED"),
    ("state-transmitting", f"{PENDING} datatx", "expect:m17a_cv_ds=TRANSMITTING"),
    ("state-sent", "m17apps:send,4X1ABC,x wait:300", "expect:m17a_cv_ds=SENT"),
    ("state-uncertain", UNCERTAIN, "expect:m17a_cv_ds=UNCERTAIN"),
    ("state-broadcast-stays-sent", "m17apps:send,ALL,x wait:300 m17apps:clock,600", "expect:m17a_cv_ds=SENT"),
    ("state-failed", FAILED, "expect:m17a_cv_ds=FAILED"),
    ("state-restart", "m17apps:send,4X1ABC,x wait:300 m17apps:notime,sent", "expect:m17a_cv_ds=UNCERTAIN"),
    ("state-delivered", DELIVERED, "expect:m17a_cv_ds=DELIVERED"),
    ("state-voice-queued", "m17apps:voice,4X1ABC,x wait:300", "expect:m17a_cv_ds=QUEUED"),
    ("resend-is-explicit", f"{FAILED} {CHATS} ok ctx", "expect:screen=m17a-mact"),
    ("legacy-classic-list", f"{MIX} {CHATS} {menu_row(5, 5)}", "expect:screen=m17a-conv"),
    ("legacy-messages-rows", f"{MIX} {MSGS} ok", "expect:screen=m17a-input"),
    # Hebrew and right-to-left texts (RTL_VALIDATION.md): the chat and the information page, layout-checked in EN and HE
    ("rtl-numbers", f"m17apps:msg,4X1ABC,נפגשים_ב-08:30_בשער_3,_קומה_2 {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
    ("rtl-parentheses", f"m17apps:msg,4X1ABC,(גבעה_3)_ליד_הגשר_[צפון] {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
    ("rtl-english-first", f"m17apps:msg,4X1ABC,OK_קיבלתי,_thanks {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
    ("rtl-punctuation-first", f"m17apps:msg,4X1ABC,...בדרך!_עוד_5_דקות? {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
    ("rtl-callsign-inside", f"m17apps:msg,4X1ABC,שלח_ל-4X1ABC_את_המיקום {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
    ("rtl-final-letters", f"m17apps:msg,4X1ABC,שלום_ומזל_טוב_לכולם_ץ_ך_ף {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
    ("rtl-unsupported", f"m17apps:msg,4X1ABC,👍_תודה_✓ {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
    ("rtl-hebrew-only-long", f"m17apps:msg,4X1ABC,הודעה_ארוכה_בעברית_שממלאת_את_הבועה {CHATS} ok expect:m17a_layout=0 ok", "expect:screen=m17a-minfo"),
]
# Phase 19B flows (docs/phase19b/TEST_RESULTS.md): received broadcasts, destinations, the unknown station, Hebrew
# search, quick reply order and duplicate, the voice message concept. Same rules: no UI action may send anything
B2 = "m17apps:bmsg,4X1ABC,Net_check_at_20:00 m17apps:bsms,4Z5XYZ,Copy_all"
HE_SHALOM = "8 8 8 5 5 5 5 3 3 3 6 ok ok"     # ש ל ו מ on layout A, typed without the final form
FLOWS += [
    ("19b-bcast-everyone", f"{B2} {CHATS}", "expect:m17a_cv_n=1 expect:m17a_cv_first=ALL expect:m17a_unread=2"),
    ("19b-bcast-row-sender", f"{B2} {CHATS}", "expect:shows=4Z5XYZ"),
    ("19b-bcast-chat", f"{B2} {CHATS} ok", "expect:screen=m17a-chat expect:m17a_cv_peer=ALL expect:m17a_unread=0"),
    ("19b-bcast-chat-senders", f"{B2} {CHATS} ok", "expect:shows=4X1ABC expect:shows=4Z5XYZ"),
    ("19b-bcast-info", f"{B2} {CHATS} ok ok", "expect:screen=m17a-minfo expect:shows=everyone_(broadcast)"),
    ("19b-direct-info", f"m17apps:msg,4X1ABC,Hi {CHATS} ok ok", "expect:shows=this_radio"),
    ("19b-direct-and-bcast-split", f"m17apps:msg,4X1ABC,direct m17apps:bmsg,4X1ABC,to_all {CHATS}", "expect:m17a_cv_n=2"),
    ("19b-own-bcast-joins", f"{B2} m17apps:send,ALL,Copy wait:300 {CHATS}", "expect:m17a_cv_n=1 expect:m17a_cv_first=ALL"),
    ("19b-nodst", f"m17apps:bmsg,4X1ABC,x m17apps:nodst {CHATS}", "expect:m17a_cv_first=4X1ABC"),
    ("19b-nodst-info", f"m17apps:bmsg,4X1ABC,x m17apps:nodst {CHATS} ok ok", "expect:shows=not_recorded"),
    ("19b-restart-keeps-dst", f"m17apps:bmsg,4Z5XYZ,x m17apps:msg,4Z5XYZ,y m17apps:restart {CHATS}",
     "expect:m17a_cv_n=2 expect:m17a_inbox=2"),  # one station, two routes: still two after a restart
    ("19b-restart-info", f"m17apps:msg,4Z5XYZ,y m17apps:restart {CHATS} ok ok", "expect:shows=one_station_(direct)"),
    ("19b-other-dst", f"m17apps:nocall m17apps:omsg,4X1ABC,z {CHATS} ok ok", "expect:shows=another_station"),
    ("19b-unknown-sender", f"m17apps:msg,0,anon {CHATS}", "expect:m17a_cv_n=1 expect:shows=Unknown_station"),
    ("19b-unknown-no-reply", f"m17apps:msg,0,anon {CHATS} ok ctx ok", "expect:screen=m17a-minfo"),
    ("19b-bcast-reply-label", f"m17apps:bmsg,4X1ABC,x {CHATS} ok ctx", "expect:shows=Reply_to_the_sender_only"),
    ("19b-search-final-letter", f"m17apps:msg,4X1ABC,שלום_לכולם {CHATS} {menu_row(6, 1)} {HE_SHALOM}",
     "expect:screen=m17a-search expect:m17a_cv_sr=1"),
    ("19b-search-final-none", f"m17apps:msg,4X1ABC,שלוש_לכולם {CHATS} {menu_row(6, 1)} {HE_SHALOM}",
     "expect:screen=m17a-search expect:m17a_cv_sr=0"),
    ("19b-search-reads-nothing", f"{MIX} {CHATS} {menu_row(5, 1)} long:0 long:8 ok", "expect:m17a_unread=3"),
    ("19b-quick-duplicate", f"{QPARTIAL} {CHATS} {menu_row(0, 4)} ok down down down down ok",
     "expect:m17a_quick_used=7 expect:screen=m17a-qprev expect:m17a_cv_qrow=1"),
    ("19b-quick-down", f"{CHATS} {menu_row(0, 4)} ok" + " down" * 6 + " ok", "expect:m17a_cv_qrow=1 expect:m17a_quick_used=8"),
    ("19b-quick-up-first", f"{CHATS} {menu_row(0, 4)} ok" + " down" * 5 + " ok", "expect:m17a_cv_qrow=0 expect:toast=*"),
    ("19b-quick-down-up", f"{CHATS} {menu_row(0, 4)} ok" + " down" * 6 + " ok up ok", "expect:m17a_cv_qrow=0"),
    ("19b-quick-use-no-send", f"{CHATS} {menu_row(0, 4)} ok ok back", "expect:m17a_sends=0"),
    ("19b-detail-chars", f"m17apps:msg,4X1ABC,שלום {CHATS} ok ok", "expect:shows=4_characters"),
    ("19b-voice-open", f"{CHATS} {menu_row(0, 6)}", "expect:screen=m17a-vconcept expect:m17a_cv_vplay=none"),
    ("19b-voice-play-stop", f"{CHATS} {menu_row(0, 6)} ok expect:m17a_cv_vplay=0 ok", "expect:m17a_cv_vplay=none"),
    ("19b-voice-unavailable", f"{CHATS} {menu_row(0, 6)} down down down ok", "expect:m17a_cv_vplay=none expect:toast=*"),
    ("19b-voice-codec", f"{CHATS} {menu_row(0, 6)} down down down down ok", "expect:m17a_cv_vplay=none expect:toast=*"),
    ("19b-voice-incomplete-plays", f"{CHATS} {menu_row(0, 6)} down down ok", "expect:m17a_cv_vplay=2"),
]
# ---- Phase 19B gallery: (id, title, kind, before, script, checks). kind: "impl" (implemented, the radio's UI code) or
# "concept" (the voice message concept: simulator only, synthetic metadata, no audio). before: also captured with the
# Phase 19A simulator built from develop (--before-tree), for a before/after pair ----
HE_CHAT = ("m17apps:msg,4X1ABC,שלום,_מה_שלומך? m17apps:send,4X1ABC,הכול_בסדר,_תודה wait:300 "
           "m17apps:msg,4X1ABC,נתראה_ב-20:00_ליד_השער")
QHE = " ".join(f"m17apps:quick,{i},{t}" for i, t in enumerate((
    "קיבלתי", "תודה", "אני_בדרך", "תתקשר_אליי", "הכול_בסדר", "אני_זמין", "אני_לא_זמין", "הודעה_התקבלה")))
QEN = " ".join(f"m17apps:quick,{i},{t}" for i, t in enumerate((
    "Received", "Thank_you", "On_my_way", "Please_call_me", "All_is_well", "I_am_available", "Not_available",
    "Message_received")))
FULL = " ".join(f"m17apps:msg,4X{i:02d}AB,msg_{i}_הודעה" for i in range(1, 16))
GALLERY19B = [
    ("01-list-everyone", "Chats: broadcasts grouped in Everyone", "impl", True, f"{MIX} {B2} {CHATS}",
     "expect:m17a_cv_first=ALL"),
    ("02-list-bcast-sender", "Everyone row shows the last sender", "impl", True, f"{B2} {CHATS}", "expect:m17a_cv_n=1"),
    ("03-everyone-chat", "Everyone chat: each message keeps its sender", "impl", True,
     f"{B2} m17apps:send,ALL,Copy wait:300 {CHATS} ok", "expect:m17a_cv_peer=ALL"),
    ("04-direct-chat", "Direct chat with one station", "impl", True,
     f"m17apps:msg,4X1ABC,Radio_check m17apps:send,4X1ABC,Loud_and_clear wait:300 {CHATS} ok",
     "expect:m17a_cv_peer=4X1ABC"),
    ("05-info-broadcast", "Message information: to everyone (broadcast)", "impl", True, f"{B2} {CHATS} ok ok",
     "expect:screen=m17a-minfo"),
    ("06-info-direct", "Message information: to this radio, with the character count", "impl", True,
     f"m17apps:msg,4X1ABC,שלום {CHATS} ok ok", "expect:screen=m17a-minfo"),
    ("07-info-not-recorded", "Message information: destination not recorded (older record)", "impl", False,
     f"m17apps:bmsg,4X1ABC,Saved_by_an_older_build m17apps:nodst {CHATS} ok ok", "expect:screen=m17a-minfo"),
    ("08-info-after-restart", "Message information after a restart", "impl", True,
     f"m17apps:msg,4Z5XYZ,Before_the_restart m17apps:restart {CHATS} ok ok", "expect:screen=m17a-minfo"),
    ("09-bcast-reply-sender", "Broadcast actions: reply to the sender only", "impl", True, f"{B2} {CHATS} ok ctx",
     "expect:screen=m17a-mact"),
    ("10-unknown-sender", "Unknown sender: its own conversation", "impl", True, f"m17apps:msg,0,anon {CHATS}",
     "expect:m17a_cv_n=1"),
    ("11-unknown-actions", "Unknown sender: no reply offered", "impl", True, f"m17apps:msg,0,anon {CHATS} ok ctx",
     "expect:screen=m17a-mact"),
    ("12-hebrew-chat", "Hebrew conversation", "impl", True, f"{HE_CHAT} {CHATS} ok", "expect:screen=m17a-chat"),
    ("13-search-final", "Search: שלום typed without the final mem finds שלום", "impl", True,
     f"m17apps:msg,4X1ABC,שלום_לכולם {CHATS} {menu_row(6, 1)} {HE_SHALOM}", "expect:screen=m17a-search"),
    ("14-search-digits", "Search for numbers (08)", "impl", True, f"{MIX} {CHATS} {menu_row(5, 1)} long:0 long:8 ok",
     "expect:screen=m17a-search"),
    ("15-search-en", "Search, English (layout ABC)", "impl", False,
     f"{MIX} {CHATS} {menu_row(5, 1)} ctx 6 6 3 3 8 ok ok", "expect:screen=m17a-search"),
    ("16-search-input-mixed", "Search editor: Hebrew letters and digits", "impl", False,
     f"{MIX} {CHATS} {menu_row(5, 1)} 8 8 8 5 5 5 5 long:2 long:0", "expect:screen=m17a-input"),
    ("17-unread", "Chats filtered: unread", "impl", True, f"{MIX} {B2} {CHATS} 0", "expect:m17a_cv_filter=unread"),
    ("18-favorite", "A favorite conversation first", "impl", True,
     f"{MIX} {CHATS} down ctx down down down down ok", ""),
    ("19-draft", "A draft kept in the list", "impl", True,
     "m17apps:msg,4X1ABC,Hi " + f"{CHATS} ok ctx ok long:5 long:5 ok back back", "expect:m17a_cv_draft=yes"),
    ("20-quick-he", "Quick replies: the Hebrew set", "impl", True, f"{QHE} {CHATS} {menu_row(0, 4)}",
     "expect:screen=m17a-qr"),
    ("21-quick-en", "Quick replies: the English set", "impl", True, f"{QEN} {CHATS} {menu_row(0, 4)}",
     "expect:screen=m17a-qr"),
    ("22-quick-preview", "Quick reply preview: duplicate, move up, move down", "impl", True,
     f"{QHE} {CHATS} {menu_row(0, 4)} ok", "expect:screen=m17a-qprev"),
    ("23-quick-duplicated", "Quick reply duplicated below the original", "impl", False,
     f"{QPARTIAL} {CHATS} {menu_row(0, 4)} ok down down down down ok", "expect:m17a_cv_qrow=1"),
    ("24-quick-moved", "Quick reply moved down", "impl", False,
     f"{QHE} {CHATS} {menu_row(0, 4)} ok" + " down" * 6 + " ok", "expect:m17a_cv_qrow=1"),
    ("25-quick-edit", "Quick reply: edit it into a message (nothing is sent)", "impl", True,
     f"{QHE} {CHATS} {menu_row(0, 4)} ok down ok", "expect:screen=m17a-input"),
    ("26-quick-delete", "Quick reply: delete asks first", "impl", True,
     f"{QHE} {CHATS} {menu_row(0, 4)} ok down down down ok", "expect:screen=m17a-confirm"),
    ("27-chat-delete", "Delete a chat: the confirmation", "impl", True,
     f"{MIX} {CHATS} down ctx down down down down down ok", "expect:screen=m17a-confirm"),
    ("28-empty", "Chats, empty", "impl", True, CHATS, "expect:m17a_cv_n=0"),
    ("29-full", "Full inbox (12 received; the oldest dropped)", "impl", True, f"{FULL} {CHATS}", "expect:m17a_inbox=12"),
    ("30-failed", "A failed message", "impl", True, f"{FAILED} {CHATS} ok", "expect:m17a_cv_ds=FAILED"),
    ("31-uncertain", "Delivery unknown (no receipt in time)", "impl", True, f"{UNCERTAIN} {CHATS} ok ok",
     "expect:m17a_cv_ds=UNCERTAIN"),
    ("32-no-time", "Missing timestamp", "impl", True, f"{NOTIME} {CHATS} ok ok", ""),
    ("33-voice-list", "CONCEPT: voice messages (synthetic, no audio)", "concept", False, f"{CHATS} {menu_row(0, 6)}",
     "expect:screen=m17a-vconcept"),
    ("34-voice-playing", "CONCEPT: playing (a simulated position)", "concept", False,
     f"{CHATS} {menu_row(0, 6)} ok", "expect:m17a_cv_vplay=0"),
    ("35-voice-codec", "CONCEPT: unsupported codec", "concept", False,
     f"{CHATS} {menu_row(0, 6)} down down down down ok", "expect:toast=*"),
]
THEMES19B = [("01-list-everyone", f"{MIX} {B2} {CHATS}"), ("12-hebrew-chat", f"{HE_CHAT} {CHATS} ok"),
             ("05-info-broadcast", f"{B2} {CHATS} ok ok")]


# the packet sends each flow's own setup makes (the UI may add none). A voice-route message makes none: it waits for
# the operator's next 1600 PTT
def setup_sends(script: str) -> int:
    return len(re.findall(r"m17apps:send,", script))

LAYOUT_SCREENS = [s for s in GALLERY if s[2] == "after"]


def sh(cmd, cwd, env=None, timeout=300):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, errors="replace", timeout=timeout)


def host_dir(tree: str) -> pathlib.Path:
    h = pathlib.Path(tree).resolve() / "tests" / "host"
    if not (h / "sim" / "m17l_apps_sim.c").exists() or "m17a_chats_expect" not in (h / "sim" / "m17l_apps_sim.c").read_text():
        sys.exit(f"{h}: not a RadioFoundry tree with overlay 0900 applied (run firmware/scripts/build_profiles.sh)")
    return h


def build(host: pathlib.Path, v2: bool) -> pathlib.Path:
    """The simulator with the lean profile's switches; before (v2 off) or after. Synced sources first"""
    sync = ROOT / "firmware" / "scripts" / "sync_tree.sh"
    r = sh(["sh", str(sync), str(host.parent.parent)], ROOT)
    if r.returncode != 0:
        sys.exit(r.stderr)
    r = sh(["make", "-s", "-B", "m17lReasonsHe", f"M17L_DM32={LEAN} {CONCEPT if v2 else ''}", "M17L_CONTACTS=1",
            f"M17L_MSG_V2={1 if v2 else 0}"], host, timeout=900)
    if r.returncode != 0:
        sys.exit(f"simulator build failed\n{r.stderr[-3000:]}")
    exe = host / ("sim-19a-after" if v2 else "sim-19a-before")
    (host / "m17lReasonsHe").replace(exe)
    return exe


def run(exe, script, lang="en", out=None):
    env = {**os.environ, "UI_LANG": lang}
    cmd = [str(exe), "--geom", "240x320", "--scale", "1"]
    if out:
        cmd += ["--out", str(out)]
    r = sh(cmd + ["--script", script], exe.parent, env)
    text = (r.stdout + r.stderr).strip()
    return r.returncode == 0, "\n".join(l for l in text.splitlines() if not l.startswith("presses"))


def cmd_flows(a) -> int:
    host = host_dir(a.tree)
    exe = build(host, True)
    fails = 0
    for lang in ("en", "he"):
        for fid, script, checks in FLOWS:
            if lang == "he" and ("shows=" in checks or "shows=" in script):
                continue    # English texts asserted: the Hebrew run checks the state keys only (below)
            full = f"{script} {checks} expect:m17a_sends={setup_sends(script)} expect:m17a_layout=0"
            ok, msg = run(exe, full, lang)
            print(f"{'PASS' if ok else 'FAIL'} {lang} {fid}" + ("" if ok else f"\n    {msg}"))
            fails += not ok
    print(f"# flows: {fails} failed")
    return 1 if fails else 0


def cmd_list(a) -> int:
    for k, (t, _) in SCENARIOS.items():
        print(f"{k:16s} {t}")
    return 0


def cmd_demo(a) -> int:
    if a.scenario not in SCENARIOS:
        print(f"unknown scenario {a.scenario}; messenger_sim.py list")
        return 2
    host = host_dir(a.tree)
    exe = build(host, True)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    title, script = SCENARIOS[a.scenario]
    png = out / f"{a.scenario}-{a.lang}.png"
    ok, msg = run(exe, script, a.lang, png)
    print(f"{title}: {png} (SIMULATION, synthetic data)" + ("" if ok else f"\n{msg}"))
    return 0 if ok else 1


def concept_images(out: pathlib.Path) -> list[dict]:
    """Design concepts A and C (not implemented), drawn with PIL for DESIGN_COMPARISON.md. Marked as concepts on the
    image itself, English text only: PIL does no bidi, so no Hebrew is faked here"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return []
    font = None
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/consola.ttf"):
        if os.path.exists(p):
            font = ImageFont.truetype(p, 13)
            break
    font = font or ImageFont.load_default()
    rows = [("Everyone", "Net check at 20:00", "sent"), ("4X1ABC", "On my way", "1"), ("4Z5XYZ", "Meeting at 08:30", "1"),
            ("Paddy MM9PDY", "Hello from Paddy", "1"), ("4X5EEE", "Copy", "failed")]
    res = []
    for cid, name in (("A", "single-line rows"), ("C", "focused row expands")):
        im = Image.new("RGB", (240, 320), (0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 239, 17], fill=(40, 40, 40))
        d.text((4, 2), "Chats", font=font, fill=(255, 255, 255))
        y = 22
        for i, (who, prev, st) in enumerate(rows):
            focus = i == 1
            if cid == "A":
                h = 20
                if focus:
                    d.rectangle([0, y, 239, y + h - 1], fill=(30, 90, 200))
                d.text((4, y + 3), f"{who[:9]:9s} {prev[:14]}", font=font, fill=(255, 255, 255))
                d.text((200, y + 3), st[:5], font=font, fill=(255, 200, 0) if st == "failed" else (160, 160, 160))
            else:
                h = 54 if focus else 20
                if focus:
                    d.rectangle([0, y, 239, y + h - 1], fill=(30, 90, 200))
                    d.text((4, y + 3), who, font=font, fill=(255, 255, 255))
                    d.text((4, y + 19), prev + " (and the next line)", font=font, fill=(255, 255, 255))
                    d.text((4, y + 35), "1s  unread 1", font=font, fill=(220, 220, 220))
                else:
                    d.text((4, y + 3), f"{who[:12]}", font=font, fill=(255, 255, 255))
                    d.text((200, y + 3), st[:5], font=font, fill=(160, 160, 160))
            y += h + 2
        d.rectangle([0, 286, 239, 319], fill=(120, 0, 0))
        d.text((4, 288), f"CONCEPT {cid}: NOT IMPLEMENTED", font=font, fill=(255, 255, 255))
        d.text((4, 303), "drawn with PIL, not the radio UI", font=font, fill=(255, 255, 255))
        p = out / f"concept-{cid}.png"
        im.save(p)
        res.append({"id": cid, "name": name, "file": p.name, "implemented": False})
    return res


def cmd_gallery(a) -> int:
    host = host_dir(a.tree)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    commit = a.commit or sh(["git", "rev-parse", "--short", "HEAD"], ROOT).stdout.strip()
    exes = {"before": build(host, False), "after": build(host, True)}
    results, fails = [], 0
    for sid, title, which, script, checks in GALLERY:
        for lang in ("en", "he"):
            png = out / lang / f"{sid}.png"
            png.parent.mkdir(exist_ok=True)
            c = checks if lang == "en" else " ".join(x for x in checks.split() if "shows=" not in x)
            lay = " expect:m17a_layout=0" if which == "after" else ""
            ok, msg = run(exes[which], f"{script} {c}{lay}".strip(), lang, png)
            fails += not ok
            results.append({"id": sid, "title": title, "build": which, "lang": lang, "script": script,
                            "checks": c + lay, "ok": ok, "message": msg, "file": f"{lang}/{sid}.png"})
            print(f"{'ok  ' if ok else 'FAIL'} {lang} {sid}" + ("" if ok else f": {msg}"))
    for theme in ("light", "high_contrast"):
        for sid, script in (("06-chats-five", f"{FIVE} {CHATS}"), ("10-chat-mixed", f"{MIX} {CHATS} down ok")):
            png = out / "themes" / f"{theme}-{sid}.png"
            png.parent.mkdir(exist_ok=True)
            ok, msg = run(exes["after"], f"theme:{theme} {script} expect:m17a_layout=0", "he", png)
            fails += not ok
            results.append({"id": f"{theme}-{sid}", "title": f"{sid} ({theme} theme, Hebrew)", "build": "after",
                            "lang": "he", "script": script, "checks": "expect:m17a_layout=0", "ok": ok, "message": msg,
                            "file": f"themes/{theme}-{sid}.png"})
    concepts = concept_images(out)
    (out / "results.json").write_text(json.dumps({"label": "SIMULATION", "commit": commit, "profile": "m17link-lean switches",
                                                  "screens": results, "concepts": concepts}, ensure_ascii=False, indent=1))
    write_html(out, results, concepts, commit)
    write_pdf(out, results)
    print(f"# gallery: {len(results)} screens, {fails} failed; {out / 'index.html'}")
    return 1 if fails else 0


def write_html(out, results, concepts, commit):
    e = html.escape
    cards = []
    for r in results:
        badge = "BEFORE" if r["build"] == "before" else "Phase 19A"
        cards.append(f'<figure class="{"bad" if not r["ok"] else ""}"><img src="{e(r["file"])}" width="240" height="320" '
                     f'alt="{e(r["title"])}"><figcaption><b>{e(r["id"])}</b> {e(r["lang"].upper())} <i>{badge}</i><br>'
                     f'{e(r["title"])}<br><small>{"checks passed" if r["ok"] else "CHECK FAILED"}</small></figcaption></figure>')
    con = "".join(f'<figure class="concept"><img src="{e(c["file"])}" width="240" height="320" alt="concept {c["id"]}">'
                  f'<figcaption><b>Concept {c["id"]}</b>: {e(c["name"])}<br><small>NOT IMPLEMENTED: drawn with PIL, '
                  f'not the radio UI</small></figcaption></figure>' for c in concepts)
    (out / "index.html").write_text(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Phase 19A messenger gallery (SIMULATION)</title>
<style>body{{font:14px sans-serif;margin:16px;background:#f4f4f4}}figure{{display:inline-block;margin:6px;padding:6px;
background:#fff;border:1px solid #ccc;vertical-align:top;width:244px}}figure.bad{{border:3px solid #c00}}
figure.concept{{border:3px dashed #a00}}img{{image-rendering:pixelated;border:1px solid #888}}small{{color:#555}}</style>
<h1>Phase 19A messenger: simulator screens</h1>
<p><b>SIMULATION.</b> Every screen below is a capture of the radio's own UI code (core/m17link/m17link_ui.c, overlay
0900) built for RadioFoundry's host simulator with the m17link-lean profile's switches, at 240x320, driven by scripted
keys on synthetic messages. None is a photograph of a radio, and none is hardware verified. Source commit {e(commit)}.
Screens marked BEFORE are built with the Phase 19A screens off (the Phase 16.2 messenger).
Data: <a href="results.json">results.json</a> (scripts and checks).</p>
<h2>Screens</h2>{''.join(cards)}
<h2>Design concepts that were not implemented</h2><p>Evaluated in docs/phase19a/DESIGN_COMPARISON.md. Concept B is the
implemented design (the screens above).</p>{con}
</html>
""", encoding="utf-8")


def write_pdf(out, results):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return
    pages, per = [], 6
    ims = [r for r in results]
    for i in range(0, len(ims), per):
        page = Image.new("RGB", (3 * 260 + 20, 2 * 360 + 40), "white")
        d = ImageDraw.Draw(page)
        d.text((10, 8), "Phase 19A messenger, SIMULATION (host simulator, synthetic data)", fill="black")
        for j, r in enumerate(ims[i:i + per]):
            x, y = 10 + (j % 3) * 260, 30 + (j // 3) * 360
            page.paste(Image.open(out / r["file"]).convert("RGB"), (x, y))
            d.text((x, y + 324), f"{r['id']} {r['lang']} {'BEFORE' if r['build'] == 'before' else ''}", fill="black")
        pages.append(page)
    if pages:
        pages[0].save(out / "gallery.pdf", save_all=True, append_images=pages[1:])


def build_before(tree: pathlib.Path) -> pathlib.Path:
    """The Phase 19A simulator (develop's sources and overlays 0001-0900, with this phase's simulator commands) for
    the before/after pairs. tree: a RadioFoundry tree prepared that way (docs/phase19b/TEST_RESULTS.md, gallery)"""
    host = tree / "tests" / "host"
    exe = host / "sim-19a-develop"
    if not exe.exists():
        r = sh(["make", "-s", "-B", "m17lReasonsHe", f"M17L_DM32={LEAN}", "M17L_CONTACTS=1", "M17L_MSG_V2=1"], host,
               timeout=900)
        if r.returncode != 0:
            sys.exit(f"before simulator build failed\n{r.stderr[-3000:]}")
        (host / "m17lReasonsHe").replace(exe)
    return exe


def cmd_gallery19b(a) -> int:
    host = host_dir(a.tree)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    commit = a.commit or sh(["git", "rev-parse", "--short", "HEAD"], ROOT).stdout.strip()
    after = build(host, True)
    before = build_before(pathlib.Path(a.before_tree)) if a.before_tree else None
    results, fails = [], 0
    for sid, title, kind, has_before, script, checks in GALLERY19B:
        for lang in ("en", "he"):
            c = checks if lang == "en" else " ".join(x for x in checks.split() if "shows=" not in x)
            png = out / lang / f"{sid}.png"
            png.parent.mkdir(exist_ok=True)
            # the keypad editor (Phase 16.2) draws one glyph per cell and its cursor bar touches the glyph next to it,
            # which the layout check reports: not applied on editor screens, inspected by eye (KNOWN_ISSUES K-19B-3)
            lay = "" if "m17a-input" in checks else " expect:m17a_layout=0"
            full = f"{script} {c} expect:m17a_sends={setup_sends(script)}{lay}".strip()
            ok, msg = run(after, full, lang, png)
            fails += not ok
            r = {"id": sid, "title": title, "kind": kind, "lang": lang, "script": script, "checks": full, "ok": ok,
                 "layout_check": "applied" if lay else "not applied (editor, K-19B-3)",
                 "message": msg, "file": f"{lang}/{sid}.png"}
            if has_before and before is not None:
                bpng = out / "before" / lang / f"{sid}.png"
                bpng.parent.mkdir(parents=True, exist_ok=True)
                bok, bmsg = run(before, script, lang, bpng)
                r["before"] = f"before/{lang}/{sid}.png" if bok else None
                r["before_message"] = bmsg
            results.append(r)
            print(f"{'ok  ' if ok else 'FAIL'} {lang} {sid}" + ("" if ok else f": {msg}"))
    for sid, script in THEMES19B:
        png = out / "themes" / f"light-{sid}.png"
        png.parent.mkdir(exist_ok=True)
        ok, msg = run(after, f"theme:light {script} expect:m17a_layout=0", "he", png)
        fails += not ok
        results.append({"id": f"light-{sid}", "title": f"{sid}, light theme (Hebrew)", "kind": "impl", "lang": "he",
                        "script": script, "checks": "expect:m17a_layout=0", "ok": ok, "message": msg,
                        "file": f"themes/light-{sid}.png"})
    (out / "results.json").write_text(json.dumps({"label": "SIMULATION", "commit": commit, "profile":
                                                  "m17link-lean switches with Messenger V2 on (simulator only)",
                                                  "before": "Phase 19A, develop" if before else None,
                                                  "screens": results}, ensure_ascii=False, indent=1))
    write_html19b(out, results, commit)
    write_pdf19b(out, results)
    print(f"# gallery 19B: {len(results)} screens, {fails} failed; {out / 'index.html'}")
    return 1 if fails else 0


def write_html19b(out, results, commit):
    e = html.escape
    def fig(src, cap, cls=""):
        return (f'<figure class="{cls}"><img src="{e(src)}" width="240" height="320" alt="{e(cap)}">'
                f'<figcaption>{cap}</figcaption></figure>')
    rows = []
    for r in results:
        tag = ('<span class="c">CONCEPT: simulator only, synthetic data, no audio</span>' if r["kind"] == "concept"
               else '<span class="i">IMPLEMENTED (radio UI code)</span>')
        cap = (f'<b>{e(r["id"])}</b> {e(r["lang"].upper())}<br>{e(r["title"])}<br>{tag}<br>'
               f'<small>{"checks passed" if r["ok"] else "CHECK FAILED"}'
               f'{"" if r.get("layout_check", "applied") == "applied" else "; layout check not applied (K-19B-3)"}</small>')
        cells = ""
        if r.get("before"):
            cells += fig(r["before"], f'<b>BEFORE</b> (Phase 19A, develop)<br>{e(r["title"])}', "before")
        cells += fig(r["file"], cap, ("concept " if r["kind"] == "concept" else "") + ("" if r["ok"] else "bad"))
        rows.append(f'<div class="pair">{cells}</div>')
    n_impl = sum(1 for r in results if r["kind"] == "impl")
    n_con = sum(1 for r in results if r["kind"] == "concept")
    n_pair = sum(1 for r in results if r.get("before"))
    (out / "index.html").write_text(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Phase 19B messenger gallery (SIMULATION)</title>
<style>body{{font:14px sans-serif;margin:16px;background:#f4f4f4}}.pair{{display:inline-block;margin:6px;
vertical-align:top;background:#fff;border:1px solid #ccc;padding:4px}}figure{{display:inline-block;margin:4px;
vertical-align:top;width:244px}}figure.bad{{outline:3px solid #c00}}figure.concept img{{outline:3px dashed #a00}}
figure.before img{{opacity:.92;outline:2px solid #888}}img{{image-rendering:pixelated}}small{{color:#555}}
.c{{color:#a00;font-weight:bold}}.i{{color:#060}}</style>
<h1>Phase 19B messenger: simulator screens</h1>
<p><b>SIMULATION.</b> Every screen is a capture of the radio's own UI code built for RadioFoundry's host simulator
(m17link-lean switches with Messenger V2 on, which no shipped profile but m17link-experimental carries), 240x320,
driven by scripted keys on synthetic messages. None is a photograph of a radio and none is hardware verified. Each
capture ran its checks, including that no step sent anything (expect:m17a_sends) and that nothing is drawn outside the
screen (expect:m17a_layout=0). Source commit {e(commit)}. {n_impl} implemented captures, {n_con} concept captures,
{n_pair} with a BEFORE capture from the Phase 19A simulator built from develop.
Data: <a href="results.json">results.json</a>.</p>
{''.join(rows)}
</html>
""", encoding="utf-8")


def write_pdf19b(out, results):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return
    items = []
    for r in results:
        if r.get("before"):
            items.append((r["before"], f"{r['id']} {r['lang']} BEFORE (19A)"))
        items.append((r["file"], f"{r['id']} {r['lang']} {'CONCEPT' if r['kind'] == 'concept' else '19B'}"))
    pages, per = [], 8
    for i in range(0, len(items), per):
        page = Image.new("RGB", (4 * 260 + 20, 2 * 360 + 40), "white")
        d = ImageDraw.Draw(page)
        d.text((10, 8), "Phase 19B messenger, SIMULATION (host simulator, synthetic data). CONCEPT = not implemented",
               fill="black")
        for j, (f, cap) in enumerate(items[i:i + per]):
            x, y = 10 + (j % 4) * 260, 30 + (j // 4) * 360
            page.paste(Image.open(out / f).convert("RGB"), (x, y))
            d.text((x, y + 324), cap, fill="red" if "CONCEPT" in cap else "black")
        pages.append(page)
    if pages:
        pages[0].save(out / "gallery.pdf", save_all=True, append_images=pages[1:])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tree", default=os.environ.get("M17LINK_FW_TREE", str(ROOT / "firmware" / "_work" / "pr")))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("flows")
    d = sub.add_parser("demo")
    d.add_argument("scenario")
    d.add_argument("--lang", default="en", choices=("en", "he"))
    d.add_argument("--out", default=str(ROOT / "firmware" / "_work" / "messenger-demo"))
    g = sub.add_parser("gallery")
    g.add_argument("--out", default=str(ROOT / "docs" / "development" / "ui-previews" / "phase19a"))
    g.add_argument("--commit", default=None)
    g2 = sub.add_parser("gallery19b")
    g2.add_argument("--out", default=str(ROOT / "docs" / "development" / "ui-previews" / "phase19b"))
    g2.add_argument("--before-tree", default=os.environ.get("M17LINK_BEFORE_TREE"),
                    help="a RadioFoundry tree with develop's sources and overlays 0001-0900 (the before captures)")
    g2.add_argument("--commit", default=None)
    a = ap.parse_args()
    return {"list": cmd_list, "flows": cmd_flows, "demo": cmd_demo, "gallery": cmd_gallery,
            "gallery19b": cmd_gallery19b}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
