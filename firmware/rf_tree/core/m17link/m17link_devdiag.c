// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Device diagnostics (overlay 1400): the snapshot, the error log and their text. See m17link_devdiag.h. Portable C,
// no RTOS and no board: the radio's providers are in m17link_devdiag_rf.c. Built only with CONFIG_M17LINK_DEVDIAG (or
// by the host tests, M17L_DIAG_HOST), so images without it are unchanged
#include "config.h"
#include "m17link/m17link_devdiag.h"

#if CONFIG_M17LINK_DEVDIAG || defined(M17L_DIAG_HOST)
#include <string.h>

// ---- error log ------------------------------------------------------------------------------------------------------

static uint32_t sat_add(uint32_t a, uint32_t b)
{
	return a > UINT32_MAX - b ? UINT32_MAX : a + b;
}

void m17l_errlog_init(m17l_errlog_t *l)
{
	memset(l, 0, sizeof *l);
}

void m17l_errlog_add(m17l_errlog_t *l, uint8_t subsys, uint16_t code, uint8_t sev, uint32_t t_s, uint32_t times)
{
	if (l == NULL || times == 0)
		return;
	if (subsys == 0 || subsys >= M17L_SUB_COUNT || sev > M17L_SEV_ERROR || l->used > M17L_ERRLOG_N ||
	    l->next >= M17L_ERRLOG_N) {
		// a bad argument (or a corrupted log): counted, never stored
		l->dropped = sat_add(l->dropped, times);
		return;
	}
	l->total = sat_add(l->total, times);
	for (unsigned i = 0; i < l->used; i++) {
		m17l_err_t *e = &l->e[i];
		if (e->subsys == subsys && e->code == code) {
			uint32_t room = 0xFFFFu - e->count;
			if (times > room) {
				l->saturated = sat_add(l->saturated, times - room);
				e->count = 0xFFFFu;
			} else {
				e->count = (uint16_t)(e->count + times);
			}
			e->t_s = t_s;
			if (sev > e->sev)
				e->sev = sev;	// a repetition never lowers the severity
			return;
		}
	}
	unsigned slot;
	if (l->used < M17L_ERRLOG_N) {
		slot = l->used++;
	} else {
		// full: the oldest entry goes, and every event it counted is reported as dropped
		slot = l->next;
		l->next = (uint8_t)((l->next + 1u) % M17L_ERRLOG_N);
		l->dropped = sat_add(l->dropped, l->e[slot].count);
		l->evicted = sat_add(l->evicted, 1);
	}
	m17l_err_t *e = &l->e[slot];
	e->subsys = subsys;
	e->code = code;
	e->sev = sev;
	e->t_s = t_s;
	e->first_s = t_s > 0xFFFFu ? 0xFFFFu : (uint16_t)t_s;
	if (times > 0xFFFFu) {
		l->saturated = sat_add(l->saturated, times - 0xFFFFu);
		e->count = 0xFFFFu;
	} else {
		e->count = (uint16_t)times;
	}
}

// ---- snapshot -------------------------------------------------------------------------------------------------------

void m17l_diag_state_init(m17l_diag_state_t *st)
{
	memset(st, 0, sizeof *st);
}

static void set_unknown(m17l_diag_snap_t *s)
{
	memset(s, 0, sizeof *s);
	s->git_time = s->build_id = M17L_DIAG_U32_NONE;
	s->dirty = M17L_DIAG_U8_NONE;
	s->ms_now = s->uptime_s = M17L_DIAG_U32_NONE;
	s->reset_cause = s->reset_why = s->crash_valid = s->crash_kind = M17L_DIAG_U8_NONE;
	s->prev_uptime_ms = M17L_DIAG_U32_NONE;
	s->heap_total = s->heap_free = s->heap_min_free = s->heap_largest = M17L_DIAG_U32_NONE;
	s->heap_allocs = s->heap_frees = M17L_DIAG_U32_NONE;
	s->stk_count = s->stk_untracked = s->stk_warn = M17L_DIAG_U8_NONE;
	s->stk_min_free = M17L_DIAG_U32_NONE;
	s->batt_mv = s->supply_mv = M17L_DIAG_U16_NONE;
	s->batt_pct = s->batt_level = s->charging = M17L_DIAG_U8_NONE;
	s->gps_present = s->gps_enabled = s->gps_running = s->gps_fix = s->gps_sats = s->gps_mode = M17L_DIAG_U8_NONE;
	s->gps_fix_age_ms = s->nmea_good = s->nmea_bad = M17L_DIAG_U32_NONE;
	s->msg_inbox = s->msg_inbox_cap = s->msg_sent = s->msg_sent_cap = M17L_DIAG_U8_NONE;
	s->err_max_sev = M17L_DIAG_U8_NONE;
}

static void audio_unknown(m17l_diag_audio_t *a)
{
	memset(a, 0, sizeof *a);
	a->iface = M17L_DIAG_AUDIO_IFACE;
	a->codec = M17L_DA_CODEC_UNKNOWN;
	a->test_state = M17L_DIAG_U8_NONE;
	a->buf_used = a->buf_cap = M17L_DIAG_U16_NONE;
	a->enc_us_avg = a->enc_us_peak = a->dec_us_avg = a->dec_us_peak = M17L_DIAG_U32_NONE;
	a->enc_cycles = a->dec_cycles = a->peak_us = M17L_DIAG_U32_NONE;
	a->underruns = a->overruns = a->saturations = a->late = M17L_DIAG_U32_NONE;
}

// Keep only the fields the provider says it filled, so a field it left alone is never shown as a measurement
static void audio_mask(m17l_diag_audio_t *a)
{
	m17l_diag_audio_t u;
	audio_unknown(&u);
	uint16_t p = a->present;
	if (!(p & M17L_DA_CODEC) || a->codec > M17L_DA_CODEC_C2_1600)
		a->codec = u.codec;
	if (!(p & M17L_DA_TEST) || a->test_state > M17L_DA_TEST_ERROR)
		a->test_state = u.test_state;
	if (!(p & M17L_DA_BUF))
		a->buf_used = a->buf_cap = u.buf_used;
	if (!(p & M17L_DA_ENC_US))
		a->enc_us_avg = a->enc_us_peak = u.enc_us_avg;
	if (!(p & M17L_DA_DEC_US))
		a->dec_us_avg = a->dec_us_peak = u.dec_us_avg;
	if (!(p & M17L_DA_ENC_CYC))
		a->enc_cycles = u.enc_cycles;
	if (!(p & M17L_DA_DEC_CYC))
		a->dec_cycles = u.dec_cycles;
	if (!(p & M17L_DA_PEAK_US))
		a->peak_us = u.peak_us;
	if (!(p & M17L_DA_UNDERRUN))
		a->underruns = u.underruns;
	if (!(p & M17L_DA_OVERRUN))
		a->overruns = u.overruns;
	if (!(p & M17L_DA_SATURATION))
		a->saturations = u.saturations;
	if (!(p & M17L_DA_LATE))
		a->late = u.late;
}

static void bounded_name(char *dst, size_t cap)
{
	dst[cap - 1] = '\0';	// a provider's text is always terminated, whatever it wrote
}

// A counter's growth since the last snapshot. A counter that went down was reset (a restart of its owner, or a
// 32-bit wrap): counted once, and the new value taken as the base. NONE means not measured: no event
static uint32_t grew(uint32_t now, uint32_t *last, m17l_diag_state_t *st, m17l_errlog_t *log, uint32_t t_s)
{
	if (now == M17L_DIAG_U32_NONE)
		return 0;
	uint32_t d = 0;
	if (st->started && now >= *last) {
		d = now - *last;
	} else if (st->started) {
		st->counter_resets++;
		if (log != NULL)
			m17l_errlog_add(log, M17L_SUB_DIAG, M17L_E_DIAG_COUNTER_RESET, M17L_SEV_INFO, t_s, 1);
		d = now;	// everything since its reset is new
	}
	*last = now;
	return d;
}

// Log a condition once when it starts; it is logged again only after it cleared
static void edge(bool now, bool *was, m17l_errlog_t *log, uint8_t sub, uint16_t code, uint8_t sev, uint32_t t_s)
{
	if (now && !*was && log != NULL)
		m17l_errlog_add(log, sub, code, sev, t_s, 1);
	*was = now;
}

static void derive(const m17l_diag_snap_t *s, m17l_diag_state_t *st, m17l_errlog_t *log)
{
	uint32_t t = s->uptime_s == M17L_DIAG_U32_NONE ? 0 : s->uptime_s;
	if (!st->started && log != NULL) {
		// the start itself: a reset that was not asked for, a crash record from before
		if (s->reset_name[0] != '\0' && strcmp(s->reset_name, "watchdog") == 0)
			m17l_errlog_add(log, M17L_SUB_SYS, M17L_E_SYS_RESET_WATCHDOG, M17L_SEV_ERROR, t, 1);
		if (s->reset_name[0] != '\0' && strcmp(s->reset_name, "brownout") == 0)
			m17l_errlog_add(log, M17L_SUB_SYS, M17L_E_SYS_RESET_BROWNOUT, M17L_SEV_WARN, t, 1);
		if (s->crash_valid == 1)
			m17l_errlog_add(log, M17L_SUB_SYS, M17L_E_SYS_CRASH_RECORD, M17L_SEV_ERROR, t, 1);
	}
	edge(s->heap_min_free != M17L_DIAG_U32_NONE && s->heap_min_free < M17L_DIAG_HEAP_LOW, &st->heap_low, log,
	     M17L_SUB_MEM, M17L_E_MEM_HEAP_LOW, M17L_SEV_WARN, t);
	edge(s->stk_warn != M17L_DIAG_U8_NONE && s->stk_warn > 0, &st->stack_low, log, M17L_SUB_STACK, M17L_E_STACK_LOW,
	     M17L_SEV_WARN, t);
	edge(s->batt_level == 1 || s->batt_level == 2, &st->batt_low, log, M17L_SUB_BATT, M17L_E_BATT_LOW, M17L_SEV_WARN, t);
	edge(s->batt_level == 2, &st->batt_crit, log, M17L_SUB_BATT, M17L_E_BATT_CRITICAL, M17L_SEV_ERROR, t);
	uint32_t d;
	d = grew(s->audio.underruns, &st->underruns, st, log, t);
	if (d != 0 && log != NULL)
		m17l_errlog_add(log, M17L_SUB_AUDIO, M17L_E_AUDIO_UNDERRUN, M17L_SEV_WARN, t, d);
	d = grew(s->audio.overruns, &st->overruns, st, log, t);
	if (d != 0 && log != NULL)
		m17l_errlog_add(log, M17L_SUB_AUDIO, M17L_E_AUDIO_OVERRUN, M17L_SEV_WARN, t, d);
	d = grew(s->audio.saturations, &st->saturations, st, log, t);
	if (d != 0 && log != NULL)
		m17l_errlog_add(log, M17L_SUB_AUDIO, M17L_E_AUDIO_SATURATION, M17L_SEV_INFO, t, d);
	d = grew(s->audio.late, &st->late, st, log, t);
	if (d != 0 && log != NULL)
		m17l_errlog_add(log, M17L_SUB_CODEC, M17L_E_CODEC_LATE, M17L_SEV_WARN, t, d);
	d = grew(s->nmea_bad, &st->nmea_bad, st, log, t);
	if (d != 0 && log != NULL)
		m17l_errlog_add(log, M17L_SUB_GPS, M17L_E_GPS_NMEA_BAD, M17L_SEV_INFO, t, d);
}

void m17l_diag_begin(m17l_diag_state_t *st, m17l_diag_snap_t *s, uint8_t level, uint8_t synthetic)
{
	set_unknown(s);
	audio_unknown(&s->audio);
	s->audio.present = 0;
	s->schema = M17L_DIAG_SCHEMA;
	s->level = level;
	s->synthetic = synthetic;
	s->first = st->started ? 0 : 1;
	st->seq = st->seq == UINT32_MAX ? UINT32_MAX : st->seq + 1;
	s->seq = st->seq;
}

void m17l_diag_clock(m17l_diag_state_t *st, m17l_diag_snap_t *s, uint32_t ms)
{
	// The millisecond clock wraps after 49.7 days. A reading below the last one is a wrap, so the uptime stays right
	// as long as a snapshot is taken at least once per wrap (documented limitation)
	if (st->started && ms < st->last_ms && st->wraps < 0xFFFFu)
		st->wraps++;
	st->last_ms = ms;
	s->ms_now = ms;
	s->wraps = st->wraps;
	// (wraps * 2^32 + ms) / 1000 without 64-bit division: 2^32 = 4294967 * 1000 + 296
	s->uptime_s = (uint32_t)st->wraps * 4294967u + ((uint32_t)st->wraps * 296u + ms % 1000u) / 1000u + ms / 1000u;
}

void m17l_diag_finish(m17l_diag_state_t *st, m17l_errlog_t *log, m17l_diag_snap_t *s, uint8_t audio_source)
{
	bounded_name(s->version, sizeof s->version);
	bounded_name(s->profile, sizeof s->profile);
	bounded_name(s->board, sizeof s->board);
	bounded_name(s->preset, sizeof s->preset);
	bounded_name(s->reset_name, sizeof s->reset_name);
	bounded_name(s->crash_task, sizeof s->crash_task);
	bounded_name(s->stk_min_task, sizeof s->stk_min_task);
	// the audio part: only an interface this build knows, only the fields it declares, only at the full level
	if (s->level >= 2 && s->audio.iface == M17L_DIAG_AUDIO_IFACE && s->audio.present != 0) {
		audio_mask(&s->audio);
		s->audio_source = audio_source;
	} else {
		audio_unknown(&s->audio);
		s->audio_source = 0;
	}
	derive(s, st, log);
	st->started = true;
	if (log != NULL) {
		s->err_used = log->used <= M17L_ERRLOG_N ? log->used : M17L_ERRLOG_N;
		s->err_total = log->total;
		s->err_dropped = log->dropped;
		s->err_evicted = log->evicted;
		for (unsigned i = 0; i < s->err_used; i++)
			if (s->err_max_sev == M17L_DIAG_U8_NONE || log->e[i].sev > s->err_max_sev)
				s->err_max_sev = log->e[i].sev;
	}
}

#if defined(M17L_DIAG_HOST) || defined(M17L_DIAG_PROVIDERS)
// The host tests' and the simulator's form: providers through pointers. The radio calls the steps directly
// (m17link_devdiag_rf.c), so that no pointer call is on its tasks' stack paths
void m17l_diag_collect(const m17l_diag_providers_t *p, m17l_diag_state_t *st, m17l_errlog_t *log,
		       m17l_diag_snap_t *s)
{
	m17l_diag_begin(st, s, p->level, p->synthetic);
	if (p->ident != NULL)
		p->ident(s);
	if (p->millis != NULL)
		m17l_diag_clock(st, s, p->millis());
	if (p->reset != NULL)
		p->reset(s);
	if (p->heap != NULL)
		p->heap(s);
	if (p->stacks != NULL)
		p->stacks(s);
	if (p->battery != NULL)
		p->battery(s);
	if (p->gps != NULL)
		p->gps(s);
	if (p->msgs != NULL)
		p->msgs(s);
	if (p->audio != NULL && p->level >= 2)
		p->audio(&s->audio);
	if (p->lock != NULL)
		p->lock();
	m17l_diag_finish(st, log, s, p->audio_source);
	if (p->unlock != NULL)
		p->unlock();
}
#endif

// ---- text -----------------------------------------------------------------------------------------------------------

// A name as a value: printable ASCII only, anything else '_', so a line is always one line
static void clean(char *out, const char *in, size_t cap)
{
	size_t k = 0;
	for (; in[k] != '\0' && k + 1 < cap; k++)
		out[k] = (in[k] > ' ' && in[k] < 0x7F && in[k] != '=') ? in[k] : '_';
	out[k] = '\0';
}

static void kv_u32(dl_text_t *t, const char *k, uint32_t v)
{
	if (v == M17L_DIAG_U32_NONE)
		dl_text(t, "%s=-\n", k);
	else
		dl_text(t, "%s=%lu\n", k, (unsigned long)v);
}

static void kv_u16(dl_text_t *t, const char *k, uint16_t v)
{
	kv_u32(t, k, v == M17L_DIAG_U16_NONE ? M17L_DIAG_U32_NONE : v);
}

static void kv_u8(dl_text_t *t, const char *k, uint8_t v)
{
	kv_u32(t, k, v == M17L_DIAG_U8_NONE ? M17L_DIAG_U32_NONE : v);
}

static void kv_str(dl_text_t *t, const char *k, const char *v)
{
	char c[M17L_DIAG_VER_LEN];
	clean(c, v, sizeof c);
	dl_text(t, "%s=%s\n", k, c[0] != '\0' ? c : "-");
}

void m17l_diag_format_main(const m17l_diag_snap_t *s, dl_text_t *t)
{
	dl_text(t, "dd.built=1\n");
	dl_text(t, "dd.schema=%u\n", (unsigned)s->schema);
	dl_text(t, "dd.module=%s\n", M17L_DIAG_MODULE_VER);
	dl_text(t, "dd.level=%u\n", (unsigned)s->level);
	dl_text(t, "dd.synthetic=%u\n", (unsigned)s->synthetic);
	kv_u32(t, "dd.seq", s->seq);
	kv_str(t, "dd.fw", s->version);
	kv_str(t, "dd.profile", s->profile);
	kv_str(t, "dd.board", s->board);
	kv_str(t, "dd.preset", s->preset);
	kv_u32(t, "dd.git_time", s->git_time);
	if (s->build_id == M17L_DIAG_U32_NONE)
		dl_text(t, "dd.build_id=-\n");
	else
		dl_text(t, "dd.build_id=%08lx\n", (unsigned long)s->build_id);
	kv_u8(t, "dd.dirty", s->dirty);
	kv_u32(t, "dd.uptime_s", s->uptime_s);
	kv_u16(t, "dd.wraps", s->ms_now == M17L_DIAG_U32_NONE ? M17L_DIAG_U16_NONE : s->wraps);
	kv_str(t, "dd.reset", s->reset_name);
	kv_u8(t, "dd.reset_why", s->reset_why);
	kv_u32(t, "dd.prev_uptime_ms", s->prev_uptime_ms);
	kv_u8(t, "dd.crash", s->crash_valid);
	kv_u8(t, "dd.crash_kind", s->crash_kind);
	kv_str(t, "dd.crash_task", s->crash_task);
	kv_u32(t, "dd.heap_total", s->heap_total);
	kv_u32(t, "dd.heap_free", s->heap_free);
	kv_u32(t, "dd.heap_min_free", s->heap_min_free);
	kv_u32(t, "dd.heap_largest", s->heap_largest);
	kv_u32(t, "dd.heap_allocs", s->heap_allocs);
	kv_u32(t, "dd.heap_frees", s->heap_frees);
	kv_u8(t, "dd.stk_count", s->stk_count);
	kv_u8(t, "dd.stk_warn", s->stk_warn);
	kv_u32(t, "dd.stk_min_free", s->stk_min_free);
	kv_str(t, "dd.stk_min_task", s->stk_min_task);
	kv_u16(t, "dd.batt_mv", s->batt_mv);
	kv_u8(t, "dd.batt_pct", s->batt_pct);
	kv_u8(t, "dd.batt_level", s->batt_level);
	kv_u8(t, "dd.charging", s->charging);
	kv_u8(t, "dd.gps_present", s->gps_present);
	kv_u8(t, "dd.gps_enabled", s->gps_enabled);
	kv_u8(t, "dd.gps_running", s->gps_running);
	kv_u8(t, "dd.gps_fix", s->gps_fix);
	kv_u8(t, "dd.gps_sats", s->gps_sats);
	kv_u32(t, "dd.gps_fix_age_ms", s->gps_fix_age_ms);
	kv_u32(t, "dd.nmea_bad", s->nmea_bad);
	if (s->msg_inbox == M17L_DIAG_U8_NONE)
		dl_text(t, "dd.msgs=-\n");
	else
		dl_text(t, "dd.msgs=%u/%u,%u/%u\n", (unsigned)s->msg_inbox, (unsigned)s->msg_inbox_cap,
			(unsigned)s->msg_sent, (unsigned)s->msg_sent_cap);
	dl_text(t, "dd.err=%u,%lu,%lu\n", (unsigned)s->err_used, (unsigned long)s->err_total,
		(unsigned long)s->err_dropped);
	kv_u8(t, "dd.err_sev", s->err_max_sev);
}

void m17l_diag_format_audio(const m17l_diag_snap_t *s, dl_text_t *t)
{
	const m17l_diag_audio_t *a = &s->audio;
	dl_text(t, "da.built=1\n");
	dl_text(t, "da.schema=%u\n", (unsigned)s->schema);
	kv_u32(t, "da.seq", s->seq);
	dl_text(t, "da.audio_iface=%u\n", (unsigned)a->iface);
	dl_text(t, "da.audio_src=%u\n", (unsigned)s->audio_source);
	dl_text(t, "da.audio_present=0x%04x\n", (unsigned)a->present);
	kv_u8(t, "da.codec", a->codec == M17L_DA_CODEC_UNKNOWN ? M17L_DIAG_U8_NONE : a->codec);
	kv_u8(t, "da.test", a->test_state);
	kv_u32(t, "da.enc_us_avg", a->enc_us_avg);
	kv_u32(t, "da.enc_us_peak", a->enc_us_peak);
	kv_u32(t, "da.dec_us_avg", a->dec_us_avg);
	kv_u32(t, "da.dec_us_peak", a->dec_us_peak);
	kv_u32(t, "da.enc_cyc", a->enc_cycles);
	kv_u32(t, "da.dec_cyc", a->dec_cycles);
	kv_u32(t, "da.peak_us", a->peak_us);
	if (a->buf_used == M17L_DIAG_U16_NONE)
		dl_text(t, "da.buf=-\n");
	else
		dl_text(t, "da.buf=%u/%u\n", (unsigned)a->buf_used, (unsigned)a->buf_cap);
	kv_u32(t, "da.underruns", a->underruns);
	kv_u32(t, "da.overruns", a->overruns);
	kv_u32(t, "da.saturations", a->saturations);
	kv_u32(t, "da.late", a->late);
}

void m17l_diag_format_err(const m17l_diag_snap_t *s, const m17l_errlog_t *log, dl_text_t *t)
{
	dl_text(t, "de.built=1\n");
	dl_text(t, "de.schema=%u\n", (unsigned)s->schema);
	kv_u32(t, "de.seq", s->seq);
	if (log == NULL) {
		dl_text(t, "de.err.count=-\n");
		return;
	}
	unsigned n = log->used <= M17L_ERRLOG_N ? log->used : M17L_ERRLOG_N;
	dl_text(t, "de.err.count=%u\n", n);
	dl_text(t, "de.err.total=%lu\n", (unsigned long)log->total);
	dl_text(t, "de.err.dropped=%lu\n", (unsigned long)log->dropped);
	dl_text(t, "de.err.evicted=%lu\n", (unsigned long)log->evicted);
	dl_text(t, "de.err.saturated=%lu\n", (unsigned long)log->saturated);
	// oldest first: the ring's next slot is the oldest once it is full
	for (unsigned k = 0; k < n; k++) {
		unsigned i = n < M17L_ERRLOG_N ? k : (log->next + k) % M17L_ERRLOG_N;
		const m17l_err_t *e = &log->e[i];
		// t,first,subsystem,code,severity,count
		dl_text(t, "de.e%u=%lu,%u,%u,%u,%u,%u\n", k, (unsigned long)e->t_s, (unsigned)e->first_s,
			(unsigned)e->subsys, (unsigned)e->code, (unsigned)e->sev, (unsigned)e->count);
	}
}

// ---- the Audio Test's telemetry (section 53) -------------------------------------------------------------------------

static const char *const atest_keys[M17L_ATEST_KEYS] = {
	"version", "level", "state", "mode", "play", "source", "last_error", "pool_bytes", "pool_used", "codec_last_us",
	"codec_max_us", "codec_avg_us", "saturated", "out_clipped", "underruns", "overruns", "blocks", "sessions",
	"cycles", "errors", "rec_ms", "cap_ms",
};

void m17l_diag_atest_begin(m17l_diag_atest_out_t *o, dl_text_t *t, uint32_t seq)
{
	o->t = t;
	o->kept = 0;
	o->dropped = 0;
	o->seen = 0;
	dl_text(t, "dat.built=1\n");
	dl_text(t, "dat.schema=%u\n", (unsigned)M17L_DIAG_SCHEMA);
	kv_u32(t, "dat.seq", seq);
}

static bool atest_value_ok(const char *v)
{
	size_t n = 0;
	for (; v[n] != '\0'; n++) {
		char c = v[n];
		if (n >= M17L_ATEST_VAL_MAX || !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || c == '_' || c == '?'))
			return false;
	}
	return n > 0;
}

void m17l_diag_atest_kv(void *ctx, const char *key, const char *value)
{
	m17l_diag_atest_out_t *o = ctx;
	if (o == NULL || o->t == NULL)
		return;
	if (key != NULL && value != NULL && strncmp(key, "atest.", 6) == 0 && atest_value_ok(value)) {
		for (unsigned i = 0; i < M17L_ATEST_KEYS; i++) {
			if (strcmp(key + 6, atest_keys[i]) != 0)
				continue;
			if (o->seen & (1u << i))
				break;
			o->seen |= 1u << i;
			dl_text(o->t, "atest.%s=%s\n", atest_keys[i], value);
			o->kept++;
			return;
		}
	}
	if (o->dropped < 0xFFu)
		o->dropped++;
}

void m17l_diag_atest_end(m17l_diag_atest_out_t *o)
{
	dl_text(o->t, "dat.keys=%u\n", (unsigned)o->kept);
	dl_text(o->t, "dat.dropped=%u\n", (unsigned)o->dropped);
}

// ---- screen values --------------------------------------------------------------------------------------------------

static bool put(char *out, size_t len, const char *fmt, ...) __attribute__((format(printf, 3, 4)));
static bool put(char *out, size_t len, const char *fmt, ...)
{
	va_list ap;
	va_start(ap, fmt);
	dl_vfmt(out, len, fmt, ap);
	va_end(ap);
	return true;
}

static bool unknown(char *out, size_t len)
{
	if (len > 1) {
		out[0] = '-';
		out[1] = '\0';
	} else if (len == 1) {
		out[0] = '\0';
	}
	return false;
}

static bool str_val(char *out, size_t len, const char *v)
{
	if (v[0] == '\0')
		return unknown(out, len);
	char c[M17L_DIAG_VER_LEN];
	clean(c, v, sizeof c);
	return put(out, len, "%s", c);
}

bool m17l_diag_value(const m17l_diag_snap_t *s, unsigned r, char *out, size_t len)
{
	if (out == NULL || len == 0)
		return false;
	switch (r) {
	case M17L_DR_PRODUCT:
		return put(out, len, "M17Link");
	case M17L_DR_FIRMWARE:
		return str_val(out, len, s->version);
	case M17L_DR_COMMIT:
		if (s->build_id == M17L_DIAG_U32_NONE)
			return unknown(out, len);
		return put(out, len, "%08lx%s", (unsigned long)s->build_id, s->dirty == 1 ? "+" : "");
	case M17L_DR_PROFILE:
		return str_val(out, len, s->profile);
	case M17L_DR_BUILD: {
		if (s->git_time == M17L_DIAG_U32_NONE || s->git_time == 0)
			return unknown(out, len);
		// the commit's UTC date from Unix seconds (days to a civil date, Howard Hinnant's algorithm)
		uint32_t z = s->git_time / 86400u + 719468u, era = z / 146097u, doe = z - era * 146097u;
		uint32_t yoe = (doe - doe / 1460u + doe / 36524u - doe / 146096u) / 365u;
		uint32_t doy = doe - (365u * yoe + yoe / 4u - yoe / 100u), mp = (5u * doy + 2u) / 153u;
		uint32_t d = doy - (153u * mp + 2u) / 5u + 1u, m = mp < 10u ? mp + 3u : mp - 9u;
		uint32_t y = yoe + era * 400u + (m <= 2u ? 1u : 0u);
		return put(out, len, "%04lu-%02lu-%02lu", (unsigned long)y, (unsigned long)m, (unsigned long)d);
	}
	case M17L_DR_HARDWARE:
		return str_val(out, len, s->board);
	case M17L_DR_UPTIME:
		if (s->uptime_s == M17L_DIAG_U32_NONE)
			return unknown(out, len);
		return put(out, len, "%lud %02lu:%02lu:%02lu", (unsigned long)(s->uptime_s / 86400u),
			   (unsigned long)(s->uptime_s / 3600u % 24u), (unsigned long)(s->uptime_s / 60u % 60u),
			   (unsigned long)(s->uptime_s % 60u));
	case M17L_DR_RESET:
		return str_val(out, len, s->reset_name);
	case M17L_DR_CRASH:
		if (s->crash_valid == M17L_DIAG_U8_NONE)
			return unknown(out, len);
		return put(out, len, "%s", s->crash_valid ? "1" : "0");
	case M17L_DR_DIAG:
		return put(out, len, "%s s%u L%u%s", M17L_DIAG_MODULE_VER, (unsigned)s->schema, (unsigned)s->level,
			   s->synthetic ? " SIM" : "");
	case M17L_DR_HEAP_FREE:
		if (s->heap_free == M17L_DIAG_U32_NONE)
			return unknown(out, len);
		return put(out, len, "%lu B", (unsigned long)s->heap_free);
	case M17L_DR_HEAP_MIN:
		if (s->heap_min_free == M17L_DIAG_U32_NONE)
			return unknown(out, len);
		return put(out, len, "%lu B", (unsigned long)s->heap_min_free);
	case M17L_DR_STACK_MIN:
		if (s->stk_min_free == M17L_DIAG_U32_NONE)
			return unknown(out, len);
		return put(out, len, "%lu B %s", (unsigned long)s->stk_min_free, s->stk_min_task);
	case M17L_DR_BATT_V:
		if (s->batt_mv == M17L_DIAG_U16_NONE || s->batt_mv == 0)
			return unknown(out, len);
		return put(out, len, "%u.%02u V", (unsigned)(s->batt_mv / 1000u), (unsigned)(s->batt_mv % 1000u / 10u));
	case M17L_DR_BATT_PCT:
		if (s->batt_pct == M17L_DIAG_U8_NONE)
			return unknown(out, len);
		return put(out, len, "%u %%", (unsigned)s->batt_pct);
	case M17L_DR_BATT_WARN:
		if (s->batt_level > 2)
			return unknown(out, len);
		return put(out, len, "%s", s->batt_level == 0 ? "OK" : s->batt_level == 1 ? "LOW" : "CRIT");
	case M17L_DR_CHARGING:
		if (s->charging == M17L_DIAG_U8_NONE)
			return unknown(out, len);
		return put(out, len, "%s", s->charging ? "1" : "0");
	case M17L_DR_GPS:
		if (s->gps_present == M17L_DIAG_U8_NONE)
			return unknown(out, len);
		if (!s->gps_present)
			return put(out, len, "none");
		return put(out, len, "%s", s->gps_enabled == 1 ? (s->gps_running == 1 ? "on" : "on, silent") : "off");
	case M17L_DR_GPS_FIX:
		if (s->gps_fix == M17L_DIAG_U8_NONE)
			return unknown(out, len);
		return put(out, len, "%s", s->gps_fix ? "yes" : "no");
	case M17L_DR_GPS_SATS:
		if (s->gps_sats == M17L_DIAG_U8_NONE)
			return unknown(out, len);
		return put(out, len, "%u", (unsigned)s->gps_sats);
	case M17L_DR_GPS_AGE:
		if (s->gps_fix_age_ms == M17L_DIAG_U32_NONE)
			return unknown(out, len);
		return put(out, len, "%lu s", (unsigned long)(s->gps_fix_age_ms / 1000u));
	case M17L_DR_MSGS:
		if (s->msg_inbox == M17L_DIAG_U8_NONE)
			return unknown(out, len);
		return put(out, len, "%u/%u  %u/%u", (unsigned)s->msg_inbox, (unsigned)s->msg_inbox_cap,
			   (unsigned)s->msg_sent, (unsigned)s->msg_sent_cap);
	case M17L_DR_CODEC:
		if (s->audio.codec == M17L_DA_CODEC_UNKNOWN)
			return unknown(out, len);
		return put(out, len, "%s", s->audio.codec == M17L_DA_CODEC_C2_1600 ? "C2 1600" : "C2 3200");
	case M17L_DR_AUDIO_ERR:
		if (s->audio.underruns == M17L_DIAG_U32_NONE && s->audio.overruns == M17L_DIAG_U32_NONE)
			return unknown(out, len);
		return put(out, len, "U%lu O%lu", (unsigned long)(s->audio.underruns == M17L_DIAG_U32_NONE ? 0 : s->audio.underruns),
			   (unsigned long)(s->audio.overruns == M17L_DIAG_U32_NONE ? 0 : s->audio.overruns));
	case M17L_DR_ERRORS:
		return put(out, len, "%u (%lu)", (unsigned)s->err_used, (unsigned long)s->err_total);
	case M17L_DR_ERR_DROPPED:
		return put(out, len, "%lu", (unsigned long)s->err_dropped);
	default:
		return unknown(out, len);
	}
}

#endif
