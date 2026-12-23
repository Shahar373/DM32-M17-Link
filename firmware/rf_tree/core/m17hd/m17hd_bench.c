// SPDX-License-Identifier: MIT
// DM32-M17-Link research: HD timing on the radio (m17hd_bench.h)
#include "config.h"
#if CONFIG_M17LINK_HD_RX && CONFIG_M17LINK_HD_BENCH	// the whole file
#include "m17hd_bench.h"

#include <string.h>

#ifdef M17HD_HOST_PIPE
static uint32_t bench_stack_free(void) { return 0; }
static void bench_yield(void) { }
#else
#include "FreeRTOS.h"
#include "task.h"
static uint32_t bench_stack_free(void) { return (uint32_t)uxTaskGetStackHighWaterMark(NULL) * sizeof(StackType_t); }
static void bench_yield(void) { vTaskDelay(1); }	// outside every timed region: the UI and idle tasks run
#endif
#include "hal_time.h"

m17hd_bench_t m17hd_bench;

// "voice frame, codec 1, position 3" of research/m17link-hd-voice-data/vectors/hd_v1.json: four dibits a byte
static const uint8_t golden[M17HD_FRAME_SYMS / 4] = {
	0xF7, 0xF5, 0xDA, 0xBF, 0x0D, 0xA2, 0xB9, 0x97, 0x6B, 0x5D, 0x85, 0x79, 0x21, 0x1A, 0xA2, 0x71,
	0xE4, 0x56, 0xC4, 0x8C, 0x1A, 0x9A, 0x39, 0x36, 0xEC, 0x79, 0x90, 0x49, 0x8B, 0x59, 0x83, 0x6A,
	0x10, 0x1E, 0x24, 0x8F, 0xEA, 0x82, 0x28, 0xC3, 0xC1, 0xE8, 0x0B, 0xBF, 0x6B, 0x28, 0xE7, 0xEF,
};

static uint32_t crc32(uint32_t crc, const uint8_t *p, unsigned n)
{
	while (n--) {
		crc ^= *p++;
		for (unsigned b = 0; b < 8; b++)
			crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
	}
	return crc;
}

// Pulses at a gliding pitch through a two-pole resonance, with noise in every fourth fifth of a second: voiced and
// unvoiced frames, the pitch search and many harmonics
typedef struct {
	int32_t y1, y2, to_pulse;
	uint32_t n, rnd;
} wave_t;

static void wave(wave_t *w, int16_t pcm[AUDIO_BLOCK_SAMPLES])
{
	for (unsigned i = 0; i < AUDIO_BLOCK_SAMPLES; i++, w->n++) {
		int32_t x = 0;

		w->rnd = w->rnd * 1664525u + 1013904223u;
		if ((w->n / 1600u) % 4u == 3u) {
			x = (int32_t)(w->rnd >> 16) % 1200 - 600;
		} else if (--w->to_pulse <= 0) {
			w->to_pulse = 45 + (int32_t)((w->n / 200u) % 70u);
			x = 6000;
		}
		int32_t y = x + (w->y1 * 26000 - w->y2 * 14500) / 16384;

		w->y2 = w->y1;
		w->y1 = y;
		pcm[i] = (int16_t)(y > 20000 ? 20000 : y < -20000 ? -20000 : y);
	}
}

static void take(uint32_t start, uint32_t *max, uint64_t *sum)
{
	uint32_t c = hal_cycles() - start;

	*sum += c;
	if (c > *max)
		*max = c;
}

void m17hd_bench_run(m17hd_bench_mem_t *m, m17hd_work_t *work)
{
	m17hd_bench_t r = { 0 };
	wave_t w = { .rnd = 1 };
	imbe_mem_t d;
	uint64_t sum = 0;
	uint32_t us0 = hal_micros(), c0 = hal_cycles();

	m17hd_imbe_map(&d, &m->c);
	const imbe_enc_mem_t e = { .s = &m->c.st.q, .est = &m->est, .p = &m->c.pr, .buf = m->c.buf };

	imbe_enc_init(&e);
	for (unsigned i = 0; i < M17HD_BENCH_FRAMES; i++) {
		wave(&w, m->pcm);
		uint32_t t = hal_cycles();

		imbe_enc_frame(&e, m->pcm, m->bits[i]);
		take(t, &r.enc_max, &sum);
		bench_yield();
	}
	r.enc_mean = (uint32_t)(sum / M17HD_BENCH_FRAMES);
	r.bits_crc = ~crc32(0xFFFFFFFFu, m->bits[0], sizeof m->bits);

	sum = 0;
	r.pcm_crc = 0xFFFFFFFFu;
	imbe_dec_init(&d);
	for (unsigned i = 0; i < M17HD_BENCH_FRAMES; i++) {
		uint32_t t = hal_cycles();

		imbe_dec_frame(&d, m->bits[i], IMBE_ERRS(0, 0, 0), m->pcm);
		take(t, &r.dec_max, &sum);
		for (unsigned k = 0; k < AUDIO_BLOCK_SAMPLES; k++) {
			uint8_t b[2] = { (uint8_t)m->pcm[k], (uint8_t)((uint16_t)m->pcm[k] >> 8) };

			r.pcm_crc = crc32(r.pcm_crc, b, 2);
		}
		bench_yield();
	}
	r.pcm_crc = ~r.pcm_crc;
	r.dec_mean = (uint32_t)(sum / M17HD_BENCH_FRAMES);

	if (work != NULL) {
		static const int8_t level[4] = { 32, 96, -32, -96 };
		int8_t *soft = (int8_t *)m->pcm, *L = (int8_t *)m->c.buf;	// both free now
		uint8_t out[2][M17HD_IMBE_BYTES];
		uint16_t sig = 0;
		int errs = 0;

		_Static_assert(sizeof m->pcm >= M17HD_FRAME_SYMS && sizeof m->c.buf >= M17HD_PAY_BITS, "bench scratch");
		for (unsigned i = 0; i < M17HD_FRAME_SYMS; i++)
			soft[i] = level[(golden[i / 4] >> (6u - 2u * (i & 3u))) & 3u];
		sum = 0;
		for (unsigned i = 0; i < M17HD_BENCH_FRAMES; i++) {
			int16_t lvl = 0, off = 0;
			uint32_t t = hal_cycles();
			bool ok = m17hd_llr(soft, M17HD_SYNC_VOICE, &lvl, &off, L);

			errs += ok ? m17hd_voice_decode(work, L, &sig, out) : 1000;
			take(t, &r.vit_max, &sum);
			bench_yield();
		}
		r.vit_mean = (uint32_t)(sum / M17HD_BENCH_FRAMES);
		r.vit_ok = errs == 0 && sig >> 12 == 3;
	}
	uint32_t us = hal_micros() - us0;

	r.cycles_per_ms = us >= 1000u ? (uint32_t)((uint64_t)(hal_cycles() - c0) * 1000u / us) : 0;
	r.stack_free = bench_stack_free();
	r.done = true;
	m17hd_bench = r;
}
#endif
