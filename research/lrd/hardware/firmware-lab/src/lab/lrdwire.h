// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the debug link command that starts a capture and carries it out
// (research/lrd/hardware/TRANSPORT_FEASIBILITY.md). Request and answer in turn, as every debug link command: the cable's
// host line is also the PTT line and must be quiet while the radio sends (docs/spec/gotchas.md 16.5). READ is the one
// request with several reply frames; the host sends nothing until the last of them (rest = 0) or 300 ms of silence.
//
// Everything here is little endian. The first request byte is the operation, the first reply byte the status (DL_ST_*).
#ifndef LRDWIRE_H
#define LRDWIRE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "lab/lrdcap.h"

#define DL_CMD_LRD	0x6Cu		// not one of RadioFoundry's numbers (0x01 to 0x29)
#define LRD_WIRE	1u		// the version INFO tells

enum {
	LRD_OP_INFO	= 0,	// -> the LRD_INFO_LEN bytes of lrdwire_info
	LRD_OP_START	= 1,	// limit u16 halves (0: until STOP) -> none. Busy: not receiving or a call; refused: not a DMR channel
	LRD_OP_READ	= 2,	// first u32, count u8 (1..LRD_BURST) -> up to count frames of LRD_DATA_LEN; busy with none waiting.
				//   Frees every block before first, so first is also the acknowledgement
	LRD_OP_STOP	= 3,	// -> none. The ring keeps what it holds until the next START
	LRD_OP_REGS	= 4,	// -> count u8, then per register: space u8 (0 FD6818, 1 HR_C7000, 2 GPIO B, 3 DAC), address u16, value u32
	LRD_OP_AFC	= 5,	// on u8: 0 sets the FD6818's AFC-off bit, 1 puts the register back -> before u16, after u16. RAM only
	LRD_OP_BAUD	= 6,	// code u8 (lrd_baud) -> none, at the old rate; then the new one
};

#define LRD_BURST	8u
#define LRD_INFO_LEN	58u
#define LRD_DATA_HDR	14u		// status, seq u32, t_us u32, flags u16, rest u8, waiting u16
#define LRD_DATA_LEN	(LRD_DATA_HDR + 2u * LRD_SAMPLES)

// Without a good LRD request for this long: back to 115200, and a capture stopped
#define LRD_BAUD_BACK_MS	3000u
#define LRD_IDLE_STOP_MS	30000u

// Code -> rate, 0 for none. 115200, 230400 (0.9 % slow, as 115200), 250000, 375000, 750000 (exact)
uint32_t lrd_baud(uint8_t code);

typedef struct {
	bool running;
	uint8_t baud_code;
	uint8_t rf_setup;	// 'A', 'B', '-'
	bool afc_forced_off;
	uint32_t hz;		// the receive frequency
	uint32_t pa_refused, rf_refused, flash_refused;
} lrd_state_t;

// The reply payloads; each returns its length
size_t lrdwire_info(uint8_t *out, const lrdcap_t *c, const lrd_state_t *s);
size_t lrdwire_data(uint8_t *out, const lrd_block_t *b, uint8_t rest, uint32_t waiting);

// READ's blocks: frees what is before first, then how many of the waiting ones go out (at most count and LRD_BURST)
uint32_t lrdwire_read(lrdcap_t *c, uint32_t first, uint8_t count);

#endif
