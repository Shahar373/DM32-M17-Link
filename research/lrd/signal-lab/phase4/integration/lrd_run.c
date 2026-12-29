// SPDX-License-Identifier: MIT
// The caller's place in this prototype: switches the receiver on and takes what it hears, from the radio task's own loop. A product puts its messenger here. No menu, no
// setting, nothing stored: the pair is a made-up number, and a message ends in this file's memory, where only a debugger sees it.
#include "lrd_port.h"
#include "lrd50.h"

#define TEST_PAIR 7654321u

static struct {
	bool open;
	volatile uint32_t heard, at_ms;
	volatile bool position;
	lrd_port_msg_t last;
	lrd_pos_t pos;
	char text[161];
} r;

static void put(char **p, const char *end, uint32_t c)
{
	char *q = *p;
	if (end - q < 4) return;
	if (c < 0x80) *q++ = (char)c;
	else if (c < 0x800) { *q++ = (char)(0xC0 | c >> 6); *q++ = (char)(0x80 | (c & 63)); }
	else { *q++ = (char)(0xE0 | c >> 12); *q++ = (char)(0x80 | (c >> 6 & 63)); *q++ = (char)(0x80 | (c & 63)); }
	*p = q;
}

__attribute__((noinline)) void lrd_run(uint32_t now_ms)
{
	if (!r.open) {
		static const uint32_t pair[1] = { TEST_PAIR };
		lrd_port_peers(pair, 1);
		lrd_port_on(true);
		r.open = true;
	}
	if (!lrd_port_take(&r.last))
		return;
	r.heard++;
	r.at_ms = now_ms;
	r.position = lrd_pos_get(r.last.bits, &r.pos);
	if (r.position)
		return;
	lrd_text_t t;
	char *p = r.text;
	lrd_text_open(&t, r.last.bits, r.last.nbits);
	for (int32_t c; (c = lrd_text_next(&t)) > 0; )
		put(&p, r.text + sizeof r.text, (uint32_t)c);
	*p = 0;
}
