# SPDX-License-Identifier: MIT
"""Gateway status "GWS1": OFFLINE reference encoder/decoder (RC2.3 Phase C4 proposal, EXPERIMENTAL).

Not on air and not connected to any transmit path. Design and alternatives: docs/rc2-3/PHASE_C4.md, "GWS1".

GWS1 is a 6-byte body for a NEW VD type (provisional 10; unassigned, and today's firmware drops unknown types). It
goes from the vehicle Gateway to the one field handheld, directed (LSF destination = the handheld), VD flags 0: no
ACK request, never acknowledged, not encrypted and not authenticated. 48 bits, most significant first:

====  ===========  ==================================================================================
bits  field        encoding
====  ===========  ==================================================================================
2     version      0 (a decoder refuses any other value)
2     host         Gateway software <-> its radio:     0 unknown, 1 connected, 2 degraded, 3 disconnected
2     radio        radio backend health:               0 unknown, 1 ok, 2 degraded, 3 unavailable
2     service      Gateway service health:             0 unknown, 1 ok, 2 degraded, 3 failing
2     internet     Internet reachability:              0 unknown, 1 connected, 2 degraded, 3 disconnected
2     bridge       chat bridge (Telegram today):       0 unknown / not configured, 1 online, 2 degraded, 3 offline
3     pos_src      Gateway position source: 0 unknown, 1 none, 2 configured (stationary, typed in),
                   3 GNSS fix, 4 GNSS without fix, 5 simulated, 6-7 malformed
6     status_age   age of the OLDEST measurement above when the body was built: 2 s steps 0-61 (0-122 s),
                   62 older than 122 s, 63 unknown
8     caps         capability bits (CAPS); bit 7 reserved (sent 0, ignored)
4     sw_major     Gateway software major version 0-14, 15 unknown
4     sw_minor     minor version 0-14, 15 unknown (14 also means "14 or later")
4     boot_epoch   Gateway start counter modulo 16: a change means the Gateway restarted
7     reserved     sent as 0, ignored by a decoder (room for a later revision of version 0)
====  ===========  ==================================================================================

Rules a decoder applies (and the C decoder ``m17l_gws1.c`` mirrors byte for byte):

* every health field is a *report by the Gateway about itself*, measured ``status_age`` before it was built. The
  receiver adds the time since it received the packet; past ``STALE_S`` the whole report is STALE and no field may be
  shown as Connected/OK.
* ``bridge`` other than 0 without the ``chat_bridge`` capability is malformed;
* uptime, position and the Gateway's own RSSI measurement are not here: they travel in DT1 (role gateway) and D1.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

VD_TYPE_PROPOSED = 10
LEN = 6
VERSION = 0
FIELDS = (("version", 2), ("host", 2), ("radio", 2), ("service", 2), ("internet", 2), ("bridge", 2),
          ("pos_src", 3), ("status_age", 6), ("caps", 8), ("sw_major", 4), ("sw_minor", 4), ("boot_epoch", 4),
          ("reserved", 7))
assert sum(w for _, w in FIELDS) == LEN * 8

HEALTH = ("host", "radio", "service", "internet", "bridge")
# per-field names of codes 1..3; code 0 is always None (unknown)
STATES = {"host": ("connected", "degraded", "disconnected"), "radio": ("ok", "degraded", "unavailable"),
          "service": ("ok", "degraded", "failing"), "internet": ("connected", "degraded", "disconnected"),
          "bridge": ("online", "degraded", "offline")}
POS_SRC = {0: None, 1: "none", 2: "configured", 3: "gnss_fix", 4: "gnss_no_fix", 5: "simulated"}
POS_SRC_CODE = {v: k for k, v in POS_SRC.items()}
CAPS = ("rx_v1", "rx_d1", "rx_dt1", "chat_bridge", "text_relay", "return_d1", "return_dt1")
AGE_STEP, AGE_MAX, AGE_OLDER, AGE_UNKNOWN = 2, 61, 62, 63
VER_UNKNOWN = 15
STALE_S = 300          # receiver-side: report age + status_age beyond this = STALE (shown, never as current)


class GWS1Error(ValueError):
    pass


@dataclass(frozen=True)
class GWS1:
    host: Optional[str] = None
    radio: Optional[str] = None
    service: Optional[str] = None
    internet: Optional[str] = None
    bridge: Optional[str] = None
    pos_src: Optional[str] = None
    status_age_s: Optional[float] = None
    status_age_older: bool = False
    caps: tuple = field(default_factory=tuple)
    sw_major: Optional[int] = None
    sw_minor: Optional[int] = None
    boot_epoch: int = 0


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise GWS1Error(msg)


def encode(g: GWS1) -> bytes:
    v = dict(version=VERSION, reserved=0)
    for k in HEALTH:
        s = getattr(g, k)
        _check(s is None or s in STATES[k], f"{k} state {s!r}")
        v[k] = 0 if s is None else STATES[k].index(s) + 1
    _check(g.pos_src in POS_SRC_CODE, "position source")
    v["pos_src"] = POS_SRC_CODE[g.pos_src]
    if g.status_age_s is None:
        v["status_age"] = AGE_UNKNOWN
    else:
        _check(g.status_age_s >= 0, "status age >= 0")
        v["status_age"] = min(int(g.status_age_s) // AGE_STEP, AGE_OLDER)
    bad = set(g.caps) - set(CAPS)
    _check(not bad, f"unknown capability {sorted(bad)}")
    v["caps"] = sum(1 << CAPS.index(c) for c in g.caps)
    _check(g.bridge is None or "chat_bridge" in g.caps, "bridge state without the chat_bridge capability")
    for k in ("sw_major", "sw_minor"):
        x = getattr(g, k)
        _check(x is None or 0 <= x < VER_UNKNOWN, f"{k} 0-14")
        v[k] = VER_UNKNOWN if x is None else x
    _check(0 <= g.boot_epoch <= 15, "boot epoch 0-15")
    v["boot_epoch"] = g.boot_epoch
    n = 0
    for name, w in FIELDS:
        n = (n << w) | v[name]
    return n.to_bytes(LEN, "big")


def fields(body: bytes) -> dict:
    """The raw field codes (for tests and the golden vectors)."""
    _check(isinstance(body, (bytes, bytearray)) and len(body) == LEN, f"GWS1 body is {LEN} bytes")
    n, v, shift = int.from_bytes(bytes(body), "big"), {}, LEN * 8
    for name, w in FIELDS:
        shift -= w
        v[name] = (n >> shift) & ((1 << w) - 1)
    return v


def decode(body: bytes) -> GWS1:
    v = fields(body)
    _check(v["version"] == VERSION, f"unknown version {v['version']}")
    _check(v["pos_src"] in POS_SRC, f"position source code {v['pos_src']}")
    caps = tuple(c for i, c in enumerate(CAPS) if v["caps"] >> i & 1)      # bit 7 ignored
    _check(v["bridge"] == 0 or "chat_bridge" in caps, "bridge state without the chat_bridge capability")
    age = v["status_age"]
    return GWS1(**{k: None if v[k] == 0 else STATES[k][v[k] - 1] for k in HEALTH},
                pos_src=POS_SRC[v["pos_src"]],
                status_age_s=None if age == AGE_UNKNOWN else age * AGE_STEP, status_age_older=age == AGE_OLDER,
                caps=caps, sw_major=None if v["sw_major"] == VER_UNKNOWN else v["sw_major"],
                sw_minor=None if v["sw_minor"] == VER_UNKNOWN else v["sw_minor"], boot_epoch=v["boot_epoch"])


# ---- receiver-side view ---------------------------------------------------------------------------------------
CONNECTED, DEGRADED, DISCONNECTED, UNKNOWN, STALE = "connected", "degraded", "disconnected", "unknown", "stale"
NOT_CONFIGURED = "not_configured"
_VIEW = {1: CONNECTED, 2: DEGRADED, 3: DISCONNECTED}


def view(g: Optional[GWS1], rx_age_s: Optional[float], *, stale_s: float = STALE_S) -> dict:
    """What a display may show for each health field: CONNECTED / DEGRADED / DISCONNECTED / UNKNOWN / STALE.

    ``rx_age_s``: seconds since the handheld received the report (None: never). The effective age is that plus the
    report's own ``status_age``; an unknown status age makes every value UNKNOWN except a negative one (a remote
    "disconnected" is still worth showing, marked unconfirmed). Past ``stale_s`` everything is STALE: an old
    "connected" is never shown as current connectivity. Not authenticated: callers label it "reported".
    """
    if g is None or rx_age_s is None:
        return {k: UNKNOWN for k in HEALTH} | {"age_s": None, "authenticated": False}
    if g.status_age_older:
        age = None
    elif g.status_age_s is None:
        age = None
    else:
        age = rx_age_s + g.status_age_s
    out: dict = {"age_s": age, "authenticated": False}
    stale = (age is None and rx_age_s > stale_s) or (age is not None and age > stale_s)
    for k in HEALTH:
        s = getattr(g, k)
        code = 0 if s is None else STATES[k].index(s) + 1
        if k == "bridge" and "chat_bridge" not in g.caps:
            out[k] = NOT_CONFIGURED    # a fact about the Gateway's setup, not a connectivity claim
        elif stale:
            out[k] = STALE
        elif code == 0:
            out[k] = UNKNOWN
        elif age is None and code == 1:
            out[k] = UNKNOWN           # "connected" with no known measurement time is not a current indication
        else:
            out[k] = _VIEW[code]
    return out
