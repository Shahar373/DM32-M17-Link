// SPDX-License-Identifier: MIT
// DM32-M17-Link: the synthetic test signal and its checksum, for the two users that must agree on them (m17hd_bench.c,
// m17hd_self.c). Included by a .c file only: the functions are that file's own
#ifndef M17HD_SYNTH_H
#define M17HD_SYNTH_H
#include <stdint.h>
#include "hal_audio.h"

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
#endif
