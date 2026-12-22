// SPDX-License-Identifier: MIT
// Codec and FEC cost harness: one operation per build. Method of research/fp21-audio-quality/cost. Nothing here runs on a radio.
//   -DCFG= 0 harness, 1 AMR-NB 4.75, 2 AMR-NB 5.90, 3 Speex NB 5.95, 4 Opus NB 6k, 5 Viterbi K=5, 6 Viterbi K=7 (one 184-step frame);
//   -DENC=1 encode 0 decode; -DFRAMES=n. Codec memory is a bump heap, so its use is known; the stack is painted.
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdlib.h>
#ifndef FRAMES
#define FRAMES 15
#endif
static int16_t pcm[960];
static uint8_t bits[64];
volatile uint32_t sink;
volatile int16_t in_v;
#if CFG == 1 || CFG == 2
#define NB 13
#if ENC
extern void *Encoder_Interface_init(int dtx);
extern int Encoder_Interface_Encode(void *s, int mode, const short *speech, unsigned char *out, int force);
#else
extern void *Decoder_Interface_init(void);
extern void Decoder_Interface_Decode(void *s, const unsigned char *in, short *out, int bfi);
#endif
#elif CFG == 3
#define NB 15
#include <speex/speex.h>
#elif CFG == 4
#define NB 15
#include "opus.h"
#elif CFG == 5 || CFG == 6
// Straightforward soft Viterbi, 8-bit input, 16-bit metrics, one decision bit per state: what the firmware would start from
#define K (CFG == 5 ? 5 : 7)
#define S (1 << (K - 1))
#define T 184
static int8_t soft[2 * T];
static uint32_t dec[T][S / 32 ? S / 32 : 1];
static int16_t m0[S], m1[S];
static uint8_t br[S];
static const uint8_t g[2] = { CFG == 5 ? 0x13 : 0171, CFG == 5 ? 0x1D : 0133 };
static int par(unsigned x) { x ^= x >> 4; x ^= x >> 2; x ^= x >> 1; return x & 1; }
static void vit(uint8_t *out)
{
	int16_t *a = m0, *b = m1;
	for (int i = 0; i < S; i++) a[i] = -16000;
	a[0] = 0;
	for (int t = 0; t < T; t++) {
		int x = soft[2 * t], y = soft[2 * t + 1];
		int16_t bm[4] = { (int16_t)(x + y), (int16_t)(x - y), (int16_t)(y - x), (int16_t)(-x - y) };
		uint32_t d = 0;
		for (int s = 0; s < S / 2; s++) {		// states s and s + S/2 both come from 2s and 2s + 1; the generators' end taps are 1
			int c = bm[br[2 * s]], p = a[2 * s], q = a[2 * s + 1];
			int u0 = p + c, u1 = q - c, v0 = p - c, v1 = q + c;
			b[s] = (int16_t)(u1 > u0 ? u1 : u0);
			b[s + S / 2] = (int16_t)(v1 > v0 ? v1 : v0);
			if (u1 > u0) dec[t][s >> 5] |= 1u << (s & 31); else dec[t][s >> 5] &= ~(1u << (s & 31));
			if (v1 > v0) dec[t][(s + S / 2) >> 5] |= 1u << ((s + S / 2) & 31); else dec[t][(s + S / 2) >> 5] &= ~(1u << ((s + S / 2) & 31));
		}
		(void)d;
		if ((t & 31) == 31) {
			int16_t z = b[0];
			for (int i = 0; i < S; i++) b[i] = (int16_t)(b[i] - z < -16000 ? -16000 : b[i] - z);
		}
		int16_t *w = a; a = b; b = w;
	}
	int s = 0;
	for (int t = T - 1; t >= 0; t--) {
		out[t >> 3] = (uint8_t)(t % 8 == 7 ? 0 : out[t >> 3]);
		out[t >> 3] |= (uint8_t)((s >> (K - 2)) << (7 - (t & 7)));
		s = ((s << 1) & (S - 1)) | (int)(dec[t][s >> 5] >> (s & 31) & 1);
	}
}
#define NB 23
#else
#define NB 8
#endif
#ifdef INPUT_FILES
#include <stdio.h>
static int16_t speech[160 * 700];
static uint8_t stream[64 * 200];
static size_t heap_used;
void *__real_malloc(size_t n);
void *__wrap_malloc(size_t n) { heap_used += n; return __real_malloc(n); }
void *__real_calloc(size_t a, size_t b);
void *__wrap_calloc(size_t a, size_t b) { heap_used += a * b; return __real_calloc(a, b); }
static __attribute__((noinline)) void paint(void) { volatile uint8_t a[60000]; for (unsigned i = 0; i < sizeof a; i++) a[i] = 0xA5; }
static __attribute__((noinline)) unsigned depth(void) { volatile uint8_t a[60000]; unsigned i = 0; while (i < sizeof a && a[i] == 0xA5) i++; return sizeof a - i; }
#endif

int main(int argc, char **argv)
{
	(void)argc; (void)argv;
#ifdef INPUT_FILES
	FILE *f = fopen(argv[1], "rb");
	if (!f || fread(speech, 320, 700, f) < 3 * FRAMES + 3) return 2;
	fclose(f);
	heap_used = 0;
#endif
#if CFG == 1 || CFG == 2
	int mode = CFG == 1 ? 0 : 2;
	(void)mode;
#if ENC
	void *h = Encoder_Interface_init(0);
#else
	void *h = Decoder_Interface_init();
#endif
#elif CFG == 3
	SpeexBits sb;
	speex_bits_init_buffer(&sb, bits, sizeof bits);
	int v = 2, cx = 1;
#if ENC
	void *h = speex_encoder_init(&speex_nb_mode);
	speex_encoder_ctl(h, SPEEX_SET_QUALITY, &v);
	speex_encoder_ctl(h, SPEEX_SET_COMPLEXITY, &cx);
#else
	void *h = speex_decoder_init(&speex_nb_mode);
#endif
	(void)v; (void)cx;
#elif CFG == 4
	int e;
#if ENC
	OpusEncoder *h = opus_encoder_create(8000, 1, OPUS_APPLICATION_VOIP, &e);
	opus_encoder_ctl(h, OPUS_SET_BITRATE(6000));
	opus_encoder_ctl(h, OPUS_SET_COMPLEXITY(0));
#else
	OpusDecoder *h = opus_decoder_create(8000, 1, &e);
#endif
#elif CFG == 5 || CFG == 6
	for (int s = 0; s < S; s++) br[s] = (uint8_t)(par(s & g[0]) << 1 | par(s & g[1]));
#endif
#ifdef INPUT_FILES
	size_t heap = heap_used;
#if !ENC
	f = fopen(argv[2], "rb");
	if (f) { size_t r = fread(stream, 1, sizeof stream, f); (void)r; fclose(f); }
#endif
	paint();
#endif
	for (int i = 0; i < FRAMES; i++) {
#ifdef INPUT_FILES
		for (int k = 0; k < 160; k++) pcm[k] = speech[160 * (i + 40) + k];
		memcpy(bits, stream + NB * i, NB);
#else
		for (int k = 0; k < 160; k++) pcm[k] = in_v;
		for (int k = 0; k < NB; k++) bits[k] = (uint8_t)in_v;
#endif
#if CFG == 1 || CFG == 2
#if ENC
		sink += (uint32_t)Encoder_Interface_Encode(h, mode, pcm, bits, 0);
#else
		Decoder_Interface_Decode(h, bits, pcm, 0);
#endif
#elif CFG == 3
#if ENC
		speex_bits_reset(&sb);
		speex_encode_int(h, pcm, &sb);
#else
		speex_bits_set_bit_buffer(&sb, bits, NB);
		speex_decode_int(h, &sb, pcm);
#endif
#elif CFG == 4
#if ENC
		sink += (uint32_t)opus_encode(h, pcm, 160, bits, NB);
#else
		sink += (uint32_t)opus_decode(h, bits, NB, pcm, 160, 0);
#endif
#elif CFG == 5 || CFG == 6
		for (int k = 0; k < 2 * T; k++) soft[k] = (int8_t)(pcm[k % 160] >> 6);
		vit(bits);
#endif
#ifdef INPUT_FILES
		if (argc > 3) fwrite(bits, 1, NB, stdout);
#endif
		for (int k = 0; k < NB; k++) sink += bits[k];
		sink += (uint32_t)pcm[i % 160];
	}
#ifdef INPUT_FILES
	if (argc <= 3) printf("%u %u\n", (unsigned)heap, depth());
#endif
	return 0;
}
