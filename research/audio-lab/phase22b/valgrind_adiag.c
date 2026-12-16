// SPDX-License-Identifier: MIT
// Phase 22B: drives libadiag_native through every take kind, monitor, cancel and exit, for valgrind (HOST).
//   gcc -O1 -g valgrind_adiag.c -o vg -ldl -lm
//   LIB=tools/audio-lab/build/native/libadiag_native.so valgrind --error-exitcode=3 --leak-check=full ./vg
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
typedef void *(*fnew)(void); typedef int (*finit)(void*, uint8_t*, uint32_t, int);
typedef int (*f1)(void*); typedef int (*frs)(void*, uint32_t, int); typedef int (*fmb)(void*, const int16_t*, const int16_t*);
typedef int (*fps)(void*, int); typedef int (*fpb)(void*, int16_t*); typedef void (*fv)(void*);
int main(void) {
  void *L = dlopen(getenv("LIB"), RTLD_NOW); if (!L) { puts(dlerror()); return 2; }
  fnew n = (fnew)dlsym(L, "ah_new"); finit in = (finit)dlsym(L, "ah_init"); frs rs = (frs)dlsym(L, "ah_record_start");
  fmb mb = (fmb)dlsym(L, "ah_mic_block"); f1 stop = (f1)dlsym(L, "ah_record_stop"); f1 ps = (f1)dlsym(L, "ah_process_step");
  fps pst = (fps)dlsym(L, "ah_play_start"); fpb pb = (fpb)dlsym(L, "ah_play_block"); fv ex = (fv)dlsym(L, "ah_exit");
  fv fr = (fv)dlsym(L, "ah_free"); fv cancel = (fv)dlsym(L, "ah_cancel"); f1 mon = (f1)dlsym(L, "ah_monitor_start");
  static uint8_t pool[20000]; int16_t raw[160] = {0}, pcm[160] = {0}, out[160]; unsigned s = 1;
  void *h = n();
  int kinds[] = {0, 1, 2, 3}, plays[4][3] = {{0,1,2},{0,-1,-1},{1,-1,-1},{2,-1,-1}};
  for (int rep = 0; rep < 3; rep++) for (int k = 0; k < 4; k++) {
    in(h, pool, sizeof pool, 1);
    mon(h); for (int b = 0; b < 5; b++) mb(h, raw, pcm); cancel(h);
    rs(h, 0, kinds[k]);
    for (int b = 0; b < 101; b++) {
      for (int i = 0; i < 160; i++) { s = s * 1103515245u + 12345u; pcm[i] = (int16_t)(8000 * sin((b * 160 + i) * 0.07) + (int)(s >> 20) - 2048); raw[i] = pcm[i] / 8 + 2750; }
      if (mb(h, raw, pcm) <= 0) break;
    }
    stop(h); while (ps(h) > 0) {}
    for (int p = 0; p < 3; p++) if (plays[k][p] >= 0) { pst(h, plays[k][p]); while (pb(h, out) > 0) {} }
    ex(h);
  }
  fr(h); dlclose(L); puts("ok"); return 0;
}
