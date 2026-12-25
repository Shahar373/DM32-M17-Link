# SPDX-License-Identifier: MIT
"""What an update may claim (SHARED_CONTRACTS C7, revision 3). Independent facts, each with its own evidence; the final
state, the next step and whether the gateway may be resumed follow from them by the first matching row, and from nothing
else: not an exit code, not elapsed time.

flash     verified | mismatch | unknown | not_written
boot      confirmed | failed | unconfirmed | not_applicable        boot_evidence: get_info | operator | None
identity  verified | mismatch | unknown | not_applicable
gateway   restored | not_restored | unknown | not_applicable (direct mode)
"""

NEXT_NONE, NEXT_RECOVER, NEXT_CHECK, NEXT_OPERATOR = "none", "recover", "check", "operator"
ERRORS = {("FAILED", "boot"): "radio_did_not_start", ("UNKNOWN", "boot"): "boot_unconfirmed",
          ("FAILED", "identity"): "post_check_failed", ("UNKNOWN", "identity"): "identity_unconfirmed"}


def initial(managed):
    return {"flash": "not_written", "boot": "not_applicable", "identity": "not_applicable",
            "gateway": "unknown" if managed else "not_applicable", "boot_evidence": None, "recovery_required": False}


def writing(f):
    """From the first byte: what is true if everything stopped now."""
    f.update(flash="unknown", boot="unconfirmed", identity="unknown", boot_evidence=None, recovery_required=True)


def settle(f):
    f["recovery_required"] = f["flash"] != "not_written" and (f["flash"] != "verified" or f["boot"] == "failed")
    return f


def outcome(f):
    """-> (final state, next step, automatic resume of the gateway, error code or None)"""
    if f["flash"] == "not_written":
        return "ABORTED", NEXT_NONE, True, None
    if f["flash"] == "mismatch":
        return "FAILED", NEXT_RECOVER, False, "readback_mismatch"
    if f["flash"] == "unknown":
        return "UNKNOWN", NEXT_RECOVER, False, None          # the error that cut it short says what happened
    if f["boot"] == "failed":
        return "FAILED", NEXT_RECOVER, False, ERRORS["FAILED", "boot"]
    if f["boot"] != "confirmed":
        return "UNKNOWN", NEXT_CHECK, False, ERRORS["UNKNOWN", "boot"]
    if f["identity"] == "mismatch":
        return "FAILED", NEXT_OPERATOR, False, ERRORS["FAILED", "identity"]
    if f["identity"] == "verified":
        return "DONE", NEXT_NONE, True, None
    if f["identity"] == "not_applicable":
        return "DONE", NEXT_NONE, False, None                # such a radio has nothing to say to a gateway
    return "UNKNOWN", NEXT_CHECK, False, ERRORS["UNKNOWN", "identity"]


def success(state, f):
    return state == "DONE" and f["gateway"] in ("restored", "not_applicable")


def firmware_installed(state, f):
    """The installation by itself (revision 3): the gateway does not enter into it."""
    return (state == "DONE" and f["flash"] == "verified" and f["boot"] == "confirmed"
            and f["identity"] in ("verified", "not_applicable"))


def gateway_next(state, f):
    """What to do about the gateway, apart from what to do about the radio (``next``). Never a new write."""
    if f["gateway"] in ("restored", "not_applicable"):
        return "none"
    if f["gateway"] == "unknown":
        return "check_gateway"
    return "resume" if firmware_installed(state, f) else "wait_for_radio"


def answers(state, f):
    """The fields a job and its events carry beside the facts."""
    return {"success": success(state, f), "firmware_installed": firmware_installed(state, f),
            "gateway_next": gateway_next(state, f)}
