// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Device diagnostics on the radio (overlay 1400, CONFIG_M17LINK_DEVDIAG): the providers that fill the snapshot from
// RadioFoundry's existing read-only interfaces, the radio's one error log, and the debug link sections 50-52.
//
// Every value comes from an API RadioFoundry or DM32-M17-Link already has; nothing here reads memory by address:
//   identity   RFOUNDRY_GIT, RFOUNDRY_GIT_TIME, crash_build_id(), board.name, build_preset
//   reset      crash_reset(), crash_last() (kind and task name only: no registers, no stack words)
//   heap       xPortGetFreeHeapSize(), xPortGetMinimumEverFreeHeapSize(), configTOTAL_HEAP_SIZE; full: vPortGetHeapStats()
//   stacks     task_stack_snapshot() (the m17_stack section's source; a summary here)
//   battery    the radio view's battery_mv, battery_pct, battery (warning level)
//   GPS        board_has_gps(), board_gps_running(), board_gps_counts(), position_gps_enabled(), position_gps(), and the
//              GPS fix's age from position_fix(): the coordinates these return are never copied out of this file
//   messages   the messenger's inbox and sent counts (RAM)
//   audio      m17VoiceGetCounts() and m17VoiceGet1600Counts() (level 2 only)
//   atest      the Audio Test's 22 atest.* keys, ui_m17a_atest_kv() (overlay 1300; section 53, level 2 only)
// Snapshots are taken only when asked (the debug link's host task, or the Device info screen on the UI task).
#include "config.h"

#if CONFIG_M17LINK_DEVDIAG
#include <string.h>
#include "FreeRTOS.h"
#include "task.h"
#include "hal_time.h"
#include "board.h"
#include "radio/radio.h"
#include "hostlink/build_info.h"
#include "ui/ui_nav.h"	// ui_view(): the UI task's copy of the radio view, for the Device info screen
#include "debuglink/dl_fmt.h"
#include "m17link/m17link_devdiag.h"
#include "m17link/m17link_devdiag_view.h"
#if CONFIG_CRASH_LOG
#include "crash/crash.h"
#endif
#if CONFIG_TASK_STACKS
#include "app/task_stack.h"
#endif
#if CONFIG_POSITION
#include "position/position.h"
#endif
#if CONFIG_M17 && CONFIG_M17_VOICE
#include "m17/m17Voice.h"
#endif
#if CONFIG_M17LINK_APPS
#include "../../m17link_apps/m17l_rf_apps.h"
#endif

#ifndef RFOUNDRY_GIT
#define RFOUNDRY_GIT ""
#endif
#ifndef RFOUNDRY_GIT_TIME
#define RFOUNDRY_GIT_TIME 0u
#endif
#ifndef M17LINK_PROFILE_NAME
#define M17LINK_PROFILE_NAME ""	// the build names its profile with M17LINK_PROFILE=<name> (features.mk); else unknown
#endif

static void copy(char *dst, size_t cap, const char *src)
{
	size_t k = 0;
	for (; src != NULL && src[k] != '\0' && k + 1 < cap; k++)
		dst[k] = src[k];
	dst[k] = '\0';
}

// ---- providers ------------------------------------------------------------------------------------------------------

static void p_ident(m17l_diag_snap_t *s)
{
	copy(s->version, sizeof s->version, RFOUNDRY_GIT);
	copy(s->profile, sizeof s->profile, M17LINK_PROFILE_NAME);
	copy(s->board, sizeof s->board, board.name);
	copy(s->preset, sizeof s->preset, build_preset);
	s->git_time = RFOUNDRY_GIT_TIME != 0u ? (uint32_t)RFOUNDRY_GIT_TIME : M17L_DIAG_U32_NONE;
#if CONFIG_CRASH_LOG
	bool dirty = false;
	uint32_t id = crash_build_id(RFOUNDRY_GIT, &dirty);
	if (id != 0) {
		s->build_id = id;
		s->dirty = dirty ? 1u : 0u;
	}
#endif
}

static void p_reset(m17l_diag_snap_t *s)
{
#if CONFIG_CRASH_LOG
	const crash_reset_t *x = crash_reset();
	if (x != NULL) {
		s->reset_cause = x->cause;
		s->reset_why = x->why;
		s->prev_uptime_ms = x->uptime_ms;
		copy(s->reset_name, sizeof s->reset_name, crash_reset_name(x->cause));
	}
	const crash_record_t *r = crash_last();
	s->crash_valid = r != NULL ? 1u : 0u;
	if (r != NULL) {
		s->crash_kind = r->kind;
		size_t k = 0;
		for (; k < CRASH_TASK_LEN && k + 1 < sizeof s->crash_task && r->task[k] != '\0'; k++)
			s->crash_task[k] = r->task[k];
		s->crash_task[k] = '\0';
	}
#else
	(void)s;
#endif
}

static void p_heap(m17l_diag_snap_t *s)
{
	s->heap_total = (uint32_t)configTOTAL_HEAP_SIZE;
	s->heap_free = (uint32_t)xPortGetFreeHeapSize();
	s->heap_min_free = (uint32_t)xPortGetMinimumEverFreeHeapSize();
#if CONFIG_M17LINK_DEVDIAG >= 2
	// heap_4's statistics walk its free list with the scheduler suspended: a few blocks, no memory scan
	HeapStats_t h;
	vPortGetHeapStats(&h);
	s->heap_largest = (uint32_t)h.xSizeOfLargestFreeBlockInBytes;
	s->heap_allocs = (uint32_t)h.xNumberOfSuccessfulAllocations;
	s->heap_frees = (uint32_t)h.xNumberOfSuccessfulFrees;
#endif
}

#if CONFIG_TASK_STACKS
static task_stack_t stk_buf[TASK_STACK_MAX] M17LINK_COLD;	// static, not on the UI task's small stack; used under snap_busy only

static void p_stacks(m17l_diag_snap_t *s)
{
	unsigned untracked = 0, n = task_stack_snapshot(stk_buf, TASK_STACK_MAX, &untracked), least = 0, warn = 0;
	for (unsigned i = 0; i < n; i++) {
		if (stk_buf[i].free_bytes < stk_buf[least].free_bytes)
			least = i;
		warn += stk_buf[i].free_bytes < M17L_DIAG_STACK_WARN;
	}
	s->stk_count = (uint8_t)n;
	s->stk_untracked = (uint8_t)(untracked > 254u ? 254u : untracked);
	s->stk_warn = (uint8_t)warn;
	if (n > 0) {
		s->stk_min_free = stk_buf[least].free_bytes;
		copy(s->stk_min_task, sizeof s->stk_min_task, stk_buf[least].name);
	}
}
#endif

static const radio_view_t *view_now;	// the view the caller passed in (the debug link's or the UI's)

static void p_battery(m17l_diag_snap_t *s)
{
	const radio_view_t *v = view_now;
	if (v == NULL || !board_has_battery())
		return;
	if (v->battery_mv != 0)
		s->batt_mv = v->battery_mv;
	s->batt_pct = v->battery_pct;	// the board's curve; 0 also means unknown there
	s->batt_level = v->battery <= RADIO_BATT_CRITICAL ? v->battery : M17L_DIAG_U8_NONE;
	// charging: hal_power_t has no charge state, so it stays unknown
}

static void p_gps(m17l_diag_snap_t *s)
{
#if CONFIG_GPS
	uint32_t good, bad, bytes, baud, now = hal_millis();
	s->gps_present = board_has_gps() ? 1u : 0u;
	s->gps_running = board_gps_running() ? 1u : 0u;
	s->gps_enabled = position_gps_enabled() ? 1u : 0u;
	board_gps_counts(&good, &bad, &bytes, &baud);
	s->nmea_good = good;
	s->nmea_bad = bad;
	position_gps_t g;	// holds a position: only its fix flag, satellite count and mode leave this function
	if (position_gps(&g, now)) {
		s->gps_fix = g.fix ? 1u : 0u;
		s->gps_sats = g.sats;
		s->gps_mode = g.mode;
	}
	position_fix_t f;	// the same: only the time of the fix is used
	if (position_fix(&f, now) == POSITION_SRC_GPS && now >= f.ms)
		s->gps_fix_age_ms = now - f.ms;
	memset(&g, 0, sizeof g);
	memset(&f, 0, sizeof f);
#else
	s->gps_present = 0;
#endif
}

static void p_msgs(m17l_diag_snap_t *s)
{
#if CONFIG_M17LINK_APPS
	const m17l_apps_t *a = m17l_rf_apps();
	if (a == NULL)
		return;
	// two bytes the UI task owns, read without its lock: at worst one tick stale
	s->msg_inbox = a->msgr.n_inbox;
	s->msg_inbox_cap = (uint8_t)M17L_MSGR_INBOX;
	s->msg_sent = a->msgr.n_sent;
	s->msg_sent_cap = (uint8_t)M17L_MSGR_SENT;
#else
	(void)s;
#endif
}

#if CONFIG_M17LINK_DEVDIAG >= 2
// The built-in audio figures: the voice engine's own counters (as the Radio health screen shows them)
static void p_audio_builtin(m17l_diag_audio_t *a)
{
#if CONFIG_M17 && CONFIG_M17_VOICE
	m17_voice_counts_t vc;
	m17VoiceGetCounts(&vc);
	a->underruns = vc.rx_underruns + vc.tx_underruns;
	a->overruns = vc.rx_dropped + vc.tx_dropped;
	a->present |= M17L_DA_UNDERRUN | M17L_DA_OVERRUN;
#if CONFIG_M17LINK_C2_1600
	m17_voice_1600_counts_t c;
	m17VoiceGet1600Counts(&c);
	a->codec = m17VoiceTx1600Setting() ? M17L_DA_CODEC_C2_1600 : M17L_DA_CODEC_C2_3200;
	a->enc_us_avg = c.enc_us_avg;
	a->enc_us_peak = c.enc_us_peak;
	a->dec_us_avg = c.dec_us_avg;
	a->dec_us_peak = c.dec_us_peak;
	a->peak_us = c.enc_us_peak > c.dec_us_peak ? c.enc_us_peak : c.dec_us_peak;
	a->late = c.late;
	a->present |= M17L_DA_CODEC | M17L_DA_ENC_US | M17L_DA_DEC_US | M17L_DA_PEAK_US | M17L_DA_LATE;
#endif
#else
	(void)a;
#endif
}
#endif

// ---- the radio's instance -------------------------------------------------------------------------------------------

static m17l_errlog_t err_log;		// RAM only, zero at start (no init needed)
static m17l_diag_state_t diag_state;
static m17l_diag_snap_t snap_buf M17LINK_COLD;	// the debug link's snapshot (not on the host task's stack)
#if CONFIG_M17LINK_DEVDIAG >= 2
static m17l_errlog_t log_copy;		// the error log as section 52 formats it
#endif
static volatile bool snap_busy;

static bool take(const radio_view_t *v, m17l_diag_snap_t *s)
{
	taskENTER_CRITICAL();
	bool mine = !snap_busy;
	if (mine)
		snap_busy = true;
	taskEXIT_CRITICAL();
	if (!mine)
		return false;	// another task's snapshot is running: the caller shows the last one it has
	// Each part is a direct call: no pointer call, so the stack checker sees exactly these paths
	view_now = v;
	m17l_diag_begin(&diag_state, s, (uint8_t)CONFIG_M17LINK_DEVDIAG, 0);
	p_ident(s);
	m17l_diag_clock(&diag_state, s, hal_millis());
	p_reset(s);
	p_heap(s);
#if CONFIG_TASK_STACKS
	p_stacks(s);
#endif
	p_battery(s);
	p_gps(s);
	p_msgs(s);
#if CONFIG_M17LINK_DEVDIAG >= 2
	p_audio_builtin(&s->audio);
#endif
	view_now = NULL;
	taskENTER_CRITICAL();	// the error log: derived events and its summary
	m17l_diag_finish(&diag_state, &err_log, s, 1u);
	taskEXIT_CRITICAL();
	snap_busy = false;
	return true;
}

bool m17l_devdiag_snapshot(m17l_diag_snap_t *s)
{
	return take(ui_view(), s);
}

void m17l_devdiag_error(uint8_t subsys, uint16_t code, uint8_t sev)
{
	uint32_t t = hal_millis() / 1000u;	// within the current 49.7-day period; the snapshot's uptime extends it
	taskENTER_CRITICAL();
	m17l_errlog_add(&err_log, subsys, code, sev, t, 1);
	taskEXIT_CRITICAL();
}

void m17link_devdiag_view(const radio_view_t *v, dl_text_t *t)
{
	if (!take(v, &snap_buf)) {
		dl_text(t, "dd.built=1\ndd.busy=1\n");
		return;
	}
	m17l_diag_format_main(&snap_buf, t);
}

#if CONFIG_M17LINK_DEVDIAG >= 2
void m17link_devdiag_audio_view(const radio_view_t *v, dl_text_t *t)
{
	if (!take(v, &snap_buf)) {
		dl_text(t, "da.built=1\nda.busy=1\n");
		return;
	}
	m17l_diag_format_audio(&snap_buf, t);
}

void m17link_devdiag_err_view(const radio_view_t *v, dl_text_t *t)
{
	if (!take(v, &snap_buf)) {
		dl_text(t, "de.built=1\nde.busy=1\n");
		return;
	}
	taskENTER_CRITICAL();
	log_copy = err_log;	// 212 bytes copied with interrupts off: the formatter then reads a stable copy
	taskEXIT_CRITICAL();
	m17l_diag_format_err(&snap_buf, &log_copy, t);
}

#if M17L_DIAG_ATEST
// Section 53: the Audio Test's own telemetry, read through its kv interface (IR-22C-3). Its values are a seqlocked
// copy the Audio Test makes for other tasks (m17l_atest_view); nothing here starts, stops or changes a test
void ui_m17a_atest_kv(void (*kv)(void *ctx, const char *key, const char *value), void *ctx);	// m17link_atest_ui.c

void m17link_devdiag_atest_view(const radio_view_t *v, dl_text_t *t)
{
	(void)v;
	static m17l_diag_atest_out_t out;	// the host task's only: one request at a time
	m17l_diag_atest_begin(&out, t, diag_state.seq);
	ui_m17a_atest_kv(m17l_diag_atest_kv, &out);
	m17l_diag_atest_end(&out);
}
#endif
#endif

#endif
