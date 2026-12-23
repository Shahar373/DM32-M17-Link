/* SPDX-License-Identifier: MIT
 * m17l_hdmin: HD DATA for a handheld without a computer: short text and positions, sent and received, nothing else.
 * LABORATORY CODE. In one firmware profile only (m17link-fp3-hd-lab: the receiver, and the sender in its offline self-test); it was
 * never on a radio and contains no way to key one: it turns bytes into coded frames and soft values into bytes. The caller owns the modem, the transmit permission, storage and the clock.
 *
 * Bounded on purpose: no heap, no recursion, one object in each direction, HDM_MAX_OBJECT bytes (always one block of 88 frames), all large
 * buffers given by the caller. Wire format version 1 and the ARQ rules are those of hddata/m17link_hd (tests/hddata/test_hdmin.py runs
 * the two against each other). Decisions: docs/hd-data/HANDHELD_TEXT_POSITION.md. Not thread safe: call it from one task.
 */
#ifndef M17L_HDMIN_H
#define M17L_HDMIN_H
#include <stdbool.h>
#include <stdint.h>

#ifndef HDM_MAX_OBJECT
#define HDM_MAX_OBJECT 1024u            /* envelope (10 B) + body; at most 88 * 18 = 1584 */
#endif
#ifndef HDM_REMEMBER
#define HDM_REMEMBER 16u                /* finished objects, against duplicates */
#endif
#define HDM_PARTIAL_TTL_S 120u
#define HDM_QUERIES 3u                  /* questions without an answer before the result is final */
#define HDM_MAX_IDLE 8u                 /* bursts in a row that brought nothing new */
#define HDM_MAX_BURSTS 40u

#define HDM_FRAME_BYTES 46u
#define HDM_SOFT 368u                   /* soft values per frame: int8, positive = bit 0, 0 = erased, use -7..7 */

enum { HDM_K_DATA = 1, HDM_K_ACK = 2, HDM_K_CONTROL = 3 };
enum { HDM_COMPLETE = 1, HDM_NOT_SEEN = 2, HDM_REFUSED = 4, HDM_ACK_REQ = 2 };
enum { HDM_QUERY = 1, HDM_CANCEL = 2 };
enum { HDM_R_TOO_LARGE = 1, HDM_R_BUSY = 2, HDM_R_DAMAGED = 3, HDM_R_NOT_ACCEPTED = 4 };

typedef struct {
	uint8_t dst[6], src[6], kind, codec, flags, meta[12];
	uint16_t session;
} hdm_hdr_t;

/* working memory of the decoder, 2,9xx bytes; may be shared with any other code that does not run at the same time.
 * HDM_EXTERN_DECODE: the caller has a decoder for the same code (the radio's HD voice receiver). It supplies hdm_decode, and what
 * `soft` means is between it and that function */
#ifdef HDM_EXTERN_DECODE
typedef struct {
	void *work;
	uint8_t info[41];
} hdm_scratch_t;
#else
typedef struct {
	uint8_t dec[326][8];
	int16_t m[2][64];
	uint8_t info[41];
} hdm_scratch_t;
#endif

typedef struct hdm_rx {
	uint8_t me[6], active, mcs, frames, busy;       /* busy: a burst is being received */
	uint8_t src[6], bm[11];
	uint16_t session, size;
	uint32_t crc, t, memory_from;
	hdm_hdr_t h;                                    /* header of the current burst */
	uint8_t buf[HDM_MAX_OBJECT + 34u];
	struct { uint8_t src[6]; uint16_t session; uint32_t crc, t; } done[HDM_REMEMBER];
	uint8_t done_n, done_at;
	bool (*accept)(void *ctx, const uint8_t *obj, unsigned n);     /* store it durably, then return true; false: refused */
	void *ctx;
	uint32_t delivered, repeats, damaged, refused;
} hdm_rx_t;

enum { HDM_SENDING = 1, HDM_WAITING, HDM_DELIVERED, HDM_UNKNOWN, HDM_INTERRUPTED, HDM_REJECTED, HDM_CANCELLED };
typedef struct {
	uint8_t me[6], dst[6], mcs, state, frames, missing[11], sent_all, queries, idle, bursts, reason;
	uint16_t session, size;
	uint32_t crc, first, asked;
	uint8_t data[HDM_MAX_OBJECT];
} hdm_tx_t;

/* ---- coding ---- */
void hdm_encode(const uint8_t *info, unsigned bits, uint8_t out[HDM_FRAME_BYTES]);
void hdm_decode(const int8_t *soft, unsigned bits, hdm_scratch_t *s);           /* -> s->info */
/* 30 decoded bytes; false: wrong CRC or another version */
bool hdm_header_read(const uint8_t b[30], hdm_hdr_t *h);
void hdm_header_build(const hdm_hdr_t *h, uint8_t out[HDM_FRAME_BYTES]);        /* send it twice */
/* a and b: the two copies, b may be NULL; the sum is made in a */
bool hdm_header_parse(int8_t *a, const int8_t *b, hdm_hdr_t *h, hdm_scratch_t *s);

/* ---- receiving ---- */
void hdm_rx_init(hdm_rx_t *rx, const uint8_t me[6], uint32_t now_s);
bool hdm_rx_burst(hdm_rx_t *rx, const hdm_hdr_t *h, uint32_t now_s);            /* true: for us; then every frame, then _end */
void hdm_rx_frame(hdm_rx_t *rx, const int8_t *soft, hdm_scratch_t *s);
bool hdm_rx_end(hdm_rx_t *rx, uint32_t now_s, hdm_hdr_t *answer);               /* true: send `answer` if the operator allows receipts */

/* ---- sending ---- */
bool hdm_tx_start(hdm_tx_t *tx, const uint8_t me[6], const uint8_t dst[6], const uint8_t *obj, unsigned n, uint16_t session, uint8_t mcs);
/* the next burst: header, then *n data frames by hdm_tx_frame(0..n-1). false: tx->state is final. In HDM_WAITING it means "no answer came" */
bool hdm_tx_next(hdm_tx_t *tx, uint32_t now_s, hdm_hdr_t *h, unsigned *n);
void hdm_tx_frame(const hdm_tx_t *tx, unsigned k, uint8_t out[HDM_FRAME_BYTES]);
void hdm_tx_answer(hdm_tx_t *tx, const hdm_hdr_t *h);

/* ---- objects: text (kind 1), position (kind 2) and telemetry (kind 3, a DT1 record: its reader checks the fields) ---- */
bool hdm_object_ok(const uint8_t *obj, unsigned n);
uint32_t hdm_crc32(const uint8_t *p, unsigned n);
#endif
