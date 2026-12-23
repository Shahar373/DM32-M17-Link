// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: HD DATA sent by the radio itself (m17hd_link.h)
#include "config.h"
#if CONFIG_M17LINK_HD_TX	// the whole file
#include "m17hd_link.h"

#include <string.h>

#include "hal_time.h"
#include "m17hd_data.h"
#include "radio/radio.h"
#include "radio/radio_m17.h"
#include "radio/radio_m17_msg_tx.h"

static hdm_tx_t tx;
static struct {
	uint8_t state, why;
	bool cancel;
	bool loaded;			// h, n: a burst that has to go on air
	bool aired;			// something of this object was on air
	uint8_t n, defers;
	uint32_t generation, token, due, life;	// due: not before; life: not after
	uint64_t serial;		// the burst in the radio's slot, 0: none
	hdm_hdr_t h;
} l;
static struct {
	bool want;
	uint64_t serial;
	uint32_t since;
	hdm_hdr_t h;
} a;
static uint32_t tokens, answers, answers_lost;

static uint32_t now_s(void) { return hal_millis() / 1000u; }
static bool past(uint32_t t) { return (int32_t)(hal_millis() - t) >= 0; }
static bool open(void) { return l.state == M17HD_LINK_WAITING || l.state == M17HD_LINK_ON_AIR; }

static uint64_t addr(const uint8_t b[6])
{
	uint64_t v = 0;

	for (unsigned i = 0; i < 6; i++)
		v = v << 8 | b[i];
	return v;
}

static void put_addr(uint8_t b[6], uint64_t v)
{
	for (unsigned i = 6; i-- > 0; v >>= 8)
		b[i] = (uint8_t)v;
}

static void finish(uint8_t state, uint8_t why)
{
	l.state = state;
	l.why = why;
	l.loaded = false;
	l.serial = 0;
}

uint32_t m17hd_link_send(const m17hd_link_in_t *in, uint64_t dst, const uint8_t *obj, unsigned n, uint16_t session)
{
	uint8_t me[6], to[6];

	if (open() || l.serial != 0 || !in->on || in->own == 0 || in->generation == 0 || dst == 0 ||
	    dst >= 0xEE6B28000000ull || dst == in->own)	// one station: nobody confirms for everyone
		return 0;
	put_addr(me, in->own);
	put_addr(to, dst);
	if (!hdm_tx_start(&tx, me, to, obj, n, session, 1))
		return 0;
	memset(&l, 0, sizeof l);
	l.state = M17HD_LINK_WAITING;
	l.generation = in->generation;
	l.due = hal_millis();
	l.life = l.due + M17HD_LINK_LIFE_MS;
	if (++tokens == 0)
		tokens = 1;
	l.token = tokens;
	return l.token;
}

bool m17hd_link_busy(void) { return open() || a.want || a.serial != 0; }
void m17hd_link_cancel(void) { l.cancel = open(); }

// The slot's bytes: the header twice, then the data frames. In the slot itself, one frame at a time on the stack
static void fill_object(uint8_t *out, void *ctx)
{
	(void)ctx;
	hdm_header_build(&l.h, out);
	memcpy(out + HDM_FRAME_BYTES, out, HDM_FRAME_BYTES);
	for (unsigned i = 0; i < l.n; i++)
		hdm_tx_frame(&tx, i, out + (2u + i) * HDM_FRAME_BYTES);
}

static void fill_answer(uint8_t *out, void *ctx)
{
	(void)ctx;
	hdm_header_build(&a.h, out);
	memcpy(out + HDM_FRAME_BYTES, out, HDM_FRAME_BYTES);
}

static bool may_pass(uint8_t reason)
{
	return reason == RADIO_M17_MSG_TX_BUSY || reason == RADIO_M17_MSG_TX_PTT || reason == RADIO_M17_MSG_TX_GUARD;
}

static void defer(uint8_t why)
{
	if (++l.defers <= M17HD_LINK_DEFERS)
		l.due = hal_millis() + M17HD_LINK_DEFER_MS;
	else
		finish(l.aired ? M17HD_LINK_UNKNOWN : M17HD_LINK_NOT_SENT, why);
}

static void burst_over(uint8_t reason)
{
	l.serial = 0;
	if (reason == RADIO_M17_MSG_TX_SENT || (reason & RADIO_M17_MSG_TX_ON_AIR)) {
		// Whole or in part, on air: from here on only the other station can say what it has. A cut burst is asked about
		l.aired = true;
		l.loaded = false;
		l.state = M17HD_LINK_ON_AIR;
		l.due = hal_millis() + M17HD_LINK_WAIT_MS + tx.queries * 1500u;
	} else if (may_pass(reason) && !l.cancel) {
		defer(reason);
	} else {
		finish(l.aired ? M17HD_LINK_UNKNOWN : M17HD_LINK_NOT_SENT, reason);
	}
}

static void link_step(const m17hd_link_in_t *in)
{
	if (l.cancel || !in->on || in->generation != l.generation || in->own != addr(tx.me)) {
		if (l.serial != 0) {
			radio_m17_hd_tx_cancel(l.serial);	// its result comes, and ends this
			l.cancel = true;
			return;
		}
		finish(l.aired ? M17HD_LINK_UNKNOWN : M17HD_LINK_NOT_SENT, l.cancel ? RADIO_M17_MSG_TX_ABORTED : RADIO_M17_MSG_TX_CONTEXT);
		return;
	}
	if (l.serial != 0)
		return;
	if (in->inhibit && !l.aired) {
		finish(M17HD_LINK_NOT_SENT, RADIO_M17_MSG_TX_GUARD);	// nothing waits behind the inhibit to go out later
		return;
	}
	if (!past(l.due))
		return;
	if (past(l.life)) {
		finish(l.aired ? M17HD_LINK_UNKNOWN : M17HD_LINK_NOT_SENT, RADIO_M17_MSG_TX_BUSY);
		return;
	}
	if (!l.loaded) {
		unsigned n;

		// In the sender's WAITING state this call means that no answer came: a question, or the end
		if (!hdm_tx_next(&tx, now_s(), &l.h, &n)) {
			finish(tx.state == HDM_INTERRUPTED ? M17HD_LINK_INTERRUPTED : M17HD_LINK_UNKNOWN, 0);
			return;
		}
		l.n = (uint8_t)n;
		l.loaded = true;
	}
	if (!in->free || a.want || a.serial != 0)
		return;
	l.serial = radio_req_m17_hd_send(l.generation, addr(tx.dst), fill_object, NULL, (2u + l.n) * HDM_FRAME_BYTES);
	if (l.serial == 0)
		defer(RADIO_M17_MSG_TX_REFUSED);
}

static void answer_step(const m17hd_link_in_t *in)
{
	radio_m17_msg_tx_result_t r;

	if (a.serial != 0) {
		if (!radio_get_m17_msg_tx_result_of(a.serial, &r))
			return;
		a.serial = 0;
		if (r.reason == RADIO_M17_MSG_TX_SENT)
			answers++;
		else
			answers_lost++;		// not tried again: the sender asks when it still wants to know
	}
	if (m17hd_data_answer(&a.h)) {
		answers_lost += a.want;		// the newer one: it is what the station waits for now
		a.want = true;
		a.since = hal_millis();
	}
	if (!a.want)
		return;
	if (!in->on || !in->answer || in->inhibit || in->generation == 0 || addr(a.h.src) != in->own || past(a.since + M17HD_LINK_ANSWER_MS)) {
		a.want = false;
		answers_lost++;
		return;
	}
	if (!in->free || l.serial != 0)
		return;
	a.serial = radio_req_m17_hd_send(in->generation, addr(a.h.dst), fill_answer, NULL, 2u * HDM_FRAME_BYTES);
	if (a.serial != 0)
		a.want = false;
}

void m17hd_link_poll(const m17hd_link_in_t *in)
{
	hdm_hdr_t h;

	if (l.serial != 0) {
		radio_m17_msg_tx_result_t r;

		if (radio_get_m17_msg_tx_result_of(l.serial, &r))
			burst_over(r.reason);
	}
	if (m17hd_data_answered(&h) && l.state == M17HD_LINK_ON_AIR && tx.state == HDM_WAITING) {
		// An answer to the burst before the one that waits for the channel counts too: that one is not needed any more
		hdm_tx_answer(&tx, &h);
		if (tx.state != HDM_WAITING) {
			if (l.serial != 0)
				radio_m17_hd_tx_cancel(l.serial);
			l.loaded = false;
			l.due = hal_millis();
			if (tx.state == HDM_DELIVERED)
				finish(M17HD_LINK_DELIVERED, 0);
			else if (tx.state == HDM_REJECTED)
				finish(M17HD_LINK_REJECTED, tx.reason);
			else if (tx.state == HDM_UNKNOWN)
				finish(M17HD_LINK_UNKNOWN, 0);
			l.serial = 0;
		}
	}
	answer_step(in);
	if (open())
		link_step(in);
}

void m17hd_link_view(m17hd_link_view_t *o)
{
	*o = (m17hd_link_view_t){ .state = l.state, .why = l.why, .frames = tx.frames, .bursts = tx.bursts, .queries = tx.queries,
				  .token = l.token, .answers = answers, .answers_lost = answers_lost };
	if (l.state != M17HD_LINK_DELIVERED)
		for (unsigned i = 0; i < tx.frames; i++)
			o->missing += m17hd_bit(tx.missing, i);
}
#endif
