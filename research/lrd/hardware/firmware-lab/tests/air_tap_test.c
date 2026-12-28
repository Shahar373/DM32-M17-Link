// SPDX-License-Identifier: MIT
// The real receive copy driver (hrc7000_air.c, patched) on arrays standing in for the modem's registers and audio memory:
// what the chip put there is what the laboratory's ring holds, bit for bit, and the ring's numbers are right after a
// full ring, a late interrupt and the copy's own restart. Also that starting the tap leaves FM_PTT and the slot
// engine's transmit control at zero.
#include <stdio.h>
#include <string.h>
#include "modem/hrc7000/hrc7000_air.h"
#include "lab/lrdcap.h"

static int failures, checks;
#define CHECK(c) do { checks++; if (!(c)) { printf("FAIL %d: %s\n", __LINE__, #c); failures++; } } while (0)

static uint32_t regs[0x600 / 4];
static uint8_t buf[0xA00];
static uint32_t now;
static hrc7000_t dev;
static hrc7000_air_t air;
static hrc7000_air_buf_t abuf;
static air_softmodem_t sm;
lrdcap_t lrd_cap;
static uint32_t ring[(12u + 512u) * 6u / 4u];

static uint32_t op_now(void *c) { (void)c; return now; }
static void op_none(void *c) { (void)c; }
static void op_rf(void *c, bool tx) { (void)c; CHECK(!tx); }
static void op_notify(void *c) { (void)c; regs[C7_SYS_INTERP_LIST / 4] = 0; }
static const hrc7000_dmr_ops_t ops = { .rf = op_rf, .pa_arm = op_none, .now_us = op_now, .lock = op_none, .unlock = op_none, .notify = op_notify };

// The soft modem is not reached by the tap
uint32_t air_softmodem_rx_fit(const air_profile_t *p, const hal_baseband_t *b) { (void)p; (void)b; return 0; }
bool air_softmodem_rx_open(air_softmodem_t *m, const air_profile_t *p, uint32_t r, uint16_t c, uint16_t s, air_softmodem_out_t o, void *x)
{ (void)m; (void)p; (void)r; (void)c; (void)s; (void)o; (void)x; CHECK(false); return false; }
bool air_softmodem_rx_path(air_softmodem_t *m, const hal_baseband_t *b) { (void)m; (void)b; CHECK(false); return false; }
void air_softmodem_rx_reset(air_softmodem_t *m) { (void)m; CHECK(false); }
void air_softmodem_rx(air_softmodem_t *m, const int16_t *s, uint16_t n, uint32_t t) { (void)m; (void)s; (void)n; (void)t; CHECK(false); }

static int16_t value(uint32_t half, uint32_t i)
{
	return i == 0 ? INT16_MIN : i == 1 ? INT16_MAX : (int16_t)((half * 256u + i) * 40503u);
}

// The chip: half number h written to its place (big endian), named in FM_ADDR_SW, the interrupt
static void chip(uint32_t h, uint32_t late_us)
{
	for (uint32_t i = 0; i < 256; i++) {
		uint16_t v = (uint16_t)value(h, i);
		uint8_t *p = &buf[C7_FM_RX_AUDIO + (h & 1u) * 512u + 2u * i];
		p[0] = (uint8_t)(v >> 8);
		p[1] = (uint8_t)v;
	}
	regs[C7_FM_ADDR_SW / 4] = (h & 1u) + 1u;
	now = (h + 1u) * 32000u + late_us;
	regs[C7_SYS_INTERP_LIST / 4] = C7_SYS_FM_RX;
	hrc7000_air_isr_sys(&air);
}

static void block(uint32_t seq, uint32_t half, uint16_t flags)
{
	const lrd_block_t *b = lrdcap_peek(&lrd_cap, 0);
	CHECK(b != NULL);
	if (b == NULL) {
		return;
	}
	CHECK(b->seq == seq && b->flags == flags);
	int bad = 0;
	for (uint32_t i = 0; i < 256; i++) {
		bad += b->s[i] != value(half, i);
	}
	CHECK(bad == 0);
	lrdcap_free_before(&lrd_cap, seq + 1u);
}

int main(void)
{
	hrc7000_attach(&dev, regs, buf);
	hrc7000_air_init(&air, &dev, &ops, &abuf, &sm, NULL);
	CHECK(lrdcap_init(&lrd_cap, ring, sizeof(ring)) && lrd_cap.n == 6);
	regs[C7_FM_PTT / 4] = 0xFFFFFFFFu;
	regs[C7_LAYER2_TXRX_CTRL / 4] = 0xFFFFFFFFu;
	regs[C7_LAYER2_SLOTON / 4] = 0xFFFFFFFFu;
	regs[C7_AUDIO_CONTROL / 4] = C7_AUDIO_FM_PLAY;
	lrdcap_start(&lrd_cap, 0, 0);
	CHECK(hrc7000_air_tap_start(&air));
	CHECK(regs[C7_FM_PTT / 4] == 0 && regs[C7_LAYER2_SLOTON / 4] == 0);
	uint32_t txrx = regs[C7_LAYER2_TXRX_CTRL / 4];
	CHECK((regs[C7_AUDIO_CONTROL / 4] & C7_AUDIO_FM_PLAY) == 0);

	for (uint32_t h = 0; h < 40; h++) {		// read as they come
		chip(h, h % 3u * 700u);
		block(h, h, 0);
	}
	for (uint32_t h = 40; h < 49; h++) {		// six places: the last three are lost
		chip(h, 0);
	}
	for (uint32_t h = 40; h < 46; h++) {
		block(h, h, 0);
	}
	chip(49, 0);
	block(49, 49, LRD_F_OVERRUN);
	CHECK(lrd_cap.st.lost == 3 && lrd_cap.st.overruns == 1);
	chip(51, 0);					// 50's interrupt never ran
	block(51, 51, LRD_F_LATE);
	CHECK(lrd_cap.st.lost == 4 && lrd_cap.st.late == 1);
	regs[C7_FM_ADDR_SW / 4] = 0;			// neither half named
	regs[C7_SYS_INTERP_LIST / 4] = C7_SYS_FM_RX;
	hrc7000_air_isr_sys(&air);
	chip(52, 0);
	block(52, 52, LRD_F_NO_HALF);
	now += 250000u;					// no interrupt for 200 ms: the driver sets the copy up again
	hrc7000_air_poll(&air);
	CHECK(air.st.copy_restarts == 1);
	chip(61, 0);
	block(53, 61, LRD_F_RESTART);			// the number goes on: how much is missing is said to be unknown
	CHECK(regs[C7_LAYER2_TXRX_CTRL / 4] == txrx && regs[C7_FM_PTT / 4] == 0);
	hrc7000_air_tap_stop(&air);
	lrdcap_stop(&lrd_cap);
	CHECK(regs[C7_FM_PTT / 4] == 0);
	printf("air_tap_test: %d checks, %d failures\n", checks, failures);
	return failures != 0;
}
