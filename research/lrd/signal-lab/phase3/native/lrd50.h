// SPDX-License-Identifier: MIT
// LRD at 50 symbols a second: receiver, sender, message codec and transaction, written the way a DM-32UV would need them. RESEARCH CODE, NOT FIRMWARE.
// Integer only, no heap, no 64-bit arithmetic in the sample path, no static state: the caller owns every byte. One task, one block of samples after the other.
//
//   lrd_rx.c    discriminator samples -> events. All of its memory is lrd_t
//   lrd_code.c  known sequences, CRC, tones of a burst and of an answer
//   lrd_msg.c   positions, telemetry, text
//   lrd_link.c  one message there and its answer back: tries, deadlines, repeats, cancelling
#ifndef LRD50_H
#define LRD50_H
#include <stdbool.h>
#include <stdint.h>

// --- the waveform (fixed) ---
#define LRD_REPS 96                     // times a dibit is sent at 4800/s: 20 ms a tone
#define LRD_TONE8 160                   // samples a tone at 8 kHz
#define LRD_TAG 16                      // tones of a tag; it comes twice
#define LRD_CRC 24
#define LRD_ANSWER 144                  // tones of an answer, 2.88 s

// --- sizes (what the comparison of codes changes) ---
#ifndef KMAX
#define KMAX 448                        // information bits of the longest format, CRC included
#endif
#ifndef CONS
#define CONS 9                          // constraint length
#endif
#ifndef RATE
#define RATE 3                          // coded bits an information bit
#endif
#ifndef DEPTH
#define DEPTH 64                        // rows of decisions the decoder keeps
#endif
#ifndef BLOCK
#define BLOCK 16                        // bits it settles at a time
#endif
#ifndef SPAN_HZ
#define SPAN_HZ 1100                    // carrier offsets looked for, each side
#endif
#ifndef REACH_HZ
#define REACH_HZ 120                    // how far the carrier may wander within a burst, each side
#endif
#ifndef STEPS
#define STEPS 80                        // trellis steps a call: a decoding is spread over blocks, so it needs no task of its own
#endif

#ifndef PACK
#define PACK 0                          // 1: before decoding the soft values are brought down to four bits, in place, and the decoder takes the room: no state needs more than the search
#endif

#define TONE_N 80                       // samples a tone inside the receiver, 4 kHz
#define FFT_N 128
#define BINS (2 * (SPAN_HZ * FFT_N / 4000) + 1)
#define EDGE (300 * FFT_N / 4000 + 1)
#define PHASES 24                       // 8 tones x 3 steps a tone
#define FINE 6                          // tracker: steps per 50 Hz
#define HALF ((REACH_HZ * FINE + 49) / 50)
#define OFFS (2 * HALF + 1)
#define SEGS 16                         // parts of a tone, 5 samples each
#define STATES (1 << (CONS - 1))
#define RING 128                        // a tone, and as much as the finest placing of it needs
#define TAPS 15

typedef struct { int16_t re, im; } c16_t;
typedef struct { uint16_t nsym, k; } lrd_format_t;

typedef struct {                        // constants: in flash, but for the calibration of this radio
	uint32_t turn;                  // phase of 1/16 count at 8 kHz, 2^32 a turn
	uint16_t hp;                    // corner of a high-pass to undo, 2^20 * 2 pi f / 8000. 0: none
	uint8_t formats;
	lrd_format_t format[6];
} lrd_par_t;

enum { LRD_OFF, LRD_SEARCH, LRD_DATA, LRD_DECODE, LRD_LISTEN };
enum { LRD_NOTHING, LRD_OPEN, LRD_DONE, LRD_DROPPED, LRD_HEARD, LRD_SILENT };

typedef struct {                        // SEARCH
	uint8_t sum[PHASES][BINS];
	c16_t x[FFT_N];                 // the transform, then the log powers in the same place
	int16_t after[8][4];            // evidence of the eight tones behind the best end
	uint16_t pow[3][BINS];          // strongest of the four tones, log power, sum over about 16 tones: it goes on growing where the evidence is full
	uint16_t best, best_bin;
	int16_t dt, df;                 // fractions of a hop and of a bin, 1/64
	uint32_t best_hop, end_hop;     // where that end is; where the closing word ends, if it was one
	int16_t rep, end;               // evidence since then, 1/16 nat: the word went on; it was followed by a closing word
	uint8_t words, who;
} lrd_finder_t;

typedef struct {                        // LISTEN: is the answer to my message there?
	uint8_t sum[PHASES][BINS];
	c16_t x[FFT_N];
	uint8_t tone[LRD_ANSWER];
	uint32_t skip;                  // samples until it can begin
	int16_t top, need;              // quarter nats
} lrd_answer_t;

typedef struct {                        // DATA
	uint16_t lg[OFFS][4];
	uint16_t p[OFFS];
	int32_t seg[SEGS][2];
	int32_t sig;                    // running signal energy a tone, log2, 1/4096
	int32_t alive;                  // evidence that there is a signal at all, 1/16 nat
} lrd_tracker_t;

typedef struct {                        // DECODE
	int16_t m[STATES];
	uint32_t path[DEPTH][STATES / 32];
	uint16_t at;                    // trellis step
} lrd_decoder_t;

typedef struct {
	const lrd_par_t *par;
	uint32_t phase;
	int32_t held;                   // running sum of the samples, for hp
	int16_t in[8];
	uint8_t fir[16];                // phases, 1/256 turn
	int8_t ring[RING][2];
	uint32_t n;                     // samples at 4 kHz so far
	uint32_t hop, start;            // hops done; first sample of the data, 1/16 samples
	uint32_t f0;                    // carrier, 2^32 a turn of the 4 kHz clock
	int32_t noise;                  // log2 noise energy a tone in the finder's scale, 1/4096
	uint16_t sym, coded, ord;       // tones done; coded bits done; place of the next one
	uint16_t fresh;                 // samples since the last interruption
	uint8_t in_at, fir_at, at, odd, state, fmt;
	uint8_t erased;                 // tones of this burst that were lost with their samples
	union {
		lrd_finder_t f;
		lrd_answer_t a;
#if PACK
		union {
			struct { int8_t soft[RATE * KMAX]; union { lrd_tracker_t t; } u; };
			struct { uint8_t four[(RATE * KMAX + 1) / 2]; lrd_decoder_t dec; };
		} r;
#else
		struct {
			int8_t soft[RATE * KMAX];
			union { lrd_tracker_t t; lrd_decoder_t d; } u;
		} r;
#endif
	} u;
	int8_t tag[LRD_TAG][4];         // evidence of the tag's tones, both copies, quarter nats. This and the bits outlive the union: they are the result
	uint8_t bits[(KMAX + 7) / 8];
} lrd_t;

// --- receiver ---
void lrd_open(lrd_t *d, const lrd_par_t *p);
void lrd_restart(lrd_t *d);             // forget what is being received, search from now
void lrd_cancel(lrd_t *d);              // stop and wipe; lrd_restart begins again
int lrd_block(lrd_t *d, const int16_t *x, unsigned n);      // up to 256 samples -> one event
int lrd_gap(lrd_t *d, int32_t lost);    // `lost` samples of 8 kHz are missing here; < 0: unknown how many
void lrd_listen(lrd_t *d, uint32_t pair, uint8_t msg, uint32_t skip);      // the answer can begin `skip` samples from now, or up to 0.16 s later
void lrd_wait(lrd_t *d, const uint8_t *tones, uint32_t skip);   // the same with the answer's tones already made: no stack for making them
unsigned lrd_sizes(int what);

// --- known sequences, CRC, sending ---
void lrd_sequence(const char *what, uint32_t a, int32_t b, int32_t c, uint8_t *tone, unsigned n);
#define TAG_SURE 12                     // margin of lrd_tag_find from which the number is believed, quarter nats
unsigned lrd_tag_of(uint32_t pair, uint8_t msg, unsigned version);
int lrd_tag_find(const lrd_t *d, uint32_t pair, unsigned number, uint8_t *msg);     // message number behind the tag, its lowest 5 bits being known. -> margin, 1/4 nat
uint32_t lrd_crc(const uint8_t *b, unsigned nbits);
bool lrd_unseal(const uint8_t *b, unsigned k, uint32_t pair);
void lrd_seal(uint8_t *b, unsigned k, uint32_t pair);       // writes the last 24 of k bits
extern const uint8_t LRD_WORD[8], LRD_LAST[6][8];

typedef struct {                        // a burst going out: no buffer but the message itself
	uint8_t bits[(KMAX + 7) / 8];
	uint8_t tag[LRD_TAG];
	uint16_t nsym, k, i, coded, ord;
	uint8_t fmt;
} lrd_tx_t;
void lrd_tx_open(lrd_tx_t *t, const lrd_par_t *p, unsigned fmt, const uint8_t *sealed, uint32_t pair, uint8_t msg);
int lrd_tx_tone(lrd_tx_t *t);           // the next tone, 0..3; -1: over
uint16_t lrd_next_place(unsigned j, unsigned n);

// --- messages ---
enum { LRD_GPS, LRD_MANUAL, LRD_NOFIX, LRD_TEXT };
typedef struct {
	uint8_t kind, urgent, number;
	int32_t lat, lon;               // 1e-7 degrees
	int16_t alt;                    // m; -32768: unknown
	uint8_t battery;                // percent; 255: unknown
	uint8_t age;                    // class; 7: unknown
} lrd_pos_t;
void lrd_pos_put(const lrd_pos_t *p, uint8_t b[9]);
bool lrd_pos_get(const uint8_t *b, lrd_pos_t *p);
unsigned lrd_get(const uint8_t *b, unsigned at, unsigned n);
void lrd_put(uint8_t *b, unsigned at, unsigned n, uint32_t v);

typedef struct {                        // the text of a received message, a character at a time: no buffer for the whole
	const uint8_t *bits;
	uint32_t lo, hi, v;
	uint16_t at, end, left;         // next bit, number of bits; bytes left of a plain text
	uint8_t hist[2], nh, plain;
} lrd_text_t;
void lrd_text_open(lrd_text_t *t, const uint8_t *bits, unsigned nbits);     // bits from the message's head on
int32_t lrd_text_next(lrd_text_t *t);   // code point (or byte of a plain text), 0 at the end, -1 not a text
int lrd_text_put(const char *utf8, unsigned number, bool urgent, uint8_t *bits, unsigned nbits);        // -> bits used, -1 too long

// --- one message there, its answer back ---
enum { LRD_DELIVERED = 1, LRD_CONFIRMED, LRD_UNKNOWN, LRD_NOT_SENT };
enum { LRD_ACT_NONE, LRD_ACT_NORMAL, LRD_ACT_BURST, LRD_ACT_ANSWER, LRD_ACT_RESTORE };
#define LRD_SEEN 8
typedef struct {
	struct { uint32_t key, crc; } seen[LRD_SEEN];   // pair and number; checksum of the content, top bit: the number is sure. Newest last. Repeats are answered again and shown once
	uint32_t pair, deadline, until; // ms
	uint8_t state, msg, result, fmt, on_air;        // on_air: something of this message may have been sent
} lrd_link_t;
enum { LL_IDLE, LL_NORMAL, LL_KEYED, LL_WAIT, LL_ANSWERING };
void lrd_link_init(lrd_link_t *l);
int lrd_link_send(lrd_link_t *l, uint32_t now, uint32_t pair, uint8_t msg, unsigned fmt, uint32_t deadline_ms, bool normal_first);
int lrd_link_normal(lrd_link_t *l, uint32_t now, bool confirmed, bool on_air, uint32_t burst_ms);
int lrd_link_burst_over(lrd_link_t *l, uint32_t now, bool whole);
int lrd_link_event(lrd_link_t *l, uint32_t now, int event);
int lrd_link_cancel(lrd_link_t *l, uint32_t now);
int lrd_link_tick(lrd_link_t *l, uint32_t now);
bool lrd_link_received(lrd_link_t *l, uint32_t pair, uint8_t msg, uint32_t crc, bool sure);     // true: new, show it. crc: lrd_crc of its bits, the seal left out
#endif
