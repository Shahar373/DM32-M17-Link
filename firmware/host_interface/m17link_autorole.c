/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
#include "m17link_autorole.h"

#if M17L_ROLE_AUTO
#include <string.h>

static uint32_t get_u32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3]; }
static uint8_t *put_u16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; return p + 2; }

static bool host_quiet(const m17l_port_t *port)
{
#if M17L_RX_HOLD
    return m17l_port_held(port);         /* the session is kept for a reception only */
#else
    (void)port;
    return false;
#endif
}

static bool live(const m17l_port_t *port) { return m17l_port_session(port) && !host_quiet(port); }

void m17l_ar_init(m17l_autorole_t *a, const m17l_ar_env_t *env)
{
    memset(a, 0, sizeof *a);
    a->attach_result = M17L_ATTACH_NEVER;
    a->ptt_seen = env->ptt_events;
    a->starved_seen = env->starved;
}

bool m17l_ar_hold(const m17l_autorole_t *a) { return a->hold; }

static void drop(m17l_autorole_t *a, uint8_t why)
{
    a->attached = false;
    a->nonce = 0;
    a->lost_why = why;
}

/* What is wrong with the attach in force, M17L_ROLEWHY_NONE when nothing is */
static uint8_t attach_fault(const m17l_autorole_t *a, const m17l_port_t *port)
{
    if (!live(port)) return M17L_ROLEWHY_NO_SESSION;
    if (port->tnc.breaks != a->breaks) return M17L_ROLEWHY_NOT_ATTACHED;      /* another program holds the port */
    if (!port->tnc.declared) return M17L_ROLEWHY_NOT_DECLARED;
    if (port->tnc.cfg.own_src != a->call || port->generation != a->generation) return M17L_ROLEWHY_CALLSIGN;
    if (!m17_tnc_present(&port->tnc, M17_TNC_PRESENT_MS)) return M17L_ROLEWHY_STALE;
    return M17L_ROLEWHY_NONE;
}

static uint8_t missing(const m17l_autorole_t *a, const m17l_port_t *port)
{
    if (a->policy != M17L_POLICY_AUTO) return M17L_ROLEWHY_MANUAL;
    if (!live(port)) return M17L_ROLEWHY_NO_SESSION;
    if (a->hold) return M17L_ROLEWHY_LOCAL_PTT;
    if (!port->tnc.declared) return M17L_ROLEWHY_NOT_DECLARED;
    if (!a->attached)
        return a->attach_result == M17L_ATTACH_CALLSIGN || a->attach_result == M17L_ATTACH_NO_STATION ? M17L_ROLEWHY_CALLSIGN :
               a->attach_result == M17L_ATTACH_CAPS ? M17L_ROLEWHY_CAPS :
               a->lost_why == M17L_ROLEWHY_STALE || a->lost_why == M17L_ROLEWHY_CALLSIGN ? a->lost_why : M17L_ROLEWHY_NOT_ATTACHED;
    return a->deferred ? M17L_ROLEWHY_BUSY : M17L_ROLEWHY_NONE;
}

static void settle(m17l_autorole_t *a, m17l_role_t *r, m17l_port_t *port, const m17l_ar_env_t *env)
{
    static const uint8_t fixed[M17L_POLICY_COUNT] = { M17L_DEVROLE_HANDHELD, M17L_DEVROLE_HANDHELD, M17L_DEVROLE_GATEWAY, M17L_DEVROLE_PC };
    uint8_t want = fixed[a->policy];

    a->deferred = false;
    if (a->policy == M17L_POLICY_AUTO && a->attached) want = M17L_DEVROLE_GATEWAY;
    if (want != r->role) {
        if (a->policy == M17L_POLICY_AUTO && want == M17L_DEVROLE_GATEWAY &&
            (env->busy || env->ptt || port->tnc.state == M17_TNC_STREAM || port->tnc.draining || port->tnc.pkt_open)) {
            a->deferred = true;
        } else {
            if (a->policy == M17L_POLICY_AUTO && r->role == M17L_DEVROLE_GATEWAY) a->losses++;
            (void)m17l_role_set(r, port, want);      /* drops the permission and what the computer queued; arms nothing */
        }
    }
    a->evidence = (uint8_t)((live(port) ? M17L_REV_SESSION : 0) | (live(port) && port->tnc.declared ? M17L_REV_DECLARED : 0) |
                            (a->attached ? M17L_REV_ATTACHED | M17L_REV_CALLSIGN | M17L_REV_CAPS : 0) |
                            (live(port) && m17_tnc_present(&port->tnc, M17_TNC_PRESENT_MS) ? M17L_REV_FRESH : 0));
    a->why = missing(a, port);
}

void m17l_ar_poll(m17l_autorole_t *a, m17l_role_t *r, m17l_port_t *port, const m17l_ar_env_t *env)
{
    uint16_t pressed = (uint16_t)(env->ptt_events - a->ptt_seen);

    bool starved = env->starved != a->starved_seen;

    a->ptt_seen = env->ptt_events;
    a->starved_seen = env->starved;
    a->ptt_count = (uint16_t)(a->ptt_count + pressed);
    if (a->hold && (!m17l_port_session(port) || port->tnc.breaks != a->breaks)) a->hold = false;     /* that program is gone, and its permission */
    if (a->attached) {
        uint8_t why = attach_fault(a, port);
        if (why != M17L_ROLEWHY_NONE) {
            drop(a, why);
            m17l_port_disarm(port);
        } else if (pressed != 0 || env->ptt || starved) {       /* the operator first: nothing of the computer's goes out behind this call */
            drop(a, M17L_ROLEWHY_LOCAL_PTT);
            a->hold = true;
            m17l_port_disarm(port);
        }
    }
    settle(a, r, port, env);
}

bool m17l_ar_policy(m17l_autorole_t *a, m17l_role_t *r, m17l_port_t *port, const m17l_ar_env_t *env, uint8_t policy, uint8_t source)
{
    if (policy >= M17L_POLICY_COUNT) return false;
    if (policy != a->policy) m17l_port_disarm(port);     /* as any change of role, also when the role in force stays the same */
    a->policy = policy;
    a->source = source;
    settle(a, r, port, env);
    return true;
}

static uint8_t attach(m17l_autorole_t *a, m17l_port_t *port, const m17l_ar_env_t *env, const uint8_t *q)
{
    uint32_t nonce = get_u32(q + 12);
    uint64_t call = 0;
    bool again;

    if (q[0] != M17L_ATTACH_VERSION) return M17L_ATTACH_BAD_VERSION;
    if (q[1] != M17L_ROLE_GATEWAY) return M17L_ATTACH_BAD_ROLE;
    for (int i = 0; i < 6; i++) call = call << 8 | q[2 + i];
    if (a->attached && nonce == a->nonce && call == a->call && (get_u32(q + 8) & M17L_HOSTCAP_REQUIRED) == M17L_HOSTCAP_REQUIRED &&
        m17_tnc_asked(&port->tnc))
        return M17L_ATTACH_OK;           /* the same one, asked again because its answer was lost */
    again = nonce == 0 || nonce == a->last_nonce;
    if (nonce != 0) a->last_nonce = nonce;
    if (a->attached) {                   /* a new one ends the old one, whatever becomes of it */
        drop(a, M17L_ROLEWHY_NOT_ATTACHED);
        m17l_port_disarm(port);
    }
    if (port->tnc.cfg.own_src == 0) return M17L_ATTACH_NO_STATION;
    if (call != port->tnc.cfg.own_src) return M17L_ATTACH_CALLSIGN;
    if ((get_u32(q + 8) & M17L_HOSTCAP_REQUIRED) != M17L_HOSTCAP_REQUIRED) return M17L_ATTACH_CAPS;
    if (again || !m17_tnc_asked(&port->tnc)) return M17L_ATTACH_STALE;     /* or a request out of its sequence */
    if (!port->tnc.declared) return M17L_ATTACH_NOT_DECLARED;
    if (env->ptt || env->ptt_events != a->ptt_seen || env->starved != a->starved_seen) return M17L_ATTACH_LOCAL_PTT;
    m17l_port_disarm(port);              /* a permission given before the attach was given to something else */
    a->attached = true;
    a->hold = false;
    a->nonce = nonce;
    a->call = call;
    a->generation = port->generation;
    a->breaks = port->tnc.breaks;
    a->lost_why = M17L_ROLEWHY_NONE;
    return M17L_ATTACH_OK;
}

static void encode(const m17l_autorole_t *a, const m17l_role_t *r, const m17l_port_t *port, uint8_t *p)
{
    uint32_t age = (uint32_t)(port->ops.now_ms(port->ops.ctx) - port->tnc.seen_ms) / 100u;

    p[0] = M17L_ROLEREC_VERSION;
    p[1] = a->policy;
    p[2] = r->role;
    p[3] = a->policy != M17L_POLICY_AUTO ? a->source : r->role == M17L_DEVROLE_GATEWAY ? M17L_ROLESRC_AUTO : M17L_ROLESRC_DEFAULT;
    p[4] = a->evidence;
    p[5] = a->why;
    p[6] = (uint8_t)((a->attached ? M17L_RRF_ATTACHED : 0) | (a->hold ? M17L_RRF_PTT_HOLD : 0) | (a->deferred ? M17L_RRF_DEFERRED : 0));
    p[7] = 0;                            /* PTT priority: local */
    p[8] = a->attach_result;
    p[9] = 0;
    p = put_u16(p + 10, !live(port) || age > 0xFFFEu ? 0xFFFFu : age);
    p = put_u16(p, a->nonce >> 16);
    p = put_u16(p, a->nonce);
    p = put_u16(p, a->ptt_count);
    (void)put_u16(p, a->losses);
}

size_t m17l_ar_op(m17l_autorole_t *a, m17l_role_t *r, m17l_port_t *port, const m17l_ar_env_t *env, uint8_t opcode,
                  const uint8_t *args, const uint8_t **out)
{
    size_t n = 0;

    if (opcode == M17L_OP_HOST_ATTACH) {
        a->rec[n++] = a->attach_result = attach(a, port, env, args);
    } else if (opcode == M17L_OP_HOST_DETACH) {
        if (a->attached && get_u32(args) == a->nonce) {
            drop(a, M17L_ROLEWHY_NOT_ATTACHED);
            m17l_port_disarm(port);
        }
    } else if (opcode != M17L_OP_ROLE_GET) {
        return 0;
    }
    settle(a, r, port, env);
    encode(a, r, port, a->rec + n);
    *out = a->rec;
    return n + M17L_ROLEREC_LEN;
}
#endif
