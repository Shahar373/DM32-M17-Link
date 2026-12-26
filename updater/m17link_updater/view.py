# SPDX-License-Identifier: MIT
"""What Studio and the web page show. One place chooses every Hebrew sentence; the two UIs only lay it out."""
import time

from . import facts, library
from . import texts_he as he


def date(ts):
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts)) if ts else None


def compatibility(man, record):
    comp = man["compatible"]
    if record["data_flash_jedec"] not in comp["data_flash_jedec"] or record["program_flash_jedec"] not in comp["program_flash_jedec"]:
        return "incompatible"
    if record.get("data_format") and comp["data_format"] != record["data_format"]:
        return "data_format_change"
    return "ok"


def artifact(man, record, store):
    sha = man["application"]["sha256"]
    code = compatibility(man, record) if record else "incompatible"
    return {"sha256": sha, "confirm": sha[-8:], "name": man["name"], "commit": man["commit"], "profile": man["profile"],
            "label_he": he.LABELS[man["label"]], "reproduced": man["reproduced"], "size": man["application"]["size"],
            "compatible": code == "ok", "compatibility_he": he.COMPAT[code],
            "authorized": bool(record) and store.authorized(sha, record["device_id"]),
            "no_answer_he": he.NO_ANSWER_ASKED if man.get("get_info") is False else None,
            "previous": bool(record) and sha in store.installed_versions(record["device_id"])}


def recovery(job):
    """job: a journal summary or Job.data(). Which piece of advice fits what the facts say."""
    state, code = job.get("state"), (job.get("error") or {}).get("code")
    if job.get("next") in ("recover", "check", "operator"):
        return job["next"]
    if state == "ABORTED":
        return "no_answer" if code == "radio_no_answer" else "untouched"
    return "none"


def radio_advice(unresolved):
    """For a radio whose installation is still open: an action that wrote nothing changes nothing about it (S8-40)."""
    if unresolved.get("next") in ("recover", "check", "operator"):
        return unresolved["next"]
    return "check" if (unresolved.get("facts") or {}).get("flash") == "verified" else "recover"


def _line(key, state, tone):
    return {"key": key, "label_he": he.LINE_LABELS[key], "state": state, "tone": tone, "text_he": he.LINES[key][state]}


def lines(state, f, running, pending, compared=0):
    """The five answers of an installation, each by itself (C7 revision 3)."""
    wrote = f["flash"] != "not_written"
    if running:
        installation = ("running", "none")
    elif facts.firmware_installed(state, f):
        installation = ("installed", "ok")
    elif not wrote:
        installation = ("not_written", "none")
    elif state == "FAILED" or f["flash"] == "mismatch" or f["boot"] == "failed":
        installation = ("failed", "bad")
    else:
        installation = ("unknown", "warn")
    tones = {"verified": "ok", "confirmed": "ok", "restored": "ok", "mismatch": "bad", "failed": "bad", "unknown": "warn",
             "unconfirmed": "warn", "not_restored": "warn"}
    flash, boot, identity, gateway = f["flash"], f["boot"], f["identity"], f["gateway"]
    if running and flash != "verified":
        flash = "pending"
    if running and boot != "confirmed":
        boot = "pending"
    if running and identity != "verified":
        identity = "pending"
    elif identity == "not_applicable" and not wrote:
        identity = "not_written"
    if gateway != "not_applicable" and (running or pending):
        gateway = "with_updater" if running else "pending"
    out = [_line("installation", *installation)] + [
        _line(k, v, tones.get(v, "none")) for k, v in (("flash", flash), ("boot", boot), ("identity", identity), ("gateway", gateway))]
    if identity == "verified" and not compared:
        out[3]["text_he"] = he.CALLSIGN_ONLY
    return out


def job(summary, unresolved=None):
    """``unresolved``: the journal's open installation of this radio, if any; the advice is about that."""
    if not summary:
        return None
    state, err = summary.get("state"), summary.get("error")
    done, total = summary.get("done_bytes"), summary.get("total_bytes")
    result, f = summary.get("result") or {}, summary.get("facts") or facts.initial(False)
    running = state not in ("DONE", "ABORTED", "FAILED", "UNKNOWN")
    firmware = summary.get("kind") in ("update", "recover", "restore_stock", "check")
    pending = bool(summary.get("busy")) and not running          # the gateway is still being asked
    installed = facts.firmware_installed(state, f)
    after = "none" if running or pending else facts.gateway_next(state, f)
    success = facts.success(state, f)
    advice = radio_advice(unresolved) if unresolved and not running else recovery(summary)
    next_he = None
    if after != "none":
        key = after if after == "resume" else after + ("_installed" if installed else "_radio" if summary.get("next", "none") != "none" or unresolved else "")
        next_he = he.GATEWAY_NEXT.get(key) or he.GATEWAY_NEXT[after]
    return {"job_id": summary["job_id"], "kind": summary.get("kind"), "kind_he": he.KINDS.get(summary.get("kind"), ""),
            "state": state,
            "state_he": (he.STARTED_UNIDENTIFIED if f.get("boot") == "confirmed" else he.VERIFIED_UNCONFIRMED)
            if state == "UNKNOWN" and f.get("flash") == "verified"
            else he.STATES.get(state, state),
            "step_he": he.STEPS.get(summary.get("step")) if running else None,
            "percent": int(100 * done / total) if running and total else None,
            "action": summary.get("user_action") if running else None,
            "action_he": he.ACTIONS.get(summary.get("user_action")) if running else None,
            "running": running, "can_cancel": running and not summary.get("touched"),
            "waiting_off": running and summary.get("user_action") == "radio_off",
            "waiting_restart": state == "WAIT_RESTART",
            "error_code": err and err["code"], "error_he": err and he.error(err["code"]), "error_detail": err and err["detail"],
            "recovery": advice, "recovery_he": he.RECOVERY[advice],
            "facts": f, "next": summary.get("next", "none"), "success": success, "firmware_installed": installed,
            "success_he": (he.SUCCESS_UNASKED if f.get("identity") == "not_applicable" else he.SUCCESS)
            if success and firmware else None,
            "installed_he": he.INSTALLED_GATEWAY_BEHIND if installed and not success and not pending else None,
            "lines": lines(state, f, running, pending, result.get("capabilities_compared")) if firmware else [],
            "gateway": None if running or pending else f.get("gateway"), "gateway_next": after, "gateway_next_he": next_he,
            "warning_he": he.UNKNOWN_PROGRAM if result.get("unknown_program") else None,
            "sectors_written": result.get("sectors_written")}


def device(record):
    if not record:
        return None
    seen, backup = record.get("last_seen") or {}, record.get("data_backup")
    lib = record.get("library") or {"installed": None, "confirmed": None}
    saved = (record.get("saved_unknown") or {}).get("sha256")
    return {"device_id": record["device_id"], "label": record["label"], "callsign": record["callsign"],
            "saved_confirm": saved[-8:] if saved else None, "saved_warning_he": he.SAVED_WARNING if saved else None,
            "first_update_he": None if lib.get("installed") else he.FIRST_UPDATE,
            "current": {"name": seen.get("name"), "commit": seen.get("commit"), "sha256": seen.get("sha256"),
                        "seen": date(seen.get("at"))},
            "current_he": (seen.get("name") or ("קושחת היצרן" if seen.get("stock") else "לא מזוהה" if seen.get("at") else "עוד לא נקרא מהמכשיר")),
            "backup_he": he.BACKUP_NOTE.format(date=date(backup["at"])) if backup else he.BACKUP_NONE,
            "has_backup": bool(backup),
            "stock_confirm": (record.get("stock_app_sha256") or "")[-8:] or None,
            "recovery_confirm": (library.recovery_image(record) or "")[-8:] or None,
            "before_confirm": ((record.get("previous_app") or {}).get("sha256") or "")[-8:] or None,
            "working_he": _entry(lib["confirmed"], he.NEVER_CONFIRMED),
            "unconfirmed_he": _entry(lib["installed"], None) if lib["installed"] and not library.works(lib["installed"]) else None}


def _entry(entry, otherwise):
    if not entry:
        return otherwise
    return f"{entry['name'] or he.UNNAMED} · {date(entry['at'])}"


def gateway(leases):
    held = leases.holds_gateway()
    return {"managed": leases.managed, "held": held, "text_he": he.GATEWAY_HELD if held else None}
