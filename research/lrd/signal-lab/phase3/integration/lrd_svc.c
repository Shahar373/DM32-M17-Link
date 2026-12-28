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
	uint32_t out_ms;                // when the transmitter began, or is to begin
	uint32_t over_ms;               // when my burst ended
	lrd_note_t got, mine;           // one place each: a message that arrives never costs a result, nor a result a message
	uint16_t left;                  // symbols of the present tone still to go
	uint16_t tone_at;               // answer: next tone
	uint8_t tone;
	volatile uint8_t ask, said, out, gone;
	volatile uint8_t flows;         // samples come
	volatile uint8_t taken;         // the transmitter has taken a tone of this burst
	uint8_t has_got, has_mine;
	uint8_t late;                   // a message had to wait for its place: its answer would come at the wrong time
	uint8_t kept_msg;
	uint32_t kept_pair;
	uint8_t kept[56];               // the message, until the normal try is over
	uint8_t want;                   // LRD_ACT_*
} s;

// Between the tasks. PUT: everything written before it is there when the other task sees it; volatile alone does not keep the compiler from moving the rest
#define PUT(x, v) __atomic_store_n(&(x), (v), __ATOMIC_RELEASE)
#define GET(x) __atomic_load_n(&(x), __ATOMIC_ACQUIRE)

static bool leaving(void) { return !s.m || s.gone || s.ask == ASK_OFF; }

bool lrd_svc_on(bool on, uint32_t now)
{
	if (on && s.m) {
		if (leaving()) {                // it was about to go: stay
			PUT(s.ask, ASK_SEARCH);
			PUT(s.gone, 0);
		}
		return true;
	}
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
		s.ask = s.said = s.out = s.want = s.late = 0;               // nobody looks before s.m is set
		s.gone = 0;
		PUT(s.m, m);
		return true;
	}
	if (!s.m)
		return true;
	if (!leaving()) {
		lrd_svc_cancel(now);            // whatever runs gets its end first
		PUT(s.ask, ASK_OFF);
	}
	if (!s.gone && s.flows)                 // the modem's task lets go first; without samples it is not in here
		return false;
	lrd_mem_t *m = GET(s.m);
	PUT(s.m, 0);
#if defined(LRD_STATIC) || defined(LRD_HOST)
	memset(m, 0, sizeof *m);
#else
	(void)m;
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
	s.flows = 1;
	lrd_mem_t *m = GET(s.m);
	const uint8_t ask = GET(s.ask);
	if (!m || s.gone)
		return;
	if (ask == ASK_OFF) {
		PUT(s.gone, 1);
		return;
	}
	if (ask) {
		if (ask == ASK_SEARCH)
			lrd_restart(&m->rx);
		else {                          // the block of tones is the receiver's own from now. If reception came back late, the answer is that much nearer
			const uint32_t late = t_us - s.over_ms * 1000u;
			lrd_wait(&m->rx, m->o.answer, SKIP_ANSWER - (late < 400000 ? late / 125 : 0));
		}
		PUT(s.ask, 0);
	} else if (gap) {
		int32_t us = (int32_t)(t_us - s.t_next);
		int ev = lrd_gap(&m->rx, us < 0 || us > 4000000 ? -1 : (us + 62) / 125);
		if (ev >= LRD_DONE)
			PUT(s.said, (uint8_t)ev);
	}
	s.t_next = t_us + n * 125u;
	const int ev = lrd_block(&m->rx, x, n);
	if (ev >= LRD_DONE)
		PUT(s.said, (uint8_t)ev);           // a message is read by the radio task within the 5 s that the next one takes at least
}

void lrd_svc_closed(void) { s.flows = 0; }

int lrd_svc_tx(uint8_t *dibits, unsigned n)
{
	static const uint8_t FOUR[4] = { 0xFF, 0xAA, 0x00, 0x55 };      // dibits 3 2 0 1: -3 -1 +1 +3, lowest tone first
	lrd_mem_t *m = GET(s.m);
	s.taken = 1;                            // before `out` is read: who cancels writes `out` and then reads this
	memset(dibits, 0, n / 4);
	if (!m || (s.out != OUT_BURST && s.out != OUT_ANSWER))
		return 0;
	for (unsigned i = 0; i < n / 4; i++) {
		if (!s.left) {
			int t = s.out == OUT_BURST ? lrd_tx_tone(&m->o.tx) : s.tone_at < LRD_ANSWER ? m->o.answer[s.tone_at++] : -1;
			if (t < 0) {
				PUT(s.out, OUT_OVER);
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
	lrd_mem_t *m = GET(s.m);
	if (a == LRD_ACT_NONE || !m)
		return;
	s.want = (uint8_t)a;
	if (a == LRD_ACT_BURST) {
		lrd_tx_open(&m->o.tx, &PAR, s.link.fmt, s.kept, s.kept_pair, s.kept_msg);
		s.left = 0;
		s.out_ms = now;
		s.taken = 0;
		PUT(s.out, OUT_BURST);
	} else if (a == LRD_ACT_RESTORE) {
		PUT(s.out, OUT_NONE);
		s.want = 0;
		PUT(s.ask, ASK_SEARCH);
		if (s.link.result) {
			s.mine.pair = s.kept_pair;
			s.mine.msg = s.kept_msg;
			s.mine.kind = 1;
			s.mine.result = s.link.result;
			s.has_mine = 1;
			s.link.result = 0;
		}
	}
}

static unsigned format_of(unsigned nbits) { return nbits <= 96 - LRD_CRC ? 0 : nbits <= 176 - LRD_CRC ? 1 : 3; }

bool lrd_svc_send(uint32_t now, uint32_t pair, uint8_t msg, const uint8_t *bits, unsigned nbits, uint32_t deadline_ms, bool normal_first)
{
	const unsigned f = format_of(nbits);
	if (leaving() || nbits > KMAX - LRD_CRC || s.link.state != LL_IDLE || s.out || s.has_mine || s.has_got)         // one at a time, and its last result taken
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
bool lrd_svc_heard_normally(uint32_t pair, uint8_t msg, const uint8_t *bits, unsigned nbits)
{
	uint8_t b[53] = { 0 };
	if (nbits > KMAX - LRD_CRC)
		return true;                    // LRD could not repeat it
	memcpy(b, bits, (nbits + 7) / 8);
	return lrd_link_received(&s.link, pair, msg, lrd_crc(b, PAR.format[format_of(nbits)].k - LRD_CRC), true);
}

// The ordinary try of message `msg` has ended. Late news of an older one changes nothing
void lrd_svc_normal_over(uint32_t now, uint8_t msg, bool confirmed, bool on_air)
{
	if (msg != s.kept_msg)
		return;
	act(lrd_link_normal(&s.link, now, confirmed, on_air, 20u * (PAR.format[s.link.fmt].nsym + LRD_FRONT + 2 * LRD_TAG + LRD_ANSWER) + 650), now);
}

void lrd_svc_cancel(uint32_t now)
{
	PUT(s.out, OUT_NONE);                       // the tones stop with the next chunk
	if (s.taken && s.link.state == LL_KEYED)
		s.link.on_air = 1;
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
		if (lrd_link_received(&s.link, pair, msg, lrd_crc(m->rx.bits, k - LRD_CRC), sure)) {
			s.got.pair = pair;
			s.got.msg = msg;
			s.got.kind = 0;
			s.got.nbits = (uint16_t)(k - LRD_CRC);
			s.got.result = LRD_DELIVERED;
			memcpy(s.got.bits, m->rx.bits, sizeof s.got.bits);
			s.has_got = 1;
		}
		if (sure && !s.late && s.link.state == LL_IDLE && !s.out) {       // number not sure: shown, but no answer rather than one to another message
			lrd_sequence("answer ", pair, msg, 1, m->o.answer, LRD_ANSWER);
			s.tone_at = s.left = 0;
			s.link.state = LL_ANSWERING;
			s.want = LRD_ACT_ANSWER;
			// decoding took a block for every STEPS bits, and the burst ended somewhere within the block before
			s.out_ms = now + ANSWER_AT - 26 - 32 * ((k + 16 * CONS + STEPS - 1) / STEPS);
			PUT(s.out, OUT_DUE);
		}
		return;
	}
}

void lrd_svc_poll(uint32_t now)
{
	lrd_mem_t *m = GET(s.m);
	if (leaving())
		return;
	const uint8_t ev = GET(s.said);
	if (ev == LRD_DONE && s.has_got)
		s.late = 1;                     // the last message was not taken yet. This one waits where it is; the next burst takes 9 s at least
	else if (ev) {
		PUT(s.said, 0);
		if (ev == LRD_DONE) {
			message(m, now);
			s.late = 0;
		} else
			act(lrd_link_event(&s.link, now, ev), now);
	}
	if (s.out == OUT_DUE && (int32_t)(now - s.out_ms) >= 0)
		PUT(s.out, OUT_ANSWER);
	if (s.out == OUT_OVER) {
		PUT(s.out, OUT_NONE);
		const int a = lrd_link_burst_over(&s.link, now, true);
		if (s.link.state == LL_WAIT) {
			lrd_sequence("answer ", s.kept_pair, s.kept_msg, 1, m->o.answer, LRD_ANSWER);
			s.want = LRD_ACT_NONE;
			s.over_ms = now;
			PUT(s.ask, ASK_LISTEN);
		}
		act(a, now);
	} else if (s.out > OUT_DUE && now - s.out_ms > 28000) {
		lrd_svc_cancel(now);                    // the transmitter never took all of it: watchdog
	}
	if (s.taken && s.link.state == LL_KEYED)
		s.link.on_air = 1;
	act(lrd_link_tick(&s.link, now), now);
}

unsigned lrd_svc_busy(void) { return s.want == LRD_ACT_NORMAL ? 1 : s.out > OUT_DUE ? 2 : s.link.state == LL_WAIT ? 3 : 0; }

bool lrd_svc_take(lrd_note_t *out)
{
	if (!s.has_mine && !s.has_got)
		return false;
	*out = s.has_mine ? s.mine : s.got;
	*(s.has_mine ? &s.has_mine : &s.has_got) = 0;
	return true;
}
