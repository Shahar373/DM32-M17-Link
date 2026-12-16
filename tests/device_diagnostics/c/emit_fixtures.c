/* SPDX-License-Identifier: MIT */
/* Writes the SYNTHETIC debug-link answers the host collector's demo and tests read
 * (tools/device-diagnostics/fixtures/<scenario>.txt): sections 50 m17_diag, 51 m17_diag_audio and 52 m17_diag_err
 * exactly as the firmware's formatters print them (firmware/rf_tree/core/m17link/m17link_devdiag.c), from synthetic
 * providers. No radio. Every value here is invented; each file says so in its first lines.
 *
 *   emit_fixtures OUTDIR
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "m17link/m17link_devdiag.h"

typedef struct {
	const char *name, *about;
	uint8_t level;
	int gps, msgs, batt, audio, heap_stats;
	uint32_t ms;		/* the millisecond clock at the last snapshot */
	uint16_t batt_mv;
	uint8_t batt_pct, batt_level;
	uint32_t heap_free, heap_min;
	uint32_t stk_min;
	uint8_t stk_warn;
	const char *stk_task;
	uint32_t underruns, late, nmea_bad;
	int watchdog, crash;
	unsigned extra_errors;	/* events from other modules (synthetic), to fill the log */
} scenario_t;

static const scenario_t *cur;
static uint32_t now_ms;

static void p_ident(m17l_diag_snap_t *s)
{
	strcpy(s->version, "606f3fe-dirty");
	strcpy(s->profile, "m17link-lean");
	strcpy(s->board, "DM-32UV");
	strcpy(s->preset, "custom");
	s->git_time = 1765843200u;
	s->build_id = 0x0606f3feu;
	s->dirty = 1;
}
static uint32_t p_millis(void) { return now_ms; }
static void p_reset(m17l_diag_snap_t *s)
{
	strcpy(s->reset_name, cur->watchdog ? "watchdog" : "power");
	s->reset_cause = cur->watchdog ? 2 : 0;
	s->reset_why = M17L_DIAG_U8_NONE;
	s->crash_valid = (uint8_t)cur->crash;
	s->crash_kind = cur->crash ? 1 : M17L_DIAG_U8_NONE;
	if (cur->crash)
		strcpy(s->crash_task, "ui");
	s->prev_uptime_ms = cur->watchdog ? 7215000u : M17L_DIAG_U32_NONE;
}
static void p_heap(m17l_diag_snap_t *s)
{
	s->heap_total = 33152;
	s->heap_free = cur->heap_free;
	s->heap_min_free = cur->heap_min;
	if (cur->heap_stats) {
		s->heap_largest = cur->heap_free - 320;
		s->heap_allocs = 63;
		s->heap_frees = 4;
	}
}
static void p_stacks(m17l_diag_snap_t *s)
{
	s->stk_count = 11;
	s->stk_untracked = 0;
	s->stk_warn = cur->stk_warn;
	s->stk_min_free = cur->stk_min;
	strcpy(s->stk_min_task, cur->stk_task);
}
static void p_batt(m17l_diag_snap_t *s)
{
	if (!cur->batt)
		return;
	s->batt_mv = cur->batt_mv;
	s->batt_pct = cur->batt_pct;
	s->batt_level = cur->batt_level;
	s->supply_mv = cur->batt_mv;
}
static void p_gps(m17l_diag_snap_t *s)
{
	if (!cur->gps) {
		s->gps_present = 0;
		return;
	}
	s->gps_present = 1;
	s->gps_enabled = 1;
	s->gps_running = 1;
	s->gps_fix = 1;
	s->gps_sats = 8;
	s->gps_fix_age_ms = 900;
	s->nmea_good = now_ms / 1000u;
	s->nmea_bad = cur->nmea_bad;
}
static void p_msgs(m17l_diag_snap_t *s)
{
	if (!cur->msgs)
		return;
	s->msg_inbox = 3;
	s->msg_inbox_cap = 12;
	s->msg_sent = 1;
	s->msg_sent_cap = 8;
}
static void p_audio(m17l_diag_audio_t *a)
{
	if (!cur->audio)
		return;
	a->iface = M17L_DIAG_AUDIO_IFACE;
	a->present = M17L_DA_CODEC | M17L_DA_ENC_US | M17L_DA_DEC_US | M17L_DA_UNDERRUN | M17L_DA_OVERRUN | M17L_DA_LATE;
	a->codec = M17L_DA_CODEC_C2_3200;
	a->enc_us_avg = 6100;
	a->enc_us_peak = 9800;
	a->dec_us_avg = 3900;
	a->dec_us_peak = 6400;
	a->underruns = cur->underruns;
	a->overruns = 0;
	a->late = cur->late;
}

static int emit(const char *dir, const scenario_t *sc)
{
	static m17l_errlog_t log;
	static m17l_diag_state_t st;
	static m17l_diag_snap_t s;
	m17l_errlog_init(&log);
	m17l_diag_state_init(&st);
	cur = sc;
	m17l_diag_providers_t p = {
		.ident = p_ident, .millis = p_millis, .reset = p_reset, .heap = p_heap, .stacks = p_stacks,
		.battery = p_batt, .gps = p_gps, .msgs = p_msgs, .audio = p_audio,
		.audio_source = 1, .level = sc->level, .synthetic = 1,
	};
	/* a first snapshot one second after start (the clock's wrap is covered by devdiag_test.c) */
	now_ms = 1000u;
	m17l_diag_collect(&p, &st, &log, &s);
	for (unsigned i = 0; i < sc->extra_errors; i++)
		m17l_errlog_add(&log, (uint8_t)(M17L_SUB_RADIO + i % 3u), (uint16_t)(10u + i), M17L_SEV_WARN,
				sc->ms / 1000u - 30u + i, 1u + i % 4u);
	now_ms = sc->ms;
	m17l_diag_collect(&p, &st, &log, &s);

	char path[512], buf[1024];
	snprintf(path, sizeof path, "%s/%s.txt", dir, sc->name);
	FILE *f = fopen(path, "w");
	if (f == NULL)
		return 1;
	fprintf(f, "# SYNTHETIC debug-link answers (tests/device_diagnostics/c/emit_fixtures.c): %s\n", sc->about);
	fprintf(f, "# Made by the firmware's own formatters from invented values. NOT a radio reading\n");
	dl_text_t t;
	fprintf(f, "## view m17_diag\n");
	dl_text_init(&t, buf, sizeof buf);
	m17l_diag_format_main(&s, &t);
	fwrite(buf, 1, t.len, f);
	if (sc->level >= 2) {
		fprintf(f, "## view m17_diag_audio\n");
		dl_text_init(&t, buf, sizeof buf);
		m17l_diag_format_audio(&s, &t);
		fwrite(buf, 1, t.len, f);
		fprintf(f, "## view m17_diag_err\n");
		dl_text_init(&t, buf, sizeof buf);
		m17l_diag_format_err(&s, &log, &t);
		fwrite(buf, 1, t.len, f);
	}
	/* Section 53, as a build with the Audio Test (overlay 1300) gives it: invented values through the real formatter */
	if (sc->level >= 2 && sc->audio) {
		static const char *const k[][2] = {
			{ "atest.version", "1" }, { "atest.level", "3" }, { "atest.state", "recorded" }, { "atest.mode", "3200" },
			{ "atest.play", "3200" }, { "atest.source", "test_signal" }, { "atest.last_error", "none" },
			{ "atest.pool_bytes", "8192" }, { "atest.pool_used", "2400" }, { "atest.codec_last_us", "5900" },
			{ "atest.codec_max_us", "9700" }, { "atest.codec_avg_us", "6050" }, { "atest.saturated", "0" },
			{ "atest.out_clipped", "0" }, { "atest.underruns", "0" }, { "atest.overruns", "0" },
			{ "atest.blocks", "450" }, { "atest.sessions", "3" }, { "atest.cycles", "1" }, { "atest.errors", "0" },
			{ "atest.rec_ms", "3000" }, { "atest.cap_ms", "16000" },
		};
		m17l_diag_atest_out_t o;
		fprintf(f, "## view m17_diag_atest\n");
		dl_text_init(&t, buf, sizeof buf);
		m17l_diag_atest_begin(&o, &t, s.seq);
		for (size_t i = 0; i < sizeof k / sizeof k[0]; i++)
			m17l_diag_atest_kv(&o, k[i][0], strcmp(sc->name, "stressed") == 0 && i == 6 ? "preempted" : k[i][1]);
		m17l_diag_atest_end(&o);
		fwrite(buf, 1, t.len, f);
	}
	/* RadioFoundry/overlay 0601's m17_stack section (not this module's): per-task lowest free stack, bytes. The
	 * figures are lean's static free plus its margin (tools/firmware-validation/data/sim_m17_stack.txt), the
	 * scenario's lowest task set to its value */
	static const struct { const char *n; unsigned b; } tasks[] = {
		{ "start", 824 }, { "host", 1356 }, { "input", 524 }, { "radio", 864 }, { "ui", 768 }, { "audio", 1748 },
		{ "dmr", 836 }, { "dmrrf", 564 }, { "gps", 1116 }, { "Tmr_Svc", 660 }, { "IDLE", 248 },
	};
	fprintf(f, "## view m17_stack\nm17_stack.built=1\nm17_stack.schema=1\nm17_stack.units=bytes\nm17_stack.valid=1\n"
		"m17_stack.count=11\nm17_stack.untracked=0\nm17_stack.warn_tasks=%u\nm17_stack.min_free=%lu\n"
		"m17_stack.min_task=%s\n", (unsigned)sc->stk_warn, (unsigned long)sc->stk_min, sc->stk_task);
	for (size_t i = 0; i < sizeof tasks / sizeof tasks[0]; i++)
		fprintf(f, "stk.%s=%u\n", tasks[i].n, strcmp(tasks[i].n, sc->stk_task) == 0 ? (unsigned)sc->stk_min
			: tasks[i].b);
	fprintf(f, "m17_stack.heap_free=%lu\nm17_stack.heap_min_free=%lu\nm17_stack.irq_free=1624\n",
		(unsigned long)sc->heap_free, (unsigned long)sc->heap_min);
	fclose(f);
	return 0;
}

static const scenario_t SC[] = {
	{ "healthy_before", "a healthy radio after 10 minutes (level 2)", 2, 1, 1, 1, 1, 1,
	  600500u, 7920, 82, 0, 4300, 4012, 248, 0, "IDLE", 0, 0, 0, 0, 0, 0 },
	{ "healthy_after", "the same radio after 10 hours of receive (level 2)", 2, 1, 1, 1, 1, 1,
	  36000500u, 7610, 58, 0, 4296, 3888, 248, 0, "IDLE", 3, 1, 2, 0, 0, 0 },
	{ "stressed", "low battery, a watchdog reset, a crash record, low heap and stack, a full error log (level 2)", 2,
	  1, 1, 1, 1, 1, 7300000u, 6650, 9, 2, 900, 700, 96, 1, "dmrrf", 41, 7, 3, 1, 1, 14 },
	{ "minimal", "a minimal build (level 1) on a radio without GPS, messenger or battery reading", 1, 0, 0, 0, 0, 0,
	  95000u, 0, 0, 0, 4300, 4100, 248, 0, "IDLE", 0, 0, 0, 0, 0, 0 },
};

int main(int argc, char **argv)
{
	if (argc != 2) {
		fprintf(stderr, "usage: emit_fixtures OUTDIR\n");
		return 2;
	}
	for (size_t i = 0; i < sizeof SC / sizeof SC[0]; i++)
		if (emit(argv[1], &SC[i]) != 0) {
			fprintf(stderr, "cannot write %s\n", SC[i].name);
			return 1;
		}
	return 0;
}
