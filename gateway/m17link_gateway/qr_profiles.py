# SPDX-License-Identifier: MIT
"""Quick reply profiles (docs/phase10/QUICK_REPLY_PROFILES.md).

The radio keeps its quick replies in RAM only (decision 3.2): they are lost at power-off. The gateway keeps named
profiles in its database as host-side backups, in the SDK's m17link.quick_replies v1 format. Nothing is ever written
to a radio automatically, on connection or otherwise. A restore is a person's explicit act: it names the profile and
the exact content (its SHA-256) and the radio content it saw in the preview; the gateway then writes it with QR_SET
and reads it back (QR_GET), and reports success only when the radio holds the same list.

Limits: "standard" is the default firmware (8 replies x 24 bytes), "extended" the experimental msg-long profile
(12 x 48). A radio that answers QR_GET reports its own limits; a restore is validated against those.
"""
from __future__ import annotations

import hashlib
import unicodedata
import json

from m17link import quick_replies as QR

from . import db as D

LIMITS = {"standard": QR.FIRMWARE, "extended": QR.PROPOSED}


class ProfileError(ValueError):
    pass


def canonical(doc: dict) -> dict:
    """The parts that matter, in a fixed form (for the hash and for comparison)."""
    return {"format": QR.FORMAT, "version": QR.VERSION, "max_bytes": int(doc.get("max_bytes", 0)),
            "replies": [{"id": int(r["id"]), "text": r["text"]} for r in doc.get("replies", [])]}


def digest(doc: dict) -> str:
    return hashlib.sha256(json.dumps(canonical(doc), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def diff(profile: dict, radio: dict | None) -> list[dict]:
    """Slot by slot (by id): same, changed, only in the profile, only in the radio."""
    a = {r["id"]: r["text"] for r in profile["replies"]}
    b = {r["id"]: r["text"] for r in (radio or {"replies": []})["replies"]}
    out = []
    for i in sorted(set(a) | set(b)):
        if i in a and i in b:
            out.append({"id": i, "status": "same" if a[i] == b[i] else "changed", "profile": a[i], "radio": b[i]})
        elif i in a:
            out.append({"id": i, "status": "only_profile", "profile": a[i], "radio": None})
        else:
            out.append({"id": i, "status": "only_radio", "profile": None, "radio": b[i]})
    if radio is not None and [r["id"] for r in profile["replies"]] != [r["id"] for r in radio["replies"]] and \
            all(d["status"] == "same" for d in out):
        out.append({"id": None, "status": "order", "profile": None, "radio": None})
    return out


class QuickReplyProfiles:
    def __init__(self, core):
        self.core = core

    # ---- profiles -------------------------------------------------------------------------------------------------
    def list(self) -> list[dict]:
        return [self._row(r) for r in self.core.db.query("SELECT * FROM quick_reply_profiles ORDER BY name")]

    def get(self, pid: str) -> dict:
        r = self.core.db.one("SELECT * FROM quick_reply_profiles WHERE id = ?", (pid,))
        if r is None:
            raise KeyError(pid)
        return self._row(r)

    @staticmethod
    def _row(r: dict) -> dict:
        d = dict(r)
        d["doc"] = json.loads(d["doc"])
        return d

    def check(self, doc: dict, limits: str) -> list[str]:
        if limits not in LIMITS:
            return [f"limits must be one of {', '.join(LIMITS)}"]
        return QR.validate(doc, LIMITS[limits])

    def save(self, name: str, doc: dict, limits: str = "standard", radio: str = "", actor: str = "api") -> tuple[dict, bool]:
        """Create or update a profile by name. Returns (profile, changed). The same content under another name is
        refused as a duplicate (it would be two names for one backup)."""
        name = (name or "").strip()
        if not 1 <= len(name) <= 64 or any(ord(c) < 32 for c in name):
            raise ProfileError("a profile name is 1-64 printable characters")
        if isinstance(doc, list):
            doc = QR.build([str(x) for x in doc], LIMITS.get(limits, QR.FIRMWARE))
        if isinstance(doc, dict) and "replies" in doc:
            doc = dict(doc, replies=[dict(r, text=unicodedata.normalize("NFC", r.get("text", "")))
                                     if isinstance(r, dict) else r for r in doc["replies"]])
        errs = self.check(doc, limits)
        if errs:
            raise ProfileError("; ".join(errs))
        doc = canonical(doc)
        sha = digest(doc)
        now = D.utcnow()
        same = self.core.db.one("SELECT id, name FROM quick_reply_profiles WHERE sha256 = ?", (sha,))
        cur = self.core.db.one("SELECT * FROM quick_reply_profiles WHERE name = ?", (name,))
        if same and (cur is None or same["id"] != cur["id"]):
            raise ProfileError(f"the same replies are already saved as {same['name']!r}")
        if cur is not None:
            if cur["sha256"] == sha and cur["limits"] == limits:
                return self._row(cur), False
            self.core.db.execute("UPDATE quick_reply_profiles SET doc = ?, sha256 = ?, limits = ?, radio = ?, "
                                 "version = version + 1, updated_at = ? WHERE id = ?",
                                 (json.dumps(doc, ensure_ascii=False), sha, limits, radio, now, cur["id"]))
            self.core.db.audit(actor, "qr.update", cur["id"], {"name": name, "sha256": sha})
            return self.get(cur["id"]), True
        pid = D.new_id()
        self.core.db.insert("quick_reply_profiles", {"id": pid, "name": name, "radio": radio, "limits": limits,
                                                     "doc": json.dumps(doc, ensure_ascii=False), "sha256": sha,
                                                     "created_at": now, "updated_at": now})
        self.core.db.audit(actor, "qr.create", pid, {"name": name, "sha256": sha})
        return self.get(pid), True

    def delete(self, pid: str, actor: str) -> None:
        if self.core.db.execute("DELETE FROM quick_reply_profiles WHERE id = ?", (pid,)) == 0:
            raise KeyError(pid)
        self.core.db.audit(actor, "qr.delete", pid, {})

    def export(self, pid: str) -> str:
        p = self.get(pid)
        doc = dict(p["doc"], profile={"name": p["name"], "limits": p["limits"], "version": p["version"],
                                      "sha256": p["sha256"]})
        return QR.dumps(doc)

    def import_text(self, text: str, name: str | None, actor: str) -> tuple[dict, bool]:
        try:
            doc = QR.loads(text)
        except (ValueError, UnicodeDecodeError) as e:
            raise ProfileError(f"not JSON: {e}") from None
        if not isinstance(doc, dict):
            raise ProfileError("not a quick reply document")
        meta = doc.pop("profile", {}) if isinstance(doc.get("profile"), dict) else {}
        limits = meta.get("limits") if meta.get("limits") in LIMITS else (
            "extended" if int(doc.get("max_bytes") or 0) > QR.FIRMWARE.max_bytes or
            len(doc.get("replies") or []) > QR.FIRMWARE.max_replies else "standard")
        return self.save(name or meta.get("name") or "imported", doc, limits, actor=actor)

    # ---- the radio ------------------------------------------------------------------------------------------------
    def read_radio(self) -> dict:
        """QR_GET (read only). Raises ProfileError when the radio cannot answer."""
        try:
            st = self.core.radio.quick_replies_get()
        except Exception as e:  # noqa: BLE001
            raise ProfileError(f"cannot read the radio's quick replies: {e}") from None
        doc = st.document
        out = {"persistent": st.persistent, "pending": st.pending, "no_snapshot": st.no_snapshot,
               "last_set_status": st.set_status_name, "doc": canonical(doc) if doc else None,
               "limits": None, "sha256": digest(doc) if doc else None, "simulated": self.core.simulated}
        if doc:
            lim = QR.radio_limits(doc)
            out["limits"] = {"max_bytes": lim.max_bytes, "slots": lim.max_replies}
        return out

    def compare(self, pid: str) -> dict:
        p = self.get(pid)
        r = self.read_radio()
        d = diff(p["doc"], r["doc"])
        errs = []
        if r["limits"]:
            errs = QR.validate(p["doc"], QR.Limits(r["limits"]["max_bytes"], r["limits"]["slots"], "radio"))
        return {"profile": p, "radio": r, "diff": d, "identical": r["doc"] is not None and QR.same_list(p["doc"],
                                                                                                         r["doc"]),
                "fits_radio": not errs, "problems": errs}

    def restore(self, pid: str, *, expect_sha: str, radio_sha: str | None, actor: str) -> dict:
        """Write a profile to the radio: only on explicit request, only the content the person saw, only if the
        radio still holds what the preview showed. Verified by reading it back."""
        p = self.get(pid)
        if expect_sha != p["sha256"]:
            raise ProfileError("the profile changed since the preview: compare again")
        before = self.read_radio()
        if (before["sha256"] or None) != (radio_sha or None):
            raise ProfileError("the radio's quick replies changed since the preview: compare again")
        lim = None
        if before["limits"]:
            lim = QR.Limits(before["limits"]["max_bytes"], before["limits"]["slots"], "radio")
            errs = QR.validate(p["doc"], lim)
            if errs:
                raise ProfileError("the radio cannot hold this profile: " + "; ".join(errs))
        self.core.db.audit(actor, "qr.restore.start", pid, {"sha256": p["sha256"], "radio_before": radio_sha})
        try:
            res = self.core.radio.quick_replies_set(p["doc"], lim)
        except Exception as e:  # noqa: BLE001
            self.core.db.audit(actor, "qr.restore.failed", pid, {"error": str(e)})
            raise ProfileError(f"the radio did not take it: {e}") from None
        after = self.read_radio()
        ok = after["doc"] is not None and QR.same_list(p["doc"], after["doc"])
        self.core.db.audit(actor, "qr.restore.done" if ok else "qr.restore.mismatch", pid,
                           {"sha256": p["sha256"], "radio_after": after["sha256"]})
        if not ok:
            raise ProfileError("read back differs from the profile: the radio holds something else")
        return {"verified": True, "radio": after, "persistent": bool(res.get("persistent")) if isinstance(res, dict)
                else False, "note": "the radio keeps quick replies in RAM: they are lost at power-off"}
