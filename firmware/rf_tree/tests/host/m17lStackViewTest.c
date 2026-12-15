// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Phase 16.1C: the m17_stack view section's formatter (core/m17link/m17link_stack_view.c) on synthetic task tables.
// Host only: no RTOS, no radio. It checks the schema and units keys, validity (empty table, untracked tasks, a
// high-water of 0), the warning threshold at its boundary, the counters across reads, the key spelling of names with
// spaces, that a table longer than TASK_STACK_MAX is never read past its end, and that a full reply keeps whole lines.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "m17link/m17link_stack_view.h"

static int failures, checks;
#define CHECK(c) do { checks++; if (!(c)) { failures++; fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #c); } } while (0)

static char buf[1024];

static const char *fmt(const m17l_stack_input_t *in, m17l_stack_stats_t *st, size_t cap)
{
	dl_text_t t;

	memset(buf, 0, sizeof buf);
	dl_text_init(&t, buf, cap);
	m17link_stack_view_format(in, st, &t);
	buf[t.len < sizeof buf ? t.len : sizeof buf - 1] = '\0';
	return buf;
}

static int has(const char *text, const char *line)
{
	char want[128];

	snprintf(want, sizeof want, "%s\n", line);
	return strstr(text, want) != NULL;
}

static task_stack_t row(const char *name, uint32_t free_bytes)
{
	task_stack_t r;

	memset(&r, 0, sizeof r);
	strncpy(r.name, name, TASK_STACK_NAME_LEN);
	r.free_bytes = free_bytes;
	return r;
}

int main(void)
{
	m17l_stack_stats_t st = { 0 };
	task_stack_t ts[TASK_STACK_MAX + 4];

	// A table as the radio has it (the static Phase 16.1 worst cases as values): valid, no warning
	ts[0] = row("start", 696); ts[1] = row("ui", 640); ts[2] = row("dmrrf", 436); ts[3] = row("Tmr Svc", 532);
	ts[4] = row("IDLE", 129);
	m17l_stack_input_t in = { .ts = ts, .n = 5, .heap_free = 4100, .heap_min_free = 3900, .irq_known = true,
				  .irq_free = 1496, .stack_margin = true };
	const char *s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "m17_stack.built=1"));
	CHECK(has(s, "m17_stack.schema=1"));
	CHECK(has(s, "m17_stack.units=bytes"));
	CHECK(has(s, "m17_stack.valid=1"));
	CHECK(has(s, "m17_stack.count=5"));
	CHECK(has(s, "m17_stack.warn_tasks=0"));
	CHECK(has(s, "m17_stack.min_free=129"));
	CHECK(has(s, "m17_stack.min_task=IDLE"));
	CHECK(has(s, "stk.Tmr_Svc=532"));	// a space becomes '_', as in the tasks section
	CHECK(has(s, "m17_stack.heap_min_free=3900"));
	CHECK(has(s, "m17_stack.irq_free=1496"));
	CHECK(has(s, "m17_stack.margin_build=1"));
	CHECK(has(s, "m17_stack.reads=1") && has(s, "m17_stack.warn_reads=0") && has(s, "m17_stack.invalid_reads=0"));

	// The warning boundary: 128 free is not a warning, 127 is
	ts[4] = row("IDLE", M17L_STACK_WARN_BYTES);
	s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "m17_stack.warn_tasks=0") && has(s, "m17_stack.warn_reads=0"));
	ts[4] = row("IDLE", M17L_STACK_WARN_BYTES - 1);
	s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "m17_stack.warn_tasks=1") && has(s, "m17_stack.warn_reads=1") && has(s, "m17_stack.reads=3"));
	CHECK(has(s, "m17_stack.valid=1"));		// low is still a valid measurement

	// A high-water of 0: the fill pattern was overwritten to the end. Invalid, counted, and still shown
	ts[4] = row("IDLE", 0);
	s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "m17_stack.valid=0") && has(s, "m17_stack.zero=1") && has(s, "m17_stack.invalid_reads=1"));
	CHECK(has(s, "stk.IDLE=0") && has(s, "m17_stack.min_task=IDLE"));
	ts[4] = row("IDLE", 129);

	// Tasks the table could not hold: the snapshot is incomplete
	in.untracked = 2;
	s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "m17_stack.valid=0") && has(s, "m17_stack.untracked=2") && has(s, "m17_stack.invalid_reads=2"));
	in.untracked = 0;

	// Empty table, and a NULL table: invalid, no min keys, no task lines, no crash
	in.n = 0;
	s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "m17_stack.valid=0") && has(s, "m17_stack.count=0") && strstr(s, "m17_stack.min_free=") == NULL);
	in.ts = NULL; in.n = 5;
	s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "m17_stack.count=0") && strstr(s, "stk.") == NULL);
	in.ts = ts;

	// An empty name becomes '_'; a 12-character name is kept whole
	ts[0] = row("", 700); ts[1] = row("abcdefghijkl", 701);
	in.n = 2;
	s = fmt(&in, &st, sizeof buf);
	CHECK(has(s, "stk._=700") && has(s, "stk.abcdefghijkl=701"));

	// A count past the table's size is clamped: rows past TASK_STACK_MAX are never read
	for (unsigned i = 0; i < TASK_STACK_MAX + 4; i++)
		ts[i] = row(i < TASK_STACK_MAX ? "t" : "past", i < TASK_STACK_MAX ? 900 : 1);
	in.n = TASK_STACK_MAX + 4;
	s = fmt(&in, &st, sizeof buf);
	CHECK(strstr(s, "stk.past") == NULL && has(s, "m17_stack.min_free=900"));
	char want[40];
	snprintf(want, sizeof want, "m17_stack.count=%u", (unsigned)TASK_STACK_MAX);
	CHECK(has(s, want));

	// Sixteen tasks with the longest names and widest values fit one reply (DL_REPLY_MAX 1024 less the status)
	for (unsigned i = 0; i < TASK_STACK_MAX; i++) {
		char n[16];
		snprintf(n, sizeof n, "task%08u", i);
		ts[i] = row(n, 4294967295u);
	}
	in.n = TASK_STACK_MAX; in.heap_free = in.heap_min_free = in.irq_free = 4294967295u;
	st.reads = st.warn_reads = st.invalid_reads = 4000000000u;
	dl_text_t t;
	dl_text_init(&t, buf, 1023);
	m17link_stack_view_format(&in, &st, &t);
	CHECK(!t.full);
	printf("widest m17_stack reply: %u bytes\n", (unsigned)t.len);

	// A short buffer: the record is cut at a whole line, never mid-key
	s = fmt(&in, &st, 200);
	CHECK(strlen(s) > 0 && s[strlen(s) - 1] == '\n');

	printf("m17lStackViewTest: %d checks, %d failures\n", checks, failures);
	return failures ? 1 : 0;
}
