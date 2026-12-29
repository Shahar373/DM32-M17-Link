// SPDX-License-Identifier: MIT
// COUNTING ONLY: FP3.1's soft modem with the P25 profile on noise. RadioFoundry timed exactly that on a radio of this platform (docs/spec/air-interface.md 6.1: 8.5 % of the processor), the only
// time of a radio near this work. It shows where between the two cycle rules the truth lies.
#include <string.h>
#include "air/air_framer.h"
#include "air/air_softmodem.h"
#include "p25/p25.h"
static struct { air_softmodem_t sm; air_framer_t fr; p25_rx_t rx; uint8_t hard[2048]; int8_t soft[4096]; uint32_t now; } s;
uint32_t hal_micros(void) { return s.now; }
uint32_t hal_cycles(void) { return s.now; }
uint32_t hal_millis(void) { return s.now / 1000u; }
static void chunk(const air_chunk_t *c, void *ctx) { air_framer_rx(ctx, c); }
void door_open(void)
{
	memset(&s, 0, sizeof s);
	air_framer_init(&s.fr, &p25_air_mode, &s.rx, s.hard, s.soft, 1000);
	air_softmodem_rx_open(&s.sm, &p25_air_mode.profile, 8000, 0, 0, chunk, &s.fr);
}
void door_modem(const int16_t *x) { air_softmodem_rx(&s.sm, x, 256, s.now); s.now += 32000; }
void lrd_block(void) { }
void lrd_open(void) { }
