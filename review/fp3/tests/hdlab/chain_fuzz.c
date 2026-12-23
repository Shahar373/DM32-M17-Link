/* SPDX-License-Identifier: MIT */
/* HOST. The laboratory's whole receive chain (modem, framer, M17, HD voice, HD DATA, mailbox, raw port) under ASan and UBSan: real bursts cut,
 * spliced, amplified and damaged at random, while the host port, the mode, the channel and the clock change at random moments.
 * argv: file of int16 samples at 8 kHz, seed, steps. Linked with the branch's own native/hd_pipe.c */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int hd_pipe_open(int, unsigned);
void hd_pipe_close(void), hd_pipe_retune(void), hd_pipe_m17_playing(int), hd_pipe_data(int, uint64_t), hd_pipe_raw_stop(void), hd_pipe_wait(unsigned);
unsigned hd_pipe_run(const int16_t *, unsigned, int16_t *), hd_pipe_info(int), hd_pipe_lab(int), hd_pipe_raw_next(uint8_t *, unsigned);
int hd_pipe_mail(uint8_t *, uint8_t *);
void hd_pipe_raw_feed(const uint8_t *, unsigned);
uint16_t m17kiss_crc16(const uint8_t *, size_t);

static uint32_t x;
static uint32_t r(uint32_t n) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x % n; }

int main(int argc, char **argv)
{
	if (argc < 4) return 2;
	FILE *f = fopen(argv[1], "rb");
	static int16_t s[4000000];
	unsigned n = (unsigned)fread(s, 2, sizeof s / 2, f), mails = 0, raws = 0, bad = 0;
	x = (uint32_t)strtoul(argv[2], 0, 0) | 1u;
	int data = 1;
	hd_pipe_data(1, 22);
	hd_pipe_open(1, 0);
	for (long i = atol(argv[3]); i > 0; i--) {
		switch (r(12)) {
		default: {
			unsigned len = 160 * (1 + r(60)), at = r(n - len);
			int16_t *b = malloc(len * 2), pcm[160 * 61];	/* exact size: ASan sees a sample read too far */
			int g = r(4) ? 64 : (int)r(400);
			for (unsigned k = 0; k < len; k++) {
				int v = s[at + k] * g / 64 + (r(3) ? 0 : (int)r(2001) - 1000);
				b[k] = (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v);
			}
			hd_pipe_run(b, len, pcm);
			free(b);
			break; }
		case 0: hd_pipe_retune(); break;
		case 1: hd_pipe_m17_playing((int)r(2)); break;
		case 2: hd_pipe_wait(r(8) ? r(200) : r(4000000)); break;
		case 3: {
			hd_pipe_close();
			if (r(2)) hd_pipe_data(data = (int)r(2), r(4) ? 22 : 0);
			bad += !hd_pipe_lab(2) || !hd_pipe_info(3) || hd_pipe_info(0) != hd_pipe_info(1);
			hd_pipe_open(r(6) != 0, 0);
			break; }
		case 4: {
			unsigned len = r(4) ? 2 + r(12) : r(300);
			uint8_t *p = malloc(len + 4);
			for (unsigned k = 0; k < len; k++) p[k] = (uint8_t)r(256);
			if (r(2)) { len = 2; p[0] = 6; p[1] = r(8) != 0; }	/* a computer that listens */
			else if (r(4)) { p[0] = (uint8_t)(1 + r(6)); p[1] &= 1; }
			if (r(5)) { uint16_t c = m17kiss_crc16(p, len); p[len] = c >> 8; p[len + 1] = (uint8_t)c; len += 2; }
			hd_pipe_raw_feed(p, len);
			free(p);
			break; }
		case 5: { uint8_t src[6], o[1100]; while (r(3) && hd_pipe_mail(src, o)) mails++; break; }
		case 6: case 7: { unsigned cap = r(3) ? 404 : r(404); uint8_t *o = malloc(cap + 1); while (r(5) && hd_pipe_raw_next(o, cap)) raws++; free(o); break; }
		case 8: if (!r(6)) hd_pipe_raw_stop(); break;
		}
	}
	hd_pipe_close();
	hd_pipe_data(0, 0);
	printf("mails %u raw %u data %d bad %u\n", mails, raws, data, bad);
	return bad != 0;
}
