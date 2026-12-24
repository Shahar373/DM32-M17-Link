# SPDX-License-Identifier: MIT
"""After the operator restarted the radio: TX_DISARM, then GET_INFO, and compare. Nothing here can transmit."""
import time

from .errors import UNKNOWN, UpdateError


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


def judge(info, record, man):
    """-> (identity, why): verified, mismatch or unknown (C7). Every capability bit of the package, the callsign of this
    radio, and ``expected_info`` when the package declares it. A radio that reports no callsign has not said who it is.
    Today's firmware reports no version or commit: the read-back is the evidence for which image it is."""
    man = man or {}
    for k, want in (man.get("expected_info") or {}).items():
        if info.get(k) != want:
            return "mismatch", f"the radio reports {k} {info.get(k)!r}, the package {want!r}"
    missing = [b for b in man.get("capabilities") or [] if not (info.get("capabilities") or 0) >> b & 1]
    if missing:
        return "mismatch", f"capability bits missing: {missing}"
    said, ours = (info.get("callsign") or "").strip().upper(), (record.get("callsign") or "").strip().upper()
    if said and ours and said != ours:
        return "mismatch", f"the radio on the cable calls itself {said}"
    if not (said and ours):
        return "unknown", "no callsign to compare"
    return "verified", None
