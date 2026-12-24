# SPDX-License-Identifier: MIT
"""What Studio and the web page show. One place chooses every Hebrew sentence; the two UIs only lay it out."""
import time

from . import library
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
            "previous": bool(record) and sha in store.installed_versions(record["device_id"])}


def recovery(job):
    """job: a journal summary or Job.data()"""
    state, code = job.get("state"), (job.get("error") or {}).get("code")
    if state in ("FAILED", "UNKNOWN"):
        if job.get("verified"):
            return "unconfirmed" if state == "UNKNOWN" else "post_check"
        return "recover" if job.get("touched") else "untouched"
    if state == "ABORTED":
        return "no_answer" if code == "radio_no_answer" else "untouched"
    return "none"


def job(summary):
    if not summary:
        return None
    state, err = summary.get("state"), summary.get("error")
    done, total = summary.get("done_bytes"), summary.get("total_bytes")
    result = summary.get("result") or {}
    seen, gw = result.get("confirmation") or {}, result.get("gateway")
    running = state not in ("DONE", "ABORTED", "FAILED", "UNKNOWN")
    return {"job_id": summary["job_id"], "kind": summary.get("kind"), "kind_he": he.KINDS.get(summary.get("kind"), ""),
            "state": state,
            "state_he": he.VERIFIED_UNCONFIRMED if state == "UNKNOWN" and summary.get("verified") else he.STATES.get(state, state), "step_he": he.STEPS.get(summary.get("step")) if running else None,
            "percent": int(100 * done / total) if running and total else None,
            "action": summary.get("user_action") if running else None,
            "action_he": he.ACTIONS.get(summary.get("user_action")) if running else None,
            "running": running, "can_cancel": running and not summary.get("touched"),
            "waiting_restart": state == "WAIT_RESTART",
            "error_code": err and err["code"], "error_he": err and he.error(err["code"]), "error_detail": err and err["detail"],
            "recovery": recovery(summary), "recovery_he": he.RECOVERY[recovery(summary)],
            "verification_he": he.VERIFY[bool(summary.get("verified"))] if not running and summary.get("kind") in ("update", "recover", "restore_stock") else None,
            "confirmation": seen or None,
            "confirmation_he": [he.CONFIRM[k][v] for k, v in seen.items() if v in he.CONFIRM.get(k, {})],
            "gateway": gw, "gateway_he": he.GATEWAY.get(gw),
            "sectors_written": result.get("sectors_written")}


def device(record):
    if not record:
        return None
    seen, backup = record.get("last_seen") or {}, record.get("data_backup")
    lib = record.get("library") or {"installed": None, "confirmed": None}
    return {"device_id": record["device_id"], "label": record["label"], "callsign": record["callsign"],
            "current": {"name": seen.get("name"), "commit": seen.get("commit"), "sha256": seen.get("sha256"),
                        "seen": date(seen.get("at"))},
            "current_he": (seen.get("name") or ("קושחת היצרן" if seen.get("stock") else "לא מזוהה" if seen.get("at") else "עוד לא נקרא מהמכשיר")),
            "backup_he": he.BACKUP_NOTE.format(date=date(backup["at"])) if backup else he.BACKUP_NONE,
            "has_backup": bool(backup),
            "stock_confirm": (record.get("stock_app_sha256") or "")[-8:] or None,
            "recovery_confirm": (library.recovery_image(record) or "")[-8:] or None,
            "before_confirm": ((record.get("previous_app") or {}).get("sha256") or "")[-8:] or None,
            "working_he": _entry(lib["confirmed"], he.NEVER_CONFIRMED),
            "unconfirmed_he": _entry(lib["installed"], None) if lib["installed"] and lib["installed"]["reboot"] != "confirmed" else None}


def _entry(entry, otherwise):
    if not entry:
        return otherwise
    return f"{entry['name'] or he.UNNAMED} · {date(entry['at'])}"


def gateway(leases):
    held = leases.holds_gateway()
    return {"managed": leases.managed, "held": held, "text_he": he.GATEWAY["held"] if held else None}
