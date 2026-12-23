// SPDX-License-Identifier: MIT
// Driver for tools/fp3/cost_proxy.py: the laboratory's receive chain or its self-test, with a marker call after every step
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "m17hd_self.h"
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
