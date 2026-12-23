// SPDX-License-Identifier: MIT
// Reads qemu's one-line-per-instruction log and prints the instructions between two passes of the marker's address
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int c, char **v)
{
	static char l[4096];
	unsigned long mark = strtoul(v[1], 0, 16), n = 0;
	while (fgets(l, sizeof l, stdin)) {
		char *p = strchr(l, '/');	// Trace 0: host [cs_base/pc/flags/cflags] symbol
		if (!p)
			continue;
		n++;
		if (strtoul(p + 1, 0, 16) == mark) {
			printf("%lu\n", n);
			n = 0;
		}
	}
	return c != 2;
}
