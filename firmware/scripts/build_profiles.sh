#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the DM32 firmware profiles from the pinned PR 1593 tree and print FLASH/RAM use.
# This only BUILDS images. It never flashes; flashing is a separate operator-approved step
# (docs/development/BUILD_GUIDE.md, section "Hardware gate").
#   firmware/scripts/build_profiles.sh [profile ...]
#   firmware/scripts/build_profiles.sh --prepare     sync our sources and apply the overlays only (no toolchain)
#   firmware/scripts/build_profiles.sh --vars PROFILE
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
W=${M17LINK_FW_WORK:-$HERE/_work}
TC=$W/toolchain/opt/csky-elf/bin/
SRC=${M17LINK_FW_TREE:-$W/pr}
# --vars and --prepare build nothing, so they need no toolchain
case "${1-}" in --vars|--prepare) ;; *) [ -x "${TC}csky-elf-gcc" ] || { echo "run firmware/scripts/fetch_toolchain.sh first" >&2; exit 1; } ;; esac
[ "${1-}" = --vars ] || [ -d "$SRC" ] || { echo "run firmware/scripts/fetch_radiofoundry.sh first" >&2; exit 1; }

DAILY="CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n CONFIG_P25=n \
CONFIG_P25_TRUNK=n CONFIG_NXDN=n CONFIG_APRS=n CONFIG_SFR=n CONFIG_HOTSPOT=n CONFIG_SATELLITE_TLE=n CONFIG_ZONE_SHARE=n \
CONFIG_LANG_ES=n"
# On-radio applications (overlay 0006): Messages, Link test, Radio health and, since Phase 7, the receive-only Band
# scope in both RX+TX profiles. The scope is experimental: off at every power-on until the operator switches it on
# with the radio's own keys; the experimental image starts with it on. M17LINK_APPS= / M17LINK_EXPERIMENTAL= (empty)
# build without.
APPS=${M17LINK_APPS-"CONFIG_M17LINK_APPS=y CONFIG_M17LINK_SCOPE=y"}
EXPERIMENTAL=${M17LINK_EXPERIMENTAL-"CONFIG_M17LINK_SCOPE_ON=y"}
# Radio UI (Session 3, overlays 0200-0299): Hebrew on the screen (about 11 KB of flash and 0.6 KB of RAM,
# docs/architecture/HEBREW_SUPPORT.md) and the tidied menus (M17 messages on the Hub, no dead-end Tools rows) in both
# RX+TX profiles. The experimental image also gets home layout C and the M17LINK start-up screen with the placeholder
# logo, the Hebrew and English keypad editor (overlay 0204, docs/architecture/HEBREW_INPUT.md) and the Messages
# additions (overlay 0205: notification list, link quality, quick reply editing, all messages in one list) and Hebrew
# menus (overlay 0206, English stays the default: Settings > Display > Language), for review. Phase 11: the start-up
# screen is the minimal one (CONFIG_M17LINK_SPLASH_MIN, overlay 0303, docs/phase11/BOOT_SPLASH.md) and the home
# screen design E (5, docs/phase11/HOME_SCREEN_DESIGN_E.md); integration keeps design D (4)
# (docs/architecture/RADIO_UI_REDESIGN.md, BOOT_LOGO.md). M17LINK_UI= / M17LINK_UI_EXP= (empty) build without
# Phase 12.2 (overlay 0309): a read-only record of the last M17 message request's channel access (CSMA), debug link
# view section m17_csma (docs/phase12/CSMA_DIAGNOSTICS.md). Observation only: no threshold, decision or timing changes.
# In every RX+TX M17Link profile; M17LINK_CSMA_DIAG= (empty) builds without it, byte for byte the Phase 12.1 image
DIAG=${M17LINK_CSMA_DIAG-"CONFIG_M17LINK_CSMA_DIAG=y"}
# Phase 16.1B (overlay 0600, docs/phase16-1/STACK_ANALYSIS.md): the ui task +224 B and dmrrf +320 B of stack, with the
# RTOS heap grown by the same 544 B, in every RX+TX M17Link profile. M17LINK_STACK_MARGIN= (empty) builds without it,
# byte for byte the Phase 16 image
STK=${M17LINK_STACK_MARGIN-"CONFIG_M17LINK_STACK_MARGIN=y"}
# Phase 16.1C (overlay 0601, docs/phase16-1/RUNTIME_DIAGNOSTICS.md): the read-only m17_stack view section (49). It
# follows m17_csma (48), so it goes when the CSMA record does. M17LINK_STACK_DIAG= (empty) builds without it
SDIAG=${M17LINK_STACK_DIAG-"CONFIG_M17LINK_STACK_DIAG=y"}
[ -n "$DIAG" ] || SDIAG=
UI3=${M17LINK_UI-"CONFIG_M17LINK_HEBREW=y CONFIG_M17LINK_MENU=y"}
UI3_EXP=${M17LINK_UI_EXP-"CONFIG_M17LINK_HOME=5 CONFIG_M17LINK_SPLASH=y CONFIG_M17LINK_SPLASH_MIN=y CONFIG_M17LINK_INPUT=y CONFIG_M17LINK_NOTICES=y CONFIG_M17LINK_LINKQ=y CONFIG_M17LINK_QUICK_EDIT=y CONFIG_M17LINK_INBOX_ALL=y CONFIG_M17LINK_MSG_UX=y CONFIG_LANG_HE=y"}
MSG_V2=${M17LINK_MSG_V2-"CONFIG_M17LINK_MSG_V2=y"}
# Lean profiles (Phase 15A, docs/memory/FEATURE_DEPENDENCIES.md): the advanced DMR services off (DMR_TMS and DMR_AES
# follow their parents); conventional DMR voice, emergency and the crash report stay. The Band scope and the combined
# inbox are taken out of the integration set first, so each switch appears once
LEAN_OFF="CONFIG_M17LINK_SCOPE=n CONFIG_M17LINK_INBOX_ALL=n CONFIG_DMR_SMS=n CONFIG_DMR_GPS=n CONFIG_DMR_LRRP=n CONFIG_DMR_ARS=n \
CONFIG_DMR_SIGNALING=n CONFIG_DMR_ROAMING=n CONFIG_DMR_PRIVACY=n CONFIG_DMR_TALKER_ALIAS=n CONFIG_IDDB_COMPACT=n"
LEAN_SED='s/ CONFIG_M17LINK_SCOPE=y//; s/ CONFIG_M17LINK_INBOX_ALL=y//'
# profile -> make variables (see firmware/profiles.md)
vars() {
	case "$1" in
	baseline)      echo "CONFIG_M17=n" ;;                                    # PR tree, M17 compiled out
	lab-rx-only)   echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=n CONFIG_DMR_TRUNK=n CONFIG_M17LINK_RX_ONLY=y CONFIG_STUB_ENTRY=n" ;;
	m17-voice)     echo "CONFIG_M17=y CONFIG_M17_PACKET=n CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n" ;;
	m17-voice-packet) echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n" ;;
	m17-full-exp)  echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=y" ;;
	# Daily: every network service kept (DMR IP gateway, PPP, TCP/IP, HTTP, web control, SNMP, TFTP, mDNS, rig control,
	# CPS, debug link); the operator-approved removals off (firmware/profiles.md); M17 KISS host data path on
	daily)         echo "$DAILY CONFIG_M17LINK_KISS=y" ;;
	# RX+TX profiles (firmware/profiles.md). All keep normal local PTT and every TX protection; the TX guard
	# (overlay 0004) adds one local "Remote TX" permission that every host-originated TX path needs, keeps host input
	# from clearing TX inhibit, and refuses debug-link register/memory/pin/hwopt writes. No RAM-stub entry.
	# Phase 6: the primary candidate. Daily (no DMR trunking, no P25/NXDN) + native Codec 2 1600 + the M17Link
	# applications (voice+data, messenger, link tester, health, band scope off by default)
	m17link-daily) echo "$DAILY CONFIG_M17LINK_KISS=y CONFIG_M17LINK_TX_GUARD=y CONFIG_STUB_ENTRY=n CONFIG_M17LINK_C2_1600=y $APPS $UI3 $DIAG $SDIAG $STK" ;;
	m17link-c1a) echo "$(vars m17link-daily) CONFIG_TASK_CPU=y" ;;
	# Session 2 diagnostic A/B: m17link-c1a with the MBE FFT's code in RAM (bit-exact; flash cache hypothesis)
	m17link-c1a-ramfft) echo "$(vars m17link-c1a) CONFIG_M17LINK_FFT_RAM=y" ;;
	# Session 2 experiment (cycle 2): daily with the messenger's long-message store (160-byte texts, 12 x 48 quick
	# replies; docs/development/EXTENDED_MESSAGE_MEMORY.md). Not the daily image
	m17link-msg-long) echo "$(vars m17link-daily) CONFIG_M17LINK_MSG_LONG=y" ;;
	# Experimental: the primary candidate with the Band scope on at power-on; new diagnostics land here first. No DMR
	# trunking
	# Phase 19A: the Chats messenger (overlay 0900, docs/phase19a) in this image only. Not in integration, lean or lean-net,
	# which take $UI3_EXP too; M17LINK_MSG_V2= (empty) builds without it
	m17link-experimental) echo "$DAILY CONFIG_M17LINK_KISS=y CONFIG_M17LINK_TX_GUARD=y CONFIG_STUB_ENTRY=n CONFIG_M17LINK_C2_1600=y $APPS $EXPERIMENTAL $UI3 $UI3_EXP $MSG_V2 $DIAG $SDIAG $STK" ;;
	# Phase 9 integration candidate (Alpha 0.3): the primary candidate with every reviewed radio UI addition, for
	# testing, not a design approval. English by default, Hebrew selectable; home design D (A, B and C stay
	# selectable at build time for comparison); keypad layout A at start-up, B selectable on the radio; the combined
	# inbox as an extra view (the separate DMR and M17 inboxes stay); the placeholder start-up logo; the Band scope off
	# at power-on. Standard message store (80-byte texts, 8 x 24 quick replies). Does not replace m17link-daily
	m17link-integration) echo "$(vars m17link-daily) $(echo "$UI3_EXP" | sed 's/CONFIG_M17LINK_HOME=5/CONFIG_M17LINK_HOME=4/') CONFIG_M17LINK_INPUT_LAYOUT=0" ;;
	# Phase 15A (Session 4, docs/memory): m17link-integration less the operator-approved removals (Band scope, the
	# combined inbox, the advanced DMR services in LEAN_OFF) and every optional on-radio IP service: PPP, the IP gateway,
	# TCP, HTTP, web control, rigctld, SNMP, TFTP and mDNS. M17, analog FM, broadcast FM, airband AM, basic DMR Tier II,
	# GPS, Hebrew, KISS, the debug link and CPS stay, and so does every protection. Not the daily image
	m17link-lean) echo "$(vars m17link-integration | sed "$LEAN_SED") $LEAN_OFF CONFIG_DMR_IP_GATEWAY=n CONFIG_DMR_UDP_COMPRESS=n" ;;
	# Phase 25B (overlay 1200, docs/phase25b/PREVIEW_PROFILE.md): M17Link Preview 1, the owner's evaluation image.
	# m17link-lean with home design E.3 (HOME=6), Messenger V2, the M17 screen on the Hub and the Preview start-up
	# screen. Nothing of lean is removed and nothing it left out comes back. M17LINK_PREVIEW_BOOT= (empty) builds it with
	# lean's start-up screen; M17LINK_PREVIEW_EXTRA appends further switches (evaluation builds only).
	# Phase 27A (Preview 1 RC1, docs/phase27a/PREVIEW_CONFIGURATION.md): the Audio Test at level 3 (overlay 1300, 8 KB
	# RAM pool, nothing transmitted or stored) and the read-only device diagnostics at level 2 (overlay 1400, sections
	# 50 to 53, the Device info screen), both on the M17 screen (overlay 1500). M17LINK_PREVIEW_RC1= (empty) builds the
	# Phase 25B Preview without them. Only this profile has them; every other profile keeps both at 0
	m17link-preview) echo "$(vars m17link-lean | sed 's/CONFIG_M17LINK_HOME=4/CONFIG_M17LINK_HOME=6/') CONFIG_M17LINK_MSG_V2=y \
CONFIG_M17LINK_PREVIEW_MENU=y ${M17LINK_PREVIEW_BOOT-CONFIG_M17LINK_BOOT=1}\
${M17LINK_PREVIEW_RC1-" CONFIG_M17LINK_AUDIO_TEST=3 CONFIG_M17LINK_AUDIO_TEST_POOL=8192 CONFIG_M17LINK_DEVDIAG=2 M17LINK_PROFILE=m17link-preview"}\
${M17LINK_PREVIEW_EXTRA:+ $M17LINK_PREVIEW_EXTRA}" ;;
	# Post-RC1 development image (the next Preview): m17link-preview plus the post-RC1 fixes, each behind its own switch
	# so it can be measured and reviewed on its own. KI-14 (overlay 1600): received M17 messages only in M17Link's
	# inbox, one banner with the text as M17 > Messages shows it. Gateway metadata (overlay 1610, KISS_INTERFACE.md 2.4):
	# channel activity, RX_META and the host role for the vehicle gateway. Automatic position reports (overlay 1620): two
	# rows in M17 > Sharing, off at every power-up and never stored. Overlay 1630: session hold (2.5), a quiet host
	# keeps its session for a call being received, and host port writes that wait for a quiet line (the DM32 cable's
	# PTT line). m17link-preview itself stays the RC1 configuration
	# RC2-next boot experience (overlay 1675, docs/post-rc1/BOOT_EXPERIENCE.md): the original Phase 11 start-up screen (black,
	# the blue badge, "shahar"), not the Preview 1 screen of RC1: CONFIG_M17LINK_BOOT=0 (the Preview screen wins over
	# CONFIG_M17LINK_SPLASH_MIN when both are set, m17l_splash.c), and the start-up melody D. m17link-preview (RC1) keeps its screen
	m17link-preview-next) echo "$(M17LINK_PREVIEW_BOOT=${M17LINK_PREVIEW_BOOT-CONFIG_M17LINK_BOOT=0} vars m17link-preview | sed 's/M17LINK_PROFILE=m17link-preview/M17LINK_PROFILE=m17link-preview-next/') \
CONFIG_M17LINK_OWN_M17_INBOX=y CONFIG_M17LINK_GW_META=y CONFIG_M17LINK_POSREP=y CONFIG_M17LINK_RX_HOLD=y \
CONFIG_M17LINK_HOST_TX_IDLE=y CONFIG_M17LINK_STARTUP_TONE=${M17LINK_STARTUP_TONE-y}" ;;
	# Experimental (overlay 1650, docs/protocol/RELIABLE_MESSAGING.md): m17link-preview-next plus reliable addressed
	# messaging (acknowledgement by packet, bounded retries, strict duplicate filter). A separate profile, so that
	# m17link-preview-next, the RC2-next checkpoint, stays byte-for-byte what it was
	m17link-preview-reliable) echo "$(vars m17link-preview-next | sed 's/M17LINK_PROFILE=m17link-preview-next/M17LINK_PROFILE=m17link-preview-reliable/') CONFIG_M17LINK_RELIABLE=y" ;;
	# Experimental (overlay 1680, docs/post-rc1/DEVICE_ROLES.md): the reliable profile plus the Device role selector
	# (Handheld, Gateway, PC / Terminal) and the Gateway status screen. A role never authorizes transmission and is not
	# stored; Handheld after every power-up. Its own profile, so the RC2 candidates stay what they are
	m17link-preview-reliable-roles) echo "$(vars m17link-preview-reliable | sed 's/M17LINK_PROFILE=m17link-preview-reliable/M17LINK_PROFILE=m17link-preview-reliable-roles/') CONFIG_M17LINK_ROLE=y" ;;
	# Experimental (overlay 1695, docs/rc2-3/PHASE_B.md): the roles profile plus RC2.3 Phase B, D1 / DT1 reception from one
	# configured peer and the reporting policy in DRY RUN on the radio's real inputs (debug link rc23.*). It sends,
	# queues and stores nothing; the build check below proves no commit and no D1 / DT1 encoder is linked. In no other
	# profile
	m17link-rc23-telemetry) echo "$(vars m17link-preview-reliable-roles | sed 's/M17LINK_PROFILE=m17link-preview-reliable-roles/M17LINK_PROFILE=m17link-rc23-telemetry/') CONFIG_M17LINK_RC23=y" ;;
	# Experimental (overlay 1670, docs/post-rc1/APL_FIRMWARE_POLICY.md): m17link-preview-reliable plus the DATA ONLY application
	# layer's receiver (APL fragments reassembled in one RAM slot, acknowledged by packet). In no other profile
	m17link-preview-reliable-dataonly) echo "$(vars m17link-preview-reliable | sed 's/M17LINK_PROFILE=m17link-preview-reliable/M17LINK_PROFILE=m17link-preview-reliable-dataonly/') CONFIG_M17LINK_DATAONLY=y" ;;
	# Experimental RC2.1 (overlay 1690, docs/rc2-1/README.md): the develop equivalent of the RC2 combined candidate
	# (reliable + roles + DATA ONLY) plus the handheld experience: menu cleanup, per-station Link Quality, per-message
	# reception details and the Diagnostics screen. RC1, RC2-next and the RC2 candidates stay what they are
	# Experimental RC2.3 Phase C1 (overlay 1696, docs/rc2-3/PHASE_C1.md): Field Preview 1 (m17link-preview-rc21) plus RC2.3
	# Phase B and its Location menu pages (Gateway, sharing, policy, Device telemetry, Peer information, statistics). DRY
	# RUN: the build check below proves no commit and no D1 / DT1 encoder is linked. Settings in RAM only, Off at power-up
	m17link-rc23-field) echo "$(M17LINK_RC21_EXTRA= vars m17link-preview-rc21 | sed 's/M17LINK_PROFILE=m17link-preview-rc21/M17LINK_PROFILE=m17link-rc23-field/') CONFIG_M17LINK_RC23=y" ;;
	# RC2.3 Phase C2 (overlay 1697, docs/rc2-3/PHASE_C2.md): EXPERIMENTAL, the Phase C1 field image plus automatic D1 / DT1
	# reports after the operator's confirmation on the radio. Not for release; never flashed by this project
	m17link-rc23-c2) echo "$(vars m17link-rc23-field | sed 's/M17LINK_PROFILE=m17link-rc23-field/M17LINK_PROFILE=m17link-rc23-c2/') CONFIG_M17LINK_RC23_TX=y" ;;
	# RC2.3 Phase C4 (overlay 1698, docs/rc2-3/PHASE_C4.md): EXPERIMENTAL, the Phase C2 image plus reception of the
	# Gateway's GWS1 status report, shown read only on Peer information. Receive only; never flashed by this project.
	# Phase C5 (overlay 1701, docs/rc2-3/PHASE_C5.md): receive event ids in RX_META, for a Gateway host that asks
	m17link-rc23-c4) echo "$(vars m17link-rc23-c2 | sed 's/M17LINK_PROFILE=m17link-rc23-c2/M17LINK_PROFILE=m17link-rc23-c4/') CONFIG_M17LINK_RC23_GWS1=y CONFIG_M17LINK_RX_EVENT=y" ;;
	# Field Preview 2 (FP2, docs/field-preview-2/README.md): the m17link-rc23-c4 image without the experimental DATA ONLY (APL)
	# receiver. Lab evaluation on one radio, installed by its owner only. Sharing, receipts and host TX are Off at power-up
	m17link-preview-rc2-fp2) echo "$(vars m17link-rc23-c4 | sed 's/M17LINK_PROFILE=m17link-rc23-c4/M17LINK_PROFILE=m17link-preview-rc2-fp2/; s/CONFIG_M17LINK_DATAONLY=y/CONFIG_M17LINK_DATAONLY=n/')" ;;
	# FP2.1 (overlay 1800, docs/field-preview-2.1/FIRMWARE.md): the FP2 image plus channel deletion with its protections and
	# the kept M17Link preferences. Nothing that permits a transmission is kept across a restart
	m17link-preview-rc2-fp21) echo "$(vars m17link-preview-rc2-fp2 | sed 's/M17LINK_PROFILE=m17link-preview-rc2-fp2/M17LINK_PROFILE=m17link-preview-rc2-fp21/') CONFIG_M17LINK_FP21=y" ;;
	# FP3 resource study (overlay 2000, docs/fp3/RESOURCE_STUDY.md): EXPERIMENTAL, FP2.1 with the same functions in less flash and
	# RAM, the base to add FP3's features to. Never on a radio yet: not for release
	m17link-fp3-base) echo "$(vars m17link-preview-rc2-fp21 | sed 's/M17LINK_PROFILE=m17link-preview-rc2-fp21/M17LINK_PROFILE=m17link-fp3-base/') CONFIG_M17LINK_SMALL_LIBC=y CONFIG_M17LINK_HE_COMPACT=y CONFIG_M17LINK_COLD_RAM=y CONFIG_M17LINK_SHARED_POOL=y" ;;
	m17link-preview-rc21) echo "$(vars m17link-preview-reliable-roles | sed 's/M17LINK_PROFILE=m17link-preview-reliable-roles/M17LINK_PROFILE=m17link-preview-rc21/') CONFIG_M17LINK_DATAONLY=y CONFIG_M17LINK_RC21=y${M17LINK_RC21_EXTRA:+ $M17LINK_RC21_EXTRA}" ;;
	# The same with the radio's HTTP status server kept over PPP (/status and /api/view, which the gateway, Studio and
	# the SDK read): no web control (/ws), rigctld, SNMP, TFTP, mDNS or control station, and one TCP connection
	# (Phase 16C owner decision: one client at a time; measured −1,480 B RAM, −524 B flash, stack unchanged)
	m17link-lean-net) echo "$(vars m17link-integration | sed "$LEAN_SED") $LEAN_OFF CONFIG_NET_WEBCTL=n CONFIG_NET_RIGCTL=n CONFIG_SNMP=n \
CONFIG_TFTP=n CONFIG_MDNS=n CONFIG_DMR_CONTROL_STATION=n CONFIG_DMR_UDP_COMPRESS=n TCP_CONNS=1" ;;
	# Historical (Phase 5B), kept for reproducibility: daily without 1600 and apps; experimental with DMR trunking
	m17link-daily-5b) echo "$DAILY CONFIG_M17LINK_KISS=y CONFIG_M17LINK_TX_GUARD=y CONFIG_STUB_ENTRY=n" ;;
	m17link-experimental-5b) echo "$(echo "$DAILY" | sed 's/CONFIG_DMR_TRUNK=n/CONFIG_DMR_TRUNK=y/') CONFIG_M17LINK_KISS=y CONFIG_M17LINK_TX_GUARD=y CONFIG_STUB_ENTRY=n CONFIG_M17LINK_C2_1600=y" ;;
	daily-rx-only) echo "$DAILY CONFIG_M17LINK_KISS=y CONFIG_M17LINK_RX_ONLY=y CONFIG_STUB_ENTRY=n" ;;
	# RX-only profiles also drop the debug link's jump to a RAM stub (CONFIG_STUB_ENTRY): host code loaded there could
	# drive any pin. Installs use the boot ROM route, which does not need it (DM32-Trunking research/16, 09)
	# Daily RX-only without on-radio M17 voice: no c2fx (whose Codec 2 tables' MIT grant is unanswered) is linked.
	# The radio still receives M17 streams and packets and forwards them to the host, which decodes voice itself
	daily-rx-only-novoice) echo "$(echo "$DAILY" | sed 's/CONFIG_M17_VOICE=y/CONFIG_M17_VOICE=n/; s/CONFIG_M17_STATIC_CODEC=y/CONFIG_M17_STATIC_CODEC=n/') CONFIG_M17LINK_KISS=y CONFIG_M17LINK_RX_ONLY=y CONFIG_STUB_ENTRY=n" ;;
	# HD voice research (overlay 1900, research/m17link-hd-voice-data/phase2): EXPERIMENTAL and RX-only, never a base for a
	# transmitting image. hd-rx receives the experimental IMBE frames beside standard M17; hd-ref is the same image without
	# HD, to measure what it costs; hd-bench adds the codec timing (it links the IMBE encoder, still no transmit path)
	m17link-hd-ref) echo "$DAILY CONFIG_M17LINK_RX_ONLY=y CONFIG_STUB_ENTRY=n CONFIG_M17LINK_NO_TX_PATH=y" ;;
	m17link-hd-rx) echo "$(vars m17link-hd-ref) CONFIG_M17LINK_HD_RX=y" ;;
	m17link-hd-bench) echo "$(vars m17link-hd-rx) CONFIG_M17LINK_HD_BENCH=y" ;;
	# FP3 laboratory (overlay 2100, docs/fp3/HD_LAB.md): the functions of FP3's base beside HD voice and HD DATA reception, the raw frame
	# interface for a computer and the offline self-test, with the transmitter locked. EXPERIMENTAL: never on a radio, not for
	# release. -ref: the same base and lock without HD, to measure what HD costs
	m17link-fp3-hd-lab-ref) echo "$(vars m17link-fp3-base | sed 's/M17LINK_PROFILE=m17link-fp3-base/M17LINK_PROFILE=m17link-fp3-hd-lab-ref/') CONFIG_M17LINK_RF_LOCK=y" ;;
	m17link-fp3-hd-lab) echo "$(vars m17link-fp3-hd-lab-ref | sed 's/M17LINK_PROFILE=m17link-fp3-hd-lab-ref/M17LINK_PROFILE=m17link-fp3-hd-lab/') CONFIG_M17LINK_HD_RX=y CONFIG_M17LINK_HD_DATA=y CONFIG_M17LINK_HD_SELF=y" ;;
	# FP3 full (overlay 2200, docs/fp3/FULL.md): the RC1 evaluation candidate. FP3's base, DATA ONLY's receiver, and HD LIVE and HD DATA
	# in both directions, the computer's bursts included. It TRANSMITS: the PTT, or a permission given on the radio's own keys. EXPERIMENTAL
	m17link-fp3-full) echo "$(vars m17link-fp3-base | sed 's/M17LINK_PROFILE=m17link-fp3-base/M17LINK_PROFILE=m17link-fp3-full/; s/CONFIG_M17LINK_DATAONLY=n/CONFIG_M17LINK_DATAONLY=y/') CONFIG_M17LINK_HD_RX=y CONFIG_M17LINK_HD_DATA=y CONFIG_M17LINK_HD_SELF=y CONFIG_M17LINK_HD_TX=y CONFIG_M17LINK_HD_SERIAL=y CONFIG_M17LINK_STREAM_END=y" ;;	# the last: overlay 3500, docs/fp31/s3/STREAM_END.md
	# FP3.1 (overlay 3100, docs/fp31/s3/OPTIMIZATION.md): FP3 full in Hebrew alone, without what the vehicle link does not use: broadcast
	# FM, signalling tones, the satellite page, the crash report sent over DMR (the crash record stays), the DMR data service
	# except its emergency alarm, the Audio Test, the HD self-test and the debug link's memory writes. More stack for the UI task.
	# m17link-engineering: the same plus the bench tools. EXPERIMENTAL, never on a radio. The way back is the installed image (5ea1b0d), not what m17link-fp3-full builds now
	m17link-dedicated) echo "$(vars m17link-engineering | sed 's/M17LINK_PROFILE=m17link-engineering/M17LINK_PROFILE=m17link-dedicated/; s/CONFIG_M17LINK_AUDIO_TEST=3/CONFIG_M17LINK_AUDIO_TEST=0/; s/CONFIG_M17LINK_AUDIO_TEST_POOL=8192/CONFIG_M17LINK_AUDIO_TEST_POOL=7912/; s/CONFIG_M17LINK_HD_SELF=y/CONFIG_M17LINK_HD_SELF=n/') CONFIG_GPS_SKY=n CONFIG_DEBUG_MEM=n" ;;
	# FP3.1 write gate (overlay 3400, docs/fp31/s3/WRITE_GATE.md): dedicated, and a program on the cable changes the codeplug only after the
	# operator allows it on the radio. PROTOTYPE for simulation and size: no production profile, never on a radio
	m17link-dedicated-gate) echo "$(vars m17link-dedicated | sed 's/M17LINK_PROFILE=m17link-dedicated/M17LINK_PROFILE=m17link-dedicated-gate/') CONFIG_M17LINK_CPS_GATE=y" ;;
	m17link-engineering) echo "$(vars m17link-fp3-full | sed 's/M17LINK_PROFILE=m17link-fp3-full/M17LINK_PROFILE=m17link-engineering/') CONFIG_LANG_DEFAULT_HE=y CONFIG_M17LINK_HEBREW_ONLY=y \
CONFIG_BCAST_FM=n CONFIG_SIG_TONES=n CONFIG_CRASH_REPORT=n CONFIG_DMR_DATA_ALARM_ONLY=y CONFIG_M17LINK_UI_STACK_128=y CONFIG_M17LINK_NAV4=y CONFIG_M17LINK_ROLE_AUTO=y" ;;
	daily-no-kiss) echo "$DAILY" ;;                                      # the Daily set alone: the KISS path's cost
	# Daily with APRS kept: keeps KISS over TCP (port 8001) and the APRS-IS gateway, which need the APRS engine
	daily-aprs)    echo "$(echo "$DAILY" | sed 's/CONFIG_APRS=n/CONFIG_APRS=y/') CONFIG_M17LINK_KISS=y" ;;
	*) echo "unknown profile $1" >&2; exit 2 ;;
	esac
}
# Reproducible identity: the overlays make the tree "dirty", for which RadioFoundry stamps the build time. Stamp the
# M17Link commit's time instead, and name this repository as the build's source ("fork", as RadioFoundry's own
# tools/build_source.py calls any build outside its repository), so CI and local builds of one commit are identical.
ROOT=$(cd "$HERE/.." && pwd)
# M17LINK_FW_TIME: a fixed time instead, to compare images of two commits (tools/fwmatrix/frozen_images.sh); never for an image to install
GIT_TIME=${M17LINK_FW_TIME:-$(git -C "$ROOT" log -1 --format=%ct 2>/dev/null || echo 0)}
IDV="RFOUNDRY_GIT_TIME=$GIT_TIME BUILD_SOURCE=fork BUILD_SOURCE_REPO=Shahar373/DM32-M17-Link"
# --vars PROFILE: print the profile's make variables, with the identity above, and stop (for make stack-check and
# other targets by hand). Without the identity, a later make relinks the image with another stamp and it no longer
# matches the objects (the relink kit then reports a different image)
if [ "${1-}" = "--vars" ]; then echo "$IDV $(vars "$2")"; exit 0; fi
if [ "${1-}" = "--prepare" ]; then PREPARE=1; shift; fi
[ $# -gt 0 ] || set -- m17link-daily m17link-integration m17link-experimental m17link-daily-5b m17link-experimental-5b baseline lab-rx-only m17-voice m17-voice-packet m17-full-exp daily-no-kiss daily daily-rx-only daily-aprs \
	daily-rx-only-novoice
# DM32-M17-Link's own sources (TNC, port layer, KISS codec, RadioFoundry bindings) into core/m17link
# An overlay may not change a file sync_tree.sh owns: our sources are copied on every run and the overlays go in once,
# so the second run on a tree would silently undo such an overlay (FP2.1's CI failure: a feature gone from the image)
owned=$( (cd "$HERE/rf_tree" && find . -type f | sed 's|^\./||'; cd "$HERE/apps" && ls m17l_*.c m17l_*.h | sed 's|^|m17link_apps/|'
	cd "$HERE/host_interface" && ls *.c *.h | sed 's|^|core/m17link/|'; echo core/m17link/kiss.c; echo core/m17link/kiss.h
	echo m17link_apps/m17l_adiag.c; echo m17link_apps/m17l_adiag.h; echo core/m17hd/hdmin/m17l_hdmin.c; echo core/m17hd/hdmin/m17l_hdmin.h) )
clash=$(sed -n 's|^+++ b/||p' "$HERE"/overlays/*.patch | sort -u | grep -Fx "$owned" || true)
[ -z "$clash" ] || { echo "overlays change files that belong in firmware/rf_tree or firmware/apps:" $clash >&2; exit 1; }
"$HERE/scripts/sync_tree.sh" "$SRC"
cd "$SRC"
# overlays (firmware/overlays/*.patch) are applied once. A stamp records which overlay set the tree carries, so a
# second run on the same tree skips them (a reverse check cannot tell: later overlays change earlier overlays' lines)
stamp=.m17link-overlays
want=$(cat "$HERE"/overlays/*.patch | sha256sum | cut -d' ' -f1)
if [ -f "$stamp" ]; then
	[ "$(cat "$stamp")" = "$want" ] || { echo "the tree carries a different overlay set: reset it (git checkout -- . && git clean -fdx)" >&2; exit 1; }
else
	for o in "$HERE"/overlays/*.patch; do
		git apply --check "$o" 2>/dev/null || { echo "overlay $(basename "$o") does not apply to $(git rev-parse --short HEAD)" >&2; exit 1; }
		git apply "$o" && echo "applied $(basename "$o")"
	done
	echo "$want" > "$stamp"
fi
# --prepare: the tree with our sources and the overlays, and nothing built (Phase 16.4: the host simulator's CI job,
# which needs no toolchain). Every check above still runs
[ "${PREPARE:-0}" = 1 ] && { echo "prepared $SRC (overlays $(echo "$want" | cut -c1-12)); nothing built"; exit 0; }
for p in "$@"; do
	v=$(vars "$p")
	elf="build/m17link-$p/rfoundry_dm32.elf"
	echo "=== $p: make BOARD=dm32 $v"
	# a failed make must not leave the previous image to be checked and shipped
	rm -f "$elf" "build/m17link-$p/rfoundry_dm32.bin" "build/m17link-$p/rfoundry_dm32.map"
	log=build/m17link-$p.log
	mkdir -p build
	# shellcheck disable=SC2086
	make -s BOARD=dm32 BUILD="build/m17link-$p" CSKY_GCC_DIR="$TC" $IDV $v -j"$(nproc)" 2>&1 | tee "$log" | grep -E "FLASH:|RAM:|^image |error|warning|\*\*\*" || true
	# a generator's message has none of those words: show the end of the log
	[ -f "$elf" ] || { echo "$p: no image. The end of $SRC/$log:" >&2; tail -n 25 "$log" >&2; exit 1; }
	case "$v" in *CONFIG_M17LINK_RX_ONLY=y*)
		# prove the RX-only build cannot key: the board's tx() must be 'return false' (2 instructions)
		sz=$("${TC}csky-elf-nm" -S "$elf" | awk '$3 == "t" && $4 == "tx" { print $2 }')
		if [ "$sz" = "00000004" ]; then echo "$p: board tx() is a 4-byte stub (movi r0,0; rts): OK"
		else echo "$p: board tx() is not the stub (size '$sz'): DO NOT USE THIS IMAGE" >&2; exit 1; fi
		if "${TC}csky-elf-nm" "$elf" | grep -q " stub_entry_request$"; then
			echo "$p: RAM-stub entry linked into an RX-only image: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		echo "$p: no RAM-stub entry (debug-link jump to RAM code) in the image: OK"
		if "${TC}csky-elf-nm" "$elf" | grep -q " radio_req_m17_packet_send$"; then
			echo "$p: host packet TX path present in an RX-only image: DO NOT USE THIS IMAGE" >&2; exit 1; fi ;;
	esac
	syms=$("${TC}csky-elf-nm" "$elf" | awk '{ print $NF }')
	has() { echo "$syms" | grep -Eqx "$1"; }
	case "$v" in *CONFIG_M17LINK_NO_TX_PATH=y*)
		# no M17 transmit engine, no Codec 2 encoder, none of the modem's starts or feeds, no tone or drive control
		for s in m17_engine_tx_start m17_engine_tx_read m17_stream_encode m17_lsf_encode m17_packet_encode m17VoiceTxStart \
			c2fx_encode c2fx_enc_init fec_conv_encode air_session_tx_prime air_session_tx_go air_framer_tx \
			hrc7000_air_tx_begin hrc7000_air_tx_queue hrc7000_dmr_tx_begin hrc7000_dmr_tx_queue hrc7000_dmr_tx_fill \
			hrc_audio_pcm_tx_gate hrc7000_tx_dtmf drive_set m17link_host_start 'hd_tx_.*'; do
			if has "$s"; then echo "$p: $s linked into an image without a transmit path: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		done
		echo "$p: no M17 transmit engine, Codec 2 encoder or modem transmit start linked: OK" ;;
	esac
	case "$v" in
	*CONFIG_M17LINK_HD_RX=y*)
		for s in m17hd_air_mode m17hd_rx_unit m17hd_viterbi m17hd_voice_block imbe_dec_frame m17_rx_on_lost; do
			has "$s" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		case "$v" in *CONFIG_M17LINK_HD_SELF=y*|*CONFIG_M17LINK_HD_TX=y*) ;; *CONFIG_M17LINK_HD_BENCH=y*) has imbe_enc_frame && has m17hd_bench_run || { echo "$p: no HD bench" >&2; exit 1; } ;;
		*) if has 'imbe_enc_frame|imbe_enc_init|m17hd_bench_run'; then echo "$p: an IMBE encoder in the receive image" >&2; exit 1; fi ;; esac
		echo "$p: HD voice receiver linked beside standard M17: OK" ;;
	*) if has 'm17hd_.*'; then echo "$p: HD research code in another profile: DO NOT USE THIS IMAGE" >&2; exit 1; fi ;;
	esac
	case "$v" in *CONFIG_M17LINK_RF_LOCK=y*)
		# FP3 laboratory: the transmit code may be in the image, but nothing in it reaches the antenna. The board's tx() is
		# 'return false'; the modem's starts and feeds, the PA and the drive control have no caller and are not linked
		sz=$("${TC}csky-elf-nm" -S "$elf" | awk '$3 == "t" && $4 == "tx" { print $2 }')
		[ "$sz" = "00000004" ] || { echo "$p: board tx() is not the stub (size '$sz'): DO NOT USE THIS IMAGE" >&2; exit 1; }
		for s in hrc7000_air_tx_begin hrc7000_air_tx_queue hrc7000_dmr_tx_begin hrc7000_dmr_tx_queue hrc7000_dmr_tx_fill \
			hrc7000_dmr_tx_listen hrc_audio_pcm_tx_gate hrc7000_tx_dtmf drive_set stub_entry_request '(m17|radio_m17_)?hd_tx_.*' 'm17hd_link_.*'; do
			if has "$s"; then echo "$p: $s linked into an image with the transmitter locked: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		done
		# (m17link_tx_menu_hold has nothing to hold here: its call sites are compiled out with the transmit starts)
		for s in m17link_inhibit_clear_allowed m17link_tx_inhibited; do
			has "$s" || { echo "$p: TX guard $s not linked: DO NOT USE THIS IMAGE" >&2; exit 1; }
		done
		echo "$p: transmitter locked (board tx() is a stub; no modem transmit start, feed or drive control linked): OK" ;;
	esac
	case "$v" in
	*CONFIG_M17LINK_HD_DATA=y*)
		for s in m17hd_data_air_mode m17hd_data_hooks hdm_rx_frame hdm_object_ok m17hd_raw_next m17hs_service; do
			has "$s" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		echo "$p: HD DATA receiver and raw interface linked: OK"
		case "$v" in *CONFIG_M17LINK_HD_SELF=y*) for s in m17hd_self_step imbe_enc_frame; do has "$s" || { echo "$p: $s not linked" >&2; exit 1; }; done
			echo "$p: HD self-test linked: OK" ;;
		*) if has 'm17hd_self_.*'; then echo "$p: the HD self-test in an image built without it" >&2; exit 1; fi ;; esac ;;
	*) if has 'hdm_.*|m17hs_.*|m17l_apps_rx_hd|hdraw_.*'; then echo "$p: HD DATA in another profile: DO NOT USE THIS IMAGE" >&2; exit 1; fi ;;
	esac
	case "$v" in
	*CONFIG_M17LINK_HD_TX=y*)
		# FP3 full (docs/fp3/FULL.md): HD goes out through M17's own engine and the message slot, never by a way of its own
		for s in m17hd_tx_frame m17hd_tx_encode m17hd_link_poll m17hd_link_send radio_m17_hd_tx_prepare radio_m17_hd_tx_cancel m17_engine_tx_start \
			m17link_tx_inhibited m17link_inhibit_clear_allowed c2fx_encode; do
			has "$s" || { echo "$p: $s not linked: DO NOT USE THIS IMAGE" >&2; exit 1; }
		done
		echo "$p: HD LIVE and HD DATA transmit through the M17 engine, with the TX guard linked: OK"
		case "$v" in *CONFIG_M17LINK_HD_SERIAL=y*) for s in m17hd_voice_tap_take m17hd_tx_live radio_req_m17_hd_live_go radio_m17_hd_live_put; do
			has "$s" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		echo "$p: HD LIVE frames over the serial port linked: OK" ;; esac ;;
	*) if has '(m17|radio_m17_)hd_tx_.*|m17hd_link_.*|m17hd_voice_tap.*|radio_(req_)?m17_hd_live.*'; then echo "$p: HD transmit code in another profile: DO NOT USE THIS IMAGE" >&2; exit 1; fi ;;
	esac
	case "$v" in *CONFIG_M17LINK_RF_LOCK=y*) ;; *CONFIG_M17LINK_TX_GUARD=y*)
		# an RX+TX image: the board can key, and every host TX path must go through the guard
		sz=$("${TC}csky-elf-nm" -S "$elf" | awk '$3 == "t" && $4 == "tx" { print $2 }')
		[ "$sz" != "00000004" ] || { echo "$p: board tx() is the RX-only stub in an RX+TX profile" >&2; exit 1; }
		for s in m17link_remote_tx_use m17link_remote_tx_grant m17link_tx_menu_hold m17link_inhibit_clear_allowed \
			m17link_tx_injected_hold; do
			"${TC}csky-elf-nm" "$elf" | grep -q " $s$" || { echo "$p: TX guard $s not linked: DO NOT USE THIS IMAGE" >&2; exit 1; }
		done
		if "${TC}csky-elf-nm" "$elf" | grep -q " stub_entry_request$"; then
			echo "$p: RAM-stub entry linked into an RX+TX image: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		echo "$p: RX+TX image, TX guard linked, no RAM-stub entry: OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_C2_1600=y*)
		# Codec 2 1600 on the radio: both halves of the decoder and the encoder linked, from m17link_codec/
		for s in c2x1600_decode_half c2x1600_encode_half c2x1600_dec_flush c2x1600_envelope m17VoiceSetTx1600; do
			"${TC}csky-elf-nm" "$elf" | grep -q " $s$" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		grep -q "m17link_codec/c2x1600.o" "build/m17link-$p/rfoundry_dm32.map" || { echo "$p: c2x1600 not in the map" >&2; exit 1; }
		echo "$p: Codec 2 1600 decoder and encoder linked: OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_FFT_RAM=y*)
		# the A/B is only meaningful if the FFT really left flash (XIP at 0x03000000): every function of it in RAM
		for s in mbe_rfft mbe_irfft cfft twiddled_butterflies; do
			a=$("${TC}csky-elf-nm" "$elf" | awk -v s="$s" '$3 == s { print $1 }')
			case "$a" in 0[0-2]*) ;; *) echo "$p: $s at ${a:-nowhere}, not in RAM" >&2; exit 1 ;; esac
		done
		echo "$p: MBE FFT runs from RAM (.ramfunc): OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_KISS=y*)
		# the M17 KISS TNC must be linked into the image, not just compiled
		for s in m17link_host_start m17_tnc_host_bytes m17l_port_output m17link_tap_packet m17link_tap_stream; do
			"${TC}csky-elf-nm" "$elf" | grep -q " $s$" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		echo "$p: M17 KISS TNC linked into the image: OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_CSMA_DIAG=y*)
		# Phase 12.2: the channel access record and its view section linked; nothing else
		for s in m17l_csma_diag_begin m17l_csma_diag_sample m17l_csma_diag_end m17link_csma_view; do
			"${TC}csky-elf-nm" "$elf" | grep -q " $s$" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		echo "$p: M17 channel access record (view section m17_csma) linked: OK" ;;
	*)
		if "${TC}csky-elf-nm" "$elf" | grep -q " m17l_csma_diag_"; then
			echo "$p: channel access record in an image built without it" >&2; exit 1; fi ;;
	esac
	case "$v" in *CONFIG_M17LINK_STACK_DIAG=y*)
		# Phase 16.1C: the read-only stack section linked
		"${TC}csky-elf-nm" "$elf" | grep -q " m17link_stack_view$" || { echo "$p: m17link_stack_view not linked" >&2; exit 1; }
		echo "$p: task stack section (view section m17_stack) linked: OK" ;;
	*)
		if "${TC}csky-elf-nm" "$elf" | grep -q " m17link_stack_view"; then
			echo "$p: task stack section in an image built without it" >&2; exit 1; fi ;;
	esac
	case "$v" in *CONFIG_M17_VOICE=n*)
		# licence check: no c2fx object may be linked into a no-voice image
		if grep -q "third_party/c2fx" "build/m17link-$p/rfoundry_dm32.map"; then
			echo "$p: c2fx linked into a no-voice image: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		echo "$p: no c2fx in the image (linker map): OK" ;;
	esac
	case "$p" in m17link-lean|m17link-lean-net)
		# the lean images (docs/memory): no Band scope and none of the IP services each leaves out
		nm=$("${TC}csky-elf-nm" "$elf" | awk '{print $3}')
		bad='^(m17l_scope_|ws_|webctl_|rigctld_|snmp_|tftp_|mdns_)'
		[ "$p" = m17link-lean ] && bad='^(m17l_scope_|ws_|webctl_|rigctld_|snmp_|tftp_|mdns_|ppp_|tcp_|http_|hostlink_ppp|ipGateway)'
		if echo "$nm" | grep -Eq "$bad"; then
			echo "$p: a removed service is linked ($(echo "$nm" | grep -E "$bad" | head -3 | tr '\n' ' ')): DO NOT USE THIS IMAGE" >&2; exit 1; fi
		if [ "$p" = m17link-lean-net ]; then
			for s in ppp_input http_poll tcp_poll; do echo "$nm" | grep -qx "$s" || { echo "$p: $s not linked" >&2; exit 1; }; done
		fi
		# what must stay: M17 messenger, Hebrew glyphs, input and RTL, GPS, airband refusal, broadcast FM, DTMF, CTCSS, DMR
		# voice, the TX guard and the crash log
		for s in m17l_msgr_init m17h_glyph m17h_in_backspace m17h_disp_has_rtl position_nmea radio_am_tx_refused bcast_cfg dtmf_poll \
			ctcss_by_addr dmr_call_poll m17link_remote_tx_use crash_commit; do
			echo "$nm" | grep -qx "$s" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		echo "$p: lean set checked (removed services absent, mandatory functions linked): OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_DATAONLY=n*)
		# FP2: the experimental APL receiver (it answers by radio) must not be in the image
		if "${TC}csky-elf-nm" "$elf" | grep -Eq " (aplm_|do_accept$)"; then
			echo "$p: the DATA ONLY (APL) receiver is linked: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		echo "$p: no DATA ONLY (APL) receiver in the image: OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_RC23_TX=y*)
		# RC2.3 Phase C2: the transmit stage, its encoders and the commit / charge on a sent packet are in; the build
		# check below for the dry-run images is unchanged
		nm=$("${TC}csky-elf-nm" "$elf" | awk '{print $3}')
		for s in m17l_rtx_step m17l_rtx_result m17l_rtx_build m17l_rpol_commit m17l_rpol_charge m17l_d1_encode \
			m17l_dt1_encode m17l_rsrc_d1 m17l_rsrc_dt1 m17l_rtel_rx m17t_home_status; do
			echo "$nm" | grep -qx "$s" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		case "$v" in *CONFIG_M17LINK_RC23_GWS1=y*)
			# Phase C4: the GWS1 decoder and its page are in; there is no GWS1 encoder anywhere (receive only)
			for s in m17l_gws1_decode m17l_gws1_view; do
				echo "$nm" | grep -qx "$s" || { echo "$p: $s not linked" >&2; exit 1; }
			done
			if echo "$nm" | grep -q "^m17l_gws1_enc"; then echo "$p: a GWS1 encoder is linked: DO NOT USE THIS IMAGE" >&2; exit 1; fi ;;
		*)
			if echo "$nm" | grep -q "^m17l_gws1_"; then echo "$p: GWS1 code in an image built without it" >&2; exit 1; fi ;;
		esac
		echo "$p: RC2.3 transmit stage linked (experimental, sharing Off after every start): OK" ;;
	*CONFIG_M17LINK_RC23=y*)
		# RC2.3 Phase B: the receiver and the dry run linked; no commit (no allowance can be consumed) and no D1 / DT1
		# encoder (no report can be built), so the dry run cannot send a report
		nm=$("${TC}csky-elf-nm" "$elf" | awk '{print $3}')
		for s in m17l_rtel_rx m17l_rdry_step m17l_rpol_check m17l_rsrc_rpol_in m17l_d1_decode m17l_dt1_decode; do
			echo "$nm" | grep -qx "$s" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		for s in m17l_rpol_commit m17l_rpol_charge m17l_d1_encode m17l_dt1_encode m17l_rsrc_dt1 m17l_rsrc_d1 m17l_rtx_step \
			m17l_rtx_result m17l_rtx_build; do
			if echo "$nm" | grep -qx "$s"; then echo "$p: $s linked into the dry run: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		done
		case "$v" in *CONFIG_M17LINK_RC21=y*)
			# Phase C1: the pages are in (the menu reaches them), and they built no encoder either (checked above)
			for s in m17t_hub_value m17t_home_status; do
				echo "$nm" | grep -qx "$s" || { echo "$p: $s not linked" >&2; exit 1; }
			done ;;
		esac
		echo "$p: RC2.3 receiver and dry-run policy linked, no commit and no D1/DT1 encoder: OK" ;;
	*)
		if "${TC}csky-elf-nm" "$elf" | grep -Eq " m17l_(rtel|rdry|rpol|rsrc|rtx)_"; then
			echo "$p: RC2.3 code in an image built without it" >&2; exit 1; fi ;;
	esac
	# no simulator source may reach a radio image: the UI's fixtures live only in tests/host/sim (uiSim)
	if grep -q "tests/host/sim\|m17l_apps_sim" "build/m17link-$p/rfoundry_dm32.map"; then
		echo "$p: simulator code in the linker map: DO NOT USE THIS IMAGE" >&2; exit 1; fi
	echo "$p: no simulator code in the image (linker map): OK"
	# The voice message store is a Phase 11.8 prototype for the host tests and the simulator only (m17l_vmsg.c builds
	# empty without M17L_VMSG_PROTOTYPE): no symbol of it may reach a radio image
	if "${TC}csky-elf-nm" "$elf" | grep -q " m17l_vmsg_"; then
		echo "$p: voice message prototype in the image: DO NOT USE THIS IMAGE" >&2; exit 1; fi
	echo "$p: no voice message prototype in the image: OK"
	# The settings record: only FP2.1 (CONFIG_M17LINK_FP21) keeps M17Link's preferences. Elsewhere m17l_settings.c
	# builds empty and no symbol of it may reach a radio image
	case "$v" in *CONFIG_M17LINK_FP21=y*)
		for s in m17l_set_encode m17l_set_decode m17l_prefs_poll m17l_prefs_port_write m17link_chg_delete; do
			"${TC}csky-elf-nm" "$elf" | grep -q " $s\$" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		# the tests' RAM flash model is not the radio's store
		if "${TC}csky-elf-nm" "$elf" | grep -Eq " m17l_set_(save|load)\$"; then
			echo "$p: the settings record's test store in the image: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		echo "$p: settings record and its codeplug store linked: OK" ;;
	*)
		if "${TC}csky-elf-nm" "$elf" | grep -Eq " m17l_set_| m17l_prefs_| m17link_chg_"; then
			echo "$p: settings record in an image built without it: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		echo "$p: no settings record in the image: OK" ;;
	esac
	# FP3 (overlay 2000): each saving is really in the image that asks for it, and in no other
	nm=$("${TC}csky-elf-nm" "$elf")
	case "$v" in *CONFIG_M17LINK_SMALL_LIBC=y*)
		# one call to a newlib function that formats or allocates would bring about 24 KB back
		if echo "$nm" | grep -Eq " (_svfprintf_r|_vfiprintf_r|_dtoa_r|_malloc_r|_fwrite_r|__sfp|two_way_short_needle)\$"; then
			echo "$p: newlib's formatter is linked again: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		for s in snprintf strstr; do
			# a compiler may turn a loop into a call to the function that holds it
			if "${TC}csky-elf-objdump" -d --disassemble=$s "$elf" | grep -Eq "(bsr|jsri).*<$s>"; then
				echo "$p: $s calls itself: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		done
		echo "$p: small snprintf and strstr, no newlib formatter: OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_COLD_RAM=y*)
		# the buffers are in the modem SRAM part (common.ld checks its bounds), and the one an interrupt reads is not
		for s in ring scan_blk slot_buf region_slot picks key_label snap_buf stk_buf dd_snap; do
			echo "$nm" | grep -Eq "^18[0-9a-f]{6} b $s\$" || { echo "$p: $s is not in the modem SRAM" >&2; exit 1; }
		done
		if echo "$nm" | grep -Eq "^18[0-9a-f]{6} [bB] (reply|rx_buf|port)\$"; then
			echo "$p: a buffer that an interrupt reads is in the modem SRAM: DO NOT USE THIS IMAGE" >&2; exit 1; fi
		echo "$p: cold buffers in the modem SRAM: OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_SHARED_POOL=y*)
		echo "$nm" | grep -q " m17l_pool_claim\$" || { echo "$p: the shared block is not linked" >&2; exit 1; }
		echo "$p: shared block linked: OK" ;;
	*)
		if echo "$nm" | grep -q " m17l_pool_"; then echo "$p: the shared block in an image built without it" >&2; exit 1; fi ;;
	esac
	case "$v" in *CONFIG_M17LINK_HEBREW_ONLY=y*)
		# FP3.1: what was taken out is out, and what protects the radio and brings it back is in
		if has 'bcast_.*|lang_he_table|dmr_data_send_udp|dmrDataBuildUDP|dmrDataRxBurst|dmrDataRxPacket'; then
			echo "$p: a removed function is linked" >&2; exit 1; fi
		for s in crash_commit radio_am_tx_refused cps_fast_cmd dmr_emergency_tick dmrDataServiceEmergencyAlarm m17link_remote_tx_use m17link_remote_tx_grant m17l_ar_op m17link_local_ptt \
			m17link_tx_inhibited m17link_inhibit_clear_allowed m17link_stack_view m17link_devdiag_view radio_m17_hd_tx_cancel imbe_dec_frame imbe_enc_frame; do
			has "$s" || { echo "$p: $s not linked: DO NOT USE THIS IMAGE" >&2; exit 1; }
		done
		python3 "$ROOT/tools/fwmatrix/resource_report.py" "build/m17link-$p" --budget >/dev/null || exit 1
		echo "$p: FP3.1 dedicated set checked (removed parts absent, protections and recovery linked, under 85 % of flash and RAM): OK" ;;
	esac
	case "$v" in *CONFIG_M17LINK_CPS_GATE=y*)
		for s in cps_gate_ok cps_gate_open cps_gate_end m17w_gate_screen cps_gate_menu_ok m17link_local_answer; do
			has "$s" || { echo "$p: $s not linked: the codeplug can be written without the operator" >&2; exit 1; }
		done
		if has 'tftp_.*|cp_put.*|net_services.*'; then echo "$p: a network file service can write the codeplug past the gate" >&2; exit 1; fi
		echo "$p: codeplug write gate linked: OK" ;;
	*)
		if has 'cps_gate_.*|m17w_.*'; then echo "$p: the write gate's prototype in an image built without it" >&2; exit 1; fi ;;
	esac
	sha256sum "build/m17link-$p/rfoundry_dm32.bin" | sed "s|build/m17link-$p/||;s|^|$p: sha256 |"
done
