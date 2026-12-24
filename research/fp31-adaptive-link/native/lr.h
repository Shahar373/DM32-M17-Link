/* SPDX-License-Identifier: MIT */
/* The candidate long-range voice frame and the direction controller as a radio would run them: portable C, integers only, no allocation, no
 * static state. HOST research (session S5): it is in no firmware tree. The codec itself (MBE 2400) is not here. */
#ifndef ALINK_LR_H
#define ALINK_LR_H
#include <stdbool.h>
#include <stdint.h>

#define LR_SYMS		184u
#define LR_BITS		368u
#define LR_STEPS	124u	/* 16 metadata + 96 voice + 6 CRC + 6 tail; an HD voice frame has 183 */
#define LR_VOICE_BYTES	12u	/* two codec frames of 48 parameter bits */

typedef struct {
	uint32_t dec[LR_STEPS][2];
	uint16_t m[2][64];
	int8_t y[LR_BITS];
} lr_work_t;

/* soft: 184 payload symbols, offset removed, +3 = 96. Returns the channel bits off the path (0..368), or -1 when the CRC-6 fails.
 * *off gets that count also for a rejected frame: the controller lives on it */
int lr_decode(lr_work_t *w, const int8_t soft[LR_SYMS], uint16_t *sig, uint8_t voice[LR_VOICE_BYTES], uint16_t *off);
/* dibits as M17: 0 = +1, 1 = +3, 2 = -1, 3 = -3 */
void lr_encode(uint16_t sig, const uint8_t voice[LR_VOICE_BYTES], uint8_t dibits[LR_SYMS]);

/* ---- architecture B: each direction follows its own receiver. alink/policy.py is the reference; tests compare the two ---- */
enum { LK_LR = 0, LK_HD = 1 };
typedef struct {
	uint8_t want, good, seq;	/* what we ask for the peer's direction; clean turns in a row; number of our report */
	uint8_t asked;			/* what the peer asked for ours */
	bool heard, valid, moved;
	uint32_t t_heard, t_moved, t_asked;	/* ms */
} lk_t;
#define LK_STALE_MS	45000u
#define LK_DWELL_MS	10000u
#define LK_UP_TURNS	2u
#define LK_AGE_MS	15000u
void lk_init(lk_t *k);
/* A turn of the peer's has ended. frames: those between the first and the last one heard. hd_lost: how many of them HD would have lost, summed
 * in 1/256 from a table over the channel error count. holes: header missed, end missed, or 200 ms without a frame */
void lk_heard(lk_t *k, uint32_t frames, uint32_t hd_lost, bool holes, uint32_t now_ms);
/* The 12-bit report for our next transmission: wanted mode 2 | versions understood 3 | number 2 | age of the evidence in 15 s 2 | CRC-3. 0: nothing fresh */
uint16_t lk_say(const lk_t *k, uint32_t now_ms);
bool lk_take(lk_t *k, uint16_t word, uint32_t now_ms);	/* false: damaged or impossible, and nothing changes */
uint8_t lk_choose(const lk_t *k, uint32_t now_ms);	/* at PTT, kept to the end of the transmission */
#endif
