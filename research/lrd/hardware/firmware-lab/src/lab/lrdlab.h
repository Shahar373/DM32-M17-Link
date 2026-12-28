// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the command on the radio (lrdlab.c), and what of the debug link this image answers at all
#ifndef LRDLAB_H
#define LRDLAB_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "lab/lrdcap.h"

extern lrdcap_t lrd_cap;	// the modem's interrupt fills it (drivers/modem/hrc7000/hrc7000_air.c)

// The debug link's requests this image answers: who it is, its state and log, the VFO's frequency and DMR mode, the
// capture. Keys, PTT, memory, registers, storage and restarts are refused
bool lrdlab_allows(uint8_t cmd, const uint8_t *req, uint16_t len);

// DL_CMD_LRD. out is the debug link's reply buffer after the frame header; READ sends all its frames but the last itself
size_t lrdlab_cmd(uint8_t seq, const uint8_t *req, uint16_t len, uint8_t *out, size_t cap);
// Every pass of the host link task, and after each frame: the baud rate asked for, the time limits
void lrdlab_service(void);

#endif
