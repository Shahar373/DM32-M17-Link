/* SPDX-License-Identifier: MIT
 * m17l_aplmin: a bounded, allocation-free subset of the M17Link application layer (docs/protocol/APP_LAYER.md),
 * for a handheld that must send and receive DATA ONLY / packet messages without a computer.
 *
 * It speaks the EXISTING APL wire format (version 1: DATA, ACK, CANCEL, QUERY) so a PC/Pi `m17link.apl.Endpoint`
 * interoperates with it unchanged. What it drops, on purpose, to stay bounded:
 *   - one reassembly slot (one incoming message at a time) in a fixed buffer APLM_MAX_MSG bytes, no heap;
 *   - a fragment that arrives before fragment 0 is not stored (the selective ACK bitmap makes the sender resend it);
 *   - fragments must be uniform (what Endpoint produces): stride = chunk(0) + 10 + name length;
 *   - a message larger than APLM_MAX_MSG or more than APLM_MAX_FRAGS fragments is answered REJECTED;
 *   - kinds are whitelisted by the caller; the name is skipped, never stored.
 * Not verified on a radio. Reliability policy (retries, expiry, who retransmits) stays in the shared layer owned by
 * the reliable-messaging session; this module only codes and decodes, and tells the caller what to send next.
 */
#ifndef M17L_APLMIN_H
#define M17L_APLMIN_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifndef APLM_MAX_MSG
#define APLM_MAX_MSG 1024u          /* bytes of one reassembled message (the RAM knob) */
#endif
#ifndef APLM_MAX_FRAGS
#define APLM_MAX_FRAGS 64u          /* ACK bitmap = APLM_MAX_FRAGS / 8 bytes */
#endif
#define APLM_BM_BYTES (APLM_MAX_FRAGS / 8u)
#define APLM_ACK_MAX (6u + APLM_BM_BYTES)
#define APLM_DATA_HDR 8u
#define APLM_FIRST_EXTRA 10u        /* kind, total, crc32, nlen */
#ifndef M17L_DATAONLY
#define M17L_DATAONLY 0                 /* CONFIG_M17LINK_DATAONLY: the APL receiver (experimental, off in every profile) */
#endif
#ifndef APLM_DEDUP
#define APLM_DEDUP 16u              /* delivered messages remembered (source, id, CRC-32) */
#endif
#ifndef APLM_SEEN_RETAIN_MS
#define APLM_SEEN_RETAIN_MS 0u      /* 0: until the ring overwrites the entry (APP_LAYER.md); else forget after this long */
#endif

enum { APLM_T_DATA = 1, APLM_T_ACK = 2, APLM_T_CANCEL = 3, APLM_T_QUERY = 4 };
enum { APLM_F_ACK_MODE = 1, APLM_F_ACK_REQ = 2, APLM_F_COMPLETE = 4, APLM_F_REJECTED = 8, APLM_F_UNKNOWN = 16 };
enum { APLM_KIND_TEXT = 1, APLM_KIND_BINARY = 2, APLM_KIND_FILE = 3 };

/* receive result */
enum {
	APLM_RX_IGNORED = 0,    /* not for this layer / malformed (counted) */
	APLM_RX_PARTIAL,        /* stored; maybe an ACK to send */
	APLM_RX_COMPLETE,       /* message delivered: rx->buf / total / kind valid until the next packet */
	APLM_RX_DUPLICATE,      /* fragment or whole message already seen */
	APLM_RX_REJECTED,       /* refused (too big, kind not allowed, busy); REJECTED ack produced if confirmed */
	APLM_RX_CANCELLED       /* sender cancelled the partial */
};

typedef struct {
	uint32_t malformed, rejected, crc_fail, dup, stray, completed, evicted, id_reused;
} aplm_stats_t;

typedef struct aplm_rx {
	uint8_t active, confirmed, kind;
	uint16_t id, count, have, c0, stride;
	uint32_t src, total, crc, last_ms;
	uint8_t bm[APLM_BM_BYTES];
	uint8_t buf[APLM_MAX_MSG];
	struct { uint32_t src; uint32_t crc; uint32_t at_ms; uint16_t id, count; uint8_t used; } seen[APLM_DEDUP];
	uint8_t seen_next;
	uint32_t kind_mask;     /* bit k set = kind k accepted (bit 0 unused); default text|binary */
	uint32_t partial_ttl_ms;
	aplm_stats_t st;
	uint16_t msg_len;       /* length of the message delivered by the last APLM_RX_COMPLETE */
	/* The application's decision on a whole, checked message (buf, total, kind), set after aplm_rx_init; NULL: accept.
	 * COMPLETE is acknowledged and remembered only when it returns true; false answers REJECTED */
	bool (*accept)(void *ctx, struct aplm_rx *rx);
	void *accept_ctx;
	uint32_t rej_src;       /* the message refused last: its other fragments get the same answer */
	uint16_t rej_id;
	uint8_t rej;
	uint32_t max_total;     /* a longer message is REJECTED at its first fragment; 0: APLM_MAX_MSG */
} aplm_rx_t;

void aplm_rx_init(aplm_rx_t *rx, uint32_t kind_mask, uint32_t partial_ttl_ms);
/* Feed one received APL payload. Writes an answer (ACK) into ack[APLM_ACK_MAX] when one is due and sets *ack_len,
 * else *ack_len = 0. `src` identifies the sender (e.g. the 48-bit address folded to 32 bits). */
int aplm_rx_packet(aplm_rx_t *rx, uint32_t src, uint32_t now_ms, const uint8_t *p, size_t n,
                   uint8_t *ack, size_t *ack_len);
/* Drop a partial older than the TTL; returns 1 if one was dropped. Call from a slow tick. */
int aplm_rx_expire(aplm_rx_t *rx, uint32_t now_ms);
void aplm_rx_cancel(aplm_rx_t *rx);                 /* the operator abandons the incoming transfer */

typedef struct {
	const uint8_t *data;    /* caller-owned, must stay valid during the transfer (no copy: no extra RAM) */
	uint32_t total, crc;
	uint16_t id, count, frag_payload, first_chunk;
	uint8_t kind, nlen;
	const uint8_t *name;
	uint8_t acked[APLM_BM_BYTES];
	uint8_t done, rejected;
} aplm_tx_t;

/* frag_payload = (bearer MTU - 8): bytes of APL payload after the 8-byte DATA header. Returns the fragment count,
 * or a negative number: -1 too many fragments for APLM_MAX_FRAGS, -2 frag_payload too small. */
int aplm_tx_begin(aplm_tx_t *tx, uint16_t id, uint8_t kind, const uint8_t *data, uint32_t len,
                  const uint8_t *name, uint8_t nlen, uint16_t frag_payload);
/* Build fragment idx (flags: APLM_F_ACK_MODE | APLM_F_ACK_REQ as the caller decides). Returns the byte length. */
int aplm_tx_fragment(const aplm_tx_t *tx, uint16_t idx, uint8_t flags, uint8_t *out, size_t cap);
/* Indices not yet acknowledged, ascending; returns how many were written (<= max). */
int aplm_tx_missing(const aplm_tx_t *tx, uint16_t *idx, int max);
/* Apply an ACK. Returns 1 when the whole message is acknowledged, -1 when the receiver rejected it, 0 otherwise. */
int aplm_tx_on_ack(aplm_tx_t *tx, const uint8_t *p, size_t n);
int aplm_tx_cancel_packet(const aplm_tx_t *tx, uint8_t *out);     /* 4 bytes */
int aplm_tx_query_packet(const aplm_tx_t *tx, uint8_t *out);       /* 4 bytes */

uint32_t aplm_crc32(const uint8_t *p, size_t n);
uint16_t aplm_crc16(const uint8_t *p, size_t n);        /* M17 CRC-16, poly 0x5935, init 0xFFFF */

/* ---- DATA ONLY datagram framing (stream data type 1; same bytes as m17link.bearer.stream_frame_payloads) ----
 * datagram = u16 length | data | CRC-16 over both | zero padding to 16 bytes; one 16-byte payload per 40 ms frame.
 * Bounded both ways: TX builds frame i straight from the caller's buffer; RX keeps ONE datagram in a fixed buffer. */
#define APLM_DO_BUF (((APLM_MAX_MSG + 4u) + 15u) / 16u * 16u)
uint32_t aplm_do_frames(uint32_t len);
void aplm_do_frame(const uint8_t *data, uint32_t len, uint32_t i, uint8_t out[16]);
typedef struct {
	uint8_t buf[APLM_DO_BUF];
	uint16_t next;          /* expected frame number */
	uint8_t active;
	uint16_t len;           /* datagram length after a successful APLM_DO_COMPLETE */
	uint32_t ok, rejected;
} aplm_do_rx_t;
enum { APLM_DO_MORE = 0, APLM_DO_COMPLETE = 1, APLM_DO_REJECT = -1 };
void aplm_do_rx_start(aplm_do_rx_t *rx);                       /* a new LSF for DATA ONLY arrived */
/* fn: frame number without the EOS bit; eos: end-of-stream flag. A gap, repeat, overflow or bad CRC rejects the whole
 * datagram (partial data is never delivered). The caller treats a repeat of the previous frame as a duplicate. */
int aplm_do_rx_frame(aplm_do_rx_t *rx, uint16_t fn, const uint8_t *payload16, int eos);
#endif
