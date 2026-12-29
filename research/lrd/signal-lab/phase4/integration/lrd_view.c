// SPDX-License-Identifier: MIT
// The time counters of lrd_port.h as text, in the debug link's existing section m17_rx (a line of m17hd_view.c calls this). Read only. RESEARCH CODE, never flashed.
// Only in a build with LRD_TIMES. experiments/lrd_times.py reads two of these replies and says what the load was between them. About 510 bytes at the widest values
#include "lrd_port.h"
#if LRD_TIMES
#include "debuglink/dl_fmt.h"

void lrd_port_view(dl_text_t *t)
{
	const lrd_port_stats_t *q = lrd_port_stats();
	static const char *const name[] = { "off", "search", "data", "decode" };

	dl_text(t, "lrd.blocks=%u,%u,%u,%u\nlrd.bursts=%u,%u,%u,%u\n", (unsigned)q->blocks, (unsigned)q->rested, (unsigned)q->gaps, (unsigned)q->blind, q->opened, q->done, q->dropped, q->missed);
	for (unsigned i = 0; i < 4; i++)
		dl_text(t, "lrd.%s_us=%u,%u,%u\n", name[i], (unsigned)q->t[i].n, (unsigned)q->t[i].sum_us, (unsigned)q->t[i].max_us);
	dl_text(t, "lrd.both_us=%u,%u\nlrd.hist=", (unsigned)q->both_us, (unsigned)q->both_max_us);
	for (unsigned i = 0; i < 32; i++)
		dl_text(t, i ? ",%u" : "%u", q->hist[i]);
	dl_text(t, "\n");
}
#endif
