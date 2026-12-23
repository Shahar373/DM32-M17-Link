// SPDX-License-Identifier: MIT
// DM32-M17-Link research: the HD receiver's counters and times in the debug link's m17_rx section, read only
#include "config.h"
#if CONFIG_M17LINK_HD_RX && CONFIG_DEBUGLINK	// the whole file
#include "m17hd_view.h"

#include <stddef.h>

#include "board.h"
#include "m17hd_air.h"
#include "m17hd_bench.h"
#include "m17hd_voice.h"
#if CONFIG_M17LINK_HD_DATA
#include "m17hd_data.h"
#include "m17hd_raw.h"
#endif
#if CONFIG_M17LINK_HD_SELF
#include "m17hd_self.h"
#endif

static void time_line(dl_text_t *t, const char *name, const m17hd_time_t *v)
{
	dl_text(t, "hd.%s_n=%u\nhd.%s_us=%u,%u\n", name, (unsigned)v->n, name, (unsigned)(v->avg16 / 16u), (unsigned)v->max);
}

void m17hd_view(dl_text_t *t)
{
	const m17hd_rx_t *rx = m17hd_air_rx();
	const m17hd_voice_stats_t *v = m17hd_voice_stats();
	const m17hd_air_times_t *a = m17hd_air_times();

	if (rx != NULL) {
		const m17hd_rx_stats_t *s = &rx->stats;

		dl_text(t, "hd.call=%u\nhd.hdr=%u,%u,%u\nhd.late=%u\nhd.rec_bad=%u\nhd.unsup=%u\n",
			rx->in_call ? (rx->late ? 2u : 1u) : 0u, (unsigned)s->headers, (unsigned)s->header_combined,
			(unsigned)s->header_fail, (unsigned)s->late, (unsigned)s->record_fail, (unsigned)s->unsupported);
		dl_text(t, "hd.frames=%u\nhd.bad=%u\nhd.missed=%u\nhd.muted=%u\nhd.refused=%u\nhd.errs=%u,%u\nhd.last_n=%u\n",
			(unsigned)s->frames, (unsigned)s->bad, (unsigned)s->missed, (unsigned)s->muted,
			(unsigned)s->refused, (unsigned)s->errs_sum, (unsigned)s->errs_peak, (unsigned)s->last_n);
		dl_text(t, "hd.ends=%u,%u,%u,%u,%u\n", (unsigned)s->ends[0], (unsigned)s->ends[1], (unsigned)s->ends[2],
			(unsigned)s->ends[3], (unsigned)s->ends[4]);
	}
	time_line(t, "hdr", &a->header);
	time_line(t, "frm", &a->voice);
	time_line(t, "dec", &v->decode);
	dl_text(t, "hd.frm_late=%u\nhd.dec_late=%u\nhd.calls=%u\nhd.played=%u\nhd.concealed=%u\nhd.underruns=%u\n"
		"hd.dropped=%u\nhd.busy=%u\n", (unsigned)a->late, (unsigned)v->late, (unsigned)v->calls, (unsigned)v->frames,
		(unsigned)v->concealed, (unsigned)v->underruns, (unsigned)v->dropped, (unsigned)v->busy);

	uint32_t work = 0, span = 0;

	if (board.air != NULL && board.air->rx_load != NULL && board.air->rx_load(&work, &span))
		dl_text(t, "hd.modem_us=%u,%u\n", (unsigned)work, (unsigned)span);
#if CONFIG_M17LINK_HD_BENCH
	const m17hd_bench_t *b = &m17hd_bench;

	dl_text(t, "hdb.done=%u\nhdb.cpms=%u\nhdb.enc=%u,%u\nhdb.dec=%u,%u\nhdb.vit=%u,%u\nhdb.vit_ok=%u\n"
		"hdb.bits_crc=%08x\nhdb.pcm_crc=%08x\nhdb.stack=%u\n", b->done, (unsigned)b->cycles_per_ms,
		(unsigned)b->enc_mean, (unsigned)b->enc_max, (unsigned)b->dec_mean, (unsigned)b->dec_max,
		(unsigned)b->vit_mean, (unsigned)b->vit_max, b->vit_ok, (unsigned)b->bits_crc, (unsigned)b->pcm_crc,
		(unsigned)b->stack_free);
#endif
#if CONFIG_M17LINK_HD_DATA
	const m17hd_data_stats_t *d = m17hd_data_stats();
	const m17hd_raw_stats_t *r = m17hd_raw_stats();

	dl_text(t, "hdd.bursts=%u\nhdd.others=%u\nhdd.hdr_bad=%u\nhdd.frames=%u\nhdd.objects=%u,%u,%u,%u\nhdd.full=%u\n"
		"hdd.withheld=%u\n", (unsigned)d->bursts, (unsigned)d->others, (unsigned)d->header_fail, (unsigned)d->frames,
		(unsigned)d->delivered, (unsigned)d->repeats, (unsigned)d->damaged, (unsigned)d->refused, (unsigned)d->full,
		(unsigned)d->withheld);
	dl_text(t, "hdraw.on=%u\nhdraw.in=%u,%u\nhdraw.tx_refused=%u\nhdraw.out=%u\nhdraw.dropped=%u\n", r->on, (unsigned)r->in,
		(unsigned)r->bad, (unsigned)r->refused, (unsigned)r->out, (unsigned)d->raw_dropped);
#endif
#if CONFIG_M17LINK_HD_SELF
	const m17hd_self_t *s = m17hd_self();

	dl_text(t, "hdt.done=%u\nhdt.pass=%u\nhdt.enc_us=%u,%u\nhdt.dec_us=%u,%u\nhdt.voice_us=%u,%u\nhdt.data_us=%u,%u\n"
		"hdt.crc=%08x,%08x\nhdt.stack=%u\n", s->done, s->pass, (unsigned)s->enc_mean_us, (unsigned)s->enc_us,
		(unsigned)s->dec_mean_us, (unsigned)s->dec_us, (unsigned)s->voice_mean_us, (unsigned)s->voice_us,
		(unsigned)s->data_mean_us, (unsigned)s->data_us, (unsigned)s->bits_crc, (unsigned)s->pcm_crc, (unsigned)s->stack_free);
#endif
}
#endif
