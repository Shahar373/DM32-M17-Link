/* SPDX-License-Identifier: MIT */
#include "m17l_rpol.h"

#include <string.h>

#define HOUR_S 3600u
#define CREDIT_MAX (M17L_RPOL_BUCKET * M17L_RPOL_REFILL_MS)

/* ---------------------------------------------------------------- clock and rolling windows */
static void ring_prune(uint16_t *t, uint8_t cap, uint8_t *head, uint8_t *n, uint32_t now_s)
{
    while (*n > 0 && (uint16_t)((uint16_t)now_s - t[*head]) >= HOUR_S) {
        *head = (uint8_t)((*head + 1u) % cap);
        (*n)--;
    }
}

static void ring_add(uint16_t *t, uint8_t cap, uint8_t head, uint8_t *n, uint32_t now_s)
{
    t[(head + *n) % cap] = (uint16_t)now_s;
    (*n)++;
}

static void tick(m17l_rpol_t *p, uint32_t now_ms)
{
    uint32_t dt = p->ticked ? now_ms - p->last_tick_ms : 0u;   /* unsigned: correct across the rollover */
    if (dt >= 0x80000000u)
        dt = 0;          /* a clock that went backwards: no refill, nothing ages (conservative) */
    p->ticked = true;
    p->last_tick_ms = now_ms;
    uint32_t ms = p->mono_rem_ms + dt;
    p->mono_s += ms / 1000u;
    p->mono_rem_ms = (uint16_t)(ms % 1000u);
    p->credit_ms = dt >= CREDIT_MAX || p->credit_ms + dt >= CREDIT_MAX ? CREDIT_MAX : p->credit_ms + dt;
    if (dt >= HOUR_S * 1000u) {          /* everything counted is older than an hour (and mod-65536 ages would lie) */
        p->pos_n = p->tel_n = 0;
    }
    ring_prune(p->pos_t, M17L_RPOL_POS_PER_HOUR, &p->pos_head, &p->pos_n, p->mono_s);
    ring_prune(p->tel_t, M17L_RPOL_TEL_PER_HOUR, &p->tel_head, &p->tel_n, p->mono_s);
}

unsigned m17l_rpol_pos_in_hour(const m17l_rpol_t *p) { return p->pos_n; }
unsigned m17l_rpol_tel_in_hour(const m17l_rpol_t *p) { return p->tel_n; }

unsigned m17l_rpol_tokens(const m17l_rpol_t *p) { return p->credit_ms / M17L_RPOL_REFILL_MS; }

static uint32_t ring_wait_s(const m17l_rpol_t *p, const uint16_t *t, uint8_t head, uint8_t n, uint8_t cap)
{
    if (n < cap)
        return 0;
    uint16_t age = (uint16_t)((uint16_t)p->mono_s - t[head]);
    return age >= HOUR_S ? 0u : HOUR_S - age;
}

uint32_t m17l_rpol_pos_budget_wait_s(const m17l_rpol_t *p)
{
    uint32_t b = p->credit_ms >= M17L_RPOL_REFILL_MS ? 0u
                 : (M17L_RPOL_REFILL_MS - p->credit_ms + 999u) / 1000u;
    uint32_t r = ring_wait_s(p, p->pos_t, p->pos_head, p->pos_n, M17L_RPOL_POS_PER_HOUR);
    return b > r ? b : r;
}

uint32_t m17l_rpol_tel_budget_wait_s(const m17l_rpol_t *p)
{
    return ring_wait_s(p, p->tel_t, p->tel_head, p->tel_n, M17L_RPOL_TEL_PER_HOUR);
}

uint32_t m17l_rpol_interval_wait_s(const m17l_rpol_t *p, uint8_t battery)
{
    const m17l_rcfg_t *c = &p->cfg;
    if (!p->have_last || c->mode == M17L_RMODE_MANUAL)
        return 0;
    uint32_t k = c->lowbat == M17L_LOWBAT_REDUCE && battery == M17L_BAT_LOW ? 2u : 1u;
    uint32_t every = (c->mode == M17L_RMODE_FIXED ? c->fixed_s
                      : p->move == M17L_MOVE_STATIONARY ? c->stationary_s
                      : p->move == M17L_MOVE_WALKING ? c->walking_s : c->vehicle_s) * k;
    uint32_t el = p->mono_s - p->last_s;
    return el >= every ? 0u : every - el;
}

static bool pos_allowed(const m17l_rpol_t *p)
{
    return p->credit_ms >= M17L_RPOL_REFILL_MS && p->pos_n < M17L_RPOL_POS_PER_HOUR;
}

/* ---------------------------------------------------------------- configuration */
static void forget_reports(m17l_rpol_t *p)
{
    p->have_last = false;
    p->turn_n = 0;
    p->recovery = false;
    p->pend_pos = p->pend_tel = false;
    /* the DT1 interval is NOT restarted (Phase B): consecutive DT1 reports stay >= devtel_s apart whatever the
       configuration does, which keeps them within 12 in any rolling hour across reboots too */
}

int m17l_rpol_init(m17l_rpol_t *p, const m17l_rcfg_t *cfg, uint32_t now_ms, uint8_t boot_tokens)
{
    if (p == NULL || boot_tokens > M17L_RPOL_BUCKET)
        return M17L_RPOL_E_ARG;
    m17l_rcfg_t c;
    if (cfg == NULL)
        m17l_rcfg_defaults(&c);
    else
        c = *cfg;
    if (m17l_rcfg_check(&c) != M17L_RCFG_OK)
        return M17L_RPOL_E_CFG;
    memset(p, 0, sizeof *p);
    p->cfg = c;
    p->credit_ms = (uint32_t)boot_tokens * M17L_RPOL_REFILL_MS;
    p->move = p->last_move = M17L_MOVE_STATIONARY;
    tick(p, now_ms);
    /* the start counts as a DT1 just sent: the rolling window is lost with the RAM, so the first DT1 waits one interval
       and the 12-per-hour limit holds across a reboot (owner decision, Phase B) */
    p->have_tel = true;
    p->tel_last_s = p->mono_s;
    return M17L_RPOL_OK;
}

int m17l_rpol_set_cfg(m17l_rpol_t *p, const m17l_rcfg_t *cfg)
{
    if (p == NULL || cfg == NULL)
        return M17L_RPOL_E_ARG;
    if (m17l_rcfg_check(cfg) != M17L_RCFG_OK)
        return M17L_RPOL_E_CFG;          /* the running configuration stays */
    bool was_on = m17l_rcfg_dst(&p->cfg) != 0, on = m17l_rcfg_dst(cfg) != 0;
    bool route = m17l_rcfg_dst(&p->cfg) != m17l_rcfg_dst(cfg) || p->cfg.loc_format != cfg->loc_format;
    p->cfg = *cfg;
    if (!on || !was_on || route)
        forget_reports(p);               /* a new destination or format starts with a first report; budgets stay */
    if (!cfg->devtel)
        p->pend_tel = false;
    return M17L_RPOL_OK;
}

/* ---------------------------------------------------------------- inputs */
static void observe(m17l_rpol_t *p, const m17l_rpol_in_t *in, bool fresh)
{
    if (in->speed_cmps != M17L_RPOL_UNKNOWN) {
        p->spd[p->spd_i] = in->speed_cmps > 0xFFFFu ? 0xFFFFu : (uint16_t)in->speed_cmps;
        p->spd_i = (uint8_t)((p->spd_i + 1u) % 5u);
        if (p->spd_n < 5u)
            p->spd_n++;
        uint32_t sum = 0;
        for (uint8_t i = 0; i < p->spd_n; i++)
            sum += p->spd[i];
        uint32_t mean = sum / p->spd_n;
        p->move = mean < M17L_RPOL_STILL_CMPS ? M17L_MOVE_STATIONARY
                  : mean < M17L_RPOL_WALK_CMPS ? M17L_MOVE_WALKING : M17L_MOVE_VEHICLE;
    }                                    /* unknown speed: the movement class stays */
    if (!fresh) {
        if (!p->nofix) {
            p->nofix = true;
            p->nofix_since_s = p->mono_s;
        }
    } else {
        if (p->nofix && p->have_last && p->mono_s - p->nofix_since_s >= M17L_RPOL_RECOVERY_S)
            p->recovery = true;
        p->nofix = false;
    }
    if (fresh && p->have_last && p->move != M17L_MOVE_STATIONARY && in->course_cdeg < 36000u &&
        p->last_course < 36000u) {
        uint32_t d = in->course_cdeg > p->last_course ? in->course_cdeg - p->last_course
                                                      : p->last_course - in->course_cdeg;
        if (d > 18000u)
            d = 36000u - d;
        p->turn_n = d >= M17L_RPOL_TURN_CDEG ? (uint8_t)(p->turn_n < 255u ? p->turn_n + 1u : 255u) : 0u;
    } else {
        p->turn_n = 0;
    }
}

static bool fresh_fix(const m17l_rpol_in_t *in)
{
    uint32_t age = in->now_ms - in->fix_ms;
    return in->fix && age < 0x80000000u && age <= M17L_RPOL_STALE_S * 1000u;
}

/* ---------------------------------------------------------------- decisions */
static uint8_t position(m17l_rpol_t *p, const m17l_rpol_in_t *in, bool fresh, uint8_t *hold)
{
    const m17l_rcfg_t *c = &p->cfg;
    bool reduce = c->lowbat == M17L_LOWBAT_REDUCE;
    if (m17l_rcfg_dst(c) == 0) { *hold = M17L_HOLD_OFF; return 0; }
    if (c->mode == M17L_RMODE_MANUAL) { *hold = M17L_HOLD_MANUAL; return 0; }
    if (p->pend_pos) { *hold = M17L_HOLD_PENDING; return 0; }
    if (!in->fix) { *hold = M17L_HOLD_NO_FIX; return 0; }
    if (!fresh) { *hold = M17L_HOLD_STALE; return 0; }
    if (reduce && in->battery == M17L_BAT_CRITICAL) { *hold = M17L_HOLD_BATTERY; return 0; }
    uint32_t k = reduce && in->battery == M17L_BAT_LOW ? 2u : 1u;
    uint8_t why = 0;
    if (!p->have_last) {
        why = M17L_RWHY_FIRST;
    } else {
        uint32_t el = p->mono_s - p->last_s;
        if (c->mode == M17L_RMODE_FIXED) {
            why = el >= c->fixed_s * k ? M17L_RWHY_PERIODIC : 0;
        } else {
            uint8_t ev = p->recovery ? M17L_RWHY_RECOVERY
                       : p->turn_n >= M17L_RPOL_TURN_CHECKS ? M17L_RWHY_TURN
                       : p->last_move != M17L_MOVE_STATIONARY && p->move == M17L_MOVE_STATIONARY ? M17L_RWHY_STOP
                       : p->last_move == M17L_MOVE_STATIONARY && p->move != M17L_MOVE_STATIONARY ? M17L_RWHY_START
                       : M17L_RWHY_NONE;
            uint32_t every = (p->move == M17L_MOVE_STATIONARY ? c->stationary_s
                              : p->move == M17L_MOVE_WALKING ? c->walking_s : c->vehicle_s) * k;
            if (ev != M17L_RWHY_NONE && el >= c->event_min_s * k)
                why = ev;
            else if (el >= every)
                why = M17L_RWHY_PERIODIC;
            else if (ev != M17L_RWHY_NONE) {
                *hold = M17L_HOLD_SPACING;
                return 0;
            }
        }
    }
    if (why == 0) { *hold = M17L_HOLD_WAIT; return 0; }
    if (in->busy) { *hold = M17L_HOLD_BUSY; return 0; }
    if (!pos_allowed(p)) { *hold = M17L_HOLD_BUDGET; return 0; }
    *hold = M17L_HOLD_NONE;
    return why;
}

static bool telemetry(m17l_rpol_t *p, const m17l_rpol_in_t *in, uint8_t *hold)
{
    const m17l_rcfg_t *c = &p->cfg;
    bool reduce = c->lowbat == M17L_LOWBAT_REDUCE;
#if M17L_RC23_TX
    /* DT1 goes to the configured Gateway only (Phase C2): legacy radios drop it and it names the Gateway's tag. The
       dry-run images (no M17L_RC23_TX) keep the Phase B model unchanged */
    if (c->sharing != M17L_SHARE_DIRECTED || m17l_rcfg_dst(c) == 0 || !c->devtel) {
        *hold = M17L_HOLD_OFF;
        return false;
    }
#else
    if (m17l_rcfg_dst(c) == 0 || !c->devtel) { *hold = M17L_HOLD_OFF; return false; }
#endif
    if (p->pend_tel) { *hold = M17L_HOLD_PENDING; return false; }
    if (reduce && in->battery == M17L_BAT_CRITICAL) { *hold = M17L_HOLD_BATTERY; return false; }
    uint32_t k = reduce && in->battery == M17L_BAT_LOW ? 2u : 1u;
    if (p->have_tel && p->mono_s - p->tel_last_s < c->devtel_s * k) { *hold = M17L_HOLD_WAIT; return false; }
    if (in->busy) { *hold = M17L_HOLD_BUSY; return false; }
    if (p->tel_n >= M17L_RPOL_TEL_PER_HOUR) { *hold = M17L_HOLD_BUDGET; return false; }
    *hold = M17L_HOLD_NONE;
    return true;
}

void m17l_rpol_check(m17l_rpol_t *p, const m17l_rpol_in_t *in, m17l_rpol_rec_t *rec)
{
    memset(rec, 0, sizeof *rec);
    if (p == NULL || in == NULL)
        return;
    tick(p, in->now_ms);
    bool fresh = fresh_fix(in);
    observe(p, in, fresh);
    rec->pos = position(p, in, fresh, &rec->pos_hold);
    if (rec->pos != 0) {
        p->pend_pos = true;               /* recommended once; nothing consumed until commit */
        p->pend_why = rec->pos;
        p->pend_move = p->move;
        p->pend_course = in->course_cdeg;
    }
    rec->tel = telemetry(p, in, &rec->tel_hold);
    if (rec->tel)
        p->pend_tel = true;
    rec->move = p->move;
    rec->dst = m17l_rcfg_dst(&p->cfg);
    rec->loc_format = p->cfg.loc_format;
}

/* ---------------------------------------------------------------- commit / cancel */
static void reported(m17l_rpol_t *p, uint8_t move, uint32_t course)
{
    p->have_last = true;
    p->last_s = p->mono_s;
    p->last_move = move;
    p->last_course = course;
    p->turn_n = 0;
    p->recovery = false;
}

int m17l_rpol_commit(m17l_rpol_t *p, uint8_t kind, uint32_t now_ms)
{
    if (p == NULL)
        return M17L_RPOL_E_ARG;
    tick(p, now_ms);
    switch (kind) {
    case M17L_RPOL_POS:
        if (!p->pend_pos)
            return M17L_RPOL_E_STATE;
        if (!pos_allowed(p)) {            /* cannot happen after a recommendation (allowances only grow) */
            p->pend_pos = false;
            return M17L_RPOL_E_BUDGET;
        }
        p->credit_ms -= M17L_RPOL_REFILL_MS;
        ring_add(p->pos_t, M17L_RPOL_POS_PER_HOUR, p->pos_head, &p->pos_n, p->mono_s);
        p->commits_pos++;
        p->pend_pos = false;
        reported(p, p->pend_move, p->pend_course);
        return M17L_RPOL_OK;
    case M17L_RPOL_TEL:
        if (!p->pend_tel)
            return M17L_RPOL_E_STATE;
        if (p->tel_n >= M17L_RPOL_TEL_PER_HOUR) {
            p->pend_tel = false;
            return M17L_RPOL_E_BUDGET;
        }
        ring_add(p->tel_t, M17L_RPOL_TEL_PER_HOUR, p->tel_head, &p->tel_n, p->mono_s);
        p->commits_tel++;
        p->pend_tel = false;
        p->have_tel = true;
        p->tel_last_s = p->mono_s;
        return M17L_RPOL_OK;
    case M17L_RPOL_MANUAL:
        p->pend_pos = false;              /* a manual report supersedes an automatic one; no automatic allowance */
        reported(p, p->move, M17L_RPOL_UNKNOWN);
        return M17L_RPOL_OK;
    default:
        return M17L_RPOL_E_ARG;
    }
}

int m17l_rpol_charge(m17l_rpol_t *p, uint8_t kind, uint32_t now_ms)
{
    if (p == NULL)
        return M17L_RPOL_E_ARG;
    tick(p, now_ms);
    if (kind == M17L_RPOL_POS) {
        /* the bucket may be short by then: the transmission happened, so the rolling hour counts it and the bucket
           goes no lower than empty (credit is unsigned) */
        p->credit_ms = p->credit_ms >= M17L_RPOL_REFILL_MS ? p->credit_ms - M17L_RPOL_REFILL_MS : 0u;
        if (p->pos_n >= M17L_RPOL_POS_PER_HOUR)
            return M17L_RPOL_E_BUDGET;   /* cannot happen: it was allowed when recommended and windows only empty */
        ring_add(p->pos_t, M17L_RPOL_POS_PER_HOUR, p->pos_head, &p->pos_n, p->mono_s);
        p->commits_pos++;
        return M17L_RPOL_OK;
    }
    if (kind == M17L_RPOL_TEL) {
        if (p->tel_n >= M17L_RPOL_TEL_PER_HOUR)
            return M17L_RPOL_E_BUDGET;
        ring_add(p->tel_t, M17L_RPOL_TEL_PER_HOUR, p->tel_head, &p->tel_n, p->mono_s);
        p->commits_tel++;
        p->have_tel = true;
        p->tel_last_s = p->mono_s;
        return M17L_RPOL_OK;
    }
    return M17L_RPOL_E_ARG;
}

void m17l_rpol_cancel(m17l_rpol_t *p, uint8_t kind)
{
    if (p == NULL)
        return;
    if (kind == M17L_RPOL_POS)
        p->pend_pos = false;
    else if (kind == M17L_RPOL_TEL)
        p->pend_tel = false;
}

bool m17l_rpol_manual_ok(m17l_rpol_t *p, const m17l_rpol_in_t *in)
{
    if (p == NULL || in == NULL)
        return false;
    tick(p, in->now_ms);
    if (m17l_rcfg_dst(&p->cfg) == 0 || !fresh_fix(in))
        return false;
    return !p->have_last || p->mono_s - p->last_s >= M17L_RPOL_MANUAL_MIN_S;
}
