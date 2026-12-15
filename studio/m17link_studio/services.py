# SPDX-License-Identifier: MIT
"""Local application services that Studio starts, finds and watches (Phase 16.2, K11). No Qt in this module.

The three web applications (Station Map, Home Station, Gateway) keep running as their own processes; Studio is the
desktop entry point that starts them, checks them and opens them. Rules:

* A state comes from a health check over HTTP, never from "the process exists". An answer must also identify the
  application (OpenAPI title or the Station Map's health document), so another program on the port is not taken for
  it.
* Only processes this Studio started (a ``subprocess.Popen`` it holds) are ever stopped. A process recorded by an
  earlier Studio session is checked: if it is gone the record is removed (stale), if something answers it is shown
  as "connected" and left alone. Nothing else is terminated.
* SIMULATION mode starts each application's offline demo: simulated radio, receiver and stations, mock Telegram,
  loopback only, data in Studio's own simulation folder. No device, serial port, SDR or network service is opened.
* Real mode starts only the Station Map locally (a desktop application). The Home Station and the Gateway run on the
  Raspberry Pi: Studio connects to their address. Starting them locally needs a configuration file, otherwise the
  state is "configuration required".

States: stopped, starting, running (started here, answering), connected (answering, not started here),
disconnected, reconnecting, unavailable (component or a dependency missing), error, configuration_required.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from dataclasses import dataclass, field
from typing import Callable

STOPPED, STARTING, RUNNING, CONNECTED = "stopped", "starting", "running", "connected"
DISCONNECTED, RECONNECTING, UNAVAILABLE, ERROR = "disconnected", "reconnecting", "unavailable", "error"
CONFIG_REQUIRED = "configuration_required"
STATES = (STOPPED, STARTING, RUNNING, CONNECTED, DISCONNECTED, RECONNECTING, UNAVAILABLE, ERROR, CONFIG_REQUIRED)
HEALTHY = (RUNNING, CONNECTED)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
# where the applications' packages are, in a source checkout and in the Windows package (same layout)
APP_PATHS = ["gateway", "home_station", "sdr", "station_map", os.path.join("host", "sdk", "python"), "studio"]
_SECRET_RX = re.compile(r"(m17gw_[A-Za-z0-9]+_[A-Za-z0-9_\-]+|m17hs_[A-Za-z0-9_\-]+|token=[A-Za-z0-9_\-.%]+|"
                        r"Bearer\s+[A-Za-z0-9_\-.]+|\d{6,12}:[A-Za-z0-9_\-]{30,})")


def redact(text: str) -> str:
    return _SECRET_RX.sub("[redacted]", text)


def default_base_dir() -> str:
    env = os.environ.get("M17LINK_STUDIO_DATA")
    if env:
        return env
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(base, "M17Link", "Studio")
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "m17link-studio")


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    """Something listens on the port. A connect probe alone is not enough: a program that listens but does not
    accept fills its backlog, and Windows then refuses new connections as if nothing listened (found by the
    windows-apps CI job). So: in use when a connection is accepted OR the port cannot be bound."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        if s.connect_ex((host, port)) == 0:
            return True
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
        except OSError:
            return True
    return False


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform.startswith("win"):
        import ctypes
        k = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259          # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def http_json(url: str, timeout: float = 1.5) -> tuple[int, object]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}),
                                    timeout=timeout) as r:
            body = r.read(512 * 1024)
            try:
                return r.status, json.loads(body or b"null")
            except ValueError:
                return r.status, None
    except urllib.error.HTTPError as e:
        return e.code, None
    except (urllib.error.URLError, OSError, ValueError):
        return 0, None


@dataclass
class ServiceSpec:
    key: str
    name: str
    module: str
    port: int
    title: str                                   # OpenAPI info.title that identifies it
    health_path: str                             # cheap, unauthenticated liveness
    local_real: bool                             # may run on this computer outside simulation without a config
    demo_args: Callable[["ManagedService"], list[str]]
    real_args: Callable[["ManagedService"], list[str]]
    page: str = "/"


def _map_demo(s: "ManagedService") -> list[str]:
    return ["demo", "--demo", "--host", "127.0.0.1", "--port", str(s.port), "--data-dir", s.data_dir]


def _map_real(s: "ManagedService") -> list[str]:
    return ["serve", "--host", "127.0.0.1", "--port", str(s.port)] + (["--data-dir", s.data_dir_real]
                                                                       if s.data_dir_real else [])


def _home_demo(s: "ManagedService") -> list[str]:
    args = ["demo", "--port", str(s.port), "--language", s.manager.language if s.manager else "en",
            "--data-dir", s.data_dir]
    m = s.manager.services.get("map") if s.manager else None
    if m is not None:
        args += ["--station-map", m.url + "/"]
    return args


def _home_real(s: "ManagedService") -> list[str]:
    return ["--config", s.config_file, "run"]


def _gw_demo(s: "ManagedService") -> list[str]:
    return ["demo", "--port", str(s.port), "--scenario", "--data-dir", s.data_dir, "--token-file",
            os.path.join(s.data_dir, "gateway-admin.token")]


def _gw_real(s: "ManagedService") -> list[str]:
    return ["--config", s.config_file, "run"]


SPECS = {
    "map": ServiceSpec("map", "Station Map", "m17link_station_map", 8417, "M17Link Station Map", "/api/v1/health",
                       True, _map_demo, _map_real),
    "home": ServiceSpec("home", "Home Station", "m17link_home", 8020, "M17Link Home Station API", "/api/v1/livez",
                        False, _home_demo, _home_real),
    "gateway": ServiceSpec("gateway", "Gateway", "m17link_gateway", 8017, "M17Link Gateway API", "/api/v1/livez",
                           False, _gw_demo, _gw_real),
}
START_ORDER = ["map", "gateway", "home"]          # the Home Station links to the map: start the map first


@dataclass
class Status:
    key: str
    name: str
    state: str = STOPPED
    mode: str = "simulation"
    url: str = ""
    owned: bool = False
    pid: int | None = None
    detail: str = ""
    since: float = field(default_factory=time.time)
    version: str | None = None
    log: str = ""

    @property
    def simulated(self) -> bool:
        return self.mode == "simulation"

    def to_dict(self) -> dict:
        return {"key": self.key, "name": self.name, "state": self.state, "mode": self.mode, "url": self.url,
                "owned": self.owned, "pid": self.pid, "detail": self.detail, "since": self.since,
                "version": self.version, "simulated": self.simulated}


class ManagedService:
    START_TIMEOUT_S = 60.0

    def __init__(self, spec: ServiceSpec, base_dir: str, *, mode: str = "simulation", port: int | None = None,
                 url: str | None = None, config_file: str = "", data_dir_real: str = "", python: str | None = None,
                 manager: "ServiceManager | None" = None):
        self.spec, self.base_dir, self.manager = spec, base_dir, manager
        self.mode = mode
        self.port = port or spec.port
        self.remote_url = url                      # Home Station / Gateway on the Pi (real mode)
        self.config_file = config_file
        self.data_dir_real = data_dir_real
        self.python = python or sys.executable
        self.proc: subprocess.Popen | None = None
        self._log_f = None
        self._stop_requested = False
        self._healthy_once = False
        self._fails = 0
        self._started_at = 0.0
        self.lock = threading.RLock()
        self.status = Status(spec.key, spec.name, mode=mode, url=self.url)
        self.previous_record: dict | None = None
        self._check_record()

    # ---- paths ----------------------------------------------------------------------------------------------
    @property
    def url(self) -> str:
        if self.remote_url and self.mode != "simulation":
            return self.remote_url.rstrip("/")
        return f"http://127.0.0.1:{self.port}"

    @property
    def data_dir(self) -> str:
        return os.path.join(self.base_dir, "simulation", self.spec.key)

    @property
    def run_dir(self) -> str:
        return os.path.join(self.base_dir, "run")

    @property
    def log_path(self) -> str:
        return os.path.join(self.base_dir, "logs", f"{self.spec.key}.log")

    @property
    def record_path(self) -> str:
        return os.path.join(self.run_dir, f"{self.spec.key}.owner.json")

    def page_url(self) -> str:
        """The address to open in a browser. Simulation dashboards that need a token get it in the fragment
        (never sent to the server, never in a log)."""
        u = self.url + self.spec.page
        if self.mode == "simulation" and self.spec.key in ("gateway", "home"):
            tok = self.demo_token()
            if tok:
                u += f"#token={tok}"
        return u

    def demo_token(self) -> str | None:
        p = os.path.join(self.data_dir, "gateway-admin.token" if self.spec.key == "gateway" else "demo-admin.token")
        try:
            with open(p, encoding="utf-8") as f:
                t = f.read().strip()
            return t or None
        except OSError:
            return None

    # ---- checks ---------------------------------------------------------------------------------------------
    def missing_dependencies(self) -> list[str]:
        """Modules the child cannot import. The child runs with the checkout's application folders on PYTHONPATH
        (see start()), so they are searched too, not only this process's sys.path."""
        import importlib.machinery
        search = sys.path + [os.path.join(ROOT, p) for p in APP_PATHS]
        missing = []
        for mod in ("fastapi", "uvicorn", self.spec.module):
            try:
                if importlib.machinery.PathFinder.find_spec(mod, search) is None and \
                        importlib.util.find_spec(mod) is None:
                    missing.append(mod)
            except (ImportError, ValueError):
                missing.append(mod)
        return missing

    def identify(self) -> tuple[bool, str | None]:
        """Is the application at self.url the one we expect? (ok, version)"""
        code, body = http_json(self.url + "/api/v1/openapi.json", timeout=2.0)
        if code == 200 and isinstance(body, dict):
            info = body.get("info") or {}
            return info.get("title") == self.spec.title, info.get("version")
        if self.spec.key == "map":
            code, body = http_json(self.url + "/api/v1/health")
            if code == 200 and isinstance(body, dict) and "schema" in body:
                return True, body.get("version")
        return False, None

    def alive(self) -> bool:
        code, body = http_json(self.url + self.spec.health_path)
        if code != 200 or not isinstance(body, dict):
            return False
        return bool(body.get("ok") or body.get("alive"))

    # ---- ownership records --------------------------------------------------------------------------------------
    def _write_record(self) -> None:
        os.makedirs(self.run_dir, exist_ok=True)
        rec = {"pid": self.proc.pid if self.proc else None, "port": self.port, "started": time.time(),
               "module": self.spec.module, "mode": self.mode, "owner": "m17link-studio", "owner_pid": os.getpid(),
               "nonce": secrets.token_hex(8)}
        tmp = self.record_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rec, f)
        os.replace(tmp, self.record_path)

    def _check_record(self) -> None:
        """A record left by an earlier Studio session: removed when its process is gone (stale PID); otherwise kept
        for information only. Such a process is never stopped from here."""
        try:
            with open(self.record_path, encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            return
        pid = int(rec.get("pid") or 0)
        if not pid_alive(pid):
            self._remove_record()
            self.status.detail = f"removed a stale record of process {pid}"
            return
        self.previous_record = rec

    def _remove_record(self) -> None:
        try:
            os.unlink(self.record_path)
        except OSError:
            pass

    # ---- lifecycle ------------------------------------------------------------------------------------------
    def _set(self, state: str, detail: str = "", **kw) -> None:
        st = self.status
        if st.state != state:
            st.since = time.time()
        st.state, st.detail = state, detail
        st.mode, st.url = self.mode, self.url
        st.owned = self.proc is not None and self.proc.poll() is None
        st.pid = self.proc.pid if self.proc is not None else None
        st.log = self.log_path if self.proc is not None else ""
        for k, v in kw.items():
            setattr(st, k, v)

    def start(self) -> Status:
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:
                return self.status
            missing = self.missing_dependencies()
            if missing:
                self._set(UNAVAILABLE, "missing: " + ", ".join(missing) + " (run INSTALL.bat or pip install -r "
                                       f"{self.spec.key}/requirements.txt)")
                return self.status
            if self.mode != "simulation" and not self.spec.local_real:
                if self.remote_url:
                    return self.poll()             # it runs elsewhere: connect only
                if not (self.config_file and os.path.isfile(self.config_file)):
                    self._set(CONFIG_REQUIRED, f"{self.spec.name} runs on the Raspberry Pi: set its address, or a "
                                               "configuration file to run it here")
                    return self.status
            ok, ver = self.identify()
            if ok and self.alive():                # an instance already answers: use it, start nothing
                self._set(CONNECTED, "already running (not started by this Studio: it is left running)",
                          version=ver)
                return self.status
            if port_in_use(self.port):
                if self.mode == "simulation" and self.remote_url is None:
                    old = self.port
                    self.port = free_port()
                    self.status.detail = f"port {old} is used by another program: using {self.port}"
                else:
                    self._set(ERROR, f"port {self.port} is used by another program (not {self.spec.name})")
                    return self.status
            args = self.spec.demo_args(self) if self.mode == "simulation" else self.spec.real_args(self)
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            if self.mode == "simulation":
                os.makedirs(self.data_dir, exist_ok=True)
            env = dict(os.environ)
            env["PYTHONPATH"] = os.pathsep.join([os.path.join(ROOT, p) for p in APP_PATHS] +
                                                ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
            env["M17LINK_RUN_DIR"] = self.run_dir
            env["PYTHONIOENCODING"] = "utf-8"
            self._log_f = open(self.log_path, "a", encoding="utf-8", errors="replace")
            self._log_f.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} Studio starts {self.spec.name} "
                              f"({self.mode}) on port {self.port}\n")
            self._log_f.flush()
            kw = {}
            if sys.platform.startswith("win"):
                kw["creationflags"] = 0x08000000      # CREATE_NO_WINDOW: no console window per service
            try:
                self.proc = subprocess.Popen([self.python, "-m", self.spec.module] + args, cwd=ROOT, env=env,
                                             stdout=self._log_f, stderr=subprocess.STDOUT,
                                             stdin=subprocess.DEVNULL, **kw)
            except OSError as e:
                self._log_f.close()
                self._log_f = None
                self._set(ERROR, f"could not start: {e}")
                return self.status
            self._stop_requested = False
            self._healthy_once = False
            self._fails = 0
            self._started_at = time.monotonic()
            self._write_record()
            self._set(STARTING, f"started process {self.proc.pid}")
            return self.status

    def stop(self, timeout: float = 10.0) -> Status:
        """Stop the process this Studio started. Anything else (an instance found running) is left alone."""
        with self.lock:
            p = self.proc
            if p is None:
                if self.status.state == CONNECTED:
                    self._set(CONNECTED, "not started by this Studio: it is left running")
                return self.status
            self._stop_requested = True
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(5)
            if self._log_f:
                self._log_f.close()
                self._log_f = None
            self._remove_record()
            self.proc = None
            self._set(STOPPED, f"stopped (exit code {p.returncode})")
            return self.status

    def poll(self) -> Status:
        with self.lock:
            p = self.proc
            if p is not None and p.poll() is not None:          # our process has ended
                code = p.returncode
                self.proc = None
                if self._log_f:
                    self._log_f.close()
                    self._log_f = None
                self._remove_record()
                if self._stop_requested:
                    self._set(STOPPED, f"stopped (exit code {code})")
                else:
                    self._set(ERROR, f"exited unexpectedly (code {code}); see {self.log_path}: "
                                     + redact(self.log_tail(3)).replace("\n", " | ")[:300])
                return self.status
            if p is None and self.status.state in (UNAVAILABLE, CONFIG_REQUIRED, ERROR):
                return self.status                                # until the next start or configuration change
            up = self.alive()
            if p is not None:
                if up:
                    if not self._healthy_once:
                        ok, ver = self.identify()
                        if not ok:
                            self._set(ERROR, f"something else answers on port {self.port}")
                            return self.status
                        self.status.version = ver
                    self._healthy_once, self._fails = True, 0
                    self._set(RUNNING, "answering health checks")
                elif not self._healthy_once:
                    if time.monotonic() - self._started_at > self.START_TIMEOUT_S:
                        self.stop(5)
                        self._set(ERROR, f"did not answer within {self.START_TIMEOUT_S:.0f} s (stopped); see "
                                         f"{self.log_path}")
                    else:
                        self._set(STARTING, "waiting for the first health check")
                else:
                    self._fails += 1
                    self._set(RECONNECTING if self._fails < 3 else DISCONNECTED,
                              f"process {p.pid} runs but does not answer ({self._fails} checks)")
                return self.status
            # not ours: an instance elsewhere (or nothing)
            if up:
                if self.status.state not in (CONNECTED,):
                    ok, ver = self.identify()
                    if not ok:
                        self._set(STOPPED, f"port {self.port} answers, but it is not {self.spec.name}")
                        return self.status
                    self.status.version = ver
                self._fails = 0
                self._set(CONNECTED, "answering (not started by this Studio)")
            elif self.status.state in (CONNECTED, RECONNECTING):
                self._fails += 1
                self._set(RECONNECTING if self._fails < 3 else DISCONNECTED, "stopped answering")
            elif self.status.state == DISCONNECTED:
                pass
            elif self.mode != "simulation" and not self.spec.local_real and not self.remote_url \
                    and not self.config_file:
                self._set(CONFIG_REQUIRED, f"set the {self.spec.name}'s address (it runs on the Raspberry Pi)")
            else:
                self._set(STOPPED, "")
            return self.status

    def log_tail(self, n: int = 50) -> str:
        try:
            with open(self.log_path, encoding="utf-8", errors="replace") as f:
                return "".join(f.readlines()[-n:])
        except OSError:
            return ""

    def open_page(self, opener: Callable[[str], bool] | None = None) -> tuple[bool, str]:
        """Open the application in the browser. Returns (opened, url); the caller shows the address when the
        browser could not be started."""
        url = self.page_url()
        try:
            ok = (opener or webbrowser.open)(url)
        except Exception:  # noqa: BLE001 - no browser, sandbox, ...: the address is shown instead
            ok = False
        return bool(ok), url


class ServiceManager:
    def __init__(self, base_dir: str | None = None, *, mode: str = "simulation", language: str = "en",
                 settings: dict | None = None, python: str | None = None):
        self.base_dir = base_dir or default_base_dir()
        self.language = language
        self.mode = mode
        s = settings or {}
        self.services: dict[str, ManagedService] = {}
        for key in START_ORDER:
            sp = SPECS[key]
            cfg = s.get(key, {})
            self.services[key] = ManagedService(sp, self.base_dir, mode=mode, port=cfg.get("port"),
                                                url=cfg.get("url"), config_file=cfg.get("config", ""),
                                                data_dir_real=cfg.get("data_dir", ""), python=python, manager=self)
        self._mon: threading.Thread | None = None
        self._mon_stop = threading.Event()
        self.listeners: list[Callable[[dict], None]] = []

    def set_mode(self, mode: str) -> None:
        """Switch simulation <-> real. Owned processes of the other mode are stopped first (never others)."""
        if mode == self.mode:
            return
        for s in self.services.values():
            s.stop()
            s.mode = mode
            s._set(STOPPED, "")
        self.mode = mode

    def start(self, key: str) -> Status:
        return self.services[key].start()

    def stop(self, key: str) -> Status:
        return self.services[key].stop()

    def start_simulation(self) -> dict[str, Status]:
        """The integrated offline simulation: Station Map, Gateway and Home Station demos together."""
        self.set_mode("simulation")
        return {k: self.services[k].start() for k in START_ORDER}

    def stop_all(self) -> None:
        for k in reversed(START_ORDER):
            self.services[k].stop()

    def poll_all(self) -> dict[str, dict]:
        out = {k: s.poll().to_dict() for k, s in self.services.items()}
        for cb in list(self.listeners):
            cb(out)
        return out

    def snapshot(self) -> dict[str, dict]:
        return {k: s.status.to_dict() for k, s in self.services.items()}

    def wait_until(self, keys: list[str], states=HEALTHY, timeout: float = 90.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            st = self.poll_all()
            if all(st[k]["state"] in states for k in keys):
                return True
            if any(st[k]["state"] in (ERROR, UNAVAILABLE, CONFIG_REQUIRED) for k in keys):
                return False
            time.sleep(0.5)
        return False

    # ---- background monitor -----------------------------------------------------------------------------------
    def start_monitor(self, interval: float = 2.0) -> None:
        if self._mon is not None:
            return
        self._mon_stop.clear()

        def run():
            while not self._mon_stop.wait(interval):
                try:
                    self.poll_all()
                except Exception:  # noqa: BLE001 - a failed check is shown as a state, never a crash
                    pass
        self._mon = threading.Thread(target=run, name="studio-services", daemon=True)
        self._mon.start()

    def shutdown(self) -> None:
        self._mon_stop.set()
        if self._mon is not None:
            self._mon.join(5)
            self._mon = None
        self.stop_all()

    # ---- support -------------------------------------------------------------------------------------------
    def support_report(self, path: str | None = None) -> str:
        """A ZIP for a bug report: versions, service states, the last log lines (tokens removed). No databases,
        no configuration secrets, no message text beyond what the logs show."""
        import platform
        os.makedirs(os.path.join(self.base_dir, "reports"), exist_ok=True)
        path = path or os.path.join(self.base_dir, "reports",
                                    time.strftime("m17link-support-%Y%m%d-%H%M%S.zip"))
        info = {"what": "M17Link Studio support report", "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "python": sys.version, "platform": platform.platform(), "machine": platform.machine(),
                "mode": self.mode, "services": self.snapshot(),
                "dependencies": {k: s.missing_dependencies() for k, s in self.services.items()},
                "note": "logs are redacted (tokens); no database or configuration file is included"}
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("report.json", json.dumps(info, indent=1, default=str))
            for k, s in self.services.items():
                z.writestr(f"logs/{k}.log", redact(s.log_tail(400)))
        return path
