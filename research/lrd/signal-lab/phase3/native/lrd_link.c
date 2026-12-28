// SPDX-License-Identifier: MIT
// One message there, its answer back: lrd50.h. RESEARCH CODE, NOT FIRMWARE. It only decides; who calls it owns the radio, the clock and the display.
//
//   send --> NORMAL (an ordinary M17Link message with its receipt) --confirmed--> CONFIRMED
//              | no receipt, and a burst with its answer still fits before the deadline
//              v
//            KEYED (the burst) --whole--> WAIT --answer heard--> CONFIRMED
//              | the operator's key, the transmit lock, an error     | window over, deadline
//              v                                                     v
//   UNKNOWN: something was on the air and nobody said that it arrived. NOT_SENT: nothing ever was
//
// Every way out returns LRD_ACT_RESTORE exactly once: carrier off, normal settings back, normal reception.
#include "lrd50.h"
#include <string.h>

void lrd_link_init(lrd_link_t *l) { memset(l, 0, sizeof *l); }

static int end(lrd_link_t *l, uint8_t result)
{
	l->state = LL_IDLE;
	l->result = result;
	return LRD_ACT_RESTORE;
}

static bool past(uint32_t now, uint32_t t) { return (int32_t)(now - t) >= 0; }

int lrd_link_send(lrd_link_t *l, uint32_t now, uint32_t pair, uint8_t msg, unsigned fmt, uint32_t deadline_ms, bool normal_first)
{
	if (l->state != LL_IDLE)
		return LRD_ACT_NONE;            // one at a time
	l->pair = pair;
	l->msg = msg;
	l->fmt = (uint8_t)fmt;
	l->deadline = now + deadline_ms;
	l->result = 0;
	l->tried_normal = 0;
	l->state = normal_first ? LL_NORMAL : LL_KEYED;
	return normal_first ? LRD_ACT_NORMAL : LRD_ACT_BURST;
}

// burst_ms: what a burst of this format, the decoding and the answer take together
int lrd_link_normal(lrd_link_t *l, uint32_t now, bool confirmed, bool on_air, uint32_t burst_ms)
{
	if (l->state != LL_NORMAL)
		return LRD_ACT_NONE;
	l->tried_normal |= on_air;
	if (confirmed)
		return end(l, LRD_CONFIRMED);
	if (!past(l->deadline, now + burst_ms))
		return end(l, l->tried_normal ? LRD_UNKNOWN : LRD_NOT_SENT);
	l->state = LL_KEYED;
	return LRD_ACT_BURST;
}

int lrd_link_burst_over(lrd_link_t *l, uint32_t now, bool whole)
{
	(void)now;
	if (l->state == LL_ANSWERING)
		return end(l, l->result);
	if (l->state != LL_KEYED)
		return LRD_ACT_NONE;
	if (!whole)
		return end(l, LRD_UNKNOWN);     // a burst cut near its end can still be read
	l->state = LL_WAIT;
	return LRD_ACT_NONE;
}

int lrd_link_event(lrd_link_t *l, uint32_t now, int event)
{
	(void)now;
	if (l->state != LL_WAIT || (event != LRD_HEARD && event != LRD_SILENT))
		return LRD_ACT_NONE;
	return end(l, event == LRD_HEARD ? LRD_CONFIRMED : LRD_UNKNOWN);
}

int lrd_link_cancel(lrd_link_t *l, uint32_t now)
{
	(void)now;
	if (l->state == LL_IDLE)
		return LRD_ACT_NONE;
	return end(l, l->state == LL_NORMAL && !l->tried_normal ? LRD_NOT_SENT : LRD_UNKNOWN);
}

int lrd_link_tick(lrd_link_t *l, uint32_t now)
{
	if (l->state == LL_IDLE || l->state == LL_ANSWERING || !past(now, l->deadline))
		return LRD_ACT_NONE;
	return end(l, l->state == LL_NORMAL && !l->tried_normal ? LRD_NOT_SENT : LRD_UNKNOWN);
}

bool lrd_link_received(lrd_link_t *l, uint32_t pair, uint8_t msg, bool sure)
{
	const uint32_t key = (pair & 0xffffff) | (uint32_t)msg << 24;
	// The message holds 5 bits of its number, the tag the other 3. Without those, a number that looks like one already here is taken for it: it is neither shown
	// again nor answered, so its sender hears "unknown", not "confirmed"
	const uint32_t mask = sure ? 0xffffffff : 0x1fffffff;
	unsigned i = 0;
	while (i < LRD_SEEN && (!l->seen[i] || ((l->seen[i] ^ key) & mask)))
		i++;
	const bool known = i < LRD_SEEN;
	if (known && !sure)
		return false;
	if (!known)
		i = 0;                          // the oldest makes room
	memmove(l->seen + i, l->seen + i + 1, (LRD_SEEN - 1 - i) * sizeof *l->seen);
	l->seen[LRD_SEEN - 1] = key;
	return !known;
}
