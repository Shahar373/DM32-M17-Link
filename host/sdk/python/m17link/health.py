# SPDX-License-Identifier: MIT
"""Radio Health Monitor and link-test reports on the host (docs/architecture/HEALTH_MONITOR.md).

The radio publishes its health (health.*), the on-radio applications' counters (apps.*), the RF link tester's results
(lt.*) and, in the experimental build, the band scope's state (scope.*) in the Debug Link "m17link" view, which the
radio's HTTP server also serves at GET /api/view?section=m17link. This module reads that view, read only, and:

  * turns it into typed samples: a value the radio did not measure ("-", or a key it did not send) is None, shown as
    "unavailable", never a guess;
  * logs samples to CSV and/or JSONL;
  * builds a link-test report from a view, a debug-link text dump or a JSONL log, for export (offline replay).

    python -m m17link.health --radio http://12.0.0.1 --interval 5 --csv health.csv --jsonl health.jsonl
    python -m m17link.health --replay dump.txt --report report.json

Nothing here writes to the radio. Values that come from a simulation (uiSim, --sim) are marked source=simulation.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Iterable, Iterator, TextIO

UNAVAILABLE = "unavailable"

# (key, label, kind): kind int, float or str
FIELDS: list[tuple[str, str, str]] = [
    ("health.firmware", "Firmware", "str"),
    ("health.uptime_s", "Uptime (s)", "int"),
    ("health.battery_v", "Battery (V)", "float"),
    ("health.mode", "Mode", "str"),
    ("health.state", "Radio state", "str"),
    ("health.rssi_dbm", "RSSI (dBm)", "int"),
    ("health.hostlink", "Host link personality", "str"),
    ("health.host_session", "Host session", "int"),
    ("health.rx_packets", "Host link RX packets", "int"),
    ("health.ring_drops", "Host link ring drops", "int"),
    ("health.codec_dec_us_avg", "1600 decode avg (us)", "int"),
    ("health.codec_dec_us_peak", "1600 decode peak (us)", "int"),
    ("health.codec_enc_us_avg", "1600 encode avg (us)", "int"),
    ("health.codec_enc_us_peak", "1600 encode peak (us)", "int"),
    ("health.deadline_misses", "1600 deadline misses", "int"),
    ("health.audio_underruns", "Audio underruns", "int"),
    ("health.audio_overruns", "Audio overruns", "int"),
    ("health.stack_min_free", "Least free task stack (B)", "int"),
    ("health.heap_min_free", "Least free heap (B)", "int"),
    ("health.watchdog_max_gap_ms", "Longest watchdog gap (ms)", "int"),
    ("health.tx_elapsed_ms", "TX elapsed (ms)", "int"),
    ("health.tot_s", "TX timeout (s)", "int"),
    ("health.tot_warning", "TX timeout warning", "int"),
    ("health.host_tx_armed", "Host TX armed", "int"),
    ("health.remote_tx", "Remote TX permission", "int"),
    ("apps.inbox", "Messages in inbox", "int"),
    ("apps.unread", "Unread messages", "int"),
    ("apps.rx_vd", "VD messages received", "int"),
    ("apps.rx_sms", "SMS received", "int"),
    ("apps.rx_dup", "Duplicates filtered", "int"),
    ("apps.vd_crc_fail", "VD CRC failures", "int"),
    ("apps.tx_packets", "Packets sent", "int"),
    ("apps.tx_refused", "Packets refused by TX checks", "int"),
    ("apps.slots_dropped", "Voice+data slots dropped", "int"),
    ("apps.pkts_dropped", "Packets dropped (ring full)", "int"),
    ("apps.share_location", "Sharing position", "int"),
    ("apps.share_battery", "Sharing battery", "int"),
    ("lt.state", "Link test state", "str"),
    ("lt.responder", "Link test responder on", "int"),
    ("scope.state", "Band scope state", "str"),
]

LT_KEYS = ["state", "responder", "sent", "refused", "received", "lost", "dups", "reordered", "per_ppm", "bits",
           "bit_errors", "goodput_bps", "rssi_avg", "ferr_hz", "echoes", "rtt_avg_ms", "voice_frames", "voice_lost"]


def _typed(raw, kind: str):
    if raw is None:
        return None
    s = str(raw).strip()
    if s in ("", "-"):
        return None
    try:
        if kind == "int":
            return int(s)
        if kind == "float":
            return float(s)
    except ValueError:
        return None
    return s


def parse_view_text(text: str) -> dict[str, str]:
    """A Debug Link view dump ("key=value" lines) to a dict. Other lines are ignored."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


@dataclass
class Sample:
    t: float
    source: str
    values: dict

    def row(self) -> dict:
        d = {"time": round(self.t, 3), "source": self.source}
        d.update(self.values)
        return d


def sample_from_view(view: dict, source: str, t: float | None = None) -> Sample:
    """Every FIELD typed; missing or "-" is None (unavailable)."""
    vals = {k: _typed(view.get(k), kind) for k, _, kind in FIELDS}
    return Sample(time.time() if t is None else t, source, vals)


def available(sample: Sample) -> dict:
    return {k: v for k, v in sample.values.items() if v is not None}


def describe(sample: Sample) -> list[tuple[str, str]]:
    """(label, text) rows for a display, unavailable values spelt out."""
    return [(label, UNAVAILABLE if sample.values.get(k) is None else str(sample.values[k])) for k, label, _ in FIELDS]


# ---- logging ----
class HealthLog:
    """Appends samples to CSV and/or JSONL. CSV leaves unavailable values empty; JSONL writes null."""

    def __init__(self, csv_file: TextIO | None = None, jsonl_file: TextIO | None = None):
        self.csv_file, self.jsonl_file = csv_file, jsonl_file
        self._w = None

    def write(self, s: Sample) -> None:
        row = s.row()
        if self.csv_file is not None:
            if self._w is None:
                self._w = csv.DictWriter(self.csv_file, fieldnames=list(row.keys()))
                self._w.writeheader()
            self._w.writerow({k: ("" if v is None else v) for k, v in row.items()})
            self.csv_file.flush()
        if self.jsonl_file is not None:
            self.jsonl_file.write(json.dumps(row, sort_keys=False) + "\n")
            self.jsonl_file.flush()


def read_jsonl(f: TextIO) -> Iterator[dict]:
    for line in f:
        line = line.strip()
        if line:
            yield json.loads(line)


# ---- link test reports (live or replayed) ----
def linktest_report(view: dict, source: str = "radio") -> dict:
    """The link tester's result from a view: every lt.* value, unavailable as None, plus derived rates."""
    r = {k: _typed(view.get("lt." + k), "str" if k == "state" else "int") for k in LT_KEYS}
    sent, echoes = r.get("sent"), r.get("echoes")
    r["round_trip_loss"] = (None if not sent or echoes is None else round((sent - min(echoes, sent)) / sent, 6))
    r["per"] = None if r.get("per_ppm") is None or not (r.get("received") or r.get("lost")) else r["per_ppm"] / 1e6
    r["ber"] = None if not r.get("bits") else (r.get("bit_errors") or 0) / r["bits"]
    vf, vl = r.get("voice_frames"), r.get("voice_lost")
    r["voice_continuity"] = None if not ((vf or 0) + (vl or 0)) else vf / (vf + vl)
    r["source"] = source
    r["note"] = ("Simulation or replay values are not RF measurements." if source != "radio"
                 else "Measured by the radio's link tester; see docs/architecture/LINK_TESTER.md for the limits.")
    return r


def report_csv(reports: Iterable[dict], f: TextIO) -> None:
    reports = list(reports)
    if not reports:
        return
    w = csv.DictWriter(f, fieldnames=list(reports[0].keys()))
    w.writeheader()
    for r in reports:
        w.writerow({k: ("" if v is None else v) for k, v in r.items()})


def replay(path: str) -> list[dict]:
    """Link-test reports from a saved view dump (key=value text) or a JSONL health/view log (one per line)."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if text.lstrip().startswith("{"):
        out = []
        for line in text.splitlines():
            if line.strip():
                d = json.loads(line)
                if any(k.startswith("lt.") for k in d):
                    out.append(linktest_report(d, d.get("source", "replay")))
        return out
    return [linktest_report(parse_view_text(text), "replay")]


# ---- radio ----
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_view(base_url: str, timeout: float = 2.0) -> dict | None:
    """GET /api/view?section=m17link from the radio's HTTP server (read only). None when it does not answer."""
    try:
        with _opener.open(base_url.rstrip("/") + "/api/view?section=m17link", timeout=timeout) as r:
            if r.status != 200:
                return None
            return json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def sim_view(t: float) -> dict:
    """SIMULATION: a plausible view for demos and tests; the measurements a host simulation cannot make are "-"."""
    return {"health.firmware": "sim", "health.uptime_s": str(int(t)), "health.battery_v": "7.65",
            "health.mode": "M17", "health.state": "idle", "health.rssi_dbm": "-97", "health.hostlink": "m17",
            "health.deadline_misses": "-", "health.codec_dec_us_avg": "-", "health.stack_min_free": "-",
            "health.heap_min_free": "-", "health.watchdog_max_gap_ms": "-", "health.audio_underruns": "0",
            "apps.inbox": "1", "apps.unread": "1", "lt.state": "idle", "lt.sent": "0", "lt.rtt_avg_ms": "-"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="m17link.health", description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--radio", help="the radio's HTTP base URL, e.g. http://12.0.0.1")
    src.add_argument("--sim", action="store_true", help="SIMULATION values (labelled as such)")
    src.add_argument("--replay", help="a view dump or JSONL log: print/export the link-test report")
    ap.add_argument("--interval", type=float, default=5.0)
    ap.add_argument("--count", type=int, default=0, help="samples to take (0: until interrupted)")
    ap.add_argument("--csv")
    ap.add_argument("--jsonl")
    ap.add_argument("--report", help="write the link-test report(s): .json or .csv")
    a = ap.parse_args(argv)

    if a.replay:
        reps = replay(a.replay)
        _write_report(reps, a.report)
        return 0 if reps else 1

    csv_f = open(a.csv, "a", newline="", encoding="utf-8") if a.csv else None
    jl_f = open(a.jsonl, "a", encoding="utf-8") if a.jsonl else None
    log = HealthLog(csv_f, jl_f)
    n = 0
    last_view: dict | None = None
    try:
        while a.count == 0 or n < a.count:
            t = time.time()
            view = sim_view(time.monotonic()) if a.sim else fetch_view(a.radio)
            if view is None:
                print("radio: no answer (sample skipped)", file=sys.stderr)
            else:
                last_view = view
                s = sample_from_view(view, "simulation" if a.sim else "radio", t)
                log.write(s)
                av = available(s)
                print(f"{time.strftime('%H:%M:%S')} {len(av)}/{len(FIELDS)} available  "
                      f"batt={av.get('health.battery_v', UNAVAILABLE)} rssi={av.get('health.rssi_dbm', UNAVAILABLE)} "
                      f"late={av.get('health.deadline_misses', UNAVAILABLE)}")
            n += 1
            if a.count == 0 or n < a.count:
                time.sleep(a.interval)
    except KeyboardInterrupt:
        pass
    finally:
        for f in (csv_f, jl_f):
            if f:
                f.close()
    if a.report and last_view is not None:
        _write_report([linktest_report(last_view, "simulation" if a.sim else "radio")], a.report)
    return 0


def _write_report(reps: list[dict], path: str | None) -> None:
    if path is None:
        print(json.dumps(reps, indent=2))
    elif path.endswith(".csv"):
        with open(path, "w", newline="", encoding="utf-8") as f:
            report_csv(reps, f)
    else:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(reps, f, indent=2)


if __name__ == "__main__":
    sys.exit(main())
