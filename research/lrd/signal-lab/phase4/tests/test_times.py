"""From the counters to a statement: the text as the radio's debug link would give it, and what experiments/lrd_times.py makes of it. HOST, a made-up clock"""
import ctypes as C
import subprocess

import pytest
from conftest import P4


@pytest.fixture(scope="module")
def view(tree, tmp_path_factory):
    d = tmp_path_factory.mktemp("view")
    (d / "main.c").write_text("""#include "lrd_port.h"
#include "debuglink/dl_fmt.h"
static lrd_port_stats_t s;
const lrd_port_stats_t *lrd_port_stats(void) { return &s; }
void lrd_port_view(dl_text_t *t);
lrd_port_stats_t *stats(void) { return &s; }
unsigned long text(char *b, unsigned long cap) { dl_text_t t; dl_text_init(&t, b, cap); lrd_port_view(&t); return t.full ? 0 : t.len; }
void block(unsigned state, unsigned modem, unsigned lrd)
{
	const unsigned both = modem + lrd;
	s.blocks += state != 0;
	s.t[state].n++; s.t[state].sum_us += lrd;
	if (lrd > s.t[state].max_us) s.t[state].max_us = lrd;
	s.both_us += both;
	if (both > s.both_max_us) s.both_max_us = both;
	s.hist[both < 31000 ? both / 1000 : 31]++;
}
""")
    so = d / "v.so"
    subprocess.run(["cc", "-Wall", "-Werror", "-shared", "-fPIC", "-DLRD_TIMES=1", f"-I{P4 / 'integration'}", f"-I{tree / 'core'}", "-o", str(so), str(d / "main.c"), str(P4 / "integration/lrd_view.c"), str(tree / "core/debuglink/dl_fmt.c")], check=True)
    x = C.CDLL(str(so))
    x.text.restype, x.text.argtypes, x.stats.restype = C.c_ulong, [C.c_char_p, C.c_ulong], C.c_void_p

    def text(cap=1000):
        b = C.create_string_buffer(2000)
        n = x.text(b, cap)
        return b.raw[:n].decode()
    return x, text


def test_text_and_verdict(view):
    import lrd_times as T
    x, text = view
    a = T.read(text())
    for i in range(1000):
        x.block(1 if i < 900 else 2, 3000, 2000 if i < 900 else 1000)
    r = T.load(a, T.read(text()))
    assert r["blocks"] == 1000 and r["modem_pct"] == pytest.approx(3000 / 320) and r["lrd_search_pct"] == pytest.approx(2000 / 320) and r["lrd_data_pct"] == pytest.approx(1000 / 320) and r["lrd_decode_pct"] is None
    assert r["both_pct"] == pytest.approx(4900 / 320) and r["mean_under_30_pct"] and r["every_block_under_30_pct"] and r["over_31_ms"] == 0
    b = T.read(text())
    x.block(3, 12000, 5000)                             # one long block: the mean stays, the gate as written does not
    r = T.load(b, T.read(text()))
    assert r["blocks"] == 1 and not r["every_block_under_30_pct"] and r["no_block_longer_than_its_time"] and r["longest_since_start_ms"] == 17
    x.block(3, 30000, 9000)
    r = T.load(b, T.read(text()))
    assert r["over_31_ms"] == 1 and not r["no_block_longer_than_its_time"]
    with pytest.raises(ValueError):                     # the wrong way round: as after a new start
        T.load(T.read(text()), b)


def test_widest_values_fit_and_a_cut_reply_is_refused(view):
    import lrd_times as T
    x, text = view
    C.memset(x.stats(), 0xFF, 4 * 4 + 2 * 4 + 5 * 12 + 8 + 64)
    t = text()
    assert len(t) <= 512                                # half a reply
    with pytest.raises(ValueError):
        T.read(t[:t.index("lrd.hist")])
    with pytest.raises(ValueError):
        T.read("hd.call=0\n")
