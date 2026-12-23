// SPDX-License-Identifier: MIT
// DM32-M17-Link research: the experimental HD voice frames (version 1), receive side. Not M17: other sync words,
// whitening and header (research/m17link-hd-voice-data/HD_LIVE_PROTOCOL.md). Portable C: no RTOS, board or radio
// call, integer only, no allocation, no static state. The transmit side is host code
// (research/m17link-hd-voice-data/native/hd_tx.c) and is in no firmware tree; m17hd_frame.c builds frames in memory for
// the FP3 laboratory's offline self-test.
//
// A frame: 8 sync symbols + 184 symbols (368 bits), 40 ms. One convolutional code (K = 7, 171/133 octal), punctured.
#ifndef M17HD_H
#define M17HD_H

#include <stdbool.h>
#include <stdint.h>

// HD DATA beside HD voice (docs/fp3/HD_LAB.md): only the FP3 laboratory profile has it. Off, this header is as before
#ifndef CONFIG_M17LINK_HD_DATA
#define CONFIG_M17LINK_HD_DATA	0
#endif

#define M17HD_VERSION		1
#define M17HD_FRAME_SYMS	192
#define M17HD_SYNC_SYMS		8
#define M17HD_PAY_BITS		368
#define M17HD_KIND_VOICE	0
#define M17HD_CODEC_IMBE	1
#define M17HD_HEADER_BITS	240		// CRC included
#define M17HD_RECORD_BITS	120		// the late entry record, CRC included: 12 bits in each of ten frames
#define M17HD_RECORD_FRAMES	10
#define M17HD_POS_LAST		15		// the last frame: its 12 bits are the frame count modulo 4096
#define M17HD_SIG_BITS		16
#define M17HD_IMBE_BYTES	11
#define M17HD_VOICE_KEEP	354		// coded bits of a voice frame on air; the other 14 are uncoded voice bits
#define M17HD_TAIL		6
#define M17HD_INFO_MAX		(M17HD_HEADER_BITS + M17HD_TAIL)
#define M17HD_DATA_INFO_MAX	(304u + M17HD_TAIL)	// an HD DATA frame at rate 3: 2 + 34 bytes and its CRC
#define M17HD_ERRS_MAX		40		// channel bits of 354 off the decoded path: above it the frame is a guess
#define M17HD_MUTED_MAX		25		// voice frames in a row without an identity: not a call

// Sync words, two bits a symbol, the first on air in bits 15-14
#define M17HD_SYNC_HEADER	0x57DFu
#define M17HD_SYNC_VOICE	0xF7F5u
#define M17HD_SYNC_EOT		0x7D55u
#define M17HD_SYNC_DATA		0xDFF7u		// HD DATA (docs/hd-data/PROTOCOL.md)

typedef struct {
	uint32_t dec[M17HD_INFO_MAX][2];	// survivor decisions, a bit per state
	uint16_t m[2][64];
} m17hd_work_t;

// --- m17hd_code.c ---
extern const uint8_t m17hd_white[M17HD_PAY_BITS / 8];
extern const uint8_t m17hd_imbe_order[88];
uint8_t m17hd_bit(const uint8_t *b, unsigned i);
void m17hd_put(uint8_t *b, unsigned i, unsigned v);
uint16_t m17hd_crc16(const uint8_t *bits, unsigned nbits);	// 0x5935, init 0xFFFF; 0 over a block with its CRC
unsigned m17hd_il_next(unsigned at, unsigned k);		// interleaver: IL[k + 1] from IL[k]
unsigned m17hd_conv(unsigned *reg, unsigned bit);		// one input bit: the two coded bits (171 first)
// Received symbols to likelihoods. soft: 192 values as the modem gave them (AIR_SOFT_OUTER = 96 at +3 nominal). The
// level and offset (x 16) come from the frame's sync word, smoothed with the frame before when *lvl != 0, and are
// refined over the frame. L: 368 values, de-whitened, positive = 0. False: no sane level
bool m17hd_llr(const int8_t soft[M17HD_FRAME_SYMS], uint16_t sync, int16_t *lvl, int16_t *off, int8_t L[M17HD_PAY_BITS]);
// info bits (tail included) from the first keep interleaved positions. bits: packed, most significant first.
// Returns the hard channel bits that disagree with the decoded path
int m17hd_viterbi(m17hd_work_t *w, const int8_t L[M17HD_PAY_BITS], unsigned info, unsigned keep, uint8_t *bits);
#if CONFIG_M17LINK_HD_DATA
// The same for HD DATA's longer frames. Its own workspace: the session's memory has no room for a longer one
typedef struct {
	uint32_t dec[M17HD_DATA_INFO_MAX][2];
	uint16_t m[2][64];
} m17hd_data_work_t;
int m17hd_data_viterbi(m17hd_data_work_t *w, const int8_t L[M17HD_PAY_BITS], unsigned info, uint8_t *bits);
#endif
int m17hd_voice_decode(m17hd_work_t *w, const int8_t L[M17HD_PAY_BITS], uint16_t *sig, uint8_t imbe[2][M17HD_IMBE_BYTES]);

// --- m17hd_rx.c: one call being received ---
typedef struct {
	uint8_t dst[6], src[6];
	uint8_t codec;
} m17hd_id_t;

typedef enum { M17HD_END_LAST, M17HD_END_EOT, M17HD_END_LOST, M17HD_END_RESET, M17HD_END_IDENTITY } m17hd_end_t;

// Called from m17hd_rx_*: must not block
typedef struct {
	void (*start)(const m17hd_id_t *id, bool late, void *ctx);
	// A pair of 20 ms codec frames; NULL: lost (conceal). Only between start and end
	void (*voice)(const uint8_t (*imbe)[M17HD_IMBE_BYTES], void *ctx);
	void (*end)(m17hd_end_t why, void *ctx);
} m17hd_hooks_t;

#if CONFIG_M17LINK_HD_DATA
// HD DATA bursts, for m17hd_data.c. The same task, the same rule: must not block. L is de-whitened (m17hd_llr)
typedef struct {
	// A header that is not a voice call's (b: its 240 bits), or one whose CRC failed (b NULL). Returns the data frames
	// that follow, 0 when none do. After a failed header nothing is followed: half a second of noise holds
	// about one false header word, and a lock on it would cost standard M17 what starts in those 40 ms
	unsigned (*header)(const uint8_t *b, int8_t L[M17HD_PAY_BITS], void *ctx);
	// A frame where a data frame is due; NULL: its symbols are not usable. L may be changed
	void (*frame)(int8_t *L, void *ctx);
	void (*end)(bool eot, void *ctx);	// the burst is over; once after a header that passed
} m17hd_data_hooks_t;
#endif

typedef struct {
	uint32_t headers, header_fail, header_combined;	// CRC passed / failed / passed only with both copies added
	uint32_t late;		// calls identified by a late entry record
	uint32_t record_fail;	// complete records whose CRC failed
	uint32_t unsupported;	// another version, kind or codec: never played
	uint32_t frames, bad;	// voice frames decoded in a call; of them over M17HD_ERRS_MAX
	uint32_t missed;	// frames of a call with no sync where one was due
	uint32_t muted;		// voice frames heard before an identity
	uint32_t refused;	// voice syncs refused outside a call
	uint32_t errs_sum, errs_peak;
	uint32_t last_n;	// the last call's frame count from its last frame, 0xFFFF none seen
	uint32_t ends[5];	// by m17hd_end_t
} m17hd_rx_stats_t;

typedef struct {
	const m17hd_hooks_t *hooks;
	void *ctx;
	m17hd_id_t id;
	bool in_call;		// start was given
	bool open;		// frames are being followed (with or without an identity)
	bool late;
	bool hdr_have;		// hdr_L holds a first copy whose CRC failed
#if CONFIG_M17LINK_HD_DATA
	bool data_open;		// a burst that is not a voice call is being followed
	uint8_t data_left;	// its frames still to come
	const m17hd_data_hooks_t *data;		// NULL: voice only, as without HD DATA
	void *data_ctx;
#endif
	uint8_t next_pos;	// 0..9 the record position the next frame should carry; 0xFF unknown
	uint8_t unknown;	// frames followed without an identity
	uint16_t rec_mask;
	uint8_t rec[(M17HD_RECORD_BITS + 7) / 8];
	int16_t lvl, off;
	uint32_t hdr_t;
	int8_t hdr_L[M17HD_PAY_BITS], L[M17HD_PAY_BITS];
	m17hd_rx_stats_t stats;
	m17hd_work_t work;
} m17hd_rx_t;

void m17hd_rx_init(m17hd_rx_t *rx, const m17hd_hooks_t *hooks, void *ctx);
#if CONFIG_M17LINK_HD_DATA
void m17hd_rx_set_data(m17hd_rx_t *rx, const m17hd_data_hooks_t *hooks, void *ctx);	// after init, before any unit
static inline bool m17hd_rx_open(const m17hd_rx_t *rx) { return rx->open || rx->data_open; }
#else
static inline bool m17hd_rx_open(const m17hd_rx_t *rx) { return rx->open; }
#endif
// One frame of 192 symbols. sync: the word found at its start, 0 when none was found where one was due. True: a frame
// of this mode, the next one follows it; false: not ours (or the call is over): search again
bool m17hd_rx_unit(m17hd_rx_t *rx, uint16_t sync, const int8_t soft[M17HD_FRAME_SYMS], uint32_t t_us);
void m17hd_rx_lost(m17hd_rx_t *rx);	// the signal is gone
void m17hd_rx_reset(m17hd_rx_t *rx);	// a retune: the call ends (M17HD_END_RESET), counters stay

#endif
