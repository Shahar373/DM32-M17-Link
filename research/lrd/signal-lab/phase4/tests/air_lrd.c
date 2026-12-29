// SPDX-License-Identifier: MIT
// RadioFoundry's own test of the modem's sample path (tests/host/hrc7000AirTest.c, unchanged, with its fuzz), run on hrc7000_air.c with phase 4's patch and the switch on.
// lrd_port_samples() stands in here for the receiver: it must be given what the ordinary modem was given just before, block for block.
#define main upstream_main
#include "hrc7000AirTest.c"
#undef main

static unsigned blocks, gaps, wrong, both;
static int before = -1, resets_before;

void lrd_port_samples(const int16_t *x, unsigned n, bool gap, uint32_t t_us)
{
	const int from = ngot - (int)n;
	blocks++;
	if (ngot >= GOT_MAX) {				// upstream's record is full
		return;
	}
	if (from < before) {				// a new part of the test began
		resets_before = 0;
	}
	const bool same = n == HALF && from >= 0 && memcmp(&got[from], x, n * sizeof *x) == 0 && t_us == sample_t[(uint16_t)x[0] & 0x7FFFu];
	const bool reset = nresets > resets_before && reset_at[nresets - 1] == from;
	wrong += !same || (gap && !reset);		// what the provider calls a gap restarts the ordinary modem. (That one restarts also when its own session begins)
	gaps += gap;
	both += gap && reset;
	before = ngot;
	resets_before = nresets;
}

int main(void)
{
	const int bad = upstream_main();
	printf("lrd: %u blocks, %u gaps, %u wrong\n", blocks, gaps, wrong);
	return bad || wrong || blocks < 100 || !gaps || gaps != both;
}
