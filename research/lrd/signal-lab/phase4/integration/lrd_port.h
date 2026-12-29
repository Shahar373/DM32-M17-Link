// SPDX-License-Identifier: MIT
// LRD beside the ordinary modem, RECEIVE ONLY: the whole interface. RESEARCH CODE, never flashed. Explained in ../docs/RECEIVE_ONLY.md
//
//   modem's task   lrd_port_samples()   after the ordinary modem had the same block. The samples are only read
//   radio task     lrd_port_on(), lrd_port_peers(), lrd_port_take()
//
// Nothing here can send: no function takes or gives anything that goes on the air, and the sender of phase 3 is not compiled in.
#ifndef LRD_PORT_H
#define LRD_PORT_H
#include <stdbool.h>
#include <stdint.h>

typedef struct {
	uint32_t pair;                  // which of the pairs given to lrd_port_peers() it belongs to
	uint16_t nbits;                 // information bits, first byte's top bit first
	uint8_t msg;                    // its number, 0..255
	bool sure;                      // the number was read with certainty. false: only its lowest 5 bits are known
	uint8_t bits[53];
} lrd_port_msg_t;

// n samples of 8 kHz (256), the first taken at t_us. gap: the provider says that samples are missing before them
void lrd_port_samples(const int16_t *x, unsigned n, bool gap, uint32_t t_us);

void lrd_port_on(bool on);              // off after every start. Takes effect with the next block of samples; nothing to wait for
void lrd_port_peers(const uint32_t *pair, unsigned n);          // at most 8; 0 is no pair
bool lrd_port_take(lrd_port_msg_t *out);        // a new message, once. At least once a second: the next burst's end is 5 s away at the soonest

typedef struct {                        // one writer, the modem's task. Free running
	uint32_t blocks;                // given to the receiver
	uint32_t rested;                // not given to it: it rested while HD DATA came in (LRD_REST)
	uint32_t gaps, blind;           // interruptions bridged; those that the provider had not reported
	uint16_t opened, done, dropped, missed;         // bursts begun, read to the end, given up; read but not taken in time
#if LRD_TIMES
	struct { uint32_t n, sum_us, max_us; } t[5];    // by the receiver's state before the block: off, search, data, decoding, (answer: never)
	uint32_t both_max_us;           // ordinary modem and LRD together, the longest block
	uint32_t both_us;               // sum over all blocks: over blocks x 32 ms it is the load
	uint16_t hist[32];              // blocks by the time of both together, a millisecond a place, the last one: 31 and more. They stop at 65535
#endif
} lrd_port_stats_t;
const lrd_port_stats_t *lrd_port_stats(void);
#if LRD_TIMES
void lrd_port_modem_us(uint32_t us);    // modem's task, before lrd_port_samples(): how long the ordinary modem took for this block
#endif
#endif
