/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* M17Link Audio Test (Phase 22C): see m17l_atest.h. Builds empty without M17L_ATEST_LEVEL. */
#include "m17l_atest.h"

#if M17L_ATEST_LEVEL

#include <string.h>

#define LOAD(x) __atomic_load_n(&(x), __ATOMIC_ACQUIRE)
#define STORE(x, v) __atomic_store_n(&(x), (v), __ATOMIC_RELEASE)

_Static_assert(sizeof(m17l_atest_tlm_t) == 64, "the telemetry layout is fixed (version 1)");

#if M17L_ATEST_LEVEL >= 2
/* RAM only. Lent to the engine at enter, wiped at leave, clear and every new recording. Never written to flash. */
#ifdef M17L_SHARED_POOL
#include "m17l_pool.h"
_Static_assert(M17L_ATEST_POOL <= M17L_SHARED_POOL, "the shared block holds the recording pool");
static uint8_t *at_pool;	/* the shared block between enter and leave, else NULL */
#else
static uint8_t at_pool[M17L_ATEST_POOL] __attribute__((aligned(8)));
#endif
#endif

/* The built-in test signal (tools/audio-lab/scripts/make_atest_signal.py --check keeps these equal to the
 * generator): one 64-sample period (125 Hz) of an /a/-like and an /i/-like harmonic complex, about -20 dBFS RMS, peaks at -6 dBFS at most */
static const int16_t sig_a[64] = {
	-2848, -5714, -4906, -1579, 1241, 9294, 16384, 7455, 724, -2139, -5257, -5493, -2235, -128, 275, 1322,
	1535, 741, 741, 1016, -51, -1119, -1722, -2204, -2018, -496, 866, 1575, 1595, 893, -538, -1448,
	-1749, -1461, -897, -112, 253, 512, 513, 490, 204, -210, -1020, -1522, -1752, -1341, -328, 1085,
	1620, 1520, 681, -756, -2167, -2121, -1657, -972, 146, 1081, 639, 881, 1581, 1184, 147, -233,
};
static const int16_t sig_i[64] = {
	1227, 2223, 3912, 6616, 3983, 6843, 13355, 5443, 4607, 6395, 3516, 2030, 1159, 1031, -367, -2467,
	-1535, -2128, -4152, -3223, -3230, -3965, -3740, -3345, -2829, -2923, -2666, -1294, -1467, -1193, -49, 185,
	405, 959, 1267, 1790, 1467, 1781, 2228, 1666, 1523, 1761, 1181, 909, 311, 203, -198, -1344,
	-1387, -1434, -2848, -2846, -2912, -3401, -3817, -3904, -3107, -3409, -4048, -1746, -1787, -2292, -3, 1078,
};

/* ------------------------------------------------------------------------------------------------ helpers */

/* round(log2(1 + i / 16) * 256), i = 0 .. 16: the fraction of a base-2 logarithm in Q8, interpolated */
static const uint16_t l2f[17] = {0, 22, 44, 63, 82, 100, 118, 134, 150, 165, 179, 193, 207, 220, 232, 244, 256};

int16_t m17l_atest_db10(uint32_t e)
{
	if (e == 0)
		return -999;
	if (e > (1u << 22))
		e = 1u << 22;
	int n = 0;
	while ((e >> n) > 1u)
		n++;
	/* the 8 bits under the top one: index and remainder for the 17-point table */
	uint32_t f = n >= 8 ? (e >> (n - 8)) & 255u : (e << (8 - n)) & 255u;
	uint32_t i = f >> 4, r = f & 15u;
	int32_t frac = (int32_t)l2f[i] + (((int32_t)l2f[i + 1] - (int32_t)l2f[i]) * (int32_t)r + 8) / 16;
	int32_t rel = (int32_t)(22 * 256) - (n * 256 + frac);
	int32_t d = (rel * 30103 + 128000) / 256000;
	return (int16_t)(d > 998 ? -998 : -d);
}

static int16_t peak_db(uint32_t p) { return m17l_atest_db10((p * p) >> 8); }

void m17l_atest_signal(uint32_t pos, int16_t out[M17L_ATEST_BLOCK])
{
	/* Syllables of 320 ms: 240 ms of a vowel with 40 ms ramps, then 80 ms of silence; /a/ and /i/ take turns */
	for (unsigned i = 0; i < M17L_ATEST_BLOCK; i++) {
		uint32_t n = pos + i;
		uint32_t s = n % 2560u;                 /* 320 ms */
		uint32_t g;                             /* Q8 envelope */
		if (s >= 1920u)
			g = 0;
		else if (s < 320u)
			g = s * 256u / 320u;
		else if (s >= 1600u)
			g = (1920u - s) * 256u / 320u;
		else
			g = 256u;
		const int16_t *t = ((n / 2560u) & 1u) ? sig_i : sig_a;
		out[i] = (int16_t)(((int32_t)t[n & 63u] * (int32_t)g) / 256);
	}
}

static const char *const st_names[M17L_AT_STATE_COUNT] = {
	"disabled", "idle", "acquiring", "ready", "meter", "recording", "processing", "recorded", "playing", "stopping",
	"error",
};
static const char *const err_names[M17L_AT_E_COUNT] = {
	"none", "busy", "no_session", "no_mic", "no_memory", "codec", "empty", "timeout", "preempted", "state", "arg",
	"disabled",
};

const char *m17l_atest_state_name(unsigned s) { return s < M17L_AT_STATE_COUNT ? st_names[s] : "?"; }
const char *m17l_atest_err_name(unsigned e) { return e < M17L_AT_E_COUNT ? err_names[e] : "?"; }

uint32_t m17l_atest_capacity_ms(unsigned kind)
{
#if M17L_ATEST_LEVEL >= 2
#if M17L_ATEST_LEVEL < 3
	if (kind == M17L_AT_KIND_C3200 || kind == M17L_AT_KIND_C1600)
		return 0;
#endif
	if (kind != M17L_AT_KIND_ALAW && kind != M17L_AT_KIND_PCM16 && kind != M17L_AT_KIND_C3200 &&
	    kind != M17L_AT_KIND_C1600)
		return 0;
	return m17l_adiag_capacity_ms(M17L_ATEST_POOL, (m17l_adiag_kind_t)kind);
#else
	(void)kind;
	return 0;
#endif
}

/* ------------------------------------------------------------------------------------------------ states */

static bool held(unsigned s)
{
	return s == M17L_AT_ACQUIRING || s == M17L_AT_READY || s == M17L_AT_METER || s == M17L_AT_RECORDING ||
	       s == M17L_AT_PROCESSING || s == M17L_AT_PLAYING || s == M17L_AT_STOPPING;
}

/* the states where the audio task owns the engine */
static bool audio_owned(unsigned s)
{
	return s == M17L_AT_READY || s == M17L_AT_METER || s == M17L_AT_RECORDING || s == M17L_AT_PROCESSING ||
	       s == M17L_AT_PLAYING;
}

static void set_err(m17l_atest_t *t, unsigned e)
{
	t->err = (uint8_t)e;
	if (e != M17L_AT_E_NONE) {
		t->last_err = (uint8_t)e;
		t->t_errors++;
	}
}

/* the state after an action, with nothing held */
static unsigned rest_state(const m17l_atest_t *t)
{
	if (t->err != M17L_AT_E_NONE)
		return M17L_AT_ERROR;
	return t->has_take ? M17L_AT_RECORDED : M17L_AT_IDLE;
}

#if M17L_ATEST_LEVEL >= 2
static void sync_take(m17l_atest_t *t)
{
	m17l_adiag_status_t st;
	m17l_adiag_status(&t->eng, &st);
	t->has_take = st.state == M17L_ADIAG_READY && st.rec_samples != 0;
}
#endif

int m17l_atest_enter(m17l_atest_t *t, const m17l_atest_ops_t *ops)
{
	if (t == NULL || ops == NULL || ops->acquire == NULL || ops->release == NULL || ops->active == NULL ||
	    ops->refused == NULL || ops->now_ms == NULL)
		return -(int)M17L_AT_E_ARG;
	if (t->state != M17L_AT_DISABLED)
		m17l_atest_leave(t);
#if M17L_ATEST_LEVEL >= 2 && defined(M17L_SHARED_POOL)
	at_pool = m17l_pool_claim(M17L_POOL_AUDIO_TEST, M17L_ATEST_POOL);
	if (at_pool == NULL)
		return -(int)M17L_AT_E_NO_MEMORY;	/* HD DATA has it: the state stays DISABLED */
#endif
	t->ops = ops;
	t->err = M17L_AT_E_NONE;
	t->action = M17L_AT_ACT_NONE;
	t->has_take = 0;
	t->stop_req = 0;
	t->released = 1;
	t->a_kind = M17L_AT_KIND_NONE;
#if M17L_ATEST_LEVEL >= 2
	m17l_adiag_init(&t->eng, at_pool, M17L_ATEST_POOL, &ops->codec);
#endif
	STORE(t->state, (uint8_t)M17L_AT_IDLE);
	return 0;
}

static void give_back(m17l_atest_t *t)
{
	if (!t->released && t->ops != NULL) {
		t->ops->release(t->ops->ctx);
		t->released = 1;
	}
}

static void count_stream(m17l_atest_t *t, bool start)
{
	uint32_t late = 0, drop = 0;
	if (t->ops == NULL || t->ops->stream_counts == NULL)
		return;
	t->ops->stream_counts(t->ops->ctx, &late, &drop);
	if (start) {
		t->late0 = late;
		t->drop0 = drop;
	} else {
		t->t_under += late - t->late0;
		t->t_over += drop - t->drop0;
		t->late0 = late;
		t->drop0 = drop;
	}
}

void m17l_atest_leave(m17l_atest_t *t)
{
	if (t == NULL)
		return;
	/* release first: after it returns the audio task no longer calls m17l_atest_block, so the engine is ours */
	if (held(t->state)) {
		give_back(t);
		count_stream(t, false);
	}
#if M17L_ATEST_LEVEL >= 2
	m17l_adiag_exit(&t->eng);            /* wipes the pool */
#ifdef M17L_SHARED_POOL
	if (at_pool != NULL) {
		at_pool = NULL;
		m17l_pool_release(M17L_POOL_AUDIO_TEST);
	}
#endif
#endif
	t->ops = NULL;
	t->has_take = 0;
	t->action = M17L_AT_ACT_NONE;
	t->err = M17L_AT_E_NONE;
	t->stop_req = 0;
	t->released = 1;
	t->a_kind = M17L_AT_KIND_NONE;
	STORE(t->state, (uint8_t)M17L_AT_DISABLED);
}

void m17l_atest_shutdown(m17l_atest_t *t)
{
	m17l_atest_leave(t);
}

static int start(m17l_atest_t *t, unsigned action, bool mic)
{
	int rc = t->ops->acquire(t->ops->ctx, mic);
	if (rc < 0) {
		set_err(t, (unsigned)-rc);
		STORE(t->state, (uint8_t)M17L_AT_ERROR);
		return rc;
	}
	t->released = 0;
	t->action = (uint8_t)action;
	t->err = M17L_AT_E_NONE;
	t->stop_req = 0;
	t->t_acq = t->ops->now_ms(t->ops->ctx);
	t->t_sessions++;
	count_stream(t, true);
	STORE(t->state, (uint8_t)M17L_AT_ACQUIRING);
	return 0;
}

static int may_start(const m17l_atest_t *t)
{
	if (t == NULL || t->ops == NULL)
		return -(int)M17L_AT_E_STATE;
	unsigned s = LOAD(t->state);
	if (s != M17L_AT_IDLE && s != M17L_AT_RECORDED && s != M17L_AT_ERROR)
		return -(int)M17L_AT_E_STATE;
	/* the last test's resources are not all back yet (the radio task stops the stream at its next poll) */
	if (t->ops->active(t->ops->ctx))
		return -(int)M17L_AT_E_BUSY;
	return 0;
}

static int check_source(const m17l_atest_t *t, m17l_atest_source_t src)
{
	if (src != M17L_AT_SRC_MIC && src != M17L_AT_SRC_TEST)
		return -(int)M17L_AT_E_ARG;
	if (src == M17L_AT_SRC_MIC && !t->ops->has_mic)
		return -(int)M17L_AT_E_NO_MIC;
	return 0;
}

int m17l_atest_meter(m17l_atest_t *t, m17l_atest_source_t src)
{
	int rc = may_start(t);
	if (rc == 0)
		rc = check_source(t, src);
	if (rc < 0)
		return rc;
	t->source = (uint8_t)src;
	t->m_peak = t->m_hold = 0;
	t->m_blocks = t->m_clip = 0;
	t->m_sat = 0;
	t->m_peak_db10 = t->m_rms_db10 = t->m_raw_db10 = t->m_hold_db10 = -999;
	return start(t, M17L_AT_ACT_METER, src == M17L_AT_SRC_MIC);
}

int m17l_atest_record(m17l_atest_t *t, unsigned kind, m17l_atest_source_t src)
{
#if M17L_ATEST_LEVEL >= 2
	int rc = may_start(t);
	if (rc == 0)
		rc = check_source(t, src);
	if (rc < 0)
		return rc;
	if (kind != M17L_AT_KIND_ALAW && kind != M17L_AT_KIND_PCM16 && kind != M17L_AT_KIND_C3200 &&
	    kind != M17L_AT_KIND_C1600)
		return -(int)M17L_AT_E_ARG;
	if (m17l_atest_capacity_ms(kind) == 0) {
		/* the same refusal as the engine's, without touching the audio path */
		bool codec = kind == M17L_AT_KIND_C3200 || kind == M17L_AT_KIND_C1600;
		if (codec && M17L_ATEST_LEVEL < 3)
			return -(int)M17L_AT_E_DISABLED;
		set_err(t, M17L_AT_E_NO_MEMORY);
		STORE(t->state, (uint8_t)M17L_AT_ERROR);
		return -(int)M17L_AT_E_NO_MEMORY;
	}
	t->source = (uint8_t)src;
	t->a_kind = (uint8_t)kind;
	/* a new recording discards the last one now, while the UI owns the engine */
	m17l_adiag_cancel(&t->eng);
	m17l_adiag_init(&t->eng, at_pool, M17L_ATEST_POOL, &t->ops->codec);
	t->has_take = 0;
	return start(t, M17L_AT_ACT_RECORD, src == M17L_AT_SRC_MIC);
#else
	(void)t; (void)kind; (void)src;
	return -(int)M17L_AT_E_DISABLED;
#endif
}

int m17l_atest_play(m17l_atest_t *t, unsigned opt)
{
#if M17L_ATEST_LEVEL >= 2
	int rc = may_start(t);
	if (rc < 0)
		return rc;
	if ((opt & ~(M17L_AT_OPT_SKIP_FIRST | M17L_AT_OPT_NEUTRAL_FIRST)) != 0 ||
	    opt == (M17L_AT_OPT_SKIP_FIRST | M17L_AT_OPT_NEUTRAL_FIRST))
		return -(int)M17L_AT_E_ARG;
	if (!t->has_take)
		return -(int)M17L_AT_E_STATE;
	t->a_opt = (uint8_t)opt;
	t->a_play = t->a_kind == M17L_AT_KIND_C3200 ? M17L_ADIAG_PLAY_3200 :
		    t->a_kind == M17L_AT_KIND_C1600 ? M17L_ADIAG_PLAY_1600 : M17L_ADIAG_PLAY_ORIGINAL;
	return start(t, M17L_AT_ACT_PLAY, false);
#else
	(void)t; (void)opt;
	return -(int)M17L_AT_E_DISABLED;
#endif
}

int m17l_atest_stop(m17l_atest_t *t)
{
	if (t == NULL)
		return -(int)M17L_AT_E_ARG;
	unsigned s = LOAD(t->state);
	if (s == M17L_AT_ACQUIRING) {
		/* nothing ran yet: give the request back now */
		give_back(t);
		count_stream(t, false);
		STORE(t->state, (uint8_t)M17L_AT_STOPPING);
		return 0;
	}
	if (!audio_owned(s))
		return -(int)M17L_AT_E_STATE;
	STORE(t->stop_req, (uint8_t)1);
	return 0;
}

void m17l_atest_cancel(m17l_atest_t *t)
{
	if (t == NULL || t->ops == NULL)
		return;
	unsigned s = LOAD(t->state);
	if (s == M17L_AT_ERROR) {
		t->err = M17L_AT_E_NONE;
		STORE(t->state, (uint8_t)(t->has_take ? M17L_AT_RECORDED : M17L_AT_IDLE));
		return;
	}
	if (s == M17L_AT_ACQUIRING || audio_owned(s)) {
		/* a recording in progress is discarded: release first, then the engine is the UI's */
		bool rec = t->action == M17L_AT_ACT_RECORD && s != M17L_AT_PROCESSING;
		give_back(t);
		count_stream(t, false);
#if M17L_ATEST_LEVEL >= 2
		m17l_adiag_cancel(&t->eng);
		if (rec)
			m17l_adiag_init(&t->eng, at_pool, M17L_ATEST_POOL, &t->ops->codec);
		sync_take(t);
#else
		(void)rec;
#endif
		STORE(t->state, (uint8_t)M17L_AT_STOPPING);
	}
}

int m17l_atest_clear(m17l_atest_t *t)
{
	if (t == NULL || t->ops == NULL)
		return -(int)M17L_AT_E_ARG;
	unsigned s = LOAD(t->state);
	if (s != M17L_AT_IDLE && s != M17L_AT_RECORDED && s != M17L_AT_ERROR)
		return -(int)M17L_AT_E_STATE;
#if M17L_ATEST_LEVEL >= 2
	m17l_adiag_init(&t->eng, at_pool, M17L_ATEST_POOL, &t->ops->codec);     /* wipes the pool */
#endif
	t->has_take = 0;
	t->a_kind = M17L_AT_KIND_NONE;
	t->err = M17L_AT_E_NONE;
	STORE(t->state, (uint8_t)M17L_AT_IDLE);
	return 0;
}

void m17l_atest_tick(m17l_atest_t *t)
{
	if (t == NULL || t->ops == NULL)
		return;
	const m17l_atest_ops_t *o = t->ops;
	unsigned s = LOAD(t->state);
	if (s == M17L_AT_ACQUIRING) {
		int r = o->refused(o->ctx);
		uint32_t waited = o->now_ms(o->ctx) - t->t_acq;
		if (r < 0 || waited >= M17L_ATEST_ACQUIRE_MS) {
			give_back(t);
			count_stream(t, false);
			/* a block may have come in between: the engine is the UI's again only now */
#if M17L_ATEST_LEVEL >= 2
			m17l_adiag_cancel(&t->eng);	/* a recording just begun is discarded, a playback keeps its take */
			sync_take(t);
#endif
			set_err(t, r < 0 ? (unsigned)-r : M17L_AT_E_TIMEOUT);
			STORE(t->state, (uint8_t)M17L_AT_STOPPING);
			s = M17L_AT_STOPPING;
		}
	} else if (audio_owned(s)) {
		int r = o->refused(o->ctx);
		if (r < 0 || !o->active(o->ctx)) {
			/* taken away (PTT, a call, the session ended): no more blocks come, the engine is the UI's */
			bool rec = s == M17L_AT_RECORDING || (s == M17L_AT_READY && t->action == M17L_AT_ACT_RECORD);
			give_back(t);
			count_stream(t, false);
#if M17L_ATEST_LEVEL >= 2
			m17l_adiag_cancel(&t->eng);
			if (rec)
				m17l_adiag_init(&t->eng, at_pool, M17L_ATEST_POOL, &o->codec);
			sync_take(t);
#else
			(void)rec;
#endif
			set_err(t, r < 0 ? (unsigned)-r : M17L_AT_E_PREEMPTED);
			STORE(t->state, (uint8_t)M17L_AT_STOPPING);
			s = M17L_AT_STOPPING;
		}
	}
	if (s == M17L_AT_STOPPING) {
		if (!t->released) {
			give_back(t);
			count_stream(t, false);
		}
		if (!o->active(o->ctx)) {
			t->action = M17L_AT_ACT_NONE;
			STORE(t->state, (uint8_t)rest_state(t));
		}
	}
}

/* ------------------------------------------------------------------------------------------------ audio task */

#if M17L_ATEST_LEVEL >= 2
static uint32_t us(const m17l_atest_t *t)
{
	return t->ops->now_us != NULL ? t->ops->now_us(t->ops->ctx) : 0u;
}

static void timed(m17l_atest_t *t, uint32_t t0)
{
	if (t->ops->now_us == NULL)
		return;
	uint32_t d = us(t) - t0;
	t->c_last = d;
	if (d > t->c_max)
		t->c_max = d;
	/* running average, 1/16 weight, kept x16 */
	t->c_avg16 = t->c_avg16 == 0 ? d * 16u : t->c_avg16 - t->c_avg16 / 16u + d;
}
#endif

static void meter_block(m17l_atest_t *t, const int16_t *raw, const int16_t *pcm)
{
	uint32_t p = 0, rp = 0, e = 0, clip = 0;
	for (unsigned i = 0; i < M17L_ATEST_BLOCK; i++) {
		int v = pcm[i];
		uint32_t m = (uint32_t)(v < 0 ? -v : v);
		if (m > p)
			p = m;
		if (m >= (uint32_t)M17L_ATEST_CLIP)
			clip++;
		uint32_t q = m >> 4;
		e += q * q;
		if (raw != NULL) {
			int w = raw[i];
			uint32_t rm = (uint32_t)(w < 0 ? -w : w);
			if (rm > rp)
				rp = rm;
			if (rm >= (uint32_t)M17L_ATEST_CLIP)
				clip++;
		}
	}
	if (p > 32767u)
		p = 32767u;
	if (rp > 32767u)
		rp = 32767u;
	t->m_peak_db10 = peak_db(p);
	t->m_rms_db10 = m17l_atest_db10(e / M17L_ATEST_BLOCK);
	t->m_raw_db10 = raw != NULL ? peak_db(rp) : -999;
	if (p > t->m_hold) {
		t->m_hold = (uint16_t)p;
		t->m_hold_db10 = t->m_peak_db10;
	}
	t->m_blocks++;
	t->m_clip += clip;
	t->t_sat += clip;
	if (clip != 0 || t->m_peak_db10 >= M17L_ATEST_SAT_DB10 || (raw != NULL && t->m_raw_db10 >= M17L_ATEST_SAT_DB10))
		t->m_sat = 1;
}

/* the action starts in the first block (READY): the engine is the audio task's from here */
static void begin_action(m17l_atest_t *t)
{
#if M17L_ATEST_LEVEL >= 2
	int rc = 0;
	if (t->action == M17L_AT_ACT_RECORD) {
		rc = m17l_adiag_record_start(&t->eng, 0, (m17l_adiag_kind_t)t->a_kind);
		if (rc == 0) {
			t->state = M17L_AT_RECORDING;
			return;
		}
	} else if (t->action == M17L_AT_ACT_PLAY) {
		rc = m17l_adiag_play_start_opt(&t->eng, (m17l_adiag_play_t)t->a_play,
					       (t->a_opt & M17L_AT_OPT_SKIP_FIRST ? M17L_ADIAG_PF_SKIP_FIRST : 0u) |
					       (t->a_opt & M17L_AT_OPT_NEUTRAL_FIRST ? M17L_ADIAG_PF_NEUTRAL_FIRST : 0u));
		if (rc == 0) {
			t->play_kind = t->a_play;
			t->state = M17L_AT_PLAYING;
			return;
		}
	}
	if (rc < 0) {
		static const uint8_t map[] = {M17L_AT_E_NONE, M17L_AT_E_NO_MEMORY, M17L_AT_E_CODEC, M17L_AT_E_EMPTY,
					      M17L_AT_E_STATE, M17L_AT_E_ARG};
		unsigned e = (unsigned)-rc;
		set_err(t, e < sizeof map ? map[e] : M17L_AT_E_STATE);
		m17l_adiag_cancel(&t->eng);
		sync_take(t);
		t->state = M17L_AT_STOPPING;
		return;
	}
#endif
	t->state = M17L_AT_METER;
}

bool m17l_atest_block(m17l_atest_t *t, const int16_t *raw, const int16_t *pcm, int16_t spk[M17L_ATEST_BLOCK])
{
	if (spk == NULL)
		return false;
	memset(spk, 0, M17L_ATEST_BLOCK * sizeof spk[0]);
	if (t == NULL || t->ops == NULL)
		return false;
	unsigned s = LOAD(t->state);
	if (s != M17L_AT_ACQUIRING && !audio_owned(s))
		return false;            /* STOPPING and the rest: silence, nothing touched */
	STORE(t->seq, t->seq + 1u);      /* odd: the view is being written */
	t->t_blocks++;
	bool play = false;
	if (s == M17L_AT_ACQUIRING) {
		t->state = M17L_AT_READY;
		s = M17L_AT_READY;
	}
	bool stop = LOAD(t->stop_req) != 0;
	/* the input for METER and RECORDING: the microphone (as the encoder sees it) or the test signal */
	const int16_t *in = pcm, *in_raw = raw;
	if (t->source == M17L_AT_SRC_TEST && (t->action == M17L_AT_ACT_METER || t->action == M17L_AT_ACT_RECORD)) {
		/* spk is silent while recording: use it as the test signal's block, then clear it again below */
		m17l_atest_signal(t->sig_pos, spk);
		t->sig_pos += M17L_ATEST_BLOCK;
		in = spk;
		in_raw = NULL;
	}
	if (s == M17L_AT_READY) {
		if (stop) {
			t->state = M17L_AT_STOPPING;
		} else {
			begin_action(t);
			s = t->state;
		}
	}
	if (s == M17L_AT_METER) {
		if (in != NULL)
			meter_block(t, in_raw, in);
		if (stop)
			t->state = M17L_AT_STOPPING;
	}
#if M17L_ATEST_LEVEL >= 2
	else if (s == M17L_AT_RECORDING) {
		int r = 1;
		if (in != NULL) {
			meter_block(t, in_raw, in);
			uint32_t t0 = us(t);
			r = m17l_adiag_mic_block(&t->eng, in_raw, in);
			if (t->a_kind == M17L_AT_KIND_C3200 || t->a_kind == M17L_AT_KIND_C1600)
				timed(t, t0);
		}
		if (r == 1 && stop)
			r = m17l_adiag_record_stop(&t->eng) < 0 ? -1 : 0;
		if (r <= 0) {
			m17l_adiag_status_t st;
			m17l_adiag_status(&t->eng, &st);
			if (st.state == M17L_ADIAG_ERROR) {
				set_err(t, st.err == M17L_ADIAG_E_EMPTY ? M17L_AT_E_EMPTY : M17L_AT_E_STATE);
				m17l_adiag_cancel(&t->eng);
				t->has_take = 0;
				t->state = M17L_AT_STOPPING;
			} else {
				t->state = st.state == M17L_ADIAG_PROCESSING ? M17L_AT_PROCESSING : M17L_AT_STOPPING;
				if (st.state == M17L_ADIAG_READY)
					t->has_take = 1;
			}
		}
	} else if (s == M17L_AT_PROCESSING) {
		/* one encoder flush step a block (C3200: 1, C1600: 2 or 3) */
		uint32_t t0 = us(t);
		int r = m17l_adiag_process_step(&t->eng);
		timed(t, t0);
		if (r <= 0) {
			sync_take(t);
			t->state = M17L_AT_STOPPING;
		}
	} else if (s == M17L_AT_PLAYING) {
		if (stop) {
			m17l_adiag_cancel(&t->eng);     /* PLAYING -> READY: the recording stays */
			t->state = M17L_AT_STOPPING;
		} else {
			uint32_t t0 = us(t);
			int r = m17l_adiag_play_block(&t->eng, spk);
			if (t->play_kind != M17L_ADIAG_PLAY_ORIGINAL)
				timed(t, t0);
			if (r == 1) {
				play = true;
				for (unsigned i = 0; i < M17L_ATEST_BLOCK; i++)
					if (spk[i] == 32767 || spk[i] <= -32767)
						t->t_oclip++;
			} else {
				t->state = M17L_AT_STOPPING;
			}
		}
	}
#endif
	if (!play)
		memset(spk, 0, M17L_ATEST_BLOCK * sizeof spk[0]);
	if (t->state == M17L_AT_STOPPING)
		STORE(t->stop_req, (uint8_t)0);
	STORE(t->seq, t->seq + 1u);      /* even: consistent */
	return play;
}

/* ------------------------------------------------------------------------------------------------ views */

static void view_once(const m17l_atest_t *t, m17l_atest_view_t *v)
{
	memset(v, 0, sizeof *v);
	v->level = M17L_ATEST_LEVEL;
	v->state = t->state;
	v->err = t->err;
	v->action = t->action;
	v->source = t->source;
	v->has_mic = t->ops != NULL && t->ops->has_mic;
	v->has_take = t->has_take != 0;
	v->skip_first = (t->a_opt & M17L_AT_OPT_SKIP_FIRST) != 0;
	v->neutral_first = (t->a_opt & M17L_AT_OPT_NEUTRAL_FIRST) != 0;
	v->kind = t->a_kind;
	v->play_kind = t->play_kind;
	v->peak_db10 = t->m_peak_db10;
	v->rms_db10 = t->m_rms_db10;
	v->raw_peak_db10 = t->m_raw_db10;
	v->hold_db10 = t->m_hold_db10;
	v->saturated = t->m_sat != 0;
	v->meter_samples = t->m_blocks * M17L_ATEST_BLOCK;
	v->meter_clipped = t->m_clip;
	v->pool_bytes = M17L_ATEST_POOL;
	v->take_rms_db10 = v->take_peak_db10 = v->out_peak_db10 = -999;
#if M17L_ATEST_LEVEL >= 2
	m17l_adiag_status_t st;
	m17l_adiag_status(&t->eng, &st);
	v->warn = st.warn;
	v->rec_ms = st.rec_samples / 8u;
	v->cap_ms = st.cap_samples != 0 ? st.cap_samples / 8u : m17l_atest_capacity_ms(t->a_kind);
	if (st.state == M17L_ADIAG_PLAYING) {
		v->play_ms = st.pos / 8u;
		v->play_total_ms = st.total / 8u;
	}
	if (t->a_kind != M17L_AT_KIND_NONE && st.cap_samples != 0) {
		uint32_t per = t->a_kind == M17L_AT_KIND_ALAW ? 160u : t->a_kind == M17L_AT_KIND_PCM16 ? 320u :
			       t->a_kind == M17L_AT_KIND_C3200 ? 8u : 4u;
		uint32_t over = t->a_kind == M17L_AT_KIND_C3200 || t->a_kind == M17L_AT_KIND_C1600 ? 8u : 0u;
		uint32_t rb = st.rec_samples / M17L_ATEST_BLOCK;
		v->pool_used = rb * per + (rb != 0 ? over : 0u);
	}
	v->take_rms_db10 = st.take_rms_db10;
	v->take_peak_db10 = st.take_peak_db10;
	v->out_peak_db10 = st.out_peak_db10;
	v->take_clipped = st.clip_samples;
	v->out_clipped = st.out_clip_samples;
	v->cycles = st.cycles;
#endif
	v->codec_last_us = t->c_last;
	v->codec_max_us = t->c_max;
	v->codec_avg_us = t->c_avg16 / 16u;
	v->underruns = t->t_under;
	v->overruns = t->t_over;
	v->blocks = t->t_blocks;
}

void m17l_atest_view(const m17l_atest_t *t, m17l_atest_view_t *v)
{
	if (v == NULL)
		return;
	if (t == NULL) {
		memset(v, 0, sizeof *v);
		return;
	}
	/* a seqlock: the audio task outranks us, so a copy is retried when a block was handled during it */
	for (int tries = 0; tries < 4; tries++) {
		uint32_t a = LOAD(t->seq);
		if (a & 1u)
			continue;
		view_once(t, v);
		if (LOAD(t->seq) == a)
			return;
	}
	view_once(t, v);
}

void m17l_atest_telemetry(const m17l_atest_t *t, m17l_atest_tlm_t *o)
{
	if (o == NULL)
		return;
	memset(o, 0, sizeof *o);
	o->version = M17L_ATEST_TLM_VERSION;
	o->size = (uint8_t)sizeof *o;
	o->level = M17L_ATEST_LEVEL;
	o->mode = M17L_AT_KIND_NONE;
	if (t == NULL)
		return;
	m17l_atest_view_t v;
	m17l_atest_view(t, &v);
	o->state = v.state;
	o->mode = v.kind;
	o->play = v.play_kind;
	o->source = v.source;
	o->last_err = t->last_err;
	o->pool_bytes = v.pool_bytes;
	o->pool_used = v.pool_used;
	o->codec_last_us = v.codec_last_us;
	o->codec_max_us = v.codec_max_us;
	o->codec_avg_us = v.codec_avg_us;
	o->saturated = t->t_sat;
	o->out_clipped = t->t_oclip;
	o->underruns = v.underruns;
	o->overruns = v.overruns;
	o->blocks = v.blocks;
	o->sessions = t->t_sessions;
	o->cycles = v.cycles;
	o->errors = t->t_errors;
	o->rec_ms = (uint16_t)(v.rec_ms > 65535u ? 65535u : v.rec_ms);
	o->cap_ms = (uint16_t)(v.cap_ms > 65535u ? 65535u : v.cap_ms);
}

static void u32_text(uint32_t x, char *buf)
{
	char tmp[11];
	int n = 0;
	do {
		tmp[n++] = (char)('0' + x % 10u);
		x /= 10u;
	} while (x != 0 && n < 10);
	for (int i = 0; i < n; i++)
		buf[i] = tmp[n - 1 - i];
	buf[n] = '\0';
}

void m17l_atest_kv(const m17l_atest_t *t, void (*kv)(void *ctx, const char *key, const char *value), void *ctx)
{
	if (kv == NULL)
		return;
	m17l_atest_tlm_t o;
	m17l_atest_telemetry(t, &o);
	char b[12];
	static const char *const modes[] = {"none", "alaw", "3200", "1600", "pcm16"};
	static const char *const plays[] = {"original", "3200", "1600"};
	u32_text(o.version, b);
	kv(ctx, "atest.version", b);
	u32_text(o.level, b);
	kv(ctx, "atest.level", b);
	kv(ctx, "atest.state", m17l_atest_state_name(o.state));
	kv(ctx, "atest.mode", o.mode <= 4u ? modes[o.mode] : "none");
	kv(ctx, "atest.play", o.play <= 2u ? plays[o.play] : "?");
	kv(ctx, "atest.source", o.source == M17L_AT_SRC_TEST ? "test_signal" : "mic");
	kv(ctx, "atest.last_error", m17l_atest_err_name(o.last_err));
	const struct { const char *k; uint32_t v; } n[] = {
		{"atest.pool_bytes", o.pool_bytes}, {"atest.pool_used", o.pool_used},
		{"atest.codec_last_us", o.codec_last_us}, {"atest.codec_max_us", o.codec_max_us},
		{"atest.codec_avg_us", o.codec_avg_us}, {"atest.saturated", o.saturated},
		{"atest.out_clipped", o.out_clipped}, {"atest.underruns", o.underruns}, {"atest.overruns", o.overruns},
		{"atest.blocks", o.blocks}, {"atest.sessions", o.sessions}, {"atest.cycles", o.cycles},
		{"atest.errors", o.errors},
		{"atest.rec_ms", o.rec_ms}, {"atest.cap_ms", o.cap_ms},
	};
	for (unsigned i = 0; i < sizeof n / sizeof n[0]; i++) {
		u32_text(n[i].v, b);
		kv(ctx, n[i].k, b);
	}
}

#endif /* M17L_ATEST_LEVEL */
