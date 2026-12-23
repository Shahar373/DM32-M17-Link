// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: HDRAW, the receive half (m17hd_raw.h)
#include "config.h"
#if CONFIG_M17LINK_HD_DATA	// the whole file
#include "m17hd_raw.h"

#include <string.h>

#include "m17hd_data.h"
#include "m17link/kiss.h"

enum { HELLO = 1, TX_BEGIN, TX_DATA, TX_COMMIT, TX_ABORT, RX_ENABLE, HELLO_REPLY = 0x81, TX_STATE = 0x90 };
enum { REFUSED = 4, NO_TRANSMITTER = 6 };
#define VERSION		1u
#define FRAMES_MAX	90u
#define SOFT_BITS	4u
#define REFUSALS	4u

static bool hello;
static uint8_t n_ref;
static uint16_t ref[REFUSALS];		// bursts to be refused
static uint32_t lease;
static m17hd_raw_stats_t st;

static void renew(uint32_t now) { lease = now; }

static void rx(bool on)
{
	st.on = on;
	m17hd_data_raw(on);
}

void m17hd_raw_feed(const uint8_t *p, size_t len, uint32_t now)
{
	if (len < 3 || m17kiss_crc16(p, len) != 0) {
		st.bad++;
		return;
	}
	size_t n = len - 3;		// op and CRC off
	const uint8_t *b = p + 1;

	st.in++;
	switch (p[0]) {
	case HELLO:
		if (n != 1)
			break;
		hello = true;
		renew(now);
		return;
	case RX_ENABLE:
		if (n != 1 || b[0] > 1)
			break;
		renew(now);
		rx(b[0] == 1);
		return;
	case TX_BEGIN:
	case TX_COMMIT:
		if (n != (p[0] == TX_BEGIN ? 9u : 2u))
			break;
		st.refused++;
		if (n_ref < REFUSALS)
			ref[n_ref++] = (uint16_t)(b[0] << 8 | b[1]);
		return;
	case TX_DATA:
	case TX_ABORT:
		return;
	default:
		break;
	}
	st.bad++;
}

static size_t pack(uint8_t *m, size_t n, uint8_t *out, size_t max)
{
	uint16_t c = m17kiss_crc16(m, n);

	m[n] = (uint8_t)(c >> 8);
	m[n + 1] = (uint8_t)c;
	st.out++;
	return kiss_encode(M17HD_RAW_PORT, KISS_CMD_DATA, m, n + 2, out, max);
}

size_t m17hd_raw_next(uint8_t *out, size_t max, uint32_t now)
{
	static uint8_t m[M17HD_RAW_BODY + 2];	// the host link task's stack has no 200 bytes to give

	_Static_assert(KISS_ENCODED_MAX(M17HD_RAW_BODY + 2) <= M17HD_RAW_OUT, "HDRAW message");
	if (max < M17HD_RAW_OUT)
		return 0;
	if (st.on && now - lease > M17HD_RAW_LEASE_MS)
		rx(false);
	if (hello) {
		hello = false;
		m[0] = HELLO_REPLY;
		m[1] = VERSION;
		m[2] = 0;		// not simulated, cannot transmit, not armed
		m[3] = FRAMES_MAX;
		m[4] = SOFT_BITS;
		return pack(m, 5, out, max);
	}
	if (n_ref != 0) {
		m[0] = TX_STATE;
		m[1] = (uint8_t)(ref[0] >> 8);
		m[2] = (uint8_t)ref[0];
		m[3] = REFUSED;
		m[4] = NO_TRANSMITTER;
		for (unsigned i = 0; i < 4; i++)
			m[5 + i] = (uint8_t)(now >> (24u - 8u * i));
		n_ref--;
		memmove(ref, ref + 1, n_ref * sizeof ref[0]);
		return pack(m, 9, out, max);
	}
	unsigned n = st.on ? m17hd_data_raw_take(m, M17HD_RAW_BODY) : 0;

	return n != 0 ? pack(m, n, out, max) : 0;
}

void m17hd_raw_stop(void)
{
	hello = false;
	n_ref = 0;
	rx(false);
}

const m17hd_raw_stats_t *m17hd_raw_stats(void) { return &st; }
#endif
