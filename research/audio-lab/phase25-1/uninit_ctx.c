// PR #12 review: m17l_adiag_init() on a context that is not zeroed (e.g. a stack or reused buffer) trusts a->state and
// calls m17l_adiag_exit(), which memsets a->pool for a->pool_len bytes. HOST demo with a stale-but-plausible context.
#include <string.h>
#include <stdio.h>
#include "m17l_adiag.h"
int main(void)
{
    static uint8_t pool[64];
    m17l_adiag_t a;
    memset(&a, 0, sizeof a);
    a.state = M17L_ADIAG_READY;   /* stale value */
    a.pool = pool; a.pool_len = 4096;  /* stale length larger than the real buffer */
    m17l_adiag_init(&a, pool, sizeof pool, NULL);
    puts("returned");
    return 0;
}
