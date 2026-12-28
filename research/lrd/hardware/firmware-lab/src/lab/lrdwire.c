// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the command's reply payloads (lrdwire.h)
#include "config.h"
#if CONFIG_M17LINK_LRD_LAB
#include "lab/lrdwire.h"

#include <string.h>

static uint8_t *put16(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)v;
	p[1] = (uint8_t)(v >> 8);
	return p + 2;
}

static uint8_t *put32(uint8_t *p, uint32_t v)
{
	return put16(put16(p, v), v >> 16);
}

uint32_t lrd_baud(uint8_t code)
{
	static const uint32_t rate[] = { 115200u, 230400u, 250000u, 375000u, 750000u };
	return code < sizeof(rate) / sizeof(rate[0]) ? rate[code] : 0u;
}

size_t lrdwire_info(uint8_t *out, const lrdcap_t *c, const lrd_state_t *s)
{
	const lrd_block_t *b = lrdcap_peek(c, 0);
	uint8_t *p = out;

	*p++ = 0;	// DL_ST_OK
	*p++ = LRD_WIRE;
	*p++ = (uint8_t)((s->running ? 1u : 0u) | (c->on ? 2u : 0u) | (s->afc_forced_off ? 4u : 0u));
	*p++ = s->rf_setup;
	p = put16(p, 1000000u * LRD_SAMPLES / LRD_HALF_US);
	p = put16(p, LRD_SAMPLES);
	p = put16(p, c->n);
	p = put16(p, lrdcap_waiting(c));
	p = put32(p, s->hz);
	p = put32(p, b != NULL ? b->seq : c->st.next_seq);
	p = put32(p, c->st.next_seq);
	p = put32(p, c->st.lost);
	p = put32(p, c->st.overruns);
	p = put32(p, c->st.late);
	p = put16(p, c->st.restarts);
	p = put16(p, c->st.parity);
	p = put16(p, c->st.no_half);
	p = put32(p, s->pa_refused);
	p = put32(p, s->rf_refused);
	p = put32(p, s->flash_refused);
	*p++ = s->baud_code;
	*p++ = LRD_BURST;
	*p++ = (uint8_t)sizeof(lrd_block_t);	// 12: not used by the host, tells a changed layout
	*p++ = 0;
	return (size_t)(p - out);
}

size_t lrdwire_data(uint8_t *out, const lrd_block_t *b, uint8_t rest, uint32_t waiting)
{
	uint8_t *p = out;

	*p++ = 0;	// DL_ST_OK
	p = put32(p, b->seq);
	p = put32(p, b->t_us);
	p = put16(p, b->flags);
	*p++ = rest;
	p = put16(p, waiting);
	for (uint32_t i = 0; i < LRD_SAMPLES; i++) {
		p = put16(p, (uint16_t)b->s[i]);
	}
	return (size_t)(p - out);
}

uint32_t lrdwire_read(lrdcap_t *c, uint32_t first, uint8_t count)
{
	lrdcap_free_before(c, first);
	uint32_t n = lrdcap_waiting(c);
	n = n < count ? n : count;
	return n < LRD_BURST ? n : LRD_BURST;
}
#endif
