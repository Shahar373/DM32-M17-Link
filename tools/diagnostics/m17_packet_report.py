#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""m17_packet_report: why did the last M17 message from the radio go out, or not? Read only (Windows, Linux).

    py tools\\diagnostics\\m17_packet_report.py --port COM4 --client C:\\dm32\\...\\rfoundry_debug.py
    python3 tools/diagnostics/m17_packet_report.py --port /dev/ttyACM0 --client .../rfoundry_debug.py --json
    python3 tools/diagnostics/m17_packet_report.py --from-file saved_view.txt       (no radio)
    python3 tools/diagnostics/m17_packet_report.py plan                              (print the requests, send nothing)

It runs RadioFoundry's debug client with an ALLOWLIST of read-only requests: ``version``, ``view --section m17link``
(the station identity) and ``view --section m17_csma`` (Phase 12.2, overlay 0309: the most recent M17 message
request's channel access record). ``--hash`` adds ``support`` (the radio hashes its own image; slow). It never keys
the transmitter, never sends a message, never writes a setting, never resets the radio and changes nothing that
persists.

The record belongs to ONE request: its serial. The report shows that serial and whether the radio's own result slot
holds the same serial and result (slot_matches). Every condition that made a sample count as busy is counted on its
own; several can hold at once. RSSI and noise are the receiver's own uncalibrated readings.

Output: a readable summary on stdout; --json prints the JSON record instead; --output DIR also writes report.json,
report.md and the raw replies (one file per request). Values the radio did not report are "unavailable".
Exit status: 0 a record was read; 1 the radio has no m17_csma section, or a request failed; 2 bad input.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from port_lock import PortHeld, client_keeps_the_lock, hold  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
PORT_RE = re.compile(r"^(COM[1-9][0-9]{0,2}|/dev/tty[A-Za-z0-9._-]{1,32})$")
KV_RE = re.compile(r"^\s*([A-Za-z_][\w.\-]*)\s*=\s*(.*?)\s*$")
REQUESTS = [("version.txt", ["version"]), ("m17link.txt", ["view", "--section", "m17link"]),
            ("m17_csma.txt", ["view", "--section", "m17_csma"])]
HASH_REQUEST = ("support.txt", ["support"])
UNAVAILABLE = "unavailable"

# radio_m17_msg_tx_reason_t, and what each means to the operator (docs/phase12/CSMA_DIAGNOSTICS.md)
RESULTS = {
    "sent": "Sent: the radio transmitted the packet (local completion; not a delivery receipt).",
    "busy": "Channel busy: no clear slot within the 5 s wait.",
    "context": "Radio configuration changed (channel, CAN, callsign or session) before sending.",
    "guard": "Transmission not allowed now (another radio activity, an ordinary transmit check or TX inhibit).",
    "address": "Invalid station identity or destination.",
    "fit": "This channel cannot transmit M17 (no transmit-capable M17 session).",
    "refused": "Radio preparation failed (engine, keying or provider start).",
    "failed": "Transmission failed (abort, stall, underrun or unconfirmed drain).",
    "timeout": "Transmit time-out.",
}
WHY = {
    "sent": "The access test granted a slot and the packet was sent.",
    "not_waited": "Refused before any channel sample was taken (see the result).",
    "no_samples": "The radio waited but took no receiver sample.",
    "rssi_above_line": "Every busy sample had RSSI above the busy line, and nothing else apart from the receiver "
                       "settle time.",
    "noise_open": "Every busy sample had the noise reading below the squelch line (a carrier by noise).",
    "carrier": "Every busy sample had the receiver's carrier flag.",
    "m17_lock": "Every busy sample had the M17 demodulator locked (someone transmitting M17).",
    "rx_settle": "Every busy sample fell inside the receiver's settle time after a tune.",
    "rx_not_ready": "The receiver was not available for the channel test in every busy sample.",
    "invalid_reading": "Only invalid receiver readings (no noise value, RSSI 0 or none).",
    "mixed": "Busy samples with different or overlapping conditions: see the counters.",
    "clear_no_grant": "Clear samples were seen, but the random slot never granted before the deadline.",
    "grant_lost": "A slot was granted, then lost (sample gap or M17 lock), and the deadline passed.",
    "after_grant": "A slot was granted; the request then ended for another reason (see the result).",
    "other": "Ended for another reason (see the result).",
    "none": "The request has not completed.",
}
CONDITIONS = [("n_not_ready", "receiver not ready"), ("n_settle", "receiver settle time"),
              ("n_noise_bad", "noise reading invalid"), ("n_noise_open", "noise below squelch line"),
              ("n_carrier", "carrier flag"), ("n_rssi_bad", "RSSI invalid"),
              ("n_rssi_busy", "RSSI above busy line"), ("n_locked", "M17 lock")]


def kv(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        m = KV_RE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def allowed(cmd: list) -> bool:
    return cmd in [c for _, c in REQUESTS] or cmd == HASH_REQUEST[1]


def run_client(client: pathlib.Path, port: str, cmd: list, timeout: float):
    if not allowed(cmd):
        raise SystemExit(f"refused request {cmd}")
    argv = [sys.executable, str(client), "--port", port, *cmd]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, **client_keeps_the_lock())
        return p.stdout + (("\n# stderr\n" + p.stderr) if p.stderr.strip() else ""), p.returncode
    except subprocess.TimeoutExpired:
        return f"# timed out after {timeout} s\n", -1
    except OSError as e:
        return f"# could not run the client: {e}\n", -1


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def analyse(csma: dict, ident: dict, version: dict, support: dict | None = None) -> dict:
    """The report record from the parsed replies. Missing keys stay 'unavailable'; nothing is guessed."""
    rec: dict = {"firmware": dict(version) if version else {"version": UNAVAILABLE}}
    if support:
        rec["image_sha256"] = support.get("image.sha256", UNAVAILABLE)
        rec["image_size"] = support.get("image.size", UNAVAILABLE)
    rec["identity"] = {k.split(".", 2)[2]: v for k, v in ident.items() if k.startswith("m17link.id.")} or UNAVAILABLE
    built = csma.get("m17_csma.built")
    if built != "1":
        rec["available"] = False
        rec["note"] = ("This firmware has no m17_csma view section (Phase 12.2, overlay 0309). Older images, and "
                       "images built without CONFIG_M17LINK_CSMA_DIAG, cannot report channel access details.")
        return rec
    g = {k.split(".", 1)[1]: v for k, v in csma.items() if k.startswith("m17_csma.")}
    rec["available"] = True
    rec["consistent"] = g.get("consistent") == "1"
    state = g.get("state", UNAVAILABLE)
    req = {"serial": g.get("serial", UNAVAILABLE), "serial_hi": g.get("serial_hi", UNAVAILABLE),
           "requests_since_power_on": g.get("requests", UNAVAILABLE), "kind": g.get("kind", UNAVAILABLE),
           "state": state}
    rec["request"] = req
    if state == "none":
        rec["note"] = "No M17 message request since the radio was switched on."
        return rec
    for k in ("elapsed_ms", "age_ms", "samples", "clear", "busy", "gap_max_ms", "gap_mean_ms", "gap_resets",
              "ready_resets", "grants", "rssi_min", "rssi_max", "rssi_last", "rssi_line", "noise_min", "noise_max",
              "noise_last", "noise_line", "first_busy", "last_flags", "alone_rssi", "only_invalid", "result", "why",
              "slot_serial", "slot_matches"):
        v = g.get(k)
        req[k] = UNAVAILABLE if v is None or v == "" else v
    req["conditions"] = {name: (_int(g.get(k)) if g.get(k) not in (None, "") else UNAVAILABLE)
                         for k, name in CONDITIONS}
    res, why = req["result"], req["why"]
    req["result_text"] = RESULTS.get(res, "Not completed yet." if res in ("", UNAVAILABLE) else f"Result {res}.")
    req["why_text"] = WHY.get(why, UNAVAILABLE)
    # The record and the radio's result slot describe the same request only if the serials match
    if req["slot_matches"] == "1":
        req["attribution"] = "The record and the radio's result slot hold the same serial and result."
    elif state == "done":
        req["attribution"] = ("The radio's result slot holds another serial or result than this record (a later "
                              "request from another path, or the result was not published): compare the serials.")
    else:
        req["attribution"] = "The request is still in progress."
    return rec


def summary(rec: dict) -> str:
    L = ["M17 packet request report (read only)", "=" * 38]
    fw = rec.get("firmware", {})
    L.append("Firmware: " + (", ".join(f"{k}={v}" for k, v in fw.items()) if isinstance(fw, dict) else str(fw)))
    if "image_sha256" in rec:
        L.append(f"Image SHA-256: {rec['image_sha256']}  size: {rec.get('image_size')}")
    ident = rec.get("identity")
    if isinstance(ident, dict):
        L.append(f"Station: own={ident.get('own') or UNAVAILABLE} valid={ident.get('valid', UNAVAILABLE)} "
                 f"reason={ident.get('reason', UNAVAILABLE)}")
    else:
        L.append("Station: unavailable")
    if not rec.get("available"):
        L.append("")
        L.append(rec.get("note", "No channel access record."))
        return "\n".join(L)
    r = rec["request"]
    L.append(f"Copy consistent: {'yes' if rec.get('consistent') else 'NO (retry the read)'}")
    L.append("")
    L.append(f"Request serial {r['serial']} ({r['kind']}), request {r['requests_since_power_on']} since power on, "
             f"state {r['state']}")
    if r["state"] == "none":
        L.append(rec.get("note", ""))
        return "\n".join(L)
    L.append(f"Result: {r.get('result') or UNAVAILABLE} - {r['result_text']}")
    L.append(f"Diagnosis: {r.get('why')} - {r['why_text']}")
    L.append(f"Attribution: {r['attribution']}")
    L.append("")
    L.append(f"Elapsed {r['elapsed_ms']} ms; {r['samples']} receiver samples ({r['clear']} clear, {r['busy']} busy); "
             f"sample gap max {r['gap_max_ms']} ms, mean {r['gap_mean_ms']} ms")
    L.append(f"Grants {r['grants']}, restarts after a gap {r['gap_resets']}, restarts with a grant waiting "
             f"{r['ready_resets']}")
    L.append("Busy conditions (each counted on its own; one sample can count under several):")
    for name, n in r["conditions"].items():
        L.append(f"  {name:26} {n}")
    L.append(f"RSSI (uncalibrated receiver reading, dBm): min {r['rssi_min']} max {r['rssi_max']} last "
             f"{r['rssi_last']}; busy above {r['rssi_line']}")
    L.append(f"Noise (receiver units, smaller = stronger): min {r['noise_min']} max {r['noise_max']} last "
             f"{r['noise_last']}; carrier below {r['noise_line']}")
    L.append("")
    L.append("Nothing was transmitted or changed by this report.")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", nargs="?", choices=["report", "plan"], default="report")
    ap.add_argument("--port", help="COMn on Windows, /dev/tty... on Linux")
    ap.add_argument("--client", help="RadioFoundry's tools/rfoundry_debug.py")
    ap.add_argument("--from-file", action="append", default=[],
                    help="saved key=value replies instead of a radio (any number; later files override)")
    ap.add_argument("--hash", action="store_true", help="also ask the radio to hash its image (slow)")
    ap.add_argument("--json", action="store_true", help="print the JSON record instead of the summary")
    ap.add_argument("--output", help="folder for report.json, report.md and the raw replies (created)")
    ap.add_argument("--timeout", type=float, default=60.0)
    a = ap.parse_args(argv)
    if a.mode == "plan":
        for name, cmd in REQUESTS + [HASH_REQUEST]:
            print(f"{name:14} {' '.join(cmd)}" + ("   (with --hash)" if cmd == HASH_REQUEST[1] else ""))
        return 0
    texts: dict[str, str] = {}
    failed = 0
    reqlog = []
    if a.from_file:
        merged = ""
        for f in a.from_file:
            p = pathlib.Path(f)
            if not p.is_file():
                print(f"bad input: {f} is not a file", file=sys.stderr)
                return 2
            merged += p.read_text(encoding="utf-8", errors="replace") + "\n"
        for name, _ in REQUESTS + [HASH_REQUEST]:
            texts[name] = merged
        source = "files: " + ", ".join(a.from_file)
    else:
        if not PORT_RE.match(a.port or ""):
            print(f"bad input: --port {a.port!r}: expected COMn or /dev/tty...", file=sys.stderr)
            return 2
        client = pathlib.Path(a.client or "")
        if client.name != "rfoundry_debug.py" or not client.is_file():
            print(f"bad input: --client {a.client!r}: the path of RadioFoundry's tools/rfoundry_debug.py",
                  file=sys.stderr)
            return 2
        try:
            with hold(a.port, "m17_packet_report"):
                for name, cmd in REQUESTS + ([HASH_REQUEST] if a.hash else []):
                    text, code = run_client(client, a.port, cmd, a.timeout)
                    texts[name] = text
                    failed += code != 0
                    reqlog.append({"file": name, "request": cmd, "exit": code,
                                   "sha256": hashlib.sha256(text.encode()).hexdigest()})
        except PortHeld as e:
            print(f"not read: {e}", file=sys.stderr)
            return 2
        source = f"radio on {a.port}"
    rec = analyse(kv(texts.get("m17_csma.txt", "")), kv(texts.get("m17link.txt", "")),
                  {k: v for k, v in kv(texts.get("version.txt", "")).items() if not k.startswith(("m17_csma.", "m17link."))},
                  kv(texts["support.txt"]) if "support.txt" in texts else None)
    rec.update({"tool": "m17_packet_report", "source": source, "read_at": dt.datetime.now().isoformat(timespec="seconds"),
                "python": sys.version.split()[0], "requests": reqlog, "failed_requests": failed,
                "transmitted": False, "configuration_written": False})
    text = summary(rec)
    if a.output:
        out = pathlib.Path(a.output)
        out.mkdir(parents=True, exist_ok=True)
        if not a.from_file:
            for name, t in texts.items():
                (out / name).write_text(t, encoding="utf-8")
        (out / "report.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        (out / "report.md").write_text("```\n" + text + "\n```\n", encoding="utf-8")
    print(json.dumps(rec, indent=2, ensure_ascii=False) if a.json else text)
    return 0 if rec.get("available") and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
