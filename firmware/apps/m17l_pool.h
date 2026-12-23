/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* One RAM block for features that never run at the same time (FP3 resource study, docs/fp3/RESOURCE_STUDY.md).
 * The Audio Test's recording pool is 8 KB of static RAM that idles outside its screen; HD DATA for the handheld needs
 * 5.4 KB while a data session is open. With M17L_SHARED_POOL (its size in bytes) both take the one block here, in turns:
 *   - m17l_pool_claim gives the whole block, zeroed, to one owner, or NULL while another owner has it. It never waits
 *     and never takes the block away from its owner.
 *   - m17l_pool_release by the owner wipes it and frees it; from anybody else it does nothing.
 * The owner stops every other task and callback that uses the block before it releases. Claim and release from tasks,
 * not from interrupts. Not for codec, modem or interrupt data that must exist while another owner runs. */
#ifndef M17L_POOL_H
#define M17L_POOL_H

#include <stddef.h>
#include <stdint.h>

typedef enum { M17L_POOL_FREE = 0, M17L_POOL_AUDIO_TEST = 1, M17L_POOL_HD_DATA = 2,
               M17L_POOL_HD_TEST = 3 } m17l_pool_owner_t;

/* need: the bytes the owner will use; more than the block holds is refused. 8-byte aligned */
void *m17l_pool_claim(m17l_pool_owner_t who, size_t need);
void m17l_pool_release(m17l_pool_owner_t who);
m17l_pool_owner_t m17l_pool_owner(void);

#endif
