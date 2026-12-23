# SPDX-License-Identifier: MIT
"""TEST STUB with the interface of the IMBE library that the HD package loads. It is NOT a speech codec: a frame carries its mean level and
decodes to a square wave of that level. It exists so that the path around a codec can be tested where the real one is not installed."""
import shutil
import subprocess

SRC = r"""
#include <stdlib.h>
#include <string.h>
void *shim_open(int bps) { return bps == 4400 ? malloc(1) : 0; }
void shim_close(void *h) { free(h); }
void shim_encode(void *h, const short *pcm, unsigned char *out) {
    long s = 0; for (int i = 0; i < 160; i++) s += abs(pcm[i]);
    memset(out, 0x5A, 11); out[0] = (unsigned char)(s / 160 / 128);
}
void shim_decode(void *h, const unsigned char *in, short *pcm) { for (int i = 0; i < 160; i++) pcm[i] = (short)((i / 20 % 2 ? 1 : -1) * (in[0] + 1) * 64); }
"""


def build(folder) -> str | None:
    cc = shutil.which("cc") or shutil.which("gcc")
    if not cc:
        return None
    src, lib = folder / "stub.c", folder / "libstub_not_imbe.so"
    src.write_text(SRC)
    subprocess.run([cc, "-shared", "-fPIC", "-o", str(lib), str(src)], check=True)
    return str(lib)
