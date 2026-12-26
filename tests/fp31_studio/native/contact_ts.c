// SPDX-License-Identifier: MIT
// Session 3's harness plus one setter it does not have: a contact with a timeslot, written by the firmware's own
// codeplug_set_contact (Session 8's S8-10). HOST: a simulated flash, no port.
#include "cps_core.c"

int s2_set_contact_ts(int i, const char *name, int type, uint32_t id, int ts)
{
	contact_t c;
	memset(&c, 0, sizeof c);
	strncpy(c.name, name, CODEPLUG_NAME_LEN);
	c.type = (uint8_t)type;
	c.id = id;
	c.timeslot = (uint8_t)ts;
	return codeplug_set_contact((uint16_t)i, &c);
}

int s2_contact_ts(int i)
{
	contact_t c;
	return codeplug_contact((uint16_t)i, &c) ? (int)c.timeslot : -1;
}
