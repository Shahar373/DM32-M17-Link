// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
//
// Phase 22C host tests of the Audio Test (firmware/apps/m17l_atest.c) with the diagnostic engine and the radio's
// fixed-point codecs. HOST, SYNTHETIC: no microphone, speaker, radio or file is opened; the "microphone" is generated
// here. The fake integrator below behaves as the firmware overlay does: acquire is granted at the next audio block,
// release stops the routing at once and gives the stream and codec back at the radio task's next poll, and the codec
// memory has the radio's layout (the 3200 and 1600 encoders share one union; the 1600 decoder leads with c2fx's).
//
//   cc -DM17L_ATEST_LEVEL=3 ... atest_host_test.c m17l_atest.c m17l_adiag.c <codecs> && ./a.out [cycles]
// Exit 0: every check passed. Prints one line per test.
#include "m17l_atest.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if !M17L_ATEST_LEVEL
#error "build with M17L_ATEST_LEVEL=1..3"
#endif

static int fails, checks;
#define CHECK(c)                                                                                                     \
	do {                                                                                                         \
		checks++;                                                                                            \
		if (!(c)) {                                                                                          \
			fails++;                                                                                     \
			fprintf(stderr, "%s:%d: CHECK(%s) failed\n", __FILE__, __LINE__, #c);                       \
		}                                                                                                    \
	} while (0)

// ------------------------------------------------------------------------------------------ the fake integrator
typedef struct {
	bool session, busy, has_mic, deliver;
	int refuse_after;	// >0: preempt after this many blocks
	int refused;
	bool routed, active, mic_route, granted;
	unsigned acquires, releases;
	uint32_t ms, us, late, dropped;
	unsigned blocks_seen, all_blocks;
	int mic_mode;		// 0 silence, 1 speech-like, 2 full-scale square (clipping), 3 low level
	uint32_t mic_pos;
	int spk_on_blocks;
	int spk_while_mic;	// a speaker block sounded while the mic route was on: must stay 0
} fake_t;

static fake_t fk;
static m17l_atest_t at;

#if M17L_ATEST_LEVEL >= 2
typedef struct {
	c2fx_scratch_t scratch;
	c2x1600_dec_t dec;
	union {
		uint64_t align;
		c2fx_enc_t enc;
		c2x1600_enc_t enc1600;
	} __attribute__((aligned(8))) tx;
} codec_mem_t;
static codec_mem_t cmem;
#endif

static int f_acquire(void *ctx, bool mic)
{
	(void)ctx;
	if (!fk.session)
		return -(int)M17L_AT_E_NO_SESSION;
	if (fk.busy || fk.active)
		return -(int)M17L_AT_E_BUSY;
	if (mic && !fk.has_mic)
		return -(int)M17L_AT_E_NO_MIC;
	fk.acquires++;
	fk.refused = 0;
	fk.routed = fk.active = fk.granted = true;
	fk.mic_route = mic;
	fk.blocks_seen = 0;
	return 0;
}

static void f_release(void *ctx)
{
	(void)ctx;
	if (fk.granted)
		fk.releases++;
	fk.granted = false;
	fk.routed = false;	// the audio task stops calling at once; active() drops at the next poll
}

static bool f_active(void *ctx) { (void)ctx; return fk.active; }
static int f_refused(void *ctx) { (void)ctx; return fk.refused; }
static uint32_t f_ms(void *ctx) { (void)ctx; return fk.ms; }
static uint32_t f_us(void *ctx) { (void)ctx; return fk.us += 7; }	// time passes between two reads
static void f_counts(void *ctx, uint32_t *late, uint32_t *dropped)
{
	(void)ctx;
	*late = fk.late;
	*dropped = fk.dropped;
}

static m17l_atest_ops_t ops;

static void ops_init(bool codec)
{
	memset(&ops, 0, sizeof ops);
	ops.acquire = f_acquire;
	ops.release = f_release;
	ops.active = f_active;
	ops.refused = f_refused;
	ops.now_ms = f_ms;
	ops.now_us = f_us;
	ops.stream_counts = f_counts;
	ops.has_mic = fk.has_mic;
#if M17L_ATEST_LEVEL >= 2
	if (codec) {
		ops.codec.enc3200 = &cmem.tx.enc;
		ops.codec.enc1600 = &cmem.tx.enc1600;
		ops.codec.dec3200 = &cmem.dec.fx;
		ops.codec.dec1600 = &cmem.dec;
		ops.codec.scratch = &cmem.scratch;
	}
#else
	(void)codec;
#endif
}

static void fake_reset(void)
{
	memset(&fk, 0, sizeof fk);
	fk.session = fk.has_mic = fk.deliver = true;
	fk.mic_mode = 1;
	fk.ms = 1000;
}

static void mic_block(int16_t raw[160], int16_t pcm[160])
{
	for (int i = 0; i < 160; i++) {
		uint32_t n = fk.mic_pos + (uint32_t)i;
		double v = 0;
		switch (fk.mic_mode) {
		case 1: {	// speech-like: a 140 Hz buzz with two formant-ish partials and a 3 Hz syllable envelope
			double env = 0.5 + 0.5 * sin(2 * M_PI * 3.0 * n / 8000.0);
			v = env * (6000 * sin(2 * M_PI * 140 * n / 8000.0) + 3000 * sin(2 * M_PI * 700 * n / 8000.0) +
				   1500 * sin(2 * M_PI * 1200 * n / 8000.0));
			break;
		}
		case 2: v = (n / 20) & 1 ? 32767 : -32768; break;
		case 3: v = 30 * sin(2 * M_PI * 440 * n / 8000.0); break;
		default: v = 0;
		}
		raw[i] = (int16_t)v;
		pcm[i] = (int16_t)v;
	}
	fk.mic_pos += 160;
}

// One 20 ms: the audio task's block (while routed), then the radio task's poll, then the UI tick
static void step(void)
{
	int16_t raw[160], pcm[160], spk[160];
	fk.ms += 20;
	fk.us += 20000;
	if (fk.routed && fk.deliver) {
		if (fk.refuse_after > 0 && (int)fk.blocks_seen >= fk.refuse_after) {
			fk.refused = -(int)M17L_AT_E_PREEMPTED;	// PTT: the radio task took the stream back
			fk.routed = false;
		} else {
			mic_block(raw, pcm);
			if (++fk.all_blocks % 64 == 0)
				fk.late++;	// the stream was late once in a while
			bool on = m17l_atest_block(&at, raw, pcm, spk);
			fk.blocks_seen++;
			if (on) {
				fk.spk_on_blocks++;
				if (fk.mic_route)
					fk.spk_while_mic++;
			}
		}
	}
	if (!fk.routed)
		fk.active = false;	// the radio task's poll stopped the stream and returned the codec
	m17l_atest_tick(&at);
}

static void steps(int n)
{
	for (int i = 0; i < n; i++)
		step();
}

static unsigned st(void) { return at.state; }

static m17l_atest_view_t view(void)
{
	m17l_atest_view_t v;
	m17l_atest_view(&at, &v);
	return v;
}

// Run until the state is one of the resting ones (or n steps)
static void settle(int n)
{
	for (int i = 0; i < n; i++) {
		unsigned s = st();
		if (s == M17L_AT_IDLE || s == M17L_AT_RECORDED || s == M17L_AT_ERROR)
			return;
		step();
	}
}

static bool resources_back(void) { return !fk.routed && !fk.active && fk.acquires == fk.releases; }

static void begin(bool codec)
{
	fake_reset();
	memset(&at, 0, sizeof at);
	ops_init(codec);
	CHECK(m17l_atest_enter(&at, &ops) == 0);
	CHECK(st() == M17L_AT_IDLE);
}

// ------------------------------------------------------------------------------------------ tests
static void t_disabled_and_args(void)
{
	memset(&at, 0, sizeof at);
	CHECK(st() == M17L_AT_DISABLED);
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_STATE);
	CHECK(m17l_atest_stop(&at) == -(int)M17L_AT_E_STATE);
	m17l_atest_cancel(&at);
	m17l_atest_tick(&at);
	m17l_atest_leave(&at);
	CHECK(st() == M17L_AT_DISABLED);
	CHECK(m17l_atest_enter(NULL, NULL) == -(int)M17L_AT_E_ARG);
	m17l_atest_ops_t bad;
	memset(&bad, 0, sizeof bad);
	CHECK(m17l_atest_enter(&at, &bad) == -(int)M17L_AT_E_ARG);
	int16_t spk[160];
	CHECK(!m17l_atest_block(&at, NULL, NULL, spk));
	m17l_atest_tlm_t tl;
	m17l_atest_telemetry(&at, &tl);
	CHECK(tl.version == M17L_ATEST_TLM_VERSION && tl.size == 64 && tl.level == M17L_ATEST_LEVEL);
	begin(true);
	CHECK(m17l_atest_meter(&at, (m17l_atest_source_t)7) == -(int)M17L_AT_E_ARG);
	CHECK(m17l_atest_play(&at, 0) == (M17L_ATEST_LEVEL >= 2 ? -(int)M17L_AT_E_STATE : -(int)M17L_AT_E_DISABLED));
	m17l_atest_leave(&at);
	CHECK(resources_back());
	printf("disabled and arguments: ok\n");
}

static void t_meter(void)
{
	begin(false);
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == 0);
	CHECK(st() == M17L_AT_ACQUIRING);
	CHECK(!fk.mic_route);	// the test signal needs no microphone route
	step();
	CHECK(st() == M17L_AT_METER);
	steps(49);
	m17l_atest_view_t v = view();
	CHECK(v.meter_samples == 50 * 160);
	CHECK(v.rms_db10 > -400 && v.rms_db10 < -100);	// the test signal's syllables: about -20 .. -40 dBFS a block
	CHECK(v.hold_db10 >= v.peak_db10);
	CHECK(fk.spk_on_blocks == 0);		// the meter never plays
	CHECK(m17l_atest_stop(&at) == 0);
	CHECK(m17l_atest_stop(&at) == 0);	// a repeated stop is harmless
	settle(10);
	CHECK(st() == M17L_AT_IDLE);
	CHECK(resources_back());
	// microphone, clipping
	fk.mic_mode = 2;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_MIC) == 0);
	CHECK(fk.mic_route);
	steps(10);
	v = view();
	CHECK(v.saturated && v.meter_clipped > 0);
	CHECK(v.peak_db10 >= -10);
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_MIC) == -(int)M17L_AT_E_STATE);	// repeated key: refused, no change
	m17l_atest_cancel(&at);
	settle(10);
	CHECK(st() == M17L_AT_IDLE && resources_back());
	// low level: no saturation, low reading
	fk.mic_mode = 3;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_MIC) == 0);
	steps(10);
	v = view();
	CHECK(!v.saturated && v.meter_clipped == 0 && v.peak_db10 < -600);
	m17l_atest_stop(&at);
	settle(10);
	// no microphone route on this radio: refused before anything is acquired
	fk.has_mic = false;
	ops.has_mic = false;
	unsigned acq = fk.acquires;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_MIC) == -(int)M17L_AT_E_NO_MIC);
	CHECK(fk.acquires == acq && st() == M17L_AT_IDLE);
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == 0);
	steps(3);
	m17l_atest_stop(&at);
	settle(10);
	m17l_atest_leave(&at);
	CHECK(st() == M17L_AT_DISABLED && resources_back());
	printf("meter (test signal, clipping, low level, no microphone): ok\n");
}

static void t_refusals(void)
{
	begin(true);
	fk.session = false;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_NO_SESSION);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_NO_SESSION);
	m17l_atest_cancel(&at);
	CHECK(st() == M17L_AT_IDLE);
	fk.session = true;
	fk.busy = true;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_BUSY);
	CHECK(st() == M17L_AT_ERROR);
	fk.busy = false;
	// never a block: timeout
	fk.deliver = false;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == 0);
	steps((int)(M17L_ATEST_ACQUIRE_MS / 20) + 5);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_TIMEOUT);
	CHECK(resources_back());
	fk.deliver = true;
	// refused by the radio task after acquire (a call came in before the first block)
	fk.deliver = false;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == 0);
	fk.refused = -(int)M17L_AT_E_BUSY;
	fk.routed = false;
	steps(2);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_BUSY && resources_back());
	fk.deliver = true;
	// the previous test's stream is still being stopped: a new action waits (busy, nothing changes)
	m17l_atest_cancel(&at);
	fk.active = true;
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_BUSY);
	CHECK(st() == M17L_AT_IDLE);
	fk.active = false;
	m17l_atest_leave(&at);
	printf("refusals (no session, busy, timeout, late refusal, pending release): ok\n");
}

#if M17L_ATEST_LEVEL >= 2
static uint8_t *pool_ptr(void) { return at.eng.pool; }

static int16_t play_buf[700 * 160];
static int play_len;

// Record secs of kind from src, stop, wait until RECORDED; returns the recorded ms
static uint32_t record(unsigned kind, m17l_atest_source_t src, int blocks)
{
	int rc = m17l_atest_record(&at, kind, src);
	if (rc < 0)
		return 0;
	step();
	CHECK(st() == M17L_AT_RECORDING);
	CHECK(fk.spk_on_blocks == 0 || fk.spk_while_mic == 0);
	steps(blocks - 1);
	if (st() == M17L_AT_RECORDING)
		CHECK(m17l_atest_stop(&at) == 0);
	settle(20);
	return view().rec_ms;
}

static int play(unsigned opt)
{
	int16_t raw[160], pcm[160], spk[160];
	play_len = 0;
	if (m17l_atest_play(&at, opt) < 0)
		return -1;
	for (int i = 0; i < 700 && st() != M17L_AT_RECORDED && st() != M17L_AT_ERROR; i++) {
		fk.ms += 20;
		if (fk.routed) {
			mic_block(raw, pcm);
			bool on = m17l_atest_block(&at, raw, pcm, spk);
			if (on && fk.mic_route)
				fk.spk_while_mic++;
			if (on) {
				memcpy(play_buf + play_len * 160, spk, sizeof spk);
				play_len++;
			}
		}
		if (!fk.routed)
			fk.active = false;
		m17l_atest_tick(&at);
	}
	return play_len;
}

static double peak_of(const int16_t *x, int n)
{
	int p = 0;
	for (int i = 0; i < n; i++)
		p = abs(x[i]) > p ? abs(x[i]) : p;
	return p;
}

static void t_record_modes(void)
{
	begin(true);
	struct { unsigned kind; uint32_t cap; } m[] = {
		{M17L_AT_KIND_ALAW, m17l_atest_capacity_ms(M17L_AT_KIND_ALAW)},
		{M17L_AT_KIND_PCM16, m17l_atest_capacity_ms(M17L_AT_KIND_PCM16)},
		{M17L_AT_KIND_C3200, m17l_atest_capacity_ms(M17L_AT_KIND_C3200)},
		{M17L_AT_KIND_C1600, m17l_atest_capacity_ms(M17L_AT_KIND_C1600)},
	};
	printf("  pool %u B: capacity alaw %u ms, pcm16 %u ms, 3200 %u ms, 1600 %u ms\n", (unsigned)M17L_ATEST_POOL,
	       (unsigned)m[0].cap, (unsigned)m[1].cap, (unsigned)m[2].cap, (unsigned)m[3].cap);
	for (unsigned i = 0; i < 4; i++) {
		unsigned k = m[i].kind;
		bool codec = k == M17L_AT_KIND_C3200 || k == M17L_AT_KIND_C1600;
		if (codec && M17L_ATEST_LEVEL < 3) {
			CHECK(m17l_atest_record(&at, k, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_DISABLED);
			continue;
		}
		if (m[i].cap == 0) {
			CHECK(m17l_atest_record(&at, k, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_NO_MEMORY);
			CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_NO_MEMORY);
			CHECK(fk.acquires == fk.releases && !fk.routed);	// refused before the audio path
			m17l_atest_cancel(&at);
			continue;
		}
		int want = (int)(m[i].cap / 20u) > 40 ? 40 : (int)(m[i].cap / 20u) - 2;
		uint32_t ms = record(k, M17L_AT_SRC_TEST, want);
		CHECK(st() == M17L_AT_RECORDED);
		if (!(ms >= (uint32_t)(want - 2) * 20u && ms <= (uint32_t)(want + 2) * 20u))
			printf("  kind %u: wanted %d blocks, recorded %u ms\n", k, want, (unsigned)ms);
		CHECK(ms >= (uint32_t)(want - 2) * 20u && ms <= (uint32_t)(want + 2) * 20u);	// + the stop block, + 1600 rounding
		CHECK(resources_back());
		m17l_atest_view_t v = view();
		CHECK(v.kind == k && v.has_take && v.cap_ms == m[i].cap);
		CHECK(v.pool_used > 0 && v.pool_used <= v.pool_bytes);
		int n = play(0);
		CHECK(n > 0);
		CHECK(st() == M17L_AT_RECORDED && resources_back());
		CHECK(peak_of(play_buf, n * 160) > 3000);		// the test signal came back
		CHECK(fk.spk_while_mic == 0);
		if (k == M17L_AT_KIND_ALAW) {
			CHECK(n == (int)(ms / 20u));
		} else if (k == M17L_AT_KIND_C3200) {
			CHECK(n == (int)(ms / 20u) + 2);			// frames + flush frame + decoder flush block
		} else if (k == M17L_AT_KIND_C1600) {
			CHECK(n == (int)(ms / 20u) + 3);			// (frames + flush frame) x 2 halves + flush half
		}
		// repeated playback is identical (the decoder is re-initialised each time: codec isolation)
		static int16_t first[700 * 160];
		int n1 = n;
		memcpy(first, play_buf, sizeof(int16_t) * 160 * (size_t)n1);
		CHECK(play(0) == n1 && memcmp(first, play_buf, sizeof(int16_t) * 160 * (size_t)n1) == 0);
	}
	m17l_atest_leave(&at);
	printf("record and play every mode: ok\n");
}

static void t_limits_and_flush(void)
{
	begin(true);
	// A-law fills the pool: stops by itself at the capacity, with the "full" warning
	uint32_t cap = m17l_atest_capacity_ms(M17L_AT_KIND_ALAW);
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST) == 0);
	steps((int)(cap / 20u) + 20);
	CHECK(st() == M17L_AT_RECORDED);
	m17l_atest_view_t v = view();
	CHECK(v.rec_ms == cap && (v.warn & M17L_ADIAG_W_FULL));
	CHECK(v.pool_used <= M17L_ATEST_POOL);
#if M17L_ATEST_LEVEL >= 3
	// 3200 and 1600: the 10 s limit
	unsigned kinds[2] = {M17L_AT_KIND_C3200, M17L_AT_KIND_C1600};
	for (int i = 0; i < 2; i++) {
		CHECK(m17l_atest_record(&at, kinds[i], M17L_AT_SRC_TEST) == 0);
		steps(530);
		CHECK(st() == M17L_AT_RECORDED);
		v = view();
		CHECK(v.rec_ms == 10000 && (v.warn & M17L_ADIAG_W_FULL));
		CHECK(v.cap_ms == 10000);
	}
	// 1600 flush: an odd number of blocks is completed with silence (2 + 1 steps)
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_C1600, M17L_AT_SRC_TEST) == 0);
	steps(1);
	steps(30);	// 31 blocks
	CHECK(m17l_atest_stop(&at) == 0);
	step();
	CHECK(st() == M17L_AT_PROCESSING);
	settle(10);
	CHECK(st() == M17L_AT_RECORDED && view().rec_ms % 40u == 0);
	// codec zero frame: the 1600 encoder's first frame is the all-zero placeholder (Phase 25.1 finding)
	static const uint8_t zero[8];
	uint32_t off1600 = 0;	// C1600 takes hold only 1600 frames, from the pool's start
	CHECK(memcmp(pool_ptr() + off1600, zero, 8) == 0);
	CHECK(memcmp(pool_ptr() + off1600 + 8, zero, 8) != 0);
	int n0 = play(0);
	double p0 = peak_of(play_buf, 2 * 160);
	int n1 = play(M17L_AT_OPT_SKIP_FIRST);
	double p1 = peak_of(play_buf, 2 * 160);
	CHECK(n0 == n1);
	CHECK(p1 == 0.0);
	int n2 = play(M17L_AT_OPT_NEUTRAL_FIRST);
	double p2 = peak_of(play_buf, 2 * 160);
	CHECK(n2 == n0 && p2 < 200.0 && p0 > 900.0);
	CHECK(m17l_atest_play(&at, M17L_AT_OPT_SKIP_FIRST | M17L_AT_OPT_NEUTRAL_FIRST) == -(int)M17L_AT_E_ARG);
	printf("  1600 first 40 ms peak: %.0f as recorded, %.0f start-up frame skipped, %.0f neutral frame\n", p0, p1, p2);
	// 3200 frame 0 is a real frame (not all zero)
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_C3200, M17L_AT_SRC_TEST) == 0);
	steps(30);
	m17l_atest_stop(&at);
	settle(10);
	CHECK(st() == M17L_AT_RECORDED);
	CHECK(memcmp(pool_ptr(), zero, 8) != 0);
	// the skip option changes nothing for 3200
	int a = play(0);
	static int16_t first[700 * 160];
	memcpy(first, play_buf, sizeof(int16_t) * 160 * (size_t)a);
	CHECK(play(M17L_AT_OPT_SKIP_FIRST) == a && memcmp(first, play_buf, sizeof(int16_t) * 160 * (size_t)a) == 0);
#endif
	m17l_atest_leave(&at);
	printf("recording limits, flushing, zero frame: ok\n");
}

static void t_codec_unavailable(void)
{
	begin(false);	// no codec memory lent
#if M17L_ATEST_LEVEL >= 3
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_C3200, M17L_AT_SRC_TEST) == 0);
	steps(2);
	settle(10);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_CODEC);
	CHECK(resources_back());
	m17l_atest_cancel(&at);
#endif
	// the uncoded take needs no codec
	CHECK(record(M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST, 30) > 0);
	CHECK(st() == M17L_AT_RECORDED);
	m17l_atest_leave(&at);
	printf("codec memory unavailable: ok\n");
}

static void t_cancel_everywhere(void)
{
	// Cancel, leave and shutdown from every state an action passes through; the invariant each time: nothing held
	// after the next ticks, the pool wiped after leave, and a following action works
	unsigned kinds[] = {M17L_AT_KIND_ALAW, M17L_AT_KIND_C3200, M17L_AT_KIND_C1600};
	unsigned nk = M17L_ATEST_LEVEL >= 3 ? 3u : 1u;
	for (unsigned how = 0; how < 3; how++) {
		for (unsigned ki = 0; ki < nk; ki++) {
			for (int when = 0; when < 7; when++) {
				begin(true);
				CHECK(record(kinds[ki], M17L_AT_SRC_TEST, 30) > 0);	// an earlier take
				int rc = when < 4 ? m17l_atest_record(&at, kinds[ki], M17L_AT_SRC_TEST) :
					 when < 6 ? m17l_atest_play(&at, 0) : m17l_atest_meter(&at, M17L_AT_SRC_MIC);
				CHECK(rc == 0);
				// 0: ACQUIRING, 1: RECORDING, 2: PROCESSING, 3: RECORDED; 4: ACQUIRING (play), 5: PLAYING, 6: METER
				if (when == 1 || when == 5 || when == 6)
					steps(5);
				if (when == 2) {
					steps(20);
					m17l_atest_stop(&at);
					step();
				}
				if (when == 3) {
					steps(20);
					m17l_atest_stop(&at);
					settle(10);
				}
				uint8_t *pool = pool_ptr();
				if (how == 0) {
					m17l_atest_cancel(&at);
					settle(10);
					unsigned s = st();
					CHECK(s == M17L_AT_IDLE || s == M17L_AT_RECORDED);
					CHECK(resources_back());
					if (when >= 4)
						CHECK(s == M17L_AT_RECORDED);	// cancelling a playback keeps the take
					if (when == 1)
						CHECK(s == M17L_AT_IDLE);	// a cancelled recording is discarded
					CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == 0);
					steps(3);
					m17l_atest_stop(&at);
					settle(10);
					m17l_atest_leave(&at);
				} else if (how == 1) {
					m17l_atest_leave(&at);
				} else {
					m17l_atest_shutdown(&at);
				}
				CHECK(st() == M17L_AT_DISABLED);
				steps(2);
				CHECK(resources_back());
				bool wiped = true;
				for (uint32_t i = 0; i < M17L_ATEST_POOL; i++)
					wiped = wiped && pool[i] == 0;
				CHECK(wiped);
				CHECK(fk.spk_while_mic == 0);
			}
		}
	}
	// re-entering after leave works
	begin(true);
	CHECK(record(M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST, 30) > 0);
	m17l_atest_leave(&at);
	CHECK(m17l_atest_enter(&at, &ops) == 0);
	CHECK(st() == M17L_AT_IDLE && !view().has_take);
	CHECK(m17l_atest_enter(&at, &ops) == 0);	// entering twice re-enters cleanly
	m17l_atest_leave(&at);
	printf("cancel, leave and shutdown in every state, re-entry: ok\n");
}

static void t_preempt(void)
{
	begin(true);
	// PTT during a recording: the take is discarded, the error says why
	fk.refuse_after = 10;
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_ALAW, M17L_AT_SRC_MIC) == 0);
	steps(20);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_PREEMPTED && !view().has_take);
	CHECK(resources_back());
	fk.refuse_after = 0;
	m17l_atest_cancel(&at);
	CHECK(record(M17L_AT_KIND_ALAW, M17L_AT_SRC_MIC, 30) > 0);
	// during playback: the take stays
	fk.refuse_after = 5;
	CHECK(m17l_atest_play(&at, 0) == 0);
	steps(10);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_PREEMPTED && view().has_take);
	CHECK(resources_back());
	m17l_atest_cancel(&at);
	CHECK(st() == M17L_AT_RECORDED);
	fk.refuse_after = 0;
	// the stream stops without a refusal (the session ended): the same
	CHECK(m17l_atest_meter(&at, M17L_AT_SRC_TEST) == 0);
	steps(3);
	fk.routed = false;
	steps(2);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_PREEMPTED && resources_back());
	m17l_atest_leave(&at);
	printf("preemption (PTT, session end) during recording, playback and meter: ok\n");
}

static void t_empty_and_repeated_keys(void)
{
	begin(true);
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST) == 0);
	steps(5);	// 80 ms: under 0.3 s
	CHECK(m17l_atest_stop(&at) == 0);
	settle(10);
	CHECK(st() == M17L_AT_ERROR && view().err == M17L_AT_E_EMPTY && !view().has_take && resources_back());
	m17l_atest_cancel(&at);
	CHECK(record(M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST, 30) > 0);
	CHECK(m17l_atest_play(&at, 0) == 0);
	CHECK(m17l_atest_play(&at, 0) == -(int)M17L_AT_E_STATE);		// repeated key
	CHECK(m17l_atest_record(&at, M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_STATE);
	CHECK(m17l_atest_clear(&at) == -(int)M17L_AT_E_STATE);
	CHECK(m17l_atest_play(&at, 0x80) == -(int)M17L_AT_E_STATE);
	settle(200);
	CHECK(m17l_atest_play(&at, 0x80) == -(int)M17L_AT_E_ARG);
	CHECK(m17l_atest_clear(&at) == 0);
	CHECK(st() == M17L_AT_IDLE && !view().has_take);
	bool wiped = true;
	for (uint32_t i = 0; i < M17L_ATEST_POOL; i++)
		wiped = wiped && pool_ptr()[i] == 0;
	CHECK(wiped);
	CHECK(m17l_atest_play(&at, 0) == -(int)M17L_AT_E_STATE);		// nothing to play
	CHECK(m17l_atest_record(&at, 99, M17L_AT_SRC_TEST) == -(int)M17L_AT_E_ARG);
	m17l_atest_leave(&at);
	printf("empty recording, repeated and unexpected keys, clear: ok\n");
}

static void t_cycles(int n)
{
	begin(true);
	unsigned kinds[] = {M17L_AT_KIND_ALAW, M17L_AT_KIND_C3200, M17L_AT_KIND_C1600};
	unsigned nk = M17L_ATEST_LEVEL >= 3 ? 3u : 1u;
	int ok = 0;
	for (int i = 0; i < n; i++) {
		unsigned k = kinds[(unsigned)i % nk];
		fk.mic_mode = 1 + (i % 3);
		m17l_atest_source_t src = (i & 4) ? M17L_AT_SRC_MIC : M17L_AT_SRC_TEST;
		if (record(k, src, 16 + (i % 9)) == 0)
			continue;
		if (st() != M17L_AT_RECORDED)
			continue;
		if (play((unsigned)(i % 3)) <= 0)	// none, skip, neutral
			continue;
		if (st() == M17L_AT_RECORDED && resources_back())
			ok++;
		if (i % 97 == 0)
			m17l_atest_clear(&at);
		fk.late += (uint32_t)(i % 2);
	}
	CHECK(ok == n);
	CHECK(fk.acquires == fk.releases && resources_back());
	CHECK(fk.spk_while_mic == 0);
	m17l_atest_tlm_t tl;
	m17l_atest_telemetry(&at, &tl);
	CHECK(tl.cycles >= (uint32_t)n);
	CHECK(tl.sessions == (uint32_t)(2 * n));
	CHECK(tl.underruns > 0);
	printf("%d record + play cycles: %d complete, %u acquires = %u releases, sessions %u: ok\n", n, ok, fk.acquires,
	       fk.releases, (unsigned)tl.sessions);
	m17l_atest_leave(&at);
}

static void kv_print(void *ctx, const char *k, const char *v)
{
	int *n = ctx;
	(*n)++;
	printf("    %s = %s\n", k, v);
}

static void t_telemetry(void)
{
	begin(true);
	CHECK(record(M17L_ATEST_LEVEL >= 3 ? M17L_AT_KIND_C1600 : M17L_AT_KIND_ALAW, M17L_AT_SRC_TEST, 30) > 0);
	play(0);
	m17l_atest_tlm_t tl;
	m17l_atest_telemetry(&at, &tl);
	CHECK(tl.version == 1 && tl.size == 64 && tl.pool_bytes == M17L_ATEST_POOL && tl.pool_used > 0);
	CHECK(tl.state == M17L_AT_RECORDED && tl.blocks > 0);
#if M17L_ATEST_LEVEL >= 3
	CHECK(tl.codec_max_us > 0 && tl.codec_avg_us > 0);
#endif
	printf("  telemetry (synthetic example):\n");
	int n = 0;
	m17l_atest_kv(&at, kv_print, &n);
	CHECK(n == 22);
	m17l_atest_leave(&at);
	printf("telemetry: ok\n");
}
#endif


// ------------------------------------------------------------------------------------------ fuzz (random operations)
// Random key presses, sources, kinds, play options, preemptions, lost sessions and stalled streams, in any order. After
// every step: the state is valid, the speaker never sounds while the microphone route is on, the pool use stays
// within the pool, the integrator's resources are given back in every resting state, and leave wipes everything.
static uint32_t frng = 1;
static uint32_t fr(uint32_t n)
{
	frng = frng * 1103515245u + 12345u;
	return (frng >> 8) % n;
}

static unsigned long fz_seen[M17L_AT_STATE_COUNT], fz_err[M17L_AT_E_COUNT];
static void fuzz_invariants(void)
{
	m17l_atest_view_t v = view();
	if (v.state < M17L_AT_STATE_COUNT)
		fz_seen[v.state]++;
	if (v.err < M17L_AT_E_COUNT)
		fz_err[v.err]++;
	CHECK(v.state < M17L_AT_STATE_COUNT);
	CHECK(v.err < M17L_AT_E_COUNT);
	CHECK(v.pool_used <= v.pool_bytes);
	CHECK(fk.spk_while_mic == 0);
	CHECK(v.rec_ms <= v.cap_ms || v.cap_ms == 0);
	if (v.state == M17L_AT_IDLE || v.state == M17L_AT_RECORDED || v.state == M17L_AT_ERROR) {
		// a resting state never keeps the routing (the stream or codec may still be on the way back)
		CHECK(!fk.routed || !fk.granted);
	}
	if (v.state == M17L_AT_PLAYING)
		CHECK(!fk.mic_route);
}

static void t_fuzz(unsigned seed, int rounds)
{
	frng = seed ? seed : 1;
	int ops_done = 0;
	for (int r = 0; r < rounds; r++) {
		begin(fr(5) != 0);
		fk.has_mic = fr(4) != 0;
		ops.has_mic = fk.has_mic;
		for (int k = 0; k < 60; k++) {
			unsigned kinds[] = {M17L_AT_KIND_ALAW, M17L_AT_KIND_C3200, M17L_AT_KIND_C1600, M17L_AT_KIND_PCM16,
					    0, 7, M17L_AT_KIND_NONE};
			m17l_atest_source_t src = fr(2) ? M17L_AT_SRC_TEST : M17L_AT_SRC_MIC;
			switch (fr(12)) {
			case 0: m17l_atest_meter(&at, src); break;
			case 1: case 2: m17l_atest_record(&at, kinds[fr(7)], src); break;
			case 3: case 4: m17l_atest_play(&at, fr(4)); break;
			case 5: m17l_atest_stop(&at); break;
			case 6: m17l_atest_cancel(&at); break;
			case 7: m17l_atest_clear(&at); break;
			case 8: fk.refuse_after = (int)fr(40) + 1; break;		// PTT after a while
			case 9: fk.session = fr(3) != 0; fk.busy = fr(5) == 0; break;	// mode change, a call
			case 10: fk.deliver = fr(6) != 0; break;			// the stream stalls (timeout)
			default: fk.mic_mode = (int)fr(4); break;
			}
			ops_done++;
			int n = (int)fr(80);
			for (int i = 0; i < n; i++) {
				step();
				fuzz_invariants();
				if (!fk.routed && fk.refuse_after && fk.refused)
					fk.refuse_after = 0;
			}
		}
		fk.deliver = true;
		m17l_atest_cancel(&at);
		settle(200);
		steps(3);
		CHECK(resources_back());
		m17l_atest_leave(&at);
		steps(2);
		m17l_atest_view_t v = view();
		CHECK(v.state == M17L_AT_DISABLED && !v.has_take && v.pool_used == 0);
		CHECK(resources_back());
	}
	printf("fuzz: seed %u, %d rounds, %d operations\n  steps per state:", seed, rounds, ops_done);
	for (unsigned i = 0; i < M17L_AT_STATE_COUNT; i++)
		printf(" %s=%lu", m17l_atest_state_name(i), fz_seen[i]);
	printf("\n  steps per error:");
	for (unsigned i = 0; i < M17L_AT_E_COUNT; i++)
		printf(" %s=%lu", m17l_atest_err_name(i), fz_err[i]);
	printf("\n");
}

int main(int argc, char **argv)
{
	int cycles = argc > 1 ? atoi(argv[1]) : 1000;
	(void)cycles;
	if (argc > 2 && !strcmp(argv[1], "fuzz")) {
		t_fuzz((unsigned)atoi(argv[2]), argc > 3 ? atoi(argv[3]) : 200);
		printf("%d checks, %d failed\n", checks, fails);
		return fails ? 1 : 0;
	}
	printf("Audio Test host tests, level %d, pool %u B (HOST, SYNTHETIC)\n", M17L_ATEST_LEVEL, (unsigned)M17L_ATEST_POOL);
	t_disabled_and_args();
	t_meter();
	t_refusals();
#if M17L_ATEST_LEVEL >= 2
	t_record_modes();
	t_limits_and_flush();
	t_codec_unavailable();
	t_cancel_everywhere();
	t_preempt();
	t_empty_and_repeated_keys();
	t_telemetry();
	t_cycles(cycles);
#endif
	printf("%d checks, %d failed\n", checks, fails);
	return fails ? 1 : 0;
}
