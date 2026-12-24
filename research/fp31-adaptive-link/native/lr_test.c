// SPDX-License-Identifier: MIT
// HOST ONLY: self-test and fuzz of lr.c under ASan and UBSan
#include "lr.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(void)
{
	static const int8_t LEVEL[4] = { 32, 96, -32, -96 };
	static lr_work_t w;
	unsigned accepted = 0;
	srand(1);
	for (int n = 0; n < 10000; n++) {
		uint8_t v[LR_VOICE_BYTES], o[LR_VOICE_BYTES], d[LR_SYMS];
		int8_t y[LR_SYMS];
		uint16_t sig = (uint16_t)rand(), g, off;
		for (unsigned i = 0; i < LR_VOICE_BYTES; i++)
			v[i] = (uint8_t)rand();
		lr_encode(sig, v, d);
		for (unsigned i = 0; i < LR_SYMS; i++)
			y[i] = LEVEL[d[i]];
		int e = lr_decode(&w, y, &g, o, &off);
		if (e || off || g != sig || memcmp(v, o, sizeof v))
			return puts("round trip failed"), 1;
		for (int k = 0; k < 6; k++)			// six inverted symbols in a row anywhere
			y[(unsigned)(n + k) % LR_SYMS] = (int8_t)-y[(unsigned)(n + k) % LR_SYMS];
		if (lr_decode(&w, y, &g, o, &off) < 0 || g != sig || memcmp(v, o, sizeof v))
			return puts("six wrong symbols not corrected"), 1;
		for (unsigned i = 0; i < LR_SYMS; i++)
			y[i] = (int8_t)(rand() >> 7);
		accepted += lr_decode(&w, y, &g, o, &off) >= 0;
	}
	lk_t k;
	lk_init(&k);
	for (uint32_t i = 0; i < 200000; i++) {
		uint32_t t = i * 7919u, f = (uint32_t)rand() % 300u;		// the clock wraps on the way
		(void)lk_take(&k, (uint16_t)rand(), t);
		if (lk_choose(&k, t) > LK_HD || k.want > LK_HD || lk_say(&k, t) > 0xFFFu)
			return puts("controller out of range"), 1;
		lk_heard(&k, f, f ? (uint32_t)rand() % (f * 256u) : 0, rand() % 5 == 0, t);
	}
	printf("ok, random frames past the CRC-6 alone: %u of 10000\n", accepted);
	return 0;
}
