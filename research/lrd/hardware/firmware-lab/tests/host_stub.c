// SPDX-License-Identifier: MIT
// The radio around core/lab, for the computer: a clock, the RF chip's registers, the tap's switch and the serial port's bytes, all
// set and read by lab-host/simradio.py. core/lab itself is the firmware's own source, unchanged
#include <string.h>
#include "host_stub.h"
#include "lab/lrdlab.h"
#include "lab/lrdlock.h"
#include "lab/lrdwire.h"

// The capture ring's memory, as the linker script gives it: 0x43A00 to 0x58000
asm(".bss\n.balign 8\n.globl __codec_run_lo\n__codec_run_lo:\n.space 0x14600\n.globl __codec_run_hi\n__codec_run_hi:\n.byte 0\n.text\n");

uint32_t sim_ms, sim_hz = 433475000u;
int sim_state = RS_IDLE, sim_dmr = 1, sim_tap;
uint32_t sim_baud = 115200u;
uint16_t sim_fd[128];
uint8_t sim_tx[65536];
uint32_t sim_txn;
static uint32_t modem[0x600 / 4], bank[0x80 / 4], dac[4];

radio_view_t hostlink_view;
void radio_get_view(radio_view_t *v) { v->ch.rx_hz = sim_hz; }
radio_state_t radio_get_state(void) { return (radio_state_t)sim_state; }
char dm32_rf_setup(void) { return 'B'; }
uint32_t hal_millis(void) { return sim_ms; }
void hrc_host_uart_baud(uint32_t rate) { sim_baud = rate; }

uint32_t *stub_reg(uint32_t a)
{
	return a >= 0x14100000u ? &bank[(a & 0x7Fu) / 4u] : a >= DAC_BASE ? &dac[(a & 0xFu) / 4u] : &modem[(a & 0x5FFu) / 4u];
}

size_t hostlink_write(const uint8_t *b, size_t n)
{
	memcpy(sim_tx + sim_txn, b, n);
	sim_txn += (uint32_t)n;
	return n;
}

size_t dl_frame(uint8_t *b, uint8_t cmd, uint8_t seq, uint16_t len)
{
	uint16_t crc = 0xFFFFu;
	b[0] = 0xA5; b[1] = 0x5A; b[2] = cmd; b[3] = seq; b[4] = (uint8_t)len; b[5] = (uint8_t)(len >> 8);
	for (size_t i = 2; i < DL_HDR + (size_t)len; i++) {
		crc ^= (uint16_t)(b[i] << 8);
		for (int k = 0; k < 8; k++) {
			crc = (uint16_t)((uint32_t)crc << 1 ^ ((crc & 0x8000u) ? 0x1021u : 0u));
		}
	}
	b[DL_HDR + len] = (uint8_t)crc;
	b[DL_HDR + len + 1u] = (uint8_t)(crc >> 8);
	return DL_HDR + len + 2u;
}

static bool tap_on(void) { sim_tap = sim_dmr; return sim_dmr != 0; }
static void tap_off(void) { sim_tap = 0; }
static const hal_baseband_t bb = { tap_on, tap_off };
static bool chip(uint8_t c, uint8_t p, uint8_t reg, uint32_t *v, bool write)
{
	if (c != 0 || p != 0 || reg > 0x7Fu) {
		return false;
	}
	if (write && lrdlock_rf(reg, (uint16_t)*v)) {
		sim_fd[reg] = (uint16_t)*v;
	}
	*v = sim_fd[reg];
	return true;
}
const board_t board = { &bb, chip };

// One request, as the debug link's dispatcher gives it (overlay 9000 in debuglink.c): what goes back is in sim_tx
void sim_request(uint8_t cmd, uint8_t seq, const uint8_t *req, uint16_t len)
{
	static uint8_t reply[DL_HDR + DL_REPLY_MAX + 2u];
	uint8_t *out = reply + DL_HDR;
	size_t n;
	if (!lrdlab_allows(cmd, req, len)) {
		out[0] = DL_ST_REFUSED;
		n = 1;
	} else if (cmd == DL_CMD_LRD) {
		n = lrdlab_cmd(seq, req, len, out, DL_REPLY_MAX);
	} else if (cmd == DL_CMD_VERSION) {
		static const char v[] = "\0proto=1\ngit=56417e3e-dirty\nboard=dm32\nlab=lrd-rx-only\npreset=sim\n";
		memcpy(out, v, n = sizeof(v) - 1u);
	} else {
		out[0] = DL_ST_OK;
		n = 1;
	}
	hostlink_write(reply, dl_frame(reply, cmd | DL_REPLY_FLAG, seq, (uint16_t)n));
}

// The modem's interrupt (lab_half in hrc7000_air.c; air_tap_test.c runs that one itself). 1: kept
int sim_half(const int16_t *s, uint32_t t_us, int half, int restart)
{
	int16_t *to = lrdcap_slot(&lrd_cap);
	if (to == NULL) {
		lrdcap_drop(&lrd_cap, t_us, (uint8_t)half, restart != 0);
		return 0;
	}
	memcpy(to, s, 2u * LRD_SAMPLES);
	lrdcap_commit(&lrd_cap, t_us, (uint8_t)half, restart != 0);
	return 1;
}
void sim_retune(void) { lrdcap_retuned(&lrd_cap); }
void sim_no_half(void) { lrdcap_no_half(&lrd_cap); }
void sim_seq(uint32_t seq) { lrd_cap.st.next_seq = seq; }
void sim_locks(uint32_t out[3]) { out[0] = lrdlock.pa; out[1] = lrdlock.rf; out[2] = lrdlock.flash; }
