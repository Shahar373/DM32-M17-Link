// SPDX-License-Identifier: MIT
// Driver for tools/fp3/cost_proxy.py: the laboratory's receive chain or its self-test, with a marker call after every step
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "m17hd_self.h"
#include "m17hd_frame.h"
#include "mbe/imbe.h"
int hd_pipe_open(int hd, unsigned k);
void hd_pipe_close(void);
unsigned hd_pipe_run(const int16_t *x, unsigned n, int16_t *pcm);
void hd_pipe_data(int on, uint64_t me);
__attribute__((noinline)) void step_mark(void) { __asm__ volatile("nop"); }
int main(int argc, char **argv)
{
	static int16_t x[160 * 400], out[160];
	static m17hd_self_mem_t m;
	int mode = atoi(argv[1]);	// 0 standard M17 only, 1 with HD voice, 2 with HD voice and data, 3 the self-test
	if (mode == 3) {
		m17hd_self_start(&m);
		step_mark();
		do step_mark(); while (m17hd_self_step());
		return !(m17hd_self()->pass == 0xF);
	}
	if (mode >= 4) {		// what is sent. 4: the encoder, a step per 20 ms; 5: a voice frame's channel code; 6: a data frame's
		const imbe_enc_mem_t e = { .s = &m.u.codec.c.st.q, .est = &m.u.codec.est, .p = &m.u.codec.c.pr, .buf = m.u.codec.c.buf };
		static uint8_t bits[400][M17HD_IMBE_BYTES], coded[M17HD_PAY_BITS / 8], info[64];
		FILE *g = fopen(argv[2], "rb");
		unsigned k = g ? (unsigned)fread(x, 2, sizeof x / 2, g) / 160 : 0;
		imbe_enc_init(&e);
		step_mark();
		for (unsigned i = 0; i < k; i++) {
			imbe_enc_frame(&e, x + 160 * i, bits[i]);
			if (mode == 4)
				step_mark();
		}
		if (mode == 5) {
			step_mark();
			for (unsigned i = 0; i + 1 < k; i += 2) {
				const uint8_t *pair[2] = { bits[i], bits[i + 1] };
				m17hd_code_voice(pair, m17hd_voice_sig(info, i / 2, false), coded);
				step_mark();
			}
		} else if (mode == 6) {
			step_mark();
			for (unsigned i = 0; i < 64; i++) {
				memcpy(info, bits[i], sizeof bits[i]);
				hdm_encode(info, 288, coded);		// rate 3, the longest: 34 bytes and their CRC
				step_mark();
			}
		}
		return k == 0;
	}
	FILE *f = argc > 2 ? fopen(argv[2], "rb") : NULL;
	unsigned n = f ? (unsigned)fread(x, 2, sizeof x / 2, f) / 160 : 0;
	if (mode == 2)
		hd_pipe_data(1, 5);
	hd_pipe_open(mode != 0, 0);
	step_mark();
	for (unsigned i = 0; i < n; i++) {
		hd_pipe_run(x + 160 * i, 160, out);
		step_mark();
	}
	hd_pipe_close();
	return n == 0;
}
