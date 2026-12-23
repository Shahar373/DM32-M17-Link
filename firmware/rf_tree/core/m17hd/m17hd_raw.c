// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: HDRAW, the radio's side (m17hd_raw.h)
#include "config.h"
#if CONFIG_M17LINK_HD_DATA	// the whole file
#include "m17hd_raw.h"

#include <string.h>

#include "m17hd_data.h"
#include "m17link/kiss.h"
#if CONFIG_M17LINK_HD_TX
#include "radio/radio.h"
#include "radio/radio_m17.h"
#include "radio/radio_m17_msg_tx.h"
#endif

enum { HELLO = 1, TX_BEGIN, TX_DATA, TX_COMMIT, TX_ABORT, RX_ENABLE, HELLO_REPLY = 0x81, TX_STATE = 0x90 };
#if CONFIG_M17LINK_HD_TX
enum { STATUS_GET = 7, STATUS = 0x93 };
enum { ACCEPTED = 1, ON_AIR, DONE, REFUSED, ABORTED, EXPIRED };
enum { R_NONE, R_BUSY, R_CHANNEL, R_NOT_ARMED, R_DAMAGED, R_TOO_LONG, NO_TRANSMITTER, R_OPERATOR, R_SESSION, R_CHECK, R_MODE, R_TIMEOUT, R_FAILED,
       R_NOT_ASKED = 16 };	// 13-15: m17hd_live.inc
#define FRAMES_MAX	M17HD_RAW_BURST
#define UNIT		(1u + M17HD_PAY_BITS / 8u)	// kind and coded bytes
#else
enum { REFUSED = 4, NO_TRANSMITTER = 6 };
#define FRAMES_MAX	90u
#endif
#define VERSION		1u
#define SOFT_BITS	4u
#define REFUSALS	4u

static bool hello;
static uint8_t n_ref;
static uint16_t ref[REFUSALS];		// bursts to be refused
#if CONFIG_M17LINK_HD_TX
static uint8_t ref_state[REFUSALS], ref_why[REFUSALS];
#endif
static uint32_t lease;
#if CONFIG_M17LINK_HD_TX
static volatile uint32_t given;	// received frames were last handed to the computer
#endif
static m17hd_raw_stats_t st;

static void renew(uint32_t now) { lease = now; }

static uint16_t be16(const uint8_t *b) { return (uint16_t)(b[0] << 8 | b[1]); }

static void refuse(uint16_t id, uint8_t state, uint8_t why)
{
#if CONFIG_M17LINK_HD_TX
	if (n_ref < REFUSALS) {
		ref_state[n_ref] = state;
		ref_why[n_ref] = why;
	}
#else
	(void)state;
	(void)why;
#endif
	if (n_ref < REFUSALS)
		ref[n_ref++] = id;
}

#if CONFIG_M17LINK_HD_TX
// ---- one burst from the computer ----
enum { NOTHING, LOADING, WAITING, IN_SLOT, RUNNING };	// waiting: committed, the radio's slot has another message
static struct {
	uint8_t phase, n;
	uint8_t end_state, end_why;	// what a cancel of ours was for; 0: none
	bool tell_accepted, tell_air;
	uint16_t id;
	uint32_t crc, until;
	uint64_t have, serial;
} tx;
static struct {
	uint8_t state, why, n;
	bool tell;
	uint16_t id;
	uint32_t crc;
} last, sent;			// the last burst that ended, whatever the session, and the last one of which anything was sent

static uint32_t be32(const uint8_t *b) { return (uint32_t)be16(b) << 16 | be16(b + 2); }

static void end(uint8_t state, uint8_t why)
{
	st.refused += state == REFUSED;
	last.state = state;
	last.why = why;
	last.id = tx.id;
	last.n = tx.n;
	last.crc = tx.crc;
	last.tell = true;
	if (state == DONE || (tx.phase >= IN_SLOT && radio_m17_hd_tx_started(tx.serial)))
		sent = last;
	tx.phase = NOTHING;
	tx.serial = 0;
	tx.end_state = 0;
}

// The radio core's result as the contract's final state. reason: with ON_AIR when some of it may have been sent.
// state, why: what a cancel of ours was for
static void outcome(uint8_t reason, uint8_t state, uint8_t why, void (*fin)(uint8_t, uint8_t))
{
	uint8_t r = reason & (uint8_t)~RADIO_M17_MSG_TX_ON_AIR;
	bool aired = reason & RADIO_M17_MSG_TX_ON_AIR;

	switch (r) {
	case RADIO_M17_MSG_TX_SENT: fin(DONE, R_NONE); return;
	case RADIO_M17_MSG_TX_ABORTED: fin(aired || state == 0 ? ABORTED : state, why); return;
	case RADIO_M17_MSG_TX_BUSY: why = R_CHANNEL; break;
	case RADIO_M17_MSG_TX_PTT: why = R_OPERATOR; break;
	case RADIO_M17_MSG_TX_TIMEOUT: why = R_TIMEOUT; break;
	case RADIO_M17_MSG_TX_FAILED: why = R_FAILED; break;
	case RADIO_M17_MSG_TX_CONTEXT:
	case RADIO_M17_MSG_TX_FIT: why = R_MODE; break;
	default: why = R_CHECK; break;
	}
	fin(aired ? ABORTED : REFUSED, why);
}

// No more of this burst. In the slot: the radio core ends it, and its result says whether anything was sent
static void cancel(uint8_t state, uint8_t why)
{
	if (tx.phase < IN_SLOT) {
		end(state, why);
	} else if (tx.end_state == 0) {
		tx.end_state = state;
		tx.end_why = why;
		radio_m17_hd_tx_cancel(tx.serial);
	}
}

static void step(uint32_t now)
{
	m17hd_raw_env_t e;
	radio_m17_msg_tx_result_t r;

	if (tx.phase == NOTHING)
		return;
	if (tx.phase >= IN_SLOT && radio_get_m17_msg_tx_result_of(tx.serial, &r)) {
		outcome(r.reason, tx.end_state, tx.end_why, end);
		return;
	}
	if (tx.phase == IN_SLOT && radio_m17_hd_tx_started(tx.serial)) {
		tx.phase = RUNNING;
		tx.tell_air = true;
	}
	m17hd_raw_env(&e);
	if (tx.phase >= WAITING && e.inhibit)	// also on air: switched on, it ends a computer's burst at once
		cancel(tx.phase == RUNNING ? ABORTED : REFUSED, R_CHECK);
	else if (tx.phase >= WAITING && !e.armed)
		cancel(tx.phase == RUNNING ? ABORTED : REFUSED, R_NOT_ARMED);
	else if (tx.phase != RUNNING && (int32_t)(now - tx.until) >= 0)
		cancel(EXPIRED, R_NONE);
	if (tx.phase != WAITING)
		return;
	if (!e.running || e.generation == 0) {
		end(REFUSED, R_MODE);
		return;
	}
	tx.serial = radio_req_m17_hd_send(e.generation, 0xFFFFFFFFFFFFull, NULL, NULL, 0);
	if (tx.serial != 0)
		tx.phase = IN_SLOT;
}

#if CONFIG_M17LINK_HD_SERIAL
#include "m17hd_live.inc"
#else
#define live_busy()	false
#endif

static void begin(const uint8_t *b, uint32_t now)
{
	uint16_t id = be16(b), valid = be16(b + 7);
	uint32_t crc = be32(b + 3);
	m17hd_raw_env_t e;

	if (tx.phase >= WAITING) {
		if (tx.id != id || tx.crc != crc || tx.n != b[2])
			refuse(id, REFUSED, R_BUSY);
		return;			// the same one again: its state comes anyway
	}
	// Never a second transmission of one request, also with a refused one in between
	if (last.state != 0 && last.id == id && last.crc == crc && last.n == b[2]) {
		refuse(id, last.state, last.why);
		return;
	}
	if (sent.state != 0 && sent.id == id && sent.crc == crc && sent.n == b[2]) {
		refuse(id, sent.state, sent.why);
		return;
	}
	m17hd_raw_env(&e);
	memset(&tx, 0, sizeof tx);
	tx.id = id;
	tx.n = b[2];
	tx.crc = crc;
	tx.until = now + (valid < M17HD_RAW_VALID_MS ? valid : M17HD_RAW_VALID_MS);
	uint8_t why = tx.n == 0 || tx.n > FRAMES_MAX ? R_TOO_LONG : live_busy() ? R_BUSY : !e.running || e.generation == 0 ? R_MODE :
		      !e.armed ? R_NOT_ARMED : e.inhibit ? R_CHECK : !e.asked ? R_NOT_ASKED : R_NONE;

	if (why != R_NONE)
		end(REFUSED, why);
	else
		tx.phase = LOADING;
}

static void data(const uint8_t *b, size_t n)
{
	unsigned at = b[2], k = (unsigned)(n - 3u) / UNIT;

	if (tx.phase != LOADING || tx.id != be16(b) || at + k > tx.n)
		return;
	for (unsigned i = 0; i < k; i++) {
		const uint8_t *u = b + 3 + i * UNIT;

		if ((u[0] == 1 || u[0] == 2) && m17hd_data_burst_put(at + i, u))
			tx.have |= 1ull << (at + i);
	}
}

static uint32_t crc_over(uint32_t c, const uint8_t *p, unsigned n)
{
	while (n--) {
		c ^= *p++;
		for (unsigned k = 0; k < 8; k++)
			c = c >> 1 ^ (c & 1u ? 0xEDB88320u : 0);
	}
	return c;
}

static void commit(uint16_t id)
{
	uint32_t c = ~0u;
	uint8_t u[UNIT];
	bool ok = true;

	if (tx.phase != LOADING || tx.id != id)
		return;
	ok = tx.have == ~0ull >> (64u - tx.n);
	for (unsigned i = 0; ok && i < tx.n; i++) {
		ok = m17hd_data_burst_get(i, u);
		c = crc_over(c, u, UNIT);
	}
	if (!ok || ~c != tx.crc) {
		end(REFUSED, R_DAMAGED);
		return;
	}
	if (!m17hd_data_burst_count(tx.n)) {
		end(REFUSED, R_MODE);
		return;
	}
	st.bursts++;
	tx.phase = WAITING;
	tx.tell_accepted = true;
}

static size_t put_state(uint8_t *m, uint16_t id, uint8_t state, uint8_t why, uint32_t now)
{
	m[0] = TX_STATE;
	m[1] = (uint8_t)(id >> 8);
	m[2] = (uint8_t)id;
	m[3] = state;
	m[4] = why;
	for (unsigned i = 0; i < 4; i++)
		m[5 + i] = (uint8_t)(now >> (24u - 8u * i));
	return 9;
}

static size_t put_status(uint8_t *m, uint32_t now)
{
	m17hd_raw_env_t e;

	m17hd_raw_env(&e);
	(void)put_state(m, last.id, 0, 0, now);		// for the time
	memmove(m + 9, m + 5, 4);
	m[0] = STATUS;
	m[1] = (uint8_t)(e.armed | e.inhibit << 1 | e.running << 2 | e.busy << 3 | (tx.phase != NOTHING) << 4 | (tx.phase == RUNNING) << 5);
	m[2] = e.mode;
	m[3] = tx.phase < WAITING;
	m[4] = 0;
	m[5] = (uint8_t)(last.id >> 8);
	m[6] = (uint8_t)last.id;
	m[7] = last.state;
	m[8] = last.why;
	return 13;
}

// The next message about the burst, 0: none. The order is the burst's
static size_t report(uint8_t *m, uint32_t now)
{
	// A burst being loaded is a newer one than `last`; with none, the notes still open are `last`'s own and go first
	if (last.tell && (tx.phase != NOTHING || (!tx.tell_accepted && !tx.tell_air))) {
		last.tell = false;
		return put_state(m, last.id, last.state, last.why, now);
	}
	if (tx.tell_accepted) {
		tx.tell_accepted = false;
		return put_state(m, tx.id, ACCEPTED, R_NONE, now);
	}
	if (tx.tell_air) {
		tx.tell_air = false;
		return put_state(m, tx.id, ON_AIR, R_NONE, now);
	}
	return 0;
}
static bool ask_status;
#endif

static void rx(bool on)
{
	st.on = on;
#if CONFIG_M17LINK_HD_TX
	st.answers = false;
#endif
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
#if CONFIG_M17LINK_HD_TX
	step(now);
#endif
#if CONFIG_M17LINK_HD_SERIAL
	if (p[0] >= V_HELLO && p[0] <= V_ABORT) {
		st.bad += !live_feed(p[0], b, n, now);
		return;
	}
#endif
	switch (p[0]) {
	case HELLO:
		if (n != 1)
			break;
		hello = true;
		renew(now);
		return;
	case RX_ENABLE:
#if CONFIG_M17LINK_HD_TX
		if (n != 1 || b[0] > 2)
			break;
		renew(now);
		rx(b[0] != 0);
		st.answers = b[0] == 2;	// it answers the other stations' HD DATA itself
#else
		if (n != 1 || b[0] > 1)
			break;
		renew(now);
		rx(b[0] == 1);
#endif
		return;
#if CONFIG_M17LINK_HD_TX
	case STATUS_GET:
		if (n != 0)
			break;
		ask_status = true;
		return;
	case TX_BEGIN:
		if (n != 9)
			break;
		begin(b, now);
		return;
	case TX_DATA:
		if (n <= 3 || (n - 3) % UNIT != 0)
			break;
		data(b, n);
		return;
	case TX_COMMIT:
		if (n != 2)
			break;
		commit(be16(b));
		return;
	case TX_ABORT:
		if (n != 2)
			break;
		if (tx.phase != NOTHING && tx.id == be16(b))
			cancel(ABORTED, R_NONE);
		return;
#else
	case TX_BEGIN:
	case TX_COMMIT:
		if (n != (p[0] == TX_BEGIN ? 9u : 2u))
			break;
		st.refused++;
		refuse(be16(b), REFUSED, NO_TRANSMITTER);
		return;
	case TX_DATA:
	case TX_ABORT:
		return;
#endif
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
#if CONFIG_M17LINK_HD_TX
	step(now);
#endif
	if (st.on && now - lease > M17HD_RAW_LEASE_MS)
		rx(false);
	if (hello) {
		hello = false;
		m[0] = HELLO_REPLY;
		m[1] = VERSION;
#if CONFIG_M17LINK_HD_TX
		m17hd_raw_env_t e;

		m17hd_raw_env(&e);
		m[2] = (uint8_t)(2u | (e.armed ? 4u : 0) | 8u | 16u);	// can transmit, armed, answers STATUS_GET, takes RX_ENABLE 2
#else
		m[2] = 0;		// not simulated, cannot transmit, not armed
#endif
		m[3] = FRAMES_MAX;
		m[4] = SOFT_BITS;
		return pack(m, 5, out, max);
	}
	if (n_ref != 0) {
		m[0] = TX_STATE;
		m[1] = (uint8_t)(ref[0] >> 8);
		m[2] = (uint8_t)ref[0];
#if CONFIG_M17LINK_HD_TX
		m[3] = ref_state[0];
		m[4] = ref_why[0];
		memmove(ref_state, ref_state + 1, REFUSALS - 1);
		memmove(ref_why, ref_why + 1, REFUSALS - 1);
#else
		m[3] = REFUSED;
		m[4] = NO_TRANSMITTER;
#endif
		for (unsigned i = 0; i < 4; i++)
			m[5 + i] = (uint8_t)(now >> (24u - 8u * i));
		n_ref--;
		memmove(ref, ref + 1, n_ref * sizeof ref[0]);
		return pack(m, 9, out, max);
	}
#if CONFIG_M17LINK_HD_TX
	if (ask_status) {
		ask_status = false;
		return pack(m, put_status(m, now), out, max);
	}
	size_t k = report(m, now);

	if (k != 0)
		return pack(m, k, out, max);
#endif
#if CONFIG_M17LINK_HD_SERIAL
	k = live_next(m, now);
	if (k != 0)
		return pack(m, k, out, max);
#endif
	unsigned n = st.on ? m17hd_data_raw_take(m, M17HD_RAW_BODY) : 0;

#if CONFIG_M17LINK_HD_TX
	if (n != 0)
		given = now;
#endif
	return n != 0 ? pack(m, n, out, max) : 0;
}

#if CONFIG_M17LINK_HD_TX
uint32_t m17hd_raw_given_ms(void) { return given; }

bool m17hd_raw_owns(uint64_t serial)
{
#if CONFIG_M17LINK_HD_SERIAL
	if (v.phase == V_IN_SLOT && (uint32_t)v.serial == (uint32_t)serial)
		return true;
#endif
	return tx.phase == IN_SLOT && (uint32_t)tx.serial == (uint32_t)serial;
}

void m17hd_raw_abort(void)
{
	if (tx.phase != NOTHING)
		cancel(ABORTED, R_NONE);
#if CONFIG_M17LINK_HD_SERIAL
	live_cancel(ABORTED, R_NONE);
#endif
}
#endif

void m17hd_raw_stop(void)
{
#if CONFIG_M17LINK_HD_TX
	if (tx.phase != NOTHING)
		cancel(ABORTED, R_SESSION);
#if CONFIG_M17LINK_HD_SERIAL
	live_stop();
#endif
	ask_status = false;
#endif
	hello = false;
	n_ref = 0;
	rx(false);
}

const m17hd_raw_stats_t *m17hd_raw_stats(void) { return &st; }
#endif
