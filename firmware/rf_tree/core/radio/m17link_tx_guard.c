// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link TX guard: the operator's permission for host transmissions (m17link_tx_guard.h). Shared by the radio,
// input, network and debug link tasks: the state is a few aligned words, each written whole.
#include "radio/m17link_tx_guard.h"

#if CONFIG_M17LINK_TX_GUARD

#include "hal_time.h"
#include "input/input.h"

static volatile bool allowed;
static volatile uint32_t last_use_ms;
static volatile uint32_t keys_ms, host_ms;	// when the radio's own keys, and the host, last gave input
static m17l_tx_guard_stats_t st;
#if CONFIG_M17LINK_ROLE_AUTO
static volatile uint32_t inj_ms;	// the last injected input, also one beside a real key
static volatile bool inj_any;
#if CONFIG_M17LINK_CPS_GATE
static volatile uint32_t host_n;
uint32_t m17link_host_input_count(void) { return host_n; }
#endif
void m17link_injected_seen(uint32_t now_ms)
{
#if CONFIG_M17LINK_CPS_GATE
	host_n++;
#endif
	inj_ms = now_ms;
	inj_any = true;
}
#endif

static bool lapse(uint32_t now_ms)
{
	if (allowed && (uint32_t)(now_ms - last_use_ms) >= M17LINK_REMOTE_TX_IDLE_MS) {
		allowed = false;
		st.expiries++;
	}
	return allowed;
}

bool m17link_remote_tx_allowed(uint32_t now_ms)
{
	return lapse(now_ms);
}

bool m17link_remote_tx_use(m17l_txsrc_t src, uint32_t now_ms)
{
	unsigned i = (unsigned)src < M17L_TXSRC_COUNT ? (unsigned)src : 0u;

	if (!lapse(now_ms)) {
		st.refused[i]++;
		return false;
	}
	last_use_ms = now_ms;
	st.used[i]++;
	return true;
}

void m17link_input_seen(bool host, uint32_t now_ms)
{
	if (host) {
		host_ms = now_ms;
#if CONFIG_M17LINK_ROLE_AUTO
		m17link_injected_seen(now_ms);	// an action given to the UI directly is in no scan
#endif
	} else {
		keys_ms = now_ms;
	}
}

// The radio's own keys gave the last input, and no injected key is down
static bool local_input(void)
{
	return input_last_source() == INPUT_SRC_KEYS && input_injected_keys() == 0u;
}

bool m17link_local_input(void)
{
	return local_input();
}

#if CONFIG_M17LINK_ROLE_AUTO
bool m17link_local_answer(uint32_t asked_ms)
{
	uint32_t at = inj_ms, now = hal_millis();

	return local_input() && (!inj_any || now - at > now - asked_ms + M17LINK_QUIET_MS);
}
#endif

bool m17link_remote_tx_grant(uint32_t now_ms)
{
	if (!local_input()) {
		st.refused_grants++;
		return false;
	}
	last_use_ms = now_ms;
	allowed = true;
	st.grants++;
	return true;
}

void m17link_remote_tx_revoke(void)
{
	if (allowed) {
		st.revokes++;
	}
	allowed = false;
}

bool m17link_tx_injected_hold(uint32_t now_ms)
{
	if (lapse(now_ms) || input_last_source() != INPUT_SRC_HOST) {
		return false;
	}
	return (uint32_t)(now_ms - host_ms) < M17LINK_INJECT_HOLD_MS;
}

bool m17link_tx_menu_hold(bool count)
{
	uint32_t now = hal_millis();

	if (!m17link_tx_injected_hold(now)) {
		return false;
	}
	if (count) {
		st.refused[M17L_TXSRC_MENU]++;
	}
	return true;
}

bool m17link_inhibit_clear_allowed(uint32_t now_ms)
{
	if (local_input() && (uint32_t)(now_ms - keys_ms) < 5000u) {
		return true;
	}
	st.inhibit_kept++;
	return false;
}

void m17link_tx_guard_stats(m17l_tx_guard_stats_t *out, uint32_t now_ms)
{
	*out = st;
	out->allowed = lapse(now_ms);
}

#endif
