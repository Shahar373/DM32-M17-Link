// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2 persistent preferences: what is read at the start and when a change is written (m17link_prefs.h)
#include "m17link/m17link_prefs.h"
#if CONFIG_M17LINK_PREFS
#include <string.h>

static struct {
	bool loaded, writable;
	uint8_t stored_n, seen_n;	// stored: what the flash holds (or the values in force when it holds none)
	uint32_t since_ms;
	uint8_t stored[M17L_SET_MAX_BYTES], seen[M17L_SET_MAX_BYTES];
} pf;

void m17l_prefs_reset(void)
{
	memset(&pf, 0, sizeof pf);
}

// The record of the values in force now
static __attribute__((noinline)) uint8_t capture(const m17l_apps_t *a, uint8_t out[M17L_SET_MAX_BYTES])
{
	m17l_set_t s;
	m17l_set_defaults(&s);
	s.ask_receipt = a->msgr.set.ask_receipt;
	s.via = a->msgr.set.via;
	m17a_prefs_get(&s);
#if CONFIG_M17LINK_RC23
	s.report = a->rc23.dry.pol.cfg;		// its sharing mode is not encoded
#endif
	return (uint8_t)m17l_set_encode(&s, M17L_SET_VERSION, out, M17L_SET_MAX_BYTES);
}

static __attribute__((noinline)) void apply(m17l_apps_t *a, const m17l_set_t *s)
{
	a->msgr.set.ask_receipt = s->ask_receipt;
	a->msgr.set.via = s->via;
	m17a_prefs_put(s);
#if CONFIG_M17LINK_RC23
	// Through the same call the pages use, with sharing as it is at every start: Off, nothing confirmed
	m17l_rcfg_t c = s->report;
	c.sharing = M17L_SHARE_OFF;
	(void)m17l_apps_rc23_set_cfg(a, &c);
#endif
}

static __attribute__((noinline)) void load(m17l_apps_t *a)
{
	bool writable = false;
	uint8_t buf[M17L_SET_MAX_BYTES];
	int n = m17l_prefs_port_read(buf, sizeof buf, &writable);
	if (n < 0) {
		return;
	}
	m17l_set_t s;
	m17l_set_report_t r = m17l_set_decode(buf, (size_t)n, &s);
	if (r.result != M17L_SET_EMPTY && r.result != M17L_SET_BAD) {
		apply(a, &s);
	}
	// A record from a newer firmware is left as it is
	pf.writable = writable && r.result != M17L_SET_NEWER;
	pf.stored_n = capture(a, pf.stored);	// nothing is written until something changes
	pf.seen_n = 0;
	pf.loaded = true;
}

bool m17l_prefs_poll(m17l_apps_t *a, uint32_t now_ms, bool may_write)
{
	if (!pf.loaded) {
		load(a);
		return false;
	}
	if (!pf.writable) {
		return false;
	}
	bool failed = m17l_prefs_port_failed();
	uint8_t now[M17L_SET_MAX_BYTES];
	uint8_t n = capture(a, now);
	if (n == pf.stored_n && memcmp(now, pf.stored, n) == 0) {
		pf.seen_n = 0;
	} else if (n != pf.seen_n || memcmp(now, pf.seen, n) != 0) {
		memcpy(pf.seen, now, n);
		pf.seen_n = n;
		pf.since_ms = now_ms;
	} else if (may_write && now_ms - pf.since_ms >= M17L_PREFS_QUIET_MS && m17l_prefs_port_write(pf.seen, n)) {
		memcpy(pf.stored, pf.seen, n);	// tried once: a failed write is not repeated until the next change
		pf.stored_n = n;
		pf.seen_n = 0;
	}
	return failed;
}
#endif
