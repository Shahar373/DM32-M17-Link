/* SPDX-License-Identifier: MIT */
#include "m17l_rdry.h"

#include <string.h>

void m17l_rdry_init(m17l_rdry_t *d, uint32_t now_ms)
{
    memset(d, 0, sizeof *d);
    (void)m17l_rpol_init(&d->pol, NULL, now_ms, M17L_RPOL_BOOT_TOKENS);
    d->fix_age_s = M17L_RPOL_UNKNOWN;
}

int m17l_rdry_set_cfg(m17l_rdry_t *d, const m17l_rcfg_t *cfg)
{
    return m17l_rpol_set_cfg(&d->pol, cfg);
}

void m17l_rdry_step(m17l_rdry_t *d, const m17l_rpol_in_t *in)
{
    m17l_rpol_check(&d->pol, in, &d->last);
    /* dry run: whatever was recommended is not sent, so it is cancelled at once (nothing is consumed) */
    m17l_rpol_cancel(&d->pol, M17L_RPOL_POS);
    m17l_rpol_cancel(&d->pol, M17L_RPOL_TEL);
    d->checks++;
    if (d->last.pos != 0) {
        d->last_why = d->last.pos;
        if (!d->prev_pos)
            d->recs_pos++;
    }
    if (d->last.tel && !d->prev_tel)
        d->recs_tel++;
    d->prev_pos = d->last.pos != 0;
    d->prev_tel = d->last.tel;
    d->battery = in->battery;
    uint32_t age = in->now_ms - in->fix_ms;
    d->fix_valid = in->fix && age < 0x80000000u;
    d->fix_age_s = d->fix_valid ? age / 1000u : M17L_RPOL_UNKNOWN;
}

void m17l_rdry_diag(const m17l_rdry_t *d, m17l_rdry_diag_t *o)
{
    memset(o, 0, sizeof *o);
    o->why = d->last.pos;
    o->pos_hold = d->last.pos_hold;
    o->tel = d->last.tel;
    o->tel_hold = d->last.tel_hold;
    o->move = d->last.move;
    o->battery = d->battery;
    o->sharing = m17l_rcfg_dst(&d->pol.cfg) != 0;
    o->fix_valid = d->fix_valid;
    o->fix_age_s = d->fix_age_s;
    uint32_t b = m17l_rpol_pos_budget_wait_s(&d->pol), i = m17l_rpol_interval_wait_s(&d->pol, d->battery);
    o->next_pos_s = b > i ? b : i;
    o->next_tel_s = m17l_rpol_tel_budget_wait_s(&d->pol);
    o->tokens = m17l_rpol_tokens(&d->pol);
    o->pos_in_hour = m17l_rpol_pos_in_hour(&d->pol);
    o->tel_in_hour = m17l_rpol_tel_in_hour(&d->pol);
    o->checks = d->checks;
    o->recs_pos = d->recs_pos;
    o->recs_tel = d->recs_tel;
    o->commits_pos = d->pol.commits_pos;
    o->commits_tel = d->pol.commits_tel;
    o->last_why = d->last_why;
}
