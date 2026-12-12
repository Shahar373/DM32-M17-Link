// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// c2fx (the DM32 firmware's Codec 2 3200 codec) as a file filter, for the voice quality harness.
//   c2fx_tool enc  in.s16 out.c2      160 int16 samples (8 kHz, native endian) -> 8 bytes, encoder delay kept
//   c2fx_tool dec  in.c2  out.s16     8 bytes -> 160 samples; a frame of 8 x 0xFF bytes... is just a frame. Lost
//                                     frames are given as a separate mask file: c2fx_tool dec in.c2 out.s16 [lost.u8]
// The decoder is flushed at the end, as the firmware does at the end of a call.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "c2fx.h"

static c2fx_scratch_t scratch;
static c2fx_enc_t enc;
static c2fx_dec_t dec;

int main(int argc, char **argv)
{
	if (argc < 4) {
		fprintf(stderr, "usage: %s enc|dec in out [lost-mask]\n", argv[0]);
		return 2;
	}
	FILE *in = fopen(argv[2], "rb"), *out = fopen(argv[3], "wb"), *lost = argc > 4 ? fopen(argv[4], "rb") : NULL;
	if (!in || !out || (argc > 4 && !lost)) {
		perror("open");
		return 1;
	}
	int16_t pcm[C2FX_FRAME_LEN];
	uint8_t bits[C2FX_BITS_BYTES];
	unsigned frames = 0;

	if (!strcmp(argv[1], "enc")) {
		c2fx_enc_init(&enc);
		size_t n;
		while ((n = fread(pcm, sizeof pcm[0], C2FX_FRAME_LEN, in)) > 0) {
			if (n < C2FX_FRAME_LEN)
				memset(pcm + n, 0, (C2FX_FRAME_LEN - n) * sizeof pcm[0]);
			c2fx_encode(&enc, pcm, bits, &scratch);
			fwrite(bits, 1, sizeof bits, out);
			frames++;
		}
		memset(pcm, 0, sizeof pcm);	// the frame still inside the encoder (c2fx.h)
		c2fx_encode(&enc, pcm, bits, &scratch);
		fwrite(bits, 1, sizeof bits, out);
	} else if (!strcmp(argv[1], "dec")) {
		c2fx_dec_init(&dec);
		while (fread(bits, 1, sizeof bits, in) == sizeof bits) {
			int l = lost ? fgetc(lost) : 0;
			c2fx_decode(&dec, l > 0 ? NULL : bits, pcm, &scratch);
			fwrite(pcm, sizeof pcm[0], C2FX_FRAME_LEN, out);
			frames++;
		}
		c2fx_dec_flush(&dec, pcm);
		fwrite(pcm, sizeof pcm[0], C2FX_FRAME_LEN / 2, out);
	} else {
		fprintf(stderr, "unknown mode %s\n", argv[1]);
		return 2;
	}
	fprintf(stderr, "c2fx %s %s: %u frames\n", c2fx_version(), argv[1], frames);
	return 0;
}
