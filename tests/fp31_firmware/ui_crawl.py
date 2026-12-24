"""Walk every menu of the FP3.1 Hebrew-only simulator (tests/host/uiSimFp31) from Home and collect what each screen draws.

SIMULATION, SYNTHETIC. A list screen is opened row by row; a screen already seen (same name and same texts) is not opened
again. Every other screen is a leaf. Nothing here talks to a radio.

    python3 tests/fp31_firmware/ui_crawl.py SIMULATOR [GEOMETRY]   prints a summary and every finding
"""
import re
import subprocess
import sys
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor

SETUP = ("m17 m17contacts gps:fix m17apps:gps,32.7940,34.9890 m17apps:gpsx,250,4,90,9,3 m17apps:pwr,2,3 "
         "m17apps:rgw,4X1ABC hdset:data dlmode:m17 wait:500")
MAX_DEPTH = 7       # the UI's own stack is eight frames
PER_NAME = 14       # distinct screens kept of one kind (the channel editor of every channel says nothing new)
CONTENT = {"channels", "zones", "contacts", "chpick", "chzones", "zone"}    # lists of the codeplug: the first rows are enough

# Latin words the radio may show (docs/fp31/HEBREW_UX.md HE-1): protocols, standards, codecs, units, key names, programs and
# file names. No verb, no sentence
ALLOWED = set("""
M17 M17Link MLink DMR FM AM VFO CAN GPS GNSS UTC RSSI RX TX PTT VOX HD LIVE DATA ONLY IMBE Codec2 Codec AMBE DVSI BSD OFL MIT
KISS PPP CPS APRS USB IP PC Web Control Debug Link SMS TOT CTCSS DCS SQ TS CC TG ID CRC SNR BER LSF NVRAM RAM CPU MCU SDR UHF VHF
LED AGC DTMF RDAC NMEA AFSK IDs OK MHz kHz Hz dBm dB km kmh mV ms Mhz min sec WIDE ALL All CTX FIND QUICK Fast NATO
RadioFoundry qdmr rfoundry baseband codeplug Spleen JetBrains Mono Noto Sans CJK SC Clause FreeRTOS CMSIS mbelib Preview FP3 FP DT1 D1 GWS1 V1 V2 v1
SHA ISR irq bit BCL TFTP WDT RMS dBFS law stack dmrrf HRC HRC7000 HRC5000 GD32 GD Apps SIM uiSim UniDMR SKU CSMA APL ACK NAC
""".split())
WORD = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z']{2,}")


GEOM = "240x320i10x5"   # the DM-32UV: the bezel hides 10 px left and right and 5 top and bottom, larger text


def run(sim, script, geom=None):
    p = subprocess.run([sim, "--geom", geom or GEOM, "--map", "D", "--script", SETUP + " " + script + " texts"],
                       capture_output=True, text=True, errors="replace", timeout=30)    # (icons are single bytes)
    if p.returncode != 0:
        raise RuntimeError("%s\n%s%s" % (script, p.stdout[-400:], p.stderr[-400:]))
    s = {"path": script, "texts": [], "fits": [], "issues": []}
    for line in p.stdout.splitlines():
        f = line.split("\t")
        if f[0] == "S":
            s.update(name=f[1], depth=int(f[2]), focus=int(f[3]), count=int(f[4]))
        elif f[0] == "T":
            s["texts"].append((int(f[1]), int(f[2]), int(f[3]), int(f[4]), f[5]))
        elif f[0] == "F":
            s["fits"].append((f[1], f[2]))
        elif f[0] == "I":
            s["issues"].append(f[1])
    return s


def signature(s):
    title = [t[4] for t in s["texts"] if 16 <= t[1] < 36]
    # the rows' labels, not their values: a list whose values moved is the same screen
    rows = [t[4] for t in s["texts"] if t[1] >= 36 and t[3] <= 300 and t[2] > 200]
    return s["name"], tuple(title), tuple(rows[:6]) if s["count"] else tuple(t[4] for t in s["texts"] if t[1] > 36)[:4]


def crawl(sim, limit=1500):
    """Every distinct screen, each with the keys that open it"""
    seen, out, kinds = set(), [], Counter()
    queue = deque(["ok"])
    with ThreadPoolExecutor(4) as pool:
        while queue and len(out) < limit:
            batch = [queue.popleft() for _ in range(min(64, len(queue)))]
            for s in pool.map(lambda p: run(sim, p), batch):
                sig = signature(s)
                if sig in seen or kinds[s["name"]] >= PER_NAME:
                    continue
                seen.add(sig)
                kinds[s["name"]] += 1
                out.append(s)
                if s["name"] == "home" or s["count"] == 0 or s["depth"] >= MAX_DEPTH:
                    continue
                for i in range(min(s["count"], 3 if s["name"] in CONTENT else 40)):
                    # the first row that can take the focus is where the list opens; the rest are Down presses from it
                    queue.append(s["path"] + " down" * i + " ok")
    return out


# What the simulator's own codeplug, contacts and station names put on a screen: content, not the radio's words
NAMES = ("COUNTY", "CALLING", "SPX", "SIMPLEX", "Local repeaters", "Base repeater", "County", "Metro", "USA", "Q0TEST", "Jamie", "MM9PDY", "Simulator",
         "Simplex", "Calif", "Local", "Mass", "N.Amer", "Parrot", "TAC 310", "Texas", "World", "Valley rpt", "Hill top", "North link", "Harbor",
         "Airport", "Paddy", "Worldwide", "Regional", "Hotspots", "Travel", "Brandmeister", "N0PEER")
KEYPAD = ("ABC", "abc")                                 # the keypad's letter modes
RESERVED = ("ECHO", "INFO", "UNLINK")                   # M17's reserved destinations
RAW = ("diag", "about")                                 # the driver bring-up page; licences, authors and program names


def english(s):
    """Latin words on the screen that are neither allowed nor the simulator's own codeplug content"""
    if s["name"] in RAW:
        return []
    bad = []
    for *_, t in s["texts"]:
        if any(c in t for c in NAMES) or t in KEYPAD + RESERVED:
            continue
        words = [w for w in WORD.findall(t) if w not in ALLOWED]
        if words:
            bad.append((t, words))
    return bad


if __name__ == "__main__":
    if len(sys.argv) > 2:
        GEOM = sys.argv[2]
    screens = crawl(sys.argv[1])
    print(len(screens), "screens,", len({s["name"] for s in screens}), "kinds")
    for s in screens:
        for t, w in english(s):
            print("EN  %-16s %-40s %s" % (s["name"], t, s["path"]))
        for a, b in s["fits"]:
            print("CUT %-16s %s -> %s   %s" % (s["name"], a, b, s["path"]))
        for i in s["issues"]:
            print("BAD %-16s %s   %s" % (s["name"], i, s["path"]))
