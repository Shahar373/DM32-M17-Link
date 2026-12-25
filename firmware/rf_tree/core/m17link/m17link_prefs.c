// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1 kept preferences: what is read at the start and when a change is written (m17link_prefs.h)
#include "m17link/m17link_prefs.h"
#if CONFIG_M17LINK_FP21
#include <string.h>
#if CONFIG_M17LINK_ROLE
#include "m17link/m17link_rf.h"
#include "m17link/m17link_role_ui.h"
#endif

static struct {
	bool loaded, writable, failed;
	uint8_t stored_n, seen_n;	// stored: what the flash holds (or the values in force when it holds none)
	uint32_t polled_ms, since_ms, failed_ms;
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
#if M17L_REL_POLICY
	s.attempts = a->msgr.set.attempts;
#endif
	s.via = a->msgr.set.via;
	m17a_prefs_get(&s);
	s.report = a->rc23.dry.pol.cfg;		// its sharing mode is not encoded
#if CONFIG_M17LINK_ROLE
#if CONFIG_M17LINK_ROLE_AUTO
	m17r_auto_t ra;
	m17r_svc_auto(&ra);
	s.role = m17r_kept_role(ra.policy);
#else
	m17l_gwstat_t st;
	if (m17r_svc_status(&st)) {
		s.role = st.role;
	}
#endif
#endif
	return (uint8_t)m17l_set_encode(&s, M17L_SET_VERSION, out, M17L_SET_MAX_BYTES);
}

static __attribute__((noinline)) void apply(m17l_apps_t *a, const m17l_set_t *s)
{
	a->msgr.set.ask_receipt = s->ask_receipt;
#if M17L_REL_POLICY
	a->msgr.set.attempts = s->attempts;
#endif
	a->msgr.set.via = s->via;
	m17a_prefs_put(s);
	// Through the same call the pages use, with sharing as it is at every start: Off, nothing confirmed
	m17l_rcfg_t c = s->report;
	c.sharing = M17L_SHARE_OFF;
	(void)m17l_apps_rc23_set_cfg(a, &c);
#if CONFIG_M17LINK_ROLE
	m17r_svc_restore_role(s->role);
#endif
}

static __attribute__((noinline)) void load(m17l_apps_t *a)
{
	int n = m17l_prefs_port_read(pf.seen, sizeof pf.seen);
	if (n == M17L_PREFS_LATER) {
		return;
	}
	pf.writable = n >= 0;
	if (n > 0) {
		m17l_set_t s;
		m17l_set_report_t r = m17l_set_decode(pf.seen, (size_t)n, &s);
		if (r.result != M17L_SET_EMPTY && r.result != M17L_SET_BAD) {
			apply(a, &s);
		}
		if (r.result == M17L_SET_NEWER) {
			pf.writable = false;	// a later firmware's: left as it is
		}
	}
	pf.stored_n = capture(a, pf.stored);	// nothing is written until something changes, not over a bad record either
	pf.seen_n = 0;
	pf.loaded = true;
}

void m17l_prefs_poll(m17l_apps_t *a, uint32_t now_ms, bool may_write)
{
	if (pf.loaded && now_ms - pf.polled_ms < M17L_PREFS_POLL_MS) {
		return;
	}
	pf.polled_ms = now_ms;
	if (!pf.loaded) {
		load(a);
		return;
	}
	if (!pf.writable) {
		return;
	}
	if (m17l_prefs_port_failed()) {
		pf.stored_n = 0;	// not what the flash holds after all
		pf.failed = true;
		pf.failed_ms = now_ms;
		m17a_prefs_failed();
	}
	if (pf.failed && now_ms - pf.failed_ms < M17L_PREFS_RETRY_MS) {
		return;
	}
	uint8_t now[M17L_SET_MAX_BYTES];
	uint8_t n = capture(a, now);
	if (n == pf.stored_n && memcmp(now, pf.stored, n) == 0) {
		pf.seen_n = 0;
	} else if (n != pf.seen_n || memcmp(now, pf.seen, n) != 0) {
		memcpy(pf.seen, now, n);
		pf.seen_n = n;
		pf.since_ms = now_ms;
	} else if (may_write && now_ms - pf.since_ms >= M17L_PREFS_QUIET_MS && m17l_prefs_port_write(pf.seen, n)) {
		memcpy(pf.stored, pf.seen, n);
		pf.stored_n = n;
		pf.seen_n = 0;
		pf.failed = false;
	}
}
#endif
