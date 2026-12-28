// SPDX-License-Identifier: MIT
// Only for the build trial: calls every door of lrd_svc.h once, so that the linker keeps it and the stack check sees it. A product's glue takes this file's place (the
// messenger, the display, the transmitter). It transmits nothing: the tones go nowhere.
#include "lrd_svc.h"
#include "lrd50.h"
#include <string.h>

static volatile struct {
	uint8_t cmd;
	uint8_t result;
	uint32_t pair[8];
	char text[161];                 // 40 characters or more of Hebrew, UTF-8: the messenger has this already
} io;

void lrd_trial_poll(uint32_t now)
{
	const uint8_t c = io.cmd;
	uint8_t bits[56] = { 0 };
	lrd_note_t n;
	io.cmd = 0;
	switch (c) {
	case 1: io.result = lrd_svc_on(true, now); break;
	case 2: io.result = lrd_svc_on(false, now); break;
	case 3: lrd_svc_peers((const uint32_t *)io.pair, 8); break;
	case 4: {
		int k = lrd_text_put((const char *)io.text, 7, false, bits, KMAX - LRD_CRC);
		io.result = k > 0 && lrd_svc_send(now, io.pair[0], 7, bits, (unsigned)k, 30000, true);
		break;
	}
	case 5: {
		lrd_pos_t p = { .kind = LRD_GPS, .number = 7, .lat = (int32_t)io.pair[1], .lon = (int32_t)io.pair[2], .alt = 30, .battery = 80 };
		lrd_pos_put(&p, bits);
		io.result = lrd_svc_send(now, io.pair[0], 7, bits, 72, 15000, false);
		break;
	}
	case 6: lrd_svc_normal_over(now, 7, false, true); break;
	case 7: lrd_svc_cancel(now); break;
	case 8: io.result = (uint8_t)lrd_svc_tx((uint8_t *)io.text, 132); break;
	case 9: io.result = lrd_svc_heard_normally(io.pair[0], 7, bits, (unsigned)lrd_text_put((const char *)io.text, 7, false, bits, KMAX - LRD_CRC)); break;
	default: break;
	}
	lrd_svc_poll(now);
	while (lrd_svc_take(&n)) {
		io.result = n.result;
		if (n.kind)
			continue;
		lrd_pos_t p;
		if (lrd_pos_get(n.bits, &p)) {
			io.pair[1] = (uint32_t)p.lat;
			io.pair[2] = (uint32_t)p.lon;
		} else {
			lrd_text_t t;
			unsigned i = 0;
			int32_t ch;
			lrd_text_open(&t, n.bits, n.nbits);
			while ((ch = lrd_text_next(&t)) > 0 && i < sizeof io.text - 3) {
				if (ch < 0x80) io.text[i++] = (char)ch;
				else if (ch < 0x800) { io.text[i++] = (char)(0xC0 | ch >> 6); io.text[i++] = (char)(0x80 | (ch & 63)); }
				else { io.text[i++] = (char)(0xE0 | ch >> 12); io.text[i++] = (char)(0x80 | (ch >> 6 & 63)); io.text[i++] = (char)(0x80 | (ch & 63)); }
			}
			io.text[i] = 0;
		}
	}
}
