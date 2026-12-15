// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Debug link view section "m17_stack" (overlay 0601): see m17link_stack_view.h. One reply holds the whole section
// (16 tasks at most, 908 bytes at the widest values, under DL_REPLY_MAX). Per-task keys are stk.<name>, as the
// tasks_cpu section uses tcpu.<name>, so that sixteen of them fit one reply
#include "config.h"
#include "m17link/m17link_stack_view.h"

// The image's stack sizes come from overlay 0600 when this is 1 (the toolkit then expects its sizes)
#if defined(M17LINK_HEAP_EXTRA) && M17LINK_HEAP_EXTRA > 0
#define STACK_MARGIN_BUILT	true
#else
#define STACK_MARGIN_BUILT	false
#endif

// A task name as a key, as the tasks section writes it: letters, digits and '_'; anything else becomes '_'
static void key_name(char *out, const char *name)
{
	unsigned k = 0;

	for (; name[k] != '\0' && k < TASK_STACK_NAME_LEN; k++) {
		char c = name[k];
		int ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
		out[k] = ok ? c : '_';
	}
	if (k == 0)
		out[k++] = '_';
	out[k] = '\0';
}

void m17link_stack_view_format(const m17l_stack_input_t *in, m17l_stack_stats_t *st, dl_text_t *t)
{
	char key[TASK_STACK_NAME_LEN + 1];
	unsigned n = in->ts != NULL ? in->n : 0, least = 0, warn = 0, zero = 0;

	if (n > TASK_STACK_MAX)
		n = TASK_STACK_MAX;	// never read past the table the caller owns
	for (unsigned i = 0; i < n; i++) {
		if (in->ts[i].free_bytes < in->ts[least].free_bytes)
			least = i;
		warn += in->ts[i].free_bytes < M17L_STACK_WARN_BYTES;
		zero += in->ts[i].free_bytes == 0;	// the fill pattern is gone: overflowed, or never measured
	}
	bool valid = n > 0 && in->untracked == 0 && zero == 0;

	st->reads++;
	st->warn_reads += warn > 0;
	st->invalid_reads += !valid;
	dl_text(t, "m17_stack.built=1\nm17_stack.schema=%u\nm17_stack.units=bytes\nm17_stack.valid=%u\n"
		"m17_stack.count=%u\nm17_stack.untracked=%u\nm17_stack.zero=%u\n", M17L_STACK_SCHEMA, valid ? 1u : 0u, n,
		in->untracked, zero);
	dl_text(t, "m17_stack.warn_below=%u\nm17_stack.warn_tasks=%u\nm17_stack.reads=%lu\nm17_stack.warn_reads=%lu\n"
		"m17_stack.invalid_reads=%lu\nm17_stack.margin_build=%u\n", M17L_STACK_WARN_BYTES, warn,
		(unsigned long)st->reads, (unsigned long)st->warn_reads, (unsigned long)st->invalid_reads,
		in->stack_margin ? 1u : 0u);
	if (n > 0) {
		key_name(key, in->ts[least].name);
		dl_text(t, "m17_stack.min_free=%lu\nm17_stack.min_task=%s\n", (unsigned long)in->ts[least].free_bytes, key);
	}
	for (unsigned i = 0; i < n; i++) {
		key_name(key, in->ts[i].name);
		dl_text(t, "stk.%s=%lu\n", key, (unsigned long)in->ts[i].free_bytes);
	}
	dl_text(t, "m17_stack.heap_free=%lu\nm17_stack.heap_min_free=%lu\n", (unsigned long)in->heap_free,
		(unsigned long)in->heap_min_free);
	if (in->irq_known)
		dl_text(t, "m17_stack.irq_free=%lu\n", (unsigned long)in->irq_free);
}

#if CONFIG_M17LINK_STACK_DIAG
static m17l_stack_stats_t stats;	// the debug link's readers (host link, HTTP) all run on the host task

void m17link_stack_view(dl_text_t *t)
{
	task_stack_t ts[TASK_STACK_MAX];	// 320 bytes on the host task, as the tasks section
	m17l_stack_input_t in = { .ts = ts, .stack_margin = STACK_MARGIN_BUILT };

	in.n = task_stack_snapshot(ts, TASK_STACK_MAX, &in.untracked);
	task_stack_heap(&in.heap_free, &in.heap_min_free);
	in.irq_known = task_stack_irq(&in.irq_free);
	m17link_stack_view_format(&in, &stats, t);
}
#endif
