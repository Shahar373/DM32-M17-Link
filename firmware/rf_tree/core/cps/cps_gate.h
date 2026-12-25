// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Writing the codeplug from the cable needs the operator (CONFIG_M17LINK_CPS_GATE, overlay 3400, docs/fp31/s3/WRITE_GATE.md). PROTOTYPE.
//
// A window that only the radio's own keys open, on the page that asks (m17link_gate_ui.c). It lasts five minutes at most, serves one write
// session, and is a few words of RAM: a restart closes it. Neither the cable, the device role, an attached host nor an injected key opens it.
// The cable's own ways to change the codeplug ask here before they write: cps_fast.c, cps_openfw.c and the debug link's single settings
// (CPKV, the keyed settings). So do the menus (storage_job_post) when a program may be the one that drives them. Reading never asks. It protects from programs and mistakes, not from who holds the radio
#ifndef M17LINK_CPS_GATE_H
#define M17LINK_CPS_GATE_H

#include "config.h"

#ifndef CONFIG_M17LINK_CPS_GATE
#define CONFIG_M17LINK_CPS_GATE 0
#endif

#define CPS_GATE_REASON	11u	// CODEPLUG's refusal "not authorized on the radio" (reserved by fp31-contracts 4; not KISS's 11)

#if CONFIG_M17LINK_CPS_GATE
#include <stdbool.h>
#include <stdint.h>

#define CPS_GATE_MS	300000u	// from the operator's key; nothing makes it longer

enum { CPS_GATE_ONE = 0, CPS_GATE_FAST, CPS_GATE_OPENFW };	// who asks: a single setting, or a session of either protocol
enum {
	CPS_GATE_NONE = 0,	// no write since the start
	CPS_GATE_DONE,		// the last session ended as its program meant it to
	CPS_GATE_NOTHING,	// it ended and changed nothing
	CPS_GATE_CUT,		// it was cut off after it had written: the codeplug may be part old, part new
	CPS_GATE_RESTART,	// a staged copy failed: the next start finishes it
};
typedef struct {
	uint16_t left_s;	// 0: closed
	uint16_t wrote;		// 4 KB blocks and single settings written since it was opened
	uint8_t busy;		// a session holds it
	uint8_t last;		// CPS_GATE_NONE..RESTART
	uint8_t refused;	// counts refusals, for the notice
} cps_gate_view_t;

// The ctx of a storage job that is not a codeplug edit: the radio's own preferences, saved on their own and tried again later
#define CPS_GATE_OWN	((void *)1)

// UI task. The page that asks came up: an injected key from now on, or in the 10 s before, spoils the answer (m17link_local_answer)
void cps_gate_ask(void);
// The operator said yes. False: not the radio's own key, or the last session has not let go yet. An open window is not made longer
bool cps_gate_open(void);
void cps_gate_close(void);	// at once: no block starts to be written after this
void cps_gate_view(cps_gate_view_t *v);
// The menus store something. Yes when nothing was injected in the last 10 s: the operator's own edit. Else it is a program's single setting
bool cps_gate_menu_ok(void);

// Host link task. May `who` write now? False is a refusal the operator is told of
bool cps_gate_ok(uint8_t who);
bool cps_gate_lapsed(uint8_t who);	// `who` holds a window that has closed under it
void cps_gate_take(uint8_t who);	// a session starts (after cps_gate_ok)
void cps_gate_wrote(void);		// one block or setting went in
void cps_gate_broke(void);		// a block could not be written: its sector may be erased, so the session did not complete
// The session is over: the window closes. clean: the program ended it, and not a time-out or the window
void cps_gate_end(uint8_t who, bool clean);
void cps_gate_failed(uint8_t who);	// a staged copy failed
#else
#define CPS_GATE_OWN	NULL
#endif

#endif
