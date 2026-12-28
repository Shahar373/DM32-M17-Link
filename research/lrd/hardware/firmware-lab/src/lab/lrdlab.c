// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the capture command on the radio (lrdwire.h). All of it in the host link task.
// Receive only. Nothing here writes a register but the FD6818's AFC-off bit, and nothing here is kept over a restart.
#include "config.h"
#if CONFIG_M17LINK_LRD_LAB
#include "lab/lrdlab.h"

#include "board.h"
#include "debuglink/debuglink.h"
#include "debuglink/debuglink_proto.h"
#include "debuglink/dl_frame.h"
#include "debuglink/dlog.h"
#include "dm32.h"
#include "hal_time.h"
#include "hostlink/hostlink.h"
#include "hostlink/hostlink_view.h"
#include "lab/lrdlock.h"
#include "lab/lrdwire.h"
#include "modem/hrc7000/hrc7000.h"
#include "pins.h"
#include "platform.h"
#include "radio/radio.h"

_Static_assert(LRDLOCK_PIN_UHF_PA == PIN_UHF_PA && LRDLOCK_PIN_VHF_PA == PIN_VHF_PA, "the PA pins moved");
_Static_assert(LRD_DATA_LEN <= DL_REPLY_MAX, "a block no longer fits a reply");

// The memory the stock DMR codec would run in (boards/dm32/memory.ld). This image never loads it (vocoder.c)
extern uint8_t __codec_run_lo[], __codec_run_hi[];

lrdcap_t lrd_cap;

static bool ready;		// the ring has its memory
static bool running;		// the tap is on: the modem is ours
static uint32_t last_ms;	// the last good request
static uint32_t silent_ms;	// how long the host may be silent for the capture's sake, from the start
static uint32_t start_ms;
static uint8_t baud, baud_next;
static bool afc_off;
static uint16_t afc_was;

#define FD_AFC		0x73u
#define FD_AFC_OFF	0x0010u

static uint32_t get32(const uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static size_t only(uint8_t *out, uint8_t st)
{
	out[0] = st;
	return 1;
}

static bool fd(uint8_t reg, uint32_t *v, bool write)
{
	return board.chip_reg != NULL && board.chip_reg(0, 0, reg, v, write);
}

bool lrdlab_allows(uint8_t cmd, const uint8_t *req, uint16_t len)
{
	switch (cmd) {
	case DL_CMD_PING:
	case DL_CMD_VERSION:
	case DL_CMD_GET_DIAG:
	case DL_CMD_GET_LOG:
	case DL_CMD_GET_VIEW:
	case DL_CMD_INFO_CHIP:
	case DL_CMD_LRD:
		return true;
	case DL_CMD_RADIO:
		// Not during a capture: its samples would be of two frequencies (one from the keypad is flagged, LRD_F_RETUNE)
		return !running && len >= 1 && (req[0] == DL_OP_VFO || req[0] == DL_OP_VFO_SET ||
				    (req[0] == DL_OP_DMR_FIELDS && len >= 2 && req[1] == RADIO_MODE_DMR));
	default:
		return false;
	}
}

static void stop(void)
{
	lrdcap_stop(&lrd_cap);
	if (running) {
		board.baseband->rx_stop();
		running = false;
	}
}

static void afc(bool on, uint16_t *before, uint16_t *after)
{
	uint32_t v = 0;

	*before = *after = 0;
	if (!fd(FD_AFC, &v, false)) {
		return;
	}
	*before = (uint16_t)v;
	if (!on && !afc_off) {
		afc_was = (uint16_t)v;
		v |= FD_AFC_OFF;
		(void)fd(FD_AFC, &v, true);
		afc_off = true;
	} else if (on && afc_off) {
		v = afc_was;
		(void)fd(FD_AFC, &v, true);
		afc_off = false;
	}
	*after = (uint16_t)v;	// as read back
}

static size_t info(uint8_t *out)
{
	radio_get_view(&hostlink_view);
	const lrd_state_t s = {
		.running = running, .baud_code = baud, .afc_forced_off = afc_off, .hz = hostlink_view.ch.rx_hz,
		.rf_setup = (uint8_t)dm32_rf_setup(),
		.pa_refused = lrdlock.pa, .rf_refused = lrdlock.rf, .flash_refused = lrdlock.flash,
	};
	return lrdwire_info(out, &lrd_cap, &s);
}

static size_t start(const uint8_t *req, uint16_t len, uint8_t *out)
{
	if (len != 3) {
		return only(out, DL_ST_BAD_ARG);
	}
	if (board.baseband == NULL || board.baseband->rx_start == NULL) {
		return only(out, DL_ST_UNAVAILABLE);
	}
	stop();
	if (radio_get_state() != RS_IDLE) {
		return only(out, DL_ST_BUSY);
	}
	uint32_t limit = (uint32_t)req[1] | (uint32_t)req[2] << 8;
	lrdcap_start(&lrd_cap, limit, 0);
	start_ms = hal_millis();
	silent_ms = limit != 0 && limit <= lrd_cap.n ? limit * (LRD_HALF_US / 1000u) + 500u : 0u;
	running = board.baseband->rx_start();
	if (!running) {
		lrdcap_stop(&lrd_cap);
		return only(out, DL_ST_REFUSED);	// not on a DMR channel
	}
	dlog("lrd: capture on, limit %u", (unsigned)lrd_cap.limit);
	return only(out, DL_ST_OK);
}

static size_t rd(uint8_t seq, const uint8_t *req, uint16_t len, uint8_t *out, size_t cap)
{
	if (len != 6 || req[5] == 0 || cap < LRD_DATA_LEN) {
		return only(out, DL_ST_BAD_ARG);
	}
	uint32_t n = lrdwire_read(&lrd_cap, get32(req + 1), req[5]);
	if (n == 0) {
		return only(out, DL_ST_BUSY);
	}
	for (uint32_t i = 0;; i++) {
		size_t k = lrdwire_data(out, lrdcap_peek(&lrd_cap, i), (uint8_t)(n - 1u - i), lrdcap_waiting(&lrd_cap));
		if (i + 1u == n) {
			return k;	// the debug link sends the last
		}
		uint8_t *f = out - DL_HDR;
		hostlink_write(f, dl_frame(f, DL_CMD_LRD | DL_REPLY_FLAG, seq, (uint16_t)k));
	}
}

// What tells how the receiver is set up, and that the transmitter is off. A list, not an address from the host
static size_t regs(uint8_t *out)
{
	static const uint8_t f[] = {
		0x0C, 0x10, 0x11, 0x12, 0x13, 0x14, 0x24, 0x2B, 0x30, 0x33, 0x37, 0x38, 0x39, 0x3F, 0x43, 0x47, 0x48,
		0x49, 0x4B, 0x63, 0x65, 0x67, 0x6A, 0x6D, 0x73, 0x7D, 0x7E,
	};
	static const uint16_t m[] = {
		C7_AUDIO_CONTROL, C7_WORK_MODE, C7_LAYER2_CONTROL, C7_LAYER2_SLOTON, C7_LAYER2_TXRX_CTRL, C7_FM_BANDWIDTH,
		C7_FM_DEV_COEF, C7_FM_SQL, C7_FM_PTT, C7_RF_MODE, C7_SYS_INTERP_MASK,
	};
	const struct { uint8_t space; uint16_t a; uint32_t v; } p[] = {
		{ 2, GPIO_DR, REG32(GPIOB_BASE + GPIO_DR) }, { 2, GPIO_DDR, REG32(GPIOB_BASE + GPIO_DDR) },
		{ 2, GPIO_EXT, REG32(GPIOB_BASE + GPIO_EXT) },
		{ 3, 0x00, DAC_PD_CTRL }, { 3, 0x0C, DAC_DATA_B },
	};
	uint8_t *o = out + 2;
	uint8_t n = 0;

	for (size_t i = 0; i < sizeof(f) + sizeof(m) / sizeof(m[0]) + sizeof(p) / sizeof(p[0]); i++) {
		size_t j = i - sizeof(f), k = j - sizeof(m) / sizeof(m[0]);
		uint8_t space;
		uint16_t a;
		uint32_t v = 0;
		if (i < sizeof(f)) {
			space = 0;
			a = f[i];
			if (!fd(f[i], &v, false)) {
				continue;
			}
		} else if (j < sizeof(m) / sizeof(m[0])) {
			space = 1;
			a = m[j];
			v = REG32(HRC7000_REG_BASE + a);
		} else {
			space = p[k].space;
			a = p[k].a;
			v = p[k].v;
		}
		*o++ = space;
		*o++ = (uint8_t)a;
		*o++ = (uint8_t)(a >> 8);
		*o++ = (uint8_t)v;
		*o++ = (uint8_t)(v >> 8);
		*o++ = (uint8_t)(v >> 16);
		*o++ = (uint8_t)(v >> 24);
		n++;
	}
	out[0] = DL_ST_OK;
	out[1] = n;
	return (size_t)(o - out);
}

size_t lrdlab_cmd(uint8_t seq, const uint8_t *req, uint16_t len, uint8_t *out, size_t cap)
{
	last_ms = hal_millis();
	if (!ready) {
		ready = lrdcap_init(&lrd_cap, __codec_run_lo, (size_t)(__codec_run_hi - __codec_run_lo));
	}
	if (len < 1) {
		return only(out, DL_ST_BAD_ARG);
	}
	switch (req[0]) {
	case LRD_OP_INFO:
		return info(out);
	case LRD_OP_START:
		return start(req, len, out);
	case LRD_OP_READ:
		return rd(seq, req, len, out, cap);
	case LRD_OP_STOP:
		stop();
		return only(out, DL_ST_OK);
	case LRD_OP_REGS:
		return regs(out);
	case LRD_OP_AFC: {
		uint16_t a, b;
		if (len != 2 || req[1] > 1u) {
			return only(out, DL_ST_BAD_ARG);
		}
		afc(req[1] != 0, &a, &b);
		out[0] = DL_ST_OK;
		out[1] = (uint8_t)a;
		out[2] = (uint8_t)(a >> 8);
		out[3] = (uint8_t)b;
		out[4] = (uint8_t)(b >> 8);
		return 5;
	}
	case LRD_OP_BAUD:
		if (len != 2 || lrd_baud(req[1]) == 0) {
			return only(out, DL_ST_BAD_ARG);
		}
		baud_next = req[1];
		return only(out, DL_ST_OK);
	default:
		return only(out, DL_ST_BAD_ARG);
	}
}

void lrdlab_service(void)
{
	// A capture that fits the ring may run with nothing on the cable: the host's time counts from its end. Only for as
	// long as it should take, so that one that got stuck (the radio left DMR) holds neither the rate nor the receiver
	if (lrd_cap.on && hal_millis() - start_ms < silent_ms) {
		last_ms = hal_millis();
	}
	uint32_t quiet = hal_millis() - last_ms;

	if (baud != 0 && baud_next == baud && quiet > LRD_BAUD_BACK_MS) {
		baud_next = 0;
	}
	if (baud_next != baud) {
		baud = baud_next;
		hrc_host_uart_baud(lrd_baud(baud));
		last_ms = hal_millis();
		quiet = 0;
	}
	if (quiet > LRD_IDLE_STOP_MS) {
		if (running) {
			dlog("lrd: no host, capture off");
		}
		stop();
		uint16_t a, b;
		if (afc_off) {
			afc(true, &a, &b);
		}
		last_ms = hal_millis();
	}
}
#endif
