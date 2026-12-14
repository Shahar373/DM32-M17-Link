# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Receiver configuration (TOML, no secrets) and the protected Telegram token file.

Default places:
  Windows   %APPDATA%\\M17Link\\sdr_rx.toml           and %APPDATA%\\M17Link\\telegram_token.txt
  others    ~/.config/m17link/sdr_rx.toml           and ~/.config/m17link/telegram_token.txt
The token file is written by the setup wizard only (hidden input, never a command-line argument) and is limited to
the current user: icacls on Windows (inheritance removed, only the user), mode 0600 elsewhere. The configuration
holds the token file's path, never the token. Forwarding is off until the operator enables it, and it needs a
private chat id and at least one allowed source callsign.
"""
from __future__ import annotations

import dataclasses
import os
import pathlib
import subprocess
import sys
import tomllib

from m17link import core  # noqa: E402


def config_dir() -> pathlib.Path:
    if os.name == "nt":
        return pathlib.Path(os.environ.get("APPDATA") or pathlib.Path.home() / "AppData" / "Roaming") / "M17Link"
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "m17link"


def default_config_path() -> pathlib.Path:
    return config_dir() / "sdr_rx.toml"


def default_token_path() -> pathlib.Path:
    return config_dir() / "telegram_token.txt"


class ConfigError(ValueError):
    pass


@dataclasses.dataclass
class Receiver:
    source: str = "sdrconnect"          # sdrconnect | soapy | pluto | file | synthetic
    channel_hz: float = 0.0             # the M17 channel the DM32 transmits on (required)
    sample_rate: float = 250_000.0
    lo_offset_hz: float = 50_000.0      # the SDR is tuned this far below the channel (keeps the DC spike out)
    receiver_name: str = "RSP1B"
    # SDRconnect
    host: str = "127.0.0.1"
    port: int = 5454
    control: bool = True                # set rate and centre in SDRconnect; false: use what SDRconnect is set to
    lna_state: int = -1                 # -1: leave SDRconnect's RF gain as it is
    device_serial: str = ""
    # SoapySDR (RSP1B through SoapySDRPlay3, PLUTO through SoapyPlutoSDR)
    soapy_args: str = "driver=sdrplay"
    gain_db: float = -1.0               # -1: AGC
    antenna: str = ""
    ppm: float = 0.0
    bandwidth_hz: float = 0.0
    # replay
    file: str = ""
    invert: bool = False


@dataclasses.dataclass
class Filters:
    allowed_sources: list = dataclasses.field(default_factory=list)       # required to forward anything
    allowed_destinations: list = dataclasses.field(default_factory=list)  # empty: any ("@ALL" for broadcast)
    allowed_can: list = dataclasses.field(default_factory=list)           # empty: any


@dataclasses.dataclass
class Telegram:
    enabled: bool = False
    token_file: str = ""
    chat_id: int = 0
    queue_max: int = 200


@dataclasses.dataclass
class Logs:
    dir: str = ""                       # default: <config dir>/sessions


@dataclasses.dataclass
class Config:
    receiver: Receiver = dataclasses.field(default_factory=Receiver)
    filters: Filters = dataclasses.field(default_factory=Filters)
    telegram: Telegram = dataclasses.field(default_factory=Telegram)
    logs: Logs = dataclasses.field(default_factory=Logs)
    path: str = ""

    def log_dir(self) -> pathlib.Path:
        return pathlib.Path(self.logs.dir) if self.logs.dir else config_dir() / "sessions"

    def public(self) -> dict:
        """The configuration without anything secret (for logs, reports and diagnostics)."""
        d = {k: dataclasses.asdict(getattr(self, k)) for k in ("receiver", "filters", "telegram", "logs")}
        d["telegram"]["token_file"] = "(set)" if self.telegram.token_file else "(not set)"
        return d


SECTIONS = {"receiver": Receiver, "filters": Filters, "telegram": Telegram, "logs": Logs}


def from_dict(raw: dict, path: str = "") -> Config:
    cfg = Config(path=path)
    for name, val in raw.items():
        if name not in SECTIONS:
            raise ConfigError(f"unknown section [{name}]")
        cls = SECTIONS[name]
        fields = {f.name: f for f in dataclasses.fields(cls)}
        obj = getattr(cfg, name)
        for k, v in val.items():
            if k not in fields:
                raise ConfigError(f"unknown key {k!r} in [{name}]")
            cur = getattr(obj, k)
            if isinstance(cur, bool):
                if not isinstance(v, bool):
                    raise ConfigError(f"[{name}] {k} must be true or false")
            elif isinstance(cur, float):
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    raise ConfigError(f"[{name}] {k} must be a number")
                v = float(v)
            elif isinstance(cur, int):
                if isinstance(v, bool) or not isinstance(v, int):
                    raise ConfigError(f"[{name}] {k} must be a whole number")
            elif isinstance(cur, str):
                if not isinstance(v, str):
                    raise ConfigError(f"[{name}] {k} must be text in quotes")
            elif isinstance(cur, list):
                if not isinstance(v, list):
                    raise ConfigError(f"[{name}] {k} must be a list, e.g. [\"4Z5ABC\"]")
            setattr(obj, k, v)
    return cfg


def load(path: str | os.PathLike | None = None) -> Config:
    p = pathlib.Path(path) if path else default_config_path()
    if not p.exists():
        raise ConfigError(f"no configuration at {p}: run SETUP_TELEGRAM.bat (or: python -m m17link_sdr setup)")
    try:
        raw = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{p}: {e}") from None
    cfg = from_dict(raw, str(p))
    return cfg


def callsign_ok(cs: str) -> bool:
    return cs.upper() in ("@ALL",) or core.addr_encode(cs.upper()) is not None


def validate(cfg: Config, *, for_live: bool = True) -> list[str]:
    """Problems that stop the receiver or forwarding (empty list: fine)."""
    errs = []
    r = cfg.receiver
    if r.source not in ("sdrconnect", "soapy", "pluto", "file", "synthetic"):
        errs.append(f"[receiver] source {r.source!r}: use sdrconnect, soapy, pluto, file or synthetic")
    if for_live and r.source in ("sdrconnect", "soapy", "pluto") and not 1e6 <= r.channel_hz <= 6e9:
        errs.append("[receiver] channel_hz is not set to an M17 channel frequency in Hz (e.g. 433475000)")
    if r.sample_rate < 48000:
        errs.append("[receiver] sample_rate must be 48000 or more")
    if abs(r.lo_offset_hz) > r.sample_rate / 2 - 7000:
        errs.append(f"[receiver] lo_offset_hz {r.lo_offset_hz:.0f} puts the channel outside the "
                    f"{r.sample_rate:.0f} S/s band")
    if r.source == "sdrconnect" and r.control and int(r.sample_rate) not in (
            62500, 125000, 250000, 500000, 1000000, 2000000, 6000000, 8000000, 10000000):
        errs.append("[receiver] SDRconnect accepts 62500, 125000, 250000, 500000, 1000000, 2000000, 6000000, "
                    "8000000 or 10000000 S/s (250000 recommended)")
    if r.host not in ("127.0.0.1", "localhost", "::1") and r.source == "sdrconnect":
        errs.append("[receiver] host: only this computer (127.0.0.1) is supported in Milestone A")
    for cs in cfg.filters.allowed_sources:
        if not isinstance(cs, str) or not callsign_ok(cs) or cs.upper() == "@ALL":
            errs.append(f"[filters] allowed_sources: {cs!r} is not a callsign")
    for cs in cfg.filters.allowed_destinations:
        if not isinstance(cs, str) or not callsign_ok(cs):
            errs.append(f"[filters] allowed_destinations: {cs!r} is not a callsign or @ALL")
    for c in cfg.filters.allowed_can:
        if not isinstance(c, int) or not 0 <= c <= 15:
            errs.append(f"[filters] allowed_can: {c!r} is not 0..15")
    t = cfg.telegram
    if t.enabled:
        if not cfg.filters.allowed_sources:
            errs.append("[telegram] enabled, but [filters] allowed_sources is empty: nothing would be forwarded "
                        "(name your own callsign)")
        if not t.chat_id:
            errs.append("[telegram] enabled, but chat_id is not set")
        if not t.token_file:
            errs.append("[telegram] enabled, but token_file is not set")
    if not 1 <= t.queue_max <= 10000:
        errs.append("[telegram] queue_max must be 1..10000")
    return errs


# ---- writing (the wizard) ---------------------------------------------------------------------------------------
def _toml_val(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_val(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def dumps(cfg: Config) -> str:
    out = ["# M17Link SDR receiver (receive only). No secrets here: the Telegram token is in token_file.", ""]
    for name in ("receiver", "filters", "telegram", "logs"):
        out.append(f"[{name}]")
        for f in dataclasses.fields(SECTIONS[name]):
            out.append(f"{f.name} = {_toml_val(getattr(getattr(cfg, name), f.name))}")
        out.append("")
    return "\n".join(out)


def save(cfg: Config, path: str | os.PathLike | None = None) -> pathlib.Path:
    p = pathlib.Path(path or cfg.path or default_config_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(dumps(cfg), encoding="utf-8")
    os.replace(tmp, p)
    cfg.path = str(p)
    return p


# ---- the token file ---------------------------------------------------------------------------------------------
def restrict_to_user(p: pathlib.Path) -> str:
    """Limit a file to the current user. Returns what was done (for the operator)."""
    if os.name == "nt":
        user = os.environ.get("USERNAME", "")
        if not user:
            return "could not restrict the file: USERNAME is not set"
        r = subprocess.run(["icacls", str(p), "/inheritance:r", "/grant:r", f"{user}:F"],
                           capture_output=True, text=True)
        return "limited to your Windows user (icacls)" if r.returncode == 0 else \
            f"icacls failed ({r.returncode}): the file keeps its inherited permissions"
    os.chmod(p, 0o600)
    return "mode 0600"


def write_token(token: str, path: str | os.PathLike | None = None) -> tuple[pathlib.Path, str]:
    p = pathlib.Path(path or default_token_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.unlink()
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(token.strip() + "\n")
    return p, restrict_to_user(p)


def token_file_problems(path: str | os.PathLike) -> list[str]:
    p = pathlib.Path(path)
    if not p.exists():
        return [f"token file not found: {p}"]
    probs = []
    if os.name == "nt":
        try:
            out = subprocess.run(["icacls", str(p)], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ["could not check the token file's permissions (icacls)"]
        user = os.environ.get("USERNAME", "").lower()
        ok = {"nt authority\\system", "builtin\\administrators", user}
        for line in out.splitlines():
            if "processed" in line.lower() or not line.strip():
                continue
            line = line.replace(str(p), "").strip()
            if ":" not in line:
                continue
            who = line.split(":")[0].strip().lower()
            if who and who not in ok and not who.endswith("\\" + user):
                probs.append(f"the token file is readable by {who!r}: run SETUP_TELEGRAM.bat again to rewrite it")
    else:
        st = p.stat()
        if st.st_mode & 0o077:
            probs.append(f"the token file is readable by others (mode {oct(st.st_mode & 0o777)}): chmod 600 it")
        if hasattr(os, "geteuid") and st.st_uid != os.geteuid():
            probs.append("the token file belongs to another user")
    return probs


def read_token(path: str | os.PathLike) -> str:
    p = pathlib.Path(path)
    probs = token_file_problems(p)
    if probs:
        raise ConfigError("; ".join(probs))
    tok = p.read_text(encoding="ascii", errors="strict").strip()
    if not tok:
        raise ConfigError(f"the token file {p} is empty")
    return tok


EXAMPLE = Config(
    receiver=Receiver(channel_hz=433_475_000.0),
    filters=Filters(allowed_sources=["N0CALL"]),
    telegram=Telegram(enabled=False, token_file=str(default_token_path()), chat_id=0))


if __name__ == "__main__":       # print the example configuration
    sys.stdout.write(dumps(EXAMPLE))
