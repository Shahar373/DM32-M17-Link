/* SPDX-License-Identifier: MIT */
/*
 * RC2.3 Phase B: the reporting policy in DRY-RUN mode (EXPERIMENTAL, CONFIG_M17LINK_RC23).
 *
 * Runs m17l_rpol on the radio's real inputs (m17l_rsrc.h) and keeps read-only diagnostics. It never commits: after
 * each check it cancels what was recommended, so no allowance is ever consumed, nothing is queued and nothing is
 * sent (this module has no transmit path). Because nothing is committed, the policy never learns of a "last report":
 * after sharing is on, the recommendation it shows is the first one (FIRST) once the budgets allow it, and the next
 * eligible time is the budget's alone. Commits and cancels in a real sequence are exercised by the unit tests only.
 */
#ifndef M17L_RDRY_H
#define M17L_RDRY_H

#include <stdbool.h>
#include <stdint.h>

#include "m17l_rpol.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    m17l_rpol_t pol;
    m17l_rpol_rec_t last;      /* the last check */
    uint8_t last_why;          /* the last position recommendation (m17l_rpol_why_t), 0 none yet */
    bool prev_pos, prev_tel, fix_valid;
    uint8_t battery;
    uint32_t fix_age_s;        /* M17L_RPOL_UNKNOWN without a fix */
    uint32_t checks, recs_pos, recs_tel;   /* recommendations, counted once per episode */
} m17l_rdry_t;

typedef struct {
    uint8_t why, pos_hold, tel, tel_hold, move, battery;
    bool sharing, fix_valid;
    uint32_t fix_age_s;
    uint32_t next_pos_s;       /* until the budgets and the interval allow a position (0: now) */
    uint32_t next_tel_s;
    unsigned tokens, pos_in_hour, tel_in_hour;
    uint32_t checks, recs_pos, recs_tel;
    uint32_t commits_pos, commits_tel;     /* always 0 in a dry run: nothing is consumed */
    uint8_t last_why;
} m17l_rdry_diag_t;

/* At start-up: sharing OFF, bucket M17L_RPOL_BOOT_TOKENS (0). */
void m17l_rdry_init(m17l_rdry_t *d, uint32_t now_ms);
int m17l_rdry_set_cfg(m17l_rdry_t *d, const m17l_rcfg_t *cfg);
void m17l_rdry_step(m17l_rdry_t *d, const m17l_rpol_in_t *in);
void m17l_rdry_diag(const m17l_rdry_t *d, m17l_rdry_diag_t *out);

#ifdef __cplusplus
}
#endif

#endif
