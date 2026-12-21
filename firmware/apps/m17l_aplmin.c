/* SPDX-License-Identifier: MIT */
#include "m17l_aplmin.h"
#if M17L_DATAONLY
#include <string.h>

#define VER 1u

static uint16_t be16(const uint8_t *p) { return (uint16_t)(p[0] << 8 | p[1]); }
static uint32_t be32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3]; }
static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void put32(uint8_t *p, uint32_t v) { put16(p, (uint16_t)(v >> 16)); put16(p + 2, (uint16_t)v); }

uint32_t aplm_crc32(const uint8_t *p, size_t n)
{
	uint32_t c = 0xFFFFFFFFu;
	while (n--) {
		c ^= *p++;
		for (int k = 0; k < 8; k++)
			c = (c >> 1) ^ (0xEDB88320u & (uint32_t)-(int32_t)(c & 1u));
	}
	return ~c;
}

void aplm_rx_init(aplm_rx_t *rx, uint32_t kind_mask, uint32_t partial_ttl_ms)
{
	memset(rx, 0, sizeof *rx);
	rx->kind_mask = kind_mask ? kind_mask : (1u << APLM_KIND_TEXT | 1u << APLM_KIND_BINARY);
	rx->partial_ttl_ms = partial_ttl_ms ? partial_ttl_ms : 600000u;
}

static size_t mk_ack(uint8_t *a, uint8_t flags, uint16_t id, uint16_t count, const uint8_t *bm, size_t bmn)
{
	a[0] = VER << 4 | APLM_T_ACK;
	a[1] = flags;
	put16(a + 2, id);
	put16(a + 4, count);
	if (bm)
		memcpy(a + 6, bm, bmn);
	return 6 + bmn;
}

/* A delivered message is remembered by (source, id); an entry older than APLM_SEEN_RETAIN_MS (if set) is forgotten.
 * Only fragment 0 carries the CRC-32, so aplm_rx_packet() compares it there: a sender that restarted and reused an
 * id for a different message is not taken for a repeat */
static int seen_find(aplm_rx_t *rx, uint32_t src, uint16_t id, uint32_t now_ms)
{
	for (unsigned i = 0; i < APLM_DEDUP; i++) {
		if (!rx->seen[i].used || rx->seen[i].src != src || rx->seen[i].id != id)
			continue;
#if APLM_SEEN_RETAIN_MS != 0
		if ((uint32_t)(now_ms - rx->seen[i].at_ms) > APLM_SEEN_RETAIN_MS) {
			rx->seen[i].used = 0;
			continue;
		}
#else
		(void)now_ms;
#endif
		return (int)i;
	}
	return -1;
}

void aplm_rx_cancel(aplm_rx_t *rx) { rx->active = 0; }

int aplm_rx_expire(aplm_rx_t *rx, uint32_t now_ms)
{
	if (rx->active && (uint32_t)(now_ms - rx->last_ms) > rx->partial_ttl_ms) {
		rx->active = 0;
		rx->st.evicted++;
		return 1;
	}
	return 0;
}

int aplm_rx_packet(aplm_rx_t *rx, uint32_t src, uint32_t now_ms, const uint8_t *p, size_t n,
                   uint8_t *ack, size_t *ack_len)
{
	*ack_len = 0;
	if (n < 4 || (p[0] >> 4) != VER) {
		rx->st.malformed++;
		return APLM_RX_IGNORED;
	}
	uint8_t typ = p[0] & 15u, flags = p[1];
	uint16_t id = be16(p + 2);
	int s = seen_find(rx, src, id, now_ms);
	if (s >= 0 && typ == APLM_T_DATA && n >= 18 && be16(p + 4) == 0 && be32(p + 13) != rx->seen[s].crc) {
		rx->seen[s].used = 0;           /* the same id, another message */
		rx->st.id_reused++;
		s = -1;
	}

	if (typ == APLM_T_QUERY) {
		if (s >= 0)
			*ack_len = mk_ack(ack, APLM_F_COMPLETE, id, rx->seen[s].count, NULL, 0);
		else if (rx->active && rx->src == src && rx->id == id)
			*ack_len = mk_ack(ack, 0, id, rx->count, rx->bm, (rx->count + 7u) / 8u);
		else
			*ack_len = mk_ack(ack, APLM_F_UNKNOWN, id, 0, NULL, 0);
		return APLM_RX_IGNORED;
	}
	if (typ == APLM_T_CANCEL) {
		if (rx->active && rx->src == src && rx->id == id) {
			rx->active = 0;
			return APLM_RX_CANCELLED;
		}
		return APLM_RX_IGNORED;
	}
	if (typ != APLM_T_DATA || n < 8) {
		rx->st.malformed++;
		return APLM_RX_IGNORED;
	}
	uint16_t idx = be16(p + 4), count = be16(p + 6);
	int confirmed = (flags & APLM_F_ACK_MODE) != 0;
	if (count == 0 || idx >= count) {
		rx->st.malformed++;
		return APLM_RX_IGNORED;
	}
	if (s >= 0) {                                   /* delivered before: confirm again, never deliver twice */
		rx->st.dup++;
		if (confirmed && (flags & APLM_F_ACK_REQ))
			*ack_len = mk_ack(ack, APLM_F_COMPLETE, id, count, NULL, 0);
		return APLM_RX_DUPLICATE;
	}
	if (count > APLM_MAX_FRAGS) {
		rx->st.rejected++;
		if (confirmed)
			*ack_len = mk_ack(ack, APLM_F_REJECTED, id, count, NULL, 0);
		return APLM_RX_REJECTED;
	}
	const uint8_t *chunk = p + 8;
	size_t clen = n - 8;
	if (idx == 0) {
		if (n < 18) {
			rx->st.malformed++;
			return APLM_RX_IGNORED;
		}
		uint8_t kind = p[8], nlen = p[17];
		uint32_t total = be32(p + 9), crc = be32(p + 13);
		if (n < 18u + nlen) {
			rx->st.malformed++;
			return APLM_RX_IGNORED;
		}
		chunk = p + 18 + nlen;
		clen = n - 18 - nlen;
		if (kind > 31 || !(rx->kind_mask >> kind & 1u) || total > APLM_MAX_MSG ||
		    (rx->max_total != 0 && total > rx->max_total) || total == 0 || clen > total) {
			rx->st.rejected++;
			rx->active = 0;
			rx->rej = 1; rx->rej_src = src; rx->rej_id = id;
			if (confirmed)
				*ack_len = mk_ack(ack, APLM_F_REJECTED, id, count, NULL, 0);
			return APLM_RX_REJECTED;
		}
		if (!(rx->active && rx->src == src && rx->id == id && rx->count == count)) {
			if (rx->active)
				rx->st.evicted++;               /* one slot: a new message replaces the old partial */
			memset(rx->bm, 0, sizeof rx->bm);
			rx->active = 1; rx->src = src; rx->id = id; rx->count = count; rx->have = 0;
		}
		if (rx->rej_src == src && rx->rej_id == id)
			rx->rej = 0;                    /* the id again, for a message this radio takes */
		rx->kind = kind; rx->total = total; rx->crc = crc; rx->c0 = (uint16_t)clen;
		rx->stride = (uint16_t)(clen + APLM_FIRST_EXTRA + nlen);    /* frag_payload of the sender */
	} else if (!(rx->active && rx->src == src && rx->id == id && rx->count == count && rx->stride)) {
		/* before fragment 0 (or a stranger): cannot place it; the bitmap tells the sender it is missing */
		rx->st.stray++;
		if (rx->rej && rx->rej_src == src && rx->rej_id == id) {
			if (confirmed && (flags & APLM_F_ACK_REQ))
				*ack_len = mk_ack(ack, APLM_F_REJECTED, id, count, NULL, 0);
			return APLM_RX_REJECTED;
		}
		if (confirmed && (flags & APLM_F_ACK_REQ)) {
			uint8_t z[APLM_BM_BYTES] = {0};
			if (rx->active && rx->src == src && rx->id == id && rx->count == count)
				*ack_len = mk_ack(ack, 0, id, count, rx->bm, (count + 7u) / 8u);
			else
				*ack_len = mk_ack(ack, 0, id, count, z, (count + 7u) / 8u);
		}
		return APLM_RX_PARTIAL;
	}
	rx->last_ms = now_ms;
	rx->confirmed |= (uint8_t)confirmed;
	uint32_t off = idx == 0 ? 0u : (uint32_t)rx->c0 + (uint32_t)(idx - 1u) * rx->stride;
	if (off + clen > rx->total || (idx != count - 1u && idx != 0 && clen != rx->stride) ||
	    (idx == count - 1u && off + clen != rx->total)) {
		rx->st.malformed++;                     /* geometry does not fit a uniform plan */
		return APLM_RX_IGNORED;
	}
	if (rx->bm[idx >> 3] >> (idx & 7u) & 1u) {
		rx->st.dup++;
	} else {
		memcpy(rx->buf + off, chunk, clen);
		rx->bm[idx >> 3] |= (uint8_t)(1u << (idx & 7u));
		rx->have++;
	}
	if (rx->have == rx->count) {
		rx->active = 0;
		if (aplm_crc32(rx->buf, rx->total) != rx->crc) {
			rx->st.crc_fail++;
			if (rx->confirmed) {
				uint8_t z[APLM_BM_BYTES] = {0};
				*ack_len = mk_ack(ack, 0, id, count, z, (count + 7u) / 8u);
			}
			return APLM_RX_REJECTED;
		}
		if (rx->accept != NULL && !rx->accept(rx->accept_ctx, rx)) {
			rx->st.rejected++;              /* not remembered: never confirmed as COMPLETE later */
			if (rx->confirmed)
				*ack_len = mk_ack(ack, APLM_F_REJECTED, id, count, NULL, 0);
			return APLM_RX_REJECTED;
		}
		unsigned k = rx->seen_next++ % APLM_DEDUP;
		rx->seen[k].src = src; rx->seen[k].id = id; rx->seen[k].count = count; rx->seen[k].crc = rx->crc;
		rx->seen[k].used = 1; rx->seen[k].at_ms = now_ms;
		rx->st.completed++;
		rx->msg_len = (uint16_t)rx->total;
		if (rx->confirmed)
			*ack_len = mk_ack(ack, APLM_F_COMPLETE, id, count, NULL, 0);
		return APLM_RX_COMPLETE;
	}
	if (confirmed && (flags & APLM_F_ACK_REQ))
		*ack_len = mk_ack(ack, 0, id, count, rx->bm, (count + 7u) / 8u);
	return APLM_RX_PARTIAL;
}

/* ---- transmit ---------------------------------------------------------------------------------------------- */
int aplm_tx_begin(aplm_tx_t *tx, uint16_t id, uint8_t kind, const uint8_t *data, uint32_t len,
                  const uint8_t *name, uint8_t nlen, uint16_t frag_payload)
{
	memset(tx, 0, sizeof *tx);
	if (frag_payload <= APLM_FIRST_EXTRA + nlen)
		return -2;
	uint32_t first = frag_payload - APLM_FIRST_EXTRA - nlen;
	uint32_t count = 1;
	if (len > first)
		count += (len - first + frag_payload - 1u) / frag_payload;
	if (count > APLM_MAX_FRAGS)
		return -1;
	tx->data = data; tx->total = len; tx->crc = aplm_crc32(data, len); tx->id = id; tx->kind = kind;
	tx->name = name; tx->nlen = nlen; tx->frag_payload = frag_payload; tx->first_chunk = (uint16_t)first;
	tx->count = (uint16_t)count;
	return (int)count;
}

int aplm_tx_fragment(const aplm_tx_t *tx, uint16_t idx, uint8_t flags, uint8_t *out, size_t cap)
{
	if (idx >= tx->count)
		return -1;
	uint32_t off, len;
	size_t h = 8;
	if (idx == 0) {
		off = 0;
		len = tx->total < tx->first_chunk ? tx->total : tx->first_chunk;
		h = 18u + tx->nlen;
	} else {
		off = tx->first_chunk + (uint32_t)(idx - 1u) * tx->frag_payload;
		len = tx->total - off;
		if (len > tx->frag_payload)
			len = tx->frag_payload;
	}
	if (h + len > cap)
		return -1;
	out[0] = VER << 4 | APLM_T_DATA; out[1] = flags;
	put16(out + 2, tx->id); put16(out + 4, idx); put16(out + 6, tx->count);
	if (idx == 0) {
		out[8] = tx->kind;
		put32(out + 9, tx->total); put32(out + 13, tx->crc);
		out[17] = tx->nlen;
		if (tx->nlen)
			memcpy(out + 18, tx->name, tx->nlen);
	}
	memcpy(out + h, tx->data + off, len);
	return (int)(h + len);
}

int aplm_tx_missing(const aplm_tx_t *tx, uint16_t *idx, int max)
{
	int n = 0;
	for (uint16_t i = 0; i < tx->count && n < max; i++)
		if (!(tx->acked[i >> 3] >> (i & 7u) & 1u))
			idx[n++] = i;
	return n;
}

int aplm_tx_on_ack(aplm_tx_t *tx, const uint8_t *p, size_t n)
{
	if (n < 6 || (p[0] >> 4) != VER || (p[0] & 15u) != APLM_T_ACK || be16(p + 2) != tx->id)
		return 0;
	uint8_t f = p[1];
	if (f & APLM_F_REJECTED) {
		tx->rejected = 1;
		return -1;
	}
	if (f & APLM_F_COMPLETE) {
		memset(tx->acked, 0xFF, sizeof tx->acked);
		tx->done = 1;
		return 1;
	}
	memset(tx->acked, 0, sizeof tx->acked);
	if (!(f & APLM_F_UNKNOWN)) {
		uint16_t count = be16(p + 4);
		if (count == tx->count && n >= 6u + (count + 7u) / 8u)
			memcpy(tx->acked, p + 6, (count + 7u) / 8u);
	}
	return 0;
}

int aplm_tx_cancel_packet(const aplm_tx_t *tx, uint8_t *out)
{
	out[0] = VER << 4 | APLM_T_CANCEL; out[1] = 0; put16(out + 2, tx->id);
	return 4;
}

int aplm_tx_query_packet(const aplm_tx_t *tx, uint8_t *out)
{
	out[0] = VER << 4 | APLM_T_QUERY; out[1] = 0; put16(out + 2, tx->id);
	return 4;
}

/* ---- DATA ONLY datagram framing ------------------------------------------------------------------------ */
uint16_t aplm_crc16(const uint8_t *p, size_t n)
{
	uint16_t crc = 0xFFFFu;
	while (n--) {
		crc ^= (uint16_t)((uint16_t)*p++ << 8);
		for (int k = 0; k < 8; k++)
			crc = (uint16_t)((crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x5935u) : (uint16_t)(crc << 1));
	}
	return crc;
}

uint32_t aplm_do_frames(uint32_t len) { return (len + 4u + 15u) / 16u; }

void aplm_do_frame(const uint8_t *data, uint32_t len, uint32_t i, uint8_t out[16])
{
	/* byte at datagram offset o: 0..1 length, 2..2+len-1 data, then CRC-16 (2), then zero */
	uint16_t crc = 0xFFFFu;
	uint8_t hdr[2] = { (uint8_t)(len >> 8), (uint8_t)len };
	crc = aplm_crc16(hdr, 2);
	/* continue the CRC over the data without a copy */
	for (uint32_t k = 0; k < len; k++) {
		crc ^= (uint16_t)((uint16_t)data[k] << 8);
		for (int b = 0; b < 8; b++)
			crc = (uint16_t)((crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x5935u) : (uint16_t)(crc << 1));
	}
	for (uint32_t j = 0; j < 16; j++) {
		uint32_t o = i * 16u + j;
		uint8_t v = 0;
		if (o < 2) v = hdr[o];
		else if (o < 2u + len) v = data[o - 2];
		else if (o == 2u + len) v = (uint8_t)(crc >> 8);
		else if (o == 3u + len) v = (uint8_t)crc;
		out[j] = v;
	}
}

void aplm_do_rx_start(aplm_do_rx_t *rx) { rx->next = 0; rx->active = 1; rx->len = 0; }

int aplm_do_rx_frame(aplm_do_rx_t *rx, uint16_t fn, const uint8_t *payload16, int eos)
{
	if (!rx->active)
		return APLM_DO_REJECT;
	if (fn != rx->next || (uint32_t)(fn + 1u) * 16u > APLM_DO_BUF) {
		rx->active = 0;
		rx->rejected++;
		return APLM_DO_REJECT;
	}
	memcpy(rx->buf + (uint32_t)fn * 16u, payload16, 16);
	rx->next++;
	if (!eos)
		return APLM_DO_MORE;
	rx->active = 0;
	uint32_t have = (uint32_t)rx->next * 16u;
	uint32_t n = (uint32_t)(rx->buf[0] << 8 | rx->buf[1]);
	if (have < 4u || 4u + n > have || n > APLM_MAX_MSG || aplm_crc16(rx->buf, 2u + n + 2u) != 0 ||
	    aplm_do_frames(n) != rx->next) {
		rx->rejected++;
		return APLM_DO_REJECT;
	}
	rx->len = (uint16_t)n;
	rx->ok++;
	return APLM_DO_COMPLETE;
}
#endif /* M17L_DATAONLY */
