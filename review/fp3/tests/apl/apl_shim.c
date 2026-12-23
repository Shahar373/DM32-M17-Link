// SPDX-License-Identifier: MIT
// FP3 review: the handheld's APL (firmware/apps/m17l_aplmin.c) as a small shared library for test_apl.py. HOST.
#include <string.h>
#include "m17l_aplmin.h"
static aplm_rx_t rx[2];
static aplm_tx_t tx[2];
static uint8_t data[2][1024];
void s_rx_init(int i) { aplm_rx_init(&rx[i], 0, 0); }
int s_rx(int i, uint32_t src, uint32_t now, const uint8_t *p, int n, uint8_t *ack, int *al, uint8_t *msg, int *ml)
{
	size_t a = 0;
	int r = aplm_rx_packet(&rx[i], src, now, p, (size_t)n, ack, &a);
	*al = (int)a;
	*ml = 0;
	if (r == APLM_RX_COMPLETE) { *ml = rx[i].msg_len; memcpy(msg, rx[i].buf, rx[i].msg_len); }
	return r;
}
int s_tx(int i, int id, const uint8_t *d, int n, int frag) { memcpy(data[i], d, (size_t)n); return aplm_tx_begin(&tx[i], (uint16_t)id, APLM_KIND_BINARY, data[i], (uint32_t)n, 0, 0, (uint16_t)frag); }
int s_frag(int i, int idx, int flags, uint8_t *out) { return aplm_tx_fragment(&tx[i], (uint16_t)idx, (uint8_t)flags, out, 900); }
int s_missing(int i, uint16_t *o) { return aplm_tx_missing(&tx[i], o, 64); }
int s_on_ack(int i, const uint8_t *p, int n) { return aplm_tx_on_ack(&tx[i], p, (size_t)n); }
int s_query(int i, uint8_t *o) { return aplm_tx_query_packet(&tx[i], o); }
