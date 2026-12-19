/* SPDX-License-Identifier: MIT */
/* Firmware copy of the minimal APL receiver (m17l_aplmin, behind CONFIG_M17LINK_DATAONLY): the sender from the same
 * module drives it. HOST test. Built twice: with no retention (APP_LAYER.md: until the ring overwrites) and with
 * APLM_SEEN_RETAIN_MS = 120000 (the experimental policy). */
#include <stdio.h>
#include <string.h>
#include "m17l_aplmin.h"

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

static uint8_t msg[400];

/* send a whole message; returns the last rx result; *acks counts answers */
static int send_msg(aplm_rx_t *rx, uint32_t src, uint16_t id, const uint8_t *data, uint32_t len, uint32_t now, int *acks)
{
	aplm_tx_t tx;
	int n = aplm_tx_begin(&tx, id, APLM_KIND_TEXT, data, len, NULL, 0, 100);
	int r = APLM_RX_IGNORED;
	CHECK(n > 1);
	for (int i = 0; i < n; i++) {
		uint8_t f[128], a[APLM_ACK_MAX];
		size_t al = 0;
		int fl = aplm_tx_fragment(&tx, (uint16_t)i, APLM_F_ACK_MODE | (i == n - 1 ? APLM_F_ACK_REQ : 0), f, sizeof f);
		CHECK(fl > 0 && fl <= 128);                   /* fits the radio's packet ring (M17L_APPS_PKT_MAX) */
		r = aplm_rx_packet(rx, src, now, f, (size_t)fl, a, &al);
		if (al && acks)
			(*acks)++;
	}
	return r;
}

int main(void)
{
	static aplm_rx_t rx;
	int acks = 0;
	for (unsigned i = 0; i < sizeof msg; i++)
		msg[i] = (uint8_t)(i * 7 + 1);
	aplm_rx_init(&rx, 0, 0);

	CHECK(send_msg(&rx, 0x1111, 5, msg, 300, 1000, &acks) == APLM_RX_COMPLETE);
	CHECK(rx.msg_len == 300 && memcmp(rx.buf, msg, 300) == 0);
	CHECK(acks >= 1);

	/* a repeat of the whole message is confirmed again and never delivered twice */
	CHECK(send_msg(&rx, 0x1111, 5, msg, 300, 2000, NULL) == APLM_RX_DUPLICATE);
	CHECK(rx.st.completed == 1 && rx.st.dup >= 1);

	/* the same id from the same source with another message (a sender that restarted): delivered, not a repeat */
	msg[0] ^= 0xFF;
	CHECK(send_msg(&rx, 0x1111, 5, msg, 300, 3000, NULL) == APLM_RX_COMPLETE);
	CHECK(rx.st.id_reused == 1 && rx.st.completed == 2);

	/* another source with the same id is another message */
	CHECK(send_msg(&rx, 0x2222, 5, msg, 300, 3500, NULL) == APLM_RX_COMPLETE);

	/* the ring remembers APLM_DEDUP messages: the oldest of a longer run is forgotten */
	aplm_rx_init(&rx, 0, 0);
	for (uint16_t id = 100; id < 100 + APLM_DEDUP + 1; id++)
		CHECK(send_msg(&rx, 0x3333, id, msg, 200, 10000, NULL) == APLM_RX_COMPLETE);
	CHECK(send_msg(&rx, 0x3333, 101, msg, 200, 10000, NULL) == APLM_RX_DUPLICATE);      /* still there */
	CHECK(send_msg(&rx, 0x3333, 100, msg, 200, 10000, NULL) == APLM_RX_COMPLETE);       /* overwritten */

#if APLM_SEEN_RETAIN_MS != 0
	aplm_rx_init(&rx, 0, 0);
	CHECK(send_msg(&rx, 0x4444, 9, msg, 200, 0, NULL) == APLM_RX_COMPLETE);
	CHECK(send_msg(&rx, 0x4444, 9, msg, 200, APLM_SEEN_RETAIN_MS - 1000u, NULL) == APLM_RX_DUPLICATE);
	CHECK(send_msg(&rx, 0x4444, 9, msg, 200, APLM_SEEN_RETAIN_MS + 1000u, NULL) == APLM_RX_COMPLETE);   /* forgotten */
#else
	aplm_rx_init(&rx, 0, 0);
	CHECK(send_msg(&rx, 0x4444, 9, msg, 200, 0, NULL) == APLM_RX_COMPLETE);
	CHECK(send_msg(&rx, 0x4444, 9, msg, 200, 3600000u, NULL) == APLM_RX_DUPLICATE);     /* an hour later: still known */
#endif

	/* a QUERY for a delivered message is answered COMPLETE, for an unknown one UNKNOWN */
	{
		uint8_t q[4] = {0x14, 0, 0, 9}, a[APLM_ACK_MAX];
		size_t al = 0;
		aplm_rx_init(&rx, 0, 0);
		(void)aplm_rx_packet(&rx, 1, 0, q, 4, a, &al);
		CHECK(al == 6 && (a[1] & APLM_F_UNKNOWN));
	}
	printf("sizeof rx=%u tx=%u stats=%u (APLM_MAX_MSG=%u, DEDUP=%u, RETAIN=%u ms)\n", (unsigned)sizeof(aplm_rx_t),
	       (unsigned)sizeof(aplm_tx_t), (unsigned)sizeof(aplm_stats_t), (unsigned)APLM_MAX_MSG, (unsigned)APLM_DEDUP,
	       (unsigned)APLM_SEEN_RETAIN_MS);
	printf("test_m17l_aplmin: %d checks, %d failures\n", checks, fails);
	return fails != 0;
}
