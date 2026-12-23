// SPDX-License-Identifier: MIT
// The radio's small snprintf and strstr (core/m17link/m17link_libc.c) against the host's C library
#include <stdint.h>
#include <stdio.h>
#include <string.h>

int m17link_snprintf(char *buf, size_t cap, const char *fmt, ...);
char *m17link_strstr(const char *hay, const char *needle);

static int bad;
static unsigned long checks;
static uint32_t rng = 1;
static uint32_t rnd(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }

// Same text, same return value, nothing written past the capacity
#define SAME(cap, ...) do { \
	char a[96], b[96]; \
	memset(a, 0x7E, sizeof a); \
	memset(b, 0x7E, sizeof b); \
	int ra = m17link_snprintf(a, (cap), __VA_ARGS__), rb = snprintf(b, (cap), __VA_ARGS__); \
	checks++; \
	if (ra != rb || memcmp(a, b, sizeof a) != 0) { \
		bad++; \
		printf("%d: '%.90s' (%d), C has '%.90s' (%d)\n", __LINE__, a, ra, b, rb); \
	} \
} while (0)

#pragma GCC diagnostic ignored "-Wformat-nonliteral"
#pragma GCC diagnostic ignored "-Wformat-security"
#pragma GCC diagnostic ignored "-Wformat"
#pragma GCC diagnostic ignored "-Wformat-truncation"

// The radio's code reads a long for %z, which is a size_t there (32 bits each). 64-bit Windows has a 32-bit long: no %z there
#define LENGTHS (sizeof(long) == sizeof(size_t) ? 5u : 4u)

static void random_formats(void)
{
	static const char *const len_i[] = { "", "h", "hh", "l", "z" };
	static const char conv[] = "diuxXcs";
	static const char *const strs[] = { "", "a", "SP5WWP", "a text longer than most fields" };
	for (int i = 0; i < 300000; i++) {
		char f[48];
		int n = sprintf(f, "<%%");
		if (rnd() % 3 == 0)
			f[n++] = '-';
		char c = conv[rnd() % 7u];
		if (rnd() % 3 == 0 && c != 'c' && c != 's')
			f[n++] = '0';
		if (rnd() % 2)
			n += sprintf(f + n, "%u", 1u + rnd() % 30u);
		int star = 0, prec = (int)(rnd() % 14u);
		if (rnd() % 3 == 0 && c != 'c') {
			star = rnd() % 2;
			n += star ? sprintf(f + n, ".*") : sprintf(f + n, ".%d", prec);
		}
		int l = c == 'c' || c == 's' ? 0 : (int)(rnd() % LENGTHS);
		n += sprintf(f + n, "%s%c|%%u%%%%>", len_i[l], c);
		static const uint32_t edge[] = { 0, 1, 9, 10, 255, 32768, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF };
		uint32_t v = rnd() % 3 == 0 ? edge[rnd() % 9u] : rnd() >> (rnd() % 32u);
		size_t cap = rnd() % 4 == 0 ? rnd() % 20u : 96u;
		unsigned after = rnd();
		const char *text = strs[rnd() % 4u];
		long big = (long)(int32_t)v * (rnd() % 2 ? 1 : 65537);
#define GO(x) do { if (star) SAME(cap, f, prec, x, after); else SAME(cap, f, x, after); } while (0)
		if (c == 's')
			GO(text);
		else if (c == 'c')
			GO((int)('A' + v % 26u));
		else if (l >= 3)
			GO(big);
		else
			GO((int)v);
	}
}

static void check_strstr(void)
{
	for (int i = 0; i < 300000; i++) {
		char h[24], n[6];
		unsigned hl = rnd() % 23u, nl = rnd() % 5u;
		for (unsigned k = 0; k < hl; k++)
			h[k] = (char)('a' + rnd() % 3u);
		for (unsigned k = 0; k < nl; k++)
			n[k] = (char)('a' + rnd() % 3u);
		h[hl] = n[nl] = '\0';
		checks++;
		if (m17link_strstr(h, n) != strstr(h, n)) {
			bad++;
			printf("strstr(\"%s\", \"%s\")\n", h, n);
		}
	}
}

int main(void)
{
	SAME(96, "plain");
	SAME(96, "%%%d%s%c", -5, "x", 'y');
	SAME(0, "%u", 12345u);
	SAME(1, "%u", 12345u);
	SAME(5, "%u", 12345u);
	SAME(6, "%u", 12345u);
	SAME(96, "%d %ld", INT32_MIN, (long)INT32_MIN);
	SAME(96, "%.3s|%.0s|%-8s|%8s", "abcdef", "abc", "ab", "cd");
	SAME(96, "%.0d|%.0u|%5.3d|%-5.3d|%05d|%-5dx", 0, 0u, 7, -7, -42, 42);
	char raw[4] = { 'a', 'b', 'c', 'd' };	// not terminated: a precision must bound the read
	SAME(96, "%.4s|%.*s", raw, 3, raw);
	random_formats();
	// a conversion it does not know stops the text there, visibly, and stays in the buffer
	char b[16];
	if (m17link_snprintf(b, sizeof b, "a%fb%d", 1.5, 7) != 3 || strcmp(b, "a%?") != 0 || m17link_snprintf(b, sizeof b, "x%") != 3 ||
	    strcmp(b, "x%?") != 0)
		bad++, printf("unknown conversion: '%s'\n", b);
	check_strstr();
	printf("m17link_libc: %lu checks, %d failed\n", checks, bad);
	return bad != 0;
}
