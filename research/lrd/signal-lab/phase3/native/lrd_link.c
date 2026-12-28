// SPDX-License-Identifier: MIT
// One message there, its answer back: lrd50.h. RESEARCH CODE, NOT FIRMWARE. It only decides; who calls it owns the radio, the clock and the display.
//
//   send --> NORMAL (an ordinary M17Link message with its receipt) --confirmed--> CONFIRMED
//              | no receipt, and a burst with its answer still fits before the deadline
//              v
//            KEYED (the burst) --whole--> WAIT --answer heard--> CONFIRMED
//              | the operator's key, the transmit lock, an error     | window over, deadline
//              v                                                     v
//   UNKNOWN: something was on the air, or may have been, and nobody said that it arrived. NOT_SENT: nothing was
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
	l->on_air = 0;
	l->state = normal_first ? LL_NORMAL : LL_KEYED;
	return normal_first ? LRD_ACT_NORMAL : LRD_ACT_BURST;
}

// burst_ms: what a burst of this format, the decoding and the answer take together
int lrd_link_normal(lrd_link_t *l, uint32_t now, bool confirmed, bool on_air, uint32_t burst_ms)
{
	if (l->state != LL_NORMAL)
		return LRD_ACT_NONE;
	l->on_air |= on_air;
	if (confirmed)
		return end(l, LRD_CONFIRMED);
	if (!past(l->deadline, now + burst_ms))
		return end(l, l->on_air ? LRD_UNKNOWN : LRD_NOT_SENT);
	l->state = LL_KEYED;
	return LRD_ACT_BURST;
}

int lrd_link_burst_over(lrd_link_t *l, uint32_t now, bool whole)
{
	(void)now;
	if (l->state == LL_ANSWERING)
		return end(l, 0);
	if (l->state != LL_KEYED)
		return LRD_ACT_NONE;
	l->on_air = 1;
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

// What is known when it ends early. An answer to somebody else is no message of mine. While the ordinary try runs, only its own code knows whether it was on the air
static uint8_t early(const lrd_link_t *l) { return l->state == LL_ANSWERING ? 0 : l->state != LL_KEYED || l->on_air ? LRD_UNKNOWN : LRD_NOT_SENT; }

int lrd_link_cancel(lrd_link_t *l, uint32_t now)
{
	(void)now;
	if (l->state == LL_IDLE)
		return LRD_ACT_NONE;
	return end(l, early(l));
}

int lrd_link_tick(lrd_link_t *l, uint32_t now)
{
	if (l->state == LL_IDLE || l->state == LL_ANSWERING || !past(now, l->deadline))
		return LRD_ACT_NONE;
	return end(l, early(l));
}

// A repeat has the same content, bit for bit. The number alone does not say it: a radio that was switched off counts from the start again, and to answer its new message
// without showing it would be the worst of all lies
bool lrd_link_received(lrd_link_t *l, uint32_t pair, uint8_t msg, uint32_t crc, bool sure)
{
	const uint32_t key = (pair & 0xffffff) | (uint32_t)msg << 24, SURE = 0x80000000;
	unsigned i = 0;
	for (; i < LRD_SEEN; i++)
		if (l->seen[i].crc && !((l->seen[i].key ^ key) & 0xffffff) && (l->seen[i].crc & 0xffffff) == (crc & 0xffffff) && (!sure || !(l->seen[i].crc & SURE) || l->seen[i].key == key))
			break;
	const bool known = i < LRD_SEEN;
	const uint32_t was = known ? l->seen[i].crc & SURE : 0, k = was ? l->seen[i].key : key;
	if (!known)
		i = 0;                          // the oldest makes room
	memmove(l->seen + i, l->seen + i + 1, (LRD_SEEN - 1 - i) * sizeof *l->seen);
	l->seen[LRD_SEEN - 1].key = k;
	l->seen[LRD_SEEN - 1].crc = (crc & 0xffffff) | 0x40000000 | was | (sure ? SURE : 0);
	return !known;
}
