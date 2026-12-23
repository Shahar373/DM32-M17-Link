/* SPDX-License-Identifier: MIT */
/* The radio's small snprintf/strstr against glibc on a 32-bit little-endian machine (int, long, size_t and pointers of 4 bytes, as on the DM-32). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int m17link_snprintf(char *, size_t, const char *, ...);
char *m17link_strstr(const char *, const char *);
_Static_assert(sizeof(long) == 4 && sizeof(size_t) == 4 && sizeof(void *) == 4, "not the radio's data model");

static uint32_t x;
static uint32_t r(void) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; }

int main(int argc, char **argv)
{
	unsigned long n = argc > 2 ? strtoul(argv[2], 0, 0) : 100000, bad = 0;
	x = argc > 1 ? strtoul(argv[1], 0, 0) | 1u : 1;
	static const char *const len[] = { "", "l", "h", "hh", "z" }, *const str[] = { "", "4X1ABC", "בדרך", "a much longer text than any field of the radio" };
	for (unsigned long i = 0; i < n; i++) {
		char f[64], a[80], b[80];
		int p = 0, kind[3];
		uint32_t v[3];
		for (int k = 0; k < 3; k++) {			/* three conversions in a row: a wrong argument size shows in the next */
			static const char conv[] = "duxXics%";
			char c = conv[r() % 8u];
			f[p++] = '%';
			kind[k] = 0;
			if (c == '%') { f[p++] = c; kind[k] = -1; continue; }
			if (r() % 4 == 0) f[p++] = '-';
			else if (r() % 3 == 0 && c != 's' && c != 'c') f[p++] = '0';
			if (r() % 2) p += sprintf(f + p, "%u", 1 + r() % 12);
			if (r() % 3 == 0 && c != 'c') p += sprintf(f + p, ".%u", r() % 12);
			if (c == 's') kind[k] = 1;
			else if (c != 'c') p += sprintf(f + p, "%s", len[r() % 5]);
			f[p++] = c;
			f[p++] = "|, :"[r() % 4];
		}
		f[p] = 0;
		uint32_t arg[3] = { 0, 0, 0 };
		int m = 0;
		for (int k = 0; k < 3; k++) {
			static const uint32_t edge[] = { 0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0xFFFF8000 };
			v[k] = r() % 3 ? r() >> r() % 32 : edge[r() % 6];
			if (kind[k] == 1) arg[m++] = (uint32_t)(uintptr_t)str[r() % 4];
			else if (kind[k] == 0) arg[m++] = v[k];
		}
		size_t cap = r() % 3 ? sizeof a : r() % 24;
		memset(a, 0x55, sizeof a);
		memset(b, 0x55, sizeof b);
		int ra = m17link_snprintf(a, cap, f, arg[0], arg[1], arg[2]), rb = snprintf(b, cap, f, arg[0], arg[1], arg[2]);
		if (ra != rb || memcmp(a, b, sizeof a)) {
			if (bad++ < 5) printf("format '%s' cap %u: '%.70s' (%d) / '%.70s' (%d)\n", f, (unsigned)cap, a, ra, b, rb);
		}
		char h[20], q[5];
		unsigned hn = r() % 19, qn = r() % 5;
		for (unsigned k = 0; k < hn; k++) h[k] = "ab"[r() % 2];
		for (unsigned k = 0; k < qn; k++) q[k] = "ab"[r() % 2];
		h[hn] = q[qn] = 0;
		bad += m17link_strstr(h, q) != strstr(h, q);
	}
	printf("%lu bad of %lu\n", bad, n);
	return bad != 0;
}
