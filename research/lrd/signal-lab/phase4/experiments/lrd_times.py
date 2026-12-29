# SPDX-License-Identifier: MIT
"""What the time counters of a radio say (integration/lrd_view.c): python lrd_times.py BEFORE.txt AFTER.txt
Two replies of the debug link's section m17_rx, saved as text, from the same start of the radio and at most 30 minutes apart. Needs nothing but Python. Opens no radio.
Prints the load of the ordinary modem and of LRD, the longest block since the radio was started, and each part of gate G3's processor line apart. NO SUCH FILE EXISTS YET: nothing was measured."""
import sys

BLOCK = 32000                                           # us between two blocks; the ring holds two
LIMIT = 9600                                            # 30 % of a block
KEYS = ("blocks", "bursts", "off_us", "search_us", "data_us", "decode_us", "both_us", "hist")


def read(text):
    v = dict(x.strip().split("=", 1) for x in text.splitlines() if x.startswith("lrd.") and "=" in x)
    v = {k[4:]: [int(q) for q in x.split(",")] for k, x in v.items()}
    if any(k not in v for k in KEYS) or len(v["hist"]) != 32:
        raise ValueError("not a whole reply of a build with LRD_TIMES: " + ", ".join(k for k in KEYS if k not in v or (k == "hist" and len(v[k]) != 32)) + " missing")
    return v


def load(a, b):
    """Two readings -> what happened between them"""
    d = lambda k, i=0: (b[k][i] - a[k][i]) % 2 ** 32                                                          # noqa: E731
    states = ("off", "search", "data", "decode")
    n = sum(d(f"{s}_us") for s in states)               # every block that the modem handled, whether or not LRD did
    if n == 0:
        raise ValueError("no block between the two readings")
    if n > 60000 or any(x < y for x, y in zip(b["hist"], a["hist"])) or any(b[k][0] < a[k][0] for k in ("blocks", *(f"{s}_us" for s in states))):
        raise ValueError("the radio was started again between the readings, or they are more than 32 minutes apart")
    h = [y - x for x, y in zip(a["hist"], b["hist"])]
    if 65535 in b["hist"] or sum(h) != n:
        raise ValueError("a place of the histogram is full (65535), then start the radio again and read earlier; or a reading fell into the middle of a block, then read once more")
    lrd = sum(d(f"{s}_us", 1) for s in states)
    both = d("both_us")
    out = dict(blocks=n, minutes=n * BLOCK / 6e7, modem_pct=(both - lrd) / n / BLOCK * 100, lrd_pct=lrd / n / BLOCK * 100, both_pct=both / n / BLOCK * 100, over_10_ms_pct=sum(h[10:]) / n * 100, over_31_ms=h[31],
               longest_since_start_ms=b["both_us"][1] / 1000, rested_pct=(b["blocks"][1] - a["blocks"][1]) / n * 100, gaps=d("blocks", 2), bursts_read=b["bursts"][1] - a["bursts"][1])
    for s in states[1:]:
        k = d(f"{s}_us")
        out[f"lrd_{s}_pct"] = d(f"{s}_us", 1) / k / BLOCK * 100 if k else None
        out[f"lrd_{s}_longest_since_start_ms"] = b[f"{s}_us"][2] / 1000 if k else None
    out["mean_under_30_pct"] = both < LIMIT * n
    out["every_block_under_30_pct"] = b["both_us"][1] < LIMIT                    # gate G3 as it is written: the busiest half
    out["no_block_longer_than_its_time"] = b["both_us"][1] < BLOCK
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        r = load(*(read(open(p, encoding="utf-8", errors="replace").read()) for p in sys.argv[1:]))
    except (ValueError, OSError) as e:
        sys.exit(f"cannot say: {e}")
    for k, v in r.items():
        print(f"{k:34} {'-' if v is None else v if not isinstance(v, float) else f'{v:.2f}'}")
