// SPDX-License-Identifier: MIT
// LRD inside the firmware: who owns the memory, which task does what, how an answer goes out. RESEARCH CODE written to measure what it costs; it was compiled and
// linked into a copy of the dedicated profile and never ran on a radio. Host tests run it (tests/test_service.py).
//
// Two tasks. The one that runs the modem gives the samples and takes the tones: it alone touches the receiver. The radio task owns the link (tries, deadlines, repeats)
// and prepares what goes out. Between them single words, written last: ask (radio -> modem), said (modem -> radio), and the block of tones, which belongs to whoever
// `out` says.
// The memory comes from the shared block of m17l_pool.h (then LRD or HD DATA, never both), or is static (LRD_STATIC).
#include "lrd_svc.h"
#include "lrd50.h"
#include <string.h>
#if !defined(LRD_STATIC) && !defined(LRD_HOST)
#include "../../m17link_apps/m17l_pool.h"
#endif

typedef struct {
	lrd_t rx;
	union { lrd_tx_t tx; uint8_t answer[LRD_ANSWER]; } o;
} lrd_mem_t;

#if defined(LRD_STATIC) || defined(LRD_HOST)
static lrd_mem_t mem;
#else
_Static_assert(sizeof(lrd_mem_t) <= M17L_SHARED_POOL, "the shared block holds an LRD receiver");
#endif

#ifndef LRD_FORMATS                     // tones and bits: 15 s, 20 s and 27 s with the answer. The last leaves 3 s of the 30 for an ordinary try before it
#define LRD_FORMATS { 440, 96 }, { 690, 176 }, { 0, 0 }, { 1040, 448 }
#endif
static const lrd_par_t PAR = { .turn = LRD_TURN, .hp = 0, .formats = 4, .format = { LRD_FORMATS } };

enum { ASK_NONE, ASK_SEARCH, ASK_LISTEN, ASK_OFF };
enum { OUT_NONE, OUT_DUE, OUT_BURST, OUT_ANSWER, OUT_OVER };
#define ANSWER_AT 550                   // ms from the end of a burst to its answer, whatever the format; the receiver of the answer looks from 70 ms before to 90 after
#define SKIP_ANSWER ((ANSWER_AT - 70) * 8)
#define PEERS 8

static struct {
	lrd_mem_t *volatile m;
	lrd_link_t link;
	uint32_t peer[PEERS];
	uint32_t t_next;                // when the next sample is due, us
	uint32_t out_ms;                // when the transmitter began
	lrd_note_t note;
	uint16_t left;                  // symbols of the present tone still to go
	uint16_t tone_at;               // answer: next tone
	uint8_t tone;
	volatile uint8_t ask, said, out, full, gone;
	uint8_t kept_msg;
	uint32_t kept_pair;
	uint8_t kept[56];               // the message, until the normal try is over
	uint8_t want;                   // LRD_ACT_*
} s;

bool lrd_svc_on(bool on)
{
	if (on == (s.m != 0))
		return true;
	if (on) {
#if defined(LRD_STATIC) || defined(LRD_HOST)
		lrd_mem_t *m = &mem;
#else
		lrd_mem_t *m = m17l_pool_claim(M17L_POOL_LRD, sizeof *m);
		if (!m)
			return false;           // HD DATA has it
#endif
		lrd_open(&m->rx, &PAR);
		lrd_link_init(&s.link);
		s.ask = s.said = s.out = s.want = 0;
		s.gone = 0;
		s.m = m;
		return true;
	}
	if (!s.gone) {                          // the modem's task lets go first
		s.ask = ASK_OFF;
		return false;
	}
#if defined(LRD_STATIC) || defined(LRD_HOST)
	memset(s.m, 0, sizeof *s.m);
	s.m = 0;
#else
	s.m = 0;
	m17l_pool_release(M17L_POOL_LRD);
#endif
	return true;
}

void lrd_svc_peers(const uint32_t *pair, unsigned n)
{
	memset(s.peer, 0, sizeof s.peer);
	memcpy(s.peer, pair, (n > PEERS ? PEERS : n) * sizeof *pair);
}

// --- the modem's task ---

void lrd_svc_samples(const int16_t *x, unsigned n, bool gap, uint32_t t_us)
{
	lrd_mem_t *m = s.m;
	const uint8_t ask = s.ask;
	if (!m || s.gone)
		return;
	if (ask == ASK_OFF) {
		s.gone = 1;
		return;
	}
	if (ask) {
		if (ask == ASK_SEARCH)
			lrd_restart(&m->rx);
		else
			lrd_wait(&m->rx, m->o.answer, SKIP_ANSWER);     // the block of tones is the receiver's own from now
		s.ask = 0;
	} else if (gap) {
		int32_t us = (int32_t)(t_us - s.t_next);
		int ev = lrd_gap(&m->rx, us < 0 || us > 4000000 ? -1 : (us + 62) / 125);
		if (ev)
			s.said = (uint8_t)ev;
	}
	s.t_next = t_us + n * 125u;
	const int ev = lrd_block(&m->rx, x, n);
	if (ev >= LRD_DONE)
		s.said = (uint8_t)ev;           // a message is read by the radio task within the 5 s that the next one takes at least
}

int lrd_svc_tx(uint8_t *dibits, unsigned n)
{
	static const uint8_t FOUR[4] = { 0xFF, 0xAA, 0x00, 0x55 };      // dibits 3 2 0 1: -3 -1 +1 +3, lowest tone first
	lrd_mem_t *m = s.m;
	memset(dibits, 0, n / 4);
	if (!m || (s.out != OUT_BURST && s.out != OUT_ANSWER))
		return 0;
	for (unsigned i = 0; i < n / 4; i++) {
		if (!s.left) {
			int t = s.out == OUT_BURST ? lrd_tx_tone(&m->o.tx) : s.tone_at < LRD_ANSWER ? m->o.answer[s.tone_at++] : -1;
			if (t < 0) {
				s.out = OUT_OVER;
				return (int)(4 * i);
			}
			s.tone = (uint8_t)t;
			s.left = LRD_REPS;
		}
		dibits[i] = FOUR[s.tone];
		s.left -= 4;
	}
	return (int)n;
}

// --- the radio task ---

static void act(int a, uint32_t now)
{
	lrd_mem_t *m = s.m;
	if (a == LRD_ACT_NONE || !m)
		return;
	s.want = (uint8_t)a;
	if (a == LRD_ACT_BURST) {
		lrd_tx_open(&m->o.tx, &PAR, s.link.fmt, s.kept, s.kept_pair, s.kept_msg);
		s.left = 0;
		s.out_ms = now;
		s.out = OUT_BURST;
	} else if (a == LRD_ACT_RESTORE) {
		s.out = OUT_NONE;
		s.want = 0;
		s.ask = ASK_SEARCH;
		if (s.link.result) {
			s.note.pair = s.kept_pair;
			s.note.msg = s.kept_msg;
			s.note.kind = 1;
			s.note.fmt = s.link.fmt;
			s.note.result = s.link.result;
			s.full = 1;
			s.link.result = 0;
		}
	}
}

bool lrd_svc_send(uint32_t now, uint32_t pair, uint8_t msg, const uint8_t *bits, unsigned nbits, uint32_t deadline_ms, bool normal_first)
{
	unsigned f = nbits <= 96 - LRD_CRC ? 0 : nbits <= 176 - LRD_CRC ? 1 : 3;
	if (!s.m || nbits > KMAX - LRD_CRC || s.out || s.full)          // the last result must have been taken
		return false;
	memset(s.kept, 0, sizeof s.kept);
	memcpy(s.kept, bits, (nbits + 7) / 8);
	lrd_seal(s.kept, PAR.format[f].k, pair);
	s.kept_pair = pair;
	s.kept_msg = msg;
	const int a = lrd_link_send(&s.link, now, pair, msg, f, deadline_ms, normal_first);
	act(a, now);
	return a != LRD_ACT_NONE;
}

// A message that came the ordinary way: remembered, so that its repeat by LRD is answered and not shown again. -> false: it was already here
bool lrd_svc_heard_normally(uint32_t pair, uint8_t msg) { return lrd_link_received(&s.link, pair, msg, true); }

void lrd_svc_normal_over(uint32_t now, bool confirmed, bool on_air)
{
	act(lrd_link_normal(&s.link, now, confirmed, on_air, 20u * (PAR.format[s.link.fmt].nsym + LRD_FRONT + 2 * LRD_TAG + LRD_ANSWER) + 650), now);
}

void lrd_svc_cancel(uint32_t now)
{
	s.out = OUT_NONE;                       // the tones stop with the next chunk
	act(lrd_link_cancel(&s.link, now), now);
}

static void message(lrd_mem_t *m, uint32_t now)
{
	const unsigned k = PAR.format[m->rx.fmt].k;
	uint8_t msg = 0;
	for (unsigned i = 0; i < PEERS && s.peer[i]; i++) {
		const uint32_t pair = s.peer[i];
		if (!lrd_unseal(m->rx.bits, k, pair))
			continue;
		const bool sure = lrd_tag_find(&m->rx, pair, lrd_get(m->rx.bits, 3, 5), &msg) >= TAG_SURE;
		if (lrd_link_received(&s.link, pair, msg, sure)) {
			s.note.pair = pair;
			s.note.msg = msg;
			s.note.kind = 0;
			s.note.fmt = m->rx.fmt;
			s.note.result = LRD_DELIVERED;
			memcpy(s.note.bits, m->rx.bits, sizeof s.note.bits);
			s.full = 1;
		}
		if (sure && s.link.state == LL_IDLE && !s.out) {       // number not sure: shown, but no answer rather than one to another message
			lrd_sequence("answer ", pair, msg, 1, m->o.answer, LRD_ANSWER);
			s.tone_at = s.left = 0;
			s.link.state = LL_ANSWERING;
			s.want = LRD_ACT_ANSWER;
			// decoding took a block for every STEPS bits, and the burst ended somewhere within the block before
			s.out_ms = now + ANSWER_AT - 26 - 32 * ((k + 16 * CONS + STEPS - 1) / STEPS);
			s.out = OUT_DUE;
		}
		return;
	}
}

void lrd_svc_poll(uint32_t now)
{
	lrd_mem_t *m = s.m;
	if (!m)
		return;
	const uint8_t ev = s.said;
	if (ev) {
		s.said = 0;
		if (ev == LRD_DONE)
			message(m, now);
		else
			act(lrd_link_event(&s.link, now, ev), now);
	}
	if (s.out == OUT_DUE && (int32_t)(now - s.out_ms) >= 0)
		s.out = OUT_ANSWER;
	if (s.out == OUT_OVER) {
		s.out = OUT_NONE;
		const int a = lrd_link_burst_over(&s.link, now, true);
		if (s.link.state == LL_WAIT) {
			lrd_sequence("answer ", s.kept_pair, s.kept_msg, 1, m->o.answer, LRD_ANSWER);
			s.want = LRD_ACT_NONE;
			s.ask = ASK_LISTEN;
		}
		act(a, now);
	} else if (s.out > OUT_DUE && now - s.out_ms > 28000) {
		lrd_svc_cancel(now);                    // the transmitter never took all of it: watchdog
	}
	act(lrd_link_tick(&s.link, now), now);
}

unsigned lrd_svc_busy(void) { return s.want == LRD_ACT_NORMAL ? 1 : s.out > OUT_DUE ? 2 : s.link.state == LL_WAIT ? 3 : 0; }

bool lrd_svc_take(lrd_note_t *out)
{
	if (!s.full)
		return false;
	*out = s.note;
	s.full = 0;
	return true;
}
