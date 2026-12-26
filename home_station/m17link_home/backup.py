# SPDX-License-Identifier: MIT
"""Backups (docs/home-station/BACKUP_RESTORE.md).

One archive per backup, m17link-home-<UTC time>.tar.gz:
  manifest.json   format, software version, schema, host, profile, counts, and every file's size and SHA-256
  SHA256SUMS      the same checksums in sha256sum(1) format (verifiable without this software)
  home.sqlite3    a consistent copy taken with SQLite's online backup API, integrity-checked before it is packed
  stations.json   the station directory with local aliases, notes and favourites (readable without SQLite)
  config/         the home station configuration and, if set, the SDR receiver's configuration, both REDACTED:
                  secrets and the paths of secret files are not in ordinary backups (SECURITY.md, secret management)

Verification never trusts the archive: members with absolute paths, "..", links or devices are refused; everything is
extracted into a new temporary directory; checksums, SQLite integrity and the schema version are checked there.
Restoring replaces the database only after that, keeping the previous one beside it.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import tarfile
import tempfile

from m17link.location_policy import DISPLAY, USES, withhold

from . import __version__, positions, redact
from .db import SCHEMA_VERSION

FORMAT = "m17link-home-backup/1"
NAME_RX = re.compile(r"^m17link-home-(\d{8}T\d{6}Z)(-[a-z0-9][a-z0-9-]*)?\.tar\.gz$")
ALLOWED = {"manifest.json", "SHA256SUMS", "home.sqlite3", "stations.json", "config/home.toml", "config/sdr_rx.toml"}


class BackupError(RuntimeError):
    pass


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


SECRET_LINE = re.compile(r"(?i)^\s*(token_file|token|password|secret|chat_id|api_key)\s*=")


def redact_toml(text: str) -> str:
    out = []
    for ln in text.splitlines():
        if SECRET_LINE.match(ln):
            key = ln.split("=", 1)[0].rstrip()
            out.append(f"# {key.strip()} = <not in ordinary backups: re-enter after restore>")
        else:
            out.append(redact.text(ln))
    return "\n".join(out) + "\n"


def _without_positions(path: str) -> int:
    """Take the coordinates out of a COPY of the database, also out of its free pages. Returns how many reports lost one."""
    c = sqlite3.connect(path)
    try:
        c.execute("PRAGMA secure_delete=ON")
        n = c.execute("""UPDATE locations SET latitude=NULL, longitude=NULL, event='{"position_withheld": true}' WHERE latitude IS NOT NULL""").rowcount
        c.execute("UPDATE stations SET loc_lat=NULL, loc_lon=NULL")
        c.commit()
        c.execute("VACUUM")
    finally:
        c.close()
    return n


def create(db, cfg, dest_dir: str, *, tag: str = "", whole: bool = True) -> dict:
    """``whole``: with the stored positions. Only for copies that stay on this computer (LOCATION_POLICY.md, backups)."""
    os.makedirs(dest_dir, mode=0o750, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    tag = re.sub(r"[^a-z0-9-]+", "-", tag.lower()).strip("-")[:32]    # a file-name part, never a path
    base = f"m17link-home-{stamp}{('-' + tag) if tag else ''}"
    name, n = f"{base}.tar.gz", 1
    while os.path.exists(os.path.join(dest_dir, name)):              # two backups in the same second
        n += 1
        name = f"{base}-{n}.tar.gz"
    final = os.path.join(dest_dir, name)
    with tempfile.TemporaryDirectory(prefix="m17home-bk-", dir=dest_dir) as tmp:
        files: dict[str, str] = {}
        info = db.backup(os.path.join(tmp, "home.sqlite3"))
        if info["integrity"] != "ok":
            raise BackupError(f"the database copy failed its integrity check: {info['integrity']}")
        files["home.sqlite3"] = os.path.join(tmp, "home.sqlite3")
        stations = db.query("SELECT * FROM stations ORDER BY callsign")
        with_positions = whole and bool(db.scalar("SELECT COUNT(*) FROM locations WHERE latitude IS NOT NULL"))
        withheld = 0 if whole else _without_positions(files["home.sqlite3"])
        if not whole:
            stations = withhold(stations)
        p = os.path.join(tmp, "stations.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"format": "m17link-home-stations/1", "stations": stations}, f, ensure_ascii=False, indent=1)
        files["stations.json"] = p
        os.makedirs(os.path.join(tmp, "config"))
        for src, arc in ((cfg.path, "config/home.toml"), (cfg.receiver.sdr_config, "config/sdr_rx.toml")):
            if src and os.path.isfile(src):
                p = os.path.join(tmp, arc)
                with open(src, encoding="utf-8") as f, open(p, "w", encoding="utf-8") as g:
                    g.write(redact_toml(f.read()))
                files[arc] = p
        sums = {arc: {"sha256": _sha(p), "bytes": os.path.getsize(p)} for arc, p in files.items()}
        manifest = {"format": FORMAT, "software": __version__, "schema": info["schema"], "created": stamp,
                    "host": socket.gethostname(), "profile": cfg.station.profile, "station": cfg.station.name,
                    "counts": {"messages": db.scalar("SELECT COUNT(*) FROM messages"),
                               "stations": len(stations), "events": db.scalar("SELECT COUNT(*) FROM events")},
                    "files": sums, "secrets_included": False, "contains_coordinates": with_positions, "positions_withheld": withheld,
                    "location_switches": positions.policy(cfg).to_dict()}
        mp = os.path.join(tmp, "manifest.json")
        with open(mp, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=1, ensure_ascii=False)
        sp = os.path.join(tmp, "SHA256SUMS")
        with open(sp, "w", encoding="ascii") as f:
            for arc, s in sorted(sums.items()):
                f.write(f"{s['sha256']}  {arc}\n")
        part = final + ".part"
        with tarfile.open(part, "w:gz") as t:
            for arc in ["manifest.json", "SHA256SUMS", *sorted(files)]:
                path = mp if arc == "manifest.json" else sp if arc == "SHA256SUMS" else files[arc]
                ti = t.gettarinfo(path, arcname=arc)
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = ""
                ti.mode = 0o640
                with open(path, "rb") as f:
                    t.addfile(ti, f)
        os.chmod(part, 0o640)
        os.replace(part, final)
    return {"file": name, "path": final, "bytes": os.path.getsize(final), "sha256": _sha(final), **manifest["counts"],
            "schema": manifest["schema"], "contains_coordinates": with_positions, "positions_withheld": withheld}


def list_backups(dest_dir: str) -> list[dict]:
    out = []
    try:
        names = sorted(os.listdir(dest_dir), reverse=True)
    except OSError:
        return out
    for n in names:
        m = NAME_RX.match(n)
        if m:
            p = os.path.join(dest_dir, n)
            out.append({"file": n, "created": m.group(1), "bytes": os.path.getsize(p)})
    return out


def rotate(dest_dir: str, keep: int) -> list[str]:
    gone = []
    for b in list_backups(dest_dir)[keep:]:
        os.remove(os.path.join(dest_dir, b["file"]))
        gone.append(b["file"])
    return gone


def _safe_extract(archive: str, into: str) -> list[str]:
    names = []
    try:
        t = tarfile.open(archive, "r:gz")
    except (tarfile.TarError, OSError, EOFError) as e:
        raise BackupError(f"not a readable backup archive: {type(e).__name__}") from None
    with t:
        try:
            members = t.getmembers()
        except (tarfile.TarError, EOFError, OSError) as e:
            raise BackupError(f"the archive is damaged: {type(e).__name__}") from None
        for m in members:
            if not m.isfile() or m.name.startswith("/") or ".." in m.name.split("/") or m.name not in ALLOWED:
                raise BackupError(f"refused archive member {m.name!r} (only the known backup files are accepted)")
            if m.size > 4 << 30:
                raise BackupError(f"{m.name}: implausibly large")
        for m in members:
            dest = os.path.join(into, m.name)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            try:
                src = t.extractfile(m)
                with open(dest, "wb") as f:
                    shutil.copyfileobj(src, f)
            except (tarfile.TarError, EOFError, OSError, zlib_error()) as e:
                raise BackupError(f"{m.name}: could not be read from the archive ({type(e).__name__})") from None
            names.append(m.name)
    return names


def zlib_error():
    import zlib
    return zlib.error


def verify(archive: str, into: str | None = None) -> dict:
    """Check a backup completely in a temporary directory (or `into`, which must be empty). Returns the manifest
    with "ok": True, or raises BackupError naming the first problem."""
    own = into is None
    tmp = tempfile.mkdtemp(prefix="m17home-verify-") if own else into
    try:
        if os.listdir(tmp):
            raise BackupError(f"{tmp} is not empty")
        names = _safe_extract(archive, tmp)
        if "manifest.json" not in names or "home.sqlite3" not in names:
            raise BackupError("manifest.json or home.sqlite3 is missing")
        try:
            with open(os.path.join(tmp, "manifest.json"), encoding="utf-8") as f:
                man = json.load(f)
        except ValueError:
            raise BackupError("manifest.json is not valid JSON") from None
        if man.get("format") != FORMAT:
            raise BackupError(f"unknown backup format {man.get('format')!r}")
        for arc, s in man.get("files", {}).items():
            p = os.path.join(tmp, arc)
            if not os.path.isfile(p):
                raise BackupError(f"{arc} is listed in the manifest but missing")
            if _sha(p) != s["sha256"] or os.path.getsize(p) != s["bytes"]:
                raise BackupError(f"{arc}: checksum mismatch (the backup is corrupted)")
        extra = set(names) - set(man.get("files", {})) - {"manifest.json", "SHA256SUMS"}
        if extra:
            raise BackupError(f"files not in the manifest: {', '.join(sorted(extra))}")
        if man.get("schema", 0) > SCHEMA_VERSION:
            raise BackupError(f"the backup's schema {man['schema']} is newer than this software ({SCHEMA_VERSION})")
        c = sqlite3.connect(f"file:{os.path.join(tmp, 'home.sqlite3')}?mode=ro", uri=True)
        try:
            ok = c.execute("PRAGMA integrity_check").fetchone()[0]
            n = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            ver = c.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.DatabaseError as e:
            raise BackupError(f"home.sqlite3 is not a valid database: {e}") from None
        finally:
            c.close()
        if ok != "ok":
            raise BackupError(f"home.sqlite3 failed its integrity check: {ok}")
        if ver != man.get("schema"):
            raise BackupError("the database's schema does not match the manifest")
        if n != (man.get("counts") or {}).get("messages"):
            raise BackupError("the message count does not match the manifest")
        if man.get("secrets_included"):
            raise BackupError("this archive says it contains secrets: ordinary backups never do")
        man["ok"] = True
        man["verified_in"] = tmp if not own else "(temporary directory, removed)"
        return man
    finally:
        if own:
            shutil.rmtree(tmp, ignore_errors=True)


def restore(archive: str, db_path: str) -> dict:
    """Replace the database with the backup's (the station must be stopped: restore.sh does that). The current one
    is kept as <db>.pre-restore-<time>. Configuration files are never overwritten (they are redacted anyway)."""
    tmp = tempfile.mkdtemp(prefix="m17home-restore-", dir=os.path.dirname(os.path.abspath(db_path)) or ".")
    try:
        man = verify(archive, into=tmp)
        kept = None
        if os.path.exists(db_path):
            stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            kept = f"{db_path}.pre-restore-{stamp}"
            c = sqlite3.connect(db_path)
            try:
                c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                c.close()
            os.replace(db_path, kept)
            for ext in ("-wal", "-shm"):
                if os.path.exists(db_path + ext):
                    os.remove(db_path + ext)
        shutil.copyfile(os.path.join(tmp, "home.sqlite3"), db_path + ".restoring")
        os.replace(db_path + ".restoring", db_path)
        os.chmod(db_path, 0o640)
        return {"restored": True, "from": os.path.basename(archive), "previous_kept_as": kept,
                "counts": man.get("counts"), "schema": man.get("schema"), "contains_coordinates": man.get("contains_coordinates"),
                # never switched on by a restore: they are in a file of their own, beside the database
                "were_on_in_the_backup": [k for k in USES if (man.get("location_switches") or {}).get(k) is True and k != DISPLAY]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_manifest(archive: str) -> dict:
    with tarfile.open(archive, "r:gz") as t:
        f = t.extractfile("manifest.json")
        return json.load(io.TextIOWrapper(f, encoding="utf-8"))
