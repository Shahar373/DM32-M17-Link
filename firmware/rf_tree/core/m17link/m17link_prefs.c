// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// m17link_prefs.h. Compiled only with CONFIG_M17LINK_FP21
#include "config.h"

#if CONFIG_M17LINK_FP21
#include <string.h>
#include "m17link/m17link_prefs.h"
#include "m17link/m17link_rf.h"
#if CONFIG_M17LINK_ROLE
#include "m17link/m17link_role_ui.h"
#endif
#include "ui/i18n.h"
#include "ui/ui_nav.h"
#include "ui/ui_app.h"
#include "ui/ui_svc.h"
#include "../../m17link_apps/m17l_settings.h"

#define POLL_MS		500u
#define SETTLE_MS	3000u	// a value being stepped through is written once, when it stays
#define RETRY_MS	60000u	// after a failed write

enum { PREFS_UNREAD, PREFS_READY, PREFS_LOCKED };

static struct {
	uint32_t polled, since, failed_at;
	uint8_t state, len, next_len;
	bool waiting, failed;
	uint8_t saved[M17L_SET_MAX_BYTES];	// what the radio holds, encoded
	uint8_t next[M17L_SET_MAX_BYTES];	// a change that is settling
} p;

void m17x_prefs_restart(void)
{
	memset(&p, 0, sizeof p);
}

// The preferences in force now
static void gather(const m17l_apps_t *a, m17l_set_t *s)
{
	m17l_set_defaults(s);
	s->ask_receipt = a->msgr.set.ask_receipt;
	s->via = a->msgr.set.via;
	m17a_ui_prefs_get(&s->layout, &s->auto_final, &s->notices_quiet);
	const m17l_rcfg_t *c = &a->rc23.dry.pol.cfg;
	s->gateway = c->gateway;
	s->loc_format = c->loc_format;
	s->mode = c->mode;
	s->fixed_s = c->fixed_s;
	s->stationary_s = c->stationary_s;
	s->walking_s = c->walking_s;
	s->vehicle_s = c->vehicle_s;
	s->event_min_s = c->event_min_s;
	s->devtel = c->devtel;
	s->devtel_s = c->devtel_s;
	s->lowbat = c->lowbat;
#if CONFIG_M17LINK_ROLE
	m17l_gwstat_t st;
	if (m17r_svc_status(&st))
		s->role = st.role;
#endif
}

static uint8_t encode(const m17l_apps_t *a, uint8_t out[M17L_SET_MAX_BYTES])
{
	m17l_set_t s;
	gather(a, &s);
	return (uint8_t)m17l_set_encode(&s, M17L_SET_VERSION, out, M17L_SET_MAX_BYTES);
}

static void take(m17l_apps_t *a, const m17l_set_t *s)
{
	a->msgr.set.ask_receipt = s->ask_receipt;
	a->msgr.set.via = s->via;
	m17a_ui_prefs_set(s->layout, s->auto_final, s->notices_quiet);
	// Sharing is never taken from the record: it stays as the service started it, Off
	m17l_rcfg_t c = a->rc23.dry.pol.cfg;
	c.gateway = s->gateway;
	c.loc_format = s->loc_format;
	c.mode = s->mode;
	c.fixed_s = s->fixed_s;
	c.stationary_s = s->stationary_s;
	c.walking_s = s->walking_s;
	c.vehicle_s = s->vehicle_s;
	c.event_min_s = s->event_min_s;
	c.devtel = s->devtel;
	c.devtel_s = s->devtel_s;
	c.lowbat = s->lowbat;
	if (m17l_rcfg_check(&c) == M17L_RCFG_OK)
		(void)m17l_apps_rc23_set_cfg(a, &c);
#if CONFIG_M17LINK_ROLE
	m17r_svc_restore_role(s->role);
#endif
}

// False: not readable yet
static bool load(m17l_apps_t *a)
{
	int n = ui_svc_prefs_load(p.saved, sizeof p.saved);
	if (n == UI_PREFS_LATER)
		return false;
	p.state = PREFS_READY;
	if (n < 0) {
		p.state = PREFS_LOCKED;
		return true;
	}
	if (n > 0) {
		m17l_set_t s;
		m17l_set_report_t r = m17l_set_decode(p.saved, (size_t)n, &s);
		if (r.result != M17L_SET_BAD && r.result != M17L_SET_EMPTY)
			take(a, &s);
		if (r.result == M17L_SET_NEWER)
			p.state = PREFS_LOCKED;	// a later firmware's: keep it as it is
	}
	// Nothing is written at start, not over a corrupt record either: only a change from here on
	p.len = encode(a, p.saved);
	return true;
}

void m17x_prefs_tick(m17l_apps_t *a, uint32_t now_ms)
{
	if (a == NULL || (p.state != PREFS_UNREAD && now_ms - p.polled < POLL_MS))
		return;
	p.polled = now_ms;
	if (p.state == PREFS_UNREAD) {
		(void)load(a);
		return;
	}
	if (p.state != PREFS_READY)
		return;
	if (ui_svc_prefs_failed()) {
		p.len = 0;	// not what the radio holds after all
		p.failed = true;
		p.failed_at = now_ms;
		ui_toast(TR(M17P_NOT_SAVED, "Settings not saved"));
	}
	if (p.failed && now_ms - p.failed_at < RETRY_MS)
		return;
	uint8_t cur[M17L_SET_MAX_BYTES];
	uint8_t n = encode(a, cur);
	if (n == p.len && memcmp(cur, p.saved, n) == 0) {
		p.waiting = false;
	} else if (!p.waiting || n != p.next_len || memcmp(cur, p.next, n) != 0) {
		memcpy(p.next, cur, n);
		p.next_len = n;
		p.since = now_ms;
		p.waiting = true;
	} else if (now_ms - p.since >= SETTLE_MS && ui_svc_prefs_save(cur, n)) {
		memcpy(p.saved, cur, n);
		p.len = n;
		p.waiting = p.failed = false;
	}
}
#else
typedef int m17link_prefs_not_built_t;
#endif
