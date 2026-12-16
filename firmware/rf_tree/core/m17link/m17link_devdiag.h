// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Device diagnostics (Phase 26A, overlay 1400): one fixed-size, versioned, read-only snapshot of the radio's
// application-level health, taken on demand. Nothing runs in the background, nothing is written to flash, no memory
// address or memory content is reported, and no position, message text, callsign list or audio is copied.
//
//   providers (m17link_devdiag_rf.c on the radio, synthetic ones in the host tests)
//        |  each fills its own part of the snapshot; a NULL provider leaves that part "unknown"
//        v
//   m17l_diag_collect()  -->  m17l_diag_snap_t  -->  m17l_diag_format_main / _ext  (debug link sections 50, 51)
//                                    |         -->  m17l_diag_value()               (the Device info screen)
//                                    +-- derived events --> m17l_errlog_t (bounded, RAM only)
//
// Build switch CONFIG_M17LINK_DEVDIAG: 0 off (default, the image is unchanged), 1 minimal (identity, uptime, reset,
// heap, battery, GPS state, message store, error log summary; section 50 and the screen), 2 full (adds the RTOS heap
// statistics, the audio interface in section 51 and the error log entries in section 52). docs/phase26a/TELEMETRY_SCHEMA.md lists
// every key. This file has no RTOS or board dependency: the host tests build it.
#ifndef M17LINK_DEVDIAG_H
#define M17LINK_DEVDIAG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "debuglink/dl_fmt.h"

#ifndef CONFIG_M17LINK_DEVDIAG
#define CONFIG_M17LINK_DEVDIAG	0
#endif

#define M17L_DIAG_SCHEMA	1u	// bumped when a key changes meaning or goes away; new keys keep it
#define M17L_DIAG_MODULE_VER	"1.0.0"	// the module's own version (Device info: "Diagnostics")

// "unknown" sentinels: a field holding one is shown as "-" and exported as null
#define M17L_DIAG_U32_NONE	0xFFFFFFFFu
#define M17L_DIAG_U16_NONE	0xFFFFu
#define M17L_DIAG_U8_NONE	0xFFu

#define M17L_DIAG_VER_LEN	32	// firmware version text ("606f3fe-dirty" and the like), NUL included
#define M17L_DIAG_NAME_LEN	16	// profile, board, preset and task names, NUL included

// ---- the audio figures (versioned; docs/phase26a/AUDIO_INTERFACE.md) -----------------------------------------------

#define M17L_DIAG_AUDIO_IFACE	1u	// this struct's layout; a provider with another number is ignored (host tests)
// present: which fields the provider filled (the rest stay at their sentinel)
#define M17L_DA_CODEC		0x0001u
#define M17L_DA_ENC_US		0x0002u	// enc_us_avg, enc_us_peak
#define M17L_DA_DEC_US		0x0004u	// dec_us_avg, dec_us_peak
#define M17L_DA_ENC_CYC		0x0008u
#define M17L_DA_DEC_CYC		0x0010u
#define M17L_DA_PEAK_US		0x0020u
#define M17L_DA_BUF		0x0040u	// buf_used, buf_cap
#define M17L_DA_UNDERRUN	0x0080u
#define M17L_DA_OVERRUN		0x0100u
#define M17L_DA_SATURATION	0x0200u
#define M17L_DA_LATE		0x0400u
#define M17L_DA_TEST		0x0800u
enum { M17L_DA_CODEC_UNKNOWN, M17L_DA_CODEC_C2_3200, M17L_DA_CODEC_C2_1600 };
enum { M17L_DA_TEST_IDLE, M17L_DA_TEST_RECORDING, M17L_DA_TEST_PROCESSING, M17L_DA_TEST_PLAYING, M17L_DA_TEST_DONE,
	M17L_DA_TEST_ERROR };

typedef struct {
	uint16_t iface;		// M17L_DIAG_AUDIO_IFACE
	uint16_t present;	// M17L_DA_* bits
	uint8_t codec;		// M17L_DA_CODEC_*
	uint8_t test_state;	// M17L_DA_TEST_*: unused on the radio (the Audio Test reports in section 53)
	uint16_t buf_used, buf_cap;	// audio queue occupancy, in frames
	uint32_t enc_us_avg, enc_us_peak, dec_us_avg, dec_us_peak;	// per 20 ms half, microseconds
	uint32_t enc_cycles, dec_cycles;	// CPU cycles per frame, where the provider counts them
	uint32_t peak_us;	// longest processing step seen, microseconds
	uint32_t underruns, overruns, saturations, late;	// counts since start
} m17l_diag_audio_t;

// ---- the bounded error log (RAM only, cleared at power-on) --------------------------------------------------------

#define M17L_ERRLOG_N		16u	// entries; 12 B each
enum { M17L_SUB_SYS = 1, M17L_SUB_MEM, M17L_SUB_STACK, M17L_SUB_AUDIO, M17L_SUB_CODEC, M17L_SUB_GPS, M17L_SUB_BATT,
	M17L_SUB_RADIO, M17L_SUB_MSG, M17L_SUB_UI, M17L_SUB_DIAG, M17L_SUB_COUNT };
enum { M17L_SEV_INFO, M17L_SEV_WARN, M17L_SEV_ERROR };
// Codes the snapshot derives itself (other modules use their own, documented in ERROR_LOG.md)
enum {
	M17L_E_SYS_RESET_WATCHDOG = 1, M17L_E_SYS_RESET_BROWNOUT = 2, M17L_E_SYS_CRASH_RECORD = 3,
	M17L_E_MEM_HEAP_LOW = 1,
	M17L_E_STACK_LOW = 1,
	M17L_E_AUDIO_UNDERRUN = 1, M17L_E_AUDIO_OVERRUN = 2, M17L_E_AUDIO_SATURATION = 3,
	M17L_E_CODEC_LATE = 1,
	M17L_E_GPS_NMEA_BAD = 1,
	M17L_E_BATT_LOW = 1, M17L_E_BATT_CRITICAL = 2,
	M17L_E_DIAG_COUNTER_RESET = 1,
};

typedef struct {
	uint32_t t_s;		// uptime in seconds when it was last seen
	uint16_t code;
	uint16_t count;		// repetitions, saturating at 0xFFFF
	uint8_t subsys;		// M17L_SUB_*
	uint8_t sev;		// M17L_SEV_*
	uint16_t first_s;	// uptime in seconds (saturating) when first seen
} m17l_err_t;

typedef struct {
	m17l_err_t e[M17L_ERRLOG_N];
	uint8_t used;		// entries in use, 0..M17L_ERRLOG_N
	uint8_t next;		// the slot a new entry takes when full (the oldest)
	uint32_t total;		// events recorded (repetitions included), saturating
	uint32_t dropped;	// events lost: an evicted entry's count, or a bad argument; saturating
	uint32_t evicted;	// entries overwritten, saturating
	uint32_t saturated;	// repetitions not counted because an entry's count was at 0xFFFF
} m17l_errlog_t;

void m17l_errlog_init(m17l_errlog_t *l);
// Record times events of (subsys, code); an entry with the same pair counts them, else a new entry (evicting the
// oldest when full). O(M17L_ERRLOG_N), no allocation. Not reentrant: the caller locks
void m17l_errlog_add(m17l_errlog_t *l, uint8_t subsys, uint16_t code, uint8_t sev, uint32_t t_s, uint32_t times);

// ---- the snapshot --------------------------------------------------------------------------------------------------

typedef struct {
	uint8_t schema;		// M17L_DIAG_SCHEMA
	uint8_t level;		// CONFIG_M17LINK_DEVDIAG of the build that made it
	uint8_t synthetic;	// 1: made by synthetic providers (host tests, demo), never a radio reading
	uint8_t first;		// 1: the first snapshot since start
	uint32_t seq;		// snapshots since start
	// identity
	char version[M17L_DIAG_VER_LEN];
	char profile[M17L_DIAG_NAME_LEN];
	char board[M17L_DIAG_NAME_LEN];
	char preset[M17L_DIAG_NAME_LEN];
	uint32_t git_time;	// commit time of the build (Unix seconds), NONE when unknown
	uint32_t build_id;	// the commit's first 8 hex digits as a number (crash_build_id), NONE
	uint8_t dirty;		// 1 built with local changes (the overlays), NONE
	// uptime (32-bit millisecond clock extended across its 49.7-day wrap, see m17l_diag_collect)
	uint32_t ms_now;
	uint16_t wraps;
	uint32_t uptime_s;
	// why this start happened (crash log), no registers or stack words
	uint8_t reset_cause;	// CRASH_RESET_* as the crash log numbers it, NONE
	uint8_t reset_why;	// CRASH_WHY_*, NONE
	uint8_t crash_valid;	// a crash record from before this start: 1/0, NONE without the crash log
	uint8_t crash_kind;	// CRASH_KIND_*, NONE
	char reset_name[M17L_DIAG_NAME_LEN];	// "power", "watchdog", ... as the crash log names it
	char crash_task[M17L_DIAG_NAME_LEN];	// the task the crash record names
	uint32_t prev_uptime_ms;	// how long the run before lasted
	// memory (runtime; linker figures come from the build record on the host)
	uint32_t heap_total, heap_free, heap_min_free, heap_largest, heap_allocs, heap_frees;
	// stacks (summary; per task in section 49 m17_stack)
	uint8_t stk_count, stk_untracked, stk_warn;
	char stk_min_task[M17L_DIAG_NAME_LEN];
	uint32_t stk_min_free;	// bytes
	// battery
	uint16_t batt_mv, supply_mv;
	uint8_t batt_pct;	// the board's own curve, not a capacity estimate
	uint8_t batt_level;	// 0 ok, 1 low, 2 critical (the radio's warnings), NONE
	uint8_t charging;	// NONE: the DM32's power interface does not report charging
	// GPS (state only: no coordinates are ever copied here)
	uint8_t gps_present, gps_enabled, gps_running, gps_fix, gps_sats, gps_mode;
	uint32_t gps_fix_age_ms;
	uint32_t nmea_good, nmea_bad;
	// message store (RAM only)
	uint8_t msg_inbox, msg_inbox_cap, msg_sent, msg_sent_cap;
	// audio (the struct above: on the radio, the voice engine's own counters, level 2 only)
	m17l_diag_audio_t audio;
	uint8_t audio_source;	// 0 none, 1 the voice engine's counters (the radio), 2 a test provider (host only)
	// error log summary (entries in section 52)
	uint8_t err_used;
	uint32_t err_total, err_dropped, err_evicted;
	uint8_t err_max_sev;	// NONE when empty
} m17l_diag_snap_t;

// One provider per part (host tests and the simulator). Each writes only its own fields; NULL leaves them unknown
typedef struct {
	void (*ident)(m17l_diag_snap_t *s);
	uint32_t (*millis)(void);
	void (*reset)(m17l_diag_snap_t *s);
	void (*heap)(m17l_diag_snap_t *s);
	void (*stacks)(m17l_diag_snap_t *s);
	void (*battery)(m17l_diag_snap_t *s);
	void (*gps)(m17l_diag_snap_t *s);
	void (*msgs)(m17l_diag_snap_t *s);
	void (*audio)(m17l_diag_audio_t *a);	// fills the fields it declares in a->present
	// The error log's lock (the radio: a critical section; NULL in the host tests). Held only while the collector
	// derives events and copies the log's summary, never while a provider runs
	void (*lock)(void);
	void (*unlock)(void);
	uint8_t audio_source;
	uint8_t level;		// 1 minimal, 2 full
	uint8_t synthetic;
} m17l_diag_providers_t;

// What the collector keeps between snapshots (counters for derived events, the clock's wraps), RAM only
typedef struct {
	uint32_t seq;
	uint32_t last_ms;
	uint16_t wraps;
	bool started;
	bool heap_low, stack_low, batt_low, batt_crit;
	uint32_t underruns, overruns, saturations, late, nmea_bad;
	uint32_t counter_resets;
} m17l_diag_state_t;

#define M17L_DIAG_HEAP_LOW	1024u	// heap's least free below this: a MEM warning
#define M17L_DIAG_STACK_WARN	128u	// as m17_stack: a task below this many free bytes

void m17l_diag_state_init(m17l_diag_state_t *st);
// Take one snapshot in three steps, with the caller filling its parts in between:
//   m17l_diag_begin    every field set to unknown, the sequence number
//   m17l_diag_clock    the millisecond clock, extended across its wrap
//   (the caller fills identity, reset, heap, stacks, battery, GPS, messages, audio: each part only its own fields)
//   m17l_diag_finish   names terminated, the audio part masked to what it declares, events derived into log (may be
//                      NULL), the log's summary. The caller holds the log's lock around this step
// Bounded: no loop over memory, no allocation, under 200 B of stack (the snapshot is the caller's)
void m17l_diag_begin(m17l_diag_state_t *st, m17l_diag_snap_t *s, uint8_t level, uint8_t synthetic);
void m17l_diag_clock(m17l_diag_state_t *st, m17l_diag_snap_t *s, uint32_t ms);
void m17l_diag_finish(m17l_diag_state_t *st, m17l_errlog_t *log, m17l_diag_snap_t *s, uint8_t audio_source);
#if defined(M17L_DIAG_HOST) || defined(M17L_DIAG_PROVIDERS)
// The same through a provider table (host tests, the simulator). Not built for the radio
void m17l_diag_collect(const m17l_diag_providers_t *p, m17l_diag_state_t *st, m17l_errlog_t *log,
		       m17l_diag_snap_t *s);
#endif

// ---- output ------------------------------------------------------------------------------------------------------

// Debug link sections as key=value lines: 50 "m17_diag" (every level: dd.*), 51 "m17_diag_audio" (full: da.*) and 52
// "m17_diag_err" (full: the error entries, de.*). Each line is one dl_text piece, so a reply that fills drops whole
// lines (t->full). Each fits the debug link's 1024 B reply at its widest values (host test)
void m17l_diag_format_main(const m17l_diag_snap_t *s, dl_text_t *t);
void m17l_diag_format_audio(const m17l_diag_snap_t *s, dl_text_t *t);
void m17l_diag_format_err(const m17l_diag_snap_t *s, const m17l_errlog_t *log, dl_text_t *t);

// The Device info screen's rows (the labels are the screen's, translated there)
enum {
	M17L_DR_PRODUCT, M17L_DR_FIRMWARE, M17L_DR_COMMIT, M17L_DR_PROFILE, M17L_DR_BUILD, M17L_DR_HARDWARE,
	M17L_DR_UPTIME, M17L_DR_RESET, M17L_DR_CRASH, M17L_DR_DIAG,
	M17L_DR_HEAP_FREE, M17L_DR_HEAP_MIN, M17L_DR_STACK_MIN,
	M17L_DR_BATT_V, M17L_DR_BATT_PCT, M17L_DR_BATT_WARN, M17L_DR_CHARGING,
	M17L_DR_GPS, M17L_DR_GPS_FIX, M17L_DR_GPS_SATS, M17L_DR_GPS_AGE,
	M17L_DR_MSGS, M17L_DR_CODEC, M17L_DR_AUDIO_ERR, M17L_DR_ERRORS, M17L_DR_ERR_DROPPED,
	M17L_DR_COUNT
};
// Row r's value as ASCII text (out, len bytes). Returns false when it is unknown (out then holds "-")
bool m17l_diag_value(const m17l_diag_snap_t *s, unsigned r, char *out, size_t len);

// ---- the Audio Test's telemetry (Phase 22C, overlay 1300): section 53 m17_diag_atest -------------------------------
// The Audio Test gives its own 22 "atest.*" keys (ui_m17a_atest_kv, telemetry version 1). This section passes them
// on as they are, but only the 22 documented keys, once each, each value [0-9a-z_?] and at most M17L_ATEST_VAL_MAX
// characters; anything else is dropped and counted (dat.dropped). Nothing in them is audio
#define M17L_ATEST_KEYS		22u
#define M17L_ATEST_VAL_MAX	12u
typedef struct {
	dl_text_t *t;
	uint8_t kept, dropped;
	uint32_t seen;		// bit i: key i of the list was given (a repeat is dropped)
} m17l_diag_atest_out_t;
void m17l_diag_atest_begin(m17l_diag_atest_out_t *o, dl_text_t *t, uint32_t seq);
// The Audio Test's kv callback: ctx is the m17l_diag_atest_out_t. Bounded: 22 string compares, one line
void m17l_diag_atest_kv(void *ctx, const char *key, const char *value);
void m17l_diag_atest_end(m17l_diag_atest_out_t *o);

// ---- the radio's instance (m17link_devdiag_rf.c, CONFIG_M17LINK_DEVDIAG only) ---------------------------------------
#if CONFIG_M17LINK_DEVDIAG
// Record an event in the radio's error log (any task, not from an interrupt). For other modules' error paths
void m17l_devdiag_error(uint8_t subsys, uint16_t code, uint8_t sev);
// Take a snapshot into s (any task; serialized inside). Returns false when another snapshot is in progress
bool m17l_devdiag_snapshot(m17l_diag_snap_t *s);
#endif

#endif
