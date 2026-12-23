// SPDX-License-Identifier: MIT
// Reads qemu's one-line-per-instruction log and prints the instructions between two passes of the marker's address, then
// the functions of the longest step after the first
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define N 4096
static struct { char name[48]; unsigned long n, best; } f[N];
static unsigned slot(const char *s)
{
	unsigned h = 5381;
	for (const char *p = s; *p; p++)
		h = h * 33u + (unsigned char)*p;
	for (h %= N; f[h].name[0] && strncmp(f[h].name, s, 47); h = (h + 1u) % N)
		;
	if (!f[h].name[0])
		strncpy(f[h].name, s, 47);
	return h;
}
int main(int c, char **v)
{
	static char l[4096];
	unsigned long mark = strtoul(v[1], 0, 16), n = 0, most = 0, steps = 0;
	while (fgets(l, sizeof l, stdin)) {
		char *p = strchr(l, '/');	// Trace 0: host [cs_base/pc/flags/cflags] symbol
		if (!p)
			continue;
		n++;
		char *q = strrchr(l, ']');
		if (q && q[1] == ' ') {
			q[strcspn(q, "\n")] = 0;
			f[slot(q[2] ? q + 2 : "?")].n++;
		}
		if (strtoul(p + 1, 0, 16) == mark) {
			printf("%lu\n", n);
			int keep = steps++ > 0 && n > most;
			if (keep)
				most = n;
			for (unsigned i = 0; i < N; i++) {
				if (keep)
					f[i].best = f[i].n;
				f[i].n = 0;
			}
			n = 0;
		}
	}
	for (int k = 0; k < 8; k++) {
		unsigned b = 0;
		for (unsigned i = 1; i < N; i++)
			b = f[i].best > f[b].best ? i : b;
		if (f[b].best)
			printf("%s=%lu\n", f[b].name, f[b].best);
		f[b].best = 0;
	}
	return c != 2;
}
