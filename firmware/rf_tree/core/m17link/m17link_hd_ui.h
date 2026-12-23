// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// HD reception screens of the FP3 laboratory (overlay 2100, CONFIG_M17LINK_HD_DATA; docs/fp3/HD_LAB.md): what is received
// beside standard M17, what has come in, and the self-test. The screens read and set through these service functions; the
// firmware binding is core/m17link/m17link_hd_svc.c, the simulator's sim/m17l_hd_sim.c. Nothing here transmits.
#ifndef M17LINK_HD_UI_H
#define M17LINK_HD_UI_H

#include "config.h"

#if CONFIG_M17LINK_HD_DATA
#include <stdbool.h>
#include <stdint.h>

enum { M17HS_STANDARD, M17HS_VOICE, M17HS_DATA, M17HS_MODES };

typedef struct {
	uint8_t want, running;		// M17HS_*: asked for; what the open M17 session receives
	bool session;			// the channel is an M17 channel, and it is being received
	bool no_memory;			// data was asked for while another function has its memory
	bool raw;			// a computer takes the raw frames
	uint8_t have, of;		// frames of the object being received; of 0: none
	uint32_t objects, repeats, damaged, refused, withheld, calls;
} m17hs_status_t;

typedef struct {
	bool running, done;
	uint8_t percent;
	uint8_t pass;			// bit 0 encoder, 1 decoder, 2 voice frames, 3 data
	uint32_t us[4];			// the longest step of each, microseconds
} m17hs_self_t;

typedef enum { M17HS_OK, M17HS_BUSY, M17HS_MEMORY } m17hs_start_t;	// a call is heard; another function has the memory

void m17hs_status(m17hs_status_t *out);
void m17hs_set(uint8_t mode);		// taken when nothing is being received; not kept over a restart
void m17hs_self(m17hs_self_t *out);
m17hs_start_t m17hs_self_start(void);
void m17hs_service(void);		// UI task, every tick: received objects to the messenger, the self-test's next step

const char *m17hs_mode_word(uint8_t mode);
void m17hs_open(void);
#define M17HS_MENU_ROW 1
#else
#define M17HS_MENU_ROW 0
#endif

#endif
