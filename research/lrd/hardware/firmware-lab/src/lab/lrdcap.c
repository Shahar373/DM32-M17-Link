// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the capture ring (lrdcap.h)
#include "config.h"
#if CONFIG_M17LINK_LRD_LAB
#include "lab/lrdcap.h"

#include <string.h>

// The producer's half runs in the modem's interrupt, from RAM like the rest of that path
#if defined(__csky__)
#define LRD_ISR		__attribute__((section(".ramfunc"), noinline))
#else
#define LRD_ISR
#endif

bool lrdcap_init(lrdcap_t *c, void *mem, size_t bytes)
{
	memset(c, 0, sizeof(*c));
	c->b = mem;
	c->n = (uint32_t)(bytes / sizeof(lrd_block_t));
	return c->n >= 2u;
}

void lrdcap_start(lrdcap_t *c, uint32_t limit, uint32_t seq0)
{
	c->on = false;
	__atomic_thread_fence(__ATOMIC_SEQ_CST);
	c->wr = c->rd = 0;
	c->in = c->out = 0;
	c->first = true;
	c->full = false;
	c->pend = 0;
	c->limit = limit;
	c->taken = 0;
	memset(&c->st, 0, sizeof(c->st));
	c->st.next_seq = seq0;
	c->retunes_seen = c->retunes;
	__atomic_thread_fence(__ATOMIC_SEQ_CST);
	c->on = c->n >= 2u;
}

void lrdcap_stop(lrdcap_t *c)
{
	c->on = false;
}

LRD_ISR int16_t *lrdcap_slot(lrdcap_t *c)
{
	if (!c->on || c->in - c->out >= c->n) {
		return NULL;
	}
	return c->b[c->wr].s;
}

// This half's place on the clock: numbers used up by halves whose interrupt never ran. The time says about how many, the
// chip's half (they take turns) whether the count is odd or even, so a count is right as long as the clock is wrong by
// less than a half's length. An interrupt's delay only ever makes a time late, so the earliest one seen is the clock; it
// may creep 1 us a half (31 ppm) after a wrong one
static LRD_ISR void place(lrdcap_t *c, uint32_t t, uint8_t half, bool restart)
{
	if (c->first || restart) {
		if (!c->first) {
			c->pend |= LRD_F_RESTART;
			c->st.restarts++;
		}
		c->first = false;
		c->t_ref = t;
		c->parity = half;
		return;
	}
	uint32_t due = c->t_ref + LRD_HALF_US, miss = (uint32_t)(half ^ c->parity ^ 1u) & 1u;
	int32_t late = (int32_t)(t - due) - (int32_t)(miss * LRD_HALF_US);
	while (late >= (int32_t)(LRD_HALF_US + LRD_HALF_US / 2u)) {
		late -= (int32_t)(2u * LRD_HALF_US);
		miss += 2u;
	}
	if (late < -(int32_t)(LRD_HALF_US / 2u)) {
		// The other half is due, and no time has passed for a lost one: not understood, so not counted
		c->st.parity++;
		c->pend |= LRD_F_PARITY;
		miss = 0;
		late = (int32_t)(t - due);
	}
	due += miss * LRD_HALF_US;
	c->t_ref = late <= 0 ? t : due + 1u;
	c->parity = half;
	if (miss != 0) {
		c->st.next_seq += miss;
		c->st.lost += miss;
		c->st.late++;
		c->taken += miss;
		c->pend |= LRD_F_LATE;
	}
}

static LRD_ISR void retune(lrdcap_t *c)
{
	uint32_t n = c->retunes;
	if (n != c->retunes_seen) {
		c->retunes_seen = n;
		c->pend |= LRD_F_RETUNE;
	}
}

static LRD_ISR void took(lrdcap_t *c)
{
	c->st.next_seq++;
	c->taken++;
	if (c->limit != 0 && c->taken >= c->limit) {
		c->on = false;
	}
}

LRD_ISR void lrdcap_commit(lrdcap_t *c, uint32_t t_us, uint8_t half, bool restart)
{
	if (!c->on) {
		return;
	}
	place(c, t_us, half, restart);
	retune(c);
	lrd_block_t *b = &c->b[c->wr];
	b->seq = c->st.next_seq;
	b->t_us = t_us;
	b->flags = c->pend;
	b->rsv = 0;
	c->pend = 0;
	c->full = false;
	c->wr = c->wr + 1u < c->n ? c->wr + 1u : 0u;
	c->st.stored++;
	__atomic_thread_fence(__ATOMIC_RELEASE);
	c->in = c->in + 1u;
	took(c);
}

LRD_ISR void lrdcap_drop(lrdcap_t *c, uint32_t t_us, uint8_t half, bool restart)
{
	if (!c->on) {
		return;
	}
	place(c, t_us, half, restart);
	retune(c);
	c->st.lost++;
	if (!c->full) {
		c->st.overruns++;
		c->full = true;
	}
	c->pend |= LRD_F_OVERRUN;
	took(c);
}

LRD_ISR void lrdcap_no_half(lrdcap_t *c)
{
	if (c->on) {
		c->st.no_half++;
		c->pend |= LRD_F_NO_HALF;
	}
}

void lrdcap_retuned(lrdcap_t *c)
{
	c->retunes = c->retunes + 1u;
}

uint32_t lrdcap_waiting(const lrdcap_t *c)
{
	uint32_t n = c->in - c->out;
	__atomic_thread_fence(__ATOMIC_ACQUIRE);
	return n;
}

const lrd_block_t *lrdcap_peek(const lrdcap_t *c, uint32_t i)
{
	if (i >= lrdcap_waiting(c)) {
		return NULL;
	}
	uint32_t k = c->rd + i;
	return &c->b[k < c->n ? k : k - c->n];
}

void lrdcap_free_before(lrdcap_t *c, uint32_t seq)
{
	while (lrdcap_waiting(c) != 0 && (int32_t)(c->b[c->rd].seq - seq) < 0) {
		c->rd = c->rd + 1u < c->n ? c->rd + 1u : 0u;
		__atomic_thread_fence(__ATOMIC_RELEASE);
		c->out = c->out + 1u;
	}
}
#endif
