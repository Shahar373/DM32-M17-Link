/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* Host tests of the device diagnostics module (firmware/rf_tree/core/m17link/m17link_devdiag.c, Phase 26A) with
 * synthetic providers only (SYNTHETIC; no radio). Run by tests/device_diagnostics/c/run.sh, also under ASan and UBSan.
 *   devdiag_test [cycles]      default 20000 stability cycles; prints one JSON line of measurements at the end */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "m17link/m17link_devdiag.h"

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #c); } } while (0)

#define REPLY_MAX 1024u	/* the debug link's DL_REPLY_MAX; the section= line takes some of it */
#define SECTION_LINE 22u	/* "section=m17_diag_ext\n" and a byte */
#define UI_VALUE 44u	/* ui_item_t.value */

/* ---- synthetic providers (state set by each test) ---- */
static struct {
	uint32_t ms;
	int wide;	/* widest values */
	uint32_t underruns, overruns, late, sat, nmea_bad;
	uint8_t batt_level;
	uint32_t heap_min;
	uint8_t stk_warn;
	int audio_iface_bad;
	int reset_watchdog, crash;
} g;

static void p_ident(m17l_diag_snap_t *s)
{
	if (g.wide) {
		memset(s->version, 'v', sizeof s->version);	/* not terminated: the collector must terminate it */
		memset(s->profile, 'p', sizeof s->profile);
		memset(s->board, 'b', sizeof s->board);
		memset(s->preset, 'r', sizeof s->preset);
		s->git_time = 4000000000u;
		s->build_id = 0xfffffffeu;
		s->dirty = 1;
		return;
	}
	strcpy(s->version, "606f3fe-dirty");
	strcpy(s->profile, "m17link-lean");
	strcpy(s->board, "DM-32UV");
	strcpy(s->preset, "custom");
	s->git_time = 1765843200u;
	s->build_id = 0x606f3feu;
	s->dirty = 1;
}
static uint32_t p_millis(void) { return g.ms; }
static void p_reset(m17l_diag_snap_t *s)
{
	strcpy(s->reset_name, g.reset_watchdog ? "watchdog" : "power");
	s->reset_cause = g.reset_watchdog ? 2 : 0;
	s->reset_why = 0;
	s->crash_valid = (uint8_t)g.crash;
	s->crash_kind = g.crash ? 2 : M17L_DIAG_U8_NONE;
	if (g.crash)
		strcpy(s->crash_task, g.wide ? "abcdefghijklmno" : "ui");
	s->prev_uptime_ms = g.wide ? 4294967294u : 12345u;
}
static void p_heap(m17l_diag_snap_t *s)
{
	s->heap_total = 33312;
	s->heap_free = g.wide ? 4294967294u : 2100;
	s->heap_min_free = g.heap_min;
	s->heap_largest = g.wide ? 4294967294u : 1800;
	s->heap_allocs = g.wide ? 4294967294u : 61;
	s->heap_frees = g.wide ? 4294967294u : 3;
}
static void p_stacks(m17l_diag_snap_t *s)
{
	s->stk_count = 13;
	s->stk_untracked = 0;
	s->stk_warn = g.stk_warn;
	s->stk_min_free = g.wide ? 4294967294u : 404;
	strcpy(s->stk_min_task, g.wide ? "abcdefghijklmno" : "dmrrf");
}
static void p_batt(m17l_diag_snap_t *s)
{
	s->batt_mv = g.wide ? 65534 : 7840;
	s->batt_pct = g.wide ? 254 : 71;
	s->batt_level = g.batt_level;
}
static void p_gps(m17l_diag_snap_t *s)
{
	s->gps_present = 1;
	s->gps_enabled = 1;
	s->gps_running = 1;
	s->gps_fix = 1;
	s->gps_sats = g.wide ? 254 : 7;
	s->gps_fix_age_ms = g.wide ? 4294967294u : 1200;
	s->nmea_good = 1000;
	s->nmea_bad = g.nmea_bad;
}
static void p_msgs(m17l_diag_snap_t *s)
{
	s->msg_inbox = g.wide ? 254 : 3;
	s->msg_inbox_cap = g.wide ? 254 : 12;
	s->msg_sent = g.wide ? 254 : 1;
	s->msg_sent_cap = g.wide ? 254 : 8;
}
static void p_audio(m17l_diag_audio_t *a)
{
	a->iface = g.audio_iface_bad ? 99 : M17L_DIAG_AUDIO_IFACE;
	a->present = 0x0FFF;
	a->codec = M17L_DA_CODEC_C2_1600;
	a->test_state = M17L_DA_TEST_IDLE;
	a->buf_used = g.wide ? 65534 : 2;
	a->buf_cap = g.wide ? 65534 : 8;
	uint32_t w = g.wide ? 4294967294u : 0;
	a->enc_us_avg = w ? w : 6100;
	a->enc_us_peak = w ? w : 9100;
	a->dec_us_avg = w ? w : 4200;
	a->dec_us_peak = w ? w : 7000;
	a->enc_cycles = w ? w : 0;
	a->dec_cycles = w ? w : 0;
	a->peak_us = w ? w : 9100;
	a->underruns = g.underruns;
	a->overruns = g.overruns;
	a->saturations = g.sat;
	a->late = g.late;
}

static int lock_n, unlock_n;
static void t_lock(void) { lock_n++; }
static void t_unlock(void) { unlock_n++; }

static m17l_diag_providers_t full_providers(void)
{
	m17l_diag_providers_t p = { p_ident, p_millis, p_reset, p_heap, p_stacks, p_batt, p_gps, p_msgs, p_audio, NULL, NULL, 2, 2, 1 };
	return p;
}

/* Every line is key=value, keys unique, nothing but printable ASCII */
static int lines_ok(const char *buf, size_t len)
{
	char keys[96][40];
	unsigned nk = 0;
	size_t i = 0;
	if (len == 0 || buf[len - 1] != '\n')
		return 0;
	while (i < len) {
		size_t e = i;
		while (e < len && buf[e] != '\n') {
			if (buf[e] < ' ' || buf[e] > '~')
				return 0;
			e++;
		}
		const char *eq = memchr(buf + i, '=', e - i);
		if (eq == NULL || eq == buf + i)
			return 0;
		size_t kl = (size_t)(eq - (buf + i));
		if (kl >= sizeof keys[0] || nk >= 96)
			return 0;
		memcpy(keys[nk], buf + i, kl);
		keys[nk][kl] = 0;
		for (unsigned k = 0; k < nk; k++)
			if (strcmp(keys[k], keys[nk]) == 0)
				return 0;
		nk++;
		i = e + 1;
	}
	return 1;
}

static size_t fmt_main(const m17l_diag_snap_t *s, char *buf, size_t cap, int *full)
{
	dl_text_t t;
	dl_text_init(&t, buf, cap);
	m17l_diag_format_main(s, &t);
	*full = t.full;
	return t.len;
}

static size_t fmt_ext(const m17l_diag_snap_t *s, const m17l_errlog_t *l, char *buf, size_t cap, int *full)
{
	dl_text_t t;
	dl_text_init(&t, buf, cap);
	m17l_diag_format_err(s, l, &t);
	*full = t.full;
	return t.len;
}

static size_t fmt_audio(const m17l_diag_snap_t *s, char *buf, size_t cap, int *full)
{
	dl_text_t t;
	dl_text_init(&t, buf, cap);
	m17l_diag_format_audio(s, &t);
	*full = t.full;
	return t.len;
}

static const char *find(const char *buf, size_t len, const char *key, char *val, size_t vcap)
{
	size_t kl = strlen(key), i = 0;
	while (i < len) {
		size_t e = i;
		while (e < len && buf[e] != '\n')
			e++;
		if (e - i > kl && memcmp(buf + i, key, kl) == 0 && buf[i + kl] == '=') {
			size_t vl = e - i - kl - 1;
			if (vl >= vcap)
				vl = vcap - 1;
			memcpy(val, buf + i + kl + 1, vl);
			val[vl] = 0;
			return val;
		}
		i = e + 1;
	}
	return NULL;
}

static void reset_g(void)
{
	memset(&g, 0, sizeof g);
	g.ms = 1000;
	g.heap_min = 1900;
}

static void test_unknown(void)
{
	m17l_diag_providers_t p;
	memset(&p, 0, sizeof p);
	p.level = 1;
	m17l_diag_state_t st;
	m17l_diag_state_init(&st);
	m17l_errlog_t log;
	m17l_errlog_init(&log);
	m17l_diag_snap_t s;
	m17l_diag_collect(&p, &st, &log, &s);
	char buf[REPLY_MAX], v[64];
	int full;
	size_t n = fmt_main(&s, buf, sizeof buf, &full);
	CHECK(!full && lines_ok(buf, n));
	CHECK(find(buf, n, "dd.heap_free", v, sizeof v) && strcmp(v, "-") == 0);
	CHECK(find(buf, n, "dd.fw", v, sizeof v) && strcmp(v, "-") == 0);
	CHECK(find(buf, n, "dd.uptime_s", v, sizeof v) && strcmp(v, "-") == 0);
	CHECK(find(buf, n, "dd.charging", v, sizeof v) && strcmp(v, "-") == 0);
	CHECK(find(buf, n, "dd.msgs", v, sizeof v) && strcmp(v, "-") == 0);
	n = fmt_audio(&s, buf, sizeof buf, &full);
	CHECK(!full && lines_ok(buf, n));
	CHECK(find(buf, n, "da.codec", v, sizeof v) && strcmp(v, "-") == 0);
	n = fmt_ext(&s, &log, buf, sizeof buf, &full);
	CHECK(!full && lines_ok(buf, n));
	for (unsigned r = 0; r < M17L_DR_COUNT; r++) {
		char out[UI_VALUE];
		bool known = m17l_diag_value(&s, r, out, sizeof out);
		CHECK(strlen(out) < sizeof out);
		if (r != M17L_DR_PRODUCT && r != M17L_DR_DIAG && r != M17L_DR_ERRORS && r != M17L_DR_ERR_DROPPED)
			CHECK(!known && strcmp(out, "-") == 0);
	}
	CHECK(s.first == 1 && s.seq == 1);
	CHECK(log.used == 0);	/* nothing measured: nothing derived */
}

static void test_widest(size_t *max_main, size_t *max_ext, size_t *max_audio)
{
	reset_g();
	g.wide = 1;
	g.underruns = g.overruns = g.late = g.sat = g.nmea_bad = 4294967294u;
	m17l_diag_providers_t p = full_providers();
	m17l_diag_state_t st;
	m17l_diag_state_init(&st);
	m17l_errlog_t log;
	m17l_errlog_init(&log);
	/* fill the log with the widest entries */
	for (unsigned i = 0; i < 40; i++)
		m17l_errlog_add(&log, (uint8_t)(1 + i % (M17L_SUB_COUNT - 1)), (uint16_t)(65535u - i), M17L_SEV_ERROR,
				4294967294u, 70000);
	st.seq = 4294967290u;
	m17l_diag_snap_t s;
	m17l_diag_collect(&p, &st, &log, &s);
	char buf[4096];
	int full;
	size_t n = fmt_main(&s, buf, sizeof buf, &full);
	CHECK(!full && lines_ok(buf, n));
	CHECK(n + SECTION_LINE <= REPLY_MAX);
	*max_main = n;
	CHECK(s.version[sizeof s.version - 1] == 0 && strlen(s.version) == sizeof s.version - 1);
	n = fmt_ext(&s, &log, buf, sizeof buf, &full);
	CHECK(!full && lines_ok(buf, n));
	CHECK(n + SECTION_LINE <= REPLY_MAX);
	*max_ext = n;
	n = fmt_audio(&s, buf, sizeof buf, &full);
	CHECK(!full && lines_ok(buf, n));
	CHECK(n + SECTION_LINE <= REPLY_MAX);
	*max_audio = n;
	/* a reply buffer that is too small drops whole lines only */
	char small[300];
	n = fmt_main(&s, small, sizeof small, &full);
	CHECK(full && n <= sizeof small && n > 0 && small[n - 1] == '\n');
	for (unsigned r = 0; r < M17L_DR_COUNT; r++) {
		char out[UI_VALUE];
		m17l_diag_value(&s, r, out, sizeof out);
		CHECK(strlen(out) < sizeof out);
		char tiny[4];
		m17l_diag_value(&s, r, tiny, sizeof tiny);
		CHECK(strlen(tiny) < sizeof tiny);
	}
	CHECK(!m17l_diag_value(&s, M17L_DR_COUNT + 5, buf, 8) && strcmp(buf, "-") == 0);
}

static void test_errlog(void)
{
	m17l_errlog_t l;
	m17l_errlog_init(&l);
	m17l_errlog_add(&l, M17L_SUB_AUDIO, 1, M17L_SEV_WARN, 10, 1);
	m17l_errlog_add(&l, M17L_SUB_AUDIO, 1, M17L_SEV_INFO, 20, 4);
	CHECK(l.used == 1 && l.e[0].count == 5 && l.e[0].t_s == 20 && l.e[0].first_s == 10 && l.e[0].sev == M17L_SEV_WARN);
	m17l_errlog_add(&l, M17L_SUB_AUDIO, 1, M17L_SEV_ERROR, 21, 1);
	CHECK(l.e[0].sev == M17L_SEV_ERROR);
	/* saturation */
	m17l_errlog_add(&l, M17L_SUB_AUDIO, 1, M17L_SEV_WARN, 30, 70000);
	CHECK(l.e[0].count == 0xFFFF && l.saturated == 6 + 70000 - 65535);
	/* bad arguments are counted, never stored */
	m17l_errlog_add(&l, 0, 1, 0, 0, 3);
	m17l_errlog_add(&l, M17L_SUB_COUNT, 1, 0, 0, 2);
	m17l_errlog_add(&l, M17L_SUB_SYS, 1, 9, 0, 1);
	m17l_errlog_add(&l, M17L_SUB_SYS, 1, 0, 0, 0);	/* zero times: nothing */
	CHECK(l.used == 1 && l.dropped == 6);
	m17l_errlog_add(NULL, M17L_SUB_SYS, 1, 0, 0, 1);
	/* full: the oldest goes and its events count as dropped */
	m17l_errlog_init(&l);
	for (unsigned i = 0; i < M17L_ERRLOG_N; i++)
		m17l_errlog_add(&l, M17L_SUB_GPS, (uint16_t)i, M17L_SEV_INFO, i, i + 1);
	CHECK(l.used == M17L_ERRLOG_N && l.dropped == 0 && l.evicted == 0);
	m17l_errlog_add(&l, M17L_SUB_GPS, 100, M17L_SEV_INFO, 100, 1);
	CHECK(l.evicted == 1 && l.dropped == 1 && l.e[0].code == 100 && l.next == 1);
	m17l_errlog_add(&l, M17L_SUB_GPS, 101, M17L_SEV_INFO, 101, 1);
	CHECK(l.evicted == 2 && l.dropped == 3 && l.e[1].code == 101);
	/* the text lists the oldest first */
	m17l_diag_snap_t s;
	memset(&s, 0, sizeof s);
	char buf[2048], v[64];
	int full;
	size_t n = fmt_ext(&s, &l, buf, sizeof buf, &full);
	CHECK(lines_ok(buf, n));
	CHECK(find(buf, n, "de.e0", v, sizeof v) && strcmp(v, "2,2,6,2,0,3") == 0);
	CHECK(find(buf, n, "de.e15", v, sizeof v) && strcmp(v, "101,101,6,101,0,1") == 0);
	/* a corrupted log is refused, not walked */
	l.used = 200;
	m17l_errlog_add(&l, M17L_SUB_GPS, 1, 0, 0, 1);
	CHECK(l.used == 200);
	n = fmt_ext(&s, &l, buf, sizeof buf, &full);
	CHECK(lines_ok(buf, n) && find(buf, n, "de.err.count", v, sizeof v) && strcmp(v, "16") == 0);
	/* totals saturate */
	m17l_errlog_init(&l);
	l.total = UINT32_MAX - 1;
	m17l_errlog_add(&l, M17L_SUB_GPS, 1, 0, 0, 10);
	CHECK(l.total == UINT32_MAX);
}

static void test_derive(void)
{
	reset_g();
	g.reset_watchdog = 1;
	g.crash = 1;
	m17l_diag_providers_t p = full_providers();
	m17l_diag_state_t st;
	m17l_diag_state_init(&st);
	m17l_errlog_t log;
	m17l_errlog_init(&log);
	m17l_diag_snap_t s;
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(log.used == 2);	/* watchdog reset, crash record */
	CHECK(s.err_max_sev == M17L_SEV_ERROR);
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(log.used == 2 && log.total == 2);	/* only once per start */
	/* counters: growth is logged with its count, the first reading is the base */
	g.underruns = 5;
	g.late = 2;
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(log.total == 4 + 5);	/* 5 underruns, 2 late on top of the 2 */
	g.underruns = 3;	/* went down: a counter reset */
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(st.counter_resets == 1);
	/* edges: heap low logged once while it stays low */
	g.heap_min = 500;
	unsigned before = log.used;
	m17l_diag_collect(&p, &st, &log, &s);
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(log.used == before + 1);
	g.batt_level = 2;
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(log.used == before + 3);	/* low and critical */
	/* an audio provider of another interface version is ignored */
	g.audio_iface_bad = 1;
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(s.audio.codec == M17L_DA_CODEC_UNKNOWN && s.audio_source == 0);
	/* fields the provider does not declare stay unknown */
	g.audio_iface_bad = 0;
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(s.audio.codec == M17L_DA_CODEC_C2_1600 && s.audio_source == 2);
	/* minimal level: no audio */
	p.level = 1;
	m17l_diag_collect(&p, &st, &log, &s);
	CHECK(s.audio.codec == M17L_DA_CODEC_UNKNOWN && s.level == 1);
}

static void test_values(void)
{
	reset_g();
	m17l_diag_providers_t p = full_providers();
	m17l_diag_state_t st;
	m17l_diag_state_init(&st);
	m17l_diag_snap_t s;
	g.ms = 90061000u;	/* 1 d 01:01:01 */
	m17l_diag_collect(&p, &st, NULL, &s);
	char v[UI_VALUE];
	CHECK(m17l_diag_value(&s, M17L_DR_BUILD, v, sizeof v) && strcmp(v, "2025-12-16") == 0);
	s.git_time = 951782400u;	/* 2000-02-29 */
	CHECK(m17l_diag_value(&s, M17L_DR_BUILD, v, sizeof v) && strcmp(v, "2000-02-29") == 0);
	s.git_time = 4102444799u;	/* 2099-12-31 23:59:59 */
	CHECK(m17l_diag_value(&s, M17L_DR_BUILD, v, sizeof v) && strcmp(v, "2099-12-31") == 0);
	CHECK(m17l_diag_value(&s, M17L_DR_UPTIME, v, sizeof v) && strcmp(v, "1d 01:01:01") == 0);
	CHECK(m17l_diag_value(&s, M17L_DR_BATT_V, v, sizeof v) && strcmp(v, "7.84 V") == 0);
	CHECK(m17l_diag_value(&s, M17L_DR_COMMIT, v, sizeof v) && strcmp(v, "0606f3fe+") == 0);
	CHECK(m17l_diag_value(&s, M17L_DR_STACK_MIN, v, sizeof v) && strcmp(v, "404 B dmrrf") == 0);
	CHECK(m17l_diag_value(&s, M17L_DR_MSGS, v, sizeof v) && strcmp(v, "3/12  1/8") == 0);
	CHECK(!m17l_diag_value(&s, M17L_DR_CHARGING, v, sizeof v) && strcmp(v, "-") == 0);
	CHECK(m17l_diag_value(&s, M17L_DR_DIAG, v, sizeof v) && strstr(v, "SIM") != NULL);
	/* locks are balanced */
	lock_n = unlock_n = 0;
	p.lock = t_lock;
	p.unlock = t_unlock;
	m17l_diag_collect(&p, &st, NULL, &s);
	CHECK(lock_n == 1 && unlock_n == 1);
}

static void test_uptime(void)
{
	reset_g();
	m17l_diag_providers_t p = full_providers();
	m17l_diag_state_t st;
	m17l_diag_state_init(&st);
	m17l_diag_snap_t s;
	g.ms = 4294967000u;
	m17l_diag_collect(&p, &st, NULL, &s);
	CHECK(s.uptime_s == 4294967u && s.wraps == 0);
	g.ms = 704;	/* wrapped: 2^32 + 704 ms = 4294968.000 s */
	m17l_diag_collect(&p, &st, NULL, &s);
	CHECK(s.wraps == 1 && s.uptime_s == 4294968u);
	g.ms = 999;
	m17l_diag_collect(&p, &st, NULL, &s);
	CHECK(s.uptime_s == 4294968u);
	g.ms = 1000;	/* 2^32 + 1000 ms = 4294968.296 s */
	m17l_diag_collect(&p, &st, NULL, &s);
	CHECK(s.uptime_s == 4294968u);
	/* sequence number saturates instead of wrapping to 0 */
	st.seq = UINT32_MAX;
	m17l_diag_collect(&p, &st, NULL, &s);
	CHECK(s.seq == UINT32_MAX);
}

static uint32_t rng = 12345u;
static uint32_t rnd(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }

int main(int argc, char **argv)
{
	unsigned cycles = argc > 1 ? (unsigned)strtoul(argv[1], NULL, 10) : 20000u;
	size_t max_main = 0, max_ext = 0, max_audio = 0;
	test_unknown();
	test_widest(&max_main, &max_ext, &max_audio);
	test_errlog();
	test_derive();
	test_uptime();
	test_values();

	/* stability: repeated snapshots with random counters, restarts, missing providers and error bursts */
	reset_g();
	m17l_diag_providers_t p = full_providers();
	m17l_diag_state_t st;
	m17l_diag_state_init(&st);
	m17l_errlog_t log;
	m17l_errlog_init(&log);
	m17l_diag_snap_t s;
	char buf[REPLY_MAX];
	size_t seen_main = 0, seen_ext = 0;
	unsigned restarts = 0, bad = 0;
	clock_t c0 = clock();
	for (unsigned i = 0; i < cycles; i++) {
		g.ms += rnd() % 600000u;
		g.underruns += rnd() % 3u;
		g.late += (rnd() % 50u) == 0;
		g.nmea_bad += rnd() % 2u;
		g.heap_min = 400 + rnd() % 2000u;
		g.stk_warn = (uint8_t)((rnd() % 20u) == 0);
		g.batt_level = (uint8_t)(rnd() % 3u);
		if (rnd() % 1000u == 0) {	/* a restart: the radio's state starts over */
			m17l_diag_state_init(&st);
			m17l_errlog_init(&log);
			g.ms = rnd() % 5000u;
			g.underruns = g.late = g.nmea_bad = 0;
			restarts++;
		}
		m17l_diag_providers_t q = p;
		if (rnd() % 7u == 0)
			q.gps = NULL;	/* a missing provider */
		if (rnd() % 11u == 0)
			q.audio = NULL;
		for (unsigned k = rnd() % 4u; k > 0; k--)	/* other modules' errors between snapshots */
			m17l_errlog_add(&log, (uint8_t)(1 + rnd() % (M17L_SUB_COUNT - 1)), (uint16_t)(rnd() % 40u),
					(uint8_t)(rnd() % 3u), s.uptime_s, 1 + rnd() % 3u);
		m17l_diag_collect(&q, &st, &log, &s);
		int full;
		size_t n = fmt_main(&s, buf, sizeof buf - SECTION_LINE, &full);
		if (full || !lines_ok(buf, n))
			bad++;
		if (n > seen_main)
			seen_main = n;
		n = fmt_ext(&s, &log, buf, sizeof buf - SECTION_LINE, &full);
		if (full || !lines_ok(buf, n))
			bad++;
		if (n > seen_ext)
			seen_ext = n;
		n = fmt_audio(&s, buf, sizeof buf - SECTION_LINE, &full);
		if (full || !lines_ok(buf, n))
			bad++;
		if (log.used > M17L_ERRLOG_N || s.err_used > M17L_ERRLOG_N)
			bad++;
	}
	double secs = (double)(clock() - c0) / CLOCKS_PER_SEC;
	CHECK(bad == 0);
	printf("{\"kind\":\"SYNTHETIC/HOST\",\"checks\":%d,\"failures\":%d,\"cycles\":%u,\"restarts\":%u,"
	       "\"bad_cycles\":%u,\"widest_main_bytes\":%zu,\"widest_err_bytes\":%zu,\"widest_audio_bytes\":%zu,\"seen_main_bytes\":%zu,"
	       "\"seen_err_bytes\":%zu,\"reply_max\":%u,\"host_us_per_cycle\":%.2f,\"snapshot_bytes\":%zu,"
	       "\"errlog_bytes\":%zu,\"state_bytes\":%zu}\n",
	       checks, fails, cycles, restarts, bad, max_main, max_ext, max_audio, seen_main, seen_ext, REPLY_MAX,
	       cycles ? secs * 1e6 / cycles : 0.0, sizeof(m17l_diag_snap_t), sizeof(m17l_errlog_t),
	       sizeof(m17l_diag_state_t));
	return fails ? 1 : 0;
}
