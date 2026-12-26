# SPDX-License-Identifier: MIT
"""A read-only status page for the DM32, served by the host (docs/architecture/WEB_CONTROL.md).

It gathers what the radio already publishes and shows it in one page:
  * the radio's own HTTP server (RadioFoundry, over PPP or the DMR IP gateway's link): GET /status and the Debug Link
    view sections at GET /api/view?section=... (m17link, net, net_link, snmp, net_svc, tasks, crash, reset, watchdog)
  * the M17 KISS TNC (control extension: GET_INFO, GET_STATUS) when a KissClient is given
  * a simulation source, for demos and tests, labelled SIMULATION on the page

Every value carries its source. A value nobody reported is shown as "unavailable", never guessed. The page has no write
path at all: no PTT, no arming, no settings. Arming stays on the radio's keypad, and settings stay in the CPS. The server
answers GET and HEAD only, and binds to 127.0.0.1 unless told otherwise. Binding elsewhere prints a warning, because the
radio's management services (SNMP v1/v2c, TFTP, HTTP) have no authentication of their own and belong on an isolated
network.

    python -m m17link.webstatus --radio http://12.0.0.1 [--kiss COM5] [--port 8017]
"""
from __future__ import annotations

import argparse
import html
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UNAVAILABLE = "unavailable"
VIEW_SECTIONS = ["m17link", "net", "net_link", "net_svc", "snmp", "tasks", "crash", "reset", "watchdog"]


class Field(dict):
    def __init__(self, value=UNAVAILABLE, source: str = ""):
        super().__init__(value=value, source=source if value != UNAVAILABLE else "")


# The radio is on a local link (PPP or the USB network): never through a system HTTP proxy
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get_json(url: str, timeout: float) -> dict | None:
    try:
        with _opener.open(url, timeout=timeout) as r:
            if r.status != 200:
                return None
            return json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


class RadioHttpSource:
    """The radio's HTTP status server. Read only: GET /status and GET /api/view."""

    def __init__(self, base_url: str, timeout: float = 2.0):
        self.base, self.timeout = base_url.rstrip("/"), timeout

    def read(self) -> dict:
        out = {"status": _get_json(self.base + "/status", self.timeout)}
        for s in VIEW_SECTIONS:
            out[s] = _get_json(f"{self.base}/api/view?section={s}", self.timeout)
        return out


class KissSource:
    def __init__(self, client):
        self.client = client

    def read(self) -> dict:
        out: dict = {}
        try:
            info = self.client.get_info()
            out["info"] = {"firmware": info.firmware, "profile": info.profile, "capabilities": info.capabilities,
                           "max_tx_seconds": info.max_tx_seconds}
        except Exception:  # noqa: BLE001  (an absent or older TNC: those fields stay unavailable)
            out["info"] = None
        try:
            out["status"] = self.client.get_status()
        except Exception:  # noqa: BLE001
            out["status"] = None
        return out


class SimSource:
    """SIMULATION: plausible values for demonstrating the page. Every field it fills is labelled simulation."""

    def read(self) -> dict:
        return {"status": {"radio": "DM-32UV (simulated)", "version": "sim", "uptime_s": int(time.monotonic()),
                           "state": "rx", "mode": "m17", "channel_number": 1, "channel": "M17 SIM",
                           "rx_hz": 433475000, "tx_hz": 433475000, "rssi_dbm": -97, "battery_pct": 80,
                           "battery_mv": 7900},
                "m17link": {"m17link.built": "1", "m17link.rx_only": "1", "m17link.session": "1",
                            "m17link.armed": "0", "m17link.rx_packets": "12"}}


def _f(d: dict | None, key: str, source: str):
    if not d or key not in d or d[key] in (None, ""):
        return Field()
    return Field(d[key], source)


def build_model(radio: dict | None = None, kiss: dict | None = None, simulated: bool = False) -> dict:
    """The page's content: sections of fields, each {value, source}. Missing becomes "unavailable"."""
    radio = radio or {}
    kiss = kiss or {}
    st = radio.get("status")
    ml = radio.get("m17link")
    src_r = "simulation" if simulated else "radio /status"
    src_v = "simulation" if simulated else "radio /api/view"
    ki, ks = kiss.get("info"), kiss.get("status")
    caps = Field()
    if ki and ki.get("capabilities") is not None:
        from . import kiss as K
        names = [n[4:].lower() for n in dir(K) if n.startswith("CAP_") and ki["capabilities"] & getattr(K, n)]
        caps = Field(", ".join(sorted(names)) or "none", "KISS GET_INFO")
    shift = Field()
    if st and st.get("rx_hz") and st.get("tx_hz") is not None:
        shift = Field(f"{(st['tx_hz'] - st['rx_hz']) / 1e6:+.4f} MHz", src_r)
    mlv = (lambda k: _f(ml, "m17link." + k, src_v))
    model = {
        "simulated": simulated,
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sections": {
            "Device": {"radio": _f(st, "radio", src_r), "firmware": _f(st, "version", src_r),
                       "uptime_s": _f(st, "uptime_s", src_r),
                       "tnc_firmware": _f(ki, "firmware", "KISS GET_INFO"), "tnc_profile": _f(ki, "profile", "KISS GET_INFO"),
                       "tnc_max_tx_s": _f(ki, "max_tx_seconds", "KISS GET_INFO"),
                       "capabilities": caps},
            "Radio": {"state": _f(st, "state", src_r), "mode": _f(st, "mode", src_r),
                      "channel": _f(st, "channel", src_r), "channel_number": _f(st, "channel_number", src_r),
                      "rx_hz": _f(st, "rx_hz", src_r), "tx_hz": _f(st, "tx_hz", src_r),
                      "repeater_shift": shift, "power": _f(st, "power", src_r), "bandwidth": _f(st, "bw", src_r)},
            "DMR": {k: _f((st or {}).get("dmr"), k, src_r) for k in ("own_id", "cc", "ts", "target", "private")},
            "RF metrics": {"rssi_dbm": _f(st, "rssi_dbm", src_r), "squelch": _f(st, "squelch", src_r)},
            "Power": {"battery_pct": _f(st, "battery_pct", src_r), "battery_mv": _f(st, "battery_mv", src_r),
                      "supply_mv": _f(st, "supply_mv", src_r)},
            "M17 host link": {"built": mlv("built"), "rx_only_image": mlv("rx_only"), "tx_capable": mlv("tx_capable"),
                              "personality": mlv("personality"), "session": mlv("session"),
                              "armed (radio)": mlv("armed"), "confirm_pending": mlv("confirm_pending"),
                              "armed (TNC)": _f(ks, "armed", "KISS GET_STATUS")},
            "Packet stats": {"rx_packets": mlv("rx_packets"), "rx_frames": mlv("rx_frames"),
                             "tx_submitted": mlv("tx_submitted"), "tx_refused": mlv("tx_refused"),
                             "tx_streams": mlv("tx_streams"), "stream_underruns": mlv("stream_underruns"),
                             "ring_drops": mlv("ring_drops"), "host_dropped_frames": mlv("host_dropped_frames"),
                             "tnc_tx_bursts": _f(ks, "tx_bursts", "KISS GET_STATUS")},
            "Network": {k: Field(v, src_v) for k, v in sorted((radio.get("net_link") or {}).items())[:12]}
                       or {"link": Field()},
            "Services": {k: Field(v, src_v) for k, v in sorted(
                list((radio.get("net_svc") or {}).items()) + list((radio.get("snmp") or {}).items()))[:16]}
                        or {"services": Field()},
            "Resources": {k: Field(v, src_v) for k, v in sorted((radio.get("tasks") or {}).items())[:12]}
                         or {"tasks": Field()},
            "Faults": {k: Field(v, src_v) for k, v in sorted(
                list((radio.get("crash") or {}).items()) + list((radio.get("reset") or {}).items()) +
                list((radio.get("watchdog") or {}).items()))[:16]} or {"faults": Field()},
            "M17 contacts and messages": {"contacts": Field(), "messages": Field()},
        },
        "notes": ["Read only. Arming and PTT exist only on the radio itself.",
                  "M17 contacts and messages live in the host application (Studio, SDK), not on this page."],
    }
    return model


PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>DM32 M17Link status</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:14px system-ui,sans-serif;margin:1rem;background:#fafafa;color:#222}
h1{font-size:1.2rem}section{background:#fff;border:1px solid #ddd;border-radius:6px;padding:.5rem 1rem;margin:.5rem 0}
h2{font-size:1rem;margin:.3rem 0}table{border-collapse:collapse;width:100%}td{padding:2px 6px;border-top:1px solid #eee}
td.k{width:40%;color:#555}.na{color:#999;font-style:italic}.src{color:#888;font-size:12px}
.sim{background:#fff3cd;border:1px solid #e0c060;padding:.4rem;border-radius:4px}</style></head><body>
<h1>DM32 M17Link status <small>(read only)</small></h1><div id="banner"></div><div id="s"></div>
<script>
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
async function load(){const r=await fetch('model.json',{cache:'no-store'});const m=await r.json();
document.getElementById('banner').innerHTML=m.simulated?'<p class="sim">SIMULATION: no radio. Values are made up for the demo.</p>':'';
let h='';for(const [name,f] of Object.entries(m.sections)){h+='<section><h2>'+esc(name)+'</h2><table>';
for(const [k,v] of Object.entries(f)){const na=v.value==='unavailable';
h+='<tr><td class="k">'+esc(k)+'</td><td'+(na?' class="na"':'')+'>'+esc(v.value)+(na?'':' <span class="src">'+esc(v.source)+'</span>')+'</td></tr>'}
h+='</table></section>'}h+='<p class="src">'+m.notes.map(esc).join('<br>')+'<br>generated '+esc(m.generated)+'</p>';
document.getElementById('s').innerHTML=h}
load();setInterval(load,2000)
</script></body></html>"""


class StatusServer:
    def __init__(self, sources: list, host: str = "127.0.0.1", port: int = 8017, simulated: bool = False):
        self.sources, self.simulated = sources, simulated
        self.model = build_model(simulated=simulated)
        self._lock = threading.Lock()
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, ctype, body: bytes, head=False):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline' 'self'; "
                                 "style-src 'unsafe-inline'")
                self.end_headers()
                if not head:
                    self.wfile.write(body)

            def do_GET(self, head=False):
                path = self.path.split("?")[0]
                if path in ("/", "/index.html"):
                    self._send(200, "text/html; charset=utf-8", PAGE.encode(), head)
                elif path == "/model.json":
                    with srv._lock:
                        body = json.dumps(srv.model).encode()
                    self._send(200, "application/json", body, head)
                else:
                    self._send(404, "text/plain", b"not found", head)

            def do_HEAD(self):
                self.do_GET(head=True)

            def _refuse(self):
                self._send(405, "text/plain", b"read only")

            do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse

        self.httpd = ThreadingHTTPServer((host, port), H)
        self.port = self.httpd.server_address[1]
        if host not in ("127.0.0.1", "localhost", "::1"):
            print(f"warning: serving the status page on {host}: keep it on an isolated network", file=sys.stderr)
        self._stop = threading.Event()
        self._serving = False

    def refresh(self) -> None:
        radio, kiss = None, None
        for s in self.sources:
            if isinstance(s, (RadioHttpSource, SimSource)):
                radio = s.read()
            elif isinstance(s, KissSource):
                kiss = s.read()
        with self._lock:
            self.model = build_model(radio, kiss, self.simulated)

    def start(self, interval: float = 2.0) -> "StatusServer":
        self._serving = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

        def loop():
            while not self._stop.is_set():
                self.refresh()
                self._stop.wait(interval)
        threading.Thread(target=loop, daemon=True).start()
        return self

    def close(self) -> None:
        self._stop.set()
        if self._serving:
            self.httpd.shutdown()
        self.httpd.server_close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--radio", help="the radio's HTTP base URL, e.g. http://12.0.0.1 (over PPP)")
    ap.add_argument("--kiss", help="serial port of the M17 KISS TNC (read GET_INFO / GET_STATUS only)")
    ap.add_argument("--simulate", action="store_true", help="SIMULATION values, no radio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8017)
    a = ap.parse_args(argv)
    sources: list = []
    if a.radio:
        sources.append(RadioHttpSource(a.radio))
    if a.kiss:
        from .client import KissClient
        from .transport import SerialTransport, TransportError
        try:
            sources.append(KissSource(KissClient(SerialTransport(a.kiss)).start()))
        except TransportError as e:
            ap.error(str(e))
    if a.simulate:
        sources.append(SimSource())
    s = StatusServer(sources, a.host, a.port, simulated=a.simulate).start()
    print(f"status page: http://{a.host}:{s.port}/  (read only; Ctrl+C to stop)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        s.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
