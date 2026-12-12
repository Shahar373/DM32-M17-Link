# SPDX-License-Identifier: MIT
"""DM32 UI model and 240x320 renderer for M17Link screen design.

This is a design simulator: the screens, the navigation and the safety rules
the firmware UI must follow. Pixels are produced with Pillow's built-in bitmap
font, so output is deterministic and suitable for screenshot regression.
All station data shown is SYNTHETIC demo data.

Keys: UP DOWN LEFT RIGHT OK BACK MENU PTT P1 P2
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

W, H = 240, 320
THEMES = {
    "dark": dict(bg=(10, 12, 16), fg=(225, 230, 235), dim=(120, 128, 140), acc=(64, 170, 255),
                 ok=(80, 200, 120), warn=(255, 190, 40), bad=(240, 70, 70), bar=(28, 32, 40), sel=(40, 70, 110)),
    "light": dict(bg=(245, 246, 248), fg=(20, 22, 26), dim=(110, 116, 126), acc=(0, 100, 200),
                  ok=(20, 140, 60), warn=(180, 110, 0), bad=(200, 30, 30), bar=(220, 224, 230), sel=(190, 215, 245)),
}

MODES = ["FM", "DMR", "M17", "AIRBAND", "BCAST FM"]
AIRBAND = (108_000_000, 136_000_000)
BCAST = (65_000_000, 108_000_000)


def rx_only(hz: int) -> bool:
    return AIRBAND[0] <= hz < AIRBAND[1] or BCAST[0] <= hz < BCAST[1]


@dataclass
class Vfo:
    name: str
    hz: int
    mode: str
    detail: str = ""


@dataclass
class RadioState:
    screen: str = "home"
    stack: list = field(default_factory=list)
    cursor: int = 0
    theme: str = "dark"
    mode: str = "FM"
    vfo_a: Vfo = field(default_factory=lambda: Vfo("A", 145_500_000, "FM", "CTCSS 88.5"))
    vfo_b: Vfo = field(default_factory=lambda: Vfo("B", 433_475_000, "M17", "CAN 0  @ALL"))
    active: str = "A"
    transmitting: bool = False
    banner: str = ""
    tx_inhibit: bool = False            # lab RX-only build: always True
    callsign: str = "N0CALL"
    host_connected: bool = True
    host_tx_armed: bool = False
    host_arm_pending: bool = False
    scan_on: bool = False
    synthetic: bool = True
    last_heard: list = field(default_factory=lambda: [
        ("W1AW", "M17", "@ALL", "12:01"), ("N0CALL-7", "M17", "SMS", "11:58"),
        ("2425001", "DMR", "TG 91", "11:40"), ("K1ABC", "FM", "145.500", "11:12")])
    zones: list = field(default_factory=lambda: ["Local VHF", "M17 Lab", "DMR Hotspot", "Airband RX", "FM Radio"])
    zone: int = 0
    contacts: list = field(default_factory=lambda: [("W1AW", "M17"), ("@ALL", "M17"), ("Local TG", "DMR 2420"),
                                                    ("Worldwide", "DMR 91")])
    talkgroups: list = field(default_factory=lambda: [("91", "Worldwide", 1), ("2420", "Local", 2), ("9", "Local repeater", 2)])
    m17: dict = field(default_factory=lambda: dict(src="W1AW", dst="@ALL", can=0, mode="Voice 3200", fn=137,
                                                  ber=0.4, lich_ok=True, meta="Text: Hello M17",
                                                  sms=[("W1AW", "Test message 1"), ("N0CALL-7", "Shalom")]))
    diag: dict = field(default_factory=lambda: dict(batt="7.9 V", temp="31 C", rssi="-97 dBm", fw="m17link lab",
                                                   profile="lab-rx-only", uptime="00:42:10"))

    @property
    def vfo(self) -> Vfo:
        return self.vfo_a if self.active == "A" else self.vfo_b


# ---- navigation -------------------------------------------------------------
MENU = ["Mode", "Zones", "Contacts", "Talkgroups", "M17", "Scan", "Last Heard", "Host Link", "Diagnostics",
        "FM Repeater", "DMR Repeater", "Theme"]
MENU_TARGET = {"Mode": "mode", "Zones": "zones", "Contacts": "contacts", "Talkgroups": "talkgroups", "M17": "m17",
               "Scan": "scan", "Last Heard": "lastheard", "Host Link": "host", "Diagnostics": "diag",
               "FM Repeater": "fm_rpt", "DMR Repeater": "dmr_rpt", "Theme": "theme"}
LIST_LEN = {"menu": lambda s: len(MENU), "mode": lambda s: len(MODES), "zones": lambda s: len(s.zones),
            "contacts": lambda s: len(s.contacts), "talkgroups": lambda s: len(s.talkgroups),
            "lastheard": lambda s: len(s.last_heard), "m17": lambda s: 3, "theme": lambda s: 2}


def go(s: RadioState, screen: str) -> None:
    s.stack.append((s.screen, s.cursor))
    s.screen, s.cursor = screen, 0


def back(s: RadioState) -> None:
    if s.stack:
        s.screen, s.cursor = s.stack.pop()
    else:
        s.screen, s.cursor = "home", 0


def tx_denial(s: RadioState) -> str:
    """Why PTT is refused, '' if allowed. Mirrors the firmware's tx_check order."""
    if s.tx_inhibit:
        return "TX INHIBITED (RX-only build)"
    if s.vfo.mode == "AIRBAND" or AIRBAND[0] <= s.vfo.hz < AIRBAND[1]:
        return "AIRBAND - RX ONLY"
    if s.vfo.mode == "BCAST FM" or BCAST[0] <= s.vfo.hz < BCAST[1]:
        return "BROADCAST - RX ONLY"
    if s.vfo.mode == "M17" and not s.callsign:
        return "SET CALLSIGN FIRST"
    return ""


def key(s: RadioState, k: str, down: bool = True) -> RadioState:
    if k == "PTT":
        if down:
            why = tx_denial(s)
            s.transmitting, s.banner = (False, why) if why else (True, "")
        else:
            s.transmitting = False
        return s
    if not down:
        return s
    s.banner = ""
    if s.screen == "host_confirm":
        if k == "OK":           # the operator confirms on the radio itself
            s.host_tx_armed, s.host_arm_pending = True, False
            back(s)
        elif k == "BACK":
            s.host_arm_pending = False
            back(s)
        return s
    if k == "BACK":
        back(s)
        return s
    if k == "MENU":
        go(s, "menu")
        return s
    n = LIST_LEN.get(s.screen, lambda _s: 0)(s)
    if k in ("UP", "DOWN") and n:
        s.cursor = (s.cursor + (1 if k == "DOWN" else -1)) % n
        return s
    if s.screen == "home":
        if k == "P1":
            s.active = "B" if s.active == "A" else "A"
        elif k in ("UP", "DOWN"):
            step = 12_500 if s.vfo.mode in ("FM", "DMR", "M17") else 25_000
            s.vfo.hz += step if k == "UP" else -step
        return s
    if k != "OK":
        return s
    if s.screen == "menu":
        target = MENU_TARGET[MENU[s.cursor]]
        go(s, target)
    elif s.screen == "mode":
        m = MODES[s.cursor]
        s.vfo.mode = m
        if m == "AIRBAND" and not AIRBAND[0] <= s.vfo.hz < AIRBAND[1]:
            s.vfo.hz, s.vfo.detail = 118_100_000, "AM  25 kHz"
        if m == "BCAST FM" and not BCAST[0] <= s.vfo.hz < BCAST[1]:
            s.vfo.hz, s.vfo.detail = 100_000_000, "WFM stereo"
        s.screen, s.stack, s.cursor = (("airband" if m == "AIRBAND" else "bcast" if m == "BCAST FM" else "home"),
                                       [], 0)
    elif s.screen == "zones":
        s.zone = s.cursor
        back(s)
    elif s.screen == "scan":
        s.scan_on = not s.scan_on
    elif s.screen == "theme":
        s.theme = ["dark", "light"][s.cursor]
        back(s)
    elif s.screen == "m17":
        go(s, ["m17_status", "m17_sms", "m17_bert"][s.cursor])
    elif s.screen == "host":
        if s.host_tx_armed:
            s.host_tx_armed = False            # disarm is always one key
        elif s.host_arm_pending and not s.tx_inhibit:
            go(s, "host_confirm")
    return s


def host_arm_request(s: RadioState) -> None:
    """A TX_ARM_REQUEST from the host: never arms by itself."""
    if not s.tx_inhibit:
        s.host_arm_pending = True
        go(s, "host_confirm")


# ---- rendering --------------------------------------------------------------
_F = ImageFont.load_default()   # Pillow's built-in font; deterministic across platforms
try:
    _FL = ImageFont.load_default(size=22)
    _FM = ImageFont.load_default(size=14)
except TypeError:  # very old Pillow
    _FL = _FM = _F


def fmt_hz(hz: int) -> str:
    return f"{hz / 1e6:9.4f}".strip()


class Painter:
    def __init__(self, s: RadioState):
        self.s, self.c = s, THEMES[s.theme]
        self.img = Image.new("RGB", (W, H), self.c["bg"])
        self.d = ImageDraw.Draw(self.img)

    def text(self, x, y, t, col="fg", font=None):
        self.d.text((x, y), t, fill=self.c[col] if isinstance(col, str) else col, font=font or _F)

    def status_bar(self, title):
        s, c = self.s, self.c
        self.d.rectangle((0, 0, W, 18), fill=c["bar"])
        self.text(4, 3, title)
        right = ("TX" if s.transmitting else "RX") + ("  HOST" if s.host_connected else "")
        if s.host_tx_armed:
            right += " ARMED"
        self.text(W - 6 * len(right) - 6, 3, right, "bad" if s.transmitting or s.host_tx_armed else "dim")
        if s.synthetic:
            self.text(4, H - 14, "SYNTHETIC DEMO DATA", "dim")

    def softkeys(self, left, right):
        self.d.rectangle((0, H - 30, W, H - 16), fill=self.c["bar"])
        self.text(4, H - 28, left)
        self.text(W - 6 * len(right) - 4, H - 28, right)

    def banner(self):
        if self.s.banner:
            self.d.rectangle((6, 120, W - 6, 160), fill=self.c["bad"], outline=self.c["fg"])
            t = self.s.banner
            self.text(max(10, (W - 6 * len(t)) // 2), 134, t, (255, 255, 255))

    def listing(self, items, y0=26, h=22):
        for i, (a, b) in enumerate(items):
            y = y0 + i * h
            if y > H - 56:
                break
            if i == self.s.cursor:
                self.d.rectangle((2, y - 2, W - 2, y + h - 4), fill=self.c["sel"])
            self.text(8, y + 3, str(a))
            self.text(W - 6 * len(str(b)) - 8, y + 3, str(b), "dim")


def _vfo_box(p: Painter, v: Vfo, y: int, active: bool):
    c = p.c
    p.d.rectangle((4, y, W - 4, y + 78), outline=c["acc"] if active else c["dim"], width=2 if active else 1)
    p.text(10, y + 4, f"VFO {v.name}", "acc" if active else "dim")
    p.text(W - 6 * len(v.mode) - 12, y + 4, v.mode, "warn" if rx_only(v.hz) else "acc")
    p.text(10, y + 22, fmt_hz(v.hz), font=_FL)
    p.text(10, y + 54, v.detail, "dim")
    if rx_only(v.hz):
        p.text(W - 60, y + 54, "RX ONLY", "warn")


def render(s: RadioState) -> Image.Image:
    p = Painter(s)
    sc = s.screen
    if sc == "home":
        p.status_bar(f"{s.mode}  Z:{s.zones[s.zone]}")
        _vfo_box(p, s.vfo_a, 26, s.active == "A")
        _vfo_box(p, s.vfo_b, 112, s.active == "B")
        lh = s.last_heard[0]
        p.text(8, 200, "Last heard:", "dim")
        p.text(8, 216, f"{lh[0]}  {lh[1]}  {lh[2]}", font=_FM)
        if s.transmitting:
            p.d.rectangle((4, 240, W - 4, 262), fill=p.c["bad"])
            p.text(90, 245, "TRANSMIT", (255, 255, 255))
        p.softkeys("MENU", "P1: A/B")
    elif sc == "menu":
        p.status_bar("Menu")
        p.listing([(m, ">") for m in MENU], h=19)
        p.softkeys("BACK", "OK")
    elif sc == "mode":
        p.status_bar("Mode")
        notes = {"FM": "RX/TX", "DMR": "Tier II RX/TX", "M17": "RX/TX", "AIRBAND": "RX ONLY", "BCAST FM": "RX ONLY"}
        p.listing([(m, notes[m]) for m in MODES])
        p.softkeys("BACK", "SELECT")
    elif sc == "airband":
        p.status_bar("AIRBAND")
        p.d.rectangle((0, 20, W, 44), fill=p.c["warn"])
        p.text(48, 26, "AIRBAND - RX ONLY", (0, 0, 0))
        p.text(10, 60, fmt_hz(s.vfo.hz), font=_FL)
        p.text(10, 92, "AM  25 kHz / 8.33 kHz", "dim")
        p.text(10, 112, "Squelch 3   RSSI -101 dBm", "dim")
        p.text(10, 140, "Transmit is disabled in this", "dim")
        p.text(10, 154, "band by firmware and board.", "dim")
        p.softkeys("MENU", "UP/DN tune")
    elif sc == "bcast":
        p.status_bar("BROADCAST FM")
        p.d.rectangle((0, 20, W, 44), fill=p.c["warn"])
        p.text(42, 26, "BROADCAST FM - RX ONLY", (0, 0, 0))
        p.text(10, 60, fmt_hz(s.vfo.hz), font=_FL)
        p.text(10, 92, "WFM  RDA5807M receiver", "dim")
        p.softkeys("MENU", "UP/DN seek")
    elif sc == "zones":
        p.status_bar("Zones")
        p.listing([(z, "*" if i == s.zone else "") for i, z in enumerate(s.zones)])
        p.softkeys("BACK", "SELECT")
    elif sc == "contacts":
        p.status_bar("Contacts")
        p.listing(s.contacts)
        p.softkeys("BACK", "EDIT")
    elif sc == "talkgroups":
        p.status_bar("Talkgroups")
        p.listing([(f"TG {a}  {b}", f"TS{t}") for a, b, t in s.talkgroups])
        p.softkeys("BACK", "EDIT")
    elif sc == "lastheard":
        p.status_bar("Last Heard")
        p.listing([(f"{a} {b}", f"{c} {d}") for a, b, c, d in s.last_heard])
        p.softkeys("BACK", "DETAIL")
    elif sc == "m17":
        p.status_bar("M17")
        p.listing([("Stream status", ">"), ("Messages (SMS)", f"{len(s.m17['sms'])}"), ("BERT", ">")])
        p.softkeys("BACK", "OK")
    elif sc == "m17_status":
        m = s.m17
        p.status_bar("M17 Stream")
        rows = [("SRC", m["src"]), ("DST", m["dst"]), ("CAN", m["can"]), ("Mode", m["mode"]), ("FN", m["fn"]),
                ("LICH", "OK" if m["lich_ok"] else "BAD"), ("BER est.", f"{m['ber']:.1f} %"), ("META", m["meta"])]
        for i, (a, b) in enumerate(rows):
            p.text(8, 28 + i * 20, a, "dim")
            p.text(80, 28 + i * 20, str(b))
        p.text(8, 196, "BER is an FEC estimate, not measured", "dim")
        p.softkeys("BACK", "")
    elif sc == "m17_sms":
        p.status_bar("M17 Messages")
        for i, (a, b) in enumerate(s.m17["sms"]):
            p.text(8, 30 + i * 36, a, "acc")
            p.text(8, 44 + i * 36, b)
        p.softkeys("BACK", "NEW")
    elif sc == "m17_bert":
        p.status_bar("M17 BERT")
        p.text(8, 30, "Receiver BERT (PRBS9)", "dim")
        p.text(8, 50, "Bits 39373  Errors 0", font=_FM)
        p.text(8, 72, "Measured BER 0.000 %   SYNC", "ok")
        p.text(8, 100, "TX BERT needs host arming", "dim")
        p.softkeys("BACK", "RESET")
    elif sc == "scan":
        p.status_bar("Scan")
        p.text(8, 40, "Zone: " + s.zones[s.zone])
        p.text(8, 64, "State: " + ("SCANNING" if s.scan_on else "stopped"), "ok" if s.scan_on else "dim")
        p.text(8, 88, "Resume: carrier  Dwell 150 ms", "dim")
        p.softkeys("BACK", "STOP" if s.scan_on else "START")
    elif sc == "diag":
        p.status_bar("Diagnostics")
        for i, (a, b) in enumerate(s.diag.items()):
            p.text(8, 28 + i * 20, a, "dim")
            p.text(90, 28 + i * 20, b)
        p.softkeys("BACK", "")
    elif sc == "host":
        p.status_bar("Host Link")
        rows = [("Link", "KISS M17 v0.1 + M17L v1" if s.host_connected else "not connected"),
                ("Port", "UART 115200"), ("Host TX", "ARMED" if s.host_tx_armed else
                                           "pending" if s.host_arm_pending else "disarmed"),
                ("Build", "RX-only" if s.tx_inhibit else "TX capable")]
        for i, (a, b) in enumerate(rows):
            p.text(8, 30 + i * 22, a, "dim")
            p.text(80, 30 + i * 22, b, "bad" if b == "ARMED" else "fg")
        p.softkeys("BACK", "DISARM" if s.host_tx_armed else ("REVIEW" if s.host_arm_pending else ""))
    elif sc == "host_confirm":
        p.status_bar("Host Link")
        p.d.rectangle((10, 60, W - 10, 220), outline=p.c["bad"], width=2)
        p.text(24, 74, "Allow the connected computer", font=_F)
        p.text(24, 90, "to transmit with this radio?")
        p.text(24, 116, f"Callsign: {s.callsign}", "acc")
        p.text(24, 134, f"Channel:  {fmt_hz(s.vfo.hz)} {s.vfo.mode}")
        p.text(24, 160, "Disarms on power-off, channel", "dim")
        p.text(24, 174, "change or DISARM.", "dim")
        p.softkeys("BACK: no", "OK: allow")
    elif sc == "fm_rpt":
        p.status_bar("FM Repeater")
        rows = [("Name", "Local VHF RPT"), ("RX", "145.6250"), ("TX", "145.0250 (-600k)"), ("Tone TX", "CTCSS 88.5"),
                ("Tone RX", "off"), ("Power", "Low"), ("Bandwidth", "12.5 kHz")]
        p.listing(rows)
        p.softkeys("BACK", "EDIT")
    elif sc == "dmr_rpt":
        p.status_bar("DMR Repeater")
        rows = [("Name", "DMR Local"), ("RX", "438.6125"), ("TX", "431.0125"), ("Color code", "1"),
                ("Timeslot", "2"), ("Contact", "TG 2420"), ("RX group", "Local")]
        p.listing(rows)
        p.softkeys("BACK", "EDIT")
    elif sc == "theme":
        p.status_bar("Theme")
        p.listing([("Dark", "*" if s.theme == "dark" else ""), ("Light", "*" if s.theme == "light" else "")])
        p.softkeys("BACK", "SELECT")
    else:
        p.status_bar(sc)
    p.banner()
    return p.img
