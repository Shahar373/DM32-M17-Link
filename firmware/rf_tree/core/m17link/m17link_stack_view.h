// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Debug link view section "m17_stack" (49, overlay 0601, Phase 16.1C): every task's least free stack since start,
// with a schema number, validity flags and warning counters, for the bench toolkit (tools/firmware-validation).
// Read only. It reuses RadioFoundry's task table (core/app/task_stack.c, the "tasks" section): no memory is scanned
// here, no address is reported and nothing is written to flash. docs/phase16-1/RUNTIME_DIAGNOSTICS.md lists the keys.
#ifndef M17LINK_STACK_VIEW_H
#define M17LINK_STACK_VIEW_H

#include <stdbool.h>
#include <stdint.h>
#include "debuglink/dl_fmt.h"
#include "app/task_stack.h"

#ifndef CONFIG_M17LINK_STACK_DIAG
#define CONFIG_M17LINK_STACK_DIAG	0
#endif

#define M17L_STACK_SCHEMA	1u	// bumped when a key changes meaning or goes; new keys keep it
#define M17L_STACK_WARN_BYTES	128u	// a task below this many free bytes counts as a warning (the static margin)

// Counters kept between reads (RAM only, cleared at start)
typedef struct {
	uint32_t reads;		// formatted snapshots since start
	uint32_t warn_reads;	// snapshots in which at least one task was below M17L_STACK_WARN_BYTES
	uint32_t invalid_reads;	// snapshots that could not be trusted whole (no task, untracked tasks, a 0 high-water)
} m17l_stack_stats_t;

// One snapshot's inputs: the task table copy, the heap, the interrupt stack where the platform has one
typedef struct {
	const task_stack_t *ts;
	unsigned n;
	unsigned untracked;
	uint32_t heap_free;
	uint32_t heap_min_free;
	bool irq_known;
	uint32_t irq_free;
	bool stack_margin;	// built with CONFIG_M17LINK_STACK_MARGIN (overlay 0600)
} m17l_stack_input_t;

// Pure: format one snapshot and update the counters (host tested with synthetic tables)
void m17link_stack_view_format(const m17l_stack_input_t *in, m17l_stack_stats_t *st, dl_text_t *t);

#if CONFIG_M17LINK_STACK_DIAG
// The section: takes the snapshot (one task at a time with the scheduler suspended, as the tasks section does)
void m17link_stack_view(dl_text_t *t);
#endif

#endif
