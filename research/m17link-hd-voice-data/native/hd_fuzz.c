// SPDX-License-Identifier: MIT
// HOST ONLY: random and damaged frames into the HD receiver, built with ASan and UBSan (native/build.sh)
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hd_tx.h"

static uint32_t x = 1;
static uint32_t rnd(void)
{
	x ^= x << 13;
	x ^= x >> 17;
	return x ^= x << 5;
}

static unsigned opened, ended, orphan;
static void start(const m17hd_id_t *id, bool late, void *ctx) { (void)id; (void)late; (void)ctx; opened++; }
static void voice(const uint8_t (*imbe)[M17HD_IMBE_BYTES], void *ctx) { (void)imbe; (void)ctx; orphan += opened != ended + 1; }
static void end(m17hd_end_t why, void *ctx) { (void)why; (void)ctx; ended++; }
static const m17hd_hooks_t hooks = { start, voice, end };

int main(int argc, char **argv)
{
	static const uint16_t sync[5] = { M17HD_SYNC_HEADER, M17HD_SYNC_VOICE, M17HD_SYNC_EOT, 0, 0x1234 };
	static const int8_t lv[4] = { 32, 96, -32, -96 };
	static uint8_t syms[192 * 64];
	unsigned rounds = argc > 1 ? (unsigned)atoi(argv[1]) : 20000, random_calls = 0;
	m17hd_rx_t *rx = malloc(sizeof *rx);
	uint8_t imbe[40][11], dst[6] = { 1 }, src[6] = { 2 };

	m17hd_rx_init(rx, &hooks, NULL);
	// Noise only, every sync claimed at random: no identity may ever come out of it
	for (unsigned i = 0; i < rounds; i++) {
		int8_t s[192];

		for (unsigned k = 0; k < 192; k++)
			s[k] = (int8_t)rnd();
		(void)m17hd_rx_unit(rx, sync[rnd() % 5], s, i * 40000u);
		if (rnd() % 50 == 0)
			m17hd_rx_lost(rx);
	}
	random_calls = opened;
	// Real calls, cut, reordered and damaged
	for (unsigned c = 0; c < rounds / 100; c++) {
		for (unsigned i = 0; i < sizeof imbe; i++)
			((uint8_t *)imbe)[i] = (uint8_t)rnd();
		unsigned n = hd_tx_burst(dst, src, 7, (const uint8_t (*)[11])imbe, 20, syms, sizeof syms), amp = rnd() % 128 + 1;

		for (unsigned at = 192; at + 192 <= n; at += 192 * (1 + (rnd() % 20 == 0))) {
			int8_t s[192];
			unsigned w = 0;

			for (unsigned k = 0; k < 192; k++) {
				int v = lv[syms[at + k]] + (int)(rnd() % amp) - (int)amp / 2;

				s[k] = (int8_t)(v > 127 ? 127 : v < -128 ? -128 : v);
			}
			for (unsigned k = 0; k < 8; k++)
				w = w << 2 | syms[at + k];
			if (rnd() % 30 == 0)
				w = 0;
			(void)m17hd_rx_unit(rx, (uint16_t)w, s, at);
		}
		if (rnd() % 2)
			m17hd_rx_lost(rx);
	}
	m17hd_rx_reset(rx);
	printf("random_calls=%u calls=%u ends=%u orphan_voice=%u\n", random_calls, opened, ended, orphan);
	free(rx);
	return random_calls != 0 || orphan != 0 || opened != ended || opened == 0;
}
