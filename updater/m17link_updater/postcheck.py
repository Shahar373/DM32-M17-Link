# SPDX-License-Identifier: MIT
"""After the operator restarted the radio: TX_DISARM, then GET_INFO, and compare. Nothing here can transmit."""
import time

from .errors import FAILED, UNKNOWN, UpdateError


def kiss_info(port, transport=None, wait_s=3.0):
    from m17link.bearer import decode_callsign
    from m17link.client import ControlError, KissClient
    from m17link.transport import SerialTransport
    client = KissClient(transport or SerialTransport(port), keepalive=None, reconnect_attempts=0)
    try:
        client.start()
        client.disarm_tx()
        info = client.get_info()
    except (OSError, ControlError, ValueError, TimeoutError, RuntimeError) as e:
        raise UpdateError("post_check_no_answer", f"no answer to GET_INFO: {e}", UNKNOWN, retryable=True)
    finally:
        client.close()
    return {"firmware": info.firmware, "profile": info.profile, "capabilities": info.capabilities,
            "callsign": decode_callsign(info.own_src) if info.own_src else None}


def compare(info, record, man):
    """A missing capability, another reported name or another callsign is a failed check; an absent callsign is only not
    reported. Today's firmware reports no version or commit: the read-back is the evidence for which image it is."""
    for k, want_text in (man.get("reports") or {}).items():       # "firmware", "profile": only what a package declares
        if k in ("firmware", "profile") and info.get(k) != want_text:
            raise UpdateError("post_check_failed", f"the radio reports {k} {info.get(k)!r}, the package {want_text!r}", FAILED)
    want = man.get("capabilities") or []
    missing = [b for b in want if not info["capabilities"] >> b & 1]
    if missing:
        raise UpdateError("post_check_failed", f"capability bits missing: {missing}", FAILED)
    if info.get("callsign") and record.get("callsign") and info["callsign"].strip().upper() != record["callsign"].upper():
        raise UpdateError("post_check_failed", f"the radio on the cable calls itself {info['callsign']}", FAILED)
