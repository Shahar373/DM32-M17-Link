/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* The shared RAM block: see m17l_pool.h. Builds empty without M17L_SHARED_POOL. */
#include "m17l_pool.h"

#ifdef M17L_SHARED_POOL
#include <string.h>
#if defined(M17L_POOL_HOST)		/* host tests: one thread */
#define LOCK() ((void)0)
#define UNLOCK() ((void)0)
#else
#include "FreeRTOS.h"
#include "task.h"
#define LOCK() taskENTER_CRITICAL()
#define UNLOCK() taskEXIT_CRITICAL()
#endif

static uint8_t pool[M17L_SHARED_POOL] __attribute__((aligned(8)));
static volatile uint8_t owner;

void *m17l_pool_claim(m17l_pool_owner_t who, size_t need)
{
	if (who == M17L_POOL_FREE || need > sizeof pool)
		return NULL;
	LOCK();
	int mine = owner == M17L_POOL_FREE;
	if (mine)
		owner = (uint8_t)who;
	UNLOCK();
	/* free means wiped: zero at start, and every release leaves it so */
	return mine ? pool : NULL;
}

void m17l_pool_release(m17l_pool_owner_t who)
{
	if (who == M17L_POOL_FREE || owner != (uint8_t)who)
		return;
	memset(pool, 0, sizeof pool);	/* still the owner's: outside the lock, 8 KB is too long to hold interrupts off */
	owner = M17L_POOL_FREE;
}

m17l_pool_owner_t m17l_pool_owner(void) { return (m17l_pool_owner_t)owner; }
#endif
