// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link TX guard (CONFIG_M17LINK_TX_GUARD, the RX+TX profiles M17Link-Daily and M17Link-Experimental).
//
// A transmission the radio's own operator starts (PTT, menus, the radio's own replies and beacons) is unchanged. A
// transmission a host asks for needs the operator's permission given on the radio itself ("Remote TX", Tools > M17
// host link), on top of everything RadioFoundry already checks for every keying (TX inhibit, the band limits, busy
// channel lockout, the time-out timer, battery, temperature). Hosts are: key or PTT injection over the debug link or
// Web Control, rig control PTT, the DMR IP gateway's packets to the air, the debug link's DMR data and emergency
// requests, USB/network audio PTT. The M17 KISS TNC keeps its own arming on top (Host TX ask, 30 s host silence).
//
// Permission:
//   - is off at every power-up, and only a press of the radio's own keys turns it on (never an injected key);
//   - lapses after M17LINK_REMOTE_TX_IDLE_MS without an allowed host transmission, when TX inhibit is switched on,
//     or when the operator turns it off;
//   - never loosens any other check: a host transmission still goes through the radio core's TX checks.
// While it is off, the radio core also holds the transmitter for M17LINK_INJECT_HOLD_MS after the last host-injected
// key, so a host cannot reach a transmission by driving the menus (an SMS, a call alert, an emergency) either.
#ifndef M17LINK_TX_GUARD_H
#define M17LINK_TX_GUARD_H

#include <stdbool.h>
#include <stdint.h>

#include "config.h"

#define M17LINK_REMOTE_TX_IDLE_MS	(10u * 60u * 1000u)
#define M17LINK_INJECT_HOLD_MS		30000u

typedef enum {
	M17L_TXSRC_INJECT,	// PTT or a TX key injected (debug link DL_CMD_PTT / DL_CMD_KEY, Web Control)
	M17L_TXSRC_RIGCTL,	// rig control "T 1"
	M17L_TXSRC_IPGW,	// a host IP packet to the DMR air
	M17L_TXSRC_DL_DATA,	// debug link DMR data: SMS, call alert, radio check, emergency, IP send
	M17L_TXSRC_HOST_PTT,	// radio_req_ptt_host (USB / network audio)
	M17L_TXSRC_MENU,	// a transmission reached through host-injected menu keys (radio core hold)
	M17L_TXSRC_COUNT
} m17l_txsrc_t;

typedef struct {
	bool allowed;
	uint32_t grants, revokes, expiries, refused_grants, inhibit_kept;
	uint32_t used[M17L_TXSRC_COUNT], refused[M17L_TXSRC_COUNT];
} m17l_tx_guard_stats_t;

#if CONFIG_M17LINK_TX_GUARD
// Is a host transmission from src allowed now? Counts it, and an allowed one keeps the permission alive
bool m17link_remote_tx_use(m17l_txsrc_t src, uint32_t now_ms);
// Without counting or refreshing
bool m17link_remote_tx_allowed(uint32_t now_ms);
// The local UI: turn the permission on. Refused (false) unless the last input came from the radio's own keys and no
// injected key is held
bool m17link_remote_tx_grant(uint32_t now_ms);
void m17link_remote_tx_revoke(void);
// The radio core's hold: true while the permission is off and the last input was injected less than
// M17LINK_INJECT_HOLD_MS ago. Reads the clock itself (the radio state machine has none); count: a PTT refused
bool m17link_tx_injected_hold(uint32_t now_ms);
bool m17link_tx_menu_hold(bool count);
// May the TX inhibit be switched off now? Only from the radio's own keys, pressed in the last few seconds
bool m17link_inhibit_clear_allowed(uint32_t now_ms);
void m17link_tx_guard_stats(m17l_tx_guard_stats_t *out, uint32_t now_ms);
// The radio's own keys gave the last input and no injected key is down (local confirmations, e.g. the M17 host TX ask)
bool m17link_local_input(void);
#if CONFIG_M17LINK_ROLE_AUTO
#if CONFIG_M17LINK_CPS_GATE
uint32_t m17link_host_input_count(void);	// grows with every injected input: the codeplug write page (cps/cps_gate.h)
#endif
// The same, and nothing was injected since the question was shown at asked_ms, nor in the M17LINK_QUIET_MS before it: a program that moved the
// highlight, or whose keys still waited for a busy UI when the question came up, does not get the operator's OK
#define M17LINK_QUIET_MS	10000u
bool m17link_local_answer(uint32_t asked_ms);
void m17link_injected_seen(uint32_t now_ms);	// input task: an injected key or step in this scan, also beside a real key
#endif
// The input task reports each key or injected input (input/input.h INPUT_TX_GUARD_SEEN)
void m17link_input_seen(bool host, uint32_t now_ms);
#else
static inline bool m17link_remote_tx_use(m17l_txsrc_t src, uint32_t now_ms) { (void)src; (void)now_ms; return true; }
static inline bool m17link_tx_injected_hold(uint32_t now_ms) { (void)now_ms; return false; }
static inline bool m17link_tx_menu_hold(bool count) { (void)count; return false; }
static inline bool m17link_inhibit_clear_allowed(uint32_t now_ms) { (void)now_ms; return true; }
static inline void m17link_remote_tx_revoke(void) { }
#endif

#endif
