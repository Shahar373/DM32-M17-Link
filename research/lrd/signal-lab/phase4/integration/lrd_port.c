// SPDX-License-Identifier: MIT
// lrd_port.h. The modem's task alone touches the receiver. The radio task reads a finished message out of it; `serial` tells it whether the receiver has begun to write
// there again meanwhile. The memory is the port's own: HD DATA's shared block is not touched.
#include "lrd_port.h"
#include "lrd50.h"
#include <string.h>
#if LRD_REST
#include "../m17hd/m17hd_air.h"
#endif
#if LRD_TIMES
#include "hal_time.h"
#endif

#define PEERS 8
#define LOST_US 16000                   // half a block: time stamps that jump further than this mean missing samples, whether or not anybody said so
#define PUT(x, v) __atomic_store_n(&(x), (v), __ATOMIC_RELEASE)
#define GET(x) __atomic_load_n(&(x), __ATOMIC_ACQUIRE)

static const lrd_par_t PAR = { .turn = LRD_TURN, .hp = 0, .formats = 4, .format = { { 440, 96 }, { 690, 176 }, { 0, 0 }, { 1040, 448 } } };

static struct {
	lrd_t rx;
	uint32_t t_next;                // when the next sample is due, us
	volatile uint8_t want;          // radio task -> modem's task
	volatile uint8_t said;          // modem's task -> radio task: a message lies in rx
	volatile uint8_t serial;        // counts up when a decoding begins to write there
	uint32_t peer[PEERS];           // from here on the radio task's
	lrd_link_t seen;                // only its list of messages already shown
	lrd_port_stats_t st;            // the modem's task's
#if LRD_TIMES
	uint32_t modem_us;
#endif
} s;

const lrd_port_stats_t *lrd_port_stats(void) { return &s.st; }

// --- the modem's task ---

static __attribute__((noinline)) void missing(uint32_t t_us, bool told)
{
	const int32_t us = (int32_t)(t_us - s.t_next);
	s.st.gaps++;
	s.st.blind += !told;
	if (lrd_gap(&s.rx, us < 0 || us > 4000000 ? -1 : (us + 62) / 125) == LRD_DROPPED)
		s.st.dropped++;
}

static void block(const int16_t *x, unsigned n, bool gap, uint32_t t_us)
{
	const uint8_t was = s.rx.state;
	if (!s.want) {
		if (s.rx.par && was != LRD_OFF)
			lrd_cancel(&s.rx);
		return;
	}
	if (!s.rx.par || was == LRD_OFF) {
		lrd_open(&s.rx, &PAR);
	} else {
		const int32_t us = (int32_t)(t_us - s.t_next);
#if LRD_REST
		const m17hd_rx_t *hd = m17hd_air_rx();
		if (hd != NULL && hd->data_open) {      // a header that passed its CRC, and its burst goes on. t_next stays: afterwards this is a gap like any other
			s.st.rested++;
			return;
		}
#endif
		if (gap || us > LOST_US || us < -LOST_US)
			missing(t_us, gap);
	}
	s.t_next = t_us + n * 125u;
	s.st.blocks++;
	const int ev = lrd_block(&s.rx, x, n);
	if (ev == LRD_OPEN)
		s.st.opened++;
	else if (ev == LRD_DROPPED)
		s.st.dropped++;
	if (s.rx.state == LRD_DECODE && was != LRD_DECODE) {
		s.st.missed += s.said;
		PUT(s.said, 0);
		PUT(s.serial, (uint8_t)(s.serial + 1));
	}
	if (ev == LRD_DONE) {
		s.st.done++;
		PUT(s.said, 1);
	}
}

#if LRD_TIMES
void lrd_port_modem_us(uint32_t us) { s.modem_us = us; }

void lrd_port_samples(const int16_t *x, unsigned n, bool gap, uint32_t t_us)
{
	const uint8_t was = s.rx.state;
	const uint32_t t0 = hal_micros();
	block(x, n, gap, t_us);
	const uint32_t us = hal_micros() - t0, both = us + s.modem_us;
	s.st.t[was].n++;
	s.st.t[was].sum_us += us;
	if (us > s.st.t[was].max_us) s.st.t[was].max_us = us;
	s.st.both_us += both;
	if (both > s.st.both_max_us) s.st.both_max_us = both;
	uint16_t *h = &s.st.hist[both < 31000 ? both / 1000 : 31];
	*h = (uint16_t)(*h + (*h != 0xFFFF));
}
#else
void lrd_port_samples(const int16_t *x, unsigned n, bool gap, uint32_t t_us) { block(x, n, gap, t_us); }
#endif

// --- the radio task ---

void lrd_port_on(bool on) { s.want = on; }

void lrd_port_peers(const uint32_t *pair, unsigned n)
{
	memset(s.peer, 0, sizeof s.peer);
	memcpy(s.peer, pair, (n > PEERS ? PEERS : n) * sizeof *pair);
}

bool lrd_port_take(lrd_port_msg_t *out)
{
	const uint8_t serial = GET(s.serial);
	if (!GET(s.said))
		return false;
	const unsigned k = PAR.format[s.rx.fmt].k;
	uint32_t crc = 0;
	out->pair = 0;
	for (unsigned i = 0; i < PEERS && s.peer[i] && !out->pair; i++) {
		if (!lrd_unseal(s.rx.bits, k, s.peer[i]))
			continue;
		out->pair = s.peer[i];
		out->nbits = (uint16_t)(k - LRD_CRC);
		memcpy(out->bits, s.rx.bits, sizeof out->bits);
		out->sure = lrd_tag_find(&s.rx, out->pair, lrd_get(s.rx.bits, 3, 5), &out->msg) >= TAG_SURE;
		crc = lrd_crc(s.rx.bits, k - LRD_CRC);
	}
	if (GET(s.serial) != serial)            // the next message was written over this one while it was being read
		return false;
	PUT(s.said, 0);
	return out->pair && lrd_link_received(&s.seen, out->pair, out->msg, crc, out->sure);
}
