// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: raw discriminator samples from the modem's interrupt to the host, nothing done to them.
// One producer (the modem's system interrupt, a half of 256 samples every 32 ms), one consumer (the host link task).
// No RTOS and no register here: the host tests run this file as it is. Memory is the caller's.
//
// Every half period has a number, seq, whether its samples were kept or not: a half that found no room, or whose
// interrupt came too late, uses its number up. So the host counts what is missing by subtraction, and nothing is ever
// put in the place of a lost sample.
#ifndef LRDCAP_H
#define LRDCAP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define LRD_SAMPLES	256u		// a half of the modem's receive copy
#define LRD_HALF_US	32000u		// its length at 8 kHz

// Flags of a block: what happened between the block before it and this one
#define LRD_F_OVERRUN	0x01u		// halves before it found the ring full: seq says how many
#define LRD_F_LATE	0x02u		// halves before it were overwritten before the interrupt ran: seq says how many
#define LRD_F_RESTART	0x04u		// the receive copy was set up again: how much is missing is not known
#define LRD_F_PARITY	0x08u		// the half the chip names is not the one seq expects: something is missing, not known how much
#define LRD_F_NO_HALF	0x10u		// an interrupt named neither half
#define LRD_F_RETUNE	0x20u		// the receiver was tuned or set up again: the samples do not belong together
#define LRD_F_UNKNOWN	(LRD_F_RESTART | LRD_F_PARITY | LRD_F_NO_HALF | LRD_F_RETUNE)

typedef struct {
	uint32_t seq;
	uint32_t t_us;			// when the interrupt took it, after its last sample
	uint16_t flags;
	uint16_t rsv;
	int16_t s[LRD_SAMPLES];
} lrd_block_t;

typedef struct {
	uint32_t next_seq;		// the number the next half gets
	uint32_t stored;		// blocks put in the ring
	uint32_t lost;			// halves lost with their number known (overrun and late)
	uint32_t overruns;		// times the ring was found full (a run of lost halves is one)
	uint32_t late;			// times an interrupt came after the next half was full
	uint32_t restarts;		// copy set-ups after the first
	uint32_t parity;
	uint32_t no_half;
} lrd_stats_t;

typedef struct {
	lrd_block_t *b;
	uint32_t n;			// blocks the memory holds
	volatile uint32_t wr, rd;	// slot to write, slot to read: 0 .. n - 1
	volatile uint32_t in, out;	// blocks written and freed, free running: only their difference is used
	volatile bool on;
	bool first;			// nothing taken since the start: the clock starts at the next half
	bool full;			// in a run of lost halves
	uint16_t pend;			// flags for the next block kept
	uint32_t limit;			// halves to take, 0 none
	uint32_t taken;			// halves since the start, lost ones too
	uint32_t t_ref;			// the last half's end as the clock has it, without the interrupt's delay
	uint8_t parity;
	volatile uint32_t retunes;	// written by the radio task
	uint32_t retunes_seen;		// ... and what of it a block has said
	lrd_stats_t st;
} lrdcap_t;

// The memory divided into blocks; false for less than two
bool lrdcap_init(lrdcap_t *c, void *mem, size_t bytes);
// Empty and running. limit: stop by itself after that many halves (0: until lrdcap_stop). seq0: the first number
void lrdcap_start(lrdcap_t *c, uint32_t limit, uint32_t seq0);
void lrdcap_stop(lrdcap_t *c);

// Interrupt: where the next half goes (LRD_SAMPLES), or NULL: no room, or not running
int16_t *lrdcap_slot(lrdcap_t *c);
// Interrupt: the half is in the slot. half: which of the chip's two it was. restart: the copy was set up again before it
void lrdcap_commit(lrdcap_t *c, uint32_t t_us, uint8_t half, bool restart);
// Interrupt: a half came and there was no slot for it
void lrdcap_drop(lrdcap_t *c, uint32_t t_us, uint8_t half, bool restart);
// Interrupt: the chip named neither half
void lrdcap_no_half(lrdcap_t *c);

// The radio task: the receiver is being tuned, or just was
void lrdcap_retuned(lrdcap_t *c);

// Task: blocks waiting; the i-th of them (NULL past the end). The samples stay until they are freed
uint32_t lrdcap_waiting(const lrdcap_t *c);
const lrd_block_t *lrdcap_peek(const lrdcap_t *c, uint32_t i);
// Task: every waiting block numbered before seq is freed
void lrdcap_free_before(lrdcap_t *c, uint32_t seq);

#endif
